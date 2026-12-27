"""M2: the worker process, ``python -m nanoapp_sdk worker <module:object>``.

Each test writes a small plugin folder, starts a real worker in it and plays the app core
over the pipes with a ``Channel``. Every wait is on an event or a queue (5 s at most); the
only sleeps are the ones where the assertion is that nothing happens.
"""

import importlib.util
import json
import os
import signal
import sys
import threading
import time

import pytest
from nanoapp_sdk import __version__, driver, kinds, testing
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.transport.driver_dispatch import READINGS_EVERY
from nanoapp_sdk.wire import LOCK_WAIT, lock_file, unlock, PROTOCOL, RemoteError
from worker_core import WAIT, Core

DRIVER = '''
import json
import os
import sys
import time

from nanoapp_sdk import OutputOff, Switch, driver, kinds


def flags():
    try:
        with open("flags.json") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


@driver(name="File meter", channels=("a", "b"))
class FileMeter(kinds.SourceMeter):
    """Appends every set_voltage to the file given as the address."""

    def __init__(self):
        self.volts = {"a": 0.0, "b": 0.0}
        self.path = None

    def _check(self, method, channel):
        now = flags()
        message = now.get("fail", {}).get(f"{method}:{channel}")
        if message:
            raise RuntimeError(message)
        if now.get("hang") == f"{method}:{channel}":
            for _ in range(3000):
                if flags().get("hang") != f"{method}:{channel}":
                    break
                time.sleep(0.02)
        if now.get("print"):
            print(now["print"])

    def connect(self, address):
        self.path = address
        self._check("connect", "")

    def identify(self):
        return "fake,file-meter"

    def disconnect(self):
        self._write({"event": "disconnect"})

    def _write(self, line):
        with open(self.path, "a") as handle:
            handle.write(json.dumps(line) + "\\n")

    def set_current_limit(self, channel, amps):
        pass

    def set_voltage(self, channel, volts):
        self._check("set_voltage", channel)
        self.volts[channel] = volts
        self._write({"ch": channel, "v": volts})
        if flags().get("chatty"):
            print("set", volts, file=sys.__stderr__, flush=True)
            sys.stdout.buffer.write(b"set")

    def measure_voltage(self, channel):
        self._check("measure_voltage", channel)
        return self.volts[channel]

    def measure_current(self, channel):
        return 0.0


@driver(name="Checked", channels=("a",), switches={"check": Switch("Check")})
class Checked(FileMeter):
    def measure_voltage(self, channel):
        if self.switches[channel]["check"]:
            raise OutputOff(channel)
        return 0.0


@driver(name="Finder", channels=("a",), simulated=True)
class Finder(FileMeter):
    def discover(self):
        now = flags()
        if "boom" in now:
            raise OSError(now["boom"])
        if "raw" in now:
            return now["raw"]
        found = now.get("found", [])
        return found + ["CONNECTED"] if self.path is not None else found
'''

EXPERIMENTS = """
from nanoapp_sdk import Experiment, LimitError, Param, Role, experiment, kinds


@experiment(name="Sweep", columns={"x": "V", "y": "V"}, plots=[("x", "y")])
def sweep(run, out: kinds.SourceMeter, top: float = Param(1.0, unit="V", min=0.1)):
    for x in run.sweep(0, top, top / 20):
        out.set_voltage(x)
        run.emit(x=x, y=out.measure_voltage())


@experiment(name="Sweep", columns={"x": "V", "y": "V"}, plots=[("x", "y")])
class SweepClass(Experiment):
    out: kinds.SourceMeter = Role()
    top: float = Param(1.0, unit="V", min=0.1)

    def measure(self, run):
        for x in run.sweep(0, self.top, self.top / 20):
            self.out.set_voltage(x)
            run.emit(x=x, y=self.out.measure_voltage())


@experiment(name="Spin", columns={"n": ""})
def spin(run, out: kinds.SourceMeter):
    while True:
        out.measure_voltage()


@experiment(name="Careful", columns={"n": ""})
def careful(run, out: kinds.SourceMeter):
    try:
        out.set_voltage(99.0)
    except LimitError:
        run.log("caught the limit")
    run.emit(n=1)


@experiment(name="Reckless", columns={"n": ""})
def reckless(run, out: kinds.SourceMeter):
    out.set_voltage(99.0)  # MARK reckless
    run.emit(n=1)


@experiment(name="Clumsy", columns={"n": ""})
def clumsy(run, out: kinds.SourceMeter):
    out.set_voltage(volts=1.0)


@experiment(name="Lost", columns={"n": ""})
def lost(run, out: kinds.SourceMeter):
    out.explode()


@experiment(name="Talker", columns={"n": ""})
def talker(run, out: kinds.SourceMeter):
    print("hello from the experiment")
    out.measure_voltage()
    run.emit(n=1)
"""

BROKEN_IMPORT = """
raise RuntimeError("boom at import")
"""


