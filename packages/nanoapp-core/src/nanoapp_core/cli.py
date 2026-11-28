"""``python -m nanoapp_core``: list plugins, try a bench, run an experiment."""

from __future__ import annotations

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from nanoapp_sdk.cli import _cell, _CliError, _MIN_WIDTH, _one_line, _Parser, _params

from nanoapp_core import bench as bench_module
from nanoapp_core import plugins as plugins_module
from nanoapp_core.bench import Bench, BenchError
from nanoapp_core.instruments import State
from nanoapp_core.plugins import PluginNotFound
from nanoapp_core.runstate import RunState
from nanoapp_core.session import Event, Refused, RunResult, Session

PROGRAM = "python -m nanoapp_core"
_DEFAULT_PLUGINS = "plugins"
_EXIT_NOT_SAFE = 3
_EXIT_ABORTED = 130


def main(argv=None) -> int:
    """Run one command and return the exit code.

    ``plugins``                 list the plugins found
    ``bench BENCH.toml``        connect every instrument of the bench, show, disconnect
    ``run EXPERIMENT --bench BENCH.toml [--set NAME=VALUE ...] [--accept-no-limits]``
                                run an experiment; Ctrl+C is Stop

    Every command takes ``--plugins DIR`` (repeatable). A command that cannot do its
    job prints one plain message to the error stream, with no traceback, and returns 1.
    """
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        if args.command is None:
            parser.print_help()
            return 1
        folders = [Path(p) for p in args.plugins or [_DEFAULT_PLUGINS]]
        if args.command == "plugins":
            return _plugins(folders)
        if args.command == "bench":
            return _bench(folders, args.bench)
        return _run(
            folders,
            args.experiment,
            args.bench,
            args.assignments,
            args.accept_no_limits,
        )
    except SystemExit as stop:  # --help
        return stop.code if isinstance(stop.code, int) else 0
    except (_CliError, BenchError, Refused) as error:
        print(f"error: {_one_line(error)}", file=sys.stderr)
        return 1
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
    bench.add_argument("bench", metavar="BENCH.toml", help="the bench file")
    run = commands.add_parser(
        "run", parents=[common], help="run an experiment on a bench; Ctrl+C is Stop"
    )
    run.add_argument(
        "experiment", help='a plugin name, or "plugin:module:object" to be exact'
    )
    run.add_argument(
        "--bench", required=True, metavar="BENCH.toml", help="the bench file"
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
        "--accept-no-limits",
        action="store_true",
        help="run although a channel has no limits on this bench",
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
    titles = [f"{entry.kind}: {entry.name}" for entry in plugin.entries]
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


def _bench(folders, path) -> int:
    bench = _load_bench(path)
    if not bench.instruments:
        print(f"no instruments in {path}")
        return 0
    names = list(bench.instruments)
    session = Session(folders, bench, on_event=None)
    try:
        with ThreadPoolExecutor(max_workers=len(names)) as pool:
            statuses = list(pool.map(session.connect, names))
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
                    pool.submit(session.disconnect, name)
    finally:
        session.close()
    connected = all(status.state is State.CONNECTED for status in statuses)
    return 0 if connected else 1


# run


class _Printer:
    """What a run shows: rows on stdout, the rest on stderr. Called from one thread."""

    def __init__(self, columns) -> None:
        self.names = [column["name"] for column in columns]
        headers = [
            f"{c['name']} ({c['unit']})" if c.get("unit") else c["name"]
            for c in columns
        ]
        self.widths = [max(len(header), _MIN_WIDTH) for header in headers]
        self.header = self._line(headers)
        self.rows = 0
        self.progress = sys.stderr.isatty()
        self._lock = threading.Lock()
        self._header_shown = False

    def _line(self, cells) -> str:
        return "  ".join(cell.rjust(width) for cell, width in zip(cells, self.widths))

    def show_header(self) -> None:
        with self._lock:
            if not self._header_shown:
                self._header_shown = True
                print(self.header, flush=True)

    def event(self, event: Event) -> None:
        data = event.data
        if event.kind == "points":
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


def _run(folders, experiment, bench_path, assignments, accept_no_limits) -> int:
    bench = _load_bench(bench_path)
    try:
        entry = plugins_module.resolve(
            plugins_module.find(folders), experiment, "experiment"
        )
    except PluginNotFound as error:
        raise Refused(str(error)) from None
    # `_params` reads the parameter list of an experiment's spec; ours is plain data.
    params = _params(
        SimpleNamespace(parameters=entry.declared["parameters"]), assignments
    )
    printer = _Printer(entry.declared["columns"])
    session = Session(folders, bench, on_event=printer.event)
    try:
        try:
            session.start(experiment, params, accept_no_limits=accept_no_limits)
        except KeyboardInterrupt:
            print("interrupted before the run started", file=sys.stderr, flush=True)
            return _EXIT_ABORTED
        result = _wait(session)
        session.close()  # also delivers the events still queued, rows included
        printer.show_header()
        return _report(result, printer.rows)
    finally:
        session.close()


def _wait(session: Session) -> RunResult:
    """Wait for the end of the run. Ctrl+C is Stop: the first asks, the rest only say."""
    stopping = False
    while True:
        try:
            result = session.wait(0.1)
            if result is not None:
                return result
        except KeyboardInterrupt:
            if not stopping:
                stopping = True
                session.stop()
            else:
                print(
                    "still bringing the instruments to their safe state",
                    file=sys.stderr,
                    flush=True,
                )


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
