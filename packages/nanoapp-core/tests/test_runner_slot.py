"""The runner's slot lives on the actor: a Ctrl+C right after the actor accepted a start gives
the slot back, and callbacks on the actor's own lanes can stop, pause and resume without
waiting on the actor (which would deadlock) but cannot ask it.
"""

import importlib.util
import threading
from pathlib import Path

import pytest
from nanoapp_core import actor as actor_module
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import Refused
from nanoapp_core.runstate import Phase, RunState, StopRequested

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_runner_helpers_slot", HERE / "test_runner.py")
make = helpers.make  # fixture: Rig over real workers
bench_data = helpers.bench_data
exp = helpers.exp
SLOW = helpers.SLOW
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
    assert result.state is RunState.ABORTED and result.safe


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