def load(path):
    """Import a plugin file in this process, to compare with what the worker says."""
    name = f"worker_test_{path.stem}_{abs(hash(str(path)))}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "file_meter.py").write_text(DRIVER, encoding="utf-8")
    (tmp_path / "exps.py").write_text(EXPERIMENTS, encoding="utf-8")
    (tmp_path / "bad.py").write_text(BROKEN_IMPORT, encoding="utf-8")
    return tmp_path


@pytest.fixture
def start(folder):
    cores = []

    def make(entry):
        core = Core(folder, entry)
        cores.append(core)
        return core

    yield make
    for core in cores:
        core.kill()
        assert core.spy.bad == [], "the worker wrote a line that is not a frame"


# --- the driver side ------------------------------------------------------------------


def volts(path, channel=None):
    """The voltages the fake driver was asked for, in order, optionally one channel."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    found = [json.loads(line) for line in lines]
    return [
        line["v"] for line in found if "v" in line and channel in (None, line["ch"])
    ]


def steps_of(sequence, start=0.0):
    previous, steps = start, []
    for value in sequence:
        steps.append(abs(value - previous))
        previous = value
    return steps


def binding(name, channel="a", kind="SourceMeter", **limits):
    return {"name": name, "channel": channel, "kind": kind, "limits": limits}


@pytest.fixture
def meter(start, folder):
    """A connected driver worker, and the file its voltages go to."""
    core = start("file_meter:FileMeter")
    core.hello()
    path = folder / "volts.jsonl"
    core.request("connect", address=str(path), lock=None)
    return core, path


def begin(core, *bindings, run=1):
    core.request("run.begin", run=run, bindings=list(bindings))


def test_hello_of_a_driver_and_of_an_experiment(start):
    for entry, kind in (
        ("file_meter:FileMeter", "driver"),
        ("exps:sweep", "experiment"),
    ):
        core = start(entry)
        hello = core.hello()
        assert hello == {
            "protocol": PROTOCOL,
            "sdk": __version__,
            "kind": kind,
            "pid": hello["pid"],
            "entry": entry,
        }
        # On Windows a venv's python.exe is a launcher that starts the real
        # interpreter as its child, so the worker's own pid differs there.
        if sys.platform != "win32":
            assert hello["pid"] == core.proc.pid


def test_describe_is_what_the_manifest_computes(start, folder):
    mine = {
        "file_meter:FileMeter": load(folder / "file_meter.py").FileMeter,
        "exps:sweep": load(folder / "exps.py").sweep,
    }
    for entry, obj in mine.items():
        core = start(entry)
        expected = json.loads(json.dumps(manifest.block_of(entry, obj)))
        assert core.request("describe") == expected


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_a_worker_ignores_the_interrupt_of_the_terminal(start):
    # Ctrl+C in a terminal reaches the whole process group; a worker is controlled
    # through its protocol only.
    for entry in ("file_meter:FileMeter", "exps:sweep"):
        core = start(entry)
        core.hello()
        core.proc.send_signal(signal.SIGINT)
        time.sleep(0.3)
        assert core.proc.poll() is None
        assert core.request("describe")["entry"] == entry


def test_an_entry_that_raises_at_import_fails_without_hello(start):
    core = start("bad:nothing")
    assert core.exit_code() == 1
    assert "boom at import" in core.stderr and "bad.py" in core.stderr
    assert core.count("hello") == 0


def test_call_before_connect_is_refused(start):
    core = start("file_meter:FileMeter")
    core.hello()
    with pytest.raises(RemoteError) as caught:
        core.request("identify")
    assert caught.value.type == "NotConnected"
    begin(core, binding("out"))
    with pytest.raises(RemoteError) as caught:
        core.request("call", run=1, name="out", method="measure_voltage", args=[])
    assert caught.value.type == "NotConnected"


def test_connect_identifies_and_calls_work_within_limits(start, folder):
    core = start("file_meter:FileMeter")
    core.hello()
    path = folder / "volts.jsonl"
    assert core.request("connect", address=str(path), lock=None) == {
        "identity": "fake,file-meter"
    }
    assert core.request("identify") == {"identity": "fake,file-meter"}
    begin(core, binding("out", max_voltage=5.0, max_step=0.25))
    reply = core.request("call", run=1, name="out", method="set_voltage", args=[1.0])
    assert reply == {"value": None}
    sent = volts(path)
    assert sent[-1] == 1.0 and len(sent) == 4
    assert max(steps_of(sent)) <= 0.25 + 1e-9
    reply = core.request("call", run=1, name="out", method="measure_voltage", args=[])
    assert reply == {"value": 1.0}


def test_jump_and_check_level_reach_the_driver(start, folder):
    core = start("file_meter:FileMeter")
    core.hello()
    path = folder / "volts.jsonl"
    core.request("connect", address=str(path), lock=None)
    begin(core, binding("out", max_voltage=5.0, max_step=0.25, max_edge=2.0))
    call = {"run": 1, "name": "out"}
    assert core.request("call", **call, method="check_level", args=[3.0]) == {
        "value": None
    }
    assert core.request("call", **call, method="jump", args=[1.5]) == {"value": None}
    assert volts(path)[-1] == 1.5
    with pytest.raises(RemoteError) as caught:
        core.request("call", **call, method="jump", args=[4.5])
    assert caught.value.type == "LimitError"


def test_a_failing_connect_leaves_the_worker_up_and_not_connected(start, folder):
    core = start("file_meter:FileMeter")
    core.hello()
    (folder / "flags.json").write_text(
        json.dumps({"fail": {"connect:": "no cable"}}), encoding="utf-8"
    )
    with pytest.raises(RemoteError) as caught:
        core.request("connect", address=str(folder / "v.jsonl"), lock=None)
    assert caught.value.type == "RuntimeError" and caught.value.message == "no cable"
    assert caught.value.where.startswith(str(folder / "file_meter.py") + ":")
    with pytest.raises(RemoteError) as caught:
        core.request("identify")
    assert caught.value.type == "NotConnected"


def test_a_voltage_beyond_the_limit_is_refused_and_nothing_is_sent(meter):
    core, path = meter
    begin(core, binding("out", max_voltage=5.0))
    with pytest.raises(RemoteError) as caught:
        core.request("call", run=1, name="out", method="set_voltage", args=[6.0])
    assert caught.value.type == "LimitError" and "max_voltage" in caught.value.message
    assert not path.exists() or volts(path) == []


def test_a_switch_reaches_the_driver_and_an_output_off_comes_back_by_role(
    start, folder
):
    core = start("file_meter:Checked")
    core.hello()
    core.request("connect", address=str(folder / "volts.jsonl"), lock=None)
    call = {"run": 1, "name": "out", "method": "measure_voltage", "args": []}
    begin(core, {**binding("out"), "switches": {"check": False}})
    assert core.request("call", **call) == {"value": 0.0}
    core.request("run.end", run=1)
    begin(core, {**binding("out"), "switches": {"check": True}})
    with pytest.raises(RemoteError) as caught:
        core.request("call", **call)
    assert caught.value.type == "OutputOff"
    assert caught.value.message == "The out's output was switched off during the run"


def test_things_that_do_not_exist_are_refused_by_name(meter):
    core, path = meter
    cases = [
        ([binding("out", channel="zz")], "zz"),
        ([binding("out", kind="Frobnicator")], "Frobnicator"),
        ([binding("out", kind="Raw")], "Raw"),
        ([binding("out", max_voltage=-1)], "max_voltage"),
        ([binding("out", colour=1)], "colour"),
        ([binding("out"), binding("out")], "out"),
    ]
    for bindings, word in cases:
        with pytest.raises(RemoteError) as caught:
            core.request("run.begin", run=1, bindings=bindings)
        assert word in caught.value.message, caught.value.message
    begin(core, binding("out"))
    with pytest.raises(RemoteError) as caught:
        core.request("run.begin", run=2, bindings=[binding("out")])
    assert caught.value.type == "Busy"
    with pytest.raises(RemoteError) as caught:
        core.request("call", run=99, name="out", method="measure_voltage", args=[])
    assert caught.value.type == "StaleRun" and "99" in caught.value.message
    with pytest.raises(RemoteError) as caught:
        core.request("call", run=1, name="other", method="measure_voltage", args=[])
    assert "other" in caught.value.message
    with pytest.raises(RemoteError) as caught:
        core.request("call", run=1, name="out", method="explode", args=[])
    assert "explode" in caught.value.message
    core.request("run.end", run=1)
    with pytest.raises(RemoteError) as caught:
        core.request("call", run=1, name="out", method="measure_voltage", args=[])
    assert caught.value.type == "StaleRun"
    begin(core, binding("out"), run=3)  # one run after another is fine
    assert core.count("hello") == 1


def wait_for_steps(path, count):
    end = time.monotonic() + WAIT
    while len(volts(path)) < count:
        assert time.monotonic() < end, "the ramp did not start"
        time.sleep(0.005)


RAMP = dict(max_step=0.1, step_delay=0.05)


def test_stop_inside_a_ramp_aborts_it_and_safe_walks_back(meter):
    core, path = meter
    begin(core, binding("out", **RAMP))
    future = core.later("call", run=1, name="out", method="set_voltage", args=[5.0])
    wait_for_steps(path, 2)
    core.notify("run.stop", run=1)
    with pytest.raises(RemoteError) as caught:
        future.result(WAIT)
    assert caught.value.type == "Aborted"
    stopped = volts(path)
    assert 2 <= len(stopped) < 50 and stopped[-1] < 5.0
    assert core.request("safe", run=1) == {
        "results": {"out": None},
        "left": {"out": 0.0},
    }
    sent = volts(path)
    assert sent[-1] == 0.0 and len(sent) > len(stopped)
    assert max(steps_of(sent)) <= 0.1 + 1e-9


def test_pause_stops_a_ramp_and_resume_finishes_it_unchanged(meter):
    core, path = meter
    begin(core, binding("a_out", "a", **RAMP), binding("b_out", "b", **RAMP))
    future = core.later("call", run=1, name="a_out", method="set_voltage", args=[1.0])
    wait_for_steps(path, 2)
    mark = core.mark()
    core.notify("run.pause", run=1)
    assert (
        core.wait_notice("run.paused", mark, lambda p: p["paused"] is True)["run"] == 1
    )
    paused_at = len(volts(path))
    alive = core.mark()
    time.sleep(0.2)
    assert len(volts(path)) == paused_at, "the ramp went on while paused"
    assert not future.done()
    core.wait_notice("run.alive", alive)  # the pause is not silence
    core.wait_notice("run.alive", core.mark())
    mark = core.mark()
    core.notify("run.resume", run=1)
    core.wait_notice("run.paused", mark, lambda p: p["paused"] is False)
    assert future.result(WAIT) == {"value": None}
    core.request("call", run=1, name="b_out", method="set_voltage", args=[1.0])
    assert volts(path, "a") == volts(path, "b") and len(volts(path, "a")) == 10


def test_a_sign_of_life_in_a_long_ramp_but_none_from_a_hung_driver(meter, folder):
    core, path = meter
    begin(core, binding("out", **RAMP))
    mark = core.mark()
    future = core.later("call", run=1, name="out", method="set_voltage", args=[5.0])
    core.wait_notice("run.alive", mark)
    core.notify("run.stop", run=1)
    with pytest.raises(RemoteError):
        future.result(WAIT)
    core.request("safe", run=1)
    core.request("run.end", run=1)
    # a driver method that never returns: the core hears nothing
    (folder / "flags.json").write_text(
        json.dumps({"hang": "set_voltage:b"}), encoding="utf-8"
    )
    begin(core, binding("out", "b"), run=2)
    core.request("call", run=2, name="out", method="_look")  # the calls before it
    mark = core.mark()
    future = core.later("call", run=2, name="out", method="set_voltage", args=[1.0])
    time.sleep(0.5)
    assert core.count("run.alive", mark) == 0
    assert not future.done()
    (folder / "flags.json").write_text("{}", encoding="utf-8")
    assert future.result(WAIT) == {"value": None}


def test_a_long_wait_between_two_steps_is_not_silent(meter):
    # the core takes a silent run for a hung driver: a long step_delay must not look like one
    core, path = meter
    begin(core, binding("out", max_step=1.0, step_delay=1.5))
    future = core.later("call", run=1, name="out", method="set_voltage", args=[2.0])
    wait_for_steps(path, 1)
    mark = core.mark()
    assert future.result(WAIT) == {"value": None}
    # seven fit in the wait, one when it is slept in one piece
    assert core.count("run.alive", mark) >= 4


def test_safe_reports_each_channel_on_its_own(meter, folder):
    core, path = meter
    limits = dict(max_step=0.25)
    begin(core, binding("ga", "a", **limits), binding("gb", "b", **limits))
    for name in ("ga", "gb"):
        core.request("call", run=1, name=name, method="set_voltage", args=[0.5])
    (folder / "flags.json").write_text(
        json.dumps({"fail": {"set_voltage:a": "channel a is stuck"}}), encoding="utf-8"
    )
    reply = core.request("safe", run=1)
    assert reply == {
        "results": {"ga": "channel a is stuck", "gb": None},
        "left": {"gb": 0.0},
    }
    assert volts(path, "b")[-1] == 0.0
    assert max(steps_of(volts(path, "b"))) <= 0.25 + 1e-9


def test_the_end_of_input_makes_the_instrument_safe(meter):
    core, path = meter
    limits = dict(max_step=0.25)
    begin(core, binding("ga", "a", **limits), binding("gb", "b", **limits))
    core.request("call", run=1, name="ga", method="set_voltage", args=[1.0])
    core.request("call", run=1, name="gb", method="set_voltage", args=[-0.5])
    core.close_input()
    assert core.exit_code() == 0
    for channel in "ab":
        assert volts(path, channel)[-1] == 0.0
        assert max(steps_of(volts(path, channel))) <= 0.25 + 1e-9
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[-1]) == {
        "event": "disconnect"
    }


def test_the_end_of_input_after_a_run_ended_still_makes_safe(meter):
    core, path = meter
    begin(core, binding("out", max_step=0.5))
    core.request("call", run=1, name="out", method="set_voltage", args=[1.0])
    core.request("run.end", run=1)
    core.close_input()
    assert core.exit_code() == 0
    assert volts(path)[-1] == 0.0


def test_shutdown_replies_disconnects_and_exits(meter):
    core, path = meter
    assert core.request("shutdown") == {}
    assert core.exit_code() == 0
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[-1]) == {
        "event": "disconnect"
    }


# --- the experiment side --------------------------------------------------------------


class Meter:
    """In the test process: what the core would answer for a source meter."""

    def __init__(self):
        self.v = 0.0
        self.calls = []

    def __call__(self, params):
        self.calls.append(params)
        method, args = params["method"], params["args"]
        if method == "set_voltage":
            self.v = args[0]
            return {"value": None}
        return {"value": self.v}


def reference(folder, params=None):
    """The points of the same experiment run in one process on an in-process fake."""
    module = load(folder / "exps.py")

    @driver(name="Fake", channels=("a",))
    class Fake(kinds.SourceMeter):
        def __init__(self):
            self.v = 0.0

        def connect(self, address=None):
            pass

        def set_current_limit(self, channel, amps):
            pass

        def set_voltage(self, channel, volts):
            self.v = volts

        def measure_voltage(self, channel):
            return self.v

        def measure_current(self, channel):
            return 0.0

    return (
        testing.start(module.sweep, params=params, roles={"out": (Fake(), "a")})
        .wait()
        .points
    )


def without_time(point):
    """A worker's point as dev mode gives it: every point sent to the core has ``elapsed``."""
    return {k: v for k, v in point.items() if k != "elapsed"}


