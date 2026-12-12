"""M2: the worker process, ``python -m nanoapp_sdk worker <module:object>``.

Each test writes a small plugin folder, starts a real worker in it and plays the app core
over the pipes with a ``Channel``. Every wait is on an event or a queue (5 s at most); the
only sleeps are the ones where the assertion is that nothing happens.
"""

import importlib.util
import json
import queue
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from nanoapp_sdk import __version__, driver, kinds, testing

from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.runtime.engine import Result
from nanoapp_sdk.transport.protocol import PROTOCOL, Channel, RemoteError, decode
from nanoapp_sdk.transport.driver_dispatch import READINGS_EVERY
from nanoapp_sdk.transport.run_dispatch import _StreamSink

WAIT = 5  # seconds: far more than anything here needs

DRIVER = '''
import json
import os
import time

from nanoapp_sdk import driver, kinds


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

    def set_voltage(self, channel, volts):
        self._check("set_voltage", channel)
        self.volts[channel] = volts
        self._write({"ch": channel, "v": volts})

    def measure_voltage(self, channel):
        self._check("measure_voltage", channel)
        return self.volts[channel]

    def measure_current(self, channel):
        return 0.0
'''

FINDER = '''
import json

from nanoapp_sdk import driver, kinds


def flags():
    try:
        with open("flags.json") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


@driver(name="Finder", channels=("a",), simulated=True)
class Finder(kinds.SourceMeter):
    """Says what flags.json says it finds."""

    def __init__(self):
        self.address = None

    def connect(self, address):
        self.address = address

    def set_voltage(self, channel, volts):
        pass

    def measure_voltage(self, channel):
        return 0.0

    def measure_current(self, channel):
        return 0.0

    def discover(self):
        now = flags()
        if "boom" in now:
            raise OSError(now["boom"])
        if "raw" in now:
            return now["raw"]
        found = now.get("found", [])
        if self.address is not None:  # connected: the same list, plus a mark
            found = found + ["CONNECTED"]
        return found
'''

EXPERIMENTS = """
from nanoapp_sdk import LimitError, Param, experiment, kinds


@experiment(name="Sweep", columns={"x": "V", "y": "V"}, plots=[("x", "y")])
def sweep(run, out: kinds.SourceMeter, top: float = Param(1.0, unit="V", min=0.1)):
    for x in run.sweep(0, top, top / 20):
        out.set_voltage(x)
        run.emit(x=x, y=out.measure_voltage())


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


@experiment(name="Broken", columns={"n": ""})
def broken(run):
    run.emit(n=1 / 0)  # MARK broken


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
    (tmp_path / "finder.py").write_text(FINDER, encoding="utf-8")
    return tmp_path


class Spy:
    """The worker's output, noting every line that is not a protocol frame."""

    def __init__(self, stream):
        self._stream = stream
        self.bad = []

    def readline(self):
        line = self._stream.readline()
        if line.strip():
            try:
                decode(line)
            except ValueError:
                self.bad.append(line)
        return line


class Core:
    """The app core, as far as a test needs it: one worker process and a Channel to it."""

    def __init__(self, folder, entry):
        self.folder = folder
        self.entry = entry
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "nanoapp_sdk", "worker", entry],
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.notices = []
        self.cond = threading.Condition()
        self.on_call = None  # handles the worker's kind.call requests
        self.err = bytearray()
        threading.Thread(target=self._drain, daemon=True).start()
        self.spy = Spy(self.proc.stdout)
        self.channel = Channel(
            self.spy,
            self.proc.stdin,
            on_request=self._request,
            on_notice=self._notice,
        )
        self.channel.start()
        self.pool = ThreadPoolExecutor(max_workers=4)

    def _drain(self):
        for chunk in iter(lambda: self.proc.stderr.read1(4096), b""):
            self.err += chunk

    @property
    def stderr(self):
        return self.err.decode(errors="replace")

    def _notice(self, method, params):
        with self.cond:
            self.notices.append((method, params))
            self.cond.notify_all()

    def _request(self, method, params):
        if method == "kind.call" and self.on_call is not None:
            return self.on_call(params)
        raise LookupError(method)

    # -- talking ---------------------------------------------------------------------

    def request(self, name, /, **params):
        """A request; a parameter called ``method`` is passed as it is."""
        return self.channel.request(name, timeout=WAIT, **params)

    def later(self, name, /, **params):
        """A request that may take long: the Future of its reply."""
        return self.pool.submit(self.request, name, **params)

    def notify(self, name, /, **params):
        self.channel.notify(name, **params)

    def mark(self):
        with self.cond:
            return len(self.notices)

    def wait_notice(self, method, since=0, match=None, timeout=WAIT):
        """The first notice of ``method`` (matching) at or after index ``since``."""
        end = time.monotonic() + timeout
        with self.cond:
            seen = since
            while True:
                while seen < len(self.notices):
                    name, params = self.notices[seen]
                    seen += 1
                    if name == method and (match is None or match(params)):
                        return params
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {method} notice within {timeout} s")
                self.cond.wait(left)

    def count(self, method, since=0):
        with self.cond:
            return sum(1 for name, _ in self.notices[since:] if name == method)

    def hello(self):
        return self.wait_notice("hello")

    def exit_code(self, timeout=WAIT):
        return self.proc.wait(timeout)

    def close_input(self):
        self.channel.close()

    def kill(self):
        self.proc.kill()
        self.proc.wait()
        self.pool.shutdown(wait=False, cancel_futures=True)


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
    core.request("connect", address=str(path))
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
        expected = json.loads(json.dumps(manifest.describe(entry, obj)))
        assert core.request("describe") == expected


