"""One run, controlled: what a window asks of the core to run an experiment and follow it.

`RunControl` is the one object the run screen talks to. It makes the check, lends the
instruments the experiment needs from the live bench, runs a `Runner` on the loan, keeps the
PC awake, and brings everything back at the ending: whatever happens after the loan began,
the loan is given back exactly once (with the run's result), the PC is released and the
runner is closed, in that order. `Guard` (the keep-awake and the sleep check) is shared with
the command line. Standard library and `nanoapp_sdk` only; no Qt.
"""

from __future__ import annotations

import copy
import dataclasses
import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from nanoapp_core import awake, environments, experiments, export, names, plugins
from nanoapp_core import datafolder
from nanoapp_core.experiments import Blocker, Offer
from nanoapp_core.live import BenchRefused
from nanoapp_core.record import now_iso, read_json
from nanoapp_core.runstate import RunState
from nanoapp_core.declared import driver_decl, role_decls
from nanoapp_core.formcheck import ConfirmResult, FormCheck, FormResult, check_roles
from nanoapp_core.runner import (
    Event,
    Pick,
    Refused,
    RunResult,
    SaveTo,
    Runner,
    Settings,
    StoppedBeforeStart,
)

if TYPE_CHECKING:
    from nanoapp_core.live import Loan

_logger = logging.getLogger("nanoapp.core.runcontrol")

__all__ = [
    "Guard",
    "LeftBehind",
    "Pick",
    "Request",
    "RunControl",
    "RunRefused",
    "RunView",
]

_SLEEP_CHECK = 1.0  # seconds between two looks at the sleep watch
_NOTIFY_EVERY = 0.1  # progress and points tell the window at most this often
_ABANDON_WAIT = (
    5.0  # longest `abandon` waits for an ending that already has the loan back
)
_OVER_GRACE = 5.0  # longest `close` waits for the exports after the loan is back
_FINAL_WAIT = (
    10.0  # longest a note's thread waits for the record of a run that just ended
)
_THREAD_JOIN = 2.0
_ABANDON_START_WAIT = 5.0  # longest `abandon` waits for a start still under way
_FORCE_WAIT = 2.0  # longest a forced `abandon` waits for the start, and for the kill


@dataclass(frozen=True)
class Request:
    """What to run: an `Offer.ref`, the form's values (as typed or converted), and the
    words that name the run.

    `roles` are the form's picks: a role's `Pick` (a list role: a tuple of them in run order;
    an optional role: None or a `Pick`); None takes every bench channel of a list role and the
    bench channel of any other, with default settings and endings. A file parameter's value is
    `{"name", "data": bytes, "sha256"}` (a `path` may come with it and is ignored).
    """

    experiment: str
    values: Mapping[str, object]
    name: str = ""
    sample: str = ""
    notes: str = ""
    roles: Mapping[str, None | Pick | tuple[Pick, ...]] | None = None
    confirmation: tuple[
        str, ...
    ] = ()  # the lines the user confirmed (F9), for the record


