"""The state of the run machinery as one pure value, and the function that moves it.

`transition(machine, event) -> (machine, effects)` is the only way the state changes: no thread, no
lock, no clock, no I/O. A `Machine` is a frozen value: the slot (the one run that may exist, its phase,
its stop latch, the closing flags) and the queue (its entries, its hold, the entry being started).
Events say what happened or what a caller wants; effects say what the world must do (answer a ticket,
deliver a `Change`, send Stop to the worker, arm the grace timer, finish the run, start a queue entry).
Blocking effects are carried out by whoever runs the effects, never by the transition. `actor.py` runs
them in order, on one thread.

`RULES` declares, for every event class and every `Phase`, whether the pair is a `ROW` (the transition
does something), a `REFUSE` (state unchanged, the caller is answered with a `Denied`) or an `IGNORE`
(state unchanged, nothing to say); `tests/test_runstate_table.py` holds the code to it.
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from nanoapp_sdk.problem import Problem

from nanoapp_core.problems import reason_text


class RunState(enum.Enum):
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    MAKING_SAFE = "making safe"
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"


FINAL = frozenset({RunState.DONE, RunState.STOPPED, RunState.FAILED})

_LIVE = (RunState.STARTING, RunState.RUNNING, RunState.PAUSED, RunState.STOPPING)
_OUTCOMES = {
    "done": RunState.DONE,
    "stopped": RunState.STOPPED,
    "failed": RunState.FAILED,
}


@dataclass(frozen=True)
class Change:
    """One change of state. ``old`` is None only for the change to STARTING."""

    run: str
    old: RunState | None
    new: RunState
    error: Problem | str | None = (
        None  # on the change to MAKING_SAFE and on the final one, if the body failed
    )
    safe: bool | None = None  # None until the final change
    not_safe: tuple[
        Problem | str, ...
    ] = ()  # on the final change: one reason per instrument left unsafe


@dataclass(frozen=True)
class RunResult:
    run: str
    state: RunState
    error: Problem | str | None
    error_detail: Mapping | None
    safe: bool
    not_safe: tuple[Problem | str, ...]
    folder: Path | None = None  # the run folder, when the run was saved
    # binding -> {"value", "unit"}: channels the run left on (its `safe` reply's `kept`)
    kept: Mapping[str, Mapping] = field(default_factory=dict)
    started_kept: tuple[str, ...] = ()  # bindings the run took over already kept
    # bindings that end "keep" the channel on, which the safe state brought to zero instead
    keep_zeroed: tuple[str, ...] = ()
    problems: tuple[
        Mapping, ...
    ] = ()  # {"field", "message"}: why the worker refused to start
    started: bool = True  # False: the experiment never ran, so no channel was touched
    points: int | None = (
        None  # what the record kept (None: no record; the events' count)
    )
    safed: tuple[str, ...] = ()  # the instruments `safe` was asked of
    # binding -> "instrument:channel" ("instrument" for a whole instrument): what the run bound
    bound: Mapping[str, str] = field(default_factory=dict)


# --- the state ---------------------------------------------------------------------------------


class Phase(enum.Enum):
    """Where the slot is. The run's own `RunState` is finer (it keeps DONE, STOPPED, FAILED)."""

    IDLE = "idle"  # no run is going; a last one may be on show
    CHECKING = "checking"  # a start is in its checks; the run does not exist yet
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    MAKING_SAFE = "making safe"  # the body ended; the instruments are being dealt with
    RELEASING = "releasing"  # made safe and recorded; the control gives things back


_LIVE_PHASES = (Phase.STARTING, Phase.RUNNING, Phase.PAUSED, Phase.STOPPING)
RELEASE_STEPS = (
    "loan",
    "exports",
    "listeners",
)  # what the control gives back, in order


class Cond(enum.Enum):
    """What `Wait` can wait for; `holds` says when it is so."""

    STARTED = "started"  # the experiment accepted the start, or the run is already over
    FINISHED = "finished"  # the run has ended and its record is closed
    OVER = "over"  # nothing of the run is left: slot idle and no start in hand
    FREED = "freed"  # the slot is idle
    NOT_STARTING = "not starting"  # no start is in its checks
    UNFED = "unfed"  # no queue entry is in hand: every start the queue made has been answered


@dataclass(frozen=True)
class Claim:
    """Who ended the body, and how: the one claim a run has."""

    outcome: str  # "done", "stopped", "failed" or "crashed"
    error: Problem | str | None = None
    detail: Mapping | None = None
    abandon: bool = (
        False  # the experiment is killed before the instruments are made safe
    )


@dataclass(frozen=True)
class ViewFacts:
    """What a window shows of a run besides its state."""

    points: int = 0
    done: int | None = None
    total: int | None = None
    layout: Mapping | None = None
    folder: Path | None = None


@dataclass(frozen=True)
class RunStatus:
    """One run, from the moment it exists (`Reached`) until the next one replaces it."""

    id: str
    state: RunState = RunState.STARTING
    stop_asked: bool = False  # the stop latch: never cleared
    live: bool = False  # the experiment accepted the start
    worker_up: bool = False  # the experiment's process exists
    grace_armed: bool = False
    claim: Claim | None = None
    outcome: RunState | None = None  # the final state, once the body ended
    error: Problem | str | None = None
    overdue: bool = False  # the experiment ignored Stop and was killed
    lost: Problem | str | None = (
        None  # an instrument was lost (the first one's text, kept as given)
    )
    routed: frozenset[str] = frozenset()  # instruments an instrument call was sent to
    never_started: bool = False
    safe: bool | None = None
    not_safe: tuple[Problem | str, ...] = ()
    result: RunResult | None = None
    view: ViewFacts = ViewFacts()


@dataclass(frozen=True)
class Shown:
    """What the control shows beside the run's own facts (`RunControl.view`, `RunSnapshot`).

    The run's state, progress, safety and reason are not here: they are the model's, in
    `RunStatus`. `run` names the run shown (set when it exists), `key` the control's start."""

    title: str = ""
    plugin: str = ""
    started: float | None = None  # wall clock
    t0: float = 0.0  # monotonic clock
    t_end: float | None = None
    no_limits: tuple[str, ...] = ()
    lent: tuple[str, ...] = ()  # the instruments the loan holds, until it is back
    simulated: bool = False
    exported: tuple[Path, ...] = ()
    export_problems: tuple[str, ...] = ()
    exporting: bool = False  # the exports the ending owes are being written
    busy: bool = False  # the loan is out, or the PC is held, or the runner is open
    kept: tuple[tuple[str, str, float | None, str], ...] = ()
    keep_zeroed: tuple[str, ...] = ()  # "keep" roles brought to zero instead
    notes: str = ""
    key: int = 0  # whose facts these are: a late writer of an older run is dropped
    request: object = None  # the control's `Request`
    run: str | None = None
    # the control's own verdict when it could not learn how the run ended (a lost result, an
    # abandon, a start that failed after the lend): failed and not safe, with these words
    failed: str | None = None
    remaining: float | None = None
    awake: str | None = None  # None: the PC is held awake; else why it is not
    ended: bool = False  # the one ending was claimed
    abandoned: bool = False
    expected: bool = False  # the loan was told of the run's id (once)