OUT = {
    "out": {"channel": "", "kind": "SourceMeter"}
}  # the one role most experiments ask


def run_to_the_end(core, entry_params=None, run=1, roles=OUT):
    reply = core.request("start", run=run, params=entry_params or {}, roles=roles)
    assert reply == {"started": True}
    return core.wait_notice("run.state")


def test_a_sweep_sends_points_progress_and_the_state_last(start, folder):
    core = start("exps:sweep")
    core.hello()
    core.on_call = Meter()
    state = run_to_the_end(core)
    assert state == {"run": 1, "state": "done", "error": None, "started": True}
    time.sleep(0.2)
    assert core.notices[-1][0] == "run.state"
    batches = [p["points"] for m, p in core.notices if m == "run.points"]
    points = [point for batch in batches for point in batch]
    assert [without_time(pt) for pt in points] == reference(folder)
    assert len(points) == 21
    times = [pt["elapsed"] for pt in points]
    assert all(isinstance(t, float) for t in times) and times == sorted(times)
    progress = [(p["done"], p["total"]) for m, p in core.notices if m == "run.progress"]
    assert progress == [(i, 21) for i in range(1, 22)]
    calls = core.on_call.calls
    assert {c["name"] for c in calls} == {"out"} and {c["run"] for c in calls} == {1}


