"""The state of the run queue as one pure value, and the function that moves it.

`transition(queue, event) -> (queue, effects)` is the one step, as `runstate.transition` is for the
run: no thread, no lock, no I/O. A `QueueState` is a frozen value (the entries, the hold, the entry
being started). The queue never reads the run's slot: `RunQueue` tells it when a run ended (`QEnded`)
and when the control let the run go (`QFreed`), and the machine of the run knows nothing of it.
`RunQueue` runs it on an `Actor` of its own.
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from nanoapp_sdk.problem import Problem

from nanoapp_core.problems import reason_text
from nanoapp_core.runstate import (
    Effect,
    Event,
    Park,
    RunResult,
    RunState,
    Wait,
    answer,
    deny,
    quiet,
)


class QueueCond(enum.Enum):
    """What `Wait` can wait for on the queue."""

    UNFED = "unfed"  # no entry is in hand: every start the queue made has been answered


@dataclass(frozen=True)
class Item:
    """A queue entry the model orders: what the request is stays outside."""

    id: int
    ref: str = ""
    kind: str = "run"  # "run" or "hold" (a hold point)
    request: object = field(
        default=None, compare=False, repr=False
    )  # the caller's, as given
    series: str = (
        ""  # the id of the series a run, or a hold between its steps, belongs to
    )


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
    hold: int = 0  # the number of the last hold: a "Continue" names the one it saw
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
    # moves on at a Stop, a Clear, a bad ending and a new start by hand: what was asked for under
    # an older one (a series takes seconds to add) switches nothing on
    epoch: int = 0


@dataclass(frozen=True)
class QAdd(Event):
    ref: str = ""
    request: object = None
    follow: int | None = None  # the `epoch` it goes on under: see `_added`
    ticket: object = None  # answered with the new `Item`


@dataclass(frozen=True)
class QAddMany(Event):
    """Several entries in a row, none between them (a series): `entries` are `(ref, request)`;
    with `wait_between` a hold point sits between two steps of `per` runs each. `series` marks
    them all (`QRemoveSeries`). `replace` are waiting runs that leave, the entries taking the
    place of the first of them (a run that is not waiting refuses the event). Answered with
    every new `Item`."""

    entries: tuple[tuple[str, object], ...] = ()
    wait_between: bool = False
    per: int = 1
    replace: tuple[int, ...] = ()
    series: str = ""
    follow: int | None = None  # as `QAdd.follow`
    ticket: object = None


@dataclass(frozen=True)
class QRemoveSeries(Event):
    series: str
    ticket: object = None  # answered with the number of runs that left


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
    epoch: int | None = None  # the one it was pressed under: an older one does nothing
    settle: bool = (
        True  # False: only switch on (the caller tells the window, then `QSettle`)
    )
    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class QProceed(Event):
    seen: int = 0  # the number of the hold it was pressed on
    epoch: int | None = None  # as `QRun.epoch`
    settle: bool = True  # False: only clear the hold (then `QSettle`)
    # `(item id, request)`: what that entry asks from here on
    accepted: tuple[int, object] | None = None
    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class QSettle(Event):
    """Take the next step now (an entry to start, or nothing)."""

    ticket: object = None  # answered with a `Next`


@dataclass(frozen=True)
class QStop(Event):
    ticket: object = None  # answered with a bool


@dataclass(frozen=True)
class QRenew(Event):
    """What was asked for before no longer counts (a run is stopped, or started by hand)."""

    ticket: object = None  # answered with the new `epoch`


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


@dataclass(frozen=True)
class QEnded(Event):
    """A run ended (`result` None: nothing began, a start that raised after the lend)."""

    result: RunResult | None
    ticket: object = None  # answered with a `Next`


# --- effects -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class KeepAwake(Effect):
    on: bool


@dataclass(frozen=True)
class StartEntry(Effect):
    """Check and start the entry on a thread of its own: it reports `EntryOutcome`."""

    item: Item


# --- the step ----------------------------------------------------------------------------------

Out = tuple[QueueState, tuple[Effect, ...]]
_HANDLERS: dict[type[Event], Callable[..., Out]] = {}


def _handles(event: type[Event]):
    """Register the handler of `event`."""

    def register(handler):
        _HANDLERS[event] = handler
        return handler

    return register


def transition(queue: QueueState, event: Event) -> Out:
    """The one step: the new queue (the same one if nothing changed) and what to do about it."""
    handler = _HANDLERS.get(type(event))
    if handler is None:
        raise TypeError(f"no transition {type(event).__name__}")
    new, effects = handler(queue, event)
    return new, tuple(effects)


def holds(cond: QueueCond, queue: QueueState) -> bool:
    return queue.feeding is None


@_handles(Wait)
def _wait(queue: QueueState, event: Wait) -> Out:
    if holds(event.cond, queue):
        return quiet(queue, event, True)
    return queue, (Park(event.ticket, event.cond),)


@_handles(QEnded)
def _q_end(queue: QueueState, event: QEnded) -> Out:
    if _hold_for(event.result) is not None:
        queue = _renewed(queue)
    queue, effects = _q_ended(queue, event.result)
    return _q_answer(queue, effects, event)


def _renewed(queue: QueueState) -> QueueState:
    return replace(queue, epoch=queue.epoch + 1)


def _stale(queue: QueueState, epoch: int | None) -> bool:
    return epoch is not None and epoch != queue.epoch


@_handles(QRenew)
def _q_renew(queue: QueueState, event: QRenew) -> Out:
    queue = _renewed(queue)
    return quiet(queue, event, queue.epoch)


def _added(old: QueueState, new: QueueState, follow: int | None) -> QueueState:
    """`new` switched on when what it adds to `old` goes on after the run that goes: asked for
    under this `epoch`, and nothing waited before it (older runs were not asked to start; a hold
    that a run left with nothing waiting is not its: the run that goes was started since)."""
    idle = not (old.on or old.items or old.closed)
    if follow is None or _stale(old, follow) or not idle:
        return new
    return replace(new, on=True, started=0, held=None)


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


def _hold(queue: QueueState, held: Problem) -> QueueState:
    return replace(queue, held=held, on=False, hold=queue.hold + 1)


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
            return _q_sync(_hold(queue, held))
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


def _unknown(queue: QueueState, event: Event, entry_id: int | str) -> Out:
    return deny(queue, event, Problem("unknown-entry", {"entry": str(entry_id)}))


def _q_answer(queue: QueueState, effects, event: Event, *, stop: bool = False) -> Out:
    """The effects, and the `Next` the caller is owed: the entry `feeding` that they took."""
    item = next((e.item for e in effects if isinstance(e, StartEntry)), None)
    return queue, tuple(effects) + answer(event, Next(item, stop))


@_handles(QFreed)
def _q_free(queue: QueueState, event: QFreed) -> Out:
    queue, effects = _q_freed(queue)
    return _q_answer(queue, effects, event)


def _q_done(queue: QueueState, effects=(), *, event=None, value=None) -> Out:
    """Settle the PC's awake state after a change of the queue and answer."""
    queue, more = _q_sync(queue)
    reply = () if event is None else answer(event, value)
    return queue, tuple(effects) + more + reply


