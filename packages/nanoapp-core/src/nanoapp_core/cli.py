"""``python -m nanoapp_core``: list plugins, try a bench, run an experiment."""

from __future__ import annotations

import hashlib
import re
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from nanoapp_sdk.cli import (
    _cell,
    _CliError,
    _convert,
    _MIN_WIDTH,
    _one_line,
    _Parser,
    _params,
)

from nanoapp_core import analyses
from nanoapp_core import bench as bench_module
from nanoapp_core import export as export_module
from nanoapp_core import plugins as plugins_module
from nanoapp_core.names import folder_name, plain_text, system_folders
from nanoapp_core.bench import Bench, BenchError
from nanoapp_core.instruments import State
from nanoapp_core.plugins import PluginNotFound
from nanoapp_core.record import Bench as RecordBench
from nanoapp_core.record import Inputs
from nanoapp_core.record import RecordFormatError, read_record
from nanoapp_core.runcontrol import Guard
from nanoapp_core.runstate import RunState
from nanoapp_core.settings import instruments_path
from nanoapp_core.declared import role_decls
from nanoapp_core.runner import (
    Event,
    Pick,
    Refused,
    RunResult,
    SaveTo,
    Runner,
    StoppedBeforeStart,
    _channel_text,
    _offered,
)
from nanoapp_core.table import StoredRun, open_run
from nanoapp_core.datafolder import User, DataFolder


class _Usage(_CliError):
    """The command line asks for something it did not give: exit 2."""


PROGRAM = "python -m nanoapp_core"
_DEFAULT_PLUGINS = "plugins"
_EXIT_USAGE = 2
_EXIT_NOT_SAFE = 3
_EXIT_ABORTED = 130


def main(argv=None) -> int:
    """Run one command and return the exit code.

    ``plugins``                 list the plugins found
    ``bench BENCH.toml``        connect every instrument of the bench, show, disconnect
    ``bench --data DIR --user NAME --project PROJECT [--settings DIR]``
                                the same on the bench of this PC's instruments (in the
                                settings folder) and the project's channels and limits
    ``run EXPERIMENT --bench BENCH.toml [--set NAME=VALUE ...] [--accept-no-limits]``
                                run an experiment; Ctrl+C is Stop
    ``run EXPERIMENT --data DIR --user NAME --project PROJECT [--settings DIR] [--set ...]``
                                run on the composed bench, saved in the data folder, then
                                exported (``--name T``, ``--sample T`` and ``--notes T`` go
                                in the record); without ``--bench`` the bench is this PC's
                                ``instruments.toml`` and the project's ``bench.toml``
    ``analyse ANALYSIS RUN_FOLDER... [--set NAME=VALUE ...] [--map INPUT=COLUMN ...] [--name T]``
        run an analysis on stored runs (no bench, no instrument), saved in the
        project of the first run; Ctrl+C is Stop
    ``runs --data DIR [--user NAME] [--project PROJECT] [--to csv|feather --out FILE]``
                                list the runs, newest first
    ``show RUN_FOLDER``         the record, the first points and the end of the log
    ``export RUN_FOLDER --to KIND [--to KIND ...] [--out DIR]``
                                write the points as csv, feather or png

    ``plugins``, ``bench`` and ``run`` take ``--plugins DIR`` (repeatable); ``--bench`` and
    ``BENCH.toml`` are one file with everything in it. ``--settings`` defaults to the
    system's settings folder for NanoApp. A command
    that cannot do its job prints one plain message to the error stream, with no
    traceback, and returns 1 (2 when ``run --data`` lacks ``--user`` or ``--project``).
    """
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        if args.command is None:
            parser.print_help()
            return 1
        if args.command == "runs":
            return _runs(args.data, args.user, args.project, args.to, args.out)
        if args.command == "show":
            return _show(args.run_folder)
        if args.command == "export":
            return _export(args.run_folder, args.kinds, args.out)
        folders = [Path(p) for p in args.plugins or [_DEFAULT_PLUGINS]]
        if args.command == "plugins":
            return _plugins(folders)
        if args.command == "bench":
            return _bench_command(
                folders, args.bench, args.data, args.user, args.project, args.settings
            )
        if args.command == "analyse":
            return _analyse(
                folders,
                args.analysis,
                args.run_folders,
                args.assignments,
                args.maps,
                args.name,
            )
        return _run(
            folders,
            args.experiment,
            args.bench,
            args.assignments,
            args.accept_no_limits,
            picks=args.pick,
            role_settings=args.setting,
            endings=args.end,
            data=args.data,
            user=args.user,
            project=args.project,
            settings=args.settings,
            name=args.name,
            sample=args.sample,
            notes=args.notes,
        )
    except SystemExit as stop:  # --help
        return stop.code if isinstance(stop.code, int) else 0
    except (_CliError, BenchError, Refused) as error:
        print(f"error: {_one_line(error)}", file=sys.stderr)
        return _EXIT_USAGE if isinstance(error, _Usage) else 1
    except KeyboardInterrupt:
        return _EXIT_ABORTED