@dataclass(frozen=True)
class Slot:
    """The one run slot: what may exist, and what is owed before another may."""

    phase: Phase = Phase.IDLE
    starting: bool = False  # a start has not returned
    stop_early: bool = False  # Stop came before the run existed
    closing: bool = False
    close_wanted: bool = False  # close the resources once the slot is idle
    closed: bool = False
    run: RunStatus | None = None  # the current run, or the last
    previous: RunStatus | None = None  # `run` when the start in hand began
    holds: bool = False  # the control keeps the slot for the ending listeners
    contended: bool = False  # someone asked for the slot while it was held
    abandoned: bool = False
    holder: int = 0  # the `key` of the last start the slot accepted
    shown: Shown | None = None  # the control's facts for the run it shows
    releasing: tuple[str, ...] = ()  # steps still owed in RELEASING


@dataclass(frozen=True)
class Item:
    """A queue entry the model orders: what the request is stays outside."""

    id: int
    ref: str = ""
    kind: str = "run"  # "run" or "hold" (a hold point)
    request: object = field(
        default=None, compare=False, repr=False
    )  # the caller's, as given


@dataclass(frozen=True)
class Next:
    """What a caller owes after a queue event: `item`, the entry to check and start now (the
    one `feeding`), and whether to stop the run it started (a Stop came after its last look).
    The caller starts it and answers with an `EntryOutcome`."""

    item: Item | None = None
    stop: bool = False


@dataclass(frozen=True)
class QueueState:
    items: tuple[Item, ...] = ()
    ids_next: int = 1
    on: bool = False
    held: Problem | None = None  # why it does not go on (a `held-…` problem)
    started: int = 0
    feeding: Item | None = None  # popped, its start not answered
    stop_asked: bool = False  # a Stop came while `feeding`
    dropped: bool = False  # a clear came while `feeding`
    late_end: tuple[RunResult | None] | None = (
        None  # `(result,)`: a run ended while `feeding`
    )
    busy: bool = False  # a start came back busy and no ending is owed to it
    freed: bool = False  # the slot was freed while `feeding`
    closed: bool = False
    awake: bool = False  # the PC is asked to stay awake


@dataclass(frozen=True)
class Machine:
    slot: Slot = Slot()
    queue: QueueState = QueueState()
    rev: int = 0  # changes with every transition that changes the state


# --- events ------------------------------------------------------------------------------------
# A `ticket` is whatever the caller waits on (`actor.Ticket`); the model only hands it back in `Reply`.


@dataclass(frozen=True)
class Event:
    """Base of every event; a subclass is a frozen dataclass."""


# callers of the slot


@dataclass(frozen=True)
class StartRequested(Event):
    by_listener: bool = False  # an ending listener starts the next run
    key: int = 0  # the caller's own mark of the start (`Slot.holder`)
    ticket: object = None


@dataclass(frozen=True)
class StartEntered(Event):
    """A runner sharing the slot enters its `start`: a Stop that came before is not held
    against it (the control that made the slot asks it again). Answered True when one was."""

    ticket: object = None


@dataclass(frozen=True)
class Reached(Event):
    """The start got to the point where the run exists; the answer is `Gate.PROCEED` or `STOP_EARLY`."""

    run: str
    ticket: object = None


@dataclass(frozen=True)
class StartFailed(Event):
    run: str | None
    kind: str  # "stopped", "failed" or "interrupted"
    reason: str
    armed: bool  # an instrument may have begun: the safe path is owed
    ticket: object = None


@dataclass(frozen=True)
class StartOver(Event):
    """`start` has returned (or raised): another may begin. `restore`: a failed start gives the last run back."""

    restore: bool = False


@dataclass(frozen=True)
class WorkerSpawned(Event):
    run: str


@dataclass(frozen=True)
class WorkerUp(Event):
    run: str
    ticket: object = None


@dataclass(frozen=True)
class StopRequested(Event):
    ticket: object = None


@dataclass(frozen=True)
class PauseRequested(Event):
    ticket: object = None


@dataclass(frozen=True)
class ResumeRequested(Event):
    ticket: object = None


@dataclass(frozen=True)
class CallRouted(Event):
    """The experiment calls an instrument: the gate of the worker's request thread."""

    run: str
    instrument: str
    ticket: object = None


@dataclass(frozen=True)
class CloseRequested(Event):
    begin_only: bool = False  # flag the closing and stop; close the resources later
    ticket: object = None


@dataclass(frozen=True)
class AbandonRequested(Event):
    force: bool = False
    ticket: object = None


@dataclass(frozen=True)
class Contended(Event):
    """A caller was told `run-active` while the slot was held: it is owed a `Freed`."""


@dataclass(frozen=True)
class GaveUp(Event):
    """The control's start ended before any run existed (CHECKING): it winds down, in order,
    `steps` (the slot stays held for its ending listeners), naming no run (`""`)."""

    steps: tuple[str, ...] = RELEASE_STEPS
    ticket: object = None


@dataclass(frozen=True)
class Reclaimed(Event):
    told: tuple[str, ...] = ()  # one text per instrument that could not be made safe
    ticket: object = None  # answered True when the slot was moved on, else False


@dataclass(frozen=True)
class ControlBegan(Event):
    """The control began to show a run (its loan is out): `shown` replaces the facts."""

    shown: Shown
    ticket: object = None  # answered True


@dataclass(frozen=True)
class Annotated(Event):
    """The control's facts changed: `fields` (names of `Shown`) are set. Nothing is shown: ignored."""

    fields: Mapping
    # the facts must be so for the change to be made (`key` too: an older run's late writer
    # is dropped); a change made or dropped is answered True or False
    expect: Mapping | None = None
    ticket: object = None


@dataclass(frozen=True)
class Unshown(Event):
    """Nothing began after all: the control shows nothing."""

    key: int = 0  # only this run's facts go (0: whatever is shown)
    ticket: object = None  # answered True when facts went


class Gate(enum.Enum):
    PROCEED = "proceed"
    STOP_EARLY = "stop early"


@dataclass(frozen=True)
class Wait(Event):
    cond: Cond
    ticket: object = None


# the worker's side


@dataclass(frozen=True)
class WorkerReportedEnd(Event):
    run: str
    state: str  # what the experiment said: "done", "stopped" or "failed"
    error: Problem | str | None = None
    detail: Mapping | None = None
    started: bool = True


@dataclass(frozen=True)
class WorkerExited(Event):
    run: str
    code: int | None
    text: Problem | str  # what to say about it


