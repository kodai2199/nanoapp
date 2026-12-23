"""``python -m nanoapp_sdk``: sync, check and run, in a plugin folder."""

from __future__ import annotations

import argparse
import csv
import json
import os
import signal
import sys
import threading
import traceback
from pathlib import Path

from nanoapp_sdk import kinds
from nanoapp_sdk.declare.analysis import input_sets
from nanoapp_sdk.declare.form import layout_parts
from nanoapp_sdk import testing
from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.spec import ManifestError, ParamSpec
from nanoapp_sdk.values import as_number
from nanoapp_sdk.wire import PROTOCOL
from nanoapp_sdk.testing import SimSourceMeter, _with_defaults
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.transport import worker

PROGRAM = "python -m nanoapp_sdk"
_TRUE = ("true", "yes", "on", "1")
_FALSE = ("false", "no", "off", "0")
MIN_WIDTH = 12


class CliError(Exception):
    """A usage mistake; the message is printed as the one ``error:`` line."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CliError(message)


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
                        ``testing.start(experiment, roles={...}).wait()`` from a test or script

    ``folder`` defaults to the current folder. A command that cannot do its job prints
    one plain message to the error stream, with no traceback, and returns 1.
    """
    parser = _parser()
    folder = Path.cwd() if folder is None else Path(folder)
    words = sys.argv[1:] if argv is None else list(argv)
    try:
        if words[:1] == ["worker"]:  # the app core's, not the author's: no help text
            if len(words) != 2:
                raise CliError("worker needs one argument, module:object")
            return worker.main(words[1])
        if words == ["sync", "--report"]:  # the app's reading of a plugin, too
            _report(folder)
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
    except (CliError, ManifestError, ParameterError) as error:
        print(f"error: {one_line(error)}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = Parser(prog=PROGRAM, description="Work on a NanoApp plugin folder.")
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
            "testing.start(experiment, roles={'gate': (driver_object, 'channel')}).wait() "
            "after driver_object.connect(address); see help(nanoapp_sdk.testing.start). "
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


def one_line(text) -> str:
    return str(text).replace("\r", " ").replace("\n", " ")


def _sync(folder) -> int:
    changed = manifest.sync(folder)
    print(
        "pyproject.toml updated" if changed else "pyproject.toml is already up to date"
    )
    return 0


def _report(folder) -> None:
    """``sync`` for the app, which reads one JSON object per line: the protocol first, each
    module before it is loaded, then ``done``, ``missing`` or ``mistake``. It ends this process
    and what it started when the app closes standard input, its death included; a byte there
    means "too long", and the file being loaded is said as ``stuck``. Never returns."""
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # what the plugin prints goes to stderr
    sys.stdout = sys.stderr
    app = os.dup(0)
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)  # and it reads nothing

    def say(**what) -> None:
        answers.write(json.dumps(what) + "\n")
        answers.flush()

    def stuck() -> None:
        frame = sys._current_frames()[threading.main_thread().ident]
        lines = [(f.f_code.co_filename, n) for f, n in traceback.walk_stack(frame)]
        if found := manifest._own_line(lines, Path(folder or ".").resolve()):
            say(stuck=found[0])

    threading.Thread(target=_end_with, args=(app, stuck), daemon=True).start()
    say(protocol=PROTOCOL)
    try:
        manifest.sync(folder, lambda module: say(loading=module))
        say(done=True)
    except manifest._EntryMissing as error:
        say(missing={"line": error.line, "entry": error.entry})
    except ManifestError as error:  # the app syncs: its author needs no terminal
        say(mistake=one_line(error).replace(manifest._THEN_SYNC, ""))
    except BaseException as error:
        say(mistake=one_line(f"{type(error).__name__}: {error}"))
    os._exit(0)  # a thread the plugin left behind must not keep the process


def _end_with(app: int, stuck) -> None:
    try:
        if os.read(app, 512):
            stuck()
    except OSError:
        pass
    # the app started this process as the leader of its own group; never kill another
    if hasattr(os, "killpg") and os.getpgrp() == os.getpid():
        os.killpg(0, signal.SIGKILL)
    os._exit(1)


def _check(folder) -> int:
    read_table(folder)  # a mistake in the author's part is one "error:" line
    problems = manifest.check(folder)
    try:
        notes = manifest.warnings(folder)
    except ManifestError:  # check has reported it
        notes = []
    for note in notes:
        print(f"warning: {one_line(note)}", file=sys.stderr)
    if not problems:
        print("the manifest matches the code")
        return 0
    for problem in problems:
        print(one_line(problem), file=sys.stderr)
    return 1