def test_class_experiment_runs(start, folder):
    core = start("exps:SweepClass")
    core.hello()
    core.on_call = Meter()
    state = run_to_the_end(core, {"top": 0.5})
    assert state == {"run": 1, "state": "done", "error": None, "started": True}
    batches = [p["points"] for m, p in core.notices if m == "run.points"]
    points = [without_time(pt) for batch in batches for pt in batch]
    assert points == reference(folder, {"top": 0.5})
    assert len(points) == 21 and points[-1] == {"x": 0.5, "y": 0.5}
    assert {c["name"] for c in core.on_call.calls} == {"out"}


def test_bad_parameters_are_refused_before_anything_happens(start):
    core = start("exps:sweep")
    core.hello()
    core.on_call = Meter()
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={"top": "high"}, roles=OUT)
    assert caught.value.type == "ParameterError" and "top" in caught.value.message
    time.sleep(0.2)
    assert core.on_call.calls == [] and core.count("run.state") == 0
    assert core.request("start", run=2, params={}, roles=OUT) == {
        "started": True
    }  # still free


def test_stop_ends_the_run_as_stopped(start):
    core = start("exps:spin")
    core.hello()
    seen = threading.Event()

    def answer(params):
        seen.set()
        time.sleep(0.001)
        return {"value": 0.0}

    core.on_call = answer
    core.request("start", run=1, params={}, roles=OUT)
    assert seen.wait(WAIT)
    core.notify("run.stop", run=1)
    assert core.wait_notice("run.state") == {
        "run": 1,
        "state": "stopped",
        "error": None,
        "started": True,
    }


