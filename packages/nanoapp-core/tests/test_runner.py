"""One run of an experiment through real worker processes: the runner."""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import bench, instruments, runner as runner_module
from nanoapp_core.runstate import RunState
from nanoapp_core.runner import Event, Runner, RunSettings
from nanoapp_core.errors import Refused
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk import testing

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PLUGINS = HERE / "plugins"
REAL_PLUGINS = REPO / "plugins"
WAIT = 10.0
ENV = {"offline": True, "python": sys.executable}
LIMITS = {"max_voltage": 10, "max_step": 0.5}
SLOW = {"max_voltage": 30, "max_step": 0.1, "step_delay": 0.02}
ROLES = {"gate": "m:a", "drain": "m:b", "inst": "m"}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


filemeter = load("filemeter", HERE / "filemeter.py")
scenarios = load("scenarios_inprocess", PLUGINS / "scenarios" / "scenarios.py")
file_driver = load(
    "file_source_meter_inprocess",
    PLUGINS / "file-source-meter" / "file_source_meter.py",
)


def alive(pid):
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)  # query limited information
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def bench_data(tmp_path, limits=LIMITS, roles=None, extra=None, **instrument):
    meter = {
        "plugin": "file-source-meter",
        "address": str(tmp_path / "m"),
        "connect_timeout": 30,  # a slow runner is not a lost instrument
        "check_every": 0,
        "limits": limits,
        **instrument,
    }
    return {
        "instruments": {"m": meter, **(extra or {})},
        "roles": ROLES if roles is None else roles,
    }


class Rig:
    """A runner over file meters, recording every event."""

    def __init__(self, data, pids, folders=(PLUGINS,), hook=None, **settings):
        self.events = []
        self._hook = hook
        self.pids = pids
        self._cond = threading.Condition()
        self.runner = Runner(
            list(folders),
            bench.parse(data),
            on_event=self._on_event,
            settings=RunSettings(env={**ENV, **settings.pop("env", {})}, **settings),
        )

    def _on_event(self, event):
        with self._cond:
            self.events.append(event)
            self._cond.notify_all()
        if self._hook is not None:
            self._hook(event)

    def wait_for(self, predicate, timeout=WAIT):
        with self._cond:
            return self._cond.wait_for(lambda: predicate(list(self.events)), timeout)

    def wait_event(self, kind, timeout=WAIT, **data):
        def found(events):
            return any(matches(e, kind, data) for e in events)

        assert self.wait_for(found, timeout), f"no {kind} event {data}"
        with self._cond:
            return next(e for e in self.events if matches(e, kind, data))

    def of_kind(self, kind):
        with self._cond:
            return [e for e in self.events if e.kind == kind]

    def points(self):
        """The points as dev mode gives them: without the ``elapsed`` the SDK adds."""
        return [
            {k: v for k, v in p.items() if k != "elapsed"}
            for e in self.of_kind("points")
            for p in e.data["points"]
        ]

    def states(self, run=None):
        return [
            e.data["state"] for e in self.of_kind("run") if run is None or e.run == run
        ]

    def logs(self, source=None):
        return [
            e.data["text"]
            for e in self.of_kind("log")
            if source is None or e.data["source"] == source
        ]

    def count_points(self):
        return len(self.points())

    def wait_final(self, run=None, timeout=WAIT):
        """Wait until the listener has been given the run's final state: the runner
        delivers events on its own thread, so a run can be over (`wait()` returns, a
        failed `start()` raises) before the last event has reached `events`."""

        def final(events):
            return any(
                e.kind == "run"
                and e.data["state"] in ("done", "aborted", "failed")
                and (run is None or e.run == run)
                for e in events
            )

        assert self.wait_for(final, timeout), "the final run event was not delivered"

    def finish(self, timeout=20.0, final_event=True):
        """The run's result, once its final event has been delivered too (not for a run
        whose state machine was broken on purpose: it says no final state)."""
        result = self.runner.wait(timeout)
        assert result is not None, "the run did not end"
        if final_event:
            self.wait_final(result.run)  # in order: all earlier events are in too
        return result

    def run(self, experiment, params=None, **kwargs):
        self.runner.start(experiment, params, **kwargs)
        return self.finish()

    def experiment_pids(self):
        return [pid for name, pid in self.pids if name == "experiment"]


def matches(event, kind, data):
    return event.kind == kind and all(
        event.data.get(key) == value for key, value in data.items()
    )