def test_describe_carries_the_translations_of_strings_toml(start, folder):
    (folder / "strings.toml").write_text(
        '[it."exps:sweep"]\nname = "Scansione"\n', encoding="utf-8"
    )
    answer = start("exps:sweep").request("describe")
    assert answer["name"] == {"en": "Sweep", "it": "Scansione"}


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


def test_an_unknown_method_is_unknown(start):
    core = start("file_meter:FileMeter")
    core.hello()
    with pytest.raises(RemoteError) as caught:
        core.request("frobnicate")
    assert caught.value.type == "UnknownMethod"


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
    assert core.request("connect", address=str(path)) == {"identity": "fake,file-meter"}
    assert core.request("identify") == {"identity": "fake,file-meter"}
    begin(core, binding("out", max_voltage=5.0, max_step=0.25))
    reply = core.request("call", run=1, name="out", method="set_voltage", args=[1.0])
    assert reply == {"value": None}
    sent = volts(path)
    assert sent[-1] == 1.0 and len(sent) == 4
    assert max(steps_of(sent)) <= 0.25 + 1e-9
    reply = core.request("call", run=1, name="out", method="measure_voltage", args=[])
    assert reply == {"value": 1.0}


def test_a_failing_connect_leaves_the_worker_up_and_not_connected(start, folder):
    core = start("file_meter:FileMeter")
    core.hello()
    (folder / "flags.json").write_text(
        json.dumps({"fail": {"connect:": "no cable"}}), encoding="utf-8"
    )
    with pytest.raises(RemoteError) as caught:
        core.request("connect", address=str(folder / "v.jsonl"))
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


def test_a_raw_kind_is_played_when_the_driver_has_the_methods(start, folder):
    (folder / "raw_meter.py").write_text(
        "from nanoapp_sdk import driver, kinds\n"
        "@driver(name='Raw', channels=('a',))\n"
        "class RawMeter(kinds.SourceMeter):\n"
        "    def connect(self, address): pass\n"
        "    def set_voltage(self, channel, volts): pass\n"
        "    def measure_voltage(self, channel): return 0.0\n"
        "    def measure_current(self, channel): return 0.0\n"
        "    def write(self, command): self.last = command\n"
        "    def query(self, command): return command.upper()\n",
        encoding="utf-8",
    )
    core = start("raw_meter:RawMeter")
    core.hello()
    core.request("connect", address="x")
    begin(core, {"name": "inst", "channel": None, "kind": "Raw", "limits": {}})
    reply = core.request("call", run=1, name="inst", method="query", args=["*idn?"])
    assert reply == {"value": "*IDN?"}
    log = core.wait_notice("run.log")
    assert log == {"run": 1, "text": "raw query: *idn?"}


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
    assert core.request("safe", run=1) == {"results": {"out": None}}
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
    mark = core.mark()
    future = core.later("call", run=2, name="out", method="set_voltage", args=[1.0])
    time.sleep(0.5)
    assert core.count("run.alive", mark) == 0
    assert not future.done()
    (folder / "flags.json").write_text("{}", encoding="utf-8")
    assert future.result(WAIT) == {"value": None}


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
    assert reply == {"results": {"ga": "channel a is stuck", "gb": None}}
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


