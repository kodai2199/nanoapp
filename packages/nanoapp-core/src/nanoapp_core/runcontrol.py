"""One run, controlled: what a window asks of the core to run an experiment and follow it.

`RunControl` is the one object the run screen talks to. It makes the check, lends the
instruments the experiment needs from the live bench, runs a `Session` on the loan, keeps the
PC awake, and brings everything back at the ending: whatever happens after the loan began,
the loan is given back exactly once (with the run's result), the PC is released and the
session is closed, in that order. `Guard` (the keep-awake and the sleep check) is shared with
the command line. Standard library and `nanoapp_sdk` only; no Qt.
"""

from __future__ import annotations

import dataclasses
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from nanoapp_core import awake, environments, experiments, export, names, plugins
from nanoapp_core import workspace
from nanoapp_core.experiments import Blocker, Offer
from nanoapp_core.live import BenchRefused
from nanoapp_core.record import now_iso
from nanoapp_core.session import (
    Event,
    Refused,
    RunResult,
    SaveTo,
    Session,
    Settings,
    StoppedBeforeStart,
)

if TYPE_CHECKING:
    from nanoapp_core.live import Loan

__all__ = ["Guard", "Request", "RunControl", "RunRefused", "RunView"]

_SLEEP_CHECK = 1.0  # seconds between two looks at the sleep watch
_NOTIFY_EVERY = 0.1  # progress and points tell the window at most this often
_CLOSE_WAIT = (
    70.0  # longest `close` waits for a going run (the session's own is 60 + grace)
)
_FINAL_WAIT = 10.0  # longest a note waits for the record of a run that just ended
_THREAD_JOIN = 2.0


@dataclass(frozen=True)
class Request:
    """What to run: an `Offer.ref`, the form's values (as typed or converted), and the
    words that name the run."""

    experiment: str
    values: Mapping[str, object]
    name: str = ""
    sample: str = ""
    notes: str = ""


@dataclass(frozen=True)
class RunView:
    """Everything a window shows of the run that is going, or of the last one.

    `state` is "idle" (no run yet, or a start that did not begin) or a `RunState` value.
    `done` and `total` are the progress as the experiment reported it (None when it never
    did); `remaining` comes from the rate of the reports. `elapsed` is in seconds on the
    injected clock and stops at the ending. `awake` is None when the PC is held awake (or
    there is no run), else the sentence why it is not.
    """

    state: str
    run: str | None
    experiment: str
    title: str
    request: Request | None
    folder: Path | None
    points: int
    done: int | None
    total: int | None
    started: float | None
    elapsed: float
    remaining: float | None
    safe: bool | None
    not_safe: tuple[str, ...]
    error: str | None
    error_detail: Mapping | None
    no_limits: tuple[str, ...]
    simulated: bool
    exported: tuple[Path, ...]
    export_problems: tuple[str, ...]
    awake: str | None


class RunRefused(Exception):
    """A start that did not begin: `blockers` (what is in the way) and `problems` (parameter
    name -> (code, detail)), the same the form's `check` reports. Nothing was lent or held,
    or it was and has been given back."""

    def __init__(
        self,
        message: str,
        blockers: Iterable[Blocker] = (),
        problems: Mapping[str, tuple] | None = None,
    ) -> None:
        super().__init__(message)
        self.blockers = tuple(blockers)
        self.problems = dict(problems or {})


# the guard: keep awake, notice a sleep