@dataclass(frozen=True)
class GraceOver(Event):
    run: str


@dataclass(frozen=True)
class InstrumentLost(Event):
    run: str
    why: Problem | str  # from the runner: a problem's code and facts reach the ending


@dataclass(frozen=True)
class Observed(Event):
    """A fact for the view: kind "points" (count), "progress" ((done, total)), "folder", "layout"."""

    run: str
    kind: str
    data: object = None
    ticket: object = (
        None  # answered True once the fact is in the model: the view reads it
    )


# the ending


@dataclass(frozen=True)
class BodyEnded(Event):
    run: str
    outcome: str  # "done", "stopped", "failed" or "crashed"
    error: Problem | str | None = None
    ticket: object = None


@dataclass(frozen=True)
class MadeSafe(Event):
    run: str
    not_safe: tuple[Problem | str, ...] = ()
    ticket: object = None
    failed: str | None = None  # the ending's own verdict: the run failed, this is why


@dataclass(frozen=True)
class RecordClosed(Event):
    """The record is closed: the ending is over. `steps` are what the control still owes (RELEASING)."""

    run: str
    steps: tuple[str, ...] = ()
    ticket: object = None


@dataclass(frozen=True)
class Ended(Event):
    """The runner has the run's result. For the queue too: a run ended."""

    run: str
    result: RunResult | None  # None: nothing began (a start that raised after the lend)
    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class LoanBack(Event):
    run: str  # "" when the start made no run (`GaveUp`)
    ticket: object = None  # answered True when this step freed the slot


@dataclass(frozen=True)
class Exported(Event):
    run: str  # "" when the start made no run (`GaveUp`)
    ticket: object = None  # answered True when this step freed the slot


@dataclass(frozen=True)
class ListenersDone(Event):
    run: str  # "" when the start made no run (`GaveUp`)
    ticket: object = None  # answered True when this step freed the slot


# the queue


@dataclass(frozen=True)
class QAdd(Event):
    ref: str = ""
    request: object = None
    ticket: object = None  # answered with the new `Item`


@dataclass(frozen=True)
class QAddMany(Event):
    """Several entries in a row, none between them (a series): `entries` are `(ref, request)`;
    with `wait_between` a hold point sits between two runs. Answered with every new `Item`."""

    entries: tuple[tuple[str, object], ...] = ()
    wait_between: bool = False
    ticket: object = None


@dataclass(frozen=True)
class QAddHold(Event):
    before: int
    ticket: object = None  # answered with the hold's `Item`


@dataclass(frozen=True)
class QRemove(Event):
    id: int
    ticket: object = None


@dataclass(frozen=True)
class QMove(Event):
    id: int
    by: int
    ticket: object = None


@dataclass(frozen=True)
class QTake(Event):
    id: int
    ticket: object = None  # answered with the `Item` that left


@dataclass(frozen=True)
class QClear(Event):
    ticket: object = None


@dataclass(frozen=True)
class QHoldAfter(Event):
    on: bool
    ticket: object = None


@dataclass(frozen=True)
class QRun(Event):
    settle: bool = (
        True  # False: only switch on (the caller tells the window, then `QSettle`)
    )
    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class QProceed(Event):
    settle: bool = True  # False: only clear the hold (then `QSettle`)
    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class QSettle(Event):
    """Take the next step now (an entry to start, or nothing)."""

    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class QStop(Event):
    ticket: object = None  # answered with a bool


@dataclass(frozen=True)
class QClose(Event):
    ticket: object = None


@dataclass(frozen=True)
class QFreed(Event):
    """The control let a run go (a queue on its own machine hears it as a call, not as `_idle`)."""

    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class EntryOutcome(Event):
    """What came of starting the entry in hand: kind "started", "busy", "dropped", "stopped" or
    "held" (`detail` is the `held-…` problem)."""

    id: int
    kind: str
    detail: object = ()
    ticket: object = None  # answered with a `Next`


# --- effects -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Denied:
    """A refusal as plain data: the answer's value; `ask` turns it into `errors.Refused`."""

    problem: Problem


@dataclass(frozen=True)
class Effect:
    """Base of every effect."""


@dataclass(frozen=True)
class Reply(Effect):
    ticket: object
    value: object = None  # a `Denied` refuses


@dataclass(frozen=True)
class Park(Effect):
    """Keep the ticket until `holds(cond, machine)`; the actor does it."""

    ticket: object
    cond: Cond


@dataclass(frozen=True)
class Notify(Effect):
    """Tell the listeners: kind "change" (payload a `Change`) or "freed" (payload None)."""

    kind: str
    payload: object = None


@dataclass(frozen=True)
class Signal(Effect):
    run: str
    method: str  # "run.stop", "run.pause" or "run.resume": a notice to the worker and the instruments


@dataclass(frozen=True)
class ArmGrace(Effect):
    run: str


@dataclass(frozen=True)
class Kill(Effect):
    run: str


@dataclass(frozen=True)
class Finish(Effect):
    """End the run on a thread of its own: it reports `MadeSafe` and `RecordClosed`."""

    run: str
    claim: Claim


@dataclass(frozen=True)
class Reclaim(Effect):
    reason: str


@dataclass(frozen=True)
class CloseResources(Effect):
    pass


@dataclass(frozen=True)
class KeepAwake(Effect):
    on: bool


@dataclass(frozen=True)
class StartEntry(Effect):
    """Check and start the entry on a thread of its own: it reports `EntryOutcome`."""

    item: Item


# --- the table ---------------------------------------------------------------------------------

ROW, REFUSE, IGNORE = "row", "refuse", "ignore"
RULES: dict[type[Event], dict[Phase, str]] = {}
_HANDLERS: dict[type[Event], Callable[..., tuple[Machine, tuple[Effect, ...]]]] = {}
Out = tuple[Machine, tuple[Effect, ...]]


def _handles(event: type[Event], default: str, **given: str):
    """Declare what `event` does in each phase (`default`, then the phases given by name) and
    register the handler."""
    unknown = set(given) - {phase.name for phase in Phase}
    assert not unknown, unknown
    RULES[event] = {phase: given.get(phase.name, default) for phase in Phase}

    def register(handler):
        _HANDLERS[event] = handler
        return handler

    return register


def transition(machine: Machine, event: Event) -> Out:
    """The one step: the new machine (the same one when nothing changed) and what to do about it."""
    handler = _HANDLERS.get(type(event))
    if handler is None:
        raise TypeError(f"no transition for {type(event).__name__}")
    new, effects = handler(machine, event)
    if new == machine:
        return machine, tuple(effects)
    return replace(new, rev=machine.rev + 1), tuple(effects)


