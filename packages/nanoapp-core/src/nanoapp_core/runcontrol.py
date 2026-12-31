"""One run, controlled: what a window asks of the core to run an experiment and follow it.

`RunControl` is the one object the run screen talks to. It makes the check, lends the
instruments the experiment needs from the live instruments, runs a `Runner` on the loan, keeps the
PC awake, and brings everything back at the ending: whatever happens after the loan began,
the loan is given back exactly once (with the run's result), the PC is released and the
runner is closed, in that order. `Guard` (the keep-awake and the sleep check) is shared with
the command line. Standard library and `nanoapp_sdk` only; no Qt.
"""

from __future__ import annotations

import copy
import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_sdk.spec import ExperimentSpec, ParamSpec, RoleSpec

from nanoapp_core import (
    awake,
    copies,
    environments,
    experiments,
    export,
    names,
    plugins,
)
from nanoapp_core.actor import Actor, Lane
from nanoapp_core.errors import Refused, RunRefused, StoppedBeforeStart
from nanoapp_core.experiments import Offer
from nanoapp_core.formcheck import (
    ConfirmResult,
    FormCheck,
    FormResult,
    PlanResult,
    check_roles,
)
from nanoapp_core.live.views import Loan
from nanoapp_core.numbers import span_words
from nanoapp_core.record import now_iso
from nanoapp_core.runsnapshot import RunSnapshot, snapshot
from nanoapp_core.runner import Event, Pick, Runner, RunSettings, SaveTo, _RunEffects
from nanoapp_core.store import resolved
from nanoapp_core.wiring import MadeOn, at_turn
from nanoapp_core.tidy import NAME_LIMIT
from nanoapp_core.runstate import (
    RELEASE_STEPS,
    AbandonRequested,
    Annotated,
    CloseRequested,
    Cond,
    Contended,
    ControlBegan,
    Ended,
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
    "CONTROLLER",
    "controller_scope",
    "Guard",
    "LeftBehind",
    "Pick",
    "Request",
    "RunControl",
]

# the role a series over temperature drives: connected, confirmed and saved as any role
CONTROLLER = RoleSpec(
    "temperature",
    "TemperatureController",
    label={"en": "Controller", "it": "Controllore"},
)


def controller_scope(experiment: str) -> str:
    """The table of `connections.toml` that holds the controller of `experiment`'s series:
    apart from the experiment's own, which may declare a role of that name."""
    return f"{experiment}#{CONTROLLER.name}"


_SLEEP_CHECK = 1.0  # seconds between two looks at the sleep watch
_NOTIFY_EVERY = 0.1  # progress and points tell the window at most this often
_ABANDON_WAIT = (
    5.0  # longest `abandon` waits for an ending that already has the loan back
)
_OVER_GRACE = 5.0  # longest `close` waits for the exports after the loan is back
_THREAD_JOIN = 2.0
_ABANDON_START_WAIT = 5.0  # longest `abandon` waits for a start still under way
_SILENCE_WAIT = 2.0  # longest `close` waits a window call already under way
_HOLDER_WAIT = (
    10.0  # longest a reader waits for the start that holds the slot to take `_go`
)
_FORCE_WAIT = 2.0  # longest a forced `abandon` waits for the start, and for the kill


_STEP = "queue#temperature"  # the scope of the channel a temperature step waits for


