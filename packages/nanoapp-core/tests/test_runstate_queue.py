"""The queue's part of the model, as pure stories (no thread, no control): what each event
does to `QueueState`, what the caller is owed (`Next`), and the rules the queue's PRs
settled (a stopped last run holds nothing, a held queue starts nothing, a start in hand
is answered once). Seeded random walks hold the invariants."""

from __future__ import annotations

import dataclasses
import random

import pytest
from nanoapp_core import queuestate as qs
from nanoapp_core import runstate as rs
from nanoapp_core.queuestate import QueueState, transition
from nanoapp_core.runstate import RunResult, RunState
from nanoapp_sdk.problem import Problem

TICKET = object()


def result(state=RunState.DONE, safe=True):
    return RunResult("r", state, None, None, safe, () if safe else ("smu: on",))


def step(queue: QueueState, event):
    """`(queue, answer, effects)`: the answer is what the ticket was given."""
    event = (
        dataclasses.replace(event, ticket=TICKET) if hasattr(event, "ticket") else event
    )
    queue, effects = transition(queue, event)
    answers = [
        e.value for e in effects if isinstance(e, rs.Reply) and e.ticket is TICKET
    ]
    assert len(answers) <= 1
    return queue, (answers[0] if answers else "no answer"), effects


def filled(count=2, *, on=False) -> QueueState:
    queue = QueueState()
    for n in range(count):
        queue, _, _ = step(queue, qs.QAdd(f"e{n}", f"request {n}"))
    if on:
        queue, _, _ = step(queue, qs.QRun())
    return queue


def test_run_hands_the_first_entry_over_and_keeps_the_pc_awake():
    queue, answer, effects = step(filled(2), qs.QRun())
    assert answer == qs.Next(queue.feeding)
    assert queue.feeding.ref == "e0" and queue.feeding.request == "request 0"
    assert queue.on and queue.started == 1 and [i.ref for i in queue.items] == ["e1"]
    assert qs.KeepAwake(True) in effects and qs.StartEntry(queue.feeding) in effects


def test_run_can_switch_on_first_and_settle_after():
    queue, answer, _ = step(filled(2), qs.QRun(settle=False))
    assert answer == qs.Next() and queue.on and queue.feeding is None
    assert queue.started == 0
    queue, answer, effects = step(queue, qs.QSettle())
    assert answer.item.ref == "e0" and qs.StartEntry(answer.item) in effects
    held = dataclasses.replace(
        queue, feeding=None, on=False, held=Problem("held-stopped")
    )
    queue, answer, _ = step(held, qs.QProceed(settle=False))
    assert answer == qs.Next() and queue.on and queue.held is None


def test_an_ending_done_starts_the_next_and_the_last_switches_the_queue_off():
    queue, first, _ = step(filled(2), qs.QRun())
    queue, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert answer == qs.Next()
    queue, second, _ = step(queue, qs.QEnded(result()))
    assert second.item.ref == "e1" and queue.started == 2
    queue, answer, _ = step(queue, qs.EntryOutcome(second.item.id, "started"))
    queue, answer, effects = step(queue, qs.QEnded(result()))
    assert answer == qs.Next() and not queue.on and queue.started == 0
    assert queue.held is None and qs.KeepAwake(False) in effects


def test_a_run_that_ended_badly_holds_the_queue_with_its_reason():
    for ending, held in [
        (result(RunState.STOPPED), Problem("held-stopped")),
        (result(RunState.FAILED), Problem("held-failed", {"error": "The run failed."})),
        (result(safe=False), Problem("held-not-safe", {"names": ["smu: on"]})),
    ]:
        queue, first, _ = step(filled(2), qs.QRun())
        queue, _, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
        queue, answer, effects = step(queue, qs.QEnded(ending))
        assert answer == qs.Next() and queue.held == held
        assert not queue.on and qs.KeepAwake(False) in effects
        # a held queue starts nothing more: no ending, no free call
        for event in (qs.QEnded(result()), qs.QFreed()):
            again, answer, _ = step(queue, event)
            assert answer == qs.Next() and again == queue


def test_a_stopped_last_run_holds_nothing():
    queue, first, _ = step(filled(1), qs.QRun())
    queue, _, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    queue, _, _ = step(queue, qs.QEnded(result(RunState.STOPPED)))
    assert queue.held is None and not queue.on


