"""The queue's part of the model, as pure stories (no thread, no control): what each event
does to `QueueState`, what the caller is owed (`Next`), and the rules the queue's PRs
settled (a stopped last run holds nothing, a held queue starts nothing, a start in hand
is answered once). Seeded random walks hold the invariants."""

from __future__ import annotations

import dataclasses
import random

from nanoapp_core import runstate as rs
from nanoapp_core.runstate import Machine, RunResult, RunState, transition
from nanoapp_sdk.problem import Problem

TICKET = object()


def result(state=RunState.DONE, safe=True):
    return RunResult("r", state, None, None, safe, () if safe else ("smu: on",))


def step(machine: Machine, event):
    """`(machine, answer, effects)`: the answer is what the ticket was given."""
    event = (
        dataclasses.replace(event, ticket=TICKET) if hasattr(event, "ticket") else event
    )
    machine, effects = transition(machine, event)
    answers = [
        e.value for e in effects if isinstance(e, rs.Reply) and e.ticket is TICKET
    ]
    assert len(answers) <= 1
    return machine, (answers[0] if answers else "no answer"), effects


def filled(count=2, *, on=False) -> Machine:
    machine = Machine()
    for n in range(count):
        machine, _, _ = step(machine, rs.QAdd(f"e{n}", f"request {n}"))
    if on:
        machine, _, _ = step(machine, rs.QRun())
    return machine


def test_run_hands_the_first_entry_over_and_keeps_the_pc_awake():
    machine, answer, effects = step(filled(2), rs.QRun())
    queue = machine.queue
    assert answer == rs.Next(queue.feeding)
    assert queue.feeding.ref == "e0" and queue.feeding.request == "request 0"
    assert queue.on and queue.started == 1 and [i.ref for i in queue.items] == ["e1"]
    assert rs.KeepAwake(True) in effects and rs.StartEntry(queue.feeding) in effects


def test_run_can_switch_on_first_and_settle_after():
    machine, answer, _ = step(filled(2), rs.QRun(settle=False))
    assert answer == rs.Next() and machine.queue.on and machine.queue.feeding is None
    assert machine.queue.started == 0
    machine, answer, effects = step(machine, rs.QSettle())
    assert answer.item.ref == "e0" and rs.StartEntry(answer.item) in effects
    held = dataclasses.replace(
        machine.queue, feeding=None, on=False, held=Problem("held-stopped")
    )
    held_machine = dataclasses.replace(machine, queue=held)
    machine, answer, _ = step(held_machine, rs.QProceed(settle=False))
    assert answer == rs.Next() and machine.queue.on and machine.queue.held is None


def test_an_ending_done_starts_the_next_and_the_last_switches_the_queue_off():
    machine, first, _ = step(filled(2), rs.QRun())
    machine, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    assert answer == rs.Next()
    machine, second, _ = step(machine, rs.Ended("r", result()))
    assert second.item.ref == "e1" and machine.queue.started == 2
    machine, answer, _ = step(machine, rs.EntryOutcome(second.item.id, "started"))
    machine, answer, effects = step(machine, rs.Ended("r", result()))
    queue = machine.queue
    assert answer == rs.Next() and not queue.on and queue.started == 0
    assert queue.held is None and rs.KeepAwake(False) in effects


def test_a_run_that_ended_badly_holds_the_queue_with_its_reason():
    for ending, held in [
        (result(RunState.STOPPED), Problem("held-stopped")),
        (result(RunState.FAILED), Problem("held-failed", {"error": "The run failed."})),
        (result(safe=False), Problem("held-not-safe", {"names": ["smu: on"]})),
    ]:
        machine, first, _ = step(filled(2), rs.QRun())
        machine, _, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
        machine, answer, effects = step(machine, rs.Ended("r", ending))
        assert answer == rs.Next() and machine.queue.held == held
        assert not machine.queue.on and rs.KeepAwake(False) in effects
        # a held queue starts nothing more: no ending, no free call
        for event in (rs.Ended("r", result()), rs.QFreed()):
            again, answer, _ = step(machine, event)
            assert answer == rs.Next() and again.queue == machine.queue


def test_a_stopped_last_run_holds_nothing():
    machine, first, _ = step(filled(1), rs.QRun())
    machine, _, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    machine, _, _ = step(machine, rs.Ended("r", result(RunState.STOPPED)))
    assert machine.queue.held is None and not machine.queue.on