def _duration(seconds: float) -> str:
    """ "7 s", "12 min", "1 h 25 min"."""
    if seconds < 60:
        return f"{round(seconds)} s"
    if seconds < 3600:
        return f"{round(seconds / 60)} min"
    hours, minutes = int(seconds // 3600), round((seconds % 3600) / 60)
    if minutes == 60:
        hours, minutes = hours + 1, 0
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


class Guard:
    """Keeps the PC awake and notices that it slept, for as long as it is open.

    Used by `RunControl` and by the command line. `warn(text)` is called, from any thread,
    for the lines a person should read: the PC could not be held awake (or the hold was
    lost), or it slept. A run goes on in every case: the guard only says. `changed()` is
    called when `awake` changed. `sleep_watch` has `slept() -> seconds | None` (default: an
    `awake.SleepWatch`); it is asked every `_SLEEP_CHECK` seconds by a thread that waits on
    an event. Nothing here raises.
    """

    def __init__(
        self,
        reason: str,
        warn: Callable[[str], None],
        *,
        keep_awake=None,
        sleep_watch=None,
        changed: Callable[[], None] | None = None,
    ) -> None:
        self._reason = reason
        self._warn = warn
        self._keep_awake = keep_awake
        self._watch = sleep_watch
        self._changed = changed
        self._lock = threading.Lock()
        self._hold = None
        self._awake: str | None = None
        self._closed = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def awake(self) -> str | None:
        """None while the PC is held awake; else the sentence why it is not."""
        with self._lock:
            return self._awake

    def open(self) -> None:
        """Ask the system to stay awake and start the sleep check."""
        try:
            keep = self._keep_awake or awake.keep_awake
            hold, why = keep(self._reason, on_lost=self._lost)
        except Exception as error:
            hold, why = None, f"{type(error).__name__}: {error}"
        if hold is None:
            self._say(f"Could not keep this PC awake: {why}")
        else:
            with self._lock:
                late = self._closed
                self._hold = None if late else hold
            if late:
                self._release(hold)
        try:
            if self._watch is None:
                self._watch = awake.SleepWatch()
        except Exception:
            self._watch = None
        if self._watch is not None:
            self._thread = threading.Thread(
                target=self._look, name="run-sleep-watch", daemon=True
            )
            self._thread.start()

    def close(self) -> None:
        """Release the hold and stop the check. Idempotent."""
        with self._lock:
            self._closed = True
            hold, self._hold = self._hold, None
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(_THREAD_JOIN)
        if hold is not None:
            self._release(hold)

    def __enter__(self) -> "Guard":
        self.open()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @staticmethod
    def _release(hold) -> None:
        try:
            hold.release()
        except Exception:
            pass

    def _say(self, sentence: str) -> None:
        with self._lock:
            self._awake = sentence
        self._tell(sentence)
        if self._changed is not None:
            try:
                self._changed()
            except Exception:
                pass

    def _tell(self, text: str) -> None:
        try:
            self._warn(text)
        except Exception:
            pass

    def _lost(self, sentence: str) -> None:
        with self._lock:
            if self._closed:
                return
        self._say(f"Lost the hold that keeps this PC awake: {sentence}")

    def _look(self) -> None:
        while not self._stop.wait(_SLEEP_CHECK):
            try:
                slept = self._watch.slept()
            except Exception:
                continue
            if slept and not self._stop.is_set():
                self._tell(f"This PC slept for {_duration(slept)} during this run")


# the progress rate


class _Rate:
    """The remaining time, from the first and the last progress report."""

    def __init__(self) -> None:
        self._first: tuple[float, int] | None = None
        self._last: tuple[float, int] | None = None
        self._total: int | None = None

    def add(self, now: float, done: int | None, total: int | None) -> None:
        if not isinstance(done, (int, float)) or not isinstance(total, (int, float)):
            self._total = None
            return
        self._total = total
        self._last = (now, done)
        if self._first is None:
            self._first = self._last

    def remaining(self) -> float | None:
        if self._first is None or self._last is None or self._total is None:
            return None
        (t0, d0), (t1, d1) = self._first, self._last
        if t1 <= t0 or d1 <= d0:
            return None
        return max(0.0, (self._total - d1) * (t1 - t0) / (d1 - d0))


# the run control


@dataclass(eq=False)
class _Go:
    """One run's bookkeeping, from `start` to the end of its ending."""

    request: Request
    previous: "_Go | None" = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    over: threading.Event = field(default_factory=threading.Event)
    loan: "Loan | None" = None
    session: Session | None = None
    guard: Guard | None = None
    stop_early: bool = False
    live: bool = False  # session.start returned: the run exists
    ended: bool = False
    pending: list[str] = field(default_factory=list)  # core lines before the run exists
    result: RunResult | None = None
    rate: _Rate = field(default_factory=_Rate)
    # the view
    state: str = "starting"
    run: str | None = None
    title: str = ""
    folder: Path | None = None
    points: int = 0
    done: int | None = None
    total: int | None = None
    started: float | None = None
    t0: float = 0.0
    t_end: float | None = None
    safe: bool | None = None
    not_safe: tuple[str, ...] = ()
    error: str | None = None
    error_detail: Mapping | None = None
    no_limits: tuple[str, ...] = ()
    simulated: bool = False
    exported: tuple[Path, ...] = ()
    export_problems: tuple[str, ...] = ()


_IDLE = RunView(
    "idle", None, "", "", None, None, 0, None, None, None, 0.0, None, None, (), None,
    None, (), False, (), (), None,
)  # fmt: skip


class RunControl:
    """The run screen's one object: check, start, pause, stop, view, close.

    `on_change()`, `on_points(run, points)` and `on_log(run, line)` are called on core
    threads (the session's, the finishing thread, a timer): the caller hops threads. A
    callback that raises is ignored. `on_change` follows every change of the view, and at
    most about ten times a second for progress and points (the last one is never lost).
    `on_log` gets `{"time", "level", "source", "text"}` for every line of the run's log.

    `live` is the live bench (`view()`, `lend(roles)`, `reclaim(reason)`); `save(request)`
    gives the `SaveTo` (who and where); `exports()` the kinds to write after a run.
    """

    def __init__(
        self,
        live,
        plugin_folders: Sequence[Path],
        *,
        save: Callable[[Request], SaveTo],
        exports: Callable[[], Iterable[str]],
        on_change: Callable[[], None] | None = None,
        on_points: Callable[[str, list], None] | None = None,
        on_log: Callable[[str, dict], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        keep_awake=awake.keep_awake,
        sleep_watch=None,
        settings: Settings | None = None,
    ) -> None:
        self._live = live
        self._folders = list(plugin_folders)
        self._save = save
        self._exports = exports
        self._on_change = on_change
        self._on_points = on_points
        self._on_log = on_log
        self._clock = clock
        self._wall = wall
        self._keep_awake = keep_awake
        self._sleep_watch = sleep_watch
        self._settings = settings or Settings()
        self._lock = threading.Lock()
        self._go: _Go | None = None  # the run being started, going, or the last one
        self._shown: _Go | None = None  # the one the view tells (set once lent)
        self._active = False
        self._closed = False
        self._notify = threading.Lock()
        self._last_notice = float("-inf")
        self._timer: threading.Timer | None = None
        self._ended: list[Callable[[RunResult | None], None]] = []

    # what a window asks before it starts

    def offers(self) -> list[Offer]:
        """The experiments on this bench, each with what is in its way."""
        return experiments.offers(
            self._folders, self._live.view(), running=self._running_name()
        )

    def check(
        self, request: Request
    ) -> tuple[Mapping[str, object], Mapping[str, tuple], tuple[Blocker, ...]]:
        """`(converted values, parameter problems, blockers)`: the one check, the same
        `start` makes (and the form and, later, the queue)."""
        return self._check(request, self._running_name())

    def folder_name(self, request: Request) -> str:
        """The name the run folder would get now ("" for an unknown experiment)."""
        found = self._find(request.experiment)
        if found is None:
            return ""
        _, entry = found
        converted, _ = experiments.check_parameters(entry, request.values)
        values = {**request.values, **converted}
        declared = entry.declared
        units = {p["name"]: p.get("unit", "") for p in declared["parameters"]}
        return names.run_folder_name(
            datetime.now(),
            str(declared.get("name") or entry.ref),
            request.name,
            [(n, values.get(n), units.get(n, "")) for n in declared.get("in_name", ())],
        )

    # the run

    def on_ended(
        self, listener: Callable[[RunResult | None], None]
    ) -> Callable[[], None]:
        """Call `listener(result)` once each run is over: loan given back, PC released,
        session closed, no run active. `result` is None when nothing began (a start
        that raised after the lend). Runs on the thread that ended the run, which may
        be a `start` caller's. Returns the call that removes the listener."""
        with self._lock:
            self._ended.append(listener)

        def remove() -> None:
            with self._lock:
                if listener in self._ended:
                    self._ended.remove(listener)

        return remove

    def start(self, request: Request) -> str:
        """Check, lend, run: the run id once the experiment is going.

        Raises `RunRefused` (the blockers and problems of `check`, or a lend the bench
        refuses) or the session's `Refused`. Whatever happens after the loan began, it is
        given back exactly once, the PC is released and the session closed.
        """
        with self._lock:
            if self._closed:
                raise RunRefused("The run control is closed.")
            if self._active:
                name = self._running_name() or ""
                raise RunRefused(
                    "A run is already going.", (Blocker("run-active", (name,)),)
                )
            self._active = True
            go = _Go(request, previous=self._go)
            self._go = go
        try:
            return self._start(go, request)
        except BaseException as error:
            self._abort(go, error)
            raise

    def _start(self, go: _Go, request: Request) -> str:
        converted, problems, blockers = self._check(request, None)
        if problems or blockers:
            raise RunRefused(_sentence(blockers, problems), blockers, problems)
        plugin, entry = self._find(request.experiment)  # type: ignore[misc]
        go.title = str(entry.declared.get("name") or entry.ref)
        roles = [str(item["name"]) for item in entry.declared["roles"]]
        try:
            loan = self._live.lend(roles)
        except BenchRefused as error:
            code = {"lent": "run-active", "busy": "bench-busy"}.get(
                error.code, error.code
            )
            blocker = Blocker(
                code, () if code == "bench-busy" else (str(error.args[-1]),)
            )
            raise RunRefused(
                f"The bench cannot lend the instruments: {error}", (blocker,)
            ) from None
        go.loan = loan
        with go.lock:
            go.started, go.t0 = self._wall(), self._clock()
            go.no_limits = tuple(sorted(loan.accepted))
            go.simulated = bool(loan.simulated)
        with self._lock:
            self._shown = go
        self._changed()
        session = Session(
            self._folders,
            loan.bench,
            on_event=lambda event: self._on_event(go, event),
            instruments=loan.instruments,
            settings=self._settings,
        )
        with go.lock:
            go.session = session
            early = go.stop_early
        go.guard = Guard(
            f"NanoApp is running {go.title}",
            lambda text: self._core_log(go, text),
            keep_awake=self._keep_awake,
            sleep_watch=self._sleep_watch,
            changed=self._changed,
        )
        go.guard.open()
        if early:
            raise StoppedBeforeStart("Stopped before the run started.")
        run = session.start(
            request.experiment,
            converted,
            accept_no_limits=loan.accepted,
            save=self._save(request),
        )
        with go.lock:
            go.live = True
            go.run = go.run or run
            pending, go.pending = go.pending, []
        self._note_folder(go)
        for text in pending:
            self._log_now(go, text)
        threading.Thread(
            target=self._finish, args=(go,), name="runcontrol-finish", daemon=True
        ).start()
        self._changed()
        return run

    def _abort(self, go: _Go, error: BaseException) -> None:
        """A start that raised: whatever was begun is ended the one way."""
        if go.loan is None:  # nothing was lent
            with self._lock:
                if self._go is go:
                    self._go = go.previous
                self._active = False
            go.ended = True
            go.over.set()
            return
        unknown = bool(getattr(error, "not_safe_unknown", False))
        self._end(go, getattr(error, "run_result", None), error if unknown else None)

    def _finish(self, go: _Go) -> None:
        """The run's own thread: wait for its end, then end everything."""
        try:
            result = go.session.wait()  # type: ignore[union-attr]
            self._end(go, result, None)
        except BaseException:
            go.over.set()
            raise

    def _end(
        self, go: _Go, result: RunResult | None, unknown: BaseException | None
    ) -> None:
        """The ending: the result into the view, then the loan back, the PC released and the
        session closed (each guarded), then the exports. Once only."""
        with go.lock:
            if go.ended:
                return
            go.ended = True
            go.result = result
        try:
            self._apply(go, result, unknown)
            self._changed()
            loan = go.loan
            if loan is not None:
                lent = tuple(sorted(loan.bench.instruments)) if unknown else ()
                if lent:
                    self._quietly(loan.give_back, result, not_safe_unknown=lent)
                else:
                    self._quietly(loan.give_back, result)
            if go.guard is not None:
                self._quietly(go.guard.close)
            if go.session is not None:
                self._quietly(go.session.close)
            with self._lock:
                self._active = False
            if result is not None and result.folder is not None:
                self._export(go, result.folder)
        finally:
            go.over.set()
            self._changed()
            with self._lock:
                listeners = list(self._ended)
            for listener in listeners:
                self._quietly(listener, result)

    @staticmethod
    def _quietly(call: Callable, *args, **kwargs) -> None:
        try:
            call(*args, **kwargs)
        except Exception:
            pass

    def _apply(
        self, go: _Go, result: RunResult | None, unknown: BaseException | None
    ) -> None:
        with go.lock:
            if go.t_end is None:
                go.t_end = self._clock()
            if result is not None:
                go.state, go.run = result.state.value, result.run
                go.safe, go.not_safe = result.safe, tuple(result.not_safe)
                go.error, go.error_detail = result.error, result.error_detail
                go.folder = result.folder or go.folder
            elif unknown is not None:
                go.state, go.safe = "failed", False
                go.not_safe = (str(unknown),)
                go.error = str(unknown)
        if (
            result is None and unknown is None
        ):  # nothing began: the view goes back to idle
            with self._lock:
                if self._shown is go:
                    self._shown = None

    def _export(self, go: _Go, folder: Path) -> None:
        try:
            kinds = list(self._exports())
        except Exception:
            kinds = []
        written, problems = export.after_run(folder, kinds)
        with go.lock:
            go.exported, go.export_problems = tuple(written), tuple(problems)

    # control of the going run

    def pause(self) -> None:
        self._session("pause").pause()

    def resume(self) -> None:
        self._session("resume").resume()

    def stop(self) -> bool:
        """Ask the run to stop; True when a Stop was started or remembered."""
        go = self._go
        if go is None or go.over.is_set():
            return False
        with go.lock:
            session = go.session
            if session is None:  # the start has not made its session yet
                go.stop_early = True
                return True
        return session.stop()

    def _session(self, action: str) -> Session:
        go = self._go
        session = None if go is None else go.session
        if session is None or go.over.is_set():  # type: ignore[union-attr]
            raise Refused(f"Cannot {action}: no run active.")
        return session

    def set_notes(self, notes: str) -> None:
        """Change the notes of the going run (through its record) or of the last one (in
        its saved record). ValueError when there is no saved run."""
        go = self._shown
        if go is None:
            raise ValueError("There is no run to add notes to.")
        session = go.session
        done = False
        if session is not None and not go.ended:
            try:
                session.set_notes(notes)
                done = True
            except Refused:
                pass
        if not done:
            if session is not None and go.live:
                session.wait(_FINAL_WAIT)  # its record is closed before this returns
            folder = go.folder
            if folder is None:
                raise ValueError("The run was not saved: there is no record for notes.")
            workspace.set_notes(folder, notes)
        with go.lock:
            go.request = dataclasses.replace(go.request, notes=notes)
        self._changed()

    def view(self) -> RunView:
        go = self._shown
        if go is None:
            return _IDLE
        with go.lock:
            now = go.t_end if go.t_end is not None else self._clock()
            guard = go.guard
            return RunView(
                go.state, go.run, go.request.experiment, go.title, go.request,
                go.folder, go.points, go.done, go.total, go.started,
                max(0.0, now - go.t0), go.rate.remaining() if go.t_end is None else None,
                go.safe, go.not_safe, go.error, go.error_detail, go.no_limits,
                go.simulated, go.exported, go.export_problems,
                None if guard is None else guard.awake,
            )  # fmt: skip

    def wait(self, timeout: float | None = None) -> RunResult | None:
        """The result of the going or last run, once everything is over (exports too);
        None when it is not over in time or nothing began."""
        go = self._go
        if go is None or not go.over.wait(timeout):
            return None
        return go.result

    def close(self) -> None:
        """End a going run safely, give the loan back, release the PC. Idempotent.

        When the session cannot be ended in time, the bench is reclaimed so it is never
        left lent."""
        with self._lock:
            self._closed = True
            go = self._go
        with self._notify:
            timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        if go is None or go.over.is_set():
            return
        self.stop()
        if go.over.wait(_CLOSE_WAIT):
            return
        session = go.session
        if session is not None:
            closer = threading.Thread(
                target=self._quietly,
                args=(session.close,),
                name="runcontrol-close",
                daemon=True,
            )
            closer.start()
            closer.join(_CLOSE_WAIT)
        if go.guard is not None:
            self._quietly(go.guard.close)
        reclaim = getattr(self._live, "reclaim", None)
        if reclaim is not None:
            self._quietly(
                reclaim, f"The run of {go.title or 'an experiment'} would not end."
            )

    # what comes from the session

    def _on_event(self, go: _Go, event: Event) -> None:
        data = event.data
        kind = event.kind
        points = log = None
        soft = False
        with go.lock:
            if go.run is None and event.run:
                go.run = event.run
            if kind == "run":
                state = str(data.get("state"))
                go.state = state
                if state in ("done", "aborted", "failed"):
                    go.t_end = go.t_end if go.t_end is not None else self._clock()
                    go.safe = data.get("safe")
                    go.not_safe = tuple(data.get("not_safe") or ())
                    go.error = data.get("error")
                    go.error_detail = data.get("error_detail")
            elif kind == "points":
                points = list(data.get("points") or [])
                go.points += len(points)
                soft = True
            elif kind == "progress":
                go.done, go.total = data.get("done"), data.get("total")
                go.rate.add(self._clock(), go.done, go.total)
                soft = True
            elif kind in ("log", "warning"):
                level = (
                    "warning" if kind == "warning" else str(data.get("level", "info"))
                )
                log = {
                    "time": now_iso(),
                    "level": level,
                    "source": str(data.get("source") or "core"),
                    "text": str(data.get("text")),
                }
        self._note_folder(go)
        if points is not None and self._on_points is not None:
            self._quietly(self._on_points, event.run, points)
        if log is not None and self._on_log is not None:
            self._quietly(self._on_log, event.run, log)
        if kind in ("run", "points", "progress"):
            self._changed(soft=soft)

    def _note_folder(self, go: _Go) -> None:
        session = go.session
        if session is None or go.folder is not None:
            return
        found = session.run_folder()
        if found is not None:
            with go.lock:
                go.folder = found

    def _core_log(self, go: _Go, text: str) -> None:
        """One warning line of the core into the run's log; held back until the run exists."""
        with go.lock:
            if not go.live:
                go.pending.append(text)
                return
        self._log_now(go, text)

    @staticmethod
    def _log_now(go: _Go, text: str) -> None:
        try:
            go.session.log(text, level="warning")  # type: ignore[union-attr]
        except Exception:  # the run is over: its log is closed
            pass

    # the pace of on_change

    def _changed(self, *, soft: bool = False) -> None:
        """Tell the window. `soft` changes (progress, points) wait their turn: one now, one
        trailing."""
        if self._on_change is None:
            return
        with self._notify:
            now = time.monotonic()
            if soft:
                wait = self._last_notice + _NOTIFY_EVERY - now
                if wait > 0:
                    if self._timer is None:
                        self._timer = threading.Timer(wait, self._trailing)
                        self._timer.daemon = True
                        self._timer.start()
                    return
            timer, self._timer = self._timer, None
            self._last_notice = now
        if timer is not None:
            timer.cancel()  # this call carries the latest state
        self._call()

    def _trailing(self) -> None:
        with self._notify:
            if self._timer is None:  # cancelled by a harder change
                return
            self._timer = None
            self._last_notice = time.monotonic()
        self._call()

    def _call(self) -> None:
        try:
            self._on_change()  # type: ignore[misc]
        except Exception:
            pass

    # helpers

    def _running_name(self) -> str | None:
        go = self._go
        if not self._active or go is None:
            return None
        return go.title

    def _find(self, ref: str):
        """`(plugin, entry)` of an experiment reference, or None."""
        for plugin in plugins.find(self._folders):
            if plugin.problem is not None:
                continue
            for entry in plugin.entries:
                if entry.kind == "experiment" and f"{plugin.name}:{entry.ref}" == ref:
                    return plugin, entry
        return None

    def _check(self, request: Request, running: str | None):
        found = self._find(request.experiment)
        if found is None:
            return {}, {}, (Blocker("unknown-experiment", (request.experiment,)),)
        plugin, entry = found
        converted, problems = experiments.check_parameters(entry, request.values)
        blockers = experiments.blockers(
            entry,
            self._live.view(),
            running=running,
            prepared=lambda name: environments.is_ready(name, plugin.folder),
        )
        return converted, problems, blockers


def _sentence(blockers: Iterable[Blocker], problems: Mapping[str, tuple]) -> str:
    found = [item.code for item in blockers]
    found += [f"{name}: {problem[0]}" for name, problem in problems.items()]
    return "The run cannot start: " + "; ".join(found) + "."