def holds(cond: Cond, machine: Machine) -> bool:
    slot = machine.slot
    run = slot.run
    if cond is Cond.NOT_STARTING:
        return not slot.starting
    if cond is Cond.UNFED:
        return machine.queue.feeding is None
    if cond is Cond.FREED:
        return slot.phase is Phase.IDLE
    if cond is Cond.OVER:
        return slot.phase is Phase.IDLE and not slot.starting
    if run is None:
        return False
    if cond is Cond.STARTED:
        return (
            run.live
            or run.claim is not None
            or slot.phase
            in (
                Phase.MAKING_SAFE,
                Phase.RELEASING,
                Phase.IDLE,
            )
        )
    return run.state in FINAL and slot.phase in (
        Phase.RELEASING,
        Phase.IDLE,
    )  # FINISHED


# --- helpers -----------------------------------------------------------------------------------


def _answer(event: Event, value: object) -> tuple[Effect, ...]:
    ticket = getattr(event, "ticket", None)
    return () if ticket is None else (Reply(ticket, value),)


def _deny(machine: Machine, event: Event, problem: Problem) -> Out:
    return machine, _answer(event, Denied(problem))


def _quiet(machine: Machine, event: Event, value: object = None) -> Out:
    return machine, _answer(event, value)


def _cannot(run: RunStatus, action: str) -> Problem:
    return Problem(
        "wrong-state", {"run": run.id, "action": action, "state": run.state.value}
    )


def _change(run: RunStatus, new: RunState, **fields) -> Notify:
    return Notify("change", Change(run.id, run.state, new, **fields))


def _put(machine: Machine, **slot) -> Machine:
    """The machine with these slot fields set."""
    return replace(machine, slot=replace(machine.slot, **slot))


def _current(machine: Machine, event) -> RunStatus | None:
    """The run the event names, when it is the slot's."""
    run = machine.slot.run
    return run if run is not None and run.id == event.run else None


def _idle(machine: Machine, **slot) -> Out:
    """The slot becomes free: close if it was asked to, tell the queue."""
    new = _put(machine, phase=Phase.IDLE, holds=False, releasing=(), **slot)
    effects: list[Effect] = [Notify("freed")]
    new, more = _close_if_free(new)
    effects += more
    queue, more = _q_freed(new.queue)
    return replace(new, queue=queue), tuple(effects) + more


def _close_if_free(machine: Machine) -> Out:
    slot = machine.slot
    if (
        slot.phase is Phase.IDLE
        and not slot.starting
        and slot.close_wanted
        and not slot.closed
    ):
        return _put(machine, closed=True), (CloseResources(),)
    return machine, ()


# --- the slot ----------------------------------------------------------------------------------


@_handles(StartRequested, REFUSE, IDLE=ROW, RELEASING=ROW)
def _start_requested(machine: Machine, event: StartRequested) -> Out:
    slot = machine.slot
    if slot.closing or slot.closed:
        return _deny(machine, event, Problem("project-closing"))
    if slot.phase is Phase.MAKING_SAFE:
        return _deny(_put(machine, contended=True), event, Problem("ending"))
    free = slot.phase is Phase.IDLE and not slot.starting
    if free or (slot.phase is Phase.RELEASING and event.by_listener):
        new = _put(
            machine,
            phase=Phase.CHECKING,
            starting=True,
            stop_early=False,
            previous=slot.run,
            holder=event.key,
            holds=False,
            contended=False,
            releasing=(),
        )
        return new, _answer(event, True)
    busy = _put(machine, contended=True)  # owed a `Freed` whatever the phase
    return _deny(busy, event, Problem("run-active"))


@_handles(StartEntered, IGNORE, CHECKING=ROW)
def _start_entered(machine: Machine, event: StartEntered) -> Out:
    asked = machine.slot.stop_early
    return _put(machine, stop_early=False), _answer(event, asked)


@_handles(Reached, IGNORE, CHECKING=ROW)
def _reached(machine: Machine, event: Reached) -> Out:
    slot = machine.slot
    if slot.phase is not Phase.CHECKING:
        return _quiet(machine, event)
    if slot.stop_early:
        return _quiet(machine, event, Gate.STOP_EARLY)
    shown = slot.shown
    if shown is not None and shown.key == slot.holder:
        shown = replace(shown, run=event.run)
    new = _put(machine, phase=Phase.STARTING, run=RunStatus(event.run), shown=shown)
    first = Notify("change", Change(event.run, None, RunState.STARTING))
    return new, (first,) + _answer(event, Gate.PROCEED)


def _end_body(
    machine: Machine,
    run: RunStatus,
    outcome: str,
    error: Problem | str | None,
    claim: Claim | None,
    event: Event,
    **facts,
) -> Out:
    """The body is over: MAKING_SAFE, with `Finish` when somebody claimed the ending."""
    if outcome == "crashed":
        final = RunState.STOPPED if run.stop_asked else RunState.FAILED
    else:
        final = _OUTCOMES[outcome]
    moved = replace(
        run,
        state=RunState.MAKING_SAFE,
        outcome=final,
        error=error,
        claim=claim,
        **facts,
    )
    effects: list[Effect] = [_change(run, RunState.MAKING_SAFE, error=error)]
    if claim is not None:
        effects.append(Finish(run.id, claim))
    new = _put(machine, phase=Phase.MAKING_SAFE, run=moved)
    return new, tuple(effects) + _answer(event, True)


def _stop_run(machine: Machine, run: RunStatus) -> Out:
    """STARTING, RUNNING or PAUSED -> STOPPING: the latch, the notice and, with a worker, the grace."""
    effects: list[Effect] = [
        _change(run, RunState.STOPPING),
        Signal(run.id, "run.stop"),
    ]
    moved = replace(run, state=RunState.STOPPING, stop_asked=True)
    if run.worker_up and not run.grace_armed:
        moved = replace(moved, grace_armed=True)
        effects.append(ArmGrace(run.id))
    return _put(machine, phase=Phase.STOPPING, run=moved), tuple(effects)


@_handles(
    StartFailed,
    IGNORE,
    CHECKING=ROW,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
)
def _start_failed(machine: Machine, event: StartFailed) -> Out:
    slot = machine.slot
    if slot.phase is Phase.CHECKING and not event.armed:
        new, effects = _idle(
            machine, run=slot.previous, starting=False, previous=None, stop_early=False
        )
        return new, effects + _answer(event, True)
    run = slot.run
    if slot.phase in _LIVE_PHASES and event.armed and event.run in (None, run.id):
        outcome = "stopped" if event.kind in ("stopped", "interrupted") else "failed"
        claim = Claim(outcome, event.reason, None, abandon=True)
        return _end_body(machine, run, outcome, event.reason, claim, event)
    return _quiet(machine, event)


@_handles(StartOver, ROW)
def _start_over(machine: Machine, event: StartOver) -> Out:
    slot = machine.slot
    if slot.phase is Phase.CHECKING:
        return _idle(
            machine, run=slot.previous, starting=False, previous=None, stop_early=False
        )
    run = slot.previous if event.restore and slot.phase is Phase.IDLE else slot.run
    return _close_if_free(_put(machine, starting=False, previous=None, run=run))