def test_an_aborted_reply_ends_the_run_as_stopped(start):
    core = start("exps:sweep")
    core.hello()

    def answer(params):
        raise RemoteError("Aborted", "the core stopped it")

    core.on_call = answer
    assert run_to_the_end(core)["state"] == "stopped"


def test_a_limit_error_can_be_caught_by_the_experiment(start):
    core = start("exps:careful")
    core.hello()

    def answer(params):
        raise RemoteError("LimitError", "99.0 V beyond limit 20 V (max_voltage)")

    core.on_call = answer
    assert run_to_the_end(core)["state"] == "done"
    assert core.wait_notice("run.log")["text"] == "caught the limit"
    assert [without_time(pt) for pt in core.wait_notice("run.points")["points"]] == [
        {"n": 1}
    ]


def test_an_uncaught_limit_error_fails_the_run_at_the_authors_line(start, folder):
    core = start("exps:reckless")
    core.hello()

    def answer(params):
        raise RemoteError("LimitError", "99.0 V beyond limit 20 V (max_voltage)")

    core.on_call = answer
    state = run_to_the_end(core)
    assert state["state"] == "failed"
    error = state["error"]
    assert error["type"] == "LimitError" and "beyond limit" in error["message"]
    assert error["file"].endswith("exps.py")
    source = (folder / "exps.py").read_text(encoding="utf-8").splitlines()
    assert error["line"] == 1 + next(
        i for i, t in enumerate(source) if "MARK reckless" in t
    )
    assert "LimitError" in error["traceback"]
    assert core.count("run.points") == 0


