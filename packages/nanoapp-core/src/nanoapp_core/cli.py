"""``python -m nanoapp_core``: list plugins, try a set of instruments, run an experiment."""

from __future__ import annotations

import hashlib
import os
import re
import signal
import sys
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from nanoapp_sdk.tooling.cli import (
    MIN_WIDTH,
    cell_text,
    CliError,
    convert_text,
    one_line,
    params_from,
    Parser,
)

from nanoapp_core import analyses, environments
from nanoapp_core.instrument_files import (
    InstrumentSet,
    InstrumentsError,
    Composed,
    compose,
    load,
    load_instruments,
)
from nanoapp_core.create import EXAMPLES, create
from nanoapp_core.datafolder import DataFolder, User
from nanoapp_core.errors import Refused, StoppedBeforeStart
from nanoapp_core.export import LIST_KINDS, after_run, export, export_run_list
from nanoapp_core.instruments import State
from nanoapp_core.names import folder_name, plain_text, system_folders
from nanoapp_core.plugins import PluginNotFound, find, resolve
from nanoapp_core.problems import reason_text, sentence
from nanoapp_core.record import (
    InstrumentsSnapshot,
    Inputs,
    RecordFormatError,
    read_record,
)
from nanoapp_core.runcontrol import Guard
from nanoapp_core.runner import Event, Pick, Runner, SaveTo, _channel_text, _offered
from nanoapp_core.runstate import RunResult, RunState
from nanoapp_core.service import Service
from nanoapp_core.settings import instruments_path, plugin_folders
from nanoapp_core.table import StoredRun, open_run
from nanoapp_core.wiring import from_table, load_connections, resolve_roles
from nanoapp_sdk.problem import Problem


class _Usage(CliError):
    """The command line asks for something it did not give: exit 2."""


PROGRAM = "python -m nanoapp_core"
_DEFAULT_PLUGINS = "plugins"
_EXIT_USAGE = 2
_EXIT_NOT_SAFE = 3
_EXIT_STOPPED = 130


