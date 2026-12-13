"""The actor: one inbox, events applied in order, refusals raised in the caller, waits, close."""

from __future__ import annotations

import threading
import time

import pytest
from nanoapp_core import queuestate as qs
from nanoapp_core import runstate as rs
from nanoapp_core.actor import Actor, Effectors, LaneEffectors
from nanoapp_core.errors import Refused
from nanoapp_core.runstate import Cond, Machine, Phase

WAIT = 10.0


class Recorder(Effectors):
    def __init__(self) -> None:
        self.seen: list[rs.Effect] = []

    def run(self, effect: rs.Effect) -> None:
        self.seen.append(effect)
        super().run(effect)


@pytest.fixture
def actors():
    made: list[Actor] = []
    before = set(threading.enumerate())  # threads other tests left are not this one's

    def make(effectors=None, *, machine=None, **kwargs) -> Actor:
        actor = Actor(
            Machine() if machine is None else machine, effectors, "test", **kwargs
        )
        made.append(actor)
        return actor

    yield make
    for actor in made:
        assert actor.close(WAIT)
    assert not left_since(before)


def left_since(before: set[threading.Thread]) -> list[threading.Thread]:
    return [
        t
        for t in threading.enumerate()
        if t.name.startswith("nanoapp-") and t not in before
    ]


def start_a_run(actor: Actor, run: str = "r1") -> None:
    actor.ask(rs.StartRequested())
    actor.ask(rs.Reached(run))
    actor.ask(rs.WorkerUp(run))


def end_the_run(actor: Actor, run: str = "r1") -> None:
    actor.send(rs.StartOver())
    actor.ask(rs.BodyEnded(run, "done"))
    actor.ask(rs.MadeSafe(run))
    actor.ask(rs.RecordClosed(run))


def test_events_from_one_thread_are_applied_in_order(actors):
    actor = actors(machine=qs.QueueState(), step=qs.transition, holds=qs.holds)
    entries = [actor.ask(qs.QAdd(f"e{i}")) for i in range(50)]
    for i in range(50):
        actor.send(qs.QAdd(f"s{i}"))
    actor.ask(qs.QAdd("last"))
    items = actor.snapshot().items
    assert [item.id for item in entries] == list(range(1, 51))
    assert [item.id for item in items] == list(range(1, 102))
    assert [item.ref for item in items][50:52] == ["s0", "s1"]


def test_the_state_is_replaced_whole_and_a_snapshot_never_changes(actors):
    actor = actors()
    before = actor.snapshot()
    start_a_run(actor)
    assert before == Machine() and before.slot.phase is Phase.IDLE
    assert actor.snapshot().slot.phase is Phase.RUNNING
    assert actor.snapshot() != before


def test_effects_reach_the_effectors_in_order_after_the_state_is_swapped(actors):
    recorder = Recorder()
    actor = actors(recorder)
    start_a_run(actor)
    actor.ask(rs.StopRequested())
    kinds = [type(e).__name__ for e in recorder.seen]
    assert kinds == [
        "Reply",  # StartRequested
        "Notify",  # Reached: the first change ...
        "Reply",  # ... then the answer
        "Notify",  # WorkerUp
        "Reply",
        "Notify",  # StopRequested: the change, the notice to the worker
        "Signal",
        "ArmGrace",
        "Reply",
    ]


def test_a_refusal_is_raised_in_the_callers_thread(actors):
    actor = actors()
    with pytest.raises(Refused, match="Cannot pause: no run is active.") as caught:
        actor.ask(rs.PauseRequested())
    assert caught.value.problem.code == "no-run"
    start_a_run(actor)
    with pytest.raises(Refused, match="r1: cannot resume while running") as caught:
        actor.ask(rs.ResumeRequested())
    assert caught.value.problem.code == "wrong-state"
    with pytest.raises(Refused) as caught:
        actor.ask(rs.StartRequested())
    assert caught.value.problem.code == "run-active"
    assert actor.snapshot().slot.phase is Phase.RUNNING, "a refusal changes nothing"