@_handles(
    WorkerSpawned,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
)
def _worker_spawned(machine: Machine, event: WorkerSpawned) -> Out:
    run = _current(machine, event)
    if run is None or machine.slot.phase not in _LIVE_PHASES or run.worker_up:
        return machine, ()
    return _put(machine, run=replace(run, worker_up=True)), ()


@_handles(
    WorkerUp,
    IGNORE,
    STARTING=ROW,
    RUNNING=REFUSE,
    PAUSED=REFUSE,
    STOPPING=ROW,
    MAKING_SAFE=REFUSE,
)
def _worker_up(machine: Machine, event: WorkerUp) -> Out:
    slot = machine.slot
    run = _current(machine, event)
    if run is None or slot.phase in (Phase.IDLE, Phase.CHECKING, Phase.RELEASING):
        return _quiet(machine, event)
    if slot.phase is Phase.STARTING:
        moved = replace(run, state=RunState.RUNNING, live=True, worker_up=True)
        change = _change(run, RunState.RUNNING)
        return _put(machine, phase=Phase.RUNNING, run=moved), (change,) + _answer(
            event, True
        )
    if slot.phase is Phase.STOPPING:  # the latch is kept: the worker is told at once
        if run.live:
            return _quiet(machine, event, True)
        effects: list[Effect] = [Signal(run.id, "run.stop")]
        moved = replace(run, live=True, worker_up=True, grace_armed=True)
        if not run.grace_armed:
            effects.append(ArmGrace(run.id))
        new = _put(machine, run=moved)
        return new, tuple(effects) + _answer(event, True)
    return _deny(machine, event, _cannot(run, "start"))


@_handles(StopRequested, ROW)
def _stop(machine: Machine, event: StopRequested) -> Out:
    slot = machine.slot
    if slot.phase is Phase.CHECKING:
        return _put(machine, stop_early=True), _answer(event, True)
    if slot.phase in (Phase.STARTING, Phase.RUNNING, Phase.PAUSED):
        new, effects = _stop_run(machine, slot.run)
        return new, effects + _answer(event, True)
    return _quiet(machine, event, False)


def _toggle(event: type[Event], action: str, source: Phase, target: Phase, method: str):
    """Pause (RUNNING -> PAUSED) and Resume (PAUSED -> RUNNING)."""

    @_handles(event, REFUSE, **{source.name: ROW})
    def handler(machine: Machine, ev: Event) -> Out:
        slot = machine.slot
        run = slot.run
        if slot.phase is source:
            moved = replace(run, state=RunState[target.name])
            effects = (_change(run, moved.state), Signal(run.id, method))
            return _put(machine, phase=target, run=moved), effects + _answer(ev, True)
        if slot.phase in (Phase.IDLE, Phase.CHECKING, Phase.RELEASING):
            return _deny(machine, ev, Problem("no-run", {"action": action}))
        return _deny(machine, ev, _cannot(run, action))

    return handler


_pause = _toggle(PauseRequested, "pause", Phase.RUNNING, Phase.PAUSED, "run.pause")
_resume = _toggle(ResumeRequested, "resume", Phase.PAUSED, Phase.RUNNING, "run.resume")


@_handles(
    CallRouted,
    REFUSE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
)
def _call_routed(machine: Machine, event: CallRouted) -> Out:
    run = _current(machine, event)
    if run is None or machine.slot.phase not in _LIVE_PHASES:
        why = "ending" if machine.slot.phase is Phase.MAKING_SAFE else "not active"
        return _deny(
            machine, event, Problem("stale-run", {"run": event.run, "why": why})
        )
    if event.instrument in run.routed:
        return _quiet(machine, event, True)
    moved = replace(run, routed=run.routed | {event.instrument})
    return _put(machine, run=moved), _answer(event, True)


@_handles(
    WorkerReportedEnd,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
)
def _worker_reported_end(machine: Machine, event: WorkerReportedEnd) -> Out:
    run = _current(machine, event)
    if run is None or machine.slot.phase not in _LIVE_PHASES:
        return _quiet(machine, event)
    outcome, error, detail = event.state, event.error, event.detail
    if outcome not in _OUTCOMES:
        outcome = "failed"
        error = "the experiment's end is unclear"
        detail = {"type": "ProtocolError", "message": error}
    claim = Claim(outcome, error, detail)
    return _end_body(
        machine, run, outcome, error, claim, event, never_started=not event.started
    )


@_handles(
    WorkerExited,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
)
def _worker_exited(machine: Machine, event: WorkerExited) -> Out:
    run = _current(machine, event)
    if run is None or machine.slot.phase not in _LIVE_PHASES or not run.live:
        return _quiet(
            machine, event
        )  # a start that did not get so far reports its own error
    detail = {
        "type": "WorkerDied",
        "message": reason_text(event.text),
        "exit_code": event.code,
    }
    claim = Claim("crashed", event.text, detail)
    return _end_body(machine, run, "crashed", event.text, claim, event)


@_handles(
    GraceOver,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
)
def _grace_over(machine: Machine, event: GraceOver) -> Out:
    run = _current(machine, event)
    if run is None or machine.slot.phase not in _LIVE_PHASES or run.overdue:
        return machine, ()
    return _put(machine, run=replace(run, overdue=True)), (Kill(run.id),)


@_handles(
    InstrumentLost,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
    MAKING_SAFE=ROW,
)
def _instrument_lost(machine: Machine, event: InstrumentLost) -> Out:
    run = _current(machine, event)
    phase = machine.slot.phase
    if run is None or phase not in (*_LIVE_PHASES, Phase.MAKING_SAFE):
        return machine, ()
    run = replace(run, lost=run.lost or event.why)
    if phase in (Phase.STOPPING, Phase.MAKING_SAFE):  # already stopping or over:
        # only the verdict is kept, for the ending to read
        return _put(machine, run=run), ()
    return _stop_run(machine, run)


@_handles(
    Observed,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
    MAKING_SAFE=ROW,
)
def _observed(machine: Machine, event: Observed) -> Out:
    run = _current(machine, event)
    if run is None or machine.slot.phase in (
        Phase.IDLE,
        Phase.CHECKING,
        Phase.RELEASING,
    ):
        return _quiet(machine, event, False)
    view = run.view
    if event.kind == "points":
        view = replace(view, points=event.data)
    elif event.kind == "progress":
        view = replace(view, done=event.data[0], total=event.data[1])
    elif event.kind == "folder":
        view = replace(view, folder=event.data)
    elif event.kind == "layout":
        view = replace(view, layout=event.data)
    return _put(machine, run=replace(run, view=view)), _answer(event, True)


# the ending