def test_a_stop_in_the_gap_holds_the_queue_unless_nothing_waits():
    machine, _, _ = step(filled(2), rs.QRun())  # e0 in hand
    machine, _, _ = step(machine, rs.EntryOutcome(machine.queue.feeding.id, "started"))
    stopped, answer, _ = step(machine, rs.QStop())
    assert (
        answer is True
        and stopped.queue.held == Problem("held-stopped")
        and not stopped.queue.on
    )
    last, _, _ = step(filled(1), rs.QRun())
    last, _, _ = step(last, rs.EntryOutcome(last.queue.feeding.id, "started"))
    kept, answer, _ = step(last, rs.QStop())  # nothing waits: nothing to hold (PR #90)
    assert answer is True and kept.queue.held is None and kept.queue.on
    off, answer, _ = step(filled(2), rs.QStop())
    assert answer is False and off.queue == filled(2).queue


def test_a_stop_while_an_entry_is_in_hand_is_kept_for_its_answer():
    machine, first, _ = step(filled(2), rs.QRun())
    machine, answer, _ = step(machine, rs.QStop())
    assert answer is True and machine.queue.stop_asked
    held, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "busy"))
    assert answer == rs.Next() and held.queue.held == Problem("held-stopped")
    assert [i.ref for i in held.queue.items] == ["e0", "e1"]  # the entry is back, first
    done, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    assert answer == rs.Next(None, stop=True)  # the run just started is stopped


def test_a_clear_while_an_entry_is_in_hand_drops_it_and_stops_a_run_it_started():
    machine, first, _ = step(filled(2), rs.QRun())
    machine, _, _ = step(machine, rs.QClear())
    assert machine.queue.dropped and machine.queue.items == ()
    refused, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "dropped"))
    assert answer == rs.Next() and refused.queue.items == () and not refused.queue.on
    started, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    assert answer == rs.Next(None, stop=True) and started.queue.started == 1


def test_busy_waits_for_the_free_call_unless_it_already_came():
    machine, first, _ = step(filled(1), rs.QRun())
    waiting, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "busy"))
    queue = waiting.queue
    assert answer == rs.Next() and queue.busy and queue.started == 0 and queue.on
    again, answer, _ = step(waiting, rs.QFreed())
    assert answer.item.id == first.item.id and not again.queue.busy
    # the free call came while the start was in hand: look again at once
    freed, _, _ = step(machine, rs.QFreed())
    assert freed.queue.freed
    again, answer, _ = step(freed, rs.EntryOutcome(first.item.id, "busy"))
    assert answer.item.id == first.item.id and not again.queue.busy


def test_an_ending_that_comes_while_an_entry_is_in_hand_is_taken_up_after_its_answer():
    machine, first, _ = step(filled(2), rs.QRun())
    machine, answer, _ = step(machine, rs.Ended("r", result()))
    assert answer == rs.Next() and machine.queue.late_end is not None
    machine, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    assert answer.item.ref == "e1"  # the late ending went on to the next entry
    # the same ending, answered busy: processed now, the entry was not lost
    machine, first, _ = step(filled(2), rs.QRun())
    machine, _, _ = step(machine, rs.Ended("r", result()))
    machine, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "busy"))
    assert answer.item.id == first.item.id and not machine.queue.busy


def test_a_refused_entry_goes_back_to_the_top_and_holds_the_queue():
    machine, first, _ = step(filled(2), rs.QRun())
    detail = Problem(
        "held-refused",
        {
            "blockers": [],
            "problems": {"": Problem("error", {"detail": "boom"}).to_json()},
        },
    )
    machine, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "held", detail))
    queue = machine.queue
    assert answer == rs.Next() and queue.held == detail and not queue.on
    assert [i.ref for i in queue.items] == ["e0", "e1"] and queue.started == 0
    machine, answer, _ = step(machine, rs.QProceed())  # Continue: the same entry again
    assert answer.item.ref == "e0" and machine.queue.held is None


def test_a_hold_point_at_the_top_holds_after_the_run_and_run_drops_it():
    machine = filled(2)
    machine, _, _ = step(machine, rs.QHoldAfter(True))
    assert machine.queue.items[0].kind == "hold"
    off, answer, _ = step(machine, rs.QRun())  # off: pressing Run is Continue
    assert answer.item.ref == "e0" and [i.kind for i in off.queue.items] == ["run"]
    machine, first, _ = step(filled(2), rs.QRun())
    machine, _, _ = step(machine, rs.QHoldAfter(True))
    machine, _, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    machine, answer, _ = step(machine, rs.Ended("r", result()))
    assert answer == rs.Next() and machine.queue.held == Problem("held-point")


