"""A Runner on an actor it shares (the run control's): the control takes the slot and ends the
start, the Runner only runs; the slot is freed only by the control's release steps.

The experiment's worker and the instruments are the stress rig's fakes."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from nanoapp_core import bench
from nanoapp_core import runstate as rs
from nanoapp_core.actor import Actor
from nanoapp_core.runner import Runner, RunSettings, _RunEffects

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stress = load("test_stress_machine_rig_shared", HERE / "test_stress_machine.py")
helpers = stress.helpers
WAIT = 20.0
PARAMS = {"stop": 1, "step": 0.5}


class Rig:
    """One shared actor, and Runners made one after the other on it, as the control does."""

    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
        self.effects = _RunEffects()
        self.actor = Actor(rs.Machine(), self.effects, "control")
        self.instruments = stress.FakeInstruments()
        self.workers: list = []
        self.events: list = []
        self.runners: list[Runner] = []

    def factory(self, name, command, cwd, **callbacks):
        script = stress.Script(finish_after=2)
        return stress.FakeWorkerProcess(
            name, command, cwd, script=script, registry=self.workers, **callbacks
        )

    def runner(self, **more) -> Runner:
        made = Runner(
            [helpers.PLUGINS],
            bench.parse(helpers.bench_data(self.tmp_path, limits=helpers.SLOW)),
            on_event=self.events.append,
            settings=RunSettings(
                env=helpers.ENV, hello_timeout=0.3, stop_grace=0.05, start_timeout=5.0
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
        return runner.start(stress.EXPERIMENT, PARAMS)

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
    rig = Rig(tmp_path)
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
        runner.start(stress.EXPERIMENT, PARAMS)
        assert runner.wait(WAIT).state is rs.RunState.DONE
        assert runner._actor.wait(rs.Cond.OVER, WAIT)
        assert runner._actor.snapshot().slot.releasing == ()
    finally:
        runner.close()
    assert runner._actor.threads() == []
