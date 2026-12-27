"""One ending for every run, and what a caller is told of it.

The claim of the end is one step; a run stays the current run until its finishing thread has
ended; a start that fails after an instrument began carries how the instruments ended; no step
of the ending can keep the instruments from `safe`; a Stop during a slow start still stops the
experiment that starts after it; `close()` ends a start that is still checking.
"""

import json
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from nanoapp_core import runner as runner_module, table
from nanoapp_core.instruments import InstrumentLost, State
from nanoapp_core.actor import Actor
from nanoapp_core.runstate import MadeSafe, RunState, WorkerUp
from nanoapp_core.runner import SaveTo
from nanoapp_core.errors import Refused, StoppedBeforeStart
from nanoapp_core.worker import WorkerProcess
from nanoapp_core.problems import sentence
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import RemoteError

from core_support import filemeter
from core_support.crashes import ZERO
from core_support.early_stop import (
    assert_no_experiment,
    patch_send,
    two,
    wait_for_voltage,
    watch,
)
from core_support.runner import SLOW, WAIT, instruments_data, exp
from core_support.saving import USER

ONCE = [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
LONG = {"stop": 20, "step": 1}
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")

NO_ANSWER = Problem(
    "call-timeout", {"name": "experiment", "method": "start", "seconds": 30}
)


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    """A broken ending must fail a test in seconds, not hold it for a minute."""
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)


def save_to(tmp_path, name="e"):
    return SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name=name
    )


def set_on_main(monkeypatch, attr):
    """A Ctrl+C lands, on the main thread, on the first real assignment to `_Run.<attr>`."""
    fired = []
    slot = f"_{attr}_slot"

    def get(self):
        return self.__dict__.get(slot)

    def put(self, value):
        if (
            value
            and not fired
            and threading.current_thread() is threading.main_thread()
        ):
            fired.append(1)
            raise KeyboardInterrupt
        self.__dict__[slot] = value

    monkeypatch.setattr(runner_module._Run, attr, property(get, put), raising=False)


# 1. the claim is one step


@pytest.mark.parametrize("attr", ["finisher", "abandon", "ending"])
def test_a_ctrl_c_inside_the_claim_cannot_leave_a_run_without_a_finisher(
    make, tmp_path, monkeypatch, attr
):
    rig = make(instruments_data(tmp_path, limits=SLOW))
    runner = rig.runner
    directory = tmp_path / "m"
    calls = watch(runner)

    def started(actor, event):  # the first Ctrl+C: the experiment is running
        wait_for_voltage(directory)
        raise KeyboardInterrupt

    patch_send(monkeypatch, WorkerUp, before=started)
    set_on_main(monkeypatch, attr)  # the second lands inside the claim
    runner.start(exp("sweep"), LONG, save=save_to(tmp_path))
    result = rig.finish()
    assert result.state is RunState.STOPPED and result.safe and not result.not_safe
    assert filemeter.last(directory) == ZERO
    assert calls == ONCE
    assert_no_experiment(rig)
    assert table.open_run(result.folder).record["state"] == "stopped"


# 2. a run stays the current run until its finisher has ended


def a_start_that_fails_after_begin(monkeypatch, problem=NO_ANSWER):
    real = WorkerProcess.request

    def request(self, method, /, **params):
        if method == "start":
            real(self, method, **params)  # the experiment did start ...
            # ... and moved the gate before the answer was lost
            self._on_request(
                "kind.call",
                {
                    "run": params["run"],
                    "name": "gate",
                    "method": "set_voltage",
                    "args": [0.0],
                },
            )
            raise runner_module.WorkerTimeout(problem)  # ... and we never heard
        return real(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)