@_handles(QAdd)
def _q_add(queue: QueueState, event: QAdd) -> Out:
    item = Item(queue.ids_next, event.ref, "run", event.request)
    new = replace(
        queue, items=_tidy(queue.items + (item,)), ids_next=queue.ids_next + 1
    )
    return _q_done(_added(queue, new, event.follow), event=event, value=item)


@_handles(QAddMany)
def _q_add_many(queue: QueueState, event: QAddMany) -> Out:
    gone = {i: _q_index(queue, i) for i in event.replace}
    for entry_id, index in gone.items():
        if index is None or queue.items[index].kind != "run":
            return _unknown(queue, event, entry_id)
    found: list[Item] = []
    ids = queue.ids_next
    for n, (ref, request) in enumerate(event.entries):
        if event.wait_between and n and n % event.per == 0:
            found.append(Item(ids, "", "hold", series=event.series))
            ids += 1
        found.append(Item(ids, ref, "run", request, event.series))
        ids += 1
    items = list(queue.items)
    at = len(items)
    if gone:
        at = min(gone.values())  # nothing before it leaves
        items = [item for i, item in enumerate(items) if i not in gone.values()]
    items[at:at] = found
    new = replace(queue, items=_tidy(items), ids_next=ids)
    return _q_done(_added(queue, new, event.follow), event=event, value=tuple(found))