def test_a_second_start_is_refused_and_print_goes_to_stderr(start):
    core = start("exps:talker")
    core.hello()
    waiting, release = threading.Event(), threading.Event()

    def answer(params):
        waiting.set()
        assert release.wait(WAIT)
        return {"value": 0.0}

    core.on_call = answer
    core.request("start", run=1, params={}, roles=OUT)
    assert waiting.wait(WAIT)
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=2, params={}, roles=OUT)
    assert caught.value.type == "Busy"
    assert "hello from the experiment" in core.stderr
    core.close_input()  # the run is still waiting for the core: the worker leaves at once
    assert core.exit_code() == 0


def test_the_port_refuses_keywords_and_unknown_methods_as_in_one_process(start):
    for entry, kind, word in (
        ("exps:clumsy", "TypeError", "positional arguments only"),
        ("exps:lost", "AttributeError", "has no method 'explode'"),
    ):
        core = start(entry)
        core.hello()
        core.on_call = Meter()
        state = run_to_the_end(core)
        assert state["state"] == "failed"
        assert state["error"]["type"] == kind and word in state["error"]["message"]
        assert core.on_call.calls == []


# --- discover ---------------------------------------------------------------------


def finds(folder, **flags):
    (folder / "flags.json").write_text(json.dumps(flags), encoding="utf-8")


def test_describe_reports_discover_and_simulated_as_the_manifest_does(start, folder):
    finder = load(folder / "file_meter.py").Finder
    core = start("file_meter:Finder")
    answer = core.request("describe")
    assert answer == json.loads(
        json.dumps(manifest.block_of("file_meter:Finder", finder))
    )
    assert answer["discover"] is True and answer["simulated"] is True
    plain = start("file_meter:FileMeter").request("describe")
    assert "discover" not in plain and "simulated" not in plain


def test_discover_gives_addresses_pairs_or_both(start, folder):
    core = start("file_meter:Finder")
    core.hello()
    finds(folder, found=["SIM::1", "SIM::2"])
    assert core.request("discover") == {
        "found": [
            {"address": "SIM::1", "description": None},
            {"address": "SIM::2", "description": None},
        ]
    }
    finds(folder, found=[["GPIB::5", "Source meter, GPIB 5"]])
    assert core.request("discover") == {
        "found": [{"address": "GPIB::5", "description": "Source meter, GPIB 5"}]
    }
    finds(folder, found=["A", ["B", "second"], "C"])
    assert [
        (f["address"], f["description"]) for f in core.request("discover")["found"]
    ] == [
        ("A", None),
        ("B", "second"),
        ("C", None),
    ]
    finds(folder, found=[])
    assert core.request("discover") == {"found": []}


def test_discover_is_refused_with_busy_while_a_run_is_active(start, folder):
    core = start("file_meter:Finder")
    core.hello()
    finds(folder, found=["A"])
    core.request("connect", address="somewhere", lock=None)
    begin(core, binding("out"))
    with pytest.raises(RemoteError) as caught:
        core.request("discover")
    assert caught.value.type == "Busy"
    core.request("run.end", run=1)
    assert core.request("discover")["found"][0]["address"] == "A"


def test_a_driver_without_discover_cannot_search(start):
    core = start("file_meter:FileMeter")
    core.hello()
    with pytest.raises(RemoteError) as caught:
        core.request("discover")
    assert caught.value.type == "NotSupported"
    assert caught.value.message == (
        "driver 'File meter' cannot search; add the instrument by its address"
    )


@pytest.mark.parametrize(
    ("raw", "quoted"),
    [
        (7531, None),
        ({"zq": 1}, None),
        ([7531], "7531 as item 1"),
        ([["a1", None]], "['a1', None] as item 1"),
        (["fine", None], "None as item 2"),
    ],
)
def test_a_discover_of_the_wrong_shape_is_refused_naming_the_item_and_its_place(
    start, folder, raw, quoted
):
    core = start("file_meter:Finder")
    core.hello()
    finds(folder, raw=raw)
    with pytest.raises(RemoteError) as caught:
        core.request("discover")
    assert caught.value.type == "ParameterError"
    message = caught.value.message
    assert "discover" in message
    assert (quoted or f"got {raw!r}") in message
    finds(folder, found=["A"])  # the worker is still up
    assert core.request("discover")["found"][0]["address"] == "A"