@pytest.fixture
def make(tmp_path, monkeypatch):
    rigs, pids = [], []

    class Recorded(WorkerProcess):
        """Tell the pid of every worker started."""

        def start(self, hello_timeout=20.0):
            try:
                return super().start(hello_timeout)
            finally:
                if self.pid is not None:
                    pids.append((self.name, self.pid))

    monkeypatch.setattr(runner_module, "WorkerProcess", Recorded)
    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def build(data=None, **kwargs):
        rig = Rig(bench_data(tmp_path) if data is None else data, pids, **kwargs)
        rigs.append(rig)
        return rig

    yield build
    for rig in rigs:
        rig.runner.close()
    deadline = time.monotonic() + WAIT
    for _, pid in pids:
        while alive(pid):
            assert time.monotonic() < deadline, "a worker process is still running"
            time.sleep(0.02)


def exp(name):
    return f"scenarios:scenarios:{name}"


def steps_within(voltages, largest):
    last = {"a": 0.0, "b": 0.0}
    for channel, volts in voltages:
        if abs(volts - last[channel]) > largest + 1e-9:
            return False
        last[channel] = volts
    return True


# A. The same in one process and through workers


def in_process(directory, name, params, limits):
    meter = file_driver.FileSourceMeter()
    meter.connect(str(directory))
    if name == "asks":
        roles = {"inst": meter}
        limits = None
    else:
        roles = {"gate": (meter, "a"), "drain": (meter, "b")}
    return testing.run(
        getattr(scenarios, name), params=params, roles=roles, limits=limits
    )


@pytest.mark.parametrize(
    "name", ["sweep", "divides", "beyond", "catches_limit", "asks"]
)
def test_the_same_in_one_process_and_through_workers(make, tmp_path, name):
    inside = tmp_path / "inside" / "m"  # the same name: the meter says it
    local = in_process(inside, name, None, LIMITS)
    rig = make(bench_data(tmp_path, address=str(tmp_path / "workers" / "m")))
    result = rig.run(exp(name))
    outside = tmp_path / "workers" / "m"

    assert result.state.value == local.state
    assert rig.points() == local.points
    assert filemeter.voltages(outside) == filemeter.voltages(inside)
    if local.state == "failed":
        assert result.error_detail["type"] == local.error.type
        assert result.error_detail["line"] == local.error.line
    else:
        assert result.error is None
    assert result.safe and result.not_safe == ()
    for directory in (inside, outside):
        assert filemeter.last(directory) == {"a": 0.0, "b": 0.0}
        assert steps_within(filemeter.voltages(directory), LIMITS["max_step"])
    if name == "sweep":
        assert len(local.points) == 5
    if name == "beyond":
        assert local.error.type == "LimitError"


# B. The real transfer curve on the simulated source meter


def test_the_transfer_curve_gives_the_points_of_the_in_process_run(make, tmp_path):
    sim = load(
        "sim_source_meter_inprocess",
        REAL_PLUGINS / "sim-source-meter" / "sim_source_meter.py",
    )
    curve = load(
        "transfer_curve_inprocess",
        REAL_PLUGINS / "transfer-curve" / "transfer_curve.py",
    )
    limits = {"max_voltage": 30, "max_step": 5}
    params = {"vg_start": -4, "vg_stop": 4, "step": 1, "settle": 0.0}
    meter = sim.SimSourceMeter()
    meter.connect("SIM::1")
    local = testing.run(
        curve.transfer_curve,
        params=params,
        roles={"gate": (meter, "a"), "drain": (meter, "b")},
        limits=limits,
    )
    data = {
        "instruments": {
            "sim": {
                "plugin": "sim-source-meter",
                "address": "SIM::1",
                "limits": limits,
                "check_every": 0,
            }
        },
        "roles": {"gate": "sim:a", "drain": "sim:b"},
    }
    rig = make(data, folders=(REAL_PLUGINS,), env={"offline": False})
    result = rig.run("transfer-curve", params)
    assert result.state is RunState.DONE and result.safe
    assert len(local.points) == 9
    assert rig.points() == local.points


# C. Stop


def slow_rig(make, tmp_path):
    return make(bench_data(tmp_path, limits=SLOW))


