"""One run of an experiment through real worker processes: the session.

The session is the single object a command line (or a window) talks to. It checks a
request against the manifests and the bench, connects the instruments the run uses, starts
a new experiment worker for the run, carries the experiment's calls to the drivers, turns
what the workers tell into events, and always makes the instruments safe at the end.
Nothing of a plugin is imported here.
"""

import importlib.metadata
import platform
import queue
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.params import check_values
from nanoapp_sdk._protocol import RemoteError

from nanoapp_core import environments, names, plugins, table
from nanoapp_core.bench import Bench
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.instruments import InstrumentLost, Instruments, State, Status
from nanoapp_core.plugins import Plugin, PluginNotFound
from nanoapp_core.record import RecordError, RecordWriter, local_offset, now_iso
from nanoapp_core.runstate import (
    FINAL,
    Change,
    IllegalTransition,
    RunMachine,
    RunState,
)
from nanoapp_core.worker import (
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    worker_command,
)

__all__ = [
    "Event",
    "Refused",
    "RunResult",
    "SaveTo",
    "Session",
    "Settings",
    "StoppedBeforeStart",
]

_STARTED_WAIT = 5.0  # longest the end of a run waits for its start to be recorded
_FINAL_WAIT = 5.0  # longest it waits for the final change to reach the events
_CLOSE_WAIT = 60.0  # longest `close` waits for an active run to end
_STDERR_LINES = 5
_SETTLE_TRIES = 50  # most times a Ctrl+C may bring `start` back into its safe path


class Refused(Exception):
    """A request the session did not carry out; the message is one plain sentence."""


class StoppedBeforeStart(Refused):
    """A Stop came while `start` was still checking or connecting: nothing began, nothing is held."""


@dataclass(frozen=True)
class Event:
    """Something that happened; `run` is the run it belongs to, if any."""

    kind: str  # "instrument", "run", "points", "progress", "log", "held", "warning"
    run: str | None
    data: Mapping[str, object]


@dataclass(frozen=True)
class Settings:
    hello_timeout: float = 20.0
    stop_grace: float = 5.0  # how long an experiment may ignore Stop before its kill
    env: Mapping[str, object] = field(default_factory=dict)  # for environments.ensure


@dataclass(frozen=True)
class RunResult:
    run: str
    state: RunState
    error: str | None
    error_detail: Mapping | None
    safe: bool
    not_safe: tuple[str, ...]
    folder: Path | None = None  # the run folder, when the run was saved


@dataclass(frozen=True)
class SaveTo:
    """Where and as whom a run is saved: its folder is made inside `group`."""

    group: Path  # the experiment-group folder; made (with parents) if missing
    user: Mapping[str, str] = field(
        default_factory=dict
    )  # {"folder": ..., "name": ...}
    group_name: str = ""  # the group as shown, e.g. "Graphene FETs/2026"
    name: str = ""
    sample: str = ""
    notes: str = ""


_CORE_ERRORS = ("WorkerDied", "ProtocolError", "RecordError")


class _Run:
    """Everything the session knows about one run."""

    def __init__(
        self,
        run_id: str,
        roles: Mapping[str, tuple[str, str | None]],
        used: Sequence[str],
    ) -> None:
        self.id = run_id
        self.roles = dict(roles)  # experiment argument -> (instrument, channel)
        self.used = list(used)  # instruments, in bench order
        self.machine: RunMachine
        self.worker: WorkerProcess | None = None
        self.live = False  # the experiment accepted its start
        self.started = threading.Event()  # ... and the machine knows it
        self.ending = False  # the end of the body was claimed (guarded by session lock)
        self.lost: str | None = None  # an instrument was lost during the run
        self.lost_names: dict[str, str] = {}  # instrument -> why it stopped answering
        self.bindings: dict[
            str, list[dict]
        ] = {}  # instrument -> its run.begin bindings
        self.overdue = False  # the experiment ignored Stop and was killed
        self.timer: threading.Timer | None = None
        self.detail: Mapping | None = None
        self.final: Change | None = None
        self.final_seen = threading.Event()
        self.result: RunResult | None = None
        self.finished = threading.Event()
        self.folder: Path | None = None  # set when the run is saved
        self.writer: RecordWriter | None = None
        self.instrument_rows: list[dict] = []  # the record's `instruments`
        self.save_error: str | None = None  # the data could not be written
        self.record_lock = threading.Lock()  # never held with the session lock
        self.record_closed = False
        self.begun: list[str] = []  # instruments whose run.begin was answered, in order
        self.beginning: str | None = (
            None  # the one whose run.begin was sent, unanswered
        )
        self.held = False  # the instruments are held for this run
        self.abandon = False  # the end was forced: kill the experiment before `safe`
        self.finisher: threading.Thread | None = None

    def touched(self) -> list[str]:
        """Instruments that may have a run in their driver: those begun, then the one in flight."""
        names = list(self.begun)
        beginning = self.beginning
        if beginning is not None and beginning not in names:
            names.append(beginning)
        return names

    def armed(self) -> bool:
        """An instrument's run.begin was sent, or the experiment's process exists: the safe
        path is the only way out."""
        return bool(self.begun) or self.beginning is not None or self.worker is not None


