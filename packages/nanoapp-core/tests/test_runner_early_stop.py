"""A Stop or a Ctrl+C that comes while start() is still running ends the run safely.

Every moment after the instruments' run began counts, including the ones before start() has
returned: the experiment may already be setting voltages. The run then ends "aborted", with the
outputs back at zero and the record closed as aborted. Before anything began, nothing is touched.
"""

import importlib.util
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import bench as bench_module, errors, runner as runner_module, table
from nanoapp_core.actor import Actor
from nanoapp_core.runstate import RunState, StopRequested, WorkerUp
from nanoapp_core.runner import SaveTo
from nanoapp_core.errors import Refused
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk.transport.protocol import RemoteError

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_runner_helpers_early_stop", HERE / "test_runner.py")
filemeter = helpers.filemeter
exp = helpers.exp
make = helpers.make  # the fixture: a Rig over real workers
bench_data = helpers.bench_data
SLOW = helpers.SLOW
WAIT = helpers.WAIT
USER = {"folder": "Giulio", "name": "Giulio"}


def wait_for_voltage(directory):
    """Wait until the experiment has put a voltage other than zero on the meter."""
    deadline = time.monotonic() + WAIT
    while not any(volts for _, volts in filemeter.voltages(directory)):
        assert time.monotonic() < deadline, "the experiment set no voltage"
        time.sleep(0.01)


LIFE = ("run.begin", "safe", "run.end")
ZERO = {"a": 0.0, "b": 0.0}


def watch(runner, before=None, after=None):
    """Record every (instrument, method) of an instrument's run's life; `before(name,
    method)` and `after(name, method)` may raise (a Ctrl+C, an error) around the real call."""
    calls = []
    real = runner._instruments.request

    def request(name, method, /, **params):
        if method in LIFE:
            calls.append((name, method))
        if before is not None:
            before(name, method)
        reply = real(name, method, **params)
        if after is not None:
            after(name, method)
        return reply

    runner._instruments.request = request
    return calls


def once(function):
    """Call `function` the first time only, and only on the main thread (where Ctrl+C lands)."""
    done = []

    def run(*args, **kwargs):
        if not done and threading.current_thread() is threading.main_thread():
            done.append(1)
            function()

    return run


def assert_no_experiment(rig):
    """The experiment's process is gone (the drivers' stay: the instruments stay connected)."""
    deadline = time.monotonic() + WAIT
    while any(helpers.alive(pid) for pid in rig.experiment_pids()):
        assert time.monotonic() < deadline, "the experiment's process still runs"
        time.sleep(0.02)


def raise_ctrl_c():
    raise KeyboardInterrupt


def patch_send(monkeypatch, kind, before=None, after=None):
    """Run `before` / `after` around the sending of an event of class `kind` to a runner's actor
    (the seam where the run's state machine was once patched)."""
    real = Actor.send

    def send(self, event):
        mine = isinstance(event, kind)
        if mine and before is not None:
            before(self, event)
        real(self, event)
        if mine and after is not None:
            after(self, event)

    monkeypatch.setattr(Actor, "send", send)


def site_id(site):
    return getattr(site[1], "__name__", site[1])


def interrupt_in(monkeypatch, cls, name):
    """A second Ctrl+C that lands inside `cls.name` the first time main calls it; a class as
    `name` is an event the actor is sent."""
    fire = once(raise_ctrl_c)
    if isinstance(name, type):
        patch_send(monkeypatch, name, before=lambda actor, event: fire())
        return
    real = getattr(cls, name, None)

    def wrapper(*args, **kwargs):
        fire()
        return real(*args, **kwargs)

    monkeypatch.setattr(cls, name, wrapper, raising=real is not None)


def interrupt(runner, how):
    """What reaches the runner at that moment: Stop from another thread, Ctrl+C, or both."""
    if how in ("stop", "both"):
        thread = threading.Thread(target=runner.stop)
        thread.start()
        thread.join(WAIT)
        assert not thread.is_alive()
    if how in ("ctrl_c", "both"):
        raise KeyboardInterrupt