def test_stop_during_a_slow_run(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    rig.runner.start(exp("sweep"), {"stop": 20, "step": 1})
    rig.wait_for(lambda events: rig.count_points() >= 1)
    assert rig.runner.stop() is True
    result = rig.finish()
    directory = tmp_path / "m"
    assert result.state is RunState.ABORTED and result.safe
    assert filemeter.last(directory) == {"a": 0.0, "b": 0.0}
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    assert 1 <= len(rig.points()) < 21
    assert rig.runner.stop() is False  # nothing is running now


def test_stop_with_no_run_returns_false(make):
    rig = make()
    assert rig.runner.stop() is False
    assert rig.runner.wait(0.1) is None


def test_a_run_that_swallows_errors_still_stops(make, tmp_path):
    rig = make()
    rig.runner.start(exp("swallows"))
    rig.wait_event("points")
    assert rig.runner.stop() is True
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


# D. Pause

PAUSE_PARAMS = {"stop": 6, "step": 1}


def test_pause_holds_the_instruments_and_resume_goes_on(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    run = rig.runner.start(exp("sweep"), PAUSE_PARAMS)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    rig.runner.pause()
    rig.wait_event("run", state="paused")
    held = rig.wait_event("held", held=True)
    assert held.run == run
    directory = tmp_path / "m"
    written = len(filemeter.voltages(directory))
    time.sleep(0.3)  # nothing may happen
    assert len(filemeter.voltages(directory)) == written
    rig.runner.resume()
    rig.wait_event("run", state="running", timeout=WAIT)
    result = rig.finish()
    assert result.state is RunState.DONE and result.safe

    # The same run, never paused, on a fresh folder.
    reference = tmp_path / "reference"
    other = make(
        bench_data(tmp_path, limits=SLOW, address=str(reference)),
    )
    assert other.run(exp("sweep"), PAUSE_PARAMS).state is RunState.DONE
    assert rig.points() == other.points()
    assert filemeter.voltages(directory) == filemeter.voltages(reference)


def test_stop_while_paused(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    rig.runner.start(exp("sweep"), PAUSE_PARAMS)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    rig.runner.pause()
    rig.wait_event("held", held=True)
    assert rig.runner.stop() is True
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


def test_pause_and_resume_when_not_running_are_refused(make):
    rig = make()
    with pytest.raises(Refused, match="no run"):
        rig.runner.pause()
    with pytest.raises(Refused, match="no run"):
        rig.runner.resume()


def test_pause_twice_is_refused(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    rig.runner.start(exp("sweep"), PAUSE_PARAMS)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    rig.runner.pause()
    with pytest.raises(Refused, match="paused"):
        rig.runner.pause()
    rig.runner.stop()
    rig.finish()


# E. An experiment that ignores Stop


def test_an_experiment_that_ignores_stop_is_killed(make, tmp_path):
    rig = make(stop_grace=0.5)
    rig.runner.start(exp("ignores_stop"))
    rig.wait_event("points")
    started = time.monotonic()
    assert rig.runner.stop() is True
    result = rig.finish(WAIT)
    assert time.monotonic() - started < 8
    assert result.state is RunState.ABORTED and result.safe
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}
    (pid,) = rig.experiment_pids()
    deadline = time.monotonic() + WAIT
    while alive(pid):
        assert time.monotonic() < deadline, "the experiment's process is still there"
        time.sleep(0.02)


# F. The experiment worker killed from outside


@pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
def test_a_killed_experiment_fails_the_run_and_the_next_one_works(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    rig.runner.start(exp("sweep"), {"stop": 20, "step": 1})
    rig.wait_for(lambda events: rig.count_points() >= 1)
    (pid,) = rig.experiment_pids()
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    assert "exit code" in result.error
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}
    assert steps_within(filemeter.voltages(tmp_path / "m"), SLOW["max_step"])
    again = rig.run(exp("sweep"), {"stop": 1, "step": 0.5})
    assert again.state is RunState.DONE and again.run != result.run


# G. One run at a time, and each run obeys its own limits


def test_a_second_start_is_refused_and_the_first_run_goes_on(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    first = rig.runner.start(exp("sweep"), {"stop": 2, "step": 1})
    with pytest.raises(Refused, match="already active"):
        rig.runner.start(exp("sweep"))
    result = rig.finish()
    assert result.run == first and result.state is RunState.DONE
    assert len(rig.points()) == 3


def test_each_run_obeys_its_own_limits(make, tmp_path):
    data = bench_data(tmp_path, limits={"a": {"max_step": 0.5}, "b": {"max_step": 0.1}})
    rig = make(data)
    directory = tmp_path / "m"
    for drain_v in (0.4, 0.2):
        result = rig.run(exp("sweep"), {"drain_v": drain_v, "stop": 1})
        assert result.state is RunState.DONE
    by_channel = {"a": [], "b": []}
    last = {"a": 0.0, "b": 0.0}
    for channel, volts in filemeter.voltages(directory):
        by_channel[channel].append(abs(volts - last[channel]))
        last[channel] = volts
    assert max(by_channel["a"]) <= 0.5 + 1e-9
    assert 0.25 < max(by_channel["a"])
    assert max(by_channel["b"]) <= 0.1 + 1e-9


# H. Refusals


def nothing_left(rig):
    assert rig.runner.wait(0.1) is None
    assert rig.runner.stop() is False
    assert rig.experiment_pids() == []


def test_an_unknown_experiment_is_refused(make):
    rig = make()
    with pytest.raises(Refused, match="no-such-plugin"):
        rig.runner.start("no-such-plugin")
    with pytest.raises(Refused, match="nope"):
        rig.runner.start("scenarios:scenarios:nope")
    nothing_left(rig)


def test_a_parameter_out_of_bounds_is_refused(make):
    rig = make()
    with pytest.raises(Refused, match="drain_v"):
        rig.runner.start(exp("sweep"), {"drain_v": 5})
    with pytest.raises(Refused, match="bogus"):
        rig.runner.start(exp("sweep"), {"bogus": 1})
    nothing_left(rig)


def test_a_role_not_in_the_bench_is_refused(make, tmp_path):
    rig = make(bench_data(tmp_path, roles={"gate": "m:a"}))
    with pytest.raises(Refused, match="drain"):
        rig.runner.start(exp("sweep"))
    nothing_left(rig)


def test_a_channel_the_driver_does_not_have_is_refused(make, tmp_path):
    rig = make(bench_data(tmp_path, roles={"gate": "m:z", "drain": "m:b"}))
    with pytest.raises(Refused, match="gate.*'z'.*a, b"):
        rig.runner.start(exp("sweep"))
    nothing_left(rig)


def test_an_instrument_whose_driver_is_missing_is_refused(make, tmp_path):
    data = bench_data(tmp_path)
    data["instruments"]["m"]["plugin"] = "no-such-driver"
    rig = make(data)
    with pytest.raises(Refused, match="no-such-driver"):
        rig.runner.start(exp("sweep"))
    nothing_left(rig)


def test_no_limits_needs_the_user_to_accept(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={}))
    with pytest.raises(Refused, match="m:a.*m:b.*accept"):
        rig.runner.start(exp("sweep"))
    nothing_left(rig)
    result = rig.run(exp("sweep"), accept_no_limits=True)
    assert result.state is RunState.DONE
    assert len(rig.points()) == 5


def test_whole_instrument_roles_need_no_limits(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={}))
    assert rig.run(exp("asks")).state is RunState.DONE


def test_an_unreachable_instrument_is_refused(make, tmp_path):
    rig = make(bench_data(tmp_path, connect_timeout=0.3))
    (tmp_path / "m").mkdir()
    filemeter.set_flags(tmp_path / "m", hang=["connect"])
    with pytest.raises(Refused, match=r"Instrument m.*no answer"):
        rig.runner.start(exp("sweep"))
    nothing_left(rig)


def test_a_limit_the_driver_refuses_ends_the_start_cleanly(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={"max_voltage": 10, "bogus": 1}))
    with pytest.raises(Refused, match="bogus"):
        rig.runner.start(exp("sweep"))
    nothing_left(rig)
    rig.wait_for(lambda events: rig.states()[-1:] == ["failed"])
    assert rig.states() == ["starting", "making safe", "failed"]
    assert filemeter.voltages(tmp_path / "m") == []


# I. An instrument the run does not use is not touched


def test_an_unused_instrument_is_never_tried(make, tmp_path):
    off = tmp_path / "off"
    off.mkdir()
    filemeter.set_flags(off, hang=["connect"])
    extra = {
        "off": {
            "plugin": "file-source-meter",
            "address": str(off),
            "connect_timeout": 0.3,
            "check_every": 0,
        }
    }
    rig = make(bench_data(tmp_path, extra=extra))
    result = rig.run(exp("sweep"))
    assert result.state is RunState.DONE
    assert [name for name, _ in rig.pids if name == "off"] == []
    assert not any(e.data["name"] == "off" for e in rig.of_kind("instrument"))
    assert rig.runner.instruments()["off"].state.value == "not connected"
    assert filemeter.connects(off) == 0


def test_the_instruments_stay_connected_after_a_run(make):
    rig = make()
    rig.run(exp("sweep"))
    assert rig.runner.instruments()["m"].state.value == "connected"


# J. What the experiment and the instruments say


def test_a_print_in_the_experiment_is_a_log_event(make):
    rig = make()
    rig.run(exp("prints"))
    rig.wait_for(lambda events: "hello from the experiment" in rig.logs("experiment"))


def test_a_raw_command_is_a_log_event(make):
    rig = make()
    result = rig.run(exp("asks"))
    assert result.state is RunState.DONE
    rig.wait_for(lambda events: "raw query: *IDN?" in rig.logs("m"))
    assert rig.points()[0]["idn"].startswith("File source meter")


# K. Events


def test_the_events_of_a_plain_run(make):
    rig = make()
    run = rig.runner.start(exp("sweep"))
    result = rig.finish()
    rig.wait_for(lambda events: rig.states()[-1:] == ["done"])
    assert rig.states() == ["starting", "running", "making safe", "done"]
    assert {e.run for e in rig.of_kind("run")} == {run}
    final = rig.of_kind("run")[-1]
    assert final.data["safe"] is True and final.data["not_safe"] == []
    assert "error_detail" in final.data
    assert result.run == run and result.error is None
    progress = rig.of_kind("progress")
    assert progress and progress[-1].data == {"done": 5, "total": 5}
    assert all(isinstance(e, Event) for e in rig.events)
    states = [e.data["state"] for e in rig.of_kind("instrument")]
    assert states == ["connecting", "connected"]


def test_a_notice_of_another_run_makes_no_event(make):
    rig = make()
    run = rig.runner.start(exp("ignores_stop"))
    rig.wait_event("points")
    notice = rig.runner._notice
    notice(None, "run.log", {"run": "other", "text": "foreign"})
    notice("m", "run.log", {"run": "other", "text": "foreign"})
    notice(None, "run.points", {"run": "other", "points": [{"vg": 9.0}]})
    notice(None, "run.state", {"run": "other", "state": "done", "error": None})
    notice(None, "run.log", {"run": run, "text": "mine"})
    rig.wait_for(lambda events: "mine" in rig.logs("experiment"))
    assert "foreign" not in rig.logs()
    assert rig.points() == [{"vg": 0.0}]
    assert rig.runner.stop() is True
    assert rig.finish().state is RunState.ABORTED


def test_callbacks_that_raise_change_nothing(make, tmp_path):
    def boom(event):
        raise RuntimeError("callback failed")

    quiet = Runner(
        [PLUGINS],
        bench.parse(bench_data(tmp_path)),
        on_event=boom,
        settings=RunSettings(env=ENV),
    )
    try:
        quiet.start(exp("sweep"))
        assert quiet.wait(20).state is RunState.DONE
    finally:
        quiet.close()


def test_stop_may_be_called_from_an_event(make, tmp_path):
    holder = []

    def stop_on_first_point(event):
        if event.kind == "points":
            holder[0].runner.stop()

    rig = make(bench_data(tmp_path, limits=SLOW), hook=stop_on_first_point)
    holder.append(rig)
    rig.runner.start(exp("sweep"), {"stop": 20, "step": 1})
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe


def test_close_ends_an_active_run_safely_and_twice_is_fine(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    rig.runner.start(exp("sweep"), {"stop": 20, "step": 1})
    rig.wait_for(lambda events: rig.count_points() >= 1)
    rig.runner.close()
    rig.runner.close()
    assert rig.states()[-1] == "aborted"
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}
    with pytest.raises(Refused):
        rig.runner.start(exp("sweep"))


@pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
def test_a_lost_instrument_fails_the_run(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    (tmp_path / "m").mkdir()
    filemeter.set_flags(tmp_path / "m", fail_connect_from=2)  # it cannot come back
    rig.runner.start(exp("sweep"), {"stop": 20, "step": 1})
    rig.wait_for(lambda events: rig.count_points() >= 1)
    (pid,) = [pid for name, pid in rig.pids if name == "m"]
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED
    assert "Instrument m" in result.error
    assert result.safe is False
    assert any(text.startswith("m:") for text in result.not_safe)


# L. No plugin code in the app's process

LOOK = """
import json, sys
from pathlib import Path
from nanoapp_core import bench
from nanoapp_core.runner import Runner, RunSettings

data = json.loads(sys.argv[1])
folders = [Path(p) for p in json.loads(sys.argv[2])]
runner = Runner(folders, bench.parse(data), settings=RunSettings(env={"offline": True, "python": sys.executable}))
try:
    runner.start("scenarios:scenarios:sweep")
    result = runner.wait(30)
finally:
    runner.close()
names = ["scenarios", "file_source_meter", "transfer_curve", "sim_source_meter"]
print(json.dumps({
    "state": result.state.value,
    "modules": [n for n in names if n in sys.modules],
    "paths": [p for p in sys.path if any(str(f) in p for f in folders)],
}))
"""


def test_no_plugin_code_is_loaded_into_the_app(tmp_path):
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            LOOK,
            json.dumps(bench_data(tmp_path)),
            json.dumps([str(PLUGINS), str(REAL_PLUGINS)]),
        ],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    answer = json.loads(done.stdout.strip().splitlines()[-1])
    assert answer == {"state": "done", "modules": [], "paths": []}