def _without(queue: QueueState, items: Sequence[Item]) -> QueueState:
    """The queue with only `items` left; one with no run left forgets why it was held, as a
    clear does: the next run added is not under the reason of one that is gone."""
    queue = replace(queue, items=_tidy(items))
    if any(i.kind == "run" for i in queue.items) or queue.held is None:
        return queue
    return replace(queue, held=None, started=0)


@_handles(QRemoveSeries)
def _q_remove_series(queue: QueueState, event: QRemoveSeries) -> Out:
    mine = [i for i in queue.items if i.series == event.series != ""]
    if not any(i.kind == "run" for i in mine):
        return _unknown(queue, event, event.series)
    queue = _without(queue, [i for i in queue.items if i not in mine])
    runs = sum(1 for i in mine if i.kind == "run")
    return _q_done(queue, event=event, value=runs)


@_handles(QAddHold)
def _q_add_hold(queue: QueueState, event: QAddHold) -> Out:
    index = _q_index(queue, event.before)
    if index is None or queue.items[index].kind != "run":
        return _unknown(queue, event, event.before)
    if index and queue.items[index - 1].kind == "hold":
        return quiet(queue, event, queue.items[index - 1])
    hold = Item(queue.ids_next, "", "hold")
    items = queue.items[:index] + (hold,) + queue.items[index:]
    queue = replace(queue, items=_tidy(items), ids_next=queue.ids_next + 1)
    return _q_done(queue, event=event, value=hold)


@_handles(QRemove)
def _q_remove(queue: QueueState, event: QRemove) -> Out:
    index = _q_index(queue, event.id)
    if index is None:
        return _unknown(queue, event, event.id)
    items = queue.items[:index] + queue.items[index + 1 :]
    return _q_done(_without(queue, items), event=event, value=True)


@_handles(QMove)
def _q_move(queue: QueueState, event: QMove) -> Out:
    index = _q_index(queue, event.id)
    if index is None:
        return _unknown(queue, event, event.id)
    items = list(queue.items)
    # a run trades places with the runs around it and every hold stays where it is (a run put
    # past a hold would make two of them touch, and one go); a hold moves among all
    slots = [
        n
        for n, item in enumerate(items)
        if item.kind == "run" or items[index].kind == "hold"
    ]
    at = slots.index(index)
    target = max(0, min(len(slots) - 1, at + event.by))
    if target == at:
        return quiet(queue, event, True)
    moving = [items[n] for n in slots]
    moving.insert(target, moving.pop(at))
    for n, item in zip(slots, moving, strict=True):
        items[n] = item
    queue = replace(queue, items=_tidy(items))
    return _q_done(queue, event=event, value=True)


@_handles(QTake)
def _q_take(queue: QueueState, event: QTake) -> Out:
    index = _q_index(queue, event.id)
    if index is None or queue.items[index].kind == "hold":
        return _unknown(queue, event, event.id)
    taken = queue.items[index]
    queue = _without(queue, queue.items[:index] + queue.items[index + 1 :])
    return _q_done(queue, event=event, value=taken)


@_handles(QClear)
def _q_clear(queue: QueueState, event: QClear) -> Out:
    queue = replace(_renewed(queue), items=())
    if queue.feeding is not None:
        queue = replace(queue, dropped=True)
    if queue.held is not None:
        queue = replace(queue, held=None, started=0)
    return _q_done(queue, event=event)


@_handles(QHoldAfter)
def _q_hold_after(queue: QueueState, event: QHoldAfter) -> Out:
    top = bool(queue.items) and queue.items[0].kind == "hold"
    if event.on:
        if top or not queue.items:
            return quiet(queue, event)
        hold = Item(queue.ids_next, "", "hold")
        queue = replace(
            queue, items=_tidy((hold,) + queue.items), ids_next=queue.ids_next + 1
        )
    else:
        if not top:
            return quiet(queue, event)
        queue = replace(queue, items=_tidy(queue.items[1:]))
    return _q_done(queue, event=event)