def _pick(loaded: dict, entry, wanted="experiment") -> tuple:
    """Return ``(entry text, object)`` of the experiment (or analysis) to run."""
    if entry is None:
        experiments = [
            e for e, obj in loaded.items() if obj.__nanoapp__.spec.kind == wanted
        ]
        if wanted == "analysis":
            if not experiments:
                raise CliError("this plugin has no analysis to run on --runs")
            if len(experiments) > 1:
                raise CliError(
                    f"this plugin has analyses ({', '.join(experiments)}); say which to run"
                )
        if not experiments:
            raise CliError(
                "this plugin has no experiment to run; to try a driver in an "
                "experiment, call testing.start(experiment, roles={...}).wait() from a test "
                "or script (see help(nanoapp_sdk.testing.start))"
            )
        if len(experiments) > 1:
            raise CliError(
                f"this plugin has several experiments ({', '.join(experiments)}); "
                "say which one to run"
            )
        entry = experiments[0]
    elif entry not in loaded:
        matches = [e for e in loaded if e.partition(":")[2] == entry]
        if not matches:
            raise CliError(f"no entry '{entry}'; the entries are: {', '.join(loaded)}")
        if len(matches) > 1:
            raise CliError(
                f"'{entry}' is ambiguous ({', '.join(matches)}); write module:object"
            )
        entry = matches[0]
    kind = loaded[entry].__nanoapp__.spec.kind
    if kind != wanted:
        if kind == "analysis":
            raise CliError(
                f"'{entry}' is an analysis; run it on stored runs: --runs FOLDER..."
            )
        article = "an" if kind == "analysis" else "a"
        only = "analyses" if wanted == "analysis" else "experiments"
        raise CliError(f"'{entry}' is {article} {kind}; only {only} can be run")
    return entry, loaded[entry]