def test_a_run_stays_current_until_its_finisher_has_ended(make, tmp_path, monkeypatch):
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 0.3, raising=False)
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 0.3)
    rig = make(instruments_data(tmp_path, limits=SLOW))
    runner = rig.runner
    inside, release = threading.Event(), threading.Event()
    real = runner_module.Runner._ask_safe

    def slow(self, run, name):
        inside.set()
        assert release.wait(WAIT)  # the driver keeps the finisher in `safe`
        return real(self, run, name)

    monkeypatch.setattr(runner_module.Runner, "_ask_safe", slow)
    a_start_that_fails_after_begin(monkeypatch)
    try:
        with pytest.raises(Refused) as caught:
            runner.start(exp("sweep"), LONG)
        assert inside.is_set()
        assert caught.value.not_safe_unknown and caught.value.run_result is None
        assert "NOT be safe" in str(caught.value)
        assert runner._run is not None and not runner._run.finished.is_set()
        with pytest.raises(Refused, match="still being brought to its safe state"):
            runner.start(exp("sweep"))
        assert runner.wait(0.05) is None
    finally:
        release.set()
    assert runner._run.finished.wait(WAIT)
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE  # and then a start works


# 3. a failed start tells the truth


@pytest.mark.parametrize("unsafe", [False, True])
def test_a_start_that_fails_after_begin_carries_how_the_instruments_ended(
    make, tmp_path, monkeypatch, unsafe
):
    rig = make(instruments_data(tmp_path, limits=SLOW))
    if unsafe:

        def refuse(self, run, name):
            raise RemoteError("Broken", "the output cannot be set to zero")

        monkeypatch.setattr(runner_module.Runner, "_ask_safe", refuse)
    a_start_that_fails_after_begin(monkeypatch)
    with pytest.raises(Refused, match="did not answer “start”") as caught:
        rig.runner.start(exp("sweep"), LONG)
    result = caught.value.run_result
    assert result is not None and not caught.value.not_safe_unknown
    assert result.state is RunState.FAILED
    assert result.safe is (not unsafe)
    if unsafe:
        assert len(result.not_safe) == 1 and "cannot be set to zero" in sentence(
            result.not_safe[0]
        )
    else:
        assert result.not_safe == ()


# 4. no step of the ending can derail it


def raises_once_off_main(monkeypatch, cls, name, error=RuntimeError("injected")):
    """`name` is a method of `cls`, or (a class) an event the actor is sent."""
    fired = []
    if isinstance(name, type):

        def before(actor, event):
            if not fired and threading.current_thread() is not threading.main_thread():
                fired.append(1)
                raise error

        patch_send(monkeypatch, name, before=before)
        return fired
    real = getattr(cls, name)

    def wrapper(*args, **kwargs):
        if not fired and threading.current_thread() is not threading.main_thread():
            fired.append(1)
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(cls, name, wrapper)
    return fired


STEPS = {
    "save_problem": (runner_module.Runner, "_save_problem", RunState.DONE),
    "made_safe": (Actor, MadeSafe, RunState.FAILED),
    "release": (runner_module.Runner, "_release", RunState.DONE),
    "close_record": (runner_module.Runner, "_close_record", RunState.DONE),
    "worker_stop": (WorkerProcess, "stop", RunState.DONE),
    "cancel_timer": (runner_module.threading.Timer, "cancel", RunState.DONE),
}


@pytest.mark.parametrize("step", STEPS)
def test_an_error_in_any_step_of_the_ending_does_not_skip_safe_or_the_close(
    make, tmp_path, monkeypatch, step
):
    cls, name, state = STEPS[step]
    rig = make(instruments_data(tmp_path, limits=SLOW))
    calls = watch(rig.runner)
    if step == "cancel_timer":  # a run that was stopped has a timer to cancel
        patch_send(monkeypatch, WorkerUp, after=early_stop_on_started(rig))
    fired = raises_once_off_main(monkeypatch, cls, name)
    rig.runner.start(exp("sweep"), {"stop": 1, "step": 0.5}, save=save_to(tmp_path))
    # a state machine broken on purpose says no final state: do not wait for it
    result = rig.finish(final_event=step != "made_safe")
    # the ending reached its last step: `finished` was set
    assert fired, "the injected error was never reached"
    assert calls == ONCE
    assert result.state in (state, RunState.STOPPED)
    assert result.safe and not result.not_safe
    assert "injected" in (result.error or "") or step in ("made_safe", "close_record")
    assert filemeter.last(tmp_path / "m") == ZERO
    assert_no_experiment(rig)
    assert rig.runner._instruments.status("m").state.value == "connected"
    rig.runner.close()