def _drop_top_hold(queue: QueueState) -> QueueState:
    if queue.items and queue.items[0].kind == "hold":
        return replace(queue, items=_tidy(queue.items[1:]))
    return queue


def _q_go(queue: QueueState, event: Event) -> Out:
    """Switched on: awake, then take the first step."""
    queue, effects = _q_sync(queue)
    more = last = ()
    if getattr(event, "settle", True):
        queue, more = _q_settle(queue, None)
        queue, last = _q_sync(queue)
    return _q_answer(queue, effects + more + last, event)


@_handles(QSettle)
def _q_settle_now(queue: QueueState, event: QSettle) -> Out:
    queue, effects = _q_settle(queue, None)
    queue, more = _q_sync(queue)
    return _q_answer(queue, effects + more, event)


@_handles(QRun)
def _q_run(queue: QueueState, event: QRun) -> Out:
    idle = not queue.items and not queue.on
    if queue.closed or idle or _stale(queue, event.epoch):
        return quiet(queue, event, Next())
    if not queue.on:
        queue = _drop_top_hold(queue)
        if queue.held is None:
            queue = replace(queue, started=0)
        queue = replace(queue, on=True, held=None)
    return _q_go(queue, event)


@_handles(QProceed)
def _q_proceed(queue: QueueState, event: QProceed) -> Out:
    stale = event.seen != queue.hold or _stale(queue, event.epoch)
    if queue.closed or queue.held is None or stale:
        return quiet(queue, event, Next())
    queue = replace(_drop_top_hold(queue), held=None, on=True)
    if event.accepted is not None:
        key, request = event.accepted
        items = tuple(
            replace(x, request=request) if x.id == key else x for x in queue.items
        )
        queue = replace(queue, items=items)
    return _q_go(queue, event)


@_handles(QStop)
def _q_stop(queue: QueueState, event: QStop) -> Out:
    """A Stop with no run to stop: in the gap between two runs."""
    queue = _renewed(queue)
    if queue.closed or not queue.on:
        return quiet(queue, event, False)
    if queue.feeding is not None:
        queue = replace(queue, stop_asked=True)  # the entry in hand returns "stopped"
    elif not queue.items:  # the last run just ended: nothing waits, so nothing is held
        return quiet(queue, event, True)
    else:
        queue = _hold(queue, Problem("held-stopped"))
    return _q_done(queue, event=event, value=True)


@_handles(QClose)
def _q_close(queue: QueueState, event: QClose) -> Out:
    queue = replace(queue, closed=True, on=False, held=None, items=(), started=0)
    return _q_done(queue, event=event)


_HELD_KINDS = {
    "stopped": Problem("held-stopped"),
    "dropped": Problem("held-stopped"),
}


@_handles(EntryOutcome)
def _entry_outcome(queue: QueueState, event: EntryOutcome) -> Out:
    item = queue.feeding
    if item is None or item.id != event.id:
        return quiet(queue, event, Next())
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
            queue = _hold(queue, Problem("held-stopped"))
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
            queue = _hold(queue, held)
    elif kind == "started":
        ended = None if closed else late
    effects: tuple[Effect, ...] = ()
    # a Stop that came after its last look: the run has just started, stopped
    stop = (stopped or dropped) and kind == "started" and not closed
    again = not closed and (
        (kind == "busy" and (ended is not None or freed))
        or (kind == "started" and ended is not None)
    )
    if again and stop:  # the run was over already: the Stop is for what comes next
        held = _hold_for(ended[0]) or Problem("held-stopped")
        waits = queue.items or held.code != "held-stopped"
        queue = _hold(queue, held) if waits else replace(queue, on=False)
        queue = replace(queue, started=0)
    elif again:
        queue, more = _q_settle(queue, ended)
        effects += more
    queue, more = _q_sync(queue)
    return _q_answer(queue, effects + more, event, stop=stop)