def _parser() -> _Parser:
    parser = _Parser(prog=PROGRAM, description="Work with NanoApp plugins and benches.")
    common = _Parser(add_help=False)
    common.add_argument(
        "--plugins",
        action="append",
        metavar="DIR",
        help=f"a folder of plugins (repeatable; default: {_DEFAULT_PLUGINS})",
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("plugins", parents=[common], help="list the plugins found")
    bench = commands.add_parser(
        "bench",
        parents=[common],
        help="connect every instrument of a bench, show how it went, disconnect",
    )
    bench.add_argument(
        "bench",
        nargs="?",
        metavar="BENCH.toml",
        help="the bench file (or give --data, --user and --project)",
    )
    bench.add_argument(
        "--data", metavar="DIR", help="the data folder: use a project's bench"
    )
    bench.add_argument("--user", help="with --data: the user")
    bench.add_argument("--project", help='with --data: the project, e.g. "FETs"')
    bench.add_argument(
        "--settings",
        metavar="DIR",
        help="the settings folder holding instruments.toml (default: the system's)",
    )
    run = commands.add_parser(
        "run", parents=[common], help="run an experiment on a bench; Ctrl+C is Stop"
    )
    run.add_argument(
        "experiment", help='a plugin name, or "plugin:module:object" to be exact'
    )
    run.add_argument(
        "--bench",
        metavar="BENCH.toml",
        help="one bench file; without it, --data uses this PC's instruments.toml and the "
        "project's bench.toml",
    )
    run.add_argument(
        "--set",
        dest="assignments",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="change a parameter; a file parameter takes NAME=@PATH (repeatable)",
    )
    run.add_argument(
        "--pick",
        action="append",
        default=[],
        metavar="ROLE=INSTRUMENT:CHANNEL[,...]",
        help="the bench channels a role uses, in run order (a list role takes several, "
        "comma-separated or one --pick each; repeatable)",
    )
    run.add_argument(
        "--setting",
        action="append",
        default=[],
        metavar="ROLE[i].NAME=VALUE",
        help="a role's setting for the i-th channel picked (repeatable)",
    )
    run.add_argument(
        "--end",
        action="append",
        default=[],
        metavar="ROLE[i]=zero|hold",
        help="how the i-th channel picked for a role ends (repeatable)",
    )
    run.add_argument(
        "--accept-no-limits",
        action="store_true",
        help="run although a channel has no limits on this bench",
    )
    run.add_argument(
        "--data", metavar="DIR", help="the data folder: save the run in it"
    )
    run.add_argument(
        "--settings",
        metavar="DIR",
        help="with --data and no --bench: the settings folder holding instruments.toml "
        "(default: the system's)",
    )
    run.add_argument("--user", help="with --data: the user (made if missing)")
    run.add_argument("--project", help='with --data: the project, e.g. "FETs"')
    run.add_argument("--name", default="", help="with --data: the run's name")
    run.add_argument("--sample", default="", help="with --data: the sample")
    run.add_argument("--notes", default="", help="with --data: notes")
    analyse = commands.add_parser(
        "analyse",
        parents=[common],
        help="run an analysis on stored runs; the result is saved with the first run",
    )
    analyse.add_argument(
        "analysis", help='a plugin name, or "plugin:module:object" to be exact'
    )
    analyse.add_argument(
        "run_folders", nargs="+", metavar="RUN_FOLDER", help="the runs to read"
    )
    analyse.add_argument(
        "--set",
        dest="assignments",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="change a form value (repeatable)",
    )
    analyse.add_argument(
        "--map",
        dest="maps",
        action="append",
        default=[],
        metavar="INPUT=COLUMN",
        help="the run column an input column is read from (repeatable); "
        "otherwise the one named like it, or the first of its unit",
    )
    analyse.add_argument("--name", help="the result's name")
    runs = commands.add_parser(
        "runs", help="list the runs of a data folder, newest first"
    )
    runs.add_argument("--data", required=True, metavar="DIR", help="the data folder")
    runs.add_argument("--user", help="only this user's runs")
    runs.add_argument("--project", help="only this project's runs")
    runs.add_argument(
        "--to", choices=("csv", "feather"), help="write the list to a file"
    )
    runs.add_argument("--out", metavar="FILE", help="with --to: the file to write")
    show = commands.add_parser(
        "show", help="show a run: its record, first points and the end of its log"
    )
    show.add_argument("run_folder", metavar="RUN_FOLDER", help="the run's folder")
    export = commands.add_parser(
        "export", help="write a run's points as csv, feather or png"
    )
    export.add_argument("run_folder", metavar="RUN_FOLDER", help="the run's folder")
    export.add_argument(
        "--to",
        dest="kinds",
        action="append",
        required=True,
        metavar="KIND",
        help="csv, feather or png (repeatable)",
    )
    export.add_argument(
        "--out", metavar="DIR", help="where to write (default: exports/ in the run)"
    )
    return parser


# plugins


def _plugins(folders) -> int:
    found = plugins_module.find(folders)
    if not found:
        print(f"no plugins found in {', '.join(str(f) for f in folders)}")
        return 0
    width = max(len(plugin.name) for plugin in found)
    versions = max(len(plugin.version or "-") for plugin in found)
    for plugin in found:
        head = (
            f"{plugin.name.ljust(width)}  {(plugin.version or '-').ljust(versions)}  "
        )
        if plugin.problem is not None:
            lines = [f"problem: {_one_line(plugin.problem)}"]
        else:
            lines = _entry_lines(plugin)
        # a plugin with several entries goes on: one entry per line, under the first
        for number, text in enumerate(lines or [""]):
            prefix = head if number == 0 else " " * len(head)
            print((prefix + text).rstrip())
        for text in plugin.warnings:
            print(f"warning: {_one_line(text)}", file=sys.stderr)
    return 0


def _entry_lines(plugin) -> list[str]:
    """``kind: title  (what to give run)`` for each entry of the plugin."""
    kinds = [entry.kind for entry in plugin.entries]
    titles = [f"{entry.kind}: {plain_text(entry.name)}" for entry in plugin.entries]
    width = max(map(len, titles), default=0)
    lines = []
    for entry, title in zip(plugin.entries, titles):
        # the plain name is enough when it names exactly one entry of that kind
        ref = (
            plugin.name
            if kinds.count(entry.kind) == 1
            else f"{plugin.name}:{entry.ref}"
        )
        lines.append(f"{title.ljust(width)}  ({ref})")
    return lines


# bench


def _load_bench(path) -> Bench:
    return bench_module.load(Path(path))


def _compose(datafolder, found, project, settings) -> bench_module.Composed:
    """The bench of this PC's instruments and the channels and limits of ``project``.

    ``found`` is the user, None when there is none yet (then the project has no bench).
    """
    folder = Path(settings) if settings else system_folders().settings
    instruments = bench_module.load_instruments(instruments_path(folder))
    bench_project = bench_module.ProjectBench({})
    if found is not None:
        try:
            path = datafolder.bench_path(found, project)
        except ValueError as error:
            raise _CliError(str(error)) from None
        bench_project = bench_module.load_project(path)
    return bench_module.compose(instruments, bench_project)


def _bench_command(folders, path, data, user, project, settings) -> int:
    if path is not None:
        return _bench(folders, _load_bench(path), path)
    if data is None:
        raise _CliError("give BENCH.toml, or --data with --user and --project")
    if not user or not project:
        raise _Usage("--data needs --user and --project, say which")
    datafolder = DataFolder(Path(data))
    try:
        found = datafolder.user(user)
    except LookupError:
        found = None
    composed = _compose(datafolder, found, project, settings)
    for role, instrument in composed.missing.items():
        print(
            f"warning: {role} is bound to {instrument}, which this PC does not have",
            file=sys.stderr,
        )
    return _bench(folders, composed.bench, "the bench of this PC")


def _bench(folders, bench, label) -> int:
    if not bench.instruments:
        print(f"no instruments in {label}")
        return 0
    names = list(bench.instruments)
    runner = Runner(folders, bench, on_event=None)
    try:
        with ThreadPoolExecutor(max_workers=len(names)) as pool:
            statuses = list(pool.map(runner.connect, names))
            rows = []
            for name, status in zip(names, statuses):
                instrument = bench.instruments[name]
                if status.state is State.CONNECTED:
                    rest = status.identity or ""
                else:
                    rest = status.reason or ""
                rows.append(
                    (
                        name,
                        instrument.driver,
                        instrument.address,
                        status.state.value,
                        _one_line(rest),
                    )
                )
            widths = [max(len(row[i]) for row in rows) for i in range(4)]
            for row in rows:
                cells = [cell.ljust(width) for cell, width in zip(row, widths)]
                print("  ".join([*cells, row[4]]).rstrip(), flush=True)
            for name, status in zip(names, statuses):
                if status.state is State.CONNECTED:
                    pool.submit(runner.disconnect, name)
    finally:
        runner.close()
    connected = all(status.state is State.CONNECTED for status in statuses)
    return 0 if connected else 1


# run


class _Printer:
    """What a run shows: rows on stdout, the rest on stderr. Called from one thread."""

    def __init__(self, columns) -> None:
        self.rows = 0
        self.progress = sys.stderr.isatty()
        self._lock = threading.Lock()
        self._header_shown = False
        self.set_columns(columns)

    def set_columns(self, columns) -> None:
        """The columns shown: the manifest's, or the layout's when the experiment has one."""
        self.names = [column["name"] for column in columns]
        headers = [
            f"{c['name']} ({c['unit']})" if c.get("unit") else c["name"]
            for c in columns
        ]
        self.widths = [max(len(header), _MIN_WIDTH) for header in headers]
        self.header = self._line(headers)

    def _line(self, cells) -> str:
        return "  ".join(cell.rjust(width) for cell, width in zip(cells, self.widths))

    def show_header(self) -> None:
        with self._lock:
            if not self._header_shown:
                self._header_shown = True
                print(self.header, flush=True)

    def event(self, event: Event) -> None:
        data = event.data
        if event.kind == "layout":
            with self._lock:
                if not self._header_shown:
                    self.set_columns(data["columns"])
        elif event.kind == "points":
            self.show_header()
            for point in data["points"]:
                cells = [_cell(point.get(name, "")) for name in self.names]
                print(self._line(cells), flush=True)
                self.rows += 1
        elif event.kind == "log":
            print(f"log: {data['source']}: {data['text']}", file=sys.stderr, flush=True)
        elif event.kind == "warning":
            print(f"warning: {_one_line(data['text'])}", file=sys.stderr, flush=True)
        elif event.kind == "progress" and self.progress:
            print(f"[{data['done']}/{data['total']}]", file=sys.stderr, flush=True)
        elif event.kind == "run":
            print(f"run: {data['state']}", file=sys.stderr, flush=True)


def _files(spec, assignments) -> tuple[dict, list]:
    """`(file parameters, the other assignments)`: `--set NAME=@PATH` reads a file."""
    kinds = {p["name"]: p["type"] for p in spec.parameters}
    files, rest = {}, []
    for item in assignments:
        name, equals, text = item.partition("=")
        if kinds.get(name) != "file":
            rest.append(item)
            continue
        if not (equals and text.startswith("@") and len(text) > 1):
            raise _CliError(f"parameter '{name}' is a file: use --set {name}=@PATH")
        path = Path(text[1:])
        try:
            data = path.read_bytes()
        except OSError as error:
            raise _CliError(f"cannot read {path}: {error.strerror or error}") from None
        files[name] = {
            "name": path.name,
            "data": data,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    return files, rest


_WHERE = re.compile(r"(\w+)(?:\[(\d+)\])?")


def _place(text: str, what: str) -> tuple[str, int | None]:
    found = _WHERE.fullmatch(text)
    if found is None:
        raise _CliError(f"{what}: '{text}' is not role or role[i]")
    return found[1], None if found[2] is None else int(found[2])


def _roles_of(entry, bench, picks, role_settings, endings):
    """The request's `roles` from `--pick`, `--setting` and `--end`; None without any.
    `--pick role=` leaves an optional role empty (a list role: no picks; refused for a role
    that takes one); `--setting` and `--end` on a list role name the pick: `role[i]`."""
    if not (picks or role_settings or endings):
        return None
    decls = {item.name: item for item in role_decls(entry.declared)}
    channels: dict[str, list[str]] = {}
    asked: set[str] = set()  # roles a --pick names, even with no channel
    for item in picks:
        name, equals, text = item.partition("=")
        if not equals:
            raise _CliError(f"--pick needs role=instrument:channel; got '{item}'")
        if name not in decls:
            raise _CliError(
                f"unknown role '{name}'; roles are: {', '.join(decls) or 'none'}"
            )
        channels.setdefault(name, []).extend(c for c in text.split(",") if c)
        asked.add(name)
    extra: dict[str, dict[int, dict]] = {}  # role -> index -> {"settings", "at_end"}
    for item in role_settings:
        left, equals, text = item.partition("=")
        where, dot, setting = left.partition(".")
        if not (equals and dot and setting):
            raise _CliError(f"--setting needs role[i].name=value; got '{item}'")
        name, index = _place(where, "--setting")
        role = decls.get(name)
        if role is None:
            raise _CliError(
                f"unknown role '{name}'; roles are: {', '.join(decls) or 'none'}"
            )
        if role.shape == "list" and index is None:
            raise _CliError(
                f"--setting: '{name}' takes several channels; give an index: {name}[0]"
            )
        spec = next((s for s in role.settings if s["name"] == setting), None)
        if spec is None:
            known = ", ".join(s["name"] for s in role.settings) or "none"
            raise _CliError(
                f"'{name}' has no setting '{setting}'; its settings: {known}"
            )
        slot = extra.setdefault(name, {}).setdefault(index or 0, {})
        slot.setdefault("settings", {})[setting] = _convert(spec, text)
        channels.setdefault(name, [])
    for item in endings:
        where, equals, text = item.partition("=")
        name, index = _place(where, "--end")
        if not (equals and text in ("zero", "hold")):
            raise _CliError(f"--end needs role[i]=zero|hold; got '{item}'")
        if name not in decls:
            raise _CliError(
                f"unknown role '{name}'; roles are: {', '.join(decls) or 'none'}"
            )
        if decls[name].shape == "list" and index is None:
            raise _CliError(
                f"--end: '{name}' takes several channels; give an index: {name}[0]"
            )
        extra.setdefault(name, {}).setdefault(index or 0, {})["at_end"] = text
        channels.setdefault(name, [])
    roles: dict = {}
    for name, chosen in channels.items():
        role = decls[name]
        if not chosen and name in asked:  # `--pick role=`: left empty
            if name in extra:
                raise _CliError(
                    f"'{name}' is left empty; it takes no setting or ending"
                )
            if role.shape == "one":
                raise _CliError(
                    f"--pick {name}= leaves '{name}' empty; it needs a channel"
                )
            roles[name] = () if role.shape == "list" else None
            continue
        if not chosen:  # settings or endings only: the bench's own channels
            chosen = [_channel_text(*target) for target in _offered(role, bench)]
        for index in extra.get(name, {}):
            if index >= len(chosen):
                raise _CliError(
                    f"'{name}[{index}]': only {len(chosen)} channel(s) picked for '{name}'"
                )
        made = tuple(
            Pick(
                channel,
                extra.get(name, {}).get(index, {}).get("settings", {}),
                extra.get(name, {}).get(index, {}).get("at_end"),
            )
            for index, channel in enumerate(chosen)
        )
        if role.shape == "list":
            roles[name] = made
        elif len(made) != 1:
            raise _CliError(f"role '{name}' takes one channel; got {len(made)}")
        else:
            roles[name] = made[0]
    return roles


def _refuse_absent(entry, bench, roles) -> None:
    """Refuse a run that would use a list item bound to an instrument this PC lacks
    (`bench.absent`); an item the picks leave out does not matter."""
    for item in role_decls(entry.declared):
        if item.shape != "list":
            continue
        given = None if roles is None else roles.get(item.name)
        if roles is not None and item.name in roles:
            used = {pick.channel for pick in given or ()}
        else:
            used = None  # an omitted list role takes every bench channel
        for index, target in enumerate(bench.lists.get(item.name, ())):
            label = f"{item.name}[{index}]"
            if label in bench.absent and (
                used is None or _channel_text(*target) in used
            ):
                raise Refused(
                    f"{label} is bound to {bench.absent[label]}, "
                    f"which this PC does not have"
                )


def _run(
    folders,
    experiment,
    bench_path,
    assignments,
    accept_no_limits,
    *,
    picks=(),
    role_settings=(),
    endings=(),
    data=None,
    user=None,
    project=None,
    settings=None,
    name="",
    sample="",
    notes="",
) -> int:
    datafolder = None
    found = None
    if data is not None:
        if not user or not project:
            raise _Usage("--data needs --user and --project, to say whose run it is")
        datafolder = DataFolder(Path(data))
        try:
            found = datafolder.user(user)
        except LookupError:
            pass
    composed = None
    if bench_path is not None:
        bench = _load_bench(bench_path)
    elif datafolder is None:
        raise _CliError("--bench required unless --data given")
    else:
        composed = _compose(datafolder, found, project, settings)
        bench = composed.bench
    try:
        entry = plugins_module.resolve(
            plugins_module.find(folders), experiment, "experiment"
        )
    except PluginNotFound as error:
        raise Refused(str(error)) from None
    if composed is not None:
        for item in entry.declared["roles"]:
            if item["name"] in composed.missing:
                raise Refused(
                    f"{item['name']} is bound to {composed.missing[item['name']]}, "
                    f"which this PC does not have"
                )
    # `_params` reads the parameter list of an experiment's spec; ours is plain data.
    spec = SimpleNamespace(parameters=entry.declared["parameters"])
    files, assignments = _files(spec, assignments)
    params = {**_params(spec, assignments), **files}
    roles = _roles_of(entry, bench, picks, role_settings, endings)
    _refuse_absent(entry, bench, roles)
    save = None
    if datafolder is not None:
        if found is None:
            found = datafolder.create_user(user)
        found = datafolder.use(found)
        try:
            folder = datafolder.project_folder(found, project)
        except ValueError as error:
            raise _CliError(str(error)) from None
        save = SaveTo(
            folder,
            {"folder": found.folder.name, "name": found.settings.name},
            project,
            name,
            sample,
            notes,
        )
    printer = _Printer(entry.declared.get("columns", ()))
    runner = Runner(folders, bench, on_event=printer.event)
    guard = Guard("NanoApp is running an experiment", _warn)
    gave_up = False
    try:
        with _CtrlC(runner) as ctrl_c:
            try:
                try:
                    runner.start(
                        experiment,
                        params,
                        accept_no_limits=accept_no_limits,
                        save=save,
                        roles=roles,
                    )
                    # only for a run that was accepted: a refusal is one error line
                    guard.open()
                except Refused as error:
                    return _start_refused(error)
                except KeyboardInterrupt:
                    if ctrl_c.gave_up:
                        raise
                    print(
                        "interrupted before the run started",
                        file=sys.stderr,
                        flush=True,
                    )
                    return _EXIT_ABORTED
                result = _wait(runner)
            except KeyboardInterrupt:  # the third Ctrl+C: the user gave up waiting
                gave_up = True
                print(
                    "gave up: the instruments are NOT confirmed at their safe state; each "
                    "driver makes its own channels safe when its input closes",
                    file=sys.stderr,
                    flush=True,
                )
                return _EXIT_ABORTED
        runner.close()  # also delivers the events still queued, rows included
        printer.show_header()
        code = _report(result, printer.rows)
        if result.folder is not None:
            _after_save(result.folder, found)
        return code
    finally:
        try:
            if not gave_up:
                runner.close()
        finally:  # the PC is released on every path, a failing close included
            guard.close()


class _CtrlC:
    """Ctrl+C during a run is Stop, by a handler and not by an exception.

    The handler only counts the presses (no lock, no I/O: it may have interrupted any code
    of the runner); a watcher thread does the rest. The first press asks the runner to
    stop (until the runner takes it: it may not have started yet) and says so; the second
    says the instruments are still being brought to their safe state; the third gives up:
    the default handler is back and KeyboardInterrupt is raised in the main thread, which
    leaves the run to the drivers (they make their channels safe when their input closes).
    Nothing is installed off the main thread, or when the signal is ignored (a background
    job), and the previous handler is put back on exit.
    """

    _POLL = 0.05

    def __init__(self, runner: Runner) -> None:
        self._runner = runner
        self._presses: list[int] = []
        self._done = threading.Event()
        self._old = None
        self._thread: threading.Thread | None = None
        self.gave_up = False

    def __enter__(self) -> "_CtrlC":
        if threading.current_thread() is not threading.main_thread():
            return self
        old = signal.getsignal(signal.SIGINT)
        if old is signal.SIG_IGN:
            return self
        self._old = old if old is not None else signal.default_int_handler
        signal.signal(signal.SIGINT, self._handler)
        self._thread = threading.Thread(
            target=self._watch, name="cli-ctrl-c", daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._done.set()
        if self._old is not None:
            signal.signal(signal.SIGINT, self._old)
        if self._thread is not None:
            self._thread.join(1.0)

    def _handler(self, signum, frame) -> None:
        self._presses.append(1)
        if len(self._presses) >= 3:
            self.gave_up = True
            signal.signal(signal.SIGINT, signal.default_int_handler)
            raise KeyboardInterrupt

    def _say(self, text: str) -> None:
        print(text, file=sys.stderr, flush=True)

    def _watch(self) -> None:
        said = 0
        asking = False
        while not self._done.wait(self._POLL):
            while said < min(len(self._presses), 2):
                said += 1
                asking = asking or said == 1
                if said == 1:
                    self._say(
                        "stopping: asking the run to stop; the instruments will be brought to their safe state"
                    )
                else:
                    self._say(
                        "still bringing the instruments to their safe state; "
                        "Ctrl+C once more gives up"
                    )
            if asking:
                try:
                    taken = self._runner.stop()
                except Exception:
                    taken = False
                if taken or self._runner.wait(0) is not None:
                    asking = False


def _start_refused(error: Refused) -> int:
    """Say how a start that was refused ended, and what is known of the instruments."""
    if isinstance(error, StoppedBeforeStart):
        print("stopped before the run started", file=sys.stderr, flush=True)
        return _EXIT_ABORTED
    print(f"error: {_one_line(error)}", file=sys.stderr, flush=True)
    result = error.run_result
    if error.not_safe_unknown:
        print("NOT SAFE: the state of the instruments is not known", file=sys.stderr)
        return _EXIT_NOT_SAFE
    if result is None:
        return 1
    if result.safe and not result.not_safe:
        print("the instruments are at their safe state", file=sys.stderr, flush=True)
        return 1
    why = "; ".join(_one_line(item) for item in result.not_safe)
    print(f"NOT SAFE: {why or 'the instruments were not made safe'}", file=sys.stderr)
    return _EXIT_NOT_SAFE


def _warn(text: str) -> None:
    print(f"warning: {text}", file=sys.stderr, flush=True)


def _after_save(folder: Path, user: User) -> None:
    """Export what the user's settings asks for, then say where everything is.

    An export that fails is printed and logged; it never changes the exit code.
    """
    print(f"run folder: {folder}", flush=True)
    written, problems = export_module.after_run(folder, user.settings.export_after_run)
    for path in written:
        print(f"exported: {path}", flush=True)
    for text in problems:
        print(f"warning: {text}", file=sys.stderr, flush=True)


def _wait(runner: Runner) -> RunResult:
    """Wait for the end of the run. Ctrl+C reaches it through `_CtrlC`, not here."""
    while True:
        result = runner.wait(0.1)
        if result is not None:
            return result


def _report(result: RunResult, rows: int) -> int:
    """Print how the run ended, on stderr, and return the exit code."""
    safe = result.safe and not result.not_safe
    state = result.state
    if state is RunState.DONE:
        text = f"done: {rows} points"
    elif state is RunState.ABORTED:
        text = f"stopped: {rows} points"
        if safe:
            text += "; the instruments are at their safe state"
    else:
        text = f"failed: {_one_line(result.error or 'no reason given')}"
    print(text, file=sys.stderr, flush=True)
    if not safe:
        why = "; ".join(_one_line(item) for item in result.not_safe)
        print(
            f"NOT SAFE: {why or 'the instruments were not made safe'}", file=sys.stderr
        )
        return _EXIT_NOT_SAFE
    if state is RunState.DONE:
        return 0
    return _EXIT_ABORTED if state is RunState.ABORTED else 1


# analyse


def _analyse(folders, analysis, run_folders, assignments, maps, name) -> int:
    try:
        entry = plugins_module.resolve(
            plugins_module.find(folders), analysis, "analysis"
        )
    except PluginNotFound as error:
        raise Refused(str(error)) from None
    spec = SimpleNamespace(parameters=entry.declared["parameters"])
    files, assignments = _files(spec, assignments)
    params = {**_params(spec, assignments), **files}
    mapping = {}
    for item in maps:
        column, equals, source = item.partition("=")
        if not (equals and column and source):
            raise _CliError(f"--map needs input=column; got '{item}'")
        mapping[column] = source
    printer = _Printer(entry.declared.get("columns", ()))
    runner = Runner(folders, Bench({}, {}), on_event=printer.event)
    try:
        with _CtrlC(runner) as ctrl_c:
            try:
                try:
                    analyses.run_analysis(
                        runner,
                        analysis,
                        [Path(folder) for folder in run_folders],
                        params,
                        mapping,
                        name=name,
                    )
                except (OSError, ValueError) as error:  # a folder that is no run
                    raise _CliError(str(error)) from None
                except Refused as error:
                    return _start_refused(error)
            except KeyboardInterrupt:
                if ctrl_c.gave_up:
                    raise
                print(
                    "interrupted before the analysis started",
                    file=sys.stderr,
                    flush=True,
                )
                return _EXIT_ABORTED
            result = _wait(runner)
        runner.close()  # also delivers events still queued, rows included
        printer.show_header()
        code = _report(result, printer.rows)
        if result.folder is not None:
            print(f"run folder: {result.folder}", flush=True)
        return code
    finally:
        runner.close()


# runs, show, export


def _local(stamp, seconds=False) -> str:
    """A record's UTC time as the machine's local time, to the minute (or second)."""
    try:
        moment = datetime.fromisoformat(stamp).astimezone()
    except TypeError, ValueError:
        return str(stamp or "")
    return moment.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def _runs(data, user, project, to, out) -> int:
    if to is not None and not out:
        raise _CliError("--to needs --out, the file to write")
    data = Path(data)
    datafolder = DataFolder(data)
    bases = [data]
    if user is not None:
        try:
            bases = [datafolder.user(user).folder]
        except LookupError as error:
            raise _CliError(str(error)) from None
    if project is not None:
        if user is None:
            bases = [u.folder for u in datafolder.users()]
        if "/" in project or "\\" in project:
            raise _CliError(
                f"{project!r} is not a project name: a project cannot hold another project."
            )
        bases = [base / folder_name(project) for base in bases]
    found = [run for base in bases for run in datafolder.runs(base)]
    found.sort(key=lambda r: (r.started, r.folder.as_posix()), reverse=True)
    if not found:
        print("No runs.")
        return 0
    cells = [
        (
            _local(run.started),
            run.state,
            plain_text(run.experiment),
            run.name,
            str(run.points),
            run.folder.relative_to(data).as_posix(),
        )
        for run in found
    ]
    widths = [max(len(row[i]) for row in cells) for i in range(5)]
    for row in cells:
        head = [cell.ljust(width) for cell, width in zip(row, widths)]
        print("  ".join([*head, row[5]]).rstrip())
    if to is not None:
        rows = [run.row(relative_to=data) for run in found]
        print(export_module.export_run_list(rows, Path(out), to))
    return 0


def _open(folder) -> StoredRun:
    try:
        return open_run(Path(folder))
    except (FileNotFoundError, RecordFormatError, ValueError) as error:
        raise _CliError(str(error)) from None


def _show(folder) -> int:
    run = _open(folder)
    record = run.record
    found = read_record(record)
    experiment = found.made_by
    bench = found.source if isinstance(found.source, RecordBench) else RecordBench()
    user = record.get("user") or {}
    out = []

    def line(label, text) -> None:
        out.append(f"{label.ljust(12)}{text}".rstrip())

    line("run", run.folder)
    line(
        "experiment",
        f"{experiment.get('name') or experiment.get('entry')}  "
        f"({experiment.get('plugin')} {experiment.get('version')})",
    )
    line("user", user.get("name") or "")
    line("project", record.get("project") or "")
    for label in ("name", "sample", "notes"):
        if record.get(label):
            line(label, _one_line(record[label]))
    line("parameters", "")
    for item in record.get("parameters") or ():
        unit = f" {item['unit']}" if item.get("unit") else ""
        out.append(f"  {item['name']} = {item.get('value')}{unit}")
    if isinstance(found.source, Inputs):
        line("inputs", "")
        for item in found.source.items:
            out.append(f"  {item.name or item.run} ({item.folder})")
    line("roles", "")
    for item in bench.roles:
        where = item["instrument"] + (
            f":{item['channel']}" if item.get("channel") else ""
        )
        out.append(f"  {item['name']} ({item['kind']}): {where}")
    line("instruments", "")
    for item in bench.instruments:
        identity = item.get("identity") or "identity not read"
        out.append(
            f"  {item['name']}: {item['plugin']} {item.get('version') or ''}, "
            f"{item.get('address')}, {_one_line(identity)}".replace(" ,", ",")
        )
    line("started", _local(record.get("started"), seconds=True))
    line("ended", _local(record.get("ended"), seconds=True))
    line("state", record.get("state"))
    if record.get("state") == "interrupted":
        out.append("interrupted: the app stopped before it ended")
    safe = bench.safe
    if safe is True:
        line("safe", "yes: the instruments were left at their safe state")
    elif safe is False:
        why = "; ".join(_one_line(x) for x in bench.not_safe)
        line("safe", f"NO: {why or 'the instruments were not made safe'}")
    else:
        line("safe", "not known")
    if record.get("error"):
        line("error", _one_line(record["error"]))
    table = run.table()
    line("points", table.num_rows)
    printer = _Printer(record["columns"])
    out.append(printer.header)
    for point in table.slice(0, 5).to_pylist():
        cells = ["" if point.get(n) is None else _cell(point[n]) for n in printer.names]
        out.append(printer._line(cells))
    log = run.log()
    if log:
        out.append(f"log (last {min(len(log), 10)} of {len(log)} lines):")
        for entry in log[-10:]:
            out.append(
                f"  {entry.get('time')} {entry.get('level')} {entry.get('source')}: "
                f"{_one_line(entry.get('message'))}"
            )
    print("\n".join(out))
    return 0


def _export(folder, kinds, out) -> int:
    run = _open(folder)
    try:
        written = export_module.export(run, kinds, Path(out) if out else None)
    except ValueError as error:
        raise _CliError(str(error)) from None
    for path in written:
        print(path)
    return 0
