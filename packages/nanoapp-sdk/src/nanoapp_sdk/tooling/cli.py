"""``python -m nanoapp_sdk``: sync, check and run, in a plugin folder."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
from pathlib import Path

from nanoapp_sdk import kinds
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import Result, _run_error, bind, execute
from nanoapp_sdk.declare.analysis import input_sets
from nanoapp_sdk.declare.form import layout_parts
from nanoapp_sdk.declare.params import check_values
from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.testing import SimSourceMeter, _with_defaults
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest import ManifestError
from nanoapp_sdk.transport import worker

PROGRAM = "python -m nanoapp_sdk"
_TRUE = ("true", "yes", "on", "1")
_FALSE = ("false", "no", "off", "0")
_MIN_WIDTH = 12


class _CliError(Exception):
    """A usage mistake; the message is printed as the one ``error:`` line."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _CliError(message)


def main(argv=None, folder=None) -> int:
    """Run one command and return the exit code (0 when it did its job).

    ``sync``            rewrite the generated part of the manifest
    ``check``           change nothing; exit 1 and list what differs
    ``run [entry]``     run an experiment on the SDK's simulated instruments;
                        ``--set name=value`` changes a parameter (repeatable);
                        ``--role NAME=CHANNEL`` wires a role to a channel of the simulated
                        source meter (repeatable; a list role takes several: ``--role NAME=a,b``);
                        ``--runs FOLDER...`` runs an analysis on stored runs (their
                        ``run.json`` and ``points.csv``) instead, ``--field FOLDER NAME=VALUE``
                        giving a run its sample field;
                        Ctrl+C is Stop. To run one against
                        your own driver, call
                        ``testing.run(experiment, roles={...})`` from a test or script

    ``folder`` defaults to the current folder. A command that cannot do its job prints
    one plain message to the error stream, with no traceback, and returns 1.
    """
    parser = _parser()
    folder = Path.cwd() if folder is None else Path(folder)
    words = sys.argv[1:] if argv is None else list(argv)
    try:
        if words[:1] == ["worker"]:  # the app core's, not the author's: no help text
            if len(words) != 2:
                raise _CliError("worker needs one argument, module:object")
            return worker.main(words[1])
        args = parser.parse_args(argv)
        if args.command is None:
            parser.print_help()
            return 1
        if args.command == "sync":
            return _sync(folder)
        if args.command == "check":
            return _check(folder)
        return _run(
            folder,
            args.entry,
            args.assignments,
            args.wirings,
            args.runs,
            args.input_fields,
        )
    except SystemExit as stop:  # --help
        return stop.code if isinstance(stop.code, int) else 0
    except (_CliError, ManifestError, ParameterError) as error:
        print(f"error: {_one_line(error)}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog=PROGRAM, description="Work on a NanoApp plugin folder.")
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("sync", help="rewrite the generated part of the manifest")
    commands.add_parser("check", help="change nothing; exit 1 and list what differs")
    run = commands.add_parser(
        "run",
        help="run an experiment on simulated instruments; Ctrl+C is Stop",
        description=(
            "Run an experiment of this plugin on the SDK's simulated instruments "
            "(testing.SimSourceMeter), never on your own driver. To try an experiment "
            "against your driver, write a test or a short script that calls "
            "testing.run(experiment, roles={'gate': (driver_object, 'channel')}) "
            "after driver_object.connect(address); see help(nanoapp_sdk.testing.run). "
            "Ctrl+C is Stop. With --runs FOLDER... it runs an analysis instead, on the "
            "run.json and points.csv of those run folders (columns mapped by name). The SDK "
            "cannot read Parquet: export a stored run's points to CSV into its folder, or use "
            "python -m nanoapp_core analyse for stored runs."
        ),
    )
    run.add_argument(
        "entry",
        nargs="?",
        help='"module:object" or just the object name; the only experiment if left out',
    )
    run.add_argument(
        "--set",
        dest="assignments",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="change a parameter (repeatable)",
    )
    run.add_argument(
        "--role",
        dest="wirings",
        action="append",
        default=[],
        metavar="NAME=CHANNEL",
        help=(
            "wire a source-meter role to a channel (a, b or c) of the simulated "
            "source meter (repeatable; a list role takes one --role per channel "
            "or a comma list, --role sources=a,b)"
        ),
    )
    run.add_argument(
        "--runs",
        nargs="+",
        default=[],
        metavar="FOLDER",
        help="run an analysis on these run folders (run.json and points.csv in each)",
    )
    run.add_argument(
        "--field",
        dest="input_fields",
        nargs=2,
        action="append",
        default=[],
        metavar=("FOLDER", "NAME=VALUE"),
        help=(
            'with --runs: the value of a sample field (remember="sample") for the run in '
            "FOLDER (repeatable); runs with other values are analysed in separate calls"
        ),
    )
    return parser


def _one_line(text) -> str:
    return str(text).replace("\r", " ").replace("\n", " ")


def _sync(folder) -> int:
    changed = manifest.sync(folder)
    print(
        "pyproject.toml updated" if changed else "pyproject.toml is already up to date"
    )
    return 0


def _check(folder) -> int:
    manifest._read(folder)  # a mistake in the author's part is one "error:" line
    problems = manifest.check(folder)
    if not problems:
        print("the manifest matches the code")
        return 0
    for problem in problems:
        print(_one_line(problem), file=sys.stderr)
    return 1


def _pick(loaded: dict, entry, wanted="experiment") -> tuple:
    """Return ``(entry text, object)`` of the experiment (or analysis) to run."""
    if entry is None:
        experiments = [e for e, obj in loaded.items() if obj.__nanoapp__.kind == wanted]
        if wanted == "analysis":
            if not experiments:
                raise _CliError("this plugin has no analysis to run on --runs")
            if len(experiments) > 1:
                raise _CliError(
                    f"this plugin has analyses ({', '.join(experiments)}); say which to run"
                )
        if not experiments:
            raise _CliError(
                "this plugin has no experiment to run; to try a driver in an "
                "experiment, call testing.run(experiment, roles={...}) from a test "
                "or script (see help(nanoapp_sdk.testing.run))"
            )
        if len(experiments) > 1:
            raise _CliError(
                f"this plugin has several experiments ({', '.join(experiments)}); "
                "say which one to run"
            )
        entry = experiments[0]
    elif entry not in loaded:
        matches = [e for e in loaded if e.partition(":")[2] == entry]
        if not matches:
            raise _CliError(f"no entry '{entry}'; the entries are: {', '.join(loaded)}")
        if len(matches) > 1:
            raise _CliError(
                f"'{entry}' is ambiguous ({', '.join(matches)}); write module:object"
            )
        entry = matches[0]
    kind = loaded[entry].__nanoapp__.kind
    if kind != wanted:
        if kind == "analysis":
            raise _CliError(
                f"'{entry}' is an analysis; run it on stored runs: --runs FOLDER..."
            )
        article = "an" if kind == "analysis" else "a"
        only = "analyses" if wanted == "analysis" else "experiments"
        raise _CliError(f"'{entry}' is {article} {kind}; only {only} can be run")
    return entry, loaded[entry]


def _input_fields(spec, folders, given) -> dict:
    """``{folder text: {name: value}}`` of the ``--field FOLDER NAME=VALUE`` options."""
    sample_fields = [p for p in spec.parameters if p.get("remember") == "sample"]
    found = {text: {} for text in folders}
    for text, assignment in given:
        if text not in found:
            raise _CliError(f"--field: '{text}' is not one of the --runs folders")
        name = assignment.partition("=")[0]
        if name not in [p["name"] for p in sample_fields]:
            names = ", ".join(p["name"] for p in sample_fields) or "none"
            raise _CliError(
                f"--field: '{name}' is not a sample field; the sample fields are: {names}"
            )
        found[text].update(_params(spec, [assignment]))
    return found


def _read_runs(spec, folders, given=()) -> list:
    """The ``InputRun`` list of run folders: ``run.json`` and ``points.csv`` of each.

    A ``points.csv`` header is ``name`` or ``name [unit]`` (what the app exports); the analysis's
    columns are taken by name, the case ignored. Parquet is not read (standard library only).
    """
    inputs = []
    fields = _input_fields(spec, folders, given)
    for number, text in enumerate(folders, 1):
        folder = Path(text)
        try:
            record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise _CliError(f"{folder}: cannot read run.json: {error}") from None
        csv_path = folder / "points.csv"
        if not csv_path.is_file():
            raise _CliError(
                f"{folder}: no points.csv; the SDK cannot read Parquet. Export the run's "
                "points to CSV into its folder, or use python -m nanoapp_core analyse"
            )
        try:
            with open(csv_path, encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.reader(stream))
        except (OSError, UnicodeDecodeError) as error:
            raise _CliError(f"{folder}: cannot read points.csv: {error}") from None
        names = [head.partition(" [")[0].strip() for head in (rows[0] if rows else [])]
        by_name = {name.casefold(): index for index, name in enumerate(names)}
        columns = {}
        for column in spec.runs.columns:
            index = by_name.get(column.casefold())
            if index is not None:
                try:
                    columns[column] = [
                        float(row[index]) if row[index] != "" else float("nan")
                        for row in rows[1:]
                    ]
                except (ValueError, IndexError):
                    raise _CliError(
                        f"{csv_path}: column '{names[index]}' holds a value that is no number"
                    ) from None
        parameters = record.get("parameters") or []
        if isinstance(parameters, list):
            parameters = {row["name"]: row.get("value") for row in parameters}
        inputs.append(
            {
                "id": str(record.get("run") or number),
                "name": record.get("name") or folder.name,
                "sample": record.get("sample"),
                "fields": fields[text],
                "parameters": parameters,
                "units": dict(spec.runs.columns),
                "columns": columns,
            }
        )
    return input_sets(spec.runs, inputs)


def _convert(spec: dict, text: str):
    name, kind = spec["name"], spec["type"]
    try:
        if kind == "float":
            return float(text)
        if kind == "int":
            return int(text)
    except ValueError:
        word = "a number" if kind == "float" else "a whole number"
        raise _CliError(f"parameter '{name}' needs {word}; got '{text}'") from None
    if kind == "bool":
        if text.lower() in _TRUE:
            return True
        if text.lower() in _FALSE:
            return False
        raise _CliError(
            f"parameter '{name}' needs true or false (or yes, no, on, off, 1, 0); "
            f"got '{text}'"
        )
    if kind == "str":
        return text
    raise _CliError(f"parameter '{name}' has the type '{kind}', which --set cannot set")


def _params(spec, assignments) -> dict:
    by_name = {p["name"]: p for p in spec.parameters}
    params = {}
    for item in assignments:
        name, equals, text = item.partition("=")
        if not equals:
            raise _CliError(f"--set needs name=value; got '{item}'")
        if name not in by_name:
            raise _CliError(
                f"unknown parameter '{name}'; "
                f"parameters are: {', '.join(by_name) or 'none'}"
            )
        params[name] = _convert(by_name[name], text)
    return params


def _roles(spec, wirings) -> dict:
    """The roles ``--role`` wires, all on one new simulated source meter.

    A required or optional role takes one ``--role NAME=CHANNEL``. A list role takes
    any number of channels, one ``--role`` each or a comma list (``--role NAME=a,b``),
    and is given as a list; a role left out stays unwired (``_with_defaults`` fills
    the required source meters).
    """
    by_name = {role.name: role for role in spec.roles}
    channels = SimSourceMeter.__nanoapp__.channels
    roles = {}
    sim = SimSourceMeter()
    for item in wirings:
        name, equals, text = item.partition("=")
        if not (equals and name and text):
            raise _CliError(f"--role needs NAME=CHANNEL; got '{item}'")
        if name not in by_name:
            raise _CliError(
                f"unknown role '{name}'; roles are: {', '.join(by_name) or 'none'}"
            )
        role = by_name[name]
        if not issubclass(role.kind, kinds.SourceMeter):
            raise _CliError(
                f"role '{name}' is not a source meter; --role wires only those"
            )
        if role.shape == "list":
            given = text.split(",")
        elif "," in text:
            raise _CliError(
                f"role '{name}' takes one channel; got '{text}' "
                "(only a list role takes several)"
            )
        else:
            given = [text]
            if name in roles:
                raise _CliError(f"role '{name}' is given twice")
        for channel in given:
            if not channel:
                raise _CliError(f"role '{name}': empty channel in '{text}'")
            if channel not in channels:
                raise _CliError(
                    f"the simulated source meter has no channel '{channel}'; "
                    f"its channels are: {', '.join(channels)}"
                )
            wired = roles.setdefault(name, []) if role.shape == "list" else None
            if wired is not None:
                if (sim, channel) in wired:
                    raise _CliError(f"role '{name}' lists channel '{channel}' twice")
                wired.append((sim, channel))
            else:
                roles[name] = (sim, channel)
    return roles


def _cell(value) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return format(value, ".6g")
    return str(value)


def _wait(ended: threading.Event) -> None:
    """Block until the run has ended; Ctrl+C can interrupt it on every system.

    An event, not ``Thread.join``: on Python 3.11 ``is_alive`` turns False after a
    ``join`` that Ctrl+C interrupted, although the thread still runs.
    """
    while not ended.wait(0.1):
        pass


def _run(folder, entry, assignments, wirings=(), runs=(), input_fields=()) -> int:
    entry, experiment = _pick(
        manifest.load(folder), entry, "analysis" if runs else "experiment"
    )
    spec = experiment.__nanoapp__
    params = _params(spec, assignments)
    inputs = None
    if runs:
        roles = {}
        if wirings:
            raise _CliError("--role is for experiments; an analysis has no instruments")
        inputs = _read_runs(spec, runs, input_fields)
    else:
        roles = _with_defaults(spec, _roles(spec, wirings))
    check_values(spec.parameters, params)  # refused before anything starts
    bind(spec, roles, None)

    show_progress = sys.stderr.isatty()
    shown = {"columns": dict(spec.columns), "widths": []}

    def header(columns):
        """Print the header of ``columns`` (name -> unit) and remember how to lay rows."""
        shown["columns"] = columns
        heads = [f"{name} ({unit})" if unit else name for name, unit in columns.items()]
        shown["widths"] = [max(len(head), _MIN_WIDTH) for head in heads]
        print(line(heads), flush=True)

    def line(cells):
        return "  ".join(
            cell.rjust(width) for cell, width in zip(cells, shown["widths"])
        )

    def on_event(kind, payload):
        if kind == "layout":  # the columns come from the experiment's own function
            header(layout_parts(payload)[0])
        elif kind == "point":
            print(line([_cell(payload[name]) for name in shown["columns"]]), flush=True)
        elif kind == "log":
            print(f"log: {payload}", file=sys.stderr, flush=True)
        elif kind == "progress" and show_progress:
            print(f"[{payload[0]}/{payload[1]}]", file=sys.stderr, flush=True)

    if spec.layout is None:
        header(spec.columns)
    control = Control()
    outcome = []
    ended = threading.Event()

    def work():
        try:
            outcome.append(
                execute(
                    spec, params, roles, None, control, on_event=on_event, inputs=inputs
                )
            )
        except BaseException as exc:  # a fault of the SDK itself, not of the author
            outcome.append(Result(state="failed", error=_run_error(exc)))
        finally:
            control.finish()
            ended.set()

    thread = threading.Thread(target=work, daemon=True)
    try:
        thread.start()
        _wait(ended)
    except KeyboardInterrupt:
        control.request_stop()
        while True:
            try:
                _wait(ended)
                break
            except KeyboardInterrupt:
                print(
                    "still bringing the instruments to their safe state",
                    file=sys.stderr,
                    flush=True,
                )

    result = outcome[0]
    count = len(result.points)
    if result.state == "aborted":
        print(
            f"stopped: {count} points"
            + ("" if runs else "; the instruments are at their safe state"),
            file=sys.stderr,
        )
        return 130
    if result.state == "failed":
        print(f"failed: {_one_line(result.error)}", file=sys.stderr)
        return 1
    print(f"done: {count} points", file=sys.stderr)
    return 0