def test_a_series_is_one_event_with_a_hold_between_runs():
    machine, items, _ = step(
        Machine(), rs.QAddMany((("a", 1), ("b", 2), ("c", 3)), True)
    )
    assert [i.kind for i in items] == ["run", "hold", "run", "hold", "run"]
    assert [i.request for i in machine.queue.items if i.kind == "run"] == [1, 2, 3]
    assert len({i.id for i in machine.queue.items}) == 5
    plain, items, _ = step(Machine(), rs.QAddMany((("a", 1), ("b", 2)), False))
    assert [i.kind for i in items] == ["run", "run"]


def test_a_closed_queue_starts_nothing_and_ignores_the_late_answer():
    machine, first, _ = step(filled(2), rs.QRun())
    machine, answer, effects = step(machine, rs.QClose())
    queue = machine.queue
    assert queue.closed and queue.items == () and not queue.on and queue.started == 0
    assert rs.KeepAwake(False) in effects
    machine, answer, _ = step(machine, rs.Ended("r", result()))
    assert answer == rs.Next() and machine.queue.feeding == first.item
    machine, answer, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    assert answer == rs.Next() and machine.queue.feeding is None
    machine, answer, _ = step(machine, rs.QRun())
    assert answer == rs.Next() and not machine.queue.on


def test_an_unknown_entry_is_refused_not_ignored():
    machine = filled(1)
    for event in (rs.QRemove(99), rs.QMove(99, 1), rs.QTake(99), rs.QAddHold(99)):
        again, answer, _ = step(machine, event)
        assert isinstance(answer, rs.Denied) and answer.problem.code == "unknown-entry"
        assert again.queue == machine.queue


def test_an_answer_that_is_not_for_the_entry_in_hand_changes_nothing():
    machine, first, _ = step(filled(2), rs.QRun())
    again, answer, _ = step(machine, rs.EntryOutcome(first.item.id + 50, "started"))
    assert answer == rs.Next() and again.queue == machine.queue


def _events(rng: random.Random, machine: Machine):
    feeding = machine.queue.feeding
    ids = [i.id for i in machine.queue.items] or [1]
    kinds = ["started", "busy", "dropped", "stopped", "held"]
    detail = ("refused", ((), {"": Problem("error", {"detail": "x"})}))
    return [
        lambda: rs.QAdd(f"e{rng.randrange(3)}", object()),
        lambda: rs.QAddMany(
            ((f"s{rng.randrange(3)}", object()),) * rng.randrange(1, 4),
            rng.random() < 0.5,
        ),
        lambda: rs.QAddHold(rng.choice(ids)),
        lambda: rs.QRemove(rng.choice(ids)),
        lambda: rs.QMove(rng.choice(ids), rng.choice([-1, 0, 1])),
        lambda: rs.QTake(rng.choice(ids)),
        lambda: rs.QClear(),
        lambda: rs.QHoldAfter(rng.random() < 0.5),
        lambda: rs.QRun(),
        lambda: rs.QRun(settle=False),
        lambda: rs.QSettle(),
        lambda: rs.QProceed(),
        lambda: rs.QStop(),
        lambda: rs.QFreed(),
        lambda: rs.Ended(
            "r",
            rng.choice([None, result(), result(RunState.STOPPED), result(safe=False)]),
        ),
        lambda: rs.EntryOutcome(
            feeding.id if feeding else 99, rng.choice(kinds), detail
        ),
        lambda: rs.EntryOutcome(feeding.id if feeding else 99, "started"),
        lambda: rs.QClose() if rng.random() < 0.05 else rs.QRun(),
    ]


def test_random_walks_keep_the_queue_consistent_and_answer_every_ticket():
    for seed in range(300):
        rng = random.Random(seed)
        machine = Machine()
        for _ in range(60):
            event = rng.choice(_events(rng, machine))()
            before = machine
            machine, answer, effects = step(machine, event)
            queue = machine.queue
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
            if before.queue.held is not None and queue.held is None:
                assert isinstance(
                    event, (rs.QRun, rs.QProceed, rs.QClear, rs.QClose)
                ), (seed, event)
            if before.queue.feeding is None and queue.feeding is not None:
                assert any(isinstance(e, rs.StartEntry) for e in effects), seed
            assert queue.awake == (queue.on and not queue.closed), (seed, event)


def test_unfed_holds_while_no_entry_is_in_hand():
    machine, first, _ = step(filled(1), rs.QRun())
    assert not rs.holds(rs.Cond.UNFED, machine)
    machine, _, _ = step(machine, rs.EntryOutcome(first.item.id, "started"))
    assert rs.holds(rs.Cond.UNFED, machine)