@_handles(BodyEnded, REFUSE, STARTING=ROW, RUNNING=ROW, PAUSED=ROW, STOPPING=ROW)
def _body_ended(machine: Machine, event: BodyEnded) -> Out:
    if event.outcome != "crashed" and event.outcome not in _OUTCOMES:
        raise ValueError(f"unknown outcome: {event.outcome!r}")
    slot = machine.slot
    if slot.phase in _LIVE_PHASES:
        run = _current(machine, event)
        if run is None:
            return _quiet(machine, event)
        return _end_body(machine, run, event.outcome, event.error, None, event)
    return _deny_ending(machine, event, "end body")


def _deny_ending(machine: Machine, event: Event, action: str) -> Out:
    run = machine.slot.run
    if run is None:
        return _deny(machine, event, Problem("no-run", {"action": action}))
    return _deny(machine, event, _cannot(run, action))


@_handles(MadeSafe, REFUSE, MAKING_SAFE=ROW)
def _made_safe(machine: Machine, event: MadeSafe) -> Out:
    run = _current(machine, event)
    if (
        machine.slot.phase is not Phase.MAKING_SAFE
        or run is None
        or run.safe is not None
    ):
        return _deny_ending(machine, event, "make safe")
    if event.not_safe:
        facts = dict(state=RunState.FAILED, safe=False, not_safe=tuple(event.not_safe))
    else:
        facts = dict(state=run.outcome, safe=True)
    failed = (
        event.failed or run.lost
    )  # an instrument was lost, or the data was not kept
    if failed:
        facts.update(state=RunState.FAILED, error=failed)
    moved = replace(run, **facts)
    change = _change(
        run, moved.state, error=moved.error, safe=moved.safe, not_safe=moved.not_safe
    )
    return _put(machine, run=moved), (change,) + _answer(event, True)


@_handles(
    RecordClosed,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
    MAKING_SAFE=ROW,
)
def _record_closed(machine: Machine, event: RecordClosed) -> Out:
    """The ending is over, whatever it got to say: a run never reported safe is not safe."""
    run = _current(machine, event)
    if run is None or machine.slot.phase not in (*_LIVE_PHASES, Phase.MAKING_SAFE):
        return _quiet(machine, event)
    if run.safe is None:
        run = replace(run, state=RunState.FAILED, safe=False)
    if event.steps:
        new = _put(
            machine, phase=Phase.RELEASING, run=run, holds=True, releasing=event.steps
        )
        return new, _answer(event, True)
    new, effects = _idle(machine, run=run)
    return new, effects + _answer(event, True)


@_handles(Ended, ROW)
def _ended(machine: Machine, event: Ended) -> Out:
    run = _current(machine, event)
    new = machine
    if run is not None and machine.slot.phase in (
        Phase.MAKING_SAFE,
        Phase.RELEASING,
        Phase.IDLE,
    ):
        new = _put(machine, run=replace(run, result=event.result))
    queue, effects = _q_ended(new.queue, event.result)
    return _q_answer(replace(new, queue=queue), effects, event)


def _step(event: type[Event], name: str):
    """LoanBack, Exported, ListenersDone: the control gives back, in order; the last frees the slot.
    Answered True when it did; False when the step is out of order, stale, or a listener's
    own start took the slot over (then nothing is freed and no `Freed` is owed)."""

    @_handles(event, IGNORE, RELEASING=ROW)
    def handler(machine: Machine, ev: Event) -> Out:
        slot = machine.slot
        owed = slot.releasing
        named = ev.run == "" or _current(machine, ev) is not None  # type: ignore[attr-defined]
        if slot.phase is not Phase.RELEASING or not named:
            return _quiet(machine, ev, False)
        if not owed or owed[0] != name:
            return _quiet(machine, ev, False)
        if len(owed) > 1:
            return _put(machine, releasing=owed[1:]), _answer(ev, False)
        new, effects = _idle(machine)
        return new, effects + _answer(ev, True)

    return handler


_loan_back = _step(LoanBack, "loan")
_exported = _step(Exported, "exports")
_listeners_done = _step(ListenersDone, "listeners")


@_handles(CloseRequested, ROW)
def _close_requested(machine: Machine, event: CloseRequested) -> Out:
    slot = machine.slot
    new = _put(
        machine,
        closing=True,
        close_wanted=slot.close_wanted or not event.begin_only,
    )
    effects: tuple[Effect, ...] = ()
    if slot.phase is Phase.CHECKING:
        new = _put(new, stop_early=True)
    elif slot.phase in (Phase.STARTING, Phase.RUNNING, Phase.PAUSED):
        new, effects = _stop_run(new, slot.run)
    new, more = _close_if_free(new)
    return new, effects + more + _answer(event, True)


@_handles(Contended, ROW)
def _contended(machine: Machine, event: Contended) -> Out:
    slot = machine.slot
    if slot.phase is Phase.IDLE and not slot.starting:
        return machine, ()
    return _put(machine, contended=True), ()


@_handles(GaveUp, IGNORE, CHECKING=ROW)
def _gave_up(machine: Machine, event: GaveUp) -> Out:
    if machine.slot.phase is not Phase.CHECKING:
        return _quiet(machine, event)
    new = _put(machine, phase=Phase.RELEASING, holds=True, releasing=event.steps)
    return new, _answer(event, True)


@_handles(AbandonRequested, ROW)
def _abandon_requested(machine: Machine, event: AbandonRequested) -> Out:
    slot = machine.slot
    new, effects = machine, ()
    if slot.phase is Phase.CHECKING:
        new = _put(machine, stop_early=True)
    elif slot.phase in (Phase.STARTING, Phase.RUNNING, Phase.PAUSED):
        new, effects = _stop_run(machine, slot.run)
    if slot.phase in _LIVE_PHASES or slot.phase is Phase.MAKING_SAFE:
        reason = "force" if event.force else "abandon"
        effects += (Kill(slot.run.id), Reclaim(reason))
    return new, effects + _answer(event, True)


@_handles(
    Reclaimed,
    IGNORE,
    STARTING=ROW,
    RUNNING=ROW,
    PAUSED=ROW,
    STOPPING=ROW,
    MAKING_SAFE=ROW,
)
def _reclaimed(machine: Machine, event: Reclaimed) -> Out:
    run = machine.slot.run
    if machine.slot.phase not in (*_LIVE_PHASES, Phase.MAKING_SAFE):
        return _quiet(machine, event, False)
    told = tuple(event.told)
    change = _change(run, RunState.FAILED, error=run.error, safe=False, not_safe=told)
    moved = replace(run, state=RunState.FAILED, safe=False, not_safe=told)
    new = _put(
        machine,
        phase=Phase.RELEASING,
        run=moved,
        abandoned=True,
        holds=True,
        releasing=RELEASE_STEPS,
    )
    return new, (change, *_answer(event, True))


@_handles(ControlBegan, ROW)
def _control_began(machine: Machine, event: ControlBegan) -> Out:
    return _put(machine, shown=event.shown), _answer(event, True)