def test_a_stop_in_the_gap_holds_the_queue_unless_nothing_waits():
    queue, _, _ = step(filled(2), qs.QRun())  # e0 in hand
    queue, _, _ = step(queue, qs.EntryOutcome(queue.feeding.id, "started"))
    stopped, answer, _ = step(queue, qs.QStop())
    assert answer is True and stopped.held == Problem("held-stopped") and not stopped.on
    last, _, _ = step(filled(1), qs.QRun())
    last, _, _ = step(last, qs.EntryOutcome(last.feeding.id, "started"))
    kept, answer, _ = step(last, qs.QStop())  # nothing waits: nothing to hold (PR #90)
    assert answer is True and kept.held is None and kept.on
    off, answer, _ = step(filled(2), qs.QStop())
    assert answer is False
    assert off == dataclasses.replace(filled(2), epoch=1)  # an add on its way waits


def test_a_stop_while_an_entry_is_in_hand_is_kept_for_its_answer():
    queue, first, _ = step(filled(2), qs.QRun())
    queue, answer, _ = step(queue, qs.QStop())
    assert answer is True and queue.stop_asked
    held, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "busy"))
    assert answer == qs.Next() and held.held == Problem("held-stopped")
    assert [i.ref for i in held.items] == ["e0", "e1"]  # the entry is back, first
    done, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert answer == qs.Next(None, stop=True)  # the run just started is stopped


def test_a_clear_while_an_entry_is_in_hand_drops_it_and_stops_a_run_it_started():
    queue, first, _ = step(filled(2), qs.QRun())
    queue, _, _ = step(queue, qs.QClear())
    assert queue.dropped and queue.items == ()
    refused, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "dropped"))
    assert answer == qs.Next() and refused.items == () and not refused.on
    started, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert answer == qs.Next(None, stop=True) and started.started == 1


def test_busy_waits_for_the_free_call_unless_it_already_came():
    in_hand, first, _ = step(filled(1), qs.QRun())
    waiting, answer, _ = step(in_hand, qs.EntryOutcome(first.item.id, "busy"))
    queue = waiting
    assert answer == qs.Next() and queue.busy and queue.started == 0 and queue.on
    again, answer, _ = step(waiting, qs.QFreed())
    assert answer.item.id == first.item.id and not again.busy
    # the free call came while the start was in hand: look again at once
    freed, _, _ = step(in_hand, qs.QFreed())
    assert freed.freed
    again, answer, _ = step(freed, qs.EntryOutcome(first.item.id, "busy"))
    assert answer.item.id == first.item.id and not again.busy


def test_an_ending_that_comes_while_an_entry_is_in_hand_is_taken_up_after_its_answer():
    queue, first, _ = step(filled(2), qs.QRun())
    queue, answer, _ = step(queue, qs.QEnded(result()))
    assert answer == qs.Next() and queue.late_end is not None
    queue, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert answer.item.ref == "e1"  # the late ending went on to the next entry
    # the same ending, answered busy: processed now, the entry was not lost
    queue, first, _ = step(filled(2), qs.QRun())
    queue, _, _ = step(queue, qs.QEnded(result()))
    queue, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "busy"))
    assert answer.item.id == first.item.id and not queue.busy


@pytest.mark.parametrize("press", [qs.QStop, qs.QClear])
def test_a_stop_after_a_run_was_over_and_before_its_answer_holds_the_rest(press):
    queue, first, _ = step(filled(2), qs.QRun())
    queue, _, _ = step(queue, qs.QEnded(result()))
    queue, _, _ = step(queue, press())
    if press is qs.QClear:
        queue, _, _ = step(queue, qs.QAdd("later", "request"))
    queue, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert answer.item is None and queue.feeding is None and not queue.on
    assert queue.held.code == "held-stopped" and len(queue.items) == 1


def test_a_refused_entry_goes_back_to_the_top_and_holds_the_queue():
    queue, first, _ = step(filled(2), qs.QRun())
    detail = Problem(
        "held-refused",
        {
            "blockers": [],
            "problems": {"": Problem("error", {"detail": "boom"}).to_json()},
        },
    )
    queue, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "held", detail))
    assert answer == qs.Next() and queue.held == detail and not queue.on
    assert [i.ref for i in queue.items] == ["e0", "e1"] and queue.started == 0
    queue, answer, _ = step(
        queue, qs.QProceed(seen=queue.hold)
    )  # Continue: the same entry again
    assert answer.item.ref == "e0" and queue.held is None


