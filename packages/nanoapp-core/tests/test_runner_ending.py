"""One ending for every run, and what a caller is told of it.

The claim of the end is one step; a run stays the current run until its finishing thread has
ended; a start that fails after an instrument began carries how the instruments ended; no step
of the ending can keep the instruments from `safe`; a Stop during a slow start still stops the
experiment that starts after it; `close()` ends a start that is still checking.
"""

import importlib.util
import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import errors, runner as runner_module, table
from nanoapp_core.instruments import InstrumentLost
from nanoapp_core.actor import Actor
from nanoapp_core.runstate import BodyEnded, MadeSafe, RunState, WorkerUp
from nanoapp_core.runner import SaveTo
from nanoapp_core.errors import Refused
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk._protocol import RemoteError

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


early = load("test_runner_early_stop_for_ending", HERE / "test_runner_early_stop.py")
helpers = early.helpers
filemeter = helpers.filemeter
exp = helpers.exp
make = helpers.make
bench_data = helpers.bench_data
SLOW = helpers.SLOW
WAIT = helpers.WAIT
ZERO = early.ZERO
watch = early.watch
once = early.once
raise_ctrl_c = early.raise_ctrl_c
wait_for_voltage = early.wait_for_voltage
two = early.two
USER = early.USER
ONCE = [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
LONG = {"stop": 20, "step": 1}
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")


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
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    directory = tmp_path / "m"
    calls = watch(runner)

    def started(actor, event):  # the first Ctrl+C: the experiment is running
        wait_for_voltage(directory)
        raise KeyboardInterrupt

    early.patch_send(monkeypatch, WorkerUp, before=started)
    set_on_main(monkeypatch, attr)  # the second lands inside the claim
    runner.start(exp("sweep"), LONG, save=save_to(tmp_path))
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe and not result.not_safe
    assert filemeter.last(directory) == ZERO
    assert calls == ONCE
    early.assert_no_experiment(rig)
    assert table.open_run(result.folder).record["state"] == "aborted"


# 2. a run stays the current run until its finisher has ended


def a_start_that_fails_after_begin(monkeypatch, message="no answer to start"):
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
            raise runner_module.WorkerTimeout(message)  # ... and we never heard
        return real(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)


def test_a_run_stays_current_until_its_finisher_has_ended(make, tmp_path, monkeypatch):
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 0.3, raising=False)
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 0.3)
    rig = make(bench_data(tmp_path, limits=SLOW))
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
    rig = make(bench_data(tmp_path, limits=SLOW))
    if unsafe:

        def refuse(self, run, name):
            raise RemoteError("Broken", "the output cannot be set to zero")

        monkeypatch.setattr(runner_module.Runner, "_ask_safe", refuse)
    a_start_that_fails_after_begin(monkeypatch)
    with pytest.raises(Refused, match="no answer to start") as caught:
        rig.runner.start(exp("sweep"), LONG)
    result = caught.value.run_result
    assert result is not None and not caught.value.not_safe_unknown
    assert result.state is RunState.FAILED
    assert result.safe is (not unsafe)
    if unsafe:
        assert (
            len(result.not_safe) == 1 and "cannot be set to zero" in result.not_safe[0]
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

        early.patch_send(monkeypatch, name, before=before)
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
    "body_ended": (Actor, BodyEnded, RunState.FAILED),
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
    rig = make(bench_data(tmp_path, limits=SLOW))
    calls = watch(rig.runner)
    if step == "cancel_timer":  # a run that was stopped has a timer to cancel
        early.patch_send(
            monkeypatch, WorkerUp, after=early_stop_on_started(rig)
        )
    fired = raises_once_off_main(monkeypatch, cls, name)
    rig.runner.start(exp("sweep"), {"stop": 1, "step": 0.5}, save=save_to(tmp_path))
    # a state machine broken on purpose says no final state: do not wait for it
    result = rig.finish(final_event=step not in ("body_ended", "made_safe"))
    # the ending reached its last step: `finished` was set
    assert fired, "the injected error was never reached"
    assert calls == ONCE
    assert result.state in (state, RunState.ABORTED)
    assert result.safe and not result.not_safe
    assert "injected" in (result.error or "") or step in ("made_safe", "close_record")
    assert filemeter.last(tmp_path / "m") == ZERO
    early.assert_no_experiment(rig)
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


# 6. a Stop during a slow start still stops the experiment that starts after it


def test_a_stop_during_a_slow_environment_build_still_stops_the_experiment(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW), stop_grace=0.3)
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
    assert result.state is RunState.ABORTED and result.safe
    assert "did not stop within" in (result.error or "")
    early.assert_no_experiment(rig)