@_handles(Annotated, ROW)
def _annotated(machine: Machine, event: Annotated) -> Out:
    shown = machine.slot.shown
    known = {f.name for f in fields(Shown)}
    unknown = (set(event.fields) | set(event.expect or ())) - known
    if unknown:
        raise ValueError(f"unknown facts: {sorted(unknown)}")
    if shown is None or any(
        getattr(shown, name) != value for name, value in (event.expect or {}).items()
    ):
        return _quiet(machine, event, False)
    return _put(machine, shown=replace(shown, **event.fields)), _answer(event, True)


@_handles(Unshown, ROW)
def _unshown(machine: Machine, event: Unshown) -> Out:
    shown = machine.slot.shown
    if shown is None or event.key not in (0, shown.key):
        return _quiet(machine, event, False)
    return _put(machine, shown=None), _answer(event, True)


@_handles(Wait, ROW)
def _wait(machine: Machine, event: Wait) -> Out:
    if holds(event.cond, machine):
        return _quiet(machine, event, True)
    return machine, (Park(event.ticket, event.cond),)


# --- the queue ---------------------------------------------------------------------------------


def _tidy(items: Sequence[Item]) -> tuple[Item, ...]:
    """After every change of the list: holds that touch become the first of them, and no hold stays
    when no run waits."""
    kept: list[Item] = []
    for item in items:
        if item.kind == "hold" and kept and kept[-1].kind == "hold":
            continue
        kept.append(item)
    if not any(item.kind == "run" for item in kept):
        return ()
    return tuple(kept)


def _hold_for(result: RunResult | None) -> Problem | None:
    """The hold a run's ending asks for; None after "done". A run that could not be made safe
    holds the queue as not safe whatever its state."""
    if result is None:
        return Problem("held-failed", {"error": "The run did not begin."})
    if result.safe is False:
        return Problem(
            "held-not-safe", {"names": [reason_text(item) for item in result.not_safe]}
        )
    if result.state is RunState.DONE:
        return None
    if result.state is RunState.STOPPED:
        return Problem("held-stopped")
    return Problem(
        "held-failed", {"error": reason_text(result.error or "The run failed.")}
    )