@pytest.mark.parametrize("where", ["ensure", "started"])
@pytest.mark.parametrize("how", ["stop", "ctrl_c", "both"])
def test_a_stop_while_start_runs_ends_aborted_at_zero_volts(
    make, tmp_path, monkeypatch, where, how
):
    # "ensure": the instruments began, the experiment's process is not there yet.
    # "started": the experiment is running and setting voltages; start() has not returned.
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    directory = tmp_path / "m"
    calls = watch(runner)

    if where == "ensure":
        real_ensure = runner_module.environments.ensure

        def ensure(*args, **kwargs):
            run = runner._run  # the drivers' environments are made earlier, by connect
            if run is not None and run.bindings:
                interrupt(runner, how)
            return real_ensure(*args, **kwargs)

        monkeypatch.setattr(runner_module.environments, "ensure", ensure)
    else:

        def started(actor, event):
            wait_for_voltage(directory)
            interrupt(runner, how)

        patch_send(monkeypatch, WorkerUp, before=started)

    save = SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name="early"
    )
    runner.start(exp("sweep"), {"stop": 20, "step": 1}, save=save)
    result = rig.finish()

    assert result.state is RunState.ABORTED and result.safe
    assert not result.not_safe
    assert filemeter.last(directory) == {"a": 0.0, "b": 0.0}
    assert helpers.steps_within(filemeter.voltages(directory), SLOW["max_step"])
    assert rig.states()[-1] == "aborted"
    assert result.folder is not None
    stored = table.open_run(result.folder)
    assert stored.record["state"] == "aborted"
    assert not stored.interrupted_now
    # exactly one safe path: every call once, in order, and the experiment's process is gone
    # an experiment that never started has nothing to make safe: only its `run.end`
    unstarted = where == "ensure" and how != "stop"
    assert calls == [("m", "run.begin")] + ([] if unstarted else [("m", "safe")]) + [
        ("m", "run.end")
    ]
    assert result.error is None
    assert_no_experiment(rig)


def test_ctrl_c_before_anything_began_touches_nothing(make, tmp_path, monkeypatch):
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    calls = watch(runner)

    def connect(self, used):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(runner_module.Runner, "_connect_used", connect)
        with pytest.raises(KeyboardInterrupt):
            runner.start(exp("sweep"))
    assert filemeter.voltages(tmp_path / "m") == []
    assert [name for name, _ in rig.pids if name == "experiment"] == []
    assert runner.wait(0.1) is None
    assert calls == []  # not even a run.begin: the instruments were never asked
    assert runner._starting is False and runner._run is None
    result = rig.run(exp("sweep"))  # the runner is fine for the next run
    assert result.state is RunState.DONE
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]


# A second Ctrl+C: inside the safe path itself, and in the window after _begin returns.
# The first Ctrl+C lands once the experiment is running and has set a voltage.


def first_ctrl_c_when_running(monkeypatch, directory, runner):

    def started(actor, event):
        wait_for_voltage(directory)
        raise KeyboardInterrupt

    patch_send(monkeypatch, WorkerUp, before=started)


SECOND = [
    (WorkerProcess, "kill"),
    (Actor, StopRequested),
    (runner_module.Runner, "_claim"),
    (runner_module.Runner, "_launch"),
    (runner_module.Runner, "_start_over"),
    (runner_module.Runner, "_note_held"),
]


@pytest.mark.parametrize("site", SECOND, ids=site_id)
def test_a_second_ctrl_c_inside_the_safe_path_still_ends_safe(
    make, tmp_path, monkeypatch, site
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    directory = tmp_path / "m"
    calls = watch(runner)
    first_ctrl_c_when_running(monkeypatch, directory, runner)
    interrupt_in(monkeypatch, *site)
    save = SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name="two"
    )
    runner.start(
        exp("sweep"), {"stop": 20, "step": 1}, save=save
    )  # the run exists: no raise
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe and not result.not_safe
    assert filemeter.last(directory) == ZERO
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert table.open_run(result.folder).record["state"] == "aborted"
    assert runner._starting is False