def utf8_streams() -> None:
    """For a program's start. Names carry any character (a run folder is named "Mean current ·
    2 runs") and a pipe on Windows takes the ANSI code page: say UTF-8, never lose or break a name.
    A windowed program started without a console has no streams: what it says goes nowhere."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        elif hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(
    argv=None,
    *,
    plugins: Sequence[Path] | None = None,
    program: str = PROGRAM,
    epilog: str = "",
) -> int:
    """Run one command and return the exit code.

    ``plugins`` are the caller's plugin folders, looked in without ``--plugins``; ``program`` is
    what the help calls this program and ``epilog`` what it says last.

    ``new``                     list the examples
    ``new EXAMPLE NAME [--to FOLDER]``
                                make a plugin from an example (without ``--to`` in the user's
                                plugins folder) and prepare it there
    ``plugins``                 list the plugins found
    ``instruments INSTRUMENTS.toml``        connect every instrument of the instruments, show, disconnect
    ``instruments --data DIR --user NAME --project PROJECT [--settings DIR]``
                                the same on the instruments of this PC's instruments (in the
                                settings folder) and the project's channels and limits
    ``run EXPERIMENT --instruments INSTRUMENTS.toml [--set NAME=VALUE ...] [--accept-no-limits]``
                                run an experiment; Ctrl+C is Stop
    ``run EXPERIMENT --data DIR --user NAME --project PROJECT [--settings DIR] [--set ...]``
                                run on the composed instruments, saved in the data folder, then
                                exported (``--name T``, ``--sample T`` and ``--notes T`` go
                                in the record); without ``--instruments`` the instruments are this PC's
                                ``instruments.toml`` and the project's ``connections.toml``
    ``analyse ANALYSIS RUN_FOLDER... [--set NAME=VALUE ...] [--map INPUT=COLUMN ...] [--name T]``
        run an analysis on stored runs (no instruments, no instrument), saved in the
        project of the first run; Ctrl+C is Stop
    ``runs --data DIR [--user NAME] [--project PROJECT] [--to csv|feather --out FILE]``
                                list the runs, newest first
    ``show RUN_FOLDER``         the record, the first points and the end of the log
    ``export RUN_FOLDER --to KIND [--to KIND ...] [--out DIR]``
                                write the points as csv, feather or png

    ``plugins``, ``instruments`` and ``run`` take ``--plugins DIR`` (repeatable); ``--instruments`` and
    ``INSTRUMENTS.toml`` are one file with everything in it. ``--settings`` defaults to the
    system's settings folder for NanoApp. A command
    that cannot do its job prints one plain message to the error stream, with no
    traceback, and returns 1 (2 when ``run --data`` lacks ``--user`` or ``--project``).
    """
    parser = _parser(program, epilog, plugins is not None)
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
        if args.command == "new":
            return _new(args.example, args.name, args.to, plugins)
        given = [_DEFAULT_PLUGINS] if plugins is None else plugins
        folders = [Path(p) for p in args.plugins or given]
        if args.command == "plugins":
            return _plugins(folders)
        if args.command == "instruments":
            return _instruments_command(
                folders,
                args.instruments,
                args.data,
                args.user,
                args.project,
                args.settings,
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
            args.instruments,
            args.assignments,
            args.accept_no_limits,
            picks=args.pick,
            role_settings=args.setting,
            at_ends=args.at_end,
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
    except (CliError, InstrumentsError, Refused) as error:
        print(f"error: {one_line(error)}", file=sys.stderr)
        return _EXIT_USAGE if isinstance(error, _Usage) else 1
    except KeyboardInterrupt:
        return _EXIT_STOPPED


def _parser(
    program: str = PROGRAM, epilog: str = "", own_folders: bool = False
) -> Parser:
    parser = Parser(
        prog=program,
        description="Work with NanoApp plugins and sets of instruments.",
        epilog=epilog,
    )
    looked = "the folders the app looks in" if own_folders else _DEFAULT_PLUGINS
    common = Parser(add_help=False)
    common.add_argument(
        "--plugins",
        action="append",
        metavar="DIR",
        help=f"a folder of plugins (repeatable; default: {looked})",
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    new = commands.add_parser(
        "new", help="make a plugin from an example; alone, list the examples"
    )
    new.add_argument("example", nargs="?", choices=[e.id for e in EXAMPLES])
    new.add_argument("name", nargs="?", help="the plugin's name, as it is shown")
    new.add_argument(
        "--to",
        metavar="FOLDER",
        help="the folder to make it in (default: the user's plugins folder)",
    )
    commands.add_parser("plugins", parents=[common], help="list the plugins found")
    instruments = commands.add_parser(
        "instruments",
        parents=[common],
        help="connect every instrument of a set of instruments, show how it went, disconnect",
    )
    instruments.add_argument(
        "instruments",
        nargs="?",
        metavar="INSTRUMENTS.toml",
        help="the instruments file (or give --data, --user and --project)",
    )
    instruments.add_argument(
        "--data", metavar="DIR", help="the data folder: use a project's instruments"
    )
    instruments.add_argument("--user", help="with --data: the user")
    instruments.add_argument("--project", help='with --data: the project, e.g. "FETs"')
    instruments.add_argument(
        "--settings",
        metavar="DIR",
        help="the settings folder holding instruments.toml (default: the system's)",
    )
    run = commands.add_parser(
        "run",
        parents=[common],
        help="run an experiment on a set of instruments; Ctrl+C is Stop",
    )
    run.add_argument(
        "experiment", help='a plugin name, or "plugin:module:object" to be exact'
    )
    run.add_argument(
        "--instruments",
        metavar="INSTRUMENTS.toml",
        help="one instruments file; without it, --data uses this PC's instruments.toml and the "
        "project's connections.toml",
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
        help="the instruments channels a role uses, in run order (a list role takes several, "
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
        "--at-end",
        action="append",
        default=[],
        metavar="ROLE[i]=zero|keep",
        help="how the i-th channel picked for a role ends (repeatable)",
    )
    run.add_argument(
        "--accept-no-limits",
        action="store_true",
        help="run although a channel has no limits on these instruments",
    )
    run.add_argument(
        "--data", metavar="DIR", help="the data folder: save the run in it"
    )
    run.add_argument(
        "--settings",
        metavar="DIR",
        help="with --data and no --instruments: the settings folder holding instruments.toml "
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
    runs.add_argument("--to", choices=LIST_KINDS, help="write the list to a file")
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


# new


def _new(example, shown, to, plugins) -> int:
    if example is None:
        for one in EXAMPLES:
            print(f"{one.id:<15}{one.kind:<12}{one.sentence['en']}")
        print('make one with: new EXAMPLE "NAME" [--to FOLDER]')
        return 0
    if shown is None:
        raise CliError(f'give the new plugin a name: new {example} "NAME"')
    settings = system_folders().settings
    # absolute: uv is run inside the new folder
    parent = Path(to or settings / "plugins").resolve()
    if not to:
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            detail = {"folder": str(parent), "detail": error.strerror or str(error)}
            raise Refused(Problem("cannot-create", detail)) from None
    looked = plugin_folders(settings, None) if plugins is None else plugins
    folder = create(example, shown, parent, taken=[p.name for p in find(looked)])
    print(f"created {folder}; preparing its environment", flush=True)
    try:
        environments.lock(folder.name, folder)
        environments.ensure(folder.name, folder)
    except (environments.EnvironmentProblem, OSError) as error:
        print(
            f"error: the files are made, but it could not be prepared: {one_line(error)}",
            file=sys.stderr,
        )
        return 1
    print("ready")
    return 0


# plugins


def _plugins(folders) -> int:
    found = find(folders)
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
            lines = [f"problem: {one_line(sentence(plugin.problem))}"]
        else:
            lines = _entry_lines(plugin)
        # a plugin with several entries goes on: one entry per line, under the first
        for number, text in enumerate(lines or [""]):
            prefix = head if number == 0 else " " * len(head)
            print((prefix + text).rstrip())
        for text in plugin.warnings:
            print(f"warning: {one_line(sentence(text))}", file=sys.stderr)
        for text in plugin.notes:
            print(f"note: {one_line(sentence(text))}")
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


# instruments


def _load_instruments(path) -> InstrumentSet:
    return load(Path(path))


def _compose(
    datafolder, found, project, settings, folders=(), entry=None, picked=None
) -> Composed:
    """This PC's instruments, with ``entry``'s roles on the channels chosen for them in
    ``project``: by its table for the experiment, the ``picked`` roles left out, else (no
    table) by label match or the user's last choice.
    ``found`` is the user, None when there is none yet (then no choice is saved)."""
    folder = Path(settings) if settings else system_folders().settings
    instruments = load_instruments(instruments_path(folder))
    picked = picked or {}
    roles = {}
    if entry is not None:
        saved, last = None, {}
        experiment = f"{entry.plugin}:{entry.ref}"
        if found is not None:
            try:
                path = datafolder.connections_path(found, project)
            except ValueError as error:
                raise CliError(str(error)) from None
            saved = load_connections(path).get(experiment)
            last = found.settings.last_channels.get(experiment, {})
        if saved is None:
            chosen = resolve_roles(
                entry.spec.roles, instruments, find(folders), {}, last
            )
            roles = {name: choice.channel for name, choice in chosen.items()}
        else:
            try:
                roles = from_table(
                    entry.spec.roles, instruments, find(folders), saved, picked
                )
            except ValueError as error:
                raise CliError(str(error)) from None
            # what `--pick` names is offered to the run too, in the table or not
            for item in entry.spec.roles:
                if channels := picked.get(item.name):
                    many = item.shape == "list"
                    roles[item.name] = channels if many else channels[0]
    return compose(instruments, roles)


def _instruments_command(folders, path, data, user, project, settings) -> int:
    if path is not None:
        return _instruments(folders, _load_instruments(path), path)
    if data is None:
        raise CliError("give INSTRUMENTS.toml, or --data with --user and --project")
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
    return _instruments(folders, composed.instruments, "the instruments of this PC")


def _instruments(folders, instruments, label) -> int:
    if not instruments.instruments:
        print(f"no instruments in {label}")
        return 0
    names = list(instruments.instruments)
    runner = Runner(folders, instruments, on_event=None)
    try:
        with ThreadPoolExecutor(max_workers=len(names)) as pool:
            statuses = list(pool.map(runner.connect, names))
            rows = []
            for name, status in zip(names, statuses):
                instrument = instruments.instruments[name]
                if status.state is State.CONNECTED:
                    rest = status.identity or ""
                else:
                    rest = reason_text(status.reason or "")
                rows.append(
                    (
                        name,
                        instrument.driver,
                        instrument.address,
                        status.state.value,
                        one_line(rest),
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

    def __init__(self, columns, channels: Sequence[str] = ()) -> None:
        self.channels = list(channels)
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
        self.widths = [max(len(header), MIN_WIDTH) for header in headers]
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
        # said once the run is accepted (a refusal is one error line), ahead of all it does
        for line in self.channels:
            print(line, file=sys.stderr, flush=True)
        self.channels = []
        if event.kind == "layout":
            with self._lock:
                if not self._header_shown:
                    self.set_columns(data["columns"])
        elif event.kind == "points":
            self.show_header()
            for point in data["points"]:
                cells = [cell_text(point.get(name, "")) for name in self.names]
                print(self._line(cells), flush=True)
                self.rows += 1
        elif event.kind == "log":
            print(f"log: {data['source']}: {data['text']}", file=sys.stderr, flush=True)
        elif event.kind == "warning":
            print(f"warning: {one_line(data['text'])}", file=sys.stderr, flush=True)
        elif event.kind == "progress" and self.progress:
            print(f"[{data['done']}/{data['total']}]", file=sys.stderr, flush=True)
        elif event.kind == "run":
            print(f"run: {data['state']}", file=sys.stderr, flush=True)


def _files(spec, assignments) -> tuple[dict, list]:
    """`(file parameters, the other assignments)`: `--set NAME=@PATH` reads a file."""
    kinds = {p.name: p.type for p in spec.parameters}
    files, rest = {}, []
    for item in assignments:
        name, equals, text = item.partition("=")
        if kinds.get(name) != "file":
            rest.append(item)
            continue
        if not (equals and text.startswith("@") and len(text) > 1):
            raise CliError(f"parameter '{name}' is a file: use --set {name}=@PATH")
        path = Path(text[1:])
        try:
            data = path.read_bytes()
        except OSError as error:
            raise CliError(f"cannot read {path}: {error.strerror or error}") from None
        files[name] = {
            "name": path.name,
            "data": data,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    return files, rest


_WHERE = re.compile(r"(\w+)(?:\[(\d+)\])?")


def _declared(decls, name: str) -> None:
    if name not in decls:
        raise CliError(
            f"unknown role '{name}'; roles are: {', '.join(decls) or 'none'}"
        )


def _place(text: str, what: str, decls) -> tuple[str, int | None]:
    """The declared role and index a `role` or `role[i]` option names; a list role needs one."""
    found = _WHERE.fullmatch(text)
    if found is None:
        raise CliError(f"{what}: '{text}' is not role or role[i]")
    name = found[1]
    _declared(decls, name)
    index = None if found[2] is None else int(found[2])
    if decls[name].shape == "list" and index is None:
        raise CliError(
            f"{what}: '{name}' takes several channels; give an index: {name}[0]"
        )
    return name, index


def _channel_lines(entry, instruments, roles) -> list[str]:
    """Which channel plays each role of the run, a line each (a role with none says so): the
    ones `--pick` names, else the instruments'."""
    asked = roles or {}
    lines = []
    for item in entry.spec.roles:
        if item.name in asked:
            given = asked[item.name]
            picks = given if isinstance(given, (tuple, list)) else (given,)
            found = [p.channel for p in picks if p is not None]
        elif item.name in instruments.lists:
            found = [_channel_text(*at) for at in instruments.lists[item.name]]
        else:
            one = instruments.roles.get(item.name)
            found = [_channel_text(*one)] if one else []
        lines.append(f"{item.name}: {', '.join(found) or 'none'}")
    return lines


