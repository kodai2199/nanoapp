"""One run of an experiment through real worker processes: the session.

The session is the single object a command line (or a window) talks to. It checks a
request against the manifests and the bench, connects the instruments the run uses, starts
a new experiment worker for the run, carries the experiment's calls to the drivers, turns
what the workers tell into events, and always makes the instruments safe at the end.
Nothing of a plugin is imported here.
"""

import queue
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.params import check_values
from nanoapp_sdk._protocol import RemoteError

from nanoapp_core import environments, plugins
from nanoapp_core.bench import Bench
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.instruments import InstrumentLost, Instruments, State, Status
from nanoapp_core.plugins import Plugin, PluginNotFound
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

__all__ = ["Event", "Refused", "RunResult", "Session", "Settings"]

_STARTED_WAIT = 5.0  # longest the end of a run waits for its start to be recorded
_FINAL_WAIT = 5.0  # longest it waits for the final change to reach the events
_CLOSE_WAIT = 60.0  # longest `close` waits for an active run to end
_STDERR_LINES = 5


class Refused(Exception):
    """A request the session did not carry out; the message is one plain sentence."""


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
        self._events: queue.SimpleQueue[Event | None] = queue.SimpleQueue()
        self._sealed = False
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
    ) -> str:
        with self._lock:
            if self._closed:
                raise Refused("The session is closed.")
            active = self._run is not None and not self._run.finished.is_set()
            if active or self._starting:
                raise Refused("A run is already active; one run at a time.")
            self._starting = True
        run: _Run | None = None
        previous = self._run
        try:
            entry, roles, used, values = self._check(
                experiment, params, accept_no_limits
            )
            self._connect_used(used)
            run = self._begin(entry, roles, used, values)
        except BaseException:
            with self._lock:
                self._starting = False
                if run is None:
                    self._run = previous
            raise
        with self._lock:
            self._starting = False
        return run.id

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

    def _begin(self, entry, roles, used, values) -> _Run:
        """Step 7: the run exists from here; any failure leaves nothing behind."""
        run = _Run(uuid.uuid4().hex[:12], roles, used)
        run.machine = RunMachine(run.id, lambda change: self._run_changed(run, change))
        with self._lock:
            self._run = run
        kinds = {item["name"]: item["role"] for item in entry.declared["roles"]}
        begun: list[str] = []
        worker: WorkerProcess | None = None
        self._instruments.hold(used)
        try:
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
                try:
                    self._instruments.request(
                        name, "run.begin", run=run.id, bindings=bindings
                    )
                except RemoteError as exc:
                    raise Refused(
                        f"Instrument {name} refused the run: {exc.message}"
                    ) from None
                begun.append(name)
            plugin = next(p for p in self.plugins if p.name == entry.plugin)
            python = environments.ensure(
                plugin.name, plugin.folder, **self._settings.env
            )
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
            worker.start(self._settings.hello_timeout)
            worker.check_declared(entry.declared, timeout=self._settings.hello_timeout)
            worker.request(
                "start",
                timeout=self._settings.hello_timeout,
                run=run.id,
                params=values,
            )
        except BaseException as exc:
            reason = _refusal(exc)
            self._undo(run, begun, worker, reason or str(exc))
            if isinstance(exc, Refused):
                raise
            if reason is not None:
                raise Refused(reason) from None
            raise
        run.live = True
        try:
            run.machine.started()  # a no-op if Stop came first
        except IllegalTransition:
            pass
        run.started.set()
        if run.machine.stop_requested:
            self._signal(run, "run.stop")
        if not worker.alive:  # it ended before we looked: its exit was not counted
            self._worker_exit(run, worker.exit_code)
        return run

    def _undo(
        self,
        run: _Run,
        begun: Sequence[str],
        worker: WorkerProcess | None,
        reason: str,
    ) -> None:
        """A start that failed: end what began, release, and close the run's story."""
        if worker is not None:
            worker.kill()
        for name in begun:
            try:
                self._instruments.request(name, "run.end", run=run.id)
            except Exception:
                pass
        self._instruments.release(run.used)
        run.ending = True
        try:
            run.machine.body_ended("failed", reason)
            run.machine.made_safe(())
        except IllegalTransition:
            pass
        run.finished.set()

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
        run = self._run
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

    def _claim(self, run: _Run, outcome: str, text: str | None, detail) -> None:
        """Claim the end of the run's body (once) and finish it on a session thread."""
        with self._lock:
            if run.ending:
                return
            run.ending = True
        threading.Thread(
            target=self._finish,
            args=(run, outcome, text, detail),
            name="session-finish",
            daemon=True,
        ).start()

    def _finish(self, run, outcome, error, detail) -> None:
        try:
            run.started.wait(_STARTED_WAIT)
            with self._lock:
                timer = run.timer
                lost = run.lost
            if timer is not None:
                timer.cancel()
            if lost is not None:
                outcome, error = "failed", lost
            run.detail = detail
            run.machine.body_ended(outcome, error)
            if outcome == "crashed":
                self._signal(run, "run.stop")  # a call still running must end
            not_safe = self._make_safe(run)
            for name in run.used:
                if name in run.lost_names:
                    continue  # its run ended in `_recover`, or it is not there
                try:
                    self._instruments.request(name, "run.end", run=run.id)
                except Exception as exc:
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
            self._instruments.release(run.used)
            final = run.final
            machine_state = run.machine.state
            run.result = RunResult(
                run=run.id,
                state=final.new if final else machine_state,
                error=final.error if final else error,
                error_detail=run.detail,
                safe=bool(final.safe) if final else False,
                not_safe=final.not_safe if final else (),
            )
            run.finished.set()

    def _make_safe(self, run: _Run) -> tuple[str, ...]:
        """`safe` on each instrument in use, each on its own; the texts of failures."""
        not_safe: list[str] = []
        for name in run.used:
            if name not in run.lost_names:
                try:
                    not_safe += self._ask_safe(run, name)
                    continue
                except InstrumentLost as exc:
                    self._note_lost(run, name, exc)
                except RemoteError as exc:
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