def _q_sync(queue: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """Keep the PC awake while the queue is on, and let it sleep when it is held, empty or closed."""
    want = queue.on and not queue.closed
    if want == queue.awake:
        return queue, ()
    return replace(queue, awake=want), (KeepAwake(want),)


def _q_settle(
    queue: QueueState, ended: tuple[RunResult | None] | None
) -> tuple[QueueState, tuple[Effect, ...]]:
    """The next step: `ended` is the result of a run that just ended, or None. At most one entry
    is taken; its `EntryOutcome` comes back as an event and goes on."""
    if queue.closed or not queue.on:
        return queue, ()
    if queue.feeding is not None:
        return (queue if ended is None else replace(queue, late_end=ended)), ()
    if ended is not None:
        held = _hold_for(ended[0])
        if held is not None and held.code == "held-stopped" and not queue.items:
            held = None  # the last run was stopped: nothing waits, nothing is held
        if held is None and queue.items and queue.items[0].kind == "hold":
            held = Problem("held-point")  # the hold stays first, shown
        if held is not None:
            return _q_sync(replace(queue, held=held, on=False))
    if queue.items and queue.items[0].kind == "hold":
        return queue, ()  # a run goes: its ending turns this hold into a "point"
    if not queue.items:
        return _q_sync(replace(queue, on=False, started=0))
    item = queue.items[0]
    taken = replace(
        queue, items=_tidy(queue.items[1:]), started=queue.started + 1, feeding=item
    )
    return taken, (StartEntry(item),)


def _q_ended(
    queue: QueueState, result: RunResult
) -> tuple[QueueState, tuple[Effect, ...]]:
    return _q_settle(replace(queue, busy=False), (result,))


def _q_freed(queue: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """The slot was let go: a start told "busy" has no ending coming, so look again."""
    if queue.feeding is not None:
        return replace(queue, freed=True), ()
    if not queue.busy:
        return queue, ()
    return _q_settle(replace(queue, busy=False), None)


def _q_index(queue: QueueState, entry_id: int) -> int | None:
    return next((i for i, item in enumerate(queue.items) if item.id == entry_id), None)


def _unknown(machine: Machine, event: Event, entry_id: int) -> Out:
    return _deny(machine, event, Problem("unknown-entry", {"entry": str(entry_id)}))


def _q_answer(machine: Machine, effects, event: Event, *, stop: bool = False) -> Out:
    """The effects, and the `Next` the caller is owed: the entry `feeding` that they took."""
    item = next((e.item for e in effects if isinstance(e, StartEntry)), None)
    return machine, tuple(effects) + _answer(event, Next(item, stop))


@_handles(QFreed, ROW)
def _q_free(machine: Machine, event: QFreed) -> Out:
    queue, effects = _q_freed(machine.queue)
    return _q_answer(replace(machine, queue=queue), effects, event)


def _q_done(
    machine: Machine, queue: QueueState, effects=(), *, event=None, value=None
) -> Out:
    """Settle the PC's awake state after a change of the queue and answer."""
    queue, more = _q_sync(queue)
    answer = () if event is None else _answer(event, value)
    return replace(machine, queue=queue), tuple(effects) + more + answer


@_handles(QAdd, ROW)
def _q_add(machine: Machine, event: QAdd) -> Out:
    queue = machine.queue
    item = Item(queue.ids_next, event.ref, "run", event.request)
    queue = replace(
        queue, items=_tidy(queue.items + (item,)), ids_next=queue.ids_next + 1
    )
    return _q_done(machine, queue, event=event, value=item)


@_handles(QAddMany, ROW)
def _q_add_many(machine: Machine, event: QAddMany) -> Out:
    queue = machine.queue
    found: list[Item] = []
    ids = queue.ids_next
    for ref, request in event.entries:
        if event.wait_between and found:
            found.append(Item(ids, "", "hold"))
            ids += 1
        found.append(Item(ids, ref, "run", request))
        ids += 1
    queue = replace(queue, items=_tidy(queue.items + tuple(found)), ids_next=ids)
    return _q_done(machine, queue, event=event, value=tuple(found))


@_handles(QAddHold, ROW)
def _q_add_hold(machine: Machine, event: QAddHold) -> Out:
    queue = machine.queue
    index = _q_index(queue, event.before)
    if index is None or queue.items[index].kind != "run":
        return _unknown(machine, event, event.before)
    if index and queue.items[index - 1].kind == "hold":
        return _quiet(machine, event, queue.items[index - 1])
    hold = Item(queue.ids_next, "", "hold")
    items = queue.items[:index] + (hold,) + queue.items[index:]
    queue = replace(queue, items=_tidy(items), ids_next=queue.ids_next + 1)
    return _q_done(machine, queue, event=event, value=hold)


@_handles(QRemove, ROW)
def _q_remove(machine: Machine, event: QRemove) -> Out:
    queue = machine.queue
    index = _q_index(queue, event.id)
    if index is None:
        return _unknown(machine, event, event.id)
    items = queue.items[:index] + queue.items[index + 1 :]
    return _q_done(machine, replace(queue, items=_tidy(items)), event=event, value=True)


@_handles(QMove, ROW)
def _q_move(machine: Machine, event: QMove) -> Out:
    queue = machine.queue
    index = _q_index(queue, event.id)
    if index is None:
        return _unknown(machine, event, event.id)
    target = max(0, min(len(queue.items) - 1, index + event.by))
    if event.by == 0 or target == index:
        return _quiet(machine, event, True)
    items = list(queue.items)
    items.insert(target, items.pop(index))
    queue = replace(queue, items=_tidy(items))
    return _q_done(machine, queue, event=event, value=True)


@_handles(QTake, ROW)
def _q_take(machine: Machine, event: QTake) -> Out:
    queue = machine.queue
    index = _q_index(queue, event.id)
    if index is None or queue.items[index].kind == "hold":
        return _unknown(machine, event, event.id)
    items = queue.items[:index] + queue.items[index + 1 :]
    queue = replace(queue, items=_tidy(items))
    return _q_done(machine, queue, event=event, value=machine.queue.items[index])


@_handles(QClear, ROW)
def _q_clear(machine: Machine, event: QClear) -> Out:
    queue = replace(machine.queue, items=())
    if queue.feeding is not None:
        queue = replace(queue, dropped=True)
    if queue.held is not None:
        queue = replace(queue, held=None, started=0)
    return _q_done(machine, queue, event=event)


@_handles(QHoldAfter, ROW)
def _q_hold_after(machine: Machine, event: QHoldAfter) -> Out:
    queue = machine.queue
    top = bool(queue.items) and queue.items[0].kind == "hold"
    if event.on:
        if top or not queue.items:
            return _quiet(machine, event)
        hold = Item(queue.ids_next, "", "hold")
        queue = replace(
            queue, items=_tidy((hold,) + queue.items), ids_next=queue.ids_next + 1
        )
    else:
        if not top:
            return _quiet(machine, event)
        queue = replace(queue, items=_tidy(queue.items[1:]))
    return _q_done(machine, queue, event=event)


def _drop_top_hold(queue: QueueState) -> QueueState:
    if queue.items and queue.items[0].kind == "hold":
        return replace(queue, items=_tidy(queue.items[1:]))
    return queue


def _q_go(machine: Machine, queue: QueueState, event: Event) -> Out:
    """Switched on: awake, then take the first step."""
    queue, effects = _q_sync(queue)
    more = last = ()
    if getattr(event, "settle", True):
        queue, more = _q_settle(queue, None)
        queue, last = _q_sync(queue)
    return _q_answer(replace(machine, queue=queue), effects + more + last, event)


@_handles(QSettle, ROW)
def _q_settle_now(machine: Machine, event: QSettle) -> Out:
    queue, effects = _q_settle(machine.queue, None)
    queue, more = _q_sync(queue)
    return _q_answer(replace(machine, queue=queue), effects + more, event)


@_handles(QRun, ROW)
def _q_run(machine: Machine, event: QRun) -> Out:
    queue = machine.queue
    if queue.closed or (not queue.items and not queue.on):
        return _quiet(machine, event, Next())
    if not queue.on:
        queue = _drop_top_hold(queue)
        if queue.held is None:
            queue = replace(queue, started=0)
        queue = replace(queue, on=True, held=None)
    return _q_go(machine, queue, event)


@_handles(QProceed, ROW)
def _q_proceed(machine: Machine, event: QProceed) -> Out:
    queue = machine.queue
    if queue.closed or queue.held is None:
        return _quiet(machine, event, Next())
    queue = replace(_drop_top_hold(queue), held=None, on=True)
    return _q_go(machine, queue, event)


@_handles(QStop, ROW)
def _q_stop(machine: Machine, event: QStop) -> Out:
    """A Stop with no run to stop: in the gap between two runs."""
    queue = machine.queue
    if queue.closed or not queue.on:
        return _quiet(machine, event, False)
    if queue.feeding is not None:
        queue = replace(queue, stop_asked=True)  # the entry in hand returns "stopped"
    elif not queue.items:  # the last run just ended: nothing waits, so nothing is held
        return _quiet(machine, event, True)
    else:
        queue = replace(queue, held=Problem("held-stopped"), on=False)
    return _q_done(machine, queue, event=event, value=True)


@_handles(QClose, ROW)
def _q_close(machine: Machine, event: QClose) -> Out:
    queue = replace(
        machine.queue, closed=True, on=False, held=None, items=(), started=0
    )
    return _q_done(machine, queue, event=event)


_HELD_KINDS = {
    "stopped": Problem("held-stopped"),
    "dropped": Problem("held-stopped"),
}


@_handles(EntryOutcome, ROW)
def _entry_outcome(machine: Machine, event: EntryOutcome) -> Out:
    queue = machine.queue
    item = queue.feeding
    if item is None or item.id != event.id:
        return _quiet(machine, event, Next())
    late, stopped, dropped = queue.late_end, queue.stop_asked, queue.dropped
    closed, freed = queue.closed, queue.freed
    queue = replace(
        queue, feeding=None, late_end=None, stop_asked=False, dropped=False, freed=False
    )
    kind, detail = event.kind, event.detail
    ended = None
    if stopped and kind != "started":
        kind = "stopped"
    if not closed and dropped and kind != "started":
        if queue.items:  # added since: they wait for a Continue
            queue = replace(queue, held=Problem("held-stopped"), on=False)
        else:
            queue = replace(queue, on=False)
        queue = replace(queue, started=0)
        kind = "dropped"
    elif not closed and kind != "started":
        queue = replace(
            queue, items=_tidy((item,) + queue.items), started=queue.started - 1
        )
        if kind == "busy":
            # the run's ending has not been called yet, or came while the start was answered
            # (`late`): it is processed now, never dropped
            ended = late
            queue = replace(queue, busy=late is None and not freed)
        else:
            held = _HELD_KINDS.get(kind) or detail
            queue = replace(queue, held=held, on=False)
    elif kind == "started":
        ended = None if closed else late
    effects: tuple[Effect, ...] = ()
    # a Stop that came after its last look: the run has just started, stopped
    stop = (stopped or dropped) and kind == "started" and not closed
    again = not closed and (
        (kind == "busy" and (ended is not None or freed))
        or (kind == "started" and ended is not None)
    )
    if again:
        queue, more = _q_settle(queue, ended)
        effects += more
    queue, more = _q_sync(queue)
    return _q_answer(replace(machine, queue=queue), effects + more, event, stop=stop)