@dataclass(frozen=True)
class RunView:
    """Everything a window shows of the run that is going, or of the last one.

    `state` is "idle" (no run yet, or a start that did not begin) or a `RunState` value.
    `done` and `total` are the progress as the experiment reported it (None when it never
    did); `remaining` comes from the rate of the reports. `elapsed` is in seconds on the
    injected clock and stops at the ending. `awake` is None when the PC is held awake (or
    there is no run), else the sentence why it is not. `busy` is true from the moment
    `start` took the loan until the loan is back, the PC released and the runner closed
    (`state` can already say "done"); a new `start` is refused while it is true.
    `exporting` is true from the ending until the exports the user's settings ask for
    were written or failed (`exported` and `export_problems` are final once it is false).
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
    busy: bool
    exporting: bool = False
    layout: Mapping | None = None  # {"columns", "plots"}, once the run's layout ran
    held: tuple[tuple[str, str, float | None, str], ...] = ()


@dataclass(frozen=True)
class LeftBehind:
    """What an `abandon` left behind: the experiment's worker processes still alive (their
    pids), the names of the instruments that were lent, and the sentences of what is not safe."""

    workers: tuple[int, ...] = ()
    instruments: tuple[str, ...] = ()
    not_safe: tuple[str, ...] = ()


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
    for the lines a user should read: the PC could not be held awake (or the hold was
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
        self._closing = threading.Lock()  # one closer at a time: a second waits for it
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
        """Release the hold and stop the check. Idempotent; a second caller returns only
        when the first has released."""
        with self._closing:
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
    """The remaining time, from the progress made while running: the first and the last
    report since the run began or resumed. A pause is not work: nothing is estimated while
    paused, and the rate starts again from the reports that follow a resume."""

    def __init__(self) -> None:
        self._first: tuple[float, int] | None = None
        self._last: tuple[float, int] | None = None
        self._total: int | None = None
        self._paused = False

    def add(self, now: float, done: int | None, total: int | None) -> None:
        if not isinstance(done, (int, float)) or not isinstance(total, (int, float)):
            self._total = None
            return
        self._total = total
        if self._paused:
            return
        self._last = (now, done)
        if self._first is None:
            self._first = self._last

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        if self._paused:
            self._paused = False
            self._first = self._last = None

    def remaining(self) -> float | None:
        if self._paused or self._first is None or self._last is None:
            return None
        if self._total is None:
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
    over: threading.Event = field(default_factory=threading.Event)  # everything is over
    freed: threading.Event = field(default_factory=threading.Event)  # not busy any more
    loan: "Loan | None" = None
    runner: Runner | None = None
    guard: Guard | None = None
    finisher: threading.Thread | None = None
    stop_asked: bool = False  # a Stop was asked for this run, whatever the moment
    live: bool = False  # runner.start returned: the run exists
    ended: bool = False
    abandoned: bool = False
    settled: threading.Event = field(
        default_factory=threading.Event
    )  # `start` returned
    contended: bool = False  # a start was refused "run-active" meanwhile
    holds: bool = (
        False  # this run holds the control's `_active` until its listeners return
    )
    expected: bool = False  # the loan was told the run's id
    notes_seq: int = 0
    notes_written: int = 0
    busy: bool = False  # the loan is out, or the PC held, or the runner open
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
    exporting: bool = False  # the exports of the ending are being written
    layout: Mapping | None = None  # the run's layout, once it came
    held: tuple[tuple[str, str, float | None, str], ...] = ()


_IDLE = RunView(
    "idle", None, "", "", None, None, 0, None, None, None, 0.0, None, None, (), None,
    None, (), False, (), (), None, False,
)  # fmt: skip


class RunControl:
    """The run screen's one object: check, start, pause, stop, view, close.

    `on_change()`, `on_points(run, points)`, `on_log(run, line)` and `on_layout(run, layout)`
    (the run's layout, `{"columns", "plots"}`, kept on the view) are called on core
    threads (the runner's, the finishing thread, a timer): the caller hops threads. They
    are called outside every lock; one that raises is logged once and changes nothing.
    `on_change` follows every change of the view, and at most about ten times a second for
    progress and points (the last one is never lost). `on_log` gets
    `{"time", "level", "source", "text"}` for every line of the run's log, and (with a
    run of None) for a core line held back for a run that was then refused. No step of the ending
    itself calls back before the loan is back (the runner's last events, on its own thread,
    may still reach `on_change` and `on_log` first). See `start` for the invariant of
    `run-active` and the ending listeners.

    `live` is the live bench (`view()`, `lend(roles)`, `reclaim(reason)`); `save(request)`
    gives the `SaveTo` (who and where); `exports()` the kinds to write after a run.

    Leaving: `begin_close()` asks the going run to stop and returns at once; `close(timeout)`
    waits for the ending. The window must not call `close()` on its GUI thread without a
    timeout. `abandon()` is the last resort, offered only as "Leave anyway". **Close the
    `RunControl` before the live bench**: the live bench's own `close()` pulls the drivers
    out from under a run that goes on.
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
        on_layout: Callable[[str, Mapping], None] | None = None,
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
        self._on_layout = on_layout
        self._clock = clock
        self._wall = wall
        self._keep_awake = keep_awake
        self._sleep_watch = sleep_watch
        self._settings = settings or Settings()
        self._forms = FormCheck(
            self._folders,
            offered=self._offered_channels,
            endings=self._endings_of,
            env=self._settings.env,
        )
        self._lock = threading.Lock()
        self._go: _Go | None = None  # the run being started, going, or the last one
        self._shown: _Go | None = None  # the one the view tells (set once lent)
        self._active = False
        self._closed = False
        self._quiet = False  # after close() said everything is over, or abandon()
        self._left = LeftBehind()
        self._notify = threading.Condition(threading.Lock())
        self._flying: list[int] = []  # threads inside `on_change`
        self._last_notice = float("-inf")
        self._timer = None
        self._pace: Callable[[], float] = time.monotonic  # seams of the throttle
        self._make_timer: Callable = threading.Timer
        self._ended: list[Callable[[RunResult | None], None]] = []
        self._free: list[Callable[[], None]] = []
        self._reported: set[str] = set()  # once per label and run
        self._local = threading.local()  # `go` while this thread calls the listeners
        self._notes_lock = threading.Lock()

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
        running = self._running_name()
        if running is not None:  # told "run-active": an ending's call is owed to it
            with self._lock:
                if self._active and self._go is not None:
                    self._go.contended = True
        return self._check(request, running)

    def form(self, request: Request) -> FormResult:
        """What the form shows for `request`: the core's own problems (parameters, files,
        picks) and, when there are none, the experiment's `check` and `layout`, asked of its
        worker (`FormCheck`). `check` stays as it was (synchronous, no worker, the blockers
        too); this call may block up to the worker's timeout, so the bridges make it on a
        background job. Start is allowed only when `ok` here and `check` has no blockers."""
        return self._forms.form(request)

    def confirm(self, request: Request) -> ConfirmResult:
        """The lines of the Before-this-run dialog (F9), from the experiment's `confirm`.
        `start` does not ask for confirmation itself. May block like `form`."""
        return self._forms.confirm(request)

    def declared(self, ref: str) -> Mapping | None:
        """The manifest block of an experiment (`Offer.ref`), None when unknown: the queue
        reads the settings of its roles from it."""
        found = self._find(ref)
        return None if found is None else found[1].declared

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
            names.plain_text(declared.get("name")) or entry.ref,
            request.name,
            [(n, values.get(n), units.get(n, "")) for n in declared.get("in_name", ())],
        )

    # the run

    def on_ended(
        self, listener: Callable[[RunResult | None], None]
    ) -> Callable[[], None]:
        """Call `listener(result)` once each run is over, last of the ending: loan given
        back, PC released, runner closed, exports written, `on_change` told, `busy` false.
        `result` is None when nothing began (a start that raised after the lend). Runs on
        the thread that ended the run, which may be a `start` caller's, outside every
        lock; one that raises is logged once. Returns the call that removes the listener."""
        with self._lock:
            self._ended.append(listener)

        def remove() -> None:
            with self._lock:
                if listener in self._ended:
                    self._ended.remove(listener)

        return remove

    def on_free(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call `listener()` each time the control lets a run go: after the ending
        listeners have all returned and `start` is allowed again. Not called when a
        listener's own start took the control over. It is the call owed to a caller that
        was told `run-active` during the ending listeners, when no ending call is left to
        come for it. Same thread and rules as `on_ended`: outside every lock, one that
        raises is logged once. Returns the call that removes the listener."""
        with self._lock:
            self._free.append(listener)

        def remove() -> None:
            with self._lock:
                if listener in self._free:
                    self._free.remove(listener)

        return remove

    def start(self, request: Request) -> str:
        """Check, lend, run: the run id once the experiment is going.

        Raises `RunRefused` (the blockers and problems `check` gives, or why the lend the
        bench refuses; `run-active` while the last run still holds the control) or the
        runner's `Refused`. Whatever happens after the loan began, it is given back exactly
        once, the PC released and the runner closed. A Stop asked at any moment of the
        start is honoured: before `runner.start` nothing begins ("stopped before it
        began"), after it the run is stopped. Once the run exists only the runner ends it:
        an exception asks the runner to stop and the normal ending follows.

        The invariant: a start refused `run-active` always has a call of the ending
        listeners still to come. It is refused from the moment it took the control until
        the listeners of that run's ending have all returned, and `busy` is false before
        they are called. The thread that is itself calling those listeners may start the
        next run (its start takes the control over); no other may. A start refused before
        the loan (nothing lent) tells the listeners `None` when a start was refused
        meanwhile. A caller told `run-active` can therefore always wait for the next ending,
        or, when it was told during the ending's own listeners (no ending call is left for
        it), for the free call of `on_free`, made once the control is released.
        """
        with self._lock:
            if self._closed:
                raise RunRefused("The run control closed.", (Blocker("closed", ()),))
            if self._active:
                if not self._own_ending():
                    if self._go is not None:
                        self._go.contended = True
                    name = self._running_name() or ""
                    raise RunRefused(
                        "A run is already going.", (Blocker("run-active", (name,)),)
                    )
                self._go.holds = False  # the listener's start takes the control over
            self._active = True
            self._reported.clear()
            go = _Go(request, previous=self._go)
            go.holds = True
            self._go = go
        try:
            return self._start(go, request)
        except BaseException as error:
            self._abort(go, error)
            raise
        finally:
            go.settled.set()

    def _start(self, go: _Go, request: Request) -> str:
        converted, problems, blockers = self._check(request, None)
        if problems or blockers:
            raise RunRefused(_sentence(blockers, problems), blockers, problems)
        plugin, entry = self._find(request.experiment)  # type: ignore[misc]
        go.title = names.plain_text(entry.declared.get("name")) or entry.ref
        try:
            loan = self._live.lend(self._lend_names(entry, request))
        except BenchRefused as error:
            code = {"lent": "bench-busy", "busy": "bench-busy"}.get(
                error.code, error.code
            )
            if code == "bench-busy" or error.detail in (None, ""):
                detail = ()
            elif isinstance(error.detail, (tuple, list)):
                # held (role, channel, value, unit), output-not-zero (role, value)
                detail = tuple(error.detail)
            else:
                detail = (error.detail,)
            blocker = Blocker(code, detail)
            raise RunRefused(
                f"The bench cannot lend the instruments: {error}", (blocker,)
            ) from None
        go.loan = loan
        with go.lock:
            go.busy = True
            go.started, go.t0 = self._wall(), self._clock()
            go.no_limits = tuple(sorted(loan.accepted))
            go.simulated = bool(loan.simulated)
        with self._lock:
            self._shown = go
        self._changed()
        runner = Runner(
            self._folders,
            loan.bench,
            on_event=lambda event: self._on_event(go, event),
            instruments=loan.instruments,
            settings=self._settings,
        )
        with go.lock:
            go.runner = runner
        go.guard = Guard(
            f"NanoApp is running {go.title}",
            lambda text: self._core_log(go, text),
            keep_awake=self._keep_awake,
            sleep_watch=self._sleep_watch,
            changed=self._changed,
        )
        go.guard.open()
        save_to = self._save(request)
        with go.lock:  # the last look before the run is made
            asked = go.stop_asked
        if asked:
            raise StoppedBeforeStart("Stopped before the run started.")
        run = runner.start(
            request.experiment,
            converted,
            accept_no_limits=loan.accepted,
            save=save_to,
            held=loan.held,
            roles=request.roles,
            confirmation=request.confirmation,
        )
        # From here the run exists: only the runner's own ending ends it.
        with go.lock:
            go.live = True
            go.run = go.run or run
            pending, go.pending = go.pending, []
            asked = go.stop_asked
        self._launch(go)
        self._quietly(self._expect, go, run)
        if asked:  # a Stop came while `runner.start` was entered: it ignored it
            self._quietly(runner.stop)
        self._note_folder(go)
        for text in pending:
            self._log_now(go, text)
        self._changed()
        return run

    def _launch(self, go: _Go) -> None:
        thread = threading.Thread(
            target=self._finish, args=(go,), name="runcontrol-finish", daemon=True
        )
        thread.start()
        go.finisher = thread

    def _abort(self, go: _Go, error: BaseException) -> None:
        """A start raised. Once the run exists the runner ends it (asked to stop);
        else a begun start is ended one way, and one that never lent has no ending."""
        if go.live:
            runner = go.runner
            if runner is not None:
                self._quietly(runner.stop)
            if go.finisher is None:  # no thread will wait for the ending: do it here
                self._finish(go)
            return
        if go.loan is None:  # nothing was lent
            with go.lock:
                go.ended = True
            go.freed.set()
            go.over.set()
            if go.contended:  # a start was told to wait for this ending
                self._notify_ended(go, None)
                return
            with self._lock:
                if self._go is go:
                    self._go = go.previous
                released = self._release(go)
            if released:
                self._notify_free()
            return
        unknown = bool(getattr(error, "not_safe_unknown", False))
        self._end(go, getattr(error, "run_result", None), error if unknown else None)

    def _finish(self, go: _Go) -> None:
        """The run's own thread: wait for its end, then end everything. A run that began
        never ends as "nothing began": no result is not known safe."""
        unknown = None
        try:
            result = go.runner.wait()  # type: ignore[union-attr]
        except BaseException as error:
            result, unknown = None, error
        if result is None and unknown is None:
            unknown = RuntimeError("The run ended without a result.")
        self._end(go, result, unknown)

    def _end(
        self, go: _Go, result: RunResult | None, unknown: BaseException | None
    ) -> None:
        """The ending, once, every step guarded so none skips a later one: result into the
        view, loan back, PC released, runner closed, exports, final view, `on_change`,
        listeners. No ending step of its own runs a callback before the loan is back
        (the runner's last events may still reach `on_change` and the log)."""
        told = result
        if result is None and unknown is not None and go.live:
            reason = f"{type(unknown).__name__}: {unknown}"
            told = RunResult(
                go.run or "", RunState.FAILED, reason, None, False, (reason,), go.folder
            )
        folder = None if result is None else result.folder
        kinds = [] if folder is None else self._kinds()
        held = self._quietly(self._held_rows, go, told) or ()
        with go.lock:
            if go.ended:
                return
            go.ended = True
            go.result = told
            go.held = held
        try:
            self._quietly(
                self._apply,
                go,
                result if result is not None else told,
                unknown,
                bool(kinds),
            )
            loan = go.loan
            if loan is not None:
                lent = (
                    tuple(sorted(loan.bench.instruments)) if unknown is not None else ()
                )
                if lent:
                    self._step(
                        go, "The loan could not be given back to the bench",
                        loan.give_back, result, not_safe_unknown=lent,
                    )  # fmt: skip
                else:
                    self._step(
                        go, "The loan could not be given back to the bench",
                        loan.give_back, result,
                    )  # fmt: skip
            if go.guard is not None:
                self._quietly(go.guard.close)
            if go.runner is not None:
                self._step(go, "The runner could not be closed", go.runner.close)
            self._quietly(self._deliver_held, go)
            self._quietly(self._count_points, go, result)
        finally:
            with self._lock:
                if told is None and unknown is None and self._shown is go:
                    self._shown = None  # nothing began: the view goes back to idle
            with go.lock:
                go.busy = False
            go.freed.set()
            try:
                if folder is not None:
                    if kinds:
                        self._changed()  # the window hears that the exports begin
                    self._quietly(self._export, go, folder, kinds)
                self._changed()
            finally:
                go.over.set()
        self._notify_ended(go, told)

    def _guarded(self, label: str, call: Callable, *args, **kwargs):
        """Call `call`; an exception is logged once per `label` and run, and changes
        nothing."""
        try:
            return call(*args, **kwargs)
        except Exception as error:
            self._log_once(label, error)
            return None

    def _log_once(self, label: str, error: Exception) -> None:
        with self._lock:
            first = label not in self._reported
            self._reported.add(label)
        if first:
            _logger.warning("%s %s: %s", label, type(error).__name__, error)

    def _step(self, go: _Go, sentence: str, call: Callable, *args, **kwargs) -> None:
        """An ending step that must reach the view when it fails."""
        try:
            call(*args, **kwargs)
        except Exception as error:
            self._log_once(sentence, error)
            with go.lock:
                go.export_problems += (f"{sentence}: {error}",)

    def _notify_ended(self, go: _Go, result: RunResult | None) -> None:
        """Call the ending listeners, with the control still held by this run (a start by
        another thread is refused `run-active`: the listeners are still to come) and
        release it once they have all returned."""
        with self._lock:
            listeners = list(self._ended)
        before = getattr(self._local, "go", None)
        self._local.go = go
        try:
            for listener in listeners:
                self._guarded("the ending listener", listener, result)
        finally:
            self._local.go = before
            with self._lock:
                released = self._release(go)
            if released:
                self._changed()  # a check made while it was held was told run-active
                self._notify_free()

    def _notify_free(self) -> None:
        """Outside the lock, after `_release` freed the control: the free listeners."""
        with self._lock:
            listeners = list(self._free)
        for listener in listeners:
            self._guarded("the free listener", listener)

    def _release(self, go: _Go) -> bool:
        """Under the lock: this run lets the control go (unless a later run took it); whether it did."""
        if go.holds:
            go.holds = False
            self._active = False
            return True
        return False

    def _own_ending(self) -> bool:
        """True on the thread that is calling the ending listeners of the run now held."""
        mine = getattr(self._local, "go", None)
        return mine is not None and mine is self._go

    def _expect(self, go: _Go, run: str | None) -> None:
        """Tell the loan which run it belongs to (readings of any other are ignored)."""
        with go.lock:
            loan = go.loan
            if loan is None or not run or go.expected or go.ended:
                return
            go.expected = True
        loan.expect(run)

    def _quietly(self, call: Callable, *args, **kwargs):
        label = getattr(call, "__name__", None) or repr(call)
        return self._guarded(label, call, *args, **kwargs)

    def _apply(
        self,
        go: _Go,
        result: RunResult | None,
        unknown: BaseException | None,
        exporting: bool = False,
    ) -> None:
        with go.lock:
            if go.abandoned:
                return
            go.exporting = (
                exporting  # with the final state: no view says one without the other
            )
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

    def _deliver_held(self, go: _Go) -> None:
        """Core lines held back for a run that never began go to `on_log` with no run."""
        with go.lock:
            held, go.pending = go.pending, []
        for text in held:
            line = {
                "time": now_iso(),
                "level": "warning",
                "source": "core",
                "text": text,
            }
            if self._on_log is not None:
                self._guarded("on_log", self._on_log, None, line)

    def _count_points(self, go: _Go, result: RunResult | None) -> None:
        """The final `points` is what the record kept, not what the events counted."""
        with go.lock:
            folder = go.folder or (None if result is None else result.folder)
        if folder is None:
            return
        try:
            kept = int(read_json(folder / "run.json")["points"])
        except OSError, ValueError, KeyError, TypeError:
            return
        with go.lock:
            go.points = kept

    def _kinds(self) -> list[str]:
        try:
            return list(self._exports())
        except Exception:
            return []

    def _export(self, go: _Go, folder: Path, kinds: list[str]) -> None:
        written: list[Path] = []
        problems: list[str] = []
        try:
            written, problems = export.after_run(folder, kinds)
        except Exception as error:
            problems = [f"The exports could not be written: {error}"]
        finally:
            with go.lock:
                go.exported = tuple(written)
                go.export_problems = go.export_problems + tuple(problems)
                go.exporting = False

    # control of the going run

    def pause(self) -> None:
        self._runner("pause").pause()

    def resume(self) -> None:
        self._runner("resume").resume()

    def stop(self) -> bool:
        """Ask the run being started or going to stop; True when a Stop was started or
        remembered. Never lost: `start` looks at the record right before and right after
        `runner.start`."""
        with self._lock:
            go = self._go
        if go is None or go.over.is_set():
            return False
        with go.lock:
            go.stop_asked = True
            runner = go.runner
            live = go.live
        if runner is None:  # the start has not made its runner yet
            return True
        if self._quietly(runner.stop):
            return True
        return not live  # between "runner made" and "runner.start": `start` sees it

    def _runner(self, action: str) -> Runner:
        go = self._go
        runner = None if go is None else go.runner
        if runner is None or go.over.is_set():  # type: ignore[union-attr]
            raise Refused(f"Cannot {action}: no run active.")
        return runner

    def set_notes(self, notes: str) -> None:
        """Change the notes of the going run (through its record, at once) or of the last
        one (in its saved record, on a small thread: this never waits on the run). A
        failure there comes back as a warning through `on_log`. ValueError when there is
        no saved run."""
        with self._lock:
            go = self._shown
        if go is None:
            raise ValueError("There is no run to add notes to.")
        runner = go.runner
        with go.lock:
            ended, folder = go.ended, go.folder
            previous = go.request.notes
        if runner is not None and go.live and not ended:
            try:
                runner.set_notes(notes)
            except Refused:
                pass  # it ended meanwhile, or it is not saved: the record on disk
            else:
                self._noted(go, notes)
                return
        if folder is None:
            raise ValueError("The run was not saved: there is no record for notes.")
        self._noted(go, notes)
        with go.lock:
            go.notes_seq += 1
            seq = go.notes_seq
        threading.Thread(
            target=self._write_notes,
            args=(go, folder, notes, previous, seq),
            name="runcontrol-notes",
            daemon=True,
        ).start()

    def _noted(self, go: _Go, notes: str) -> None:
        with go.lock:
            go.request = dataclasses.replace(go.request, notes=notes)
        self._changed()

    def _write_notes(
        self, go: _Go, folder: Path, notes: str, previous: str, seq: int
    ) -> None:
        try:
            if go.runner is not None and go.live:
                go.runner.wait(_FINAL_WAIT)  # its record is closed before this returns
            with self._notes_lock:  # one write at a time, and an older text never last
                with go.lock:
                    stale = seq < go.notes_written
                    go.notes_written = max(go.notes_written, seq)
                if not stale:
                    datafolder.set_notes(folder, notes)
        except Exception as error:
            with go.lock:
                if go.request.notes == notes:
                    go.request = dataclasses.replace(go.request, notes=previous)
            line = {
                "time": now_iso(),
                "level": "warning",
                "source": "core",
                "text": f"The notes could not be saved: {error}",
            }
            if self._on_log is not None:
                self._guarded("on_log", self._on_log, go.run, line)
            self._changed()

    def view(self) -> RunView:
        with self._lock:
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
                None if guard is None else guard.awake, go.busy, go.exporting,
                copy.deepcopy(go.layout), go.held,
            )  # fmt: skip

    def wait(self, timeout: float | None = None) -> RunResult | None:
        """The result of the going or last run, once everything is over (exports too);
        None when it is not over in time or nothing began."""
        go = self._go
        if go is None or not go.over.wait(timeout):
            return None
        return go.result

    def begin_close(self) -> None:
        """Ask the going run to stop and refuse any later `start`; returns at once.
        Idempotent, safe from any thread (the GUI's included)."""
        with self._lock:
            self._closed = True
            go = self._go
        if go is not None and not go.freed.is_set():
            self.stop()

    def close(self, timeout: float | None = None) -> bool:
        """`begin_close()`, then wait for the ending up to `timeout` seconds (None: as long
        as it takes). True when everything is over (`busy` is false): the loan is back, the
        PC released, the runner closed. After a True, `on_change` is never called again.
        False means the run did not end in time: nothing was reclaimed (`abandon()` is the
        last resort, and only the window's "Leave anyway"). Idempotent, safe from any
        thread; do not call it on a GUI thread without a timeout. Close this before the
        live bench."""
        self.begin_close()
        self._forms.close()  # the form's workers go with the control
        with self._lock:
            go = self._go
        freed = go is None or go.freed.wait(timeout)
        if freed:
            self._silence()
            if go is not None:  # the exports and the listeners, which tell no window
                if not go.over.wait(_OVER_GRACE) and go.exporting:
                    _logger.warning(
                        "The exports of %s were still being written after %s s; they go on"
                        " in the background and are lost if the app quits.",
                        go.folder,
                        _OVER_GRACE,
                    )
        return freed

    def abandon(self, reason: str = "", *, force: bool = False) -> bool:
        """The last resort for a run that will not end, offered only as "Leave anyway".

        Asks the runner to stop (a start still inside `runner.start` then ends as
        stopped before it began and never spawns the experiment), waits for a start still
        under way to return (up to `_ABANDON_START_WAIT`; if it does not, nothing is
        reclaimed and this returns False: "none alive" cannot be trusted while a start can
        still make one), kills the experiment's worker process and waits until it is gone
        (False, reclaiming nothing, if that cannot be confirmed). Then the live bench's
        `reclaim(reason)` takes the loan back (every lent role recorded not safe), the PC
        is released, the ending listeners are called with a failed, not safe result, the
        view says failed and NOT safe, and `on_change` goes quiet. The view says so only
        when the reclaim really took the loan back; if the run's own ending had given it
        back first, that ending's result stands. The drivers are the bench's and not
        touched. True when nothing is left lent. Safe from any thread.

        `force=True` is only for an explicit second "Leave anyway", after a plain `abandon`
        returned False: it never waits for what already failed. It asks the runner to stop
        and tries once more to kill the experiment's worker (each wait bounded by
        `_FORCE_WAIT`), then reclaims the loan even when the start has not returned or the
        worker could not be confirmed dead, marks the run failed and not safe, tells the
        ending listeners, and returns True. A worker left alive is not touched again: the
        bench's close, which the caller goes on to, stops the driver workers."""
        with self._lock:
            self._closed = True
            go = self._go
        if go is None or go.freed.is_set():
            self._silence()
            return True
        with go.lock:
            go.stop_asked = True  # a start still going never begins
        if not self._stop_start(go, _FORCE_WAIT if force else _ABANDON_START_WAIT):
            if not force:
                return False
        with go.lock:
            runner = go.runner
        if runner is not None:
            killed = self._kill(runner, _FORCE_WAIT if force else None)
            if not killed and not force:
                return False
        workers = self._experiment_pids(go, runner)
        sentence = (
            f"The run of {go.title or 'an experiment'} did not end and was abandoned."
        )
        reclaim = getattr(self._live, "reclaim", None)
        reclaimed = go.loan is None  # nothing was lent: nothing to take back
        if reclaim is not None:
            reclaimed = self._guarded("reclaim", reclaim, reason or sentence) is True
        if go.guard is not None:
            self._quietly(go.guard.close)
        told = RunResult(
            go.run or "", RunState.FAILED, sentence, None, False, (sentence,), go.folder
        )
        with go.lock:
            mark = reclaimed or not go.ended  # else its own ending gave the loan back
            if mark:
                go.abandoned = go.ended = True
                go.result = told
                go.t_end = go.t_end if go.t_end is not None else self._clock()
                go.state, go.safe, go.error = "failed", False, sentence
                go.not_safe = (sentence,)
                go.busy = False
                go.exporting = False
        if mark:
            self._left = LeftBehind(
                workers,
                () if go.loan is None else tuple(sorted(go.loan.bench.instruments)),
                go.not_safe,
            )
            go.freed.set()
            self._silence()
            go.over.set()
            if runner is not None:  # its ending goes on by itself; nobody waits for it
                threading.Thread(
                    target=self._quietly,
                    args=(runner.close,),
                    name="runcontrol-abandoned",
                    daemon=True,
                ).start()
            self._notify_ended(go, told)
        else:
            go.freed.wait(_ABANDON_WAIT)
            self._silence()
        return True

    def left_behind(self) -> LeftBehind:
        """What the last `abandon` that took the loan back left behind (empty before one).
        Safe from any thread."""
        return self._left

    def _experiment_pids(self, go: _Go, runner: Runner | None) -> tuple[int, ...]:
        """The pids of the experiment's workers alive (the drivers' are the bench's)."""
        if runner is None:
            return ()
        pids = self._quietly(runner.worker_pids) or []
        drivers = set() if go.loan is None else set(go.loan.instruments.pids())
        return tuple(p for p in pids if p not in drivers)

    def _kill(self, runner: Runner, wait: float | None) -> bool:
        """Kill the experiment's worker; True when none is alive afterwards. With `wait`,
        the kill goes on a thread of its own and a False is answered when it has not
        returned in time."""
        if wait is None:
            return self._quietly(runner.kill_experiment) is True
        answer: list[object] = []
        thread = threading.Thread(
            target=lambda: answer.append(self._quietly(runner.kill_experiment)),
            name="runcontrol-kill",
            daemon=True,
        )
        thread.start()
        thread.join(wait)
        return answer == [True]

    def _stop_start(self, go: _Go, wait: float = _ABANDON_START_WAIT) -> bool:
        """Ask the runner to stop until the start under way has returned; False when it
        has not within `wait`. Asked again each turn: a Stop that came
        before `runner.start` entered is forgotten by it."""
        deadline = time.monotonic() + wait
        while True:
            with go.lock:
                runner = go.runner
            if runner is not None:
                self._quietly(runner.stop)
            left = deadline - time.monotonic()
            if go.settled.wait(max(0.0, min(0.05, left))):
                return True
            if left <= 0:
                return False

    def _silence(self) -> None:
        """No more `on_change`, the trailing one included."""
        me = threading.get_ident()
        with self._notify:
            self._quiet = True
            timer, self._timer = self._timer, None
            # a call already inside the window finishes before we say it is quiet
            self._notify.wait_for(lambda: all(i == me for i in self._flying), 2.0)
        if timer is not None:
            timer.cancel()

    # what comes from the runner

    def _on_event(self, go: _Go, event: Event) -> None:
        data = event.data
        kind = event.kind
        points = log = layout = None
        soft = False
        changed = False
        with go.lock:
            ended = go.ended
            if go.run is None and event.run and not ended:
                go.run = event.run
            if ended:  # the ending carries the result: later events change no view
                pass
            elif kind == "run":
                state = str(data.get("state"))
                go.state = state
                if state == "paused":
                    go.rate.pause()
                else:
                    go.rate.resume()
                if state in ("done", "aborted", "failed"):
                    go.t_end = go.t_end if go.t_end is not None else self._clock()
                    go.safe = data.get("safe")
                    go.not_safe = tuple(data.get("not_safe") or ())
                    go.error = data.get("error")
                    go.error_detail = data.get("error_detail")
                changed = True
            elif kind == "points":
                go.points += len(data.get("points") or [])
                changed = soft = True
            elif kind == "layout":
                layout = {
                    "columns": list(data.get("columns") or []),
                    "plots": list(data.get("plots") or []),
                }
                go.layout = copy.deepcopy(
                    layout
                )  # the view and the listener each own theirs
                changed = True
            elif kind == "progress":
                go.done, go.total = data.get("done"), data.get("total")
                go.rate.add(self._clock(), go.done, go.total)
                changed = soft = True
            if kind == "points":
                points = list(data.get("points") or [])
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
        if not ended:
            self._quietly(self._note_folder, go)
        if points is not None and self._on_points is not None:
            self._guarded("on_points", self._on_points, event.run, points)
        if layout is not None and self._on_layout is not None:
            self._guarded(
                "on_layout", self._on_layout, event.run, copy.deepcopy(layout)
            )
        if log is not None and self._on_log is not None:
            self._guarded("on_log", self._on_log, event.run, log)
        if kind == "run" and event.run:
            self._quietly(self._expect, go, event.run)
        if changed:
            self._changed(soft=soft)

    @staticmethod
    def _held_rows(go: _Go, result: RunResult) -> tuple:
        """What the run left held, `(role, channel, value, unit)`: the channel is
        `instrument:channel` text of what the run bound (`result.bound`; "" when unknown)."""
        rows = []
        for binding, item in (result.held or {}).items():
            if not isinstance(item, Mapping):
                continue
            channel = (result.bound or {}).get(binding, "")
            value = item.get("value")
            rows.append(
                (
                    binding,
                    channel,
                    None if value is None else float(value),
                    str(item.get("unit") or ""),
                )
            )
        return tuple(rows)

    def _note_folder(self, go: _Go) -> None:
        runner = go.runner
        if runner is None or go.folder is not None:
            return
        found = runner.run_folder()
        if found is not None:
            with go.lock:
                go.folder = found

    def _core_log(self, go: _Go, text: str) -> None:
        """One warning line of the core into the run's log; held back until the run exists
        (and given to `on_log` with no run if it never does)."""
        with go.lock:
            if not go.live:
                go.pending.append(text)
                return
        self._log_now(go, text)

    @staticmethod
    def _log_now(go: _Go, text: str) -> None:
        try:
            go.runner.log(text, level="warning")  # type: ignore[union-attr]
        except Exception:  # the run is over: its log is closed
            pass

    # the pace of on_change

    def _changed(self, *, soft: bool = False) -> None:
        """Tell the window. `soft` changes (progress, points) wait their turn: one now, one
        trailing. Never after `close()` said everything is over, or `abandon()`."""
        if self._on_change is None:
            return
        with self._notify:
            if self._quiet:
                return
            now = self._pace()
            if soft:
                wait = self._last_notice + _NOTIFY_EVERY - now
                if wait > 0:
                    if self._timer is None:
                        self._timer = self._make_timer(wait, self._trailing)
                        self._timer.daemon = True
                        self._timer.start()
                    return
            timer, self._timer = self._timer, None
            self._last_notice = now
            self._flying.append(threading.get_ident())
        if timer is not None:
            timer.cancel()  # this call carries the latest state
        self._call()

    def _trailing(self) -> None:
        with self._notify:
            if self._timer is None or self._quiet:  # cancelled by a harder change
                return
            self._timer = None
            self._last_notice = self._pace()
            self._flying.append(threading.get_ident())
        self._call()

    def _call(self) -> None:
        """Call the window (registered in `_flying` by the caller)."""
        try:
            self._guarded("on_change", self._on_change)  # type: ignore[arg-type]
        finally:
            with self._notify:
                self._flying.remove(threading.get_ident())
                self._notify.notify_all()

    # helpers

    def _running_name(self) -> str | None:
        go = self._go
        if not self._active or go is None or self._own_ending():
            return None
        return go.title

    def _offered_channels(self) -> dict[str, list[str]]:
        """Each role's bench channels (texts, in bench order) as the live bench shows them."""
        found: dict[str, list[str]] = {}
        view = self._live.view()
        for item in view.roles if view is not None else ():
            channels = found.setdefault(item.role or item.name, [])
            if item.channel is not None and item.missing is None:
                channels.append(item.channel)
        return found

    def _endings_of(self, role, channel: str) -> tuple[str, ...]:
        """The endings the driver bound to `channel` declares for the role's kind."""
        view = self._live.view()
        instrument = channel.partition(":")[0]
        try:
            driver = next(i.driver for i in view.instruments if i.name == instrument)
            entry = plugins.resolve(plugins.find(self._folders), driver, "driver")
            decl = driver_decl(entry.declared).kinds.get(role.kind)
        except StopIteration, plugins.PluginNotFound, ValueError:
            return ("zero", "hold")  # the start's own check says what is wrong
        return decl.at_end if decl is not None else ()

    def _lend_names(self, entry, request: Request) -> list[str]:
        """The live bench's role names to lend: those the request's picks use (a list role's
        channels are "role[i]"), or every one the bench has for the experiment's roles.
        A list role's names come in PICK order: the run numbers its bindings in that order
        (`check_roles`) and `LiveBench.lend` maps `role[i]` to the i-th name it is given."""
        view = self._live.view()
        seen = list(view.roles) if view is not None else []
        names: list[str] = []
        for decl in role_decls(entry.declared):
            wanted = order = None
            if request.roles is not None and decl.name in request.roles:
                given = request.roles[decl.name]
                if given is None:
                    continue  # an optional role left out: nothing to lend
                picks = given if isinstance(given, (tuple, list)) else (given,)
                order = [pick.channel for pick in picks]
                wanted = set(order)
            keep = [
                item
                for item in seen
                if (item.role or item.name) == decl.name
                and item.channel is not None
                and (wanted is None or item.channel in wanted)
            ]
            if not keep and decl.shape == "one" and wanted is None:
                names.append(decl.name)  # the bench says why it cannot be lent
            if order is not None:  # the run numbers a list's bindings in pick order
                keep.sort(key=lambda item: order.index(item.channel))
            names += [item.name for item in keep]
        return names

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
        if request.roles is not None:
            _, found = check_roles(
                role_decls(entry.declared),
                self._offered_channels(),
                request.roles,
                endings=self._endings_of,
            )
            for item in found:
                problems.setdefault(
                    item["field"] or "roles", ("bad-pick", (item["message"],))
                )
        blockers = experiments.blockers(
            entry,
            self._live.view(),
            running=running,
            prepared=lambda name: environments.is_ready(name, plugin.folder),
            roles=request.roles,
        )
        if (
            request.roles is not None
        ):  # the picks, not the bench's whole list, are counted
            blockers = tuple(
                b
                for b in blockers
                if not (
                    b.code in ("list-too-short", "list-too-long")
                    and b.detail[0] in request.roles
                )
            )
        if running is None and any(b.code == "run-active" for b in blockers):
            # a loan this control did not make: no ending of ours will follow, so it is
            # never "a run going" (a caller told that waits for an ending that never comes)
            kept = [b for b in blockers if b.code not in ("run-active", "bench-busy")]
            kept.append(Blocker("bench-busy"))
            blockers = tuple(
                sorted(kept, key=lambda item: experiments._ORDER.index(item.code))
            )
        return converted, problems, blockers


def _sentence(blockers: Iterable[Blocker], problems: Mapping[str, tuple]) -> str:
    found = [item.code for item in blockers]
    found += [f"{name}: {problem[0]}" for name, problem in problems.items()]
    return "The run cannot start: " + "; ".join(found) + "."