@dataclass(frozen=True)
class Request:
    """What to run: an `Offer.ref`, the form's parameters (as typed or converted), and the
    words that name the run.

    `roles` are the form's picks: a role's `Pick` (a list role: a tuple of them in run order;
    an optional role: None or a `Pick`); None takes every instruments channel of a list role and the
    instruments channel of any other, with default settings and at_end values. A file parameter's value is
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
    # which series this run is part of: {"id", "step", "of", "value": {"name", "unit", "set"}}
    series: Mapping[str, object] | None = None
    # what its numbers were typed under (the form's, else `RunQueue`'s at add): a plugin
    # replaced since must still read them the same way
    described: Described | None = field(default=None, compare=False, repr=False)
    # the instruments its channels were confirmed on (`wiring.replaced`); None: the caller's own
    made_on: MadeOn | None = field(default=None, compare=False, repr=False)

    def picked(self) -> list[str]:
        """The channels `roles` names, as written."""
        return [
            pick.channel
            for given in (self.roles or {}).values()
            for pick in (given if isinstance(given, (tuple, list)) else (given,))
            if pick is not None
        ]


@dataclass(frozen=True)
class Described:
    """An experiment as a queue entry reads it."""

    title: str
    parameters: tuple[ParamSpec, ...]
    in_name: tuple[str, ...]
    roles: tuple[RoleSpec, ...] = ()

    def moved(self, request: Request, parameters, roles) -> bool:
        """A number `request` carries, typed under this description, would be read under
        another name, type or unit in `parameters` and `roles`."""
        carried = [(self.parameters, parameters, request.values)]
        old = {r.name: r.settings for r in self.roles}
        new = {r.name: r.settings for r in roles}
        for role, picks in (request.roles or {}).items():
            for pick in (picks,) if isinstance(picks, Pick) else picks or ():
                carried.append((old.get(role, ()), new.get(role, ()), pick.settings))
        return any(
            len(experiments.keep_typed(was, now, held or {})) < len(held or {})
            for was, now, held in carried
        )


@dataclass(frozen=True)
class LeftBehind:
    """What an `abandon` left behind: the experiment's worker processes still alive (their
    pids), the names of the instruments that were lent, and the sentences of what is not safe."""

    workers: tuple[int, ...] = ()
    instruments: tuple[str, ...] = ()
    not_safe: tuple[str, ...] = ()


# the guard: keep awake, notice a sleep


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
                self._tell(f"This PC slept for {span_words(slept)} during this run")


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

    `live` is the live instruments (`view()`, `loans.lend(roles)`, `loans.reclaim(reason)`); `save(request)`
    gives the `SaveTo` (who and where); `exports()` the kinds to write after a run.

    Leaving: `begin_close()` asks the going run to stop and returns at once; `close(timeout)`
    waits for the ending. The window must not call `close()` on its GUI thread without a
    timeout. `abandon()` is the last resort, offered only as "Leave anyway". **Close the
    `RunControl` before the live instruments**: the live instruments' own `close()` pulls the drivers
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
            facts=lambda text: self._live.channels.facts_of(text),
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
        # the model's slot: what the window shows of the run is `slot.shown`
        self._actor = Actor(Machine(), _RunEffects(), "control")
        self._keys = itertools.count(1)
        # starts between their ask and `_hold_go`: a reader the model names a holder for
        # waits on that start's `held`. Written by the start's own thread only.
        self._arriving: dict[int, _Go] = {}

    # what a window asks before it starts

    def offers(
        self,
        picks: Callable[[str, Sequence[object]], Mapping[str, str | Sequence[str]]]
        | None = None,
    ) -> list[Offer]:
        """The experiments on these instruments, each with what is in its way.

        An experiment no scope binds reads as if it had bound `picks(scope, roles)` (its
        roles' channels as the caller resolves them); nothing is bound."""
        return experiments.offers(
            self._folders,
            self._live.view(),
            running=self._running_name(),
            trial=None
            if picks is None
            else lambda scope, roles: self._live.peek(
                scope, picks(scope, roles), roles
            ),
        )

    def check(
        self, request: Request
    ) -> tuple[Mapping[str, object], Mapping[str, Problem], tuple[Problem, ...]]:
        """`(converted values, parameter problems, blockers)`: the one check, the same
        `start` makes (and the form and, later, the queue)."""
        running = self._running_name()
        if running is not None:  # told "run-active": an ending's call is owed to it
            self._actor.send(Contended())
        return self._check(request, running)[:3]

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

    def plan(self, request: Request) -> PlanResult:
        """The levels the run would set for `request` (the experiment's `plan`), for the form's
        preview: each role's levels thinned for drawing, their full counts, the time if given.
        May block like `form`."""
        return self._forms.plan(request)

    def file_fields(self, request: Request, file: str, new: bool = False):
        """What the `from_file` hook of file field `file` fills in for `request` (`new`: the
        file was not seen before). May block like `form`."""
        return self._forms.file_fields(request, file, new)

    def spec(self, ref: str) -> ExperimentSpec | None:
        """The manifest spec of an experiment (`Offer.ref`), None when unknown: the queue
        reads the settings of its roles from it."""
        found = self._find(ref)
        return None if found is None else found[1].spec

    def problem(self, ref: str) -> Problem | None:
        """Why the plugin of the experiment `ref` cannot be read now, or None."""
        name = ref.partition(":")[0]
        found = plugins.find(self._folders)
        named = [p.problem for p in found if p.name == name]
        # beside one that reads well, a twin's "duplicate" says nothing of this entry
        return named[0] if named and all(named) else None

    def channels_of(self, kind: str) -> tuple[str, ...]:
        """The usable instruments channels ("instrument:channel", in instruments order) for roles of
        `kind`."""
        return tuple(item.channel for item in self._live.channels.fitting(kind))

    def channel_key(self, channel: str) -> str:
        """`channel` with its instrument as the instruments name it now."""
        return self._live.channels.channel_key(channel)

    def unlimited(self, channel: str) -> Problem | None:
        """What a role on `channel` is refused for lack of limits, asked of the series'
        controller before its run waits in line."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only
        view = self._live.peek(_STEP, {CONTROLLER.name: channel}, (CONTROLLER,))
        for role in (r for r in view.roles if r.channel == channel):
            for item in experiments.pick_blockers(CONTROLLER, role, view):
                if item.code in ("no-limits", "limits-incomplete"):
                    return Problem(item.code, {"role": dict(CONTROLLER.label)})
        return None

    def set_temperature(
        self, channel: str, value: float, made_on: MadeOn | None = None
    ) -> object:
        """Walk the temperature controller on `channel` to `value`, as the Instruments page
        does a set point (at its `max_rate`, refused above its `max_temperature`). The
        channel is read from here to `leave_temperature`, whatever the experiments bind.
        Refused (`RunRefused`) when `made_on` does not vouch for the instrument, asked
        under the instruments' lock as the walk begins. What it returns is `asked` until
        anybody sets the controller again."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only

        def vouch() -> None:
            if stale := self._stale([channel], made_on):
                raise RunRefused(_sentence(stale, {}), tuple(stale), {})

        asked = self._live.walks.set(channel, repr(float(value)), vouch)
        try:
            bound = {CONTROLLER.name: channel}
            self._live.channels.bind_scope(_STEP, bound, (CONTROLLER,))
        except BaseException:  # nobody would wait for it
            self.stop_temperature(channel, asked)
            raise
        return asked

    def asked(self, channel: str) -> object:
        """The last set asked of the controller on `channel`, by the queue or by hand."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only
        return self._live.walks.asked(channel)

    def leave_temperature(self) -> None:
        """The wait for a set temperature is over: its channel is read no more for it."""
        self._live.channels.release_scope(_STEP)

    def stop_temperature(self, channel: str, asked: object) -> None:
        """End the walk that `set_temperature` began on `channel`, if it still goes: the set
        point stays where it is, as with the channel's own Stop. A walk set by hand since goes
        on."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only
        if self.walking(channel) and self.asked(channel) == asked:
            self._live.walks.stop(channel)

    def walking(self, channel: str) -> bool:
        """Whether a set point is still on its way on `channel`: no run can start meanwhile."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only
        return self._live.walks.walking(channel)

    def unconnected(self, channel: str) -> str | None:
        """The instrument of `channel` when it can no longer be read there, else None."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only
        name = channel.partition(":")[0]
        return name if self._live.walks.gone(name) else None

    def temperature(self, channel: str) -> tuple[float | None, float | None]:
        """The temperature the instruments read on `channel` and when (epoch seconds), None
        when they read none."""
        channel = self._live.channels.channel_key(channel)  # renamed in case only
        for role in self._live.view().roles:
            if role.channel == channel and role.readings:
                return role.readings[0].value, role.readings[0].at
        return None, None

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
        units = {p.name: p.unit or "" for p in spec.parameters}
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
        instruments refuse; `run-active` while the last run still holds the control) or the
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
                if error.problem == Problem("closed"):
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
        # looked up once: the check, the lend and the runner use this very plugin
        converted, problems, blockers, found = self._check(request, None)
        if problems or blockers:
            raise RunRefused(_sentence(blockers, problems), blockers, problems)
        plugin, entry = found  # type: ignore[misc]
        go.title = names.plain_text(entry.name) or entry.ref
        # the run's own scope: what it is lent stays held whatever the page does. The
        # loan's end lets it go; a start that gets no loan does so here
        scope = _run_scope(plugin, entry)
        channels = self._live.channels
        loan = None
        try:
            held = self._run_roles(plugin, entry, request)
            channels.bind_scope(scope, held, entry.spec.roles)
            loan = self._live.loans.lend(self._lend_names(entry, held), scope=scope)
        except Refused as error:
            if error.problem is None:
                raise
            blocker = error.problem
            if blocker.code in ("lent", "busy", "paused"):
                blocker = Problem("instruments-busy")
            raise RunRefused(
                f"The instruments cannot lend the instruments: {error}", (blocker,)
            ) from None
        finally:
            if loan is None:
                channels.release_scope(scope)
        go.loan = loan
        self._show(
            go,
            busy=True,
            plugin=plugin.name,
            lent=tuple(sorted(loan.instrument_set.instruments)),
            started=self._wall(),
            t0=self._clock(),
            no_limits=tuple(sorted(loan.accepted)),
            simulated=bool(loan.simulated),
        )
        go.previous = None  # lent: the view tells this run, nothing to fall back to
        self._changed()
        runner = Runner(
            self._folders,
            loan.instrument_set,
            on_event=lambda event: self._on_event(go, event),
            instruments=loan.instruments,
            settings=self._settings,
            actor=self._actor,
            steps=RELEASE_STEPS,
            # the drivers as the instruments run them, the experiment as it was asked
            found=[
                *(p for p in self._opened() if p.name != plugin.name),
                plugin,
            ],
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
            series=request.series,
        )
        # From here the run exists: only the runner's own ending ends it. A Stop that
        # came meanwhile is the model's: latched in the checks, or in force.
        self._start_over(go, restore=False)
        if runner.stop_forgotten:  # a Stop came before `runner.start` was entered
            self._quietly(runner.stop)
        go.live = True
        self._launch(go)
        self._quietly(self._expect, go, run)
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
                self._folder(go),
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
        if told is not None:
            self._actor.send(Ended(told.run, told))  # the model keeps it with the run
        released: bool | None = None  # the last step was sent before `over`
        listeners: tuple | None = None  # read before `over`, called after it
        try:
            self._quietly(self._apply, go, bool(kinds), unknown)
            loan = go.loan
            if loan is not None:
                lent = (
                    tuple(sorted(loan.instrument_set.instruments))
                    if unknown is not None
                    else ()
                )
                if lent:
                    self._step(
                        go, "The loan could not be given back to the instruments",
                        loan.give_back, result, not_safe_unknown=lent,
                    )  # fmt: skip
                else:
                    self._step(
                        go, "The loan could not be given back to the instruments",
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
        finally:
            try:
                if told is None and unknown is None:
                    self._unshow(go)  # nothing began: the view goes back to idle
                self._annotate(go, busy=False, lent=())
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
        self, go: _Go, exporting: bool, unknown: BaseException | None = None
    ) -> None:
        """The ending into the facts only the control has: when it ended, and whether the
        exports are still to be written (the run's own facts are the model's)."""
        facts: dict[str, object] = {
            "exporting": exporting  # the final state: no view says one without the other
        }
        if self._facts(go).t_end is None:
            facts["t_end"] = self._clock()
        if unknown is not None:  # the ending is not known: failed, not safe
            facts["failed"] = str(unknown)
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

    def _kinds(self) -> list[str]:
        return list(self._guarded("the exports to write", self._exports) or ())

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

    def set_notes(self, folder: Path, notes: str) -> None:
        """Change the notes of the run going in `folder`, through its record. Refused (`no-run`)
        when that run does not go: the notes of one that ended are `datafolder.set_notes`'s."""
        go = self._go
        if go is None or go.runner is None or self._folder(go) != folder:
            raise Refused(Problem("no-run", {"action": "change the notes"}))
        go.runner.set_notes(notes)
        self._annotate(go, notes=notes)
        self._changed()

    def follow(self, old: Path, new: Path) -> None:
        """A run folder was renamed or moved: the last run, when it is the one, is there now."""
        go = self._shown_go()
        if go is not None and self._folder(go) == old:
            self._annotate(go, {"ended": True}, moved=new)
            self._changed()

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

    def view(self) -> RunSnapshot:
        """What the run going, or the last one, is doing: one value, read from the model."""
        return snapshot(self._actor.snapshot().slot, self._clock())

    def _facts(self, go: _Go) -> Shown:
        """What the model shows of `go` now (the defaults when it is not the run shown)."""
        shown = self._actor.snapshot().slot.shown
        if shown is not None and shown.key == go.key:
            return shown
        return Shown(key=go.key)

    def _folder(self, go: _Go) -> Path | None:
        """The run folder of `go`'s run, once it is saved (None when `go` is not the one shown)."""
        return self.view().folder if self._has(go) else None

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
        live instruments."""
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
                        self._folder(go),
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
        """End the control's own thread (what it was handed is done first)."""
        return self._notifier.close(timeout)

    def abandon(self, reason: str = "", *, force: bool = False) -> bool:
        """The last resort for a run that will not end, offered only as "Leave anyway".

        Asks the runner to stop (a start still inside `runner.start` then ends as
        stopped before it began and never spawns the experiment), waits for a start still
        under way to return (up to `_ABANDON_START_WAIT`; if it does not, nothing is
        reclaimed and this returns False: "none alive" cannot be trusted while a start can
        still make one), kills the experiment's worker process and waits until it is gone
        (False, reclaiming nothing, if that cannot be confirmed). Then the live instruments'
        `reclaim(reason)` takes the loan back (every lent role recorded not safe), the PC
        is released, the ending listeners are called with a failed, not safe result, the
        view says failed and NOT safe, and `on_change` goes quiet. The view says so only
        when the reclaim really took the loan back; if the run's own ending had given it
        back first, that ending's result stands. The drivers are the instruments' and not
        touched. True when nothing is left lent. Safe from any thread.

        `force=True` is only for an explicit second "Leave anyway", after a plain `abandon`
        returned False: it never waits for what already failed. It asks the runner to stop
        and tries once more to kill the experiment's worker (each wait bounded by
        `_FORCE_WAIT`), then reclaims the loan even when the start has not returned or the
        worker could not be confirmed dead, marks the run failed and not safe, tells the
        ending listeners, and returns True. A worker left alive is not touched again: the
        instruments' close, which the caller goes on to, stops the driver workers."""
        self._tell(CloseRequested(begin_only=True))
        go = self._holder()
        if go is None or go.freed.is_set():
            self._silence()
            return True
        self._tell(StopRequested())  # a start still going never begins
        if not self._stop_start(go, _FORCE_WAIT if force else _ABANDON_START_WAIT):
            if not force:
                return False
        runner, killed = go.runner, False
        if runner is not None:
            killed = self._kill(runner, _FORCE_WAIT if force else None)
            if not killed and not force:
                return False
        self._tell(AbandonRequested(force=force))  # decided: the model's latch and kill
        workers = self._experiment_pids(go, runner)
        if runner is not None and killed:  # else its experiment may still drive them
            self._within(_FORCE_WAIT, runner.end_driver_runs)
        sentence = (
            f"The run of {go.title or 'an experiment'} did not end and was abandoned."
        )
        reclaimed = (
            self._guarded("reclaim", self._live.loans.reclaim, reason or sentence)
            is True
        )
        if go.guard is not None:
            self._quietly(go.guard.close)
        told = RunResult(
            self._facts(go).run or "",
            RunState.FAILED,
            sentence,
            None,
            False,
            (sentence,),
            self._folder(go),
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
                failed=sentence,
                busy=False,
                exporting=False,
            )
            if reclaimed and not claimed:
                # the ending's result stands, but its loan was still out: not safe
                self._annotate(
                    go,
                    abandoned=True,
                    busy=False,  # the ending may find the control closed by then
                )
        if claimed:
            go.result = told
        if claimed or reclaimed:
            self._left = LeftBehind(
                workers,
                ()
                if go.loan is None
                else tuple(sorted(go.loan.instrument_set.instruments)),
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
        """The pids of the experiment's workers alive (the drivers' are the instruments')."""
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
        return self._within(wait, runner.kill_experiment) is True

    def _within(self, wait: float, call: Callable[[], object]) -> object:
        """`call` on a thread of its own: what it returned, or None when it has not in time."""
        answer: list[object] = []
        thread = threading.Thread(
            target=lambda: answer.append(self._quietly(call)),
            name="runcontrol-bounded",
            daemon=True,
        )
        thread.start()
        thread.join(wait)
        return answer[0] if answer else None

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
        if ended:  # the ending carries the result: later events change no view
            pass
        elif kind == "run":
            state = str(data.get("state"))
            if state == "paused":
                go.rate.pause()
            else:
                go.rate.resume()
            facts["remaining"] = go.rate.remaining()
            if state in ("done", "stopped", "failed"):
                facts["t_end"] = (
                    shown.t_end if shown.t_end is not None else self._clock()
                )
            changed = True
        elif kind == "points":
            changed = soft = True
        elif kind == "layout":
            layout = {
                "columns": list(data.get("columns") or []),
                "plots": list(data.get("plots") or []),
            }
            changed = True
        elif kind == "progress":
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

    def _offered_channels(self, entry) -> dict[str, list[str]]:
        """Each role's channels on this PC (texts, in instruments order): those that fit its kind."""
        channels = self._live.channels
        return {
            role.name: [item.channel for item in channels.fitting(role.kind)]
            for role in entry.spec.roles
        }

    def _at_ends_of(self, role, channel: str) -> tuple[str, ...]:
        """The at_end values the driver bound to `channel` declares for the role's kind."""
        view = self._live.view()
        instrument = channel.partition(":")[0]
        try:
            driver = next(i.driver for i in view.instruments if i.name == instrument)
            entry = plugins.resolve(self._opened(), driver, "driver")
            decl = entry.spec.kind_named(role.kind)
        except StopIteration, plugins.PluginNotFound:
            return ("zero", "keep")  # the start's own check says what is wrong
        return decl.at_end if decl is not None else ()

    def _run_roles(self, plugin, entry, request: Request, skip=()) -> dict:
        """What the run of `request` binds, by role: its picks (a list role's in pick order:
        the run numbers its bindings in that order and `Loans.lend` follows it). A role the
        request names no channel for stays empty; only a request that names no roles at all
        (the command line's) takes what the experiment's page bound."""
        page = self._live.channels.scope_of(f"{plugin.name}:{entry.ref}")
        held = {}
        for decl in entry.spec.roles:
            # `skip` (the check's): a pick with a problem, asked about as the page has it
            if request.roles is not None and decl.name not in skip:
                given = request.roles.get(decl.name)
                if given is None:
                    continue
                picks = given if isinstance(given, (tuple, list)) else (given,)
                texts = [pick.channel for pick in picks]
                held[decl.name] = (
                    texts if decl.shape == "list" else next(iter(texts), None)
                )
            elif decl.name in page:
                held[decl.name] = page[decl.name]
        return held

    def _lend_names(self, entry, held: Mapping) -> list[str]:
        """The channels to lend for `held`. A role with no channel is named as it is, so
        the lend refuses it ("not-bound")."""
        names: list[str] = []
        for decl in entry.spec.roles:
            given = held.get(decl.name)
            if given is None:
                if decl.shape == "one":
                    names.append(decl.name)  # the instruments say why it cannot be lent
                continue
            names += [given] if isinstance(given, str) else list(given)
        key = self._live.channels.channel_key
        return [key(name) if ":" in name else name for name in names]

    def _find(self, ref: str):
        return plugins.find_experiment(self._folders, ref)

    def _opened(self) -> list[plugins.Plugin]:
        """The plugins the instruments connect from: a copy as it was opened; one that is
        not copied is its folder, which an update may have changed since."""
        return [
            p if p.code or p.problem is not None else plugins.at(p.folder)
            for p in self._live.connections.plugins
        ]

    def _other_driver(self, plugin) -> bool:
        """Whether a plugin with a driver is not the one the instruments were opened with:
        it would be described by one and run from the other. A folder that is not copied can
        also change where it is."""
        opened = next(
            (
                p
                for p in self._live.connections.plugins
                if p.name == plugin.name and p.problem is None
            ),
            None,
        )
        drives = any(
            entry.kind == "driver"
            for each in (plugin, opened)
            if each is not None
            for entry in each.entries
        )
        if opened is None:  # one that is not copied can come after the opening
            return drives and bool(plugin.code)
        return drives and (
            resolved(opened.folder) != resolved(plugin.folder)
            or (not plugin.code and opened.entries != plugin.entries)
        )

    def _check(self, request: Request, running: str | None):
        """`check`'s answer, then the `(plugin, entry)` it was made about."""
        found = self._find(request.experiment)
        if found is None:
            return (
                {},
                {},
                (Problem("unknown-experiment", {"experiment": request.experiment}),),
                None,
            )
        plugin, entry = found
        converted, problems = experiments.check_parameters(entry, request.values)
        if request.roles is not None:
            _, flaws = check_roles(
                entry.spec.roles,
                self._offered_channels(entry),
                request.roles,
                at_ends=self._at_ends_of,
            )
            for item in flaws:
                problems.setdefault(
                    item["field"] or "roles",
                    Problem(item["code"], dict(item["facts"])),
                )
        scope = _run_scope(plugin, entry)
        # a pick with a problem is told as that; the instruments are asked about the rest
        held = self._run_roles(
            plugin, entry, request, skip={k.partition("[")[0] for k in problems}
        )
        blockers = experiments.blockers(
            entry,
            self._live.peek(scope, held, entry.spec.roles),
            scope=scope,
            running=running,
            prepared=lambda name: environments.is_ready(name, plugin.folder),
            copied=copies.copy_of(plugin.folder) is not None,
            roles=request.roles,
        )
        if max(len(request.name.strip()), len(request.sample.strip())) > NAME_LIMIT:
            blockers = (Problem("bad-details"), *blockers)
        typed = request.described
        if self._other_driver(plugin):
            blockers = (Problem("driver-replaced", {"plugin": plugin.name}), *blockers)
        if typed and typed.moved(request, entry.spec.parameters, entry.spec.roles):
            blockers = (Problem("form-outdated", {"plugin": plugin.name}), *blockers)
        if (
            request.roles is not None
        ):  # the picks, not the instruments' whole list, are counted
            blockers = tuple(
                b
                for b in blockers
                if not (
                    b.code in ("list-too-short", "list-too-long")
                    and b.facts["role"] in request.roles
                )
            )
        if running is None and any(b.code == "run-active" for b in blockers):
            # a loan this control did not make: no ending of ours will follow, so it is
            # never "a run going" (a caller told that waits for an ending that never comes)
            kept = [
                b for b in blockers if b.code not in ("run-active", "instruments-busy")
            ]
            kept.append(Problem("instruments-busy"))
            blockers = tuple(
                sorted(kept, key=lambda item: experiments._ORDER.index(item.code))
            )
        blockers = (*self._stale(request.picked(), request.made_on), *blockers)
        return converted, problems, blockers, found

    def _stale(
        self, channels: Collection[str], made_on: MadeOn | None
    ) -> list[Problem]:
        """What keeps `channels` from being driven by the record `made_on` (None: no record)."""
        if made_on is None:
            return []
        stale = at_turn(channels, made_on, self._live.channels.defined())
        found = [
            Problem("instrument-replaced", {"instrument": name})
            for name, another in stale.items()
            if another
        ]
        if not all(stale.values()):  # some channel the record says nothing of
            found.append(Problem("connections-unconfirmed"))
        return found


def _run_scope(plugin, entry) -> str:
    """The scope a run of the experiment holds its channels in."""
    return f"{plugin.name}:{entry.ref}#run"


def _sentence(blockers: Iterable[Problem], problems: Mapping[str, Problem]) -> str:
    found = [item.code for item in blockers]
    found += [f"{name}: {problem.code}" for name, problem in problems.items()]
    return "The run cannot start: " + "; ".join(found) + "."
