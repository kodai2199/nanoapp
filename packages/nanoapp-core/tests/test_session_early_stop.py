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

from nanoapp_core import bench as bench_module, session as session_module, table
from nanoapp_core.runstate import RunMachine, RunState
from nanoapp_core.session import Refused, SaveTo
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk._protocol import RemoteError

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_session_helpers_early_stop", HERE / "test_session.py")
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


def watch(session, before=None, after=None):
    """Record every (instrument, method) of an instrument's run's life; `before(name,
    method)` and `after(name, method)` may raise (a Ctrl+C, an error) around the real call."""
    calls = []
    real = session._instruments.request

    def request(name, method, /, **params):
        if method in LIFE:
            calls.append((name, method))
        if before is not None:
            before(name, method)
        reply = real(name, method, **params)
        if after is not None:
            after(name, method)
        return reply

    session._instruments.request = request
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


def interrupt_in(monkeypatch, cls, name):
    """A second Ctrl+C that lands inside `cls.name` the first time main calls it."""
    real = getattr(cls, name, None)
    fire = once(raise_ctrl_c)

    def wrapper(*args, **kwargs):
        fire()
        return real(*args, **kwargs)

    monkeypatch.setattr(cls, name, wrapper, raising=real is not None)


def interrupt(session, how):
    """What reaches the session at that moment: Stop from another thread, Ctrl+C, or both."""
    if how in ("stop", "both"):
        thread = threading.Thread(target=session.stop)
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
    session = rig.session
    directory = tmp_path / "m"
    calls = watch(session)

    if where == "ensure":
        real_ensure = session_module.environments.ensure

        def ensure(*args, **kwargs):
            run = session._run  # the drivers' environments are made earlier, by connect
            if run is not None and run.bindings:
                interrupt(session, how)
            return real_ensure(*args, **kwargs)

        monkeypatch.setattr(session_module.environments, "ensure", ensure)
    else:
        real_started = RunMachine.started

        def started(machine):
            wait_for_voltage(directory)
            interrupt(session, how)
            return real_started(machine)

        monkeypatch.setattr(RunMachine, "started", started)

    save = SaveTo(
        tmp_path / "data" / "Group", user=USER, group_name="Group", name="early"
    )
    session.start(exp("sweep"), {"stop": 20, "step": 1}, save=save)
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
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert result.error is None
    assert_no_experiment(rig)


def test_ctrl_c_before_anything_began_touches_nothing(make, tmp_path, monkeypatch):
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session
    calls = watch(session)

    def connect(self, used):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(session_module.Session, "_connect_used", connect)
        with pytest.raises(KeyboardInterrupt):
            session.start(exp("sweep"))
    assert filemeter.voltages(tmp_path / "m") == []
    assert [name for name, _ in rig.pids if name == "experiment"] == []
    assert session.wait(0.1) is None
    assert calls == []  # not even a run.begin: the instruments were never asked
    assert session._starting is False and session._run is None
    result = rig.run(exp("sweep"))  # the session is fine for the next run
    assert result.state is RunState.DONE
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]


# A second Ctrl+C: inside the safe path itself, and in the window after _begin returns.
# The first Ctrl+C lands once the experiment is running and has set a voltage.


def first_ctrl_c_when_running(monkeypatch, directory, session):
    real_started = RunMachine.started

    def started(machine):
        wait_for_voltage(directory)
        raise KeyboardInterrupt

    monkeypatch.setattr(RunMachine, "started", started)
    return real_started


SECOND = [
    (WorkerProcess, "kill"),
    (RunMachine, "stop"),
    (session_module.Session, "_claim"),
    (session_module.Session, "_launch"),
    (session_module.Session, "_start_over"),
    (session_module.Session, "_note_held"),
]