def _picked(picks) -> dict[str, list[str]]:
    """The channels each role's `--pick` names, in order."""
    channels: dict[str, list[str]] = {}
    for item in picks:
        name, equals, text = item.partition("=")
        if not equals:
            raise CliError(f"--pick needs role=instrument:channel; got '{item}'")
        channels.setdefault(name, []).extend(c for c in text.split(",") if c)
    return channels


def _roles_of(entry, instruments, picks, role_settings, at_ends):
    """The request's `roles` from `--pick`, `--setting` and `--at-end`; None without any.
    `--pick role=` leaves an optional role empty (a list role: no picks; refused for a role
    that takes one); `--setting` and `--at-end` on a list role name the pick: `role[i]`."""
    if not (picks or role_settings or at_ends):
        return None
    decls = {item.name: item for item in entry.spec.roles}
    channels = _picked(picks)
    for name in channels:
        _declared(decls, name)
    asked = set(channels)  # the roles a --pick names, even with no channel
    extra: dict[str, dict[int, dict]] = {}  # role -> index -> {"settings", "at_end"}
    for item in role_settings:
        left, equals, text = item.partition("=")
        where, dot, setting = left.partition(".")
        if not (equals and dot and setting):
            raise CliError(f"--setting needs role[i].name=value; got '{item}'")
        name, index = _place(where, "--setting", decls)
        role = decls[name]
        spec = next((s for s in role.settings if s.name == setting), None)
        if spec is None:
            known = ", ".join(s.name for s in role.settings) or "none"
            raise CliError(
                f"'{name}' has no setting '{setting}'; its settings: {known}"
            )
        slot = extra.setdefault(name, {}).setdefault(index or 0, {})
        slot.setdefault("settings", {})[setting] = convert_text(spec, text)
        channels.setdefault(name, [])
    for item in at_ends:
        where, equals, text = item.partition("=")
        name, index = _place(where, "--at-end", decls)
        if not (equals and text in ("zero", "keep")):
            raise CliError(f"--at-end needs role[i]=zero|keep; got '{item}'")
        extra.setdefault(name, {}).setdefault(index or 0, {})["at_end"] = text
        channels.setdefault(name, [])
    roles: dict = {}
    for name, chosen in channels.items():
        role = decls[name]
        if not chosen and name in asked:  # `--pick role=`: left empty
            if name in extra:
                raise CliError(f"'{name}' is left empty; it takes no setting or at_end")
            if role.shape == "one":
                raise CliError(
                    f"--pick {name}= leaves '{name}' empty; it needs a channel"
                )
            roles[name] = () if role.shape == "list" else None
            continue
        if not chosen:  # settings or at_end only: the instruments' own channels
            chosen = [_channel_text(*target) for target in _offered(role, instruments)]
        for index in extra.get(name, {}):
            if index >= len(chosen):
                raise CliError(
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
            raise CliError(f"role '{name}' takes one channel; got {len(made)}")
        else:
            roles[name] = made[0]
    return roles


def _run(
    folders,
    experiment,
    instruments_path,
    assignments,
    accept_no_limits,
    *,
    picks=(),
    role_settings=(),
    at_ends=(),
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
    if instruments_path is None and datafolder is None:
        raise CliError("--instruments required unless --data given")
    try:
        entry = resolve(find(folders), experiment, "experiment")
    except PluginNotFound as error:
        raise Refused(str(error)) from None
    composed = None
    if instruments_path is not None:
        instruments = _load_instruments(instruments_path)
    else:
        composed = _compose(
            datafolder, found, project, settings, folders, entry, _picked(picks)
        )
        instruments = composed.instruments
    if composed is not None:
        for item in entry.spec.roles:
            if item.name in composed.missing:
                raise Refused(
                    f"{item.name} is bound to {composed.missing[item.name]}, "
                    f"which this PC does not have"
                )
    spec = entry.spec
    files, assignments = _files(spec, assignments)
    params = {**params_from(spec, assignments), **files}
    roles = _roles_of(entry, instruments, picks, role_settings, at_ends)
    save = None
    if datafolder is not None:
        if found is None:
            found = datafolder.create_user(user)
        found = datafolder.use(found)
        try:
            folder = datafolder.project_folder(found, project)
        except ValueError as error:
            raise CliError(str(error)) from None
        save = SaveTo(
            folder,
            {"folder": found.folder.name, "name": found.settings.name},
            project,
            name,
            sample,
            notes,
        )
    channels = _channel_lines(entry, instruments, roles)
    printer = _Printer([c.to_data() for c in entry.spec.columns], channels)
    runner = Runner(folders, instruments, on_event=printer.event)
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
                    return _EXIT_STOPPED
                result = _wait(runner)
            except KeyboardInterrupt:  # the third Ctrl+C: the user gave up waiting
                gave_up = True
                print(
                    "gave up: the instruments are NOT confirmed at their safe state; each "
                    "driver makes its own channels safe when its input closes",
                    file=sys.stderr,
                    flush=True,
                )
                return _EXIT_STOPPED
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
        self._thread: Service | None = None
        self.gave_up = False

    def __enter__(self) -> "_CtrlC":
        if threading.current_thread() is not threading.main_thread():
            return self
        old = signal.getsignal(signal.SIGINT)
        if old is signal.SIG_IGN:
            return self
        self._old = old if old is not None else signal.default_int_handler
        signal.signal(signal.SIGINT, self._handler)
        self._thread = Service(self._watch, name="cli-ctrl-c")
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
        return _EXIT_STOPPED
    said = "; ".join(
        f"{item['field'] or 'request'}: {item['message']}" for item in error.problems
    )
    text = f"{error}: {said}" if said else str(error)
    print(f"error: {one_line(text)}", file=sys.stderr, flush=True)
    result = error.run_result
    if error.not_safe_unknown:
        print("NOT SAFE: the state of the instruments is not known", file=sys.stderr)
        return _EXIT_NOT_SAFE
    if result is None:
        return 1
    if result.safe and not result.not_safe:
        print("the instruments are at their safe state", file=sys.stderr, flush=True)
        return 1
    why = "; ".join(one_line(item) for item in result.not_safe)
    print(f"NOT SAFE: {why or 'the instruments were not made safe'}", file=sys.stderr)
    return _EXIT_NOT_SAFE


def _warn(text: str) -> None:
    print(f"warning: {text}", file=sys.stderr, flush=True)


def _after_save(folder: Path, user: User) -> None:
    """Export what the user's settings asks for, then say where everything is.

    An export that fails is printed and logged; it never changes the exit code.
    """
    print(f"run folder: {folder}", flush=True)
    written, problems = after_run(folder, user.settings.export_after_run)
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
    elif state is RunState.STOPPED:
        text = f"stopped: {rows} points"
        if safe:
            text += "; the instruments are at their safe state"
    else:
        text = f"failed: {one_line(result.error or 'no reason given')}"
    print(text, file=sys.stderr, flush=True)
    if not safe:
        why = "; ".join(one_line(item) for item in result.not_safe)
        print(
            f"NOT SAFE: {why or 'the instruments were not made safe'}", file=sys.stderr
        )
        return _EXIT_NOT_SAFE
    if state is RunState.DONE:
        return 0
    return _EXIT_STOPPED if state is RunState.STOPPED else 1


# analyse


def _analyse(folders, analysis, run_folders, assignments, maps, name) -> int:
    try:
        entry = resolve(find(folders), analysis, "analysis")
    except PluginNotFound as error:
        raise Refused(str(error)) from None
    spec = entry.spec
    files, assignments = _files(spec, assignments)
    params = {**params_from(spec, assignments), **files}
    mapping = {}
    for item in maps:
        column, equals, source = item.partition("=")
        if not (equals and column and source):
            raise CliError(f"--map needs input=column; got '{item}'")
        mapping[column] = source
    printer = _Printer([c.to_data() for c in entry.spec.columns])
    runner = Runner(folders, InstrumentSet({}, {}), on_event=printer.event)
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
                    raise CliError(str(error)) from None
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
                return _EXIT_STOPPED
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
        raise CliError("--to needs --out, the file to write")
    data = Path(data)
    datafolder = DataFolder(data)
    bases = [data]
    if user is not None:
        try:
            bases = [datafolder.user(user).folder]
        except LookupError as error:
            raise CliError(str(error)) from None
    if project is not None:
        if user is None:
            bases = [u.folder for u in datafolder.users()]
        if "/" in project or "\\" in project:
            raise CliError(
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
        print(export_run_list(rows, Path(out), to))
    return 0


def _open(folder) -> StoredRun:
    try:
        return open_run(Path(folder))
    except (FileNotFoundError, RecordFormatError, ValueError) as error:
        raise CliError(str(error)) from None


def _show(folder) -> int:
    run = _open(folder)
    record = run.record
    found = read_record(record)
    experiment = found.made_by
    instruments = (
        found.source
        if isinstance(found.source, InstrumentsSnapshot)
        else InstrumentsSnapshot()
    )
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
            line(label, one_line(record[label]))
    line("parameters", "")
    for item in record.get("parameters") or ():
        unit = f" {item['unit']}" if item.get("unit") else ""
        out.append(f"  {item['name']} = {item.get('value')}{unit}")
    if isinstance(found.source, Inputs):
        line("inputs", "")
        for item in found.source.items:
            out.append(f"  {item.name or item.run} ({item.folder})")
    line("roles", "")
    for item in instruments.roles:
        where = item["instrument"] + (
            f":{item['channel']}" if item.get("channel") else ""
        )
        out.append(f"  {item['name']} ({item['kind']}): {where}")
    line("instruments", "")
    for item in instruments.instruments:
        identity = item.get("identity") or "identity not read"
        out.append(
            f"  {item['name']}: {item['plugin']} {item.get('version') or ''}, "
            f"{item.get('address')}, {one_line(identity)}".replace(" ,", ",")
        )
    line("started", _local(record.get("started"), seconds=True))
    line("ended", _local(record.get("ended"), seconds=True))
    line("state", record.get("state"))
    if record.get("state") == "interrupted":
        out.append("interrupted: its ending was never written")
    safe = instruments.safe
    if safe is True:
        line("safe", "yes: the instruments were left at their safe state")
    elif safe is False:
        why = "; ".join(one_line(x) for x in instruments.not_safe)
        line("safe", f"NO: {why or 'the instruments were not made safe'}")
    else:
        line("safe", "not known")
    if record.get("error"):
        line("error", one_line(record["error"]))
    table = run.table()
    line("points", table.num_rows)
    printer = _Printer(record["columns"])
    out.append(printer.header)
    for point in table.slice(0, 5).to_pylist():
        cells = [
            "" if point.get(n) is None else cell_text(point[n]) for n in printer.names
        ]
        out.append(printer._line(cells))
    log = run.log()
    if log:
        out.append(f"log (last {min(len(log), 10)} of {len(log)} lines):")
        for entry in log[-10:]:
            out.append(
                f"  {entry.get('time')} {entry.get('level')} {entry.get('source')}: "
                f"{one_line(entry.get('message'))}"
            )
    print("\n".join(out))
    return 0


def _export(folder, kinds, out) -> int:
    run = _open(folder)
    try:
        written = export(run, kinds, Path(out) if out else None)
    except ValueError as error:
        raise CliError(str(error)) from None
    for path in written:
        print(path)
    return 0
