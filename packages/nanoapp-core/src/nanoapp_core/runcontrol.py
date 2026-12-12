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
import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_sdk.tooling.manifest import ExperimentSpec

from nanoapp_core import (
    awake,
    datafolder,
    environments,
    experiments,
    export,
    names,
    plugins,
)
from nanoapp_core.actor import Actor, Lane
from nanoapp_core.errors import Refused, RunRefused, StoppedBeforeStart
from nanoapp_core.experiments import Offer
from nanoapp_core.formcheck import ConfirmResult, FormCheck, FormResult, check_roles
from nanoapp_core.live.views import Loan
from nanoapp_core.record import now_iso
from nanoapp_core.jsonio import read_json
from nanoapp_core.runner import Event, Pick, Runner, RunSettings, SaveTo, _RunEffects
from nanoapp_core.runstate import (
    RELEASE_STEPS,
    AbandonRequested,
    Annotated,
    CloseRequested,
    Cond,
    Contended,
    ControlBegan,
    Exported,
    GaveUp,
    ListenersDone,
    LoanBack,
    Machine,
    Phase,
    Reclaimed,
    RecordClosed,
    RunResult,
    RunState,
    Shown,
    StartOver,
    StartRequested,
    StopRequested,
    Unshown,
    holds,
)
from nanoapp_sdk.problem import Problem

_logger = logging.getLogger("nanoapp.core.runcontrol")