def test_a_refusal_raised_from_other_threads_reaches_each_asker(actors):
    actor = actors()
    start_a_run(actor)
    errors: list[BaseException] = []

    def ask() -> None:
        try:
            actor.ask(rs.StartRequested())
        except Refused as exc:
            errors.append(exc)

    threads = [threading.Thread(target=ask) for _ in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    assert len(errors) == 16 and {e.problem.code for e in errors} == {"run-active"}


def test_concurrent_stops_change_once(actors):
    actor = actors()
    start_a_run(actor)
    barrier = threading.Barrier(16)
    results: list[object] = []

    def stop() -> None:
        barrier.wait()
        results.append(actor.ask(rs.StopRequested()))

    threads = [threading.Thread(target=stop) for _ in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    assert results.count(True) == 1 and results.count(False) == 15


def test_wait_holds_at_once_when_the_condition_already_does(actors):
    actor = actors()
    assert actor.wait(Cond.FREED, WAIT)
    assert actor.wait(Cond.NOT_STARTING, WAIT)


def test_wait_returns_when_the_condition_comes_and_times_out_when_it_does_not(actors):
    actor = actors()
    start_a_run(actor)
    assert not actor.wait(Cond.FREED, 0.05)
    assert not actor.wait(Cond.FINISHED, 0.05)
    answers: list[bool] = []
    waiter = threading.Thread(
        target=lambda: answers.append(actor.wait(Cond.FREED, WAIT))
    )
    waiter.start()
    end_the_run(actor)
    waiter.join(WAIT)
    assert answers == [True]
    assert actor.wait(Cond.FINISHED, WAIT)


def test_a_wait_that_gave_up_is_forgotten(actors):
    actor = actors()
    start_a_run(actor)
    assert not actor.wait(Cond.FREED, 0.05)
    actor.ask(rs.Wait(Cond.STARTED))  # the actor has handled the cancel by now
    end_the_run(actor)
    assert actor.wait(Cond.FREED, WAIT)


def test_close_joins_and_leaves_no_thread(actors):
    before = set(threading.enumerate())
    actor = Actor(Machine(), LaneEffectors("lane"), "closing")
    start_a_run(actor)
    names = {t.name for t in actor.threads()}
    assert names == {"nanoapp-closing", "nanoapp-lane"}
    assert actor.close(WAIT) is True
    assert actor.threads() == []
    assert not left_since(before)
    actor.send(rs.StopRequested())  # dropped, never raises
    with pytest.raises(Refused) as caught:
        actor.ask(rs.StopRequested())
    assert caught.value.problem.code == "closed"
    assert actor.close(WAIT) is True  # twice is fine


def test_close_ends_the_waits(actors):
    actor = actors()
    start_a_run(actor)
    answers: list[bool] = []
    waiter = threading.Thread(
        target=lambda: answers.append(actor.wait(Cond.FREED, None))
    )
    waiter.start()
    assert not actor.wait(Cond.FINISHED, 0.05)
    actor.close(WAIT)
    waiter.join(WAIT)
    assert answers == [False]


def test_an_error_in_a_transition_replies_the_ticket_and_keeps_the_state(actors):
    actor = actors()
    start_a_run(actor)
    before = actor.snapshot()
    with pytest.raises(RuntimeError, match="BodyEnded failed"):
        actor.ask(rs.BodyEnded("r1", "exploded"))
    assert actor.snapshot() == before
    actor.send(rs.BodyEnded("r1", "exploded"))  # no ticket: logged, the actor lives on
    assert actor.ask(rs.StopRequested()) is True
    assert actor.snapshot().slot.phase is Phase.STOPPING


def test_an_error_of_an_effector_does_not_stop_the_actor(actors):
    class Broken(Effectors):
        def run(self, effect: rs.Effect) -> None:
            if isinstance(effect, rs.Signal):
                raise OSError("pipe closed")
            super().run(effect)

    actor = actors(Broken())
    start_a_run(actor)
    assert actor.ask(rs.StopRequested()) is True
    assert actor.ask(rs.StopRequested()) is False


def test_a_blocking_effect_never_blocks_the_actor(actors):
    gate = threading.Event()
    started = threading.Event()

    class Slow(LaneEffectors):
        def handle(self, effect: rs.Effect) -> None:
            if isinstance(effect, rs.Signal):
                started.set()
                gate.wait(WAIT)

    lane = Slow("slow")
    actor = actors(lane)
    start_a_run(actor)
    asker = threading.Thread(target=lambda: actor.ask(rs.StopRequested()))
    asker.start()  # its answer waits behind the slow signal in the lane
    assert started.wait(WAIT)
    for i in range(20):
        actor.send(rs.ControlBegan(rs.Shown(title=f"t{i}")))
    deadline = threading.Event()
    while not _shown_is(actor, "t19") and not deadline.wait(0.01):
        pass
    assert _shown_is(actor, "t19"), "the actor went on"
    assert asker.is_alive()
    gate.set()
    asker.join(WAIT)
    assert not asker.is_alive()


def _shown_is(actor: Actor, title: str) -> bool:
    shown = actor.snapshot().slot.shown
    return shown is not None and shown.title == title


def test_an_effector_thread_cannot_wait_on_the_actor(actors):
    problems: list[BaseException] = []

    class Greedy(LaneEffectors):
        actor: Actor

        def handle(self, effect: rs.Effect) -> None:
            if isinstance(effect, rs.Signal):
                try:
                    self.actor.ask(rs.StopRequested())
                except RuntimeError as exc:
                    problems.append(exc)

    lane = Greedy("greedy")
    actor = actors(lane)
    lane.actor = actor
    start_a_run(actor)
    actor.ask(rs.StopRequested())
    deadline = threading.Event()
    while not problems and not deadline.wait(0.01):
        pass
    assert problems and "cannot wait on the actor" in str(problems[0])


def test_a_caller_whose_event_came_after_the_last_read_is_not_left_waiting(actors):
    actor = actors()
    assert actor.close(WAIT)
    actor._closed = (
        False  # the race: `close` began after the caller looked, before it put
    )
    started = time.monotonic()
    assert not actor.wait(Cond.FREED, WAIT)
    with pytest.raises(Refused) as caught:
        actor.ask(rs.StopRequested())
    assert caught.value.problem.code == "closed"
    assert time.monotonic() - started < WAIT / 2


@pytest.fixture
def stray():
    """A `nanoapp-*` thread another test left in this process: alive when the test
    starts, and until after the `actors` check at its end."""
    stop = threading.Event()
    thread = threading.Thread(target=stop.wait, name="nanoapp-stray", daemon=True)
    thread.start()
    yield thread
    stop.set()
    thread.join(WAIT)


def test_a_thread_another_test_left_is_not_an_actors_leak(stray, actors):
    actor = actors()
    start_a_run(actor)
    assert stray.is_alive()
