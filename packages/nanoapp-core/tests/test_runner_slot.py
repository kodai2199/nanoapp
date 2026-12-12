"""The runner and the actor's slot: a Ctrl+C right after the actor accepted a start gives the
slot back; callbacks on the actor's own lanes can stop, pause and resume but cannot ask; a
Runner on an actor it shares (the run control's) only runs, and the slot is freed only by the
control's release steps."""

from __future__ import annotations

import threading
import pytest
from pathlib import Path
from nanoapp_core import (
    actor as actor_module,
    runner as runner_module,
    bench,
    runstate as rs,
)
from nanoapp_core.errors import Refused
from nanoapp_core.runstate import Phase, RunState, StopRequested
from core_support.runner import SLOW, bench_data, exp, ENV, PLUGINS
from nanoapp_core.actor import Actor
from nanoapp_core.runner import Runner, RunSettings, _RunEffects
from core_support.stress import EXPERIMENT, FakeInstruments, FakeWorkerProcess, Script


HERE = Path(__file__).resolve().parent


PARAMS = {"stop": 1, "step": 0.5}


def test_a_ctrl_c_after_the_actor_accepted_a_start_gives_the_slot_back(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    real = actor_module.Ticket.wait
    fired = []

    def wait(self, timeout=None):  # the Ctrl+C lands while start waits for the answer
        if not fired and threading.current_thread() is threading.main_thread():
            fired.append(1)
            raise KeyboardInterrupt
        return real(self, timeout)

    monkeypatch.setattr(actor_module.Ticket, "wait", wait)
    with pytest.raises(KeyboardInterrupt):
        rig.runner.start(exp("sweep"), PARAMS)
    monkeypatch.setattr(actor_module.Ticket, "wait", real)
    assert fired
    slot = rig.runner._actor.snapshot().slot
    assert slot.phase is Phase.IDLE and not slot.starting
    assert not rig.runner._starting
    result = rig.run(exp("sweep"), PARAMS)  # a later start works
    assert result.state is RunState.DONE


def test_a_refused_start_does_not_touch_the_slot_of_the_run_that_is_going(
    make, tmp_path
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    rig.runner.start(exp("sweep"), {"stop": 3, "step": 0.1})
    with pytest.raises(Refused):
        rig.runner.start(exp("sweep"), PARAMS)
    assert rig.runner._actor.snapshot().slot.phase is not Phase.IDLE
    rig.runner.stop()
    rig.finish()


class OnLane:
    """Calls `action(runner)` once, on the runner's own lane, at the first change to `state`."""

    def __init__(self, monkeypatch, state, action):
        self.errors, self.answers = [], []
        self.threads = []
        real = runner_module.Runner._changed
        fired = []

        def changed(runner, change):
            if change.new is state and not fired:
                fired.append(1)
                self.threads.append(threading.current_thread())
                try:
                    self.answers.append(action(runner))
                except BaseException as exc:
                    self.errors.append(exc)
            return real(runner, change)

        monkeypatch.setattr(runner_module.Runner, "_changed", changed)


def test_stop_from_a_callback_on_the_lane_stops_the_run(make, tmp_path, monkeypatch):
    rig = make(bench_data(tmp_path, limits=SLOW))
    lane = OnLane(monkeypatch, RunState.STARTING, lambda runner: runner.stop())
    rig.runner.start(exp("sweep"), {"stop": 3, "step": 0.1})
    result = rig.finish()
    assert lane.errors == [] and lane.answers == [True]
    assert lane.threads[0] is not threading.main_thread()
    assert result.state is RunState.STOPPED and result.safe


def test_pause_and_resume_from_callbacks_on_the_lane_do_not_raise(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    paused = OnLane(monkeypatch, RunState.RUNNING, lambda runner: runner.pause())
    resumed = OnLane(monkeypatch, RunState.PAUSED, lambda runner: runner.resume())
    rig.runner.start(exp("sweep"), PARAMS)
    result = rig.finish()
    assert paused.errors == [] and resumed.errors == []
    assert result.state is RunState.DONE
    assert "paused" in rig.states() and "running" in rig.states()[2:]


def test_ask_from_a_lane_thread_raises_instead_of_deadlocking(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    lane = OnLane(
        monkeypatch,
        RunState.STARTING,
        lambda runner: runner._actor.ask(StopRequested()),
    )
    rig.runner.start(exp("sweep"), PARAMS)
    result = rig.finish()
    assert len(lane.errors) == 1 and isinstance(lane.errors[0], RuntimeError)
    assert result.state is RunState.DONE


WAIT = 20.0


class SharedActorRig:
    """One shared actor, and Runners made one after the other on it, as the control does."""

    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
        self.effects = _RunEffects()
        self.actor = Actor(rs.Machine(), self.effects, "control")
        self.instruments = FakeInstruments()
        self.workers: list = []
        self.events: list = []
        self.runners: list[Runner] = []

    def factory(self, name, command, cwd, **callbacks):
        script = Script(finish_after=2)
        return FakeWorkerProcess(
            name, command, cwd, script=script, registry=self.workers, **callbacks
        )

    def runner(self, **more) -> Runner:
        made = Runner(
            [PLUGINS],
            bench.parse(bench_data(self.tmp_path, limits=SLOW)),
            on_event=self.events.append,
            settings=RunSettings(
                env=ENV, hello_timeout=0.3, stop_grace=0.05, start_timeout=5.0
            ),
            instruments=self.instruments,
            worker_factory=self.factory,
            **more,
        )
        self.runners.append(made)
        return made

    def start(self, runner: Runner) -> str:
        """What the control does around `Runner.start`: take the slot, start."""
        self.actor.ask(rs.StartRequested())
        return runner.start(EXPERIMENT, PARAMS)

    def run_once(self, runner: Runner) -> str:
        run_id = self.start(runner)
        self.actor.send(rs.StartOver())
        assert self.actor.wait(rs.Cond.NOT_STARTING, WAIT)
        assert self.actor.wait(rs.Cond.FINISHED, WAIT)
        return run_id

    def release(self, run_id: str) -> list:
        return [
            self.actor.ask(step(run_id))
            for step in (rs.LoanBack, rs.Exported, rs.ListenersDone)
        ]


@pytest.fixture
def rig(tmp_path):
    rig = SharedActorRig(tmp_path)
    yield rig
    for made in (
        rig.runners
    ):  # closing twice is harmless; one the test never closed has threads
        made.close()
    assert rig.actor.close(10.0)
    assert not [w for w in rig.workers if w.alive]


def test_two_runs_one_after_the_other_free_the_slot_only_by_the_controls_steps(rig):
    for _ in range(2):
        runner = rig.runner(actor=rig.actor)
        run_id = rig.run_once(runner)
        slot = rig.actor.snapshot().slot
        assert slot.phase is rs.Phase.RELEASING and slot.holds
        assert slot.releasing == rs.RELEASE_STEPS
        assert slot.run.state is rs.RunState.DONE
        assert runner.wait(WAIT).state is rs.RunState.DONE
        assert not rig.actor.wait(rs.Cond.FREED, 0.2)  # the runner never frees it
        runner.close()  # lets go of its own things only
        assert rig.actor.snapshot().slot.phase is rs.Phase.RELEASING
        assert rig.release(run_id) == [False, False, True]
        assert rig.actor.snapshot().slot.phase is rs.Phase.IDLE


def test_a_shared_runner_does_not_take_the_slot_or_end_its_start_itself(rig):
    runner = rig.runner(actor=rig.actor)
    run_id = rig.start(runner)
    assert rig.actor.snapshot().slot.starting  # still the control's start
    rig.actor.send(rs.StartOver())
    assert rig.actor.wait(rs.Cond.FINISHED, WAIT)
    rig.release(run_id)
    runner.close()


def test_a_shared_runner_refused_by_the_slot_never_starts(rig):
    runner = rig.runner(actor=rig.actor)
    run_id = rig.run_once(runner)  # the slot stays held: nobody released it
    with pytest.raises(Exception, match="already active"):
        rig.start(rig.runner(actor=rig.actor))
    rig.release(run_id)
    runner.close()


def test_closing_a_shared_runner_leaves_the_actor_and_the_slot_alone(rig):
    runner = rig.runner(actor=rig.actor)
    run_id = rig.run_once(runner)
    rig.release(run_id)
    runner.close()
    slot = rig.actor.snapshot().slot
    assert not slot.closing and not slot.closed
    assert rig.actor.threads()  # the actor and its lane are still there
    rig.actor.ask(rs.StartRequested())  # and it still takes a start
    rig.actor.send(rs.StartOver())
    assert rig.actor.wait(rs.Cond.OVER, WAIT)


def test_the_effectors_find_the_runner_of_a_run_by_its_id(rig):
    first = rig.runner(actor=rig.actor)
    first_id = rig.run_once(first)
    rig.release(first_id)
    second = rig.runner(actor=rig.actor)
    assert rig.actor.effectors is rig.effects
    assert rig.effects.runner_for(first_id) is first
    second_id = rig.run_once(second)
    assert rig.effects.runner_for(second_id) is second
    assert rig.effects.runner_for("nobody") is None
    rig.release(second_id)
    first.close()
    second.close()


def test_a_runner_may_give_its_own_steps(rig):
    runner = rig.runner(actor=rig.actor, steps=("loan",))
    run_id = rig.run_once(runner)
    assert rig.actor.snapshot().slot.releasing == ("loan",)
    assert rig.actor.ask(rs.LoanBack(run_id)) is True
    assert rig.actor.snapshot().slot.phase is rs.Phase.IDLE
    runner.close()


def test_steps_without_an_actor_are_a_mistake(rig):
    with pytest.raises(ValueError):
        rig.runner(steps=("loan",))


def test_a_standalone_runner_still_frees_its_own_slot(rig):
    runner = rig.runner()
    try:
        runner.start(EXPERIMENT, PARAMS)
        assert runner.wait(WAIT).state is rs.RunState.DONE
        assert runner._actor.wait(rs.Cond.OVER, WAIT)
        assert runner._actor.snapshot().slot.releasing == ()
    finally:
        runner.close()
    assert runner._actor.threads() == []