def test_a_hold_point_at_the_top_holds_after_the_run_and_run_drops_it():
    queue = filled(2)
    queue, _, _ = step(queue, qs.QHoldAfter(True))
    assert queue.items[0].kind == "hold"
    off, answer, _ = step(queue, qs.QRun())  # off: pressing Run is Continue
    assert answer.item.ref == "e0" and [i.kind for i in off.items] == ["run"]
    queue, first, _ = step(filled(2), qs.QRun())
    queue, _, _ = step(queue, qs.QHoldAfter(True))
    queue, _, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    queue, answer, _ = step(queue, qs.QEnded(result()))
    assert answer == qs.Next() and queue.held == Problem("held-point")


def test_a_series_is_one_event_with_a_hold_between_runs():
    queue, items, _ = step(
        QueueState(), qs.QAddMany((("a", 1), ("b", 2), ("c", 3)), True)
    )
    assert [i.kind for i in items] == ["run", "hold", "run", "hold", "run"]
    assert [i.request for i in queue.items if i.kind == "run"] == [1, 2, 3]
    assert len({i.id for i in queue.items}) == 5
    plain, items, _ = step(QueueState(), qs.QAddMany((("a", 1), ("b", 2)), False))
    assert [i.kind for i in items] == ["run", "run"]


def test_a_series_hold_sits_between_steps_of_several_runs():
    queue, items, _ = step(
        QueueState(), qs.QAddMany((("a", 1), ("b", 2), ("c", 3), ("d", 4)), True, per=2)
    )
    assert [i.kind for i in items] == ["run", "run", "hold", "run", "run"]


def test_a_series_replaces_the_runs_it_repeats_where_the_first_was():
    queue, _, _ = step(filled(4), qs.QAddHold(2))
    ids = [i.id for i in queue.items if i.kind == "run"]
    queue, items, _ = step(
        queue, qs.QAddMany((("n", 1), ("n", 2)), replace=(ids[1], ids[3]), series="s")
    )
    assert [i.ref for i in queue.items if i.kind == "run"] == ["e0", "n", "n", "e2"]
    assert [i.kind for i in queue.items][:2] == ["run", "hold"]  # the hold stays
    again, answer, _ = step(queue, qs.QAddMany((("x", 1),), replace=(ids[0], 99)))
    assert isinstance(answer, rs.Denied) and again == queue


def test_removing_a_series_takes_its_runs_and_holds_and_counts_the_runs():
    queue, _, _ = step(filled(2), qs.QAddMany((("a", 1), ("b", 2)), True, series="s"))
    queue, answer, _ = step(queue, qs.QRemoveSeries("s"))
    assert answer == 2 and [i.ref for i in queue.items] == ["e0", "e1"]
    again, answer, _ = step(queue, qs.QRemoveSeries("s"))
    assert isinstance(answer, rs.Denied) and again == queue


def test_a_closed_queue_starts_nothing_and_ignores_the_late_answer():
    queue, first, _ = step(filled(2), qs.QRun())
    queue, answer, effects = step(queue, qs.QClose())
    assert queue.closed and queue.items == () and not queue.on and queue.started == 0
    assert qs.KeepAwake(False) in effects
    queue, answer, _ = step(queue, qs.QEnded(result()))
    assert answer == qs.Next() and queue.feeding == first.item
    queue, answer, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert answer == qs.Next() and queue.feeding is None
    queue, answer, _ = step(queue, qs.QRun())
    assert answer == qs.Next() and not queue.on


def test_an_unknown_entry_is_refused_not_ignored():
    queue = filled(1)
    for event in (qs.QRemove(99), qs.QMove(99, 1), qs.QTake(99), qs.QAddHold(99)):
        again, answer, _ = step(queue, event)
        assert isinstance(answer, rs.Denied) and answer.problem.code == "unknown-entry"
        assert again == queue