def test_an_error_inside_discover_travels_back_as_it_is(start, folder):
    core = start("file_meter:Finder")
    core.hello()
    finds(folder, boom="no bus found")
    with pytest.raises(RemoteError) as caught:
        core.request("discover")
    assert (caught.value.type, caught.value.message) == ("OSError", "no bus found")
    assert caught.value.where and "file_meter.py" in caught.value.where


# --- the readings a driver's worker sends during a run -----------------------------


def last_state(core):
    """Fold every ``run.readings`` notice so far into ``{channel: (set, read)}``."""
    state = {}
    with core.cond:
        notices = list(core.notices)
    for method, params in notices:
        if method == "run.readings":
            for entry in params["readings"]:
                set_, read = state.get(entry["channel"], ({}, {}))
                state[entry["channel"]] = (
                    {**set_, **entry["set"]},
                    {**read, **entry["read"]},
                )
    return state


def test_a_worker_sends_the_last_state_before_run_end_answers(meter):
    core, path = meter
    begin(core, binding("gate", "a"))
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.5])
    core.request("call", run=1, name="gate", method="measure_current", args=[])
    core.request("safe", run=1)
    core.request("run.end", run=1)
    # the notices are written before the reply to run.end: all there, no wait needed
    state = last_state(core)
    assert state["a"][0] == {"voltage": 0.0}  # after the safe walk: 0 V
    assert "current" in state["a"][1]
    notice = core.wait_notice("run.readings")
    assert set(notice) == {"run", "readings"} and notice["run"] == 1
    (entry,) = notice["readings"]
    assert set(entry) == {"kind", "channel", "set", "read", "age"}
    assert entry["kind"] == "SourceMeter" and entry["channel"] == "a"
    assert core.stderr == ""


def test_a_worker_sends_nothing_outside_a_run_and_at_most_four_a_second(meter):
    core, path = meter
    core.request("identify")
    assert core.count("run.readings") == 0
    begin(core, binding("gate", "a"))
    started = time.monotonic()
    for i in range(60):
        core.request("call", run=1, name="gate", method="set_voltage", args=[i / 100])
    elapsed = time.monotonic() - started
    core.request("safe", run=1)
    core.request("run.end", run=1)
    sent = core.count("run.readings")
    # one at once, then at most one per READINGS_EVERY, and the last one at the end
    assert 2 <= sent <= int(elapsed / READINGS_EVERY) + 3
    assert last_state(core)["a"][0] == {"voltage": 0.0}


def test_the_end_of_input_in_a_ramp_stops_it_then_makes_safe(meter):
    core, path = meter
    begin(core, binding("out", **RAMP))
    core.later("call", run=1, name="out", method="set_voltage", args=[1.0])
    wait_for_steps(path, 2)
    core.close_input()
    assert core.exit_code() == 0
    sent = volts(path)
    assert sent[-1] == 0.0 and max(sent) < 1.0
    assert max(steps_of(sent)) <= 0.1 + 1e-9


def test_the_end_of_input_with_a_notice_waiting_makes_safe_and_leaves_quietly(meter):
    core, path = meter
    begin(core, binding("gate", "a", max_step=0.25))
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.25])
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.5])
    core.close_input()  # the owner dies; the last notice is held back by the interval
    assert core.exit_code() == 0
    assert volts(path)[-1] == 0.0
    assert core.stderr == ""


# --- the app dies while the worker makes a run safe (M10, J2) --------------------------------

SLOW = """
import threading

from nanoapp_sdk import driver, kinds
from nanoapp_sdk.transport import driver_dispatch

driver_dispatch._QUIET_WAIT = 0.5  # the walks here take 2 s


@driver(name="Slow", channels=("a",))
class Slow(kinds.SourceMeter):
    stick = False  # the first command downwards returns in the middle of another's walk

    def connect(self, address):
        self.path, self.level, self.top, self.stuck = address, 0.0, 0.0, None
        self.others, self.back = 0, threading.Event()

    def set_voltage(self, channel, volts):
        me, down = threading.get_ident(), volts < self.top
        self.level, self.top = volts, max(self.top, volts)
        with open(self.path, "a") as file:
            file.write(f"{me} {volts}\\n")
        if self.stick and down and self.stuck is None:
            self.stuck = me
            self.back.wait(20)  # silent: given up
        elif self.stuck not in (None, me):
            self.others += 1
            if self.others == 3:
                self.back.set()

    def measure_voltage(self, channel):
        return self.level

    def measure_current(self, channel):
        return 0.0

    def set_current_limit(self, channel, amps):
        pass


class Sticking(Slow):
    stick = True
"""