def _input_fields(spec, folders, given) -> dict:
    """``{folder text: {name: value}}`` of the ``--field FOLDER NAME=VALUE`` options."""
    sample_fields = [p for p in spec.parameters if p.remember == "sample"]
    found = {text: {} for text in folders}
    for text, assignment in given:
        if text not in found:
            raise CliError(f"--field: '{text}' is not one of the --runs folders")
        name = assignment.partition("=")[0]
        if name not in [p.name for p in sample_fields]:
            names = ", ".join(p.name for p in sample_fields) or "none"
            raise CliError(
                f"--field: '{name}' is not a sample field; the sample fields are: {names}"
            )
        found[text].update(params_from(spec, [assignment]))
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
            raise CliError(f"{folder}: cannot read run.json: {error}") from None
        csv_path = folder / "points.csv"
        if not csv_path.is_file():
            raise CliError(
                f"{folder}: no points.csv; the SDK cannot read Parquet. Export the run's "
                "points to CSV into its folder, or use python -m nanoapp_core analyse"
            )
        try:
            with open(csv_path, encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.reader(stream))
        except (OSError, UnicodeDecodeError) as error:
            raise CliError(f"{folder}: cannot read points.csv: {error}") from None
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
                    raise CliError(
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


def convert_text(spec: ParamSpec, text: str):
    name, kind = spec.name, spec.type
    if kind in ("float", "int"):
        value, problem = as_number(kind, text, True)
        if problem is not None:
            word = "a number" if kind == "float" else "a whole number"
            raise CliError(f"parameter '{name}' needs {word}; got '{text}'")
        return value
    if kind == "bool":
        if text.lower() in _TRUE:
            return True
        if text.lower() in _FALSE:
            return False
        raise CliError(
            f"parameter '{name}' needs true or false (or yes, no, on, off, 1, 0); "
            f"got '{text}'"
        )
    if kind == "str":
        return text
    raise CliError(f"parameter '{name}' has the type '{kind}', which --set cannot set")


def params_from(spec, assignments) -> dict:
    by_name = {p.name: p for p in spec.parameters}
    params = {}
    for item in assignments:
        name, equals, text = item.partition("=")
        if not equals:
            raise CliError(f"--set needs name=value; got '{item}'")
        if name not in by_name:
            raise CliError(
                f"unknown parameter '{name}'; "
                f"parameters are: {', '.join(by_name) or 'none'}"
            )
        params[name] = convert_text(by_name[name], text)
    return params


def _roles(decl, wirings) -> dict:
    """The roles ``--role`` wires, all on one new simulated source meter.

    A required or optional role takes one ``--role NAME=CHANNEL``. A list role takes
    any number of channels, one ``--role`` each or a comma list (``--role NAME=a,b``),
    and is given as a list; a role left out stays unwired (``_with_defaults`` fills
    the required source meters).
    """
    by_name = {role.name: role for role in decl.spec.roles}
    channels = [c.name for c in SimSourceMeter.__nanoapp__.spec.channels]
    roles = {}
    sim = SimSourceMeter()
    for item in wirings:
        name, equals, text = item.partition("=")
        if not (equals and name and text):
            raise CliError(f"--role needs NAME=CHANNEL; got '{item}'")
        if name not in by_name:
            raise CliError(
                f"unknown role '{name}'; roles are: {', '.join(by_name) or 'none'}"
            )
        role = by_name[name]
        if not issubclass(decl.kinds[name], kinds.SourceMeter):
            raise CliError(
                f"role '{name}' is not a source meter; --role wires only those"
            )
        if role.shape == "list":
            given = text.split(",")
        elif "," in text:
            raise CliError(
                f"role '{name}' takes one channel; got '{text}' "
                "(only a list role takes several)"
            )
        else:
            given = [text]
            if name in roles:
                raise CliError(f"role '{name}' is given twice")
        for channel in given:
            if not channel:
                raise CliError(f"role '{name}': empty channel in '{text}'")
            if channel not in channels:
                raise CliError(
                    f"the simulated source meter has no channel '{channel}'; "
                    f"its channels are: {', '.join(channels)}"
                )
            wired = roles.setdefault(name, []) if role.shape == "list" else None
            if wired is not None:
                if (sim, channel) in wired:
                    raise CliError(f"role '{name}' lists channel '{channel}' twice")
                wired.append((sim, channel))
            else:
                roles[name] = (sim, channel)
    return roles


def cell_text(value) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return format(value, ".6g")
    return str(value)


def _run(folder, entry, assignments, wirings=(), runs=(), input_fields=()) -> int:
    entry, experiment = _pick(
        manifest.load(folder), entry, "analysis" if runs else "experiment"
    )
    decl = experiment.__nanoapp__
    spec = decl.spec
    params = params_from(spec, assignments)
    inputs = None
    if runs:
        roles = {}
        if wirings:
            raise CliError("--role is for experiments; an analysis has no instruments")
        inputs = _read_runs(spec, runs, input_fields)
    else:
        roles = _with_defaults(decl, _roles(decl, wirings))
    show_progress = sys.stderr.isatty()
    shown = {"columns": spec.units, "widths": []}

    def header(columns):
        """Print the header of ``columns`` (name -> unit) and remember how to lay rows."""
        shown["columns"] = columns
        heads = [f"{name} ({unit})" if unit else name for name, unit in columns.items()]
        shown["widths"] = [max(len(head), MIN_WIDTH) for head in heads]
        print(line(heads), flush=True)

    def line(cells):
        return "  ".join(
            cell.rjust(width) for cell, width in zip(cells, shown["widths"])
        )

    def on_event(kind, payload):
        if kind == "layout":  # the columns come from the experiment's own function
            header(layout_parts(payload)[0])
        elif kind == "point":
            print(
                line([cell_text(payload[name]) for name in shown["columns"]]),
                flush=True,
            )
        elif kind == "log":
            print(f"log: {payload}", file=sys.stderr, flush=True)
        elif kind == "progress" and show_progress:
            print(f"[{payload[0]}/{payload[1]}]", file=sys.stderr, flush=True)

    def before():
        if decl.layout is None:
            header(spec.units)

    # Ctrl+C during the start is held, not raised: the run's first point can be printed
    # (and answered with Ctrl+C) before ``_launch`` has returned the handle that stops it.
    held = []
    outside = signal.signal(signal.SIGINT, lambda number, frame: held.append(number))
    try:
        # refused (ParameterError) before the header or anything else is printed
        handle = testing._launch(
            decl, params, roles, None, None, None, inputs, on_event, before
        )
        try:
            signal.signal(signal.SIGINT, outside)
            if held:
                raise KeyboardInterrupt
            result = handle.wait()
        except KeyboardInterrupt:
            handle.stop()
            while True:
                try:
                    result = handle.wait()
                    break
                except KeyboardInterrupt:
                    print(
                        "still bringing the instruments to their safe state",
                        file=sys.stderr,
                        flush=True,
                    )
    finally:
        signal.signal(signal.SIGINT, outside)

    count = len(result.points)
    if result.state == "stopped":
        print(
            f"stopped: {count} points"
            + ("" if runs else "; the instruments are at their safe state"),
            file=sys.stderr,
        )
        return 130
    if result.state == "failed":
        print(f"failed: {one_line(result.error)}", file=sys.stderr)
        return 1
    print(f"done: {count} points", file=sys.stderr)
    return 0