class Session:
    """Runs one experiment at a time on the bench. Methods may be called from any thread.

    Events reach `on_event` one at a time, in order, on one thread of the session; an
    exception in `on_event` is swallowed.
    """

    def __init__(
        self,
        plugin_folders: Sequence[Path],
        bench: Bench,
        *,
        on_event: Callable[[Event], None] | None = None,
        settings: Settings = Settings(),
    ) -> None:
        self._bench = bench
        self._settings = settings
        self._on_event = on_event
        self.plugins: list[Plugin] = plugins.find(plugin_folders)
        self._lock = threading.Lock()  # the fields below; never held across a call out
        self._run: _Run | None = None  # the current run, or the last one
        self._starting = False  # a start is in its checks and nothing else exists yet
        self._closed = False
        self._stop_early = False  # a Stop came while a start was still checking
        self._events: queue.SimpleQueue[Event | None] = queue.SimpleQueue()
        self._sealed = False
        self._recording: _Run | None = None  # the run whose events are written
        self._folder: Path | None = None  # folder of the current or last run
        self._dispatcher = threading.Thread(
            target=self._dispatch, name="session-events", daemon=True
        )
        self._dispatcher.start()
        self._instruments = Instruments(
            bench,
            self.plugins,
            on_change=self._instrument_changed,
            on_notice=lambda name, method, params: self._notice(name, method, params),
            on_log=self._driver_stderr,
            hello_timeout=settings.hello_timeout,
            env=settings.env,
        )

    # events

    def _emit(self, kind: str, run: str | None, **data: object) -> None:
        if run is not None:
            self._record_event(kind, run, data)
        if not self._sealed:
            self._events.put(Event(kind, run, data))

    def _dispatch(self) -> None:
        while True:
            event = self._events.get()
            if event is None:
                return
            if self._on_event is not None:
                try:
                    self._on_event(event)
                except Exception:
                    pass

    def _instrument_changed(self, status: Status) -> None:
        self._emit(
            "instrument",
            None,
            name=status.name,
            state=status.state.value,
            reason=status.reason,
            identity=status.identity,
        )

    def _active_id(self, instrument: str | None = None) -> str | None:
        """The id of the active run, if it uses `instrument` (or any, when None)."""
        run = self._run
        if run is None or run.finished.is_set():
            return None
        if instrument is not None and instrument not in run.used:
            return None
        return run.id

    def _driver_stderr(self, name: str, line: str) -> None:
        self._emit("log", self._active_id(name), source=name, text=line)

    def _notice(self, source: str | None, method: str, params: dict) -> None:
        """A notice of a worker: `source` is an instrument name, None for the experiment."""
        run = self._run
        if run is None or params.get("run") != run.id or run.finished.is_set():
            return  # another run's, or none
        label = "experiment" if source is None else source
        if method == "run.log":
            self._emit("log", run.id, source=label, text=params.get("text"))
        elif method == "run.held":
            self._emit("held", run.id, source=label, held=params.get("held"))
        elif source is not None:
            return  # a driver says no more than that
        elif method == "run.points":
            self._emit("points", run.id, points=list(params.get("points") or []))
        elif method == "run.progress":
            self._emit(
                "progress", run.id, done=params.get("done"), total=params.get("total")
            )
        elif method == "run.state":
            self._notice_state(run, params.get("state"), params.get("error"))

    # instruments

    def instruments(self) -> dict[str, Status]:
        return self._instruments.all()

    def connect(self, name: str) -> Status:
        return self._instruments.connect(name)

    def disconnect(self, name: str) -> None:
        run = self._run
        if run is not None and not run.finished.is_set() and name in run.used:
            raise Refused(f"Instrument {name} is in use by the active run.")
        self._instruments.disconnect(name)

    # start

    def start(
        self,
        experiment: str,
        params: Mapping[str, object] | None = None,
        *,
        accept_no_limits: bool = False,
        save: SaveTo | None = None,
    ) -> str:
        with self._lock:
            if self._closed:
                raise Refused("The session is closed.")
            active = self._run is not None and not self._run.finished.is_set()
            if active or self._starting:
                raise Refused("A run is already active; one run at a time.")
            self._starting = True
            self._stop_early = False
        previous = self._run
        pending: _Run | None = None
        ctx: dict[str, bool] = {}  # over: start() is settled; again: Ctrl+C came again
        try:
            entry, roles, used, values = self._check(
                experiment, params, accept_no_limits
            )
            pending = _Run(uuid.uuid4().hex[:12], roles, used)
            with self._lock:
                self._folder = None
            if save is not None:
                missing = (
                    self._bench.without_limits(
                        [name for name, (_, channel) in roles.items() if channel]
                    )
                    if accept_no_limits
                    else []
                )
                self._open_record(pending, save, entry, values, missing)
            self._connect_used(used)
            self._record_instruments(pending)
            run = self._begin(pending, entry, values)
            with self._lock:
                self._starting = False
                ctx["over"] = True
            return run.id
        except BaseException as exc:
            # One way out, whatever came and whenever (see `_settle`). A Ctrl+C that lands
            # inside it, or after `_begin` returned, only brings us back here.
            outcome: str | BaseException = exc
            for _ in range(_SETTLE_TRIES):
                try:
                    outcome = self._settle(exc, pending, previous, ctx)
                    break
                except KeyboardInterrupt:
                    ctx["again"] = True
            if isinstance(outcome, str):
                return outcome
            if outcome is exc:
                raise
            raise outcome from None

    def _check(self, experiment, params, accept_no_limits):
        """Steps 2 to 5: nothing is touched. Returns entry, roles, used, values."""
        try:
            entry = plugins.resolve(self.plugins, experiment, "experiment")
        except PluginNotFound as exc:
            raise Refused(str(exc)) from None
        warned: set[str] = set()
        self._warn(entry.plugin, warned)
        try:
            values = check_values(entry.declared["parameters"], dict(params or {}))
        except ParameterError as exc:
            raise Refused(str(exc)) from None
        bench = self._bench
        roles: dict[str, tuple[str, str | None]] = {}
        for item in entry.declared["roles"]:
            name, kind = item["name"], item["role"]
            if name not in bench.roles:
                have = ", ".join(bench.roles) or "none"
                raise Refused(
                    f"The experiment needs the role '{name}', which the bench does "
                    f"not have. The bench has roles: {have}."
                )
            instrument, channel = bench.roles[name]
            driver = bench.instruments[instrument].driver
            try:
                driver_entry = plugins.resolve(self.plugins, driver, "driver")
            except PluginNotFound as exc:
                raise Refused(
                    f"The role '{name}' points at instrument {instrument}: {exc}"
                ) from None
            self._warn(driver_entry.plugin, warned)
            block = driver_entry.declared
            offered = list(block.get("roles", ()))
            if kind not in offered:
                raise Refused(
                    f"The role '{name}' needs a {kind}, but instrument {instrument} "
                    f"(driver {driver}) plays: {', '.join(offered) or 'nothing'}."
                )
            channels = list(block.get("channels", ()))
            if channel is not None and channel not in channels:
                raise Refused(
                    f"The role '{name}' points at channel '{channel}' of instrument "
                    f"{instrument}, which has channels: {', '.join(channels) or 'none'}."
                )
            roles[name] = (instrument, channel)
        missing = bench.without_limits(
            [name for name, (_, channel) in roles.items() if channel is not None]
        )
        if missing and not accept_no_limits:
            raise Refused(
                f"No limits are set for {', '.join(missing)}; the operator must "
                f"accept a run without limits, or the bench must set them."
            )
        used = [
            name for name in bench.instruments if name in {i for i, _ in roles.values()}
        ]
        return entry, roles, used, values

    def _warn(self, plugin_name: str, warned: set[str]) -> None:
        if plugin_name in warned:
            return
        warned.add(plugin_name)
        for plugin in self.plugins:
            if plugin.name == plugin_name:
                for text in plugin.warnings:
                    self._emit("warning", None, text=text)

    def _connect_used(self, used: Sequence[str]) -> None:
        for name in used:
            status = self._instruments.connect(name)
            if status.state is not State.CONNECTED:
                why = f": {status.reason}" if status.reason else ""
                raise Refused(
                    f"Instrument {name} is not connected ({status.state.value}){why}"
                )

    def _begin(self, run: _Run, entry, values) -> _Run:
        """Step 7: the run exists from here. `start` settles any failure (`_settle`).

        `run.begun` says which instruments have a run in their driver; `run.armed()` says
        when the run may have outputs up. Nothing here undoes anything: that is the safe path.
        """
        roles, used = run.roles, run.used
        run.machine = RunMachine(run.id, lambda change: self._run_changed(run, change))
        with self._lock:
            if self._stop_early:  # a Stop came in while the checks and connects ran
                raise StoppedBeforeStart("Stopped before the run started.")
            self._run = run
        kinds = {item["name"]: item["role"] for item in entry.declared["roles"]}
        run.held = True
        try:
            self._instruments.hold(used)
        except Exception:
            run.held = False  # nothing was held
            raise
        for name in used:
            bindings = [
                {
                    "name": argument,
                    "channel": channel,
                    "role": kinds[argument],
                    # a whole-instrument role has no limits of its own to give
                    "limits": (
                        self._bench.instruments[name].limits_for(channel)
                        if channel is not None
                        else {}
                    ),
                }
                for argument, (instrument, channel) in roles.items()
                if instrument == name
            ]
            run.bindings[name] = bindings
            run.beginning = name  # sent, not answered: it may have begun
            try:
                self._instruments.request(
                    name, "run.begin", run=run.id, bindings=bindings
                )
            except RemoteError as exc:
                run.beginning = None  # it answered: it did not begin
                raise Refused(
                    f"Instrument {name} refused the run: {exc.message}"
                ) from None
            run.begun.append(name)
            run.beginning = None
        plugin = next(p for p in self.plugins if p.name == entry.plugin)
        python = environments.ensure(plugin.name, plugin.folder, **self._settings.env)
        worker = WorkerProcess(
            "experiment",
            worker_command(python, entry.ref),
            plugin.folder,
            on_notice=lambda method, params: self._notice(None, method, params),
            on_request=lambda method, params: self._serve(run, method, params),
            on_exit=lambda code: self._worker_exit(run, code),
            on_stderr=lambda line: self._emit(
                "log", run.id, source="experiment", text=line
            ),
        )
        run.worker = worker
        hello = worker.start(self._settings.hello_timeout)
        self._update_record(run, "experiment", {"sdk": hello.sdk})
        worker.check_declared(entry.declared, timeout=self._settings.hello_timeout)
        worker.request(
            "start",
            timeout=self._settings.hello_timeout,
            run=run.id,
            params=values,
        )
        run.live = True
        try:
            run.machine.started()  # a no-op if a Stop came first
        except IllegalTransition:
            pass
        run.started.set()
        if run.machine.stop_requested:
            self._signal(run, "run.stop")
        if not worker.alive:  # it ended before we looked: its exit was not counted
            self._worker_exit(run, worker.exit_code)
        return run

    def _settle(
        self,
        exc: BaseException,
        pending: _Run | None,
        previous: _Run | None,
        ctx: dict[str, bool],
    ) -> str | BaseException:
        """The one way a start that did not complete ends. Returns the run id (the run exists
        and Ctrl+C is Stop) or the exception `start` raises.

        Once an instrument's run.begin was sent (`pending.armed()`) the run is on the safe
        path: `_claim` with `abandon` (the experiment is killed first), then every instrument
        that began gets `safe` and `run.end`, the record is closed with the true outcome and
        the instruments are released, all on the run's own thread. Before that, only the run's
        own books are closed and no instrument is touched. It may be entered again after a
        further Ctrl+C landed inside it: every step is idempotent.
        """
        interrupted = isinstance(exc, KeyboardInterrupt)
        stopped = isinstance(exc, StoppedBeforeStart)
        known = _refusal(exc)
        if pending is not None and pending.armed():
            if interrupted:
                self._claim(pending, "aborted", None, None, abandon=True)
                self._start_over(pending, previous, False, ctx)
                self._note_held(pending, ctx)
                return pending.id
            reason = known or str(exc) or type(exc).__name__
            self._claim(pending, "failed", reason, None, abandon=True)
            pending.finished.wait(_CLOSE_WAIT)
            self._start_over(pending, previous, True, ctx)
            self._note_held(
                pending, ctx
            )  # the instruments are safe: held Ctrl+C is spent
        else:
            if interrupted:
                reason = "Interrupted before the run started."
            else:
                reason = known or str(exc) or type(exc).__name__
            if pending is not None:
                self._abandon(
                    pending, "aborted" if interrupted or stopped else "failed", reason
                )
            self._start_over(pending, previous, True, ctx)
            if ctx.get("again") and not interrupted:
                return KeyboardInterrupt()  # nothing was touched: let the user out
        if known is None or isinstance(exc, Refused):
            return exc
        error = Refused(known)
        error.__cause__ = None
        error.__suppress_context__ = True
        return error

    def _start_over(
        self,
        pending: _Run | None,
        previous: _Run | None,
        restore: bool,
        ctx: dict[str, bool],
    ) -> None:
        """start() is over (once): another may begin. A failed start gives `_run` back."""
        with self._lock:
            if ctx.get("over"):
                return
            ctx["over"] = True
            self._starting = False
            if restore and pending is not None and self._run is pending:
                self._run = previous

    def _note_held(self, run: _Run, ctx: dict[str, bool]) -> None:
        """Say that a further Ctrl+C was held back until the instruments were safe."""
        if ctx.get("again") and not ctx.get("noted"):
            ctx["noted"] = True
            self._emit(
                "log",
                run.id,
                source="core",
                text="Ctrl+C was pressed again while the instruments were being made "
                "safe; it was held back until they were.",
            )

    def _abandon(self, run: _Run, outcome: str, reason: str) -> None:
        """A start ended before any instrument began: close the run's story.

        No instrument is asked anything. Safe to repeat.
        """
        self._release(run)
        run.ending = True
        if hasattr(run, "machine"):
            try:
                run.machine.body_ended(outcome, reason)
                run.machine.made_safe(())
            except IllegalTransition:
                pass
        elif run.writer is not None:
            self._log_unstarted(run, reason)  # no run events exist yet
        self._close_record(run, outcome, reason, True, ())
        run.finished.set()

    # saving

    def run_folder(self) -> Path | None:
        """The folder of the current or last run, if it was saved."""
        return self._folder

    def _open_record(
        self,
        run: _Run,
        save: SaveTo,
        entry: plugins.Entry,
        values: Mapping[str, object],
        missing: Sequence[str],
    ) -> None:
        """Make the run folder and its run.json; refuse the run if that fails."""
        declared = entry.declared
        parameters = [
            {"name": p["name"], "value": values[p["name"]], "unit": p.get("unit", "")}
            for p in declared["parameters"]
        ]
        listed = {p["name"]: p for p in parameters}
        in_name = list(declared.get("in_name", ()))
        folder_name = names.run_folder_name(
            datetime.now(),
            str(declared.get("name") or entry.ref),
            save.name,
            [(n, listed[n]["value"], listed[n]["unit"]) for n in in_name],
        )
        plugin = self._plugin(entry.plugin)
        kinds = {item["name"]: item["role"] for item in declared["roles"]}
        for name in run.used:
            instrument = self._bench.instruments[name]
            driver = plugins.resolve(self.plugins, instrument.driver, "driver")
            limits = {
                argument: instrument.limits_for(channel)
                for argument, (owner, channel) in run.roles.items()
                if owner == name and channel is not None
            }
            run.instrument_rows.append(
                {
                    "name": name,
                    "driver": driver.plugin,
                    "version": self._plugin(driver.plugin).version,
                    "sdk": None,
                    "address": instrument.address,
                    "identity": None,
                    "limits": limits,
                }
            )
        started = now_iso()
        record = {
            "run": run.id,
            "name": save.name,
            "sample": save.sample,
            "notes": save.notes,
            "user": dict(save.user),
            "group": save.group_name,
            "experiment": {
                "plugin": entry.plugin,
                "version": plugin.version,
                "entry": entry.ref,
                "name": declared.get("name"),
                "sdk": None,
            },
            "parameters": parameters,
            "roles": [
                {
                    "name": argument,
                    "role": kinds[argument],
                    "instrument": owner,
                    "channel": channel,
                }
                for argument, (owner, channel) in run.roles.items()
            ],
            "instruments": run.instrument_rows,
            "columns": [*declared["columns"], {"name": "elapsed", "unit": "s"}],
            "plots": [list(plot) for plot in declared.get("plots", ())],
            "in_name": in_name,
            "started": started,
            "offset": local_offset(),
            "safe": None,
            "not_safe": [],
            "error": None,
            "no_limits": None,
            "app": {
                "core": _core_version(),
                "system": platform.system(),
                "python": platform.python_version(),
            },
        }
        if missing:
            record["no_limits"] = {
                "accepted": started,
                "instruments": list(missing),
                "text": _NO_LIMITS,
            }
        try:
            save.group.mkdir(parents=True, exist_ok=True)
            folder = names.unique_folder(save.group, folder_name)
        except OSError as exc:
            raise Refused(
                f"The run cannot be saved: could not make a folder in "
                f"{save.group}: {exc.strerror or exc}."
            ) from None
        run.folder = folder
        try:
            run.writer = RecordWriter(folder, record)
        except RecordError as exc:
            run.folder = None
            raise Refused(f"The run cannot be saved: {exc}.") from None
        with self._lock:
            self._folder = folder
        self._recording = run
        if missing:
            run.writer.log("warning", "core", _NO_LIMITS)

    def _plugin(self, name: str) -> Plugin:
        return next(p for p in self.plugins if p.name == name)

    def _record_instruments(self, run: _Run) -> None:
        """After connecting: put each instrument's identity and SDK in the record."""
        if run.writer is None:
            return
        for row in run.instrument_rows:
            row["identity"] = self._instruments.status(row["name"]).identity
            row["sdk"] = self._instruments.sdk_version(row["name"])
        try:
            run.writer.update(instruments=run.instrument_rows)
        except RecordError as exc:
            raise Refused(f"The run cannot be saved: {exc}.") from None

    def _update_record(self, run: _Run, key: str, fields: Mapping) -> None:
        """Merge `fields` into a record block while the run is live."""
        if run.writer is None:
            return
        try:
            run.writer.update(**{key: {**run.writer.record[key], **fields}})
        except RecordError as exc:
            self._save_failed(run, exc)

    def _save_problem(self, run: _Run) -> str | None:
        """The message of a failed write in `run`, if any."""
        with run.record_lock:
            if run.save_error is None and run.writer is not None:
                failure = run.writer.failed
                if failure is not None:
                    run.save_error = _unsaved(failure)
            return run.save_error

    def _save_failed(self, run: _Run, exc: RecordError) -> None:
        """A write failed: say so once and stop the run (from a thread of its own)."""
        with run.record_lock:
            if run.save_error is not None:
                return
            run.save_error = _unsaved(exc)
            text = run.save_error
        self._emit("log", run.id, source="core", text=text, level="error")
        threading.Thread(
            target=self._stop_unsaved, args=(run,), name="session-unsaved", daemon=True
        ).start()

    def _stop_unsaved(self, run: _Run) -> None:
        try:
            self._stop_run(run)
        except Exception:
            pass

    def _record_event(self, kind: str, run_id: str, data: Mapping) -> None:
        """Write what an event of the saved run tells (on the emitting thread)."""
        run = self._recording
        if run is None or run.id != run_id or run.writer is None:
            return
        try:
            if kind == "points":
                run.writer.points(data["points"])
            elif kind in ("log", "warning"):
                source = str(data.get("source") or "core")
                if source not in ("experiment", "core"):
                    source = f"driver:{source}"
                level = "warning" if kind == "warning" else data.get("level", "info")
                run.writer.log(level, source, str(data.get("text")))
            elif kind == "run":
                self._record_state(run, data)
        except RecordError as exc:
            self._save_failed(run, exc)

    def _record_state(self, run: _Run, data: Mapping) -> None:
        assert run.writer is not None
        state = data["state"]
        run.writer.log("info", "core", f"State: {state}")
        if state not in ("done", "aborted", "failed") or not data.get("error"):
            return
        if data["error"] == run.save_error:
            return  # already logged when the write failed
        detail = data.get("error_detail")
        detail = detail if isinstance(detail, Mapping) else {}
        core = run.lost is not None or not detail or detail.get("type") in _CORE_ERRORS
        where = None
        if detail.get("file"):
            where = f"{Path(str(detail['file'])).name}:{detail.get('line')}"
        run.writer.log(
            "error", "core" if core else "experiment", str(data["error"]), where=where
        )

    def _log_unstarted(self, run: _Run, reason: str) -> None:
        """The log of a start that failed before the run had a state machine."""
        assert run.writer is not None
        try:
            run.writer.log("error", "core", reason)
            run.writer.log("info", "core", "State: failed")
        except RecordError:
            pass

    def _close_record(
        self,
        run: _Run,
        state: str,
        error: str | None,
        safe: bool,
        not_safe: Sequence[str],
    ) -> None:
        """Write the ending of a saved run and seal its table; never raises."""
        with run.record_lock:
            writer = run.writer
            if writer is None or run.record_closed:
                return
            run.record_closed = True
        record = writer.close(
            state=state,
            ended=now_iso(),
            safe=safe,
            not_safe=list(not_safe),
            error=error,
        )
        folder = run.folder
        assert folder is not None
        try:
            warnings = table.seal(folder, record)
        except Exception as exc:  # the journal stays; the run's outcome does not change
            warnings = [
                f"The points table could not be made: {exc}. The journal is kept."
            ]
        if warnings:
            try:
                table.append_log(folder, warnings)
            except OSError:
                pass
        if self._recording is run:
            self._recording = None

    # during the run

    def _serve(self, run: _Run, method: str, params: dict) -> object:
        """A request of the experiment worker: `role.call`, passed to the instrument."""
        if method != "role.call":
            raise LookupError(f"no method {method!r}")
        if params.get("run") != run.id:
            raise RemoteError("StaleRun", f"run {params.get('run')!r} is not active")
        name = params.get("name")
        target = run.roles.get(name)
        if target is None:
            raise RemoteError(
                "ParameterError",
                f"the run has no instrument '{name}'; its instruments are: "
                f"{', '.join(run.roles) or 'none'}",
            )
        instrument = target[0]
        try:
            return self._instruments.request(
                instrument,
                "call",
                quiet=self._bench.instruments[instrument].call_timeout,
                run=run.id,
                name=name,
                method=params.get("method"),
                args=params.get("args", []),
            )
        except InstrumentLost as exc:
            self._note_lost(run, instrument, exc)
            with self._lock:
                if run.lost is None:
                    run.lost = str(exc)
            self._stop_run(run)
            raise RemoteError("InstrumentLost", str(exc)) from exc

    def _signal(self, run: _Run, method: str) -> None:
        """Tell the experiment worker and every instrument in use (no answer awaited)."""
        worker = run.worker
        if worker is not None:
            try:
                worker.notify(method, run=run.id)
            except WorkerDied:
                pass
        for name in run.used:
            self._instruments.notify(name, method, run=run.id)

    def _current(self, action: str) -> _Run:
        run = self._run
        if run is None or run.finished.is_set():
            raise Refused(f"Cannot {action}: no run is active.")
        return run

    def pause(self) -> None:
        run = self._current("pause")
        try:
            run.machine.pause()
        except IllegalTransition as exc:
            raise Refused(str(exc)) from None
        self._signal(run, "run.pause")

    def resume(self) -> None:
        run = self._current("resume")
        try:
            run.machine.resume()
        except IllegalTransition as exc:
            raise Refused(str(exc)) from None
        self._signal(run, "run.resume")

    def stop(self) -> bool:
        with self._lock:
            run = self._run
            if self._starting and (run is None or run.finished.is_set()):
                self._stop_early = True  # `_begin` honours it before it makes the run
                return True
        if run is None or run.finished.is_set():
            return False
        try:
            return self._stop_run(run)
        except Exception:
            return False

    def _stop_run(self, run: _Run) -> bool:
        if not run.machine.stop():
            return False
        self._signal(run, "run.stop")
        timer = threading.Timer(self._settings.stop_grace, self._overdue, args=(run,))
        timer.daemon = True
        with self._lock:
            run.timer = timer
            if run.ending:
                return True
        timer.start()
        return True

    def _overdue(self, run: _Run) -> None:
        """The experiment ignored Stop for the whole grace: kill its worker."""
        with self._lock:
            if run.ending:
                return
            run.overdue = True
        self._emit(
            "log",
            run.id,
            source="core",
            text=f"The experiment did not stop within {self._settings.stop_grace:g} s; "
            f"its process is killed.",
        )
        if run.worker is not None:
            run.worker.kill()

    # the end

    def _worker_exit(self, run: _Run, code: int | None) -> None:
        """The experiment's process is gone (runs on the worker's watcher thread)."""
        if run.ending or not run.live:
            return
        tail = run.worker.stderr_tail()[-_STDERR_LINES:] if run.worker else []
        if run.overdue:
            text = (
                f"The experiment did not stop within {self._settings.stop_grace:g} s "
                f"and its process was killed."
            )
        else:
            text = f"The experiment's process ended unexpectedly (exit code {code})."
            if tail:
                text += " Its last lines: " + " / ".join(tail)
        detail = {"type": "WorkerDied", "message": text, "exit_code": code}
        self._claim(run, "crashed", text, detail)

    def _notice_state(self, run: _Run, state: object, error: object) -> None:
        """The experiment reported how it ended."""
        detail = error if isinstance(error, Mapping) else None
        if state not in ("done", "aborted", "failed"):
            state = "failed"
            detail = {
                "type": "ProtocolError",
                "message": "the experiment's end is unclear",
            }
        self._claim(run, str(state), _describe(detail) if detail else None, detail)

    def _claim(
        self,
        run: _Run,
        outcome: str,
        text: str | None,
        detail,
        *,
        abandon: bool = False,
    ) -> None:
        """Claim the end of the run's body (once) and finish it on a session thread.

        `abandon`: the experiment is not asked, it is killed before the instruments are made
        safe, and nothing waits for it to have started. Safe to call again, and again after an
        interrupt: the first call fixes the outcome, every call makes sure the thread runs.
        """
        thread = threading.Thread(
            target=self._finish,
            args=(run, outcome, text, detail),
            name="session-finish",
            daemon=True,
        )
        with self._lock:
            if not run.ending:
                run.ending = True
                run.finisher = thread
                run.abandon = abandon
        if run.abandon:
            run.started.set()
        self._launch(run)

    def _launch(self, run: _Run) -> None:
        """Start the run's finishing thread if no one has; a Ctrl+C may have come between."""
        thread = run.finisher
        if thread is None:
            return
        try:
            thread.start()
        except RuntimeError:
            pass  # already started

    def _release(self, run: _Run) -> None:
        """Give back the instruments the run held (once)."""
        if run.held:
            self._instruments.release(run.used)
            run.held = False

    def _finish(self, run, outcome, error, detail) -> None:
        try:
            if run.abandon and run.worker is not None:
                run.worker.kill()  # the experiment first: it may be setting voltages
            run.started.wait(_STARTED_WAIT)
            with self._lock:
                timer = run.timer
                lost = run.lost
            if timer is not None:
                timer.cancel()
            if lost is not None:
                outcome, error = "failed", lost
            crashed = outcome == "crashed"
            unsaved = self._save_problem(run)
            if unsaved is not None:  # the data was not kept: the run failed
                outcome, error = "failed", unsaved
                detail = {"type": "RecordError", "message": unsaved}
            run.detail = detail
            run.machine.body_ended(outcome, error)
            if crashed:
                self._signal(run, "run.stop")  # a call still running must end
            not_safe = self._make_safe(run)
            for name in run.touched():
                if name in run.lost_names:
                    continue  # its run ended in `_recover`, or it is not there
                try:
                    self._instruments.request(name, "run.end", run=run.id)
                except Exception as exc:
                    if (
                        getattr(exc, "type", None) == "StaleRun"
                        and name not in run.begun
                    ):
                        continue  # its begin never arrived
                    self._emit(
                        "log",
                        run.id,
                        source="core",
                        text=f"run.end of {name} failed: {exc}",
                    )
            run.machine.made_safe(not_safe)
            run.final_seen.wait(_FINAL_WAIT)
        finally:
            if run.worker is not None:
                run.worker.stop(2.0)
            self._release(run)
            final = run.final
            machine_state = run.machine.state
            result = RunResult(
                run=run.id,
                state=final.new if final else machine_state,
                error=final.error if final else error,
                error_detail=run.detail,
                safe=bool(final.safe) if final else False,
                not_safe=final.not_safe if final else (),
                folder=run.folder,
            )
            self._close_record(
                run,
                result.state.value if final else "failed",
                result.error,
                result.safe,
                result.not_safe,
            )
            run.result = result
            run.finished.set()

    def _make_safe(self, run: _Run) -> tuple[str, ...]:
        """`safe` on each instrument that began, each on its own; the texts of failures."""
        not_safe: list[str] = []
        for name in run.touched():
            if name not in run.lost_names:
                try:
                    not_safe += self._ask_safe(run, name)
                    continue
                except InstrumentLost as exc:
                    self._note_lost(run, name, exc)
                except RemoteError as exc:
                    if exc.type == "StaleRun" and name not in run.begun:
                        continue  # its begin never arrived: nothing to make safe
                    not_safe.append(f"{name}: {exc.type}: {exc.message}")
                    continue
                except Exception as exc:
                    not_safe.append(f"{name}: {type(exc).__name__}: {exc}")
                    continue
            not_safe += self._recover(run, name)
        return tuple(not_safe)

    def _ask_safe(self, run: _Run, name: str) -> list[str]:
        """One `safe` call; the texts of the roles that did not reach it."""
        reply = self._instruments.request(
            name,
            "safe",
            quiet=self._bench.instruments[name].call_timeout,
            run=run.id,
        )
        results = reply.get("results") if isinstance(reply, dict) else None
        texts = []
        for argument, message in (results or {}).items():
            if message is None:
                continue
            target = run.roles.get(argument, (name, None))
            where = name if target[1] is None else f"{name}:{target[1]}"
            texts.append(f"{argument} ({where}): {message}")
        return texts

    def _note_lost(self, run: _Run, name: str, exc: InstrumentLost) -> None:
        """Remember (once) that `name` is lost in this run, and say so."""
        status = self._instruments.status(name)
        reason = status.reason if status.state is State.NOT_RESPONDING else None
        reason = reason or str(exc)
        with self._lock:
            if name in run.lost_names:
                return
            run.lost_names[name] = reason
        self._emit(
            "log", run.id, source="core", text=f"{name} stopped answering: {reason}"
        )

    def _recover(self, run: _Run, name: str) -> list[str]:
        """Start a lost instrument again and make it safe; texts of what failed."""
        problem: str | None = None
        try:
            self._instruments.reconnect(name)
        except Exception as exc:
            problem = f"{type(exc).__name__}: {exc}"
        status = self._instruments.status(name)
        if problem is None and status.state is not State.CONNECTED:
            problem = status.reason or status.state.value
        texts: list[str] = []
        if problem is None:
            self._emit(
                "log",
                run.id,
                source="core",
                text=f"{name} was started again and reconnected",
            )
            try:
                self._instruments.request(
                    name, "run.begin", run=run.id, bindings=run.bindings[name]
                )
                texts = self._ask_safe(run, name)
                self._instruments.request(name, "run.end", run=run.id)
            except InstrumentLost as exc:
                problem = str(exc)
            except RemoteError as exc:
                problem = f"{exc.type}: {exc.message}"
            except Exception as exc:
                problem = f"{type(exc).__name__}: {exc}"
        if problem is None and not texts:
            self._emit(
                "log", run.id, source="core", text=f"{name} is at its safe state"
            )
            return []
        if problem is None:
            return texts
        text = f"{name}: could not be brought to its safe state: {problem}"
        self._emit("log", run.id, source="core", text=text)
        return [text]

    def _run_changed(self, run: _Run, change: Change) -> None:
        data: dict[str, object] = {
            "state": change.new.value,
            "error": change.error,
            "safe": change.safe,
            "not_safe": list(change.not_safe),
        }
        if change.new in FINAL:
            data["error_detail"] = run.detail
            run.final = change
        self._emit("run", run.id, **data)
        if change.new in FINAL:
            run.final_seen.set()

    def worker_pids(self) -> list[int]:
        """The process ids of every worker alive: the drivers' and the experiment's."""
        pids = self._instruments.pids()
        run = self._run
        worker = None if run is None else run.worker
        if worker is not None and worker.alive and worker.pid is not None:
            pids.append(worker.pid)
        return pids

    def wait(self, timeout: float | None = None) -> RunResult | None:
        """The result of the current or last run; None if it is not over in time."""
        run = self._run
        if run is None or not run.finished.wait(timeout):
            return None
        return run.result

    # closing

    def close(self) -> None:
        """Stop an active run, wait for it to end safely, then close everything."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            run = self._run
        if run is not None and not run.finished.is_set():
            self.stop()
            if not run.finished.wait(_CLOSE_WAIT + self._settings.stop_grace):
                if run.worker is not None:
                    run.worker.kill()
        self._instruments.close()
        self._events.put(None)
        self._sealed = True
        if threading.current_thread() is not self._dispatcher:
            self._dispatcher.join(5.0)

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


_NO_LIMITS = (
    "The operator accepted a run without limits and takes responsibility "
    "for any damage."
)


def _core_version() -> str:
    try:
        return importlib.metadata.version("nanoapp-core")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _unsaved(exc: RecordError) -> str:
    return f"The data could not be saved: {exc}. The points up to then are kept."


def _refusal(exc: BaseException) -> str | None:
    """The refusal sentence for an error of the start, or None if it is not one."""
    if isinstance(exc, Refused):
        return str(exc)
    if isinstance(exc, RemoteError):
        return f"The experiment refused to start: {exc.message}"
    if isinstance(
        exc,
        (EnvironmentProblem, InstrumentLost, WorkerDied, WorkerRefused, WorkerTimeout),
    ):
        return str(exc)
    return None


def _describe(error: Mapping) -> str:
    """One line for an error the experiment (or the session) reported as data."""
    kind, message = error.get("type"), error.get("message")
    text = f"{kind}: {message}" if kind else str(message or "")
    if error.get("file"):
        text += f" ({error['file']}, line {error.get('line')})"
    return text