@pytest.mark.parametrize("site", SECOND, ids=lambda site: site[1])
def test_a_second_ctrl_c_inside_the_safe_path_still_ends_safe(
    make, tmp_path, monkeypatch, site
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session
    directory = tmp_path / "m"
    calls = watch(session)
    first_ctrl_c_when_running(monkeypatch, directory, session)
    interrupt_in(monkeypatch, *site)
    save = SaveTo(
        tmp_path / "data" / "Group", user=USER, group_name="Group", name="two"
    )
    session.start(
        exp("sweep"), {"stop": 20, "step": 1}, save=save
    )  # the run exists: no raise
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe and not result.not_safe
    assert filemeter.last(directory) == ZERO
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert table.open_run(result.folder).record["state"] == "aborted"
    assert session._starting is False


@pytest.mark.parametrize(
    "site",
    [(RunMachine, "stop"), (session_module.Session, "_start_over")],
    ids=lambda s: s[1],
)
def test_a_ctrl_c_just_after_begin_returns_ends_safe_and_a_second_is_held(
    make, tmp_path, monkeypatch, site
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session
    directory = tmp_path / "m"
    calls = watch(session)
    real_begin = session_module.Session._begin

    def begin(self, *args):
        real_begin(self, *args)  # the experiment is running, the run is returned ...
        wait_for_voltage(directory)
        raise KeyboardInterrupt  # ... and Ctrl+C lands before start() takes it

    monkeypatch.setattr(session_module.Session, "_begin", begin)
    interrupt_in(monkeypatch, *site)
    session.start(exp("sweep"), {"stop": 20, "step": 1})
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert filemeter.last(directory) == ZERO
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert session._starting is False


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
                "driver": "file-source-meter",
                "address": str(tmp_path / "n"),
                "connect_timeout": 5,
                "check_every": 0,
                "limits": SLOW,
            }
        },
    )
    return make(data)


def fail_limits_of_n(monkeypatch, tmp_path, session, error):
    """Building the second instrument's bindings fails: after m began, before n's begin."""
    real = bench_module.Instrument.limits_for
    where = str(tmp_path / "n")

    def limits_for(self, channel):
        run = session._run
        if self.address == where and run is not None and run.begun:
            raise error
        return real(self, channel)

    monkeypatch.setattr(bench_module.Instrument, "limits_for", limits_for)


def test_a_ctrl_c_between_two_begins_makes_only_the_first_safe(
    make, tmp_path, monkeypatch
):
    rig = two(make, tmp_path)
    calls = watch(rig.session)
    fail_limits_of_n(monkeypatch, tmp_path, rig.session, KeyboardInterrupt())
    rig.session.start(exp("sweep"))  # the run exists (m began): Ctrl+C is Stop
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert not result.not_safe
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert filemeter.voltages(tmp_path / "n") == []
    assert rig.session._starting is False


def test_a_failure_between_two_begins_makes_only_the_first_safe_and_is_refused(
    make, tmp_path, monkeypatch
):
    rig = two(make, tmp_path)
    calls = watch(rig.session)
    fail_limits_of_n(
        monkeypatch, tmp_path, rig.session, Refused("n has no limits today")
    )
    with pytest.raises(Refused, match="n has no limits today"):
        rig.session.start(exp("sweep"))
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert rig.session.wait(0.1) is None  # no run is left behind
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

    calls = watch(rig.session, before=refuse)
    with pytest.raises(Refused, match="Instrument n refused the run"):
        rig.session.start(exp("sweep"))
    assert calls == [
        ("m", "run.begin"),
        ("n", "run.begin"),  # asked, and it said no: it never began
        ("m", "safe"),
        ("m", "run.end"),
    ]
    rig.wait_final()
    assert rig.states()[-1] == "failed"


@pytest.mark.parametrize("when", ["before", "after"])
def test_a_ctrl_c_during_the_second_begin_asks_it_to_be_safe_without_blame(
    make, tmp_path, when
):
    # "before": the request never left, so n has no run: its StaleRun is no failure.
    # "after": n began and its answer was lost to the Ctrl+C: n is made safe like any other.
    rig = two(make, tmp_path)
    fire = once(raise_ctrl_c)

    def hit(name, method):
        if (name, method) == ("n", "run.begin"):
            fire()

    calls = watch(
        rig.session,
        before=hit if when == "before" else None,
        after=hit if when == "after" else None,
    )
    rig.session.start(exp("sweep"))
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe and not result.not_safe
    assert calls == [
        ("m", "run.begin"),
        ("n", "run.begin"),
        ("m", "safe"),
        ("n", "safe"),
        ("m", "run.end"),
        ("n", "run.end"),
    ]