def early_stop_on_started(rig):

    def started(actor, event):  # after the run is told the worker is up
        threading.Thread(target=rig.runner.stop).start()

    return started


def test_one_instrument_that_cannot_be_asked_does_not_keep_the_others_from_safe(
    make, tmp_path, monkeypatch
):
    rig = two(make, tmp_path)
    calls = watch(rig.runner)
    real = runner_module.Runner._ask_safe

    def ask(self, run, name):
        if name == "m":
            raise InstrumentLost("m", "gone")
        return real(self, run, name)

    def broken_note(self, run, name, exc):
        raise RuntimeError("the note broke")

    monkeypatch.setattr(runner_module.Runner, "_ask_safe", ask)
    monkeypatch.setattr(runner_module.Runner, "_note_lost", broken_note)
    result = rig.run(exp("sweep"), {"stop": 1, "step": 0.5})
    assert ("n", "safe") in calls and ("n", "run.end") in calls
    assert result.state is RunState.FAILED and result.safe is False
    assert len(result.not_safe) == 1 and result.not_safe[0].startswith("m: ")
    assert filemeter.last(tmp_path / "n") == ZERO


def test_an_experiment_that_swallows_a_lost_instrument_is_stopped(make, tmp_path):
    rig = make()
    rig.runner.start(exp("swallows"))
    rig.wait_event("points")
    flags = {"exit": ["set_voltage"], "only_on_connect": 1}  # its driver dies
    (tmp_path / "m" / "flags.json").write_text(json.dumps(flags), encoding="utf-8")
    result = rig.finish()  # by itself: nobody presses Stop
    assert result.state is RunState.FAILED and result.safe
    assert filemeter.last(tmp_path / "m") == ZERO


# 6. a Stop during a slow start still stops the experiment that starts after it


def test_a_crash_of_an_experiment_that_was_not_stopped_is_not_blamed_on_the_grace(
    make, tmp_path, monkeypatch
):
    rig = make(instruments_data(tmp_path, limits=SLOW), stop_grace=0.2)
    runner = rig.runner
    real_ensure = runner_module.environments.ensure

    def ensure(name, *args, **kwargs):
        run = runner._run
        if run is not None and run.bindings:
            assert runner.stop()
            threading.Event().wait(0.5)  # longer than the grace, no experiment yet
            status = run.status()
            assert (
                status is None or not status.overdue
            )  # nothing was ignored: there was nobody to ignore it
        return real_ensure(name, *args, **kwargs)

    monkeypatch.setattr(runner_module.environments, "ensure", ensure)
    runner.start(exp("sweep"), LONG)
    result = rig.finish()
    assert result.state is RunState.STOPPED and result.safe
    assert "did not stop within" not in (result.error or "")


# 7. close() ends a start that is still checking


# endings that had no test


def test_a_stop_racing_the_normal_end_still_ends_once_and_safe(make, tmp_path):
    rig = make(instruments_data(tmp_path, limits=SLOW))
    calls = watch(rig.runner)
    done = threading.Event()

    def spam():
        rig.wait_event(
            "run", state="running"
        )  # a Stop before that ends the start itself
        while not done.is_set():
            rig.runner.stop()

    thread = threading.Thread(target=spam)
    thread.start()
    try:
        rig.runner.start(exp("sweep"), {"stop": 2, "step": 0.5}, save=save_to(tmp_path))
        result = rig.finish()
    finally:
        done.set()
        thread.join(WAIT)
    assert result.state in (RunState.DONE, RunState.STOPPED) and result.safe
    assert calls == ONCE
    assert filemeter.last(tmp_path / "m") == ZERO
    assert table.open_run(result.folder).record["state"] == result.state.value