def test_a_crash_of_an_experiment_that_was_not_stopped_is_not_blamed_on_the_grace(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW), stop_grace=0.2)
    runner = rig.runner
    real_ensure = runner_module.environments.ensure

    def ensure(name, *args, **kwargs):
        run = runner._run
        if run is not None and run.bindings:
            assert runner.stop()
            threading.Event().wait(0.5)  # longer than the grace, no experiment yet
            assert not run.overdue  # nothing was ignored: there was nobody to ignore it
        return real_ensure(name, *args, **kwargs)

    monkeypatch.setattr(runner_module.environments, "ensure", ensure)
    runner.start(exp("sweep"), LONG)
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert "did not stop within" not in (result.error or "")


# 7. close() ends a start that is still checking


@pytest.mark.parametrize("phase", ["connect", "record"])
def test_close_during_a_start_ends_it_before_anything_begins(
    make, tmp_path, monkeypatch, phase
):
    rig = make(bench_data(tmp_path, limits=SLOW))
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
    with pytest.raises(errors.StoppedBeforeStart):
        runner.start(exp("sweep"), save=save_to(tmp_path))
    helper.join(WAIT)
    closer.join(WAIT)
    assert not closer.is_alive()
    assert calls == []
    assert rig.experiment_pids() == []


# endings that had no test


def two_long(make, tmp_path):
    rig = two(make, tmp_path)
    calls = watch(rig.runner)
    rig.runner.start(exp("sweep"), LONG)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    return rig, calls


ENDS = [
    ("m", "run.begin"),
    ("n", "run.begin"),
    ("m", "safe"),
    ("n", "safe"),
    ("m", "run.end"),
    ("n", "run.end"),
]


def test_close_during_a_run_ends_two_instruments_safe_exactly_once(make, tmp_path):
    rig, calls = two_long(make, tmp_path)
    rig.runner.close()
    result = rig.runner.wait(0.1)
    assert result.state is RunState.ABORTED and result.safe
    assert calls == ENDS
    assert filemeter.last(tmp_path / "m") == ZERO
    assert filemeter.last(tmp_path / "n") == ZERO


def test_two_stops_from_two_threads_stop_once(make, tmp_path):
    rig, calls = two_long(make, tmp_path)
    barrier = threading.Barrier(2)
    answers = []

    def stop():
        barrier.wait(WAIT)
        answers.append(rig.runner.stop())

    threads = [threading.Thread(target=stop) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    result = rig.finish()
    assert sorted(answers) == [False, True]
    assert result.state is RunState.ABORTED and result.safe
    assert calls == ENDS


def test_a_stop_racing_the_normal_end_still_ends_once_and_safe(make, tmp_path):
    rig = make(bench_data(tmp_path, limits=SLOW))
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
    assert result.state in (RunState.DONE, RunState.ABORTED) and result.safe
    assert calls == ONCE
    assert filemeter.last(tmp_path / "m") == ZERO
    assert table.open_run(result.folder).record["state"] == result.state.value


@linux_only
@pytest.mark.parametrize("when", ["before", "after"])
def test_a_driver_that_dies_around_its_begin_does_not_keep_the_run_from_ending(
    make, tmp_path, when
):
    rig = two(make, tmp_path)

    killed = []

    def kill_n(name, method):
        if (name, method) == ("n", "run.begin") and not killed:
            killed.append(1)
            (pid,) = [p for n, p in rig.pids if n == "n" and helpers.alive(p)]
            os.kill(pid, signal.SIGKILL)
            time.sleep(0.2)  # the driver is gone when the next request goes out

    calls = watch(
        rig.runner,
        before=kill_n if when == "before" else None,
        after=kill_n if when == "after" else None,
    )
    try:
        rig.runner.start(exp("sweep"), LONG)
        result = rig.finish()
    except Refused as error:
        result = error.run_result
    assert result.state is RunState.FAILED
    assert ("m", "run.end") in calls
    if when == "before":  # the experiment never started: nothing to make safe
        assert ("m", "safe") not in calls and ("n", "safe") not in calls
    else:  # it did, and its calls reached both instruments
        assert ("m", "safe") in calls
        assert ("n", "safe") in calls  # the lost one is started again and made safe
    assert result.safe and not result.not_safe
    assert filemeter.last(tmp_path / "m") in (None, ZERO)


def test_a_start_interrupted_again_and_again_says_its_state_is_unknown(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))

    def settle(self, *args):
        raise KeyboardInterrupt  # every try is interrupted

    monkeypatch.setattr(runner_module.Runner, "_settle", settle)
    monkeypatch.setattr(runner_module, "_SETTLE_TRIES", 3)
    monkeypatch.setattr(runner_module.Runner, "_connect_used", lambda self, used: 1 / 0)
    with pytest.raises(Refused, match="may NOT be at their safe state") as caught:
        rig.runner.start(exp("sweep"))
    assert caught.value.not_safe_unknown
    monkeypatch.undo()
    runner_module.Runner._start_over(rig.runner, None, None, False, {})
    assert rig.run(exp("sweep")).state is RunState.DONE