def test_an_answer_that_is_not_for_the_entry_in_hand_changes_nothing():
    queue, first, _ = step(filled(2), qs.QRun())
    again, answer, _ = step(queue, qs.EntryOutcome(first.item.id + 50, "started"))
    assert answer == qs.Next() and again == queue


def _events(rng: random.Random, queue: QueueState):
    feeding = queue.feeding
    ids = [i.id for i in queue.items] or [1]
    kinds = ["started", "busy", "dropped", "stopped", "held"]
    detail = ("refused", ((), {"": Problem("error", {"detail": "x"})}))
    return [
        lambda: qs.QAdd(f"e{rng.randrange(3)}", object()),
        lambda: qs.QAddMany(
            ((f"s{rng.randrange(3)}", object()),) * rng.randrange(1, 4),
            rng.random() < 0.5,
        ),
        lambda: qs.QAddHold(rng.choice(ids)),
        lambda: qs.QRemove(rng.choice(ids)),
        lambda: qs.QMove(rng.choice(ids), rng.choice([-1, 0, 1])),
        lambda: qs.QTake(rng.choice(ids)),
        lambda: qs.QClear(),
        lambda: qs.QHoldAfter(rng.random() < 0.5),
        lambda: qs.QRun(),
        lambda: qs.QRun(settle=False),
        lambda: qs.QSettle(),
        lambda: qs.QProceed(seen=queue.hold),
        lambda: qs.QStop(),
        lambda: qs.QFreed(),
        lambda: qs.QEnded(
            rng.choice([None, result(), result(RunState.STOPPED), result(safe=False)]),
        ),
        lambda: qs.EntryOutcome(
            feeding.id if feeding else 99, rng.choice(kinds), detail
        ),
        lambda: qs.EntryOutcome(feeding.id if feeding else 99, "started"),
        lambda: qs.QClose() if rng.random() < 0.05 else qs.QRun(),
    ]


def test_random_walks_keep_the_queue_consistent_and_answer_every_ticket():
    for seed in range(300):
        rng = random.Random(seed)
        queue = QueueState()
        for _ in range(60):
            event = rng.choice(_events(rng, queue))()
            before = queue
            queue, answer, effects = step(queue, event)
            assert answer != "no answer", (seed, event)
            if hasattr(answer, "item") and answer.item is not None:
                # handed over once, and it is the entry in hand
                assert answer.item == queue.feeding
            ids = [i.id for i in queue.items]
            assert len(ids) == len(set(ids)), (seed, "an id twice")
            assert queue.feeding is None or queue.feeding.id not in ids, seed
            assert queue.started >= 0 and not (queue.on and queue.held), seed
            assert not (queue.held and queue.on), seed
            kinds = [i.kind for i in queue.items]
            assert all(not (a == b == "hold") for a, b in zip(kinds, kinds[1:])), seed
            assert not kinds or "run" in kinds, (seed, "a hold alone")
            if queue.closed:
                assert not queue.on, seed  # entries may still be added
            if before.held is not None and queue.held is None:
                gone = (qs.QRemove, qs.QRemoveSeries, qs.QTake)
                assert isinstance(
                    event, (qs.QRun, qs.QProceed, qs.QClear, qs.QClose)
                ) or (isinstance(event, gone) and not queue.items), (seed, event)
            if before.feeding is None and queue.feeding is not None:
                assert any(isinstance(e, qs.StartEntry) for e in effects), seed
            assert queue.awake == (queue.on and not queue.closed), (seed, event)


def test_unfed_holds_while_no_entry_is_in_hand():
    queue, first, _ = step(filled(1), qs.QRun())
    assert not qs.holds(qs.QueueCond.UNFED, queue)
    queue, _, _ = step(queue, qs.EntryOutcome(first.item.id, "started"))
    assert qs.holds(qs.QueueCond.UNFED, queue)


def test_a_continue_that_names_another_hold_clears_nothing():
    """The model's own check, the atomic one: the queue may hold again between the look and it."""
    queue, _, _ = step(filled(2), qs.QRun())
    queue, _, _ = step(queue, qs.EntryOutcome(queue.feeding.id, "started"))
    held, _, _ = step(queue, qs.QStop())
    after, answer, _ = step(held, qs.QProceed(seen=held.hold - 1))
    assert answer == qs.Next() and after.held == held.held and not after.on