def test_a_start_interrupted_again_and_again_says_its_state_is_unknown(
    make, tmp_path, monkeypatch
):
    rig = make(instruments_data(tmp_path, limits=SLOW))

    def settle(self, *args):
        raise KeyboardInterrupt  # every try is interrupted

    monkeypatch.setattr(runner_module.Runner, "_settle", settle)
    monkeypatch.setattr(runner_module, "_SETTLE_TRIES", 3)
    monkeypatch.setattr(runner_module.Runner, "_connect_used", lambda self, used: 1 / 0)
    with pytest.raises(Refused, match="may NOT be at their safe state") as caught:
        rig.runner.start(exp("sweep"))
    assert caught.value.not_safe_unknown
    monkeypatch.undo()
    runner_module.Runner._start_over(rig.runner, False, {})
    assert rig.run(exp("sweep")).state is RunState.DONE


def test_a_stop_during_a_slow_environment_build_still_stops_the_experiment(
    make, tmp_path, monkeypatch
):
    rig = make(instruments_data(tmp_path, limits=SLOW), stop_grace=0.3)
    runner = rig.runner
    real_ensure = runner_module.environments.ensure

    def ensure(name, *args, **kwargs):
        run = runner._run
        if run is not None and run.bindings:
            assert runner.stop()  # the run exists, the experiment does not
            deadline = time.monotonic() + 1.0  # longer than the grace
            threading.Event().wait(1.0)
            assert time.monotonic() >= deadline - 0.05
        return real_ensure(name, *args, **kwargs)

    monkeypatch.setattr(runner_module.environments, "ensure", ensure)
    # the experiment never hears the Stop: only the grace timer can end it
    monkeypatch.setattr(runner_module.Runner, "_signal", lambda self, run, method: None)
    runner.start(exp("ignores_stop"))
    result = rig.finish()
    assert result.state is RunState.STOPPED and result.safe
    assert result.error.code == "worker-overdue"
    assert_no_experiment(rig)


@pytest.mark.parametrize("phase", ["connect", "record"])
def test_close_during_a_start_ends_it_before_anything_begins(
    make, tmp_path, monkeypatch, phase
):
    rig = make(instruments_data(tmp_path, limits=SLOW))
    runner = rig.runner
    calls = watch(runner)
    inside, release = threading.Event(), threading.Event()
    name = "_connect_used" if phase == "connect" else "_record_instruments"
    real = getattr(runner_module.Runner, name)

    def slow(self, *args):
        inside.set()
        assert release.wait(WAIT)
        return real(self, *args)

    monkeypatch.setattr(runner_module.Runner, name, slow)
    closer = threading.Thread(target=runner.close)

    def close_when_inside():
        assert inside.wait(WAIT)
        closer.start()
        deadline = time.monotonic() + WAIT
        while not runner._stop_early:  # `close` has said it
            assert time.monotonic() < deadline
            time.sleep(0.005)
        release.set()

    helper = threading.Thread(target=close_when_inside)
    helper.start()
    with pytest.raises(StoppedBeforeStart):
        runner.start(exp("sweep"), save=save_to(tmp_path))
    helper.join(WAIT)
    closer.join(WAIT)
    assert not closer.is_alive()
    assert calls == []
    assert rig.experiment_pids() == []


def test_instruments_that_answer_are_made_safe_before_a_silent_one():
    """`safe` on a silent one takes its time-outs: the others' outputs must not wait."""
    states = {"gone": State.NOT_RESPONDING, "lost": State.CONNECTED}
    asked = []
    runner = object.__new__(runner_module.Runner)
    runner._instruments = SimpleNamespace(
        status=lambda name: SimpleNamespace(state=states.get(name, State.CONNECTED))
    )
    runner._safe_one = lambda run, name: asked.append(name) or []
    run = SimpleNamespace(
        safe_targets=lambda: ["lost", "one", "gone", "two"], lost_names={"lost": None}
    )
    assert runner._make_safe(run) == ()
    assert asked == ["one", "two", "lost", "gone"]