def test_the_end_of_input_after_a_run_ended_still_makes_safe(meter):
    core, path = meter
    begin(core, binding("out", max_step=0.5))
    core.request("call", run=1, name="out", method="set_voltage", args=[1.0])
    core.request("run.end", run=1)
    core.close_input()
    assert core.exit_code() == 0
    assert volts(path)[-1] == 0.0


def test_an_unconnected_driver_just_exits_at_the_end_of_input(start):
    core = start("file_meter:FileMeter")
    core.hello()
    core.close_input()
    assert core.exit_code() == 0


def test_shutdown_replies_disconnects_and_exits(meter):
    core, path = meter
    assert core.request("shutdown") == {}
    assert core.exit_code() == 0
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[-1]) == {
        "event": "disconnect"
    }


def test_what_a_driver_prints_goes_to_stderr(meter, folder):
    core, path = meter
    (folder / "flags.json").write_text(
        json.dumps({"print": "hello from the driver"}), encoding="utf-8"
    )
    begin(core, binding("out"))
    core.request("call", run=1, name="out", method="set_voltage", args=[0.5])
    core.request("shutdown")
    core.exit_code()
    assert "hello from the driver" in core.stderr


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


def test_the_sink_of_a_worker_sends_points_and_does_not_keep_them():
    result, events = Result(), []
    sink = _StreamSink(result, lambda kind, payload: events.append((kind, payload)))
    sink.point({"n": 1})
    sink.progress(1, 2)
    sink.log("hello")
    assert events == [("point", {"n": 1}), ("progress", (1, 2)), ("log", "hello")]
    assert result.points == [] and result.log == ["hello"]
    assert result.progress == (1, 2)
    sink.point({"n": 2}, 0.5)
    assert events[-1] == ("point", {"n": 2, "elapsed": 0.5})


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


def test_stale_notices_are_ignored(start):
    core = start("exps:spin")
    core.hello()
    first = threading.Event()

    def answer(params):
        first.set()
        time.sleep(0.01)
        return {"value": 0.0}

    core.on_call = answer
    core.request("start", run=1, params={}, roles=OUT)
    assert first.wait(WAIT)
    core.notify("run.stop", run=7)
    time.sleep(0.2)
    assert core.count("run.state") == 0
    core.notify("run.stop", run=1)
    assert core.wait_notice("run.state")["state"] == "stopped"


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


def test_another_error_comes_back_under_its_own_name(start):
    core = start("exps:reckless")
    core.hello()

    def answer(params):
        raise RemoteError("InstrumentJammed", "the shutter is stuck")

    core.on_call = answer
    error = run_to_the_end(core)["error"]
    assert error["type"] == "InstrumentJammed"
    assert error["message"] == "the shutter is stuck"


def test_pause_stops_the_run_and_resume_goes_on_unchanged(start, folder):
    core = start("exps:sweep")
    core.hello()
    meter = Meter()
    arrivals = queue.Queue()

    def answer(params):
        arrivals.put(params)
        if len(meter.calls) == 4:
            core.notify("run.pause", run=1)
            time.sleep(0.1)  # slack for the worker to take the notice in
        return meter(params)

    core.on_call = answer
    core.request("start", run=1, params={}, roles=OUT)
    assert core.wait_notice("run.paused", 0, lambda p: p["paused"] is True)["run"] == 1
    while not arrivals.empty():
        arrivals.get()
    time.sleep(0.2)
    assert arrivals.empty(), "a call was made while paused"
    assert core.count("run.state") == 0
    core.notify("run.resume", run=1)
    core.wait_notice("run.paused", 0, lambda p: p["paused"] is False)
    state = core.wait_notice("run.state")
    assert state["state"] == "done"
    points = [pt for m, p in core.notices if m == "run.points" for pt in p["points"]]
    assert [without_time(pt) for pt in points] == reference(folder)


def test_a_division_by_zero_fails_at_the_authors_line(start, folder):
    core = start("exps:broken")
    core.hello()
    state = run_to_the_end(core, roles={})
    assert state["state"] == "failed"
    error = state["error"]
    assert error["type"] == "ZeroDivisionError"
    assert error["file"].endswith("exps.py")
    source = (folder / "exps.py").read_text(encoding="utf-8").splitlines()
    assert error["line"] == 1 + next(
        i for i, t in enumerate(source) if "MARK broken" in t
    )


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


def test_an_experiment_worker_shuts_down(start):
    core = start("exps:sweep")
    core.hello()
    assert core.request("shutdown") == {}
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
    finder = load(folder / "finder.py").Finder
    core = start("finder:Finder")
    answer = core.request("describe")
    assert answer == json.loads(json.dumps(manifest.describe("finder:Finder", finder)))
    assert answer["discover"] is True and answer["simulated"] is True
    plain = start("file_meter:FileMeter").request("describe")
    assert "discover" not in plain and "simulated" not in plain