__all__ = [
    "Guard",
    "LeftBehind",
    "Pick",
    "Request",
    "RunControl",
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
_SILENCE_WAIT = 2.0  # longest `close` waits a window call already under way
_HOLDER_WAIT = (
    10.0  # longest a reader waits for the start that holds the slot to take `_go`
)
_FORCE_WAIT = 2.0  # longest a forced `abandon` waits for the start, and for the kill


@dataclass(frozen=True)
class Request:
    """What to run: an `Offer.ref`, the form's parameters (as typed or converted), and the
    words that name the run.

    `roles` are the form's picks: a role's `Pick` (a list role: a tuple of them in run order;
    an optional role: None or a `Pick`); None takes every bench channel of a list role and the
    bench channel of any other, with default settings and at_end values. A file parameter's value is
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
    kept: tuple[tuple[str, str, float | None, str], ...] = ()
    keep_zeroed: tuple[str, ...] = ()  # "keep" roles brought to zero instead


@dataclass(frozen=True)
class LeftBehind:
    """What an `abandon` left behind: the experiment's worker processes still alive (their
    pids), the names of the instruments that were lent, and the sentences of what is not safe."""

    workers: tuple[int, ...] = ()
    instruments: tuple[str, ...] = ()
    not_safe: tuple[str, ...] = ()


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
        # the changes that need an order (the hold, closed) run on this lane, one at a
        # time: a second closer queues behind the first
        self._lane = Lane("guard")
        self._hold = None
        self._awake: str | None = None
        self._closed = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def awake(self) -> str | None:
        """None while the PC is held awake; else the sentence why it is not."""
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
            if not self._lane.call(self._take, hold):  # closed meanwhile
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
        self._lane.call(self._shut)
        self._lane.close()

    def _take(self, hold) -> bool:
        """On the lane: keep `hold`, unless the guard closed already."""
        if self._closed:
            return False
        self._hold = hold
        return True

    def _shut(self) -> None:
        """On the lane: the one closing."""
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
        self._lane.call(self._lost_now, sentence)

    def _lost_now(self, sentence: str) -> None:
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
    """One run's bookkeeping, from `start` to its ending. What the window shows of it
    lives in the model (`Shown`, under `key`), written through `RunControl._annotate`.
    Each field has one writer: the start's thread (`runner`, `guard`, `finisher`, `live`,
    `loan`, `title`) before anything reads it, the ending's claim (`result`), or an event
    (`over`, `freed`, `settled`); `pending` is a queue."""

    request: Request
    previous: "_Go | None" = (
        None  # what a start that never lends falls back to (`_hold_go`)
    )
    key: int = 0
    over: threading.Event = field(default_factory=threading.Event)  # everything over
    freed: threading.Event = field(default_factory=threading.Event)  # not busy any more
    title: str = ""
    loan: "Loan | None" = None
    runner: Runner | None = None
    guard: Guard | None = None
    finisher: threading.Thread | None = None
    live: bool = False  # runner.start returned: the run exists
    held: threading.Event = field(default_factory=threading.Event)  # `_go` is this
    settled: threading.Event = field(
        default_factory=threading.Event
    )  # `start` returned
    pending: queue.SimpleQueue = field(
        default_factory=queue.SimpleQueue
    )  # core lines before the run exists
    result: RunResult | None = None
    rate: _Rate = field(default_factory=_Rate)  # the events thread's alone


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
    `{"time", "level", "source", "text"}` (and `key`, `args` for a line the core words
    itself, as in the saved log) for every line of the run's log, and (with a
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
        settings: RunSettings | None = None,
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
        self._settings = settings or RunSettings()
        self._forms = FormCheck(
            self._folders,
            offered=self._offered_channels,
            at_ends=self._at_ends_of,
            env=self._settings.env,
        )
        # `_go` is written only by the start that holds the slot (the model says which:
        # `Slot.holder`), after its ask was answered and before it frees the slot
        self._go: _Go | None = None  # the run being started, going, or the last one
        self._left = LeftBehind()
        # the notifier lane owns what paces `on_change` (`_last_notice`, `_timer`), the
        # listener lists and `_reported`; the flag `_quiet` is set once by anyone
        self._notifier = Lane("control-notify")
        self._quiet = False  # after close() said everything is over, or abandon()
        self._late_close = (
            False  # a listener closed the control: the last of its run ends it
        )
        self._last_notice = float("-inf")
        self._timer = None
        self._pace: Callable[[], float] = time.monotonic  # seams of the throttle
        self._make_timer: Callable = threading.Timer
        self._listeners: dict[str, tuple[Callable, ...]] = {"ended": (), "free": ()}
        self._reported: set[str] = set()  # once per label and run
        # thread idents -> the run whose ending listeners the thread calls now (each
        # thread touches only its own key)
        self._delivering: dict[int, _Go] = {}
        self._io = Lane("control-notes")  # the notes writes, one at a time
        # the model's slot: what the window shows of the run is `slot.shown`
        self._actor = Actor(Machine(), _RunEffects(), "control")
        self._keys = itertools.count(1)
        # starts between their ask and `_hold_go`: a reader the model names a holder for
        # waits on that start's `held`. Written by the start's own thread only.
        self._arriving: dict[int, _Go] = {}

    # what a window asks before it starts

    def offers(self) -> list[Offer]:
        """The experiments on this bench, each with what is in its way."""
        return experiments.offers(
            self._folders, self._live.view(), running=self._running_name()
        )

    def check(
        self, request: Request
    ) -> tuple[Mapping[str, object], Mapping[str, tuple], tuple[Problem, ...]]:
        """`(converted values, parameter problems, blockers)`: the one check, the same
        `start` makes (and the form and, later, the queue)."""
        running = self._running_name()
        if running is not None:  # told "run-active": an ending's call is owed to it
            self._actor.send(Contended())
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

    def spec(self, ref: str) -> ExperimentSpec | None:
        """The manifest spec of an experiment (`Offer.ref`), None when unknown: the queue
        reads the settings of its roles from it."""
        found = self._find(ref)
        return None if found is None else found[1].spec

    def folder_name(self, request: Request) -> str:
        """The name the run folder would get, its date and time left as `names.START_STAMP`
        (they are the start's; "" for an unknown experiment)."""
        found = self._find(request.experiment)
        if found is None:
            return ""
        _, entry = found
        converted, _ = experiments.check_parameters(entry, request.values)
        values = {**request.values, **converted}
        spec = entry.spec
        units = {p["name"]: p.get("unit", "") for p in spec.parameters}
        return names.run_folder_name(
            None,
            names.plain_text(entry.name) or entry.ref,
            request.name,
            [(n, values.get(n), units.get(n, "")) for n in spec.in_name],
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
        return self._listen("ended", listener)

    def on_free(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call `listener()` each time the control lets a run go: after the ending
        listeners have all returned and `start` is allowed again. Not called when a
        listener's own start took the control over. It is the call owed to a caller that
        was told `run-active` during the ending listeners, when no ending call is left to
        come for it. Same thread and rules as `on_ended`: outside every lock, one that
        raises is logged once. Returns the call that removes the listener."""
        return self._listen("free", listener)

    def _listen(self, kind: str, listener: Callable) -> Callable[[], None]:
        """Register `listener`: the notifier lane swaps in a new tuple, so it is the one
        writer; the readers (`_listeners_of`) ask the lane, so none sees a list change."""

        def add() -> None:
            self._listeners[kind] = (*self._listeners[kind], listener)

        def drop() -> None:
            now = list(self._listeners[kind])
            if listener in now:
                now.remove(listener)
            self._listeners[kind] = tuple(now)

        self._notifier.put(add)
        return lambda: self._notifier.put(drop)

    def _listeners_of(self, kind: str) -> tuple[Callable, ...]:
        """The listeners now, read on the lane that writes them (after every
        registration put before this call)."""
        return self._notifier.call(self._listeners.__getitem__, kind)  # type: ignore[return-value]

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
        key = next(self._keys)
        go = _Go(request, key=key)
        self._arriving[key] = go
        try:
            try:
                self._actor.ask(StartRequested(self._own_ending(), key=key))
            except Refused as error:
                if error.code == "closed":
                    raise RunRefused(
                        "The run control closed.", (Problem("project-closing"),)
                    ) from None
                name = self._running_name() or ""
                raise RunRefused(
                    "A run is already going.",
                    (Problem("run-active", {"experiment": name}),),
                ) from None
            self._hold_go(
                go
            )  # answered: this start holds the slot, `_go` is its to move
        finally:
            go.held.set()  # also when refused or interrupted: no reader waits on it
            self._arriving.pop(key, None)
        try:
            return self._start(go, request)
        except BaseException as error:
            self._abort(go, error)
            raise
        finally:
            go.settled.set()

    def _hold_go(self, go: _Go) -> None:
        """`go` is the run of the start that holds the slot: `_go` from here. `previous`
        is the run to fall back to when this start never lends (its shown facts stay);
        what can be shown is a lent run, so the chain keeps only the nearest lent one
        behind each run that never lent, and a lent run keeps none."""
        old = self._go
        if old is not None:
            behind = old.previous
            while behind is not None and behind.loan is None:
                behind = behind.previous
            old.previous = behind
        go.previous = old
        self._go = go
        self._notifier.put(self._reported.clear)

    def _holder(self) -> "_Go | None":
        """`_go`, once the start the model says holds the slot has taken it (it has, right
        after its ask was answered, or, if it failed, it gave the slot back before the
        slot's last step). Waits on that start's `held`; no polling."""
        go = self._go
        slot = self._actor.snapshot().slot
        if (
            (slot.phase is Phase.IDLE and not slot.starting)
            or slot.holder == 0
            or (go is not None and go.key == slot.holder)
        ):
            return go
        arriving = self._arriving.get(slot.holder)
        if arriving is not None:
            arriving.held.wait(_HOLDER_WAIT)
        return self._go

    def _start(self, go: _Go, request: Request) -> str:
        converted, problems, blockers = self._check(request, None)
        if problems or blockers:
            raise RunRefused(_sentence(blockers, problems), blockers, problems)
        plugin, entry = self._find(request.experiment)  # type: ignore[misc]
        go.title = names.plain_text(entry.name) or entry.ref
        try:
            loan = self._live.lend(self._lend_names(entry, request))
        except Refused as error:
            code = {"lent": "bench-busy", "busy": "bench-busy"}.get(
                error.code, error.code
            )
            if code == "bench-busy" or error.detail in (None, ""):
                detail = ()
            elif isinstance(error.detail, (tuple, list)):
                # kept (role, channel, value, unit), output-not-zero (role, value)
                detail = tuple(error.detail)
            else:
                detail = (error.detail,)
            blocker = Problem(code, detail)
            raise RunRefused(
                f"The bench cannot lend the instruments: {error}", (blocker,)
            ) from None
        go.loan = loan
        self._show(
            go,
            busy=True,
            started=self._wall(),
            t0=self._clock(),
            no_limits=tuple(sorted(loan.accepted)),
            simulated=bool(loan.simulated),
        )
        go.previous = None  # lent: the view tells this run, nothing to fall back to
        self._changed()
        runner = Runner(
            self._folders,
            loan.bench,
            on_event=lambda event: self._on_event(go, event),
            instruments=loan.instruments,
            settings=self._settings,
            actor=self._actor,
            steps=RELEASE_STEPS,
        )
        go.runner = runner
        go.guard = Guard(
            f"NanoApp is running {go.title}",
            lambda text: self._core_log(go, text),
            keep_awake=self._keep_awake,
            sleep_watch=self._sleep_watch,
            changed=lambda: self._guard_changed(go),
        )
        go.guard.open()
        save_to = self._save(request)
        if self._actor.snapshot().slot.stop_early:  # the last look before the run
            raise StoppedBeforeStart("Stopped before the run started.")
        run = runner.start(
            request.experiment,
            converted,
            accept_no_limits=loan.accepted,
            save=save_to,
            kept=loan.kept,
            roles=request.roles,
            confirmation=request.confirmation,
        )
        # From here the run exists: only the runner's own ending ends it. A Stop that
        # came meanwhile is the model's: latched in the checks, or in force.
        self._start_over(go, restore=False)
        if runner.stop_forgotten:  # a Stop came before `runner.start` was entered
            self._quietly(runner.stop)
        go.live = True
        self._annotate(go, {"run": None}, run=run)
        self._launch(go)
        self._quietly(self._expect, go, run)
        self._note_folder(go)
        self._log_pending(go)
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
        unknown = bool(getattr(error, "not_safe_unknown", False))
        nothing = go.loan is None  # nothing was lent
        self._hold_release(go, ("listeners",) if nothing else RELEASE_STEPS)
        self._start_over(go, restore=not unknown)
        if nothing:
            go.freed.set()
            go.over.set()
            if self._actor.snapshot().slot.contended:  # a start was told to wait
                self._notify_ended(go, None)
                return
            mine = self._mine(go)
            if (
                mine
            ):  # before the last step frees the slot: a later start moves `_go` then
                self._go = go.previous
            freed = mine and self._give_back(go, ListenersDone, restored=True)
            self._released(freed, changed=False)
            self._wind_up_if_last()
            return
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
            facts = self._facts(go)
            told = RunResult(
                facts.run or "",
                RunState.FAILED,
                reason,
                None,
                False,
                (reason,),
                facts.folder,
            )
        folder = None if result is None else result.folder
        kinds = [] if folder is None else self._kinds()
        kept = () if told is None else self._quietly(self._kept_rows, go, told) or ()
        claimed = self._annotate(
            go,
            {"ended": False},
            ended=True,
            kept=kept,
            keep_zeroed=tuple(getattr(told, "keep_zeroed", ()) or ()),
        )
        if not claimed and self._has(go):
            return  # the one ending was claimed already
        go.result = told
        released: bool | None = None  # the last step was sent before `over`
        listeners: tuple | None = None  # read before `over`, called after it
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
            self._quietly(
                self._hold_release, go, RELEASE_STEPS
            )  # if the runner's did not come
            self._quietly(self._deliver_held, go)
            self._quietly(self._count_points, go, result)
        finally:
            try:
                if told is None and unknown is None:
                    self._unshow(go)  # nothing began: the view goes back to idle
                self._annotate(go, busy=False)
                self._give_back(go, LoanBack)
            finally:
                go.freed.set()
                try:
                    if folder is not None:
                        if kinds:
                            self._changed()  # the window hears that the exports begin
                        self._quietly(self._export, go, folder, kinds)
                    self._changed()
                    self._give_back(go, Exported)
                finally:
                    listeners = self._listeners_of("ended")
                    if not listeners:  # nothing to wait for: the control is free first
                        released = self._give_back(go, ListenersDone)
                    go.over.set()
        self._notify_ended(go, told, released, listeners)

    def _guarded(self, label: str, call: Callable, *args, **kwargs):
        """Call `call`; an exception is logged once per `label` and run, and changes
        nothing."""
        try:
            return call(*args, **kwargs)
        except Exception as error:
            self._log_once(label, error)
            return None

    def _log_once(self, label: str, error: Exception) -> None:
        self._notifier.call(self._report, label, error)

    def _report(self, label: str, error: Exception) -> None:
        """On the notifier lane, the only thread to touch `_reported`."""
        if label not in self._reported:
            self._reported.add(label)
            _logger.warning("%s %s: %s", label, type(error).__name__, error)

    def _step(self, go: _Go, sentence: str, call: Callable, *args, **kwargs) -> None:
        """An ending step that must reach the view when it fails."""
        try:
            call(*args, **kwargs)
        except Exception as error:
            self._log_once(sentence, error)
            self._annotate(
                go,
                export_problems=self._facts(go).export_problems
                + (f"{sentence}: {error}",),
            )

    def _notify_ended(
        self,
        go: _Go,
        result: RunResult | None,
        released: bool | None = None,
        listeners: tuple | None = None,
    ) -> None:
        """Call the ending listeners, with the control still held by this run (a start by
        another thread is refused `run-active`: the listeners are still to come) and
        release it once they have all returned."""
        if released is None:
            if listeners is None:
                listeners = self._listeners_of("ended")
            me = threading.get_ident()
            before = self._delivering.get(me)
            self._delivering[me] = go
            try:
                for listener in listeners:
                    self._guarded("the ending listener", listener, result)
            finally:
                if before is None:
                    del self._delivering[me]
                else:
                    self._delivering[me] = before
            released = self._give_back(go, ListenersDone)
        self._released(released)
        self._wind_up_if_last()

    def _wind_up_if_last(self) -> None:
        """After a step that may have been the last one: end the threads when a listener
        closed the control meanwhile (`_late_close`)."""
        if (
            self._late_close
            and threading.get_ident() not in self._delivering
            # a listener's start took the slot over: that run's ending has the last
            # step, and needs the actor
            and holds(Cond.OVER, self._actor.snapshot())
        ):
            self._wind_up(
                _SILENCE_WAIT
            )  # a listener closed the control: the last step is in

    def _released(self, freed: bool, *, changed: bool = True) -> None:
        """The one way to `on_free`: the ticket of `ListenersDone` said the caller's step
        freed the slot (not when a listener's own start took it over)."""
        if not freed:
            return
        if changed:
            self._changed()  # a check made while this was held was told run-active
        self._notify_free()

    def _notify_free(self) -> None:
        """After the last step freed the control: the free listeners."""
        for listener in self._listeners_of("free"):
            self._guarded("the free listener", listener)

    @property
    def _active(self) -> bool:
        """The control is held: a start in hand, a run, or its ending's steps."""
        slot = self._actor.snapshot().slot
        return slot.phase is not Phase.IDLE or slot.starting

    def _tell(self, event) -> object:
        """The model's answer to `event`; None when it cannot be asked (closed, or a
        failed transition)."""
        try:
            return self._actor.tell(event)
        except Refused, RuntimeError, TimeoutError:
            return None

    def _mine(self, go: _Go) -> bool:
        """True while `go` is the run the slot is held for (a later start took `_go`)."""
        return self._go is go

    def _give_back(self, go: _Go, step: type, *, restored: bool = False) -> bool:
        """One step of the release, in order (loan, exports, listeners); True when it
        was the last and freed the slot. `restored`: the caller checked `_mine` before
        it moved `_go` back."""
        if not restored and not self._mine(go):
            return False
        return self._tell(step(self._facts(go).run or "")) is True

    def _hold_release(self, go: _Go, steps: tuple[str, ...]) -> None:
        """Bring the slot to RELEASING with `steps` owed, if the runner has not: a start
        that made no run is wound down (`GaveUp`); a run the runner did not close for
        the model (its ask failed, or the start gave up waiting) is closed here."""
        if not self._mine(go):
            return
        slot = self._actor.snapshot().slot
        if slot.phase is Phase.CHECKING:
            self._tell(GaveUp(steps=steps))
        elif slot.phase not in (Phase.IDLE, Phase.RELEASING) and slot.run is not None:
            self._tell(RecordClosed(slot.run.id, steps=steps))

    def _start_over(self, go: _Go, *, restore: bool) -> None:
        """`start` has returned or raised: another may begin (not when a later start
        already took the slot over from this one)."""
        if self._mine(go):
            self._actor.send(StartOver(restore=restore))

    def _own_ending(self) -> bool:
        """True on the thread that is calling the ending listeners of the run now held."""
        mine = self._delivering.get(threading.get_ident())
        return mine is not None and mine is self._go

    def _expect(self, go: _Go, run: str | None) -> None:
        """Tell the loan which run it belongs to (readings of any other are ignored)."""
        loan = go.loan
        if loan is None or not run:
            return
        # once, and not after the ending was claimed
        if self._annotate(go, {"expected": False, "ended": False}, expected=True):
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
        shown = self._facts(go)
        facts: dict[str, object] = {
            "exporting": exporting  # the final state: no view says one without the other
        }
        if shown.t_end is None:
            facts["t_end"] = self._clock()
        if result is not None:
            facts.update(
                state=result.state.value,
                run=result.run,
                safe=result.safe,
                not_safe=tuple(result.not_safe),
                error=result.error,
                error_detail=result.error_detail,
                folder=result.folder or shown.folder,
            )
        elif unknown is not None:
            facts.update(
                state="failed",
                safe=False,
                not_safe=(str(unknown),),
                error=str(unknown),
            )
        self._annotate(go, {"abandoned": False}, **facts)

    def _deliver_held(self, go: _Go) -> None:
        """Core lines held back for a run that never began go to `on_log` with no run."""
        for text in self._drain(go):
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
        folder = self._facts(go).folder or (None if result is None else result.folder)
        if folder is None:
            return
        try:
            kept = int(read_json(folder / "run.json")["points"])
        except OSError, ValueError, KeyError, TypeError:
            return
        self._annotate(go, points=kept)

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
            self._annotate(
                go,
                exported=tuple(written),
                export_problems=self._facts(go).export_problems + tuple(problems),
                exporting=False,
            )

    # control of the going run

    def pause(self) -> None:
        self._runner("pause").pause()

    def resume(self) -> None:
        self._runner("resume").resume()

    def stop(self) -> bool:
        """Ask the run being started or going to stop; True when a Stop was started or
        remembered. Never lost: the model latches a Stop that comes while `start` is
        still checking (`start` looks at it right before `runner.start`, and the runner
        when the run is made)."""
        return self._tell(StopRequested()) is True

    def _runner(self, action: str) -> Runner:
        go = self._go
        runner = None if go is None else go.runner
        if runner is None or go.over.is_set():  # type: ignore[union-attr]
            raise Refused(Problem("no-run", {"action": action}))
        return runner

    def set_notes(self, notes: str) -> None:
        """Change the notes of the going run (through its record, at once) or of the last
        one (in its saved record, on a small thread: this never waits on the run). A
        failure there comes back as a warning through `on_log`. ValueError when there is
        no saved run."""
        go = self._shown_go()
        if go is None:
            raise ValueError("There is no run to add notes to.")
        runner = go.runner
        facts = self._facts(go)
        ended, folder, previous = facts.ended, facts.folder, facts.notes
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
        self._io.put(lambda: self._write_notes(go, folder, notes, previous))

    def _shown_go(self) -> "_Go | None":
        """The run the view tells: found by its key along `_go` and what it fell back
        to (the chain is that short)."""
        for _ in range(2):  # a start lending right now moves both
            shown = self._actor.snapshot().slot.shown
            if shown is None:
                return None
            go = self._go
            while go is not None:
                if go.key == shown.key:
                    return go
                go = go.previous
        return None

    def _noted(self, go: _Go, notes: str) -> None:
        self._annotate(go, notes=notes)
        self._changed()

    def _write_notes(self, go: _Go, folder: Path, notes: str, previous: str) -> None:
        try:
            if go.runner is not None and go.live:
                go.runner.wait(_FINAL_WAIT)  # its record is closed before this returns
            # on the io lane: one write at a time, and an older text never last
            if self._facts(go).notes == notes:  # not replaced by a later text
                datafolder.set_notes(folder, notes)
        except Exception as error:
            self._annotate(go, {"notes": notes}, notes=previous)
            line = {
                "time": now_iso(),
                "level": "warning",
                "source": "core",
                "text": f"The notes could not be saved: {error}",
            }
            if self._on_log is not None:
                self._guarded("on_log", self._on_log, self._facts(go).run, line)
            self._changed()

    def view(self) -> RunView:
        shown = self._actor.snapshot().slot.shown
        if shown is None:
            return _IDLE
        now = shown.t_end if shown.t_end is not None else self._clock()
        request = shown.request
        if request.notes != shown.notes:  # type: ignore[attr-defined]
            request = dataclasses.replace(request, notes=shown.notes)  # type: ignore[type-var]
        return RunView(
            shown.state, shown.run, request.experiment, shown.title, request,  # type: ignore[attr-defined]
            shown.folder, shown.points, shown.done, shown.total, shown.started,
            max(0.0, now - shown.t0),
            shown.remaining if shown.t_end is None else None,
            shown.safe, shown.not_safe, shown.error, shown.error_detail,
            shown.no_limits, shown.simulated, shown.exported, shown.export_problems,
            shown.awake, shown.busy, shown.exporting, copy.deepcopy(shown.layout),
            shown.kept, shown.keep_zeroed,
        )  # fmt: skip

    def _facts(self, go: _Go) -> Shown:
        """What the model shows of `go` now (the defaults when it is not the run shown)."""
        shown = self._actor.snapshot().slot.shown
        if shown is not None and shown.key == go.key:
            return shown
        return Shown(key=go.key)

    def _has(self, go: _Go) -> bool:
        """True while the model shows `go`."""
        shown = self._actor.snapshot().slot.shown
        return shown is not None and shown.key == go.key

    def _annotate(
        self, go: _Go, expect: Mapping | None = None, **facts: object
    ) -> bool:
        """Set facts of `go`'s view in the model; False when they were dropped: `go` is
        not the run shown, `expect` (facts that must be so) is not, or the actor closed."""
        try:
            answer = self._actor.ask(
                Annotated(facts, {"key": go.key, **(expect or {})})
            )
        except Refused:
            return False
        return answer is True

    def _show(self, go: _Go, **facts: object) -> None:
        """Begin to show `go` (its loan is out): the view tells it from here on."""
        shown = Shown(
            key=go.key,
            request=go.request,
            notes=go.request.notes,
            title=go.title,
            **facts,  # type: ignore[arg-type]
        )
        try:
            self._actor.ask(ControlBegan(shown))
        except Refused:
            pass

    def _unshow(self, go: _Go) -> None:
        try:
            self._actor.ask(Unshown(go.key))
        except Refused:
            pass

    def _guard_changed(self, go: _Go) -> None:
        guard = go.guard
        if guard is not None:
            self._annotate(go, awake=guard.awake)
        self._changed()

    def wait(self, timeout: float | None = None) -> RunResult | None:
        """The result of the going or last run, once everything is over (exports too);
        None when it is not over in time or nothing began."""
        go = self._holder()
        if go is None or not go.over.wait(timeout):
            return None
        return go.result

    def begin_close(self) -> None:
        """Ask the going run to stop and refuse any later `start`; returns once.
        Idempotent, safe from any thread (the GUI's included)."""
        self._tell(CloseRequested(begin_only=True))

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
        go = self._holder()
        freed = go is None or go.freed.wait(timeout)
        on_lane = (
            self._notifier.on_lane()
        )  # `over` needs this lane: never wait for it here
        if freed:
            self._silence()
            if (
                go is not None and not on_lane
            ):  # the exports and the listeners, which tell no window
                if not go.over.wait(_OVER_GRACE) and self._facts(go).exporting:
                    _logger.warning(
                        "The exports of %s were still being written after %s s; they go on"
                        " in the background and are lost if the app quits.",
                        self._facts(go).folder,
                        _OVER_GRACE,
                    )
        if freed and go is not None and not on_lane and not go.over.is_set():
            # exports still written: the run's last step ends the threads (`_wind_up_if_last`);
            # set before `over` is read again, so a step that finished meanwhile is not missed
            self._late_close = True
        if freed and (go is None or go.over.is_set() or on_lane):
            self._close_when_over(timeout)
        return freed

    def _close_when_over(self, timeout: float | None) -> None:
        """End the control's threads once the ending listeners (called after `over`) have
        returned and the last step is in. Not waited for inside a listener, nor past
        `timeout`: the thread that ends the run's last step ends them then (`_late_close`)."""
        if (
            self._notifier.on_lane()
        ):  # an `on_change` listener: `over` waits for this lane
            self._late_close = (
                True  # the run's last step winds up if it is not over yet
            )
            if holds(Cond.OVER, self._actor.snapshot()):
                threading.Thread(
                    target=self._quietly,
                    args=(self._wind_up, timeout),
                    name="runcontrol-wind-up",
                    daemon=True,
                ).start()
            return
        wait = _OVER_GRACE if timeout is None else timeout
        if threading.get_ident() in self._delivering or not self._actor.wait(
            Cond.OVER, wait
        ):
            self._late_close = True
            if not holds(Cond.OVER, self._actor.snapshot()):
                return
        self._wind_up(timeout)

    def _wind_up(self, timeout: float | None = None) -> None:
        """End the control's threads: the actor's, then the lanes'."""
        self._actor.close(timeout)
        self._close_lanes(timeout)

    def _close_lanes(self, timeout: float | None = None) -> bool:
        """End the control's own threads (what they were handed is done first)."""
        ended = self._notifier.close(timeout)
        return self._io.close(timeout) and ended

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
        self._tell(CloseRequested(begin_only=True))
        go = self._holder()
        if go is None or go.freed.is_set():
            self._silence()
            return True
        self._tell(StopRequested())  # a start still going never begins
        if not self._stop_start(go, _FORCE_WAIT if force else _ABANDON_START_WAIT):
            if not force:
                return False
        runner = go.runner
        if runner is not None:
            killed = self._kill(runner, _FORCE_WAIT if force else None)
            if not killed and not force:
                return False
        self._tell(AbandonRequested(force=force))  # decided: the model's latch and kill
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
            self._facts(go).run or "",
            RunState.FAILED,
            sentence,
            None,
            False,
            (sentence,),
            self._facts(go).folder,
        )
        # the ending is told once: whoever claims it first (this abandon or the run's own
        # ending) tells it, the other tells nothing
        claimed = reclaimed  # a run the view never showed has nobody else to claim it
        if self._has(go):
            t_end = self._facts(go).t_end
            claimed = self._annotate(
                go,
                {"ended": False},
                ended=True,
                abandoned=True,
                t_end=t_end if t_end is not None else self._clock(),
                state="failed",
                safe=False,
                error=sentence,
                not_safe=(sentence,),
                busy=False,
                exporting=False,
            )
            if reclaimed and not claimed:
                # the ending's result stands, but its loan was still out: not safe
                self._annotate(
                    go,
                    abandoned=True,
                    safe=False,
                    not_safe=(sentence,),
                    busy=False,  # the ending may find the control closed by then
                )
        if claimed:
            go.result = told
        if claimed or reclaimed:
            self._left = LeftBehind(
                workers,
                () if go.loan is None else tuple(sorted(go.loan.bench.instruments)),
                (sentence,),
            )
            go.freed.set()
            self._silence()
            go.over.set()
            self._tell(Reclaimed(told=(sentence,)))  # the slot: failed, not safe
            self._hold_release(go, RELEASE_STEPS)  # what it did not take: let go
            self._start_over(go, restore=False)
            self._give_back(go, LoanBack)
            self._give_back(go, Exported)
            if runner is not None:  # its ending goes on by itself; nobody waits for it
                threading.Thread(
                    target=self._quietly,
                    args=(runner.close,),
                    name="runcontrol-abandoned",
                    daemon=True,
                ).start()
            if claimed:
                self._notify_ended(go, told)
            else:  # the run's own ending tells its listeners; the slot is free now
                self._released(self._give_back(go, ListenersDone))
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
        self._quiet = True  # at once: what is queued behind finds it
        if (
            self._notifier.closed
        ):  # nothing is queued, nothing will run: no one to wait for
            return
        done = threading.Event()
        self._notifier.put(lambda: self._hush(done))
        if not self._notifier.on_lane():
            # a call already inside the window finishes before we say it is quiet
            done.wait(_SILENCE_WAIT)

    def _hush(self, done: threading.Event) -> None:
        """On the notifier lane: no trailing call comes."""
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        done.set()

    # what comes from the runner

    def _on_event(self, go: _Go, event: Event) -> None:
        data = event.data
        kind = event.kind
        points = log = layout = None
        soft = False
        changed = False
        shown = self._facts(go)
        ended = shown.ended
        facts: dict[str, object] = {}
        if shown.run is None and event.run and not ended:
            facts["run"] = event.run
        if ended:  # the ending carries the result: later events change no view
            pass
        elif kind == "run":
            state = str(data.get("state"))
            facts["state"] = state
            if state == "paused":
                go.rate.pause()
            else:
                go.rate.resume()
            facts["remaining"] = go.rate.remaining()
            if state in ("done", "stopped", "failed"):
                facts["t_end"] = (
                    shown.t_end if shown.t_end is not None else self._clock()
                )
                facts["safe"] = data.get("safe")
                facts["not_safe"] = tuple(data.get("not_safe") or ())
                facts["error"] = data.get("error")
                facts["error_detail"] = data.get("error_detail")
            changed = True
        elif kind == "points":
            facts["points"] = shown.points + len(data.get("points") or [])
            changed = soft = True
        elif kind == "layout":
            layout = {
                "columns": list(data.get("columns") or []),
                "plots": list(data.get("plots") or []),
            }
            facts["layout"] = copy.deepcopy(
                layout
            )  # the view and the listener each own theirs
            changed = True
        elif kind == "progress":
            facts["done"], facts["total"] = data.get("done"), data.get("total")
            go.rate.add(self._clock(), data.get("done"), data.get("total"))
            facts["remaining"] = go.rate.remaining()
            changed = soft = True
        if kind == "points":
            points = list(data.get("points") or [])
        elif kind in ("log", "warning"):
            level = "warning" if kind == "warning" else str(data.get("level", "info"))
            log = {
                "time": now_iso(),
                "level": level,
                "source": str(data.get("source") or "core"),
                "text": str(data.get("text")),
            }
            if data.get("key") is not None:  # a line the app words itself
                log.update(key=data["key"], args=dict(data.get("args") or {}))
        if facts:  # unless the ending was claimed meanwhile: it carries the result
            self._annotate(go, {"ended": False}, **facts)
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
    def _kept_rows(go: _Go, result: RunResult) -> tuple:
        """What the run left on, `(role, channel, value, unit)`: the channel is
        `instrument:channel` text of what the run bound (`result.bound`; "" when unknown)."""
        rows = []
        for binding, item in (result.kept or {}).items():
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
        if runner is None or self._facts(go).folder is not None:
            return
        found = runner.run_folder()
        if found is not None:
            self._annotate(go, {"folder": None}, folder=found)

    def _core_log(self, go: _Go, text: str) -> None:
        """One warning line of the core into the run's log; held back until the run exists
        (and given to `on_log` with no run if it never does)."""
        if go.live:
            self._log_now(go, text)
            return
        go.pending.put(text)
        if go.live:  # the run came while the line was put: whoever drains delivers it
            self._log_pending(go)

    @staticmethod
    def _drain(go: _Go) -> list[str]:
        """The lines held back, each taken by one caller only."""
        lines = []
        while True:
            try:
                lines.append(go.pending.get_nowait())
            except queue.Empty:
                return lines

    def _log_pending(self, go: _Go) -> None:
        for text in self._drain(go):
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
        trailing. Never after `close()` said everything is over, or `abandon()`. The
        notifier lane calls the window, in order; this only queues."""
        if self._on_change is None or self._quiet:
            return
        self._notifier.put(lambda: self._tick(soft))

    def _tick(self, soft: bool) -> None:
        """On the notifier lane, which owns the pace: call now, or arm the trailing one."""
        if self._quiet:
            return
        now = self._pace()
        if soft:
            wait = self._last_notice + _NOTIFY_EVERY - now
            if wait > 0:
                if self._timer is None:
                    self._timer = self._arm(wait)
                return
        timer, self._timer = self._timer, None
        self._last_notice = now
        if timer is not None:
            timer.cancel()  # this call carries the latest state
        self._call()

    def _arm(self, wait: float):
        """A timer that only hands the lane the trailing call."""
        holder: list = []
        timer = self._make_timer(
            wait, lambda: self._notifier.put(lambda: self._trailing(holder[0]))
        )
        holder.append(timer)
        timer.daemon = True
        timer.start()
        return timer

    def _trailing(self, timer) -> None:
        if self._timer is not timer or self._quiet:  # cancelled by a harder change
            return
        self._timer = None
        self._last_notice = self._pace()
        self._call()

    def _call(self) -> None:
        """Call the window."""
        self._guarded("on_change", self._on_change)  # type: ignore[arg-type]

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

    def _at_ends_of(self, role, channel: str) -> tuple[str, ...]:
        """The at_end values the driver bound to `channel` declares for the role's kind."""
        view = self._live.view()
        instrument = channel.partition(":")[0]
        try:
            driver = next(i.driver for i in view.instruments if i.name == instrument)
            entry = plugins.resolve(plugins.find(self._folders), driver, "driver")
            decl = entry.spec.kind_named(role.kind)
        except StopIteration, plugins.PluginNotFound:
            return ("zero", "keep")  # the start's own check says what is wrong
        return decl.at_end if decl is not None else ()

    def _lend_names(self, entry, request: Request) -> list[str]:
        """The live bench's role names to lend: those the request's picks use (a list role's
        channels are "role[i]"), or every one the bench has for the experiment's roles.
        A list role's names come in PICK order: the run numbers its bindings in that order
        (`check_roles`) and `LiveBench.lend` maps `role[i]` to the i-th name it is given."""
        view = self._live.view()
        seen = list(view.roles) if view is not None else []
        names: list[str] = []
        for decl in entry.spec.roles:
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
            return (
                {},
                {},
                (Problem("unknown-experiment", {"experiment": request.experiment}),),
            )
        plugin, entry = found
        converted, problems = experiments.check_parameters(entry, request.values)
        if request.roles is not None:
            _, found = check_roles(
                entry.spec.roles,
                self._offered_channels(),
                request.roles,
                at_ends=self._at_ends_of,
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
            kept.append(Problem("bench-busy"))
            blockers = tuple(
                sorted(kept, key=lambda item: experiments._ORDER.index(item.code))
            )
        return converted, problems, blockers


def _sentence(blockers: Iterable[Problem], problems: Mapping[str, tuple]) -> str:
    found = [item.code for item in blockers]
    found += [f"{name}: {problem[0]}" for name, problem in problems.items()]
    return "The run cannot start: " + "; ".join(found) + "."