# Failures other than Ctrl+C once the experiment is running end through the same safe path.


def test_an_error_in_the_session_after_the_experiment_started_ends_safe(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session
    directory = tmp_path / "m"
    calls = watch(session)

    def started(machine):
        wait_for_voltage(directory)  # the experiment is setting voltages
        raise RuntimeError("the session broke")

    monkeypatch.setattr(RunMachine, "started", started)
    save = SaveTo(
        tmp_path / "data" / "Group", user=USER, group_name="Group", name="err"
    )
    with pytest.raises(RuntimeError, match="the session broke"):
        session.start(exp("sweep"), {"stop": 20, "step": 1}, save=save)
    assert filemeter.last(directory) == ZERO
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert_no_experiment(rig)
    stored = table.open_run(session.run_folder())
    assert stored.record["state"] == "failed"
    assert "the session broke" in stored.record["error"]
    assert stored.record["safe"] is True
    assert session.wait(0.1) is None and session._starting is False
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE  # a later start works


def test_a_start_that_times_out_ends_safe_not_with_run_end_alone(
    make, tmp_path, monkeypatch
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    calls = watch(rig.session)
    real = WorkerProcess.request

    def request(self, method, /, **params):
        if method == "start":
            real(self, method, **params)  # the experiment did start ...
            raise session_module.WorkerTimeout(
                "no answer to start"
            )  # ... we never heard
        return real(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)
    with pytest.raises(Refused, match="no answer to start"):
        rig.session.start(exp("sweep"), {"stop": 20, "step": 1})
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    assert filemeter.last(tmp_path / "m") in (ZERO, None)
    assert_no_experiment(rig)
    rig.wait_final()
    assert rig.states()[-1] == "failed"


def test_a_worker_that_dies_during_start_ends_safe(make, tmp_path, monkeypatch):
    rig = make(bench_data(tmp_path, limits=SLOW))
    calls = watch(rig.session)
    real = WorkerProcess.check_declared

    def check_declared(self, *args, **kwargs):
        if self.name == "experiment":
            self.kill()  # the experiment's process dies before it is started
        return real(self, *args, **kwargs)

    monkeypatch.setattr(WorkerProcess, "check_declared", check_declared)
    with pytest.raises(Refused):
        rig.session.start(exp("sweep"))
    assert calls == [("m", "run.begin"), ("m", "safe"), ("m", "run.end")]
    rig.wait_final()
    assert rig.states()[-1] == "failed"
    assert rig.session.wait(0.1) is None and rig.session._starting is False
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE


# A Stop that comes while start() is still checking or connecting is not dropped.


@pytest.mark.parametrize("phase", ["connect", "record"])
def test_a_stop_during_the_checks_ends_the_start_before_anything_is_touched(
    make, tmp_path, monkeypatch, phase
):
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session
    calls = watch(session)
    inside, answer = threading.Event(), []
    release = threading.Event()
    name = "_connect_used" if phase == "connect" else "_record_instruments"
    real = getattr(session_module.Session, name)

    def slow(self, *args):
        inside.set()  # the start is in its checks: no run exists yet
        assert release.wait(WAIT)
        return real(self, *args)

    monkeypatch.setattr(session_module.Session, name, slow)

    def stopper():
        assert inside.wait(WAIT)
        answer.append(session.stop())
        release.set()

    thread = threading.Thread(target=stopper)
    thread.start()
    save = SaveTo(tmp_path / "data" / "Group", user=USER, group_name="Group", name="e")
    with pytest.raises(
        session_module.StoppedBeforeStart, match="before the run started"
    ):
        session.start(exp("sweep"), save=save)
    thread.join(WAIT)
    assert answer == [True]
    assert calls == []  # no instrument was asked to begin
    assert [pid for pid_name, pid in rig.pids if pid_name == "experiment"] == []
    assert session._starting is False and session._run is None
    assert session.stop() is False  # and a Stop with nothing to stop says so
    assert table.open_run(session.run_folder()).record["state"] == "aborted"
    monkeypatch.undo()
    assert rig.run(exp("sweep")).state is RunState.DONE  # the flag does not outlive it