def test_discover_gives_addresses_pairs_or_both(start, folder):
    core = start("finder:Finder")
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


def test_discover_works_before_connect_and_while_connected(start, folder):
    core = start("finder:Finder")
    core.hello()
    finds(folder, found=["A"])
    before = core.request("discover")["found"]
    assert [f["address"] for f in before] == ["A"]
    core.request("connect", address="somewhere")
    after = core.request("discover")["found"]
    assert [f["address"] for f in after] == ["A", "CONNECTED"]
    assert core.request("identify") == {"identity": None}  # still connected


def test_discover_is_refused_with_busy_while_a_run_is_active(start, folder):
    core = start("finder:Finder")
    core.hello()
    finds(folder, found=["A"])
    core.request("connect", address="somewhere")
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
        (["fine", ["only-one"]], "['only-one'] as item 2"),
        (["ok", "ok2", ["x1", "x2", "x3"]], "['x1', 'x2', 'x3'] as item 3"),
        ([["a1", 7531]], "['a1', 7531] as item 1"),
        ([["a1", None]], "['a1', None] as item 1"),
        (["fine", None], "None as item 2"),
        (["fine", {"zq": 1}], "{'zq': 1} as item 2"),
    ],
)
def test_a_discover_of_the_wrong_shape_is_refused_naming_the_item_and_its_place(
    start, folder, raw, quoted
):
    core = start("finder:Finder")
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


def test_a_huge_bad_item_is_quoted_only_in_part(start, folder):
    core = start("finder:Finder")
    core.hello()
    for raw in (["fine", ["x" * 1_000_000 + "END", "y", "z"]], {"k": "y" * 1_000_000}):
        finds(folder, raw=raw)
        with pytest.raises(RemoteError) as caught:
            core.request("discover")
        message = caught.value.message
        assert caught.value.type == "ParameterError"
        assert len(message) < 400 and "..." in message
        assert "END" not in message


def test_discover_while_connected_leaves_the_connection_usable(start, folder):
    core = start("finder:Finder")
    core.hello()
    finds(folder, found=["A"])
    core.request("connect", address="somewhere")
    core.request("discover")
    core.request("discover")
    assert core.request("identify") == {"identity": None}
    begin(core, binding("out"))
    assert core.request(
        "call", run=1, name="out", method="measure_voltage", args=[]
    ) == {"value": 0.0}
    core.request("run.end", run=1)


def test_an_error_inside_discover_travels_back_as_it_is(start, folder):
    core = start("finder:Finder")
    core.hello()
    finds(folder, boom="no bus found")
    with pytest.raises(RemoteError) as caught:
        core.request("discover")
    assert (caught.value.type, caught.value.message) == ("OSError", "no bus found")
    assert caught.value.where and "finder.py" in caught.value.where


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


def test_nothing_is_sent_after_the_run_has_ended(meter):
    core, path = meter
    begin(core, binding("gate", "a"))
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.1])
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.2])
    core.request("safe", run=1)
    core.request("run.end", run=1)
    count = core.count("run.readings")
    time.sleep(2.5 * READINGS_EVERY)  # the assertion is that nothing more arrives
    assert core.count("run.readings") == count


def test_the_last_notice_comes_after_the_safe_walk_and_before_run_end_answers(meter):
    core, path = meter
    begin(core, binding("gate", "a"))
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.5])
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.4])
    before = core.mark()
    core.request("safe", run=1)
    after_safe = core.mark()
    core.request("run.end", run=1)
    after_end = core.mark()
    methods = [method for method, _ in core.notices]
    last = max(i for i, method in enumerate(methods) if method == "run.readings")
    assert before <= last < after_safe  # written before the reply to safe
    assert core.notices[last][1]["readings"][-1]["set"] == {"voltage": 0.0}
    assert "run.readings" not in methods[after_safe:after_end]  # nothing waited at end


def test_the_end_of_input_with_a_notice_waiting_makes_safe_and_leaves_quietly(meter):
    core, path = meter
    begin(core, binding("gate", "a", max_step=0.25))
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.25])
    core.request("call", run=1, name="gate", method="set_voltage", args=[0.5])
    core.close_input()  # the owner dies; the last notice is held back by the interval
    assert core.exit_code() == 0
    assert volts(path)[-1] == 0.0
    assert core.stderr == ""