@pytest.mark.parametrize(
    "site",
    [(Actor, StopRequested), (runner_module.Runner, "_start_over")],
    ids=site_id,
)
def test_a_ctrl_c_just_after_begin_returns_ends_safe_and_a_second_is_held(
    make, tmp_path, monkeypatch, site
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    directory = tmp_path / "m"
    calls = watch(runner)
    real_begin = runner_module.Runner._begin

    def begin(self, *args):
        real_begin(self, *args)  # the experiment is running, the run is returned ...
        wait_for_voltage(directory)
        raise KeyboardInterrupt  # ... and Ctrl+C lands before start() takes it

    monkeypatch.setattr(runner_module.Runner, "_begin", begin)
    interrupt_in(monkeypatch, *site)
    runner.start(exp("sweep"), {"stop": 20, "step": 1})
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert filemeter.last(directory) == ZERO
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert runner._starting is False


# Two instruments: the interrupt or the failure lands after the first began and before the
# second. Only the one that began is made safe; the other is not touched.

TWO = {"gate": "m:a", "drain": "n:a", "inst": "m"}


def two(make, tmp_path):
    data = helpers.bench_data(
        tmp_path,
        limits=SLOW,
        roles=TWO,
        extra={
            "n": {
                "plugin": "file-source-meter",
                "address": str(tmp_path / "n"),
                "connect_timeout": 5,
                "check_every": 0,
                "limits": SLOW,
            }
        },
    )
    return make(data)


def fail_limits_of_n(monkeypatch, tmp_path, runner, error):
    """Building the second instrument's bindings fails: after m began, before n's begin."""
    real = bench_module.Instrument.limits_for
    where = str(tmp_path / "n")

    def limits_for(self, channel):
        run = runner._run
        if self.address == where and run is not None and run.begun:
            raise error
        return real(self, channel)

    monkeypatch.setattr(bench_module.Instrument, "limits_for", limits_for)


def test_a_ctrl_c_between_two_begins_makes_only_the_first_safe(
    make, tmp_path, monkeypatch
):
    rig = two(make, tmp_path)
    calls = watch(rig.runner)
    fail_limits_of_n(monkeypatch, tmp_path, rig.runner, KeyboardInterrupt())
    rig.runner.start(exp("sweep"))  # the run exists (m began): Ctrl+C is Stop
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert not result.not_safe
    assert calls == [("m", "run.begin"), ("m", "run.end")]  # never started: no `safe`
    assert filemeter.voltages(tmp_path / "n") == []
    assert rig.runner._starting is False


def test_a_failure_between_two_begins_makes_only_the_first_safe_and_is_refused(
    make, tmp_path, monkeypatch
):
    rig = two(make, tmp_path)
    calls = watch(rig.runner)
    fail_limits_of_n(
        monkeypatch, tmp_path, rig.runner, Refused("n has no limits today")
    )
    with pytest.raises(Refused, match="n has no limits today"):
        rig.runner.start(exp("sweep"))
    assert calls == [("m", "run.begin"), ("m", "run.end")]  # never started: no `safe`
    assert rig.runner.wait(0.1) is None  # no run is left behind
    rig.wait_final()
    assert rig.states() == ["starting", "making safe", "failed"]
    monkeypatch.undo()
    result = rig.run(exp("sweep"))  # a later start works
    assert result.state is RunState.DONE


def test_a_refusal_by_the_second_instrument_is_not_a_failure_to_be_safe(make, tmp_path):
    rig = two(make, tmp_path)

    def refuse(name, method):
        if (name, method) == ("n", "run.begin"):
            raise RemoteError("Refused", "not today")

    calls = watch(rig.runner, before=refuse)
    with pytest.raises(Refused, match="Instrument n refused the run"):
        rig.runner.start(exp("sweep"))
    assert calls == [
        ("m", "run.begin"),
        ("n", "run.begin"),  # asked, and it said no: it never began
        ("m", "run.end"),  # the experiment never started: no `safe`
    ]
    rig.wait_final()
    assert rig.states()[-1] == "failed"


@pytest.mark.parametrize("when", ["before", "after"])
def test_a_ctrl_c_during_the_second_begin_ends_both_runs_without_safe_or_blame(
    make, tmp_path, when
):
    # "before": the request never left, so n has no run: its StaleRun is no failure.
    # "after": n began and its answer was lost to the Ctrl+C: its run ends like the other's.
    # The experiment never started, so neither is asked to be safe.
    rig = two(make, tmp_path)
    fire = once(raise_ctrl_c)

    def hit(name, method):
        if (name, method) == ("n", "run.begin"):
            fire()

    calls = watch(
        rig.runner,
        before=hit if when == "before" else None,
        after=hit if when == "after" else None,
    )
    rig.runner.start(exp("sweep"))
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe and not result.not_safe
    assert calls == [
        ("m", "run.begin"),
        ("n", "run.begin"),
        ("m", "run.end"),
        ("n", "run.end"),
    ]


# Failures other than Ctrl+C once the experiment is running end through the same safe path.


def test_an_error_in_the_runner_after_the_experiment_started_ends_safe(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    directory = tmp_path / "m"
    calls = watch(runner)

    def started(actor, event):
        wait_for_voltage(directory)  # the experiment is setting voltages
        raise RuntimeError("the runner broke")

    patch_send(monkeypatch, WorkerUp, before=started)
    save = SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name="err"
    )
    with pytest.raises(RuntimeError, match="the runner broke"):
        runner.start(exp("sweep"), {"stop": 20, "step": 1}, save=save)
    assert filemeter.last(directory) == ZERO
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert_no_experiment(rig)
    stored = table.open_run(runner.run_folder())
    assert stored.record["state"] == "failed"
    assert "the runner broke" in stored.record["error"]
    assert stored.record["source"]["bench"]["safe"] is True
    assert runner.wait(0.1) is None and runner._starting is False
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE  # a later start works


def test_a_start_that_times_out_ends_safe_not_with_run_end_alone(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    calls = watch(rig.runner)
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
            raise runner_module.WorkerTimeout(
                "no answer to start"
            )  # ... we never heard
        return real(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)
    with pytest.raises(Refused, match="no answer to start"):
        rig.runner.start(exp("sweep"), {"stop": 20, "step": 1})
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert filemeter.last(tmp_path / "m") in (ZERO, None)
    assert_no_experiment(rig)
    rig.wait_final()
    assert rig.states()[-1] == "failed"


def test_a_worker_that_dies_during_start_ends_without_safe(make, tmp_path, monkeypatch):
    rig = make(bench_data(tmp_path, limits=SLOW))
    calls = watch(rig.runner)
    real = WorkerProcess.check_declared

    def check_declared(self, *args, **kwargs):
        if self.name == "experiment":
            self.kill()  # the experiment's process dies before it is started
        return real(self, *args, **kwargs)

    monkeypatch.setattr(WorkerProcess, "check_declared", check_declared)
    with pytest.raises(Refused):
        rig.runner.start(exp("sweep"))
    assert calls == [("m", "run.begin"), ("m", "run.end")]  # never started: no `safe`
    rig.wait_final()
    assert rig.states()[-1] == "failed"
    assert rig.runner.wait(0.1) is None and rig.runner._starting is False
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE


# A Stop that comes while start() is still checking or connecting is not dropped.


@pytest.mark.parametrize("phase", ["connect", "record"])
def test_a_stop_during_the_checks_ends_the_start_before_anything_is_touched(
    make, tmp_path, monkeypatch, phase
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    calls = watch(runner)
    inside, answer = threading.Event(), []
    release = threading.Event()
    name = "_connect_used" if phase == "connect" else "_record_instruments"
    real = getattr(runner_module.Runner, name)

    def slow(self, *args):
        inside.set()  # the start is in its checks: no run exists yet
        assert release.wait(WAIT)
        return real(self, *args)

    monkeypatch.setattr(runner_module.Runner, name, slow)

    def stopper():
        assert inside.wait(WAIT)
        answer.append(runner.stop())
        release.set()

    thread = threading.Thread(target=stopper)
    thread.start()
    save = SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name="e"
    )
    with pytest.raises(errors.StoppedBeforeStart, match="before the run started"):
        runner.start(exp("sweep"), save=save)
    thread.join(WAIT)
    assert answer == [True]
    assert calls == []  # no instrument was asked to begin
    assert [pid for pid_name, pid in rig.pids if pid_name == "experiment"] == []
    assert runner._starting is False and runner._run is None
    assert runner.stop() is False  # and a Stop with nothing to stop says so
    assert table.open_run(runner.run_folder()).record["state"] == "aborted"
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE  # the flag does not outlive it


def test_the_finisher_starts_once_when_stop_and_ctrl_c_launch_it_together():
    """Two launches at once (Stop from a thread, Ctrl+C in main) start the finisher once."""
    from nanoapp_core.runner import Runner, _Run

    ran = []
    gate = threading.Barrier(8)
    run = _Run("r", {}, [])
    run.finisher = threading.Thread(target=lambda: ran.append(1), daemon=True)
    errors = []

    def launch():
        gate.wait()
        try:
            Runner._launch(None, run)  # `self` is not used
        except Exception as error:  # noqa: BLE001 - the test reports any
            errors.append(error)

    threads = [threading.Thread(target=launch) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    run.finisher.join(WAIT)
    assert errors == [] and ran == [1]