@pytest.mark.parametrize("entry", ["slow:Slow", "slow:Sticking"])
def test_the_app_killed_while_a_run_is_made_safe_leaves_one_writer(
    start, folder, entry
):
    (folder / "slow.py").write_text(SLOW, encoding="utf-8")
    core, path = start(entry), folder / "sent"
    core.hello()
    core.request("connect", address=str(path), lock=None)
    begin(core, binding("out", max_step=0.1, step_delay=0.2))
    core.request("call", run=1, name="out", method="set_voltage", args=[1.0])

    def sent():
        return [line.split() for line in path.read_text("utf-8").splitlines()]

    up = len(sent())
    core.later("safe", run=1)
    deadline = time.monotonic() + WAIT
    while len(sent()) == up:  # a file: no event to wait on
        assert time.monotonic() < deadline
        time.sleep(0.01)
    core.close_input()
    assert core.exit_code(30) == 0
    down = sent()[up:]
    writers = [who for who, _ in down]
    runs = [who for n, who in enumerate(writers) if n == 0 or writers[n - 1] != who]
    assert len(runs) == len(set(runs)), down  # no thread comes back after another
    levels = [1.0] + [float(volts) for _, volts in down]
    assert all(0 <= a - b <= 0.1 + 1e-9 for a, b in zip(levels, levels[1:])), levels
    assert levels[-1] == 0.0


# --- one worker at a time on an instrument (M10, J2) -----------------------------------------


@pytest.fixture
def worker(start):
    def make():
        core = start("file_meter:FileMeter")
        core.hello()
        return core

    return make


def connect(core, folder, lock):
    address = str(folder / "v.jsonl")
    return core.request(
        "connect", address=address, lock=None if lock is None else str(lock)
    )


def refusal(core, folder, lock):
    with pytest.raises(RemoteError) as caught:
        connect(core, folder, lock)
    with pytest.raises(RemoteError) as after:  # the driver's connect never ran
        core.request("identify")
    assert after.value.type == "NotConnected"
    return caught.value.type


def test_a_held_instrument_is_refused_and_a_killed_worker_frees_it(worker, folder):
    lock = folder / "lock"
    first, second = worker(), worker()
    connect(first, folder, lock)
    assert refusal(second, folder, lock) == "InstrumentHeld"
    first.proc.kill()
    first.proc.wait(WAIT)
    assert connect(second, folder, lock) == {"identity": "fake,file-meter"}


FORKS = """
import os, time
from file_meter import FileMeter

class Forking(FileMeter):
    def identify(self):
        pid = os.fork()
        if not pid:
            os.closerange(0, 3)  # else the core would wait for the end of its output
            time.sleep(300)
            os._exit(0)
        return str(pid)
"""


@pytest.mark.skipif(not hasattr(os, "fork"), reason="no fork on Windows")
def test_a_child_the_driver_forked_does_not_keep_the_lock(start, worker, folder):
    (folder / "forks.py").write_text(FORKS, encoding="utf-8")
    first, lock = start("forks:Forking"), folder / "lock"
    first.hello()
    child = int(connect(first, folder, lock)["identity"])
    try:
        first.proc.kill()
        first.proc.wait(WAIT)
        assert connect(worker(), folder, lock)
        os.kill(child, 0)  # it is still there
    finally:
        os.kill(child, signal.SIGKILL)


def test_the_lock_is_kept_through_disconnect_and_taken_once(worker, folder):
    lock = folder / "lock"
    core = worker()
    for _ in range(3):
        connect(core, folder, lock)
        core.request("disconnect")
    assert lock_file(lock) is None  # still held: the process has not ended


def test_no_lock_asked_takes_none(worker, folder):
    for core in (worker(), worker()):
        assert connect(core, folder, None)


def test_a_holder_that_lets_go_in_time_is_waited_for(worker, folder):
    lock = folder / "lock"
    held = lock_file(lock)
    core = worker()
    timer = threading.Timer(LOCK_WAIT / 3, unlock, (held,))
    timer.start()
    try:
        assert connect(core, folder, lock)
    finally:
        timer.join()


def test_a_lock_that_cannot_be_taken_fails_the_connect(worker, folder):
    assert refusal(worker(), folder, folder / "none" / "lock") == "LockFailed"


def test_a_driver_that_prints_is_walked_to_zero_when_nobody_reads_it(folder):
    # the app died: the pipe of the worker's stderr has no reader left
    (folder / "flags.json").write_text('{"print": "set", "chatty": true}')
    reader, writer = os.pipe()
    core = Core(folder, "file_meter:FileMeter", stderr=writer)
    os.close(writer)
    try:
        core.hello()
        path = folder / "volts.jsonl"
        core.request("connect", address=str(path), lock=None)
        begin(core, binding("out", max_step=0.5))
        os.close(reader)
        core.request("call", run=1, name="out", method="set_voltage", args=[2.0])
        core.close_input()
        assert core.exit_code() == 0
    finally:
        core.kill()
    assert volts(path) == [0.5, 1.0, 1.5, 2.0, 1.5, 1.0, 0.5, 0.0]
