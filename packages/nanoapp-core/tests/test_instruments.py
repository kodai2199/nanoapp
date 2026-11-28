"""Instruments against real workers running the file source meter plugin."""

import collections
import importlib.util
import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import bench, instruments, plugins
from nanoapp_core.instruments import InstrumentLost, Instruments, State
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk._protocol import RemoteError

HERE = Path(__file__).resolve().parent
PLUGINS = HERE / "plugins"
WAIT = 5.0
ENV = {"offline": True, "python": sys.executable}
DEFAULTS = {"connect_timeout": 0.5, "check_every": 0.1}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


filemeter = load("filemeter", HERE / "filemeter.py")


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


class Rig:
    """Instruments over a bench of file source meters, recording what they report."""

    def __init__(self, tmp_path, specs, **kwargs):
        self.tmp_path = tmp_path
        data = {
            name: {
                "driver": "file-source-meter",
                "address": str(tmp_path / name),
                **DEFAULTS,
                **extra,
            }
            for name, extra in specs.items()
        }
        self.history = collections.defaultdict(list)
        self.notices = []
        self.pids = []
        self._cond = threading.Condition()
        self.instruments = Instruments(
            bench.parse({"instruments": data}),
            plugins.find([PLUGINS]),
            on_change=self._changed,
            on_notice=self._noticed,
            env=ENV,
            **kwargs,
        )

    def _changed(self, status):
        # A callback may ask for a status: this must not deadlock.
        assert self.instruments.status(status.name).name == status.name
        with self._cond:
            self.history[status.name].append(status)
            self._cond.notify_all()

    def _noticed(self, name, method, params):
        with self._cond:
            self.notices.append((name, method))
            self._cond.notify_all()

    def directory(self, name):
        return self.tmp_path / name

    def flags(self, name, **flags):
        self.directory(name).mkdir(parents=True, exist_ok=True)
        filemeter.set_flags(self.directory(name), **flags)

    def state(self, name):
        return self.instruments.status(name).state

    def wait_for(self, name, state, timeout=WAIT):
        with self._cond:
            return self._cond.wait_for(lambda: self.state(name) is state, timeout)

    def wait_pids(self, count, timeout=WAIT):
        with self._cond:
            return self._cond.wait_for(lambda: len(self.pids) >= count, timeout)

    def started(self, pid):
        with self._cond:
            self.pids.append(pid)
            self._cond.notify_all()

    def states(self, name):
        with self._cond:
            return [s.state for s in self.history[name]]

    def assert_gone(self, timeout=WAIT):
        deadline = time.monotonic() + timeout
        while any(alive(pid) for pid in self.pids):
            assert time.monotonic() < deadline, "a worker process is still running"
            time.sleep(0.02)

    def connected(self, name="m"):
        status = self.instruments.connect(name)
        assert status.state is State.CONNECTED, status
        return status


@pytest.fixture
def make(tmp_path, monkeypatch):
    rigs = []

    class Recorded(WorkerProcess):
        """Tell the rigs the pid of every worker started."""

        def start(self, hello_timeout=20.0):
            try:
                return super().start(hello_timeout)
            finally:
                for rig in rigs:
                    if self.pid is not None:
                        rig.started(self.pid)

    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def build(specs=None, **kwargs):
        rig = Rig(tmp_path, specs or {"m": {}}, **kwargs)
        rigs.append(rig)
        return rig

    yield build
    for rig in rigs:
        rig.instruments.close()
    for rig in rigs:
        rig.assert_gone()


def test_nothing_runs_before_connect(make):
    rig = make({"a": {}, "b": {}})
    time.sleep(0.3)
    assert rig.pids == []
    assert rig.history == {}
    assert list(rig.instruments.all()) == ["a", "b"]
    assert {s.state for s in rig.instruments.all().values()} == {State.NOT_CONNECTED}
    status = rig.instruments.status("a")
    assert status.driver == "file-source-meter"
    assert status.address == str(rig.directory("a"))


def test_an_unknown_name_raises_keyerror_listing_the_names(make):
    rig = make({"a": {}, "b": {}})
    for call in (
        lambda: rig.instruments.status("zz"),
        lambda: rig.instruments.connect("zz"),
        lambda: rig.instruments.request("zz", "identify"),
        lambda: rig.instruments.hold(["zz"]),
    ):
        with pytest.raises(KeyError, match="a, b"):
            call()


def test_a_relative_plugins_folder_connects_an_instrument(tmp_path, monkeypatch):
    # Workers start in the plugin folder, so what leads to them must not depend on
    # the current folder.
    monkeypatch.chdir(HERE)
    spec = {
        "driver": "file-source-meter",
        "address": str(tmp_path / "m"),
        **DEFAULTS,
    }
    found = plugins.find([Path("plugins")])
    assert not Path("plugins").is_absolute()
    rig = Instruments(
        bench.parse({"instruments": {"m": spec}}),
        found,
        on_change=lambda status: None,
        on_notice=lambda name, method, params: None,
        env={"offline": True},
    )
    try:
        assert rig.connect("m").state is State.CONNECTED
        assert filemeter.connects(tmp_path / "m") == 1
    finally:
        rig.close()


def test_connect_reports_connecting_then_connected(make):
    rig = make()
    status = rig.instruments.connect("m")
    assert status.state is State.CONNECTED
    assert status.identity == "File source meter m"
    assert status.reason is None
    assert rig.states("m") == [State.CONNECTING, State.CONNECTED]
    assert filemeter.connects(rig.directory("m")) == 1
    assert rig.instruments.status("m") == status


def test_connecting_a_connected_instrument_does_nothing(make):
    rig = make()
    first = rig.connected()
    assert rig.instruments.connect("m") == first
    assert filemeter.connects(rig.directory("m")) == 1
    assert len(rig.pids) == 1


def test_the_entry_of_a_driver(make):
    rig = make({"m": {}, "x": {"driver": "no-such-driver"}})
    assert rig.instruments.entry("m").kind == "driver"
    with pytest.raises(plugins.PluginNotFound, match="no-such-driver"):
        rig.instruments.entry("x")


def test_an_instrument_that_never_answers_is_not_reachable(make):
    rig = make()
    rig.flags("m", hang=["connect"])
    status = rig.instruments.connect("m")
    assert status.state is State.NOT_REACHABLE
    assert "no answer within" in status.reason
    assert rig.states("m") == [State.CONNECTING, State.NOT_REACHABLE]
    assert len(rig.pids) == 1
    rig.assert_gone()


def test_a_driver_whose_connect_fails_is_not_reachable(make):
    rig = make()
    rig.flags("m", fail=["connect"])
    status = rig.instruments.connect("m")
    assert status.state is State.NOT_REACHABLE
    assert "connect told to fail" in status.reason
    rig.assert_gone()


def test_a_missing_driver_plugin_is_not_reachable(make):
    rig = make({"m": {"driver": "no-such-driver"}})
    status = rig.instruments.connect("m")
    assert status.state is State.NOT_REACHABLE
    assert "no-such-driver" in status.reason
    assert "file-source-meter" in status.reason
    assert rig.pids == []


def test_an_instrument_that_stops_answering_is_not_responding(make):
    rig = make()
    rig.connected()
    rig.flags("m", hang=["identify"])
    assert rig.wait_for("m", State.NOT_RESPONDING)
    assert "identify" in rig.instruments.status("m").reason
    rig.assert_gone()
    assert rig.states("m")[-1] is State.NOT_RESPONDING


@pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
def test_a_worker_killed_from_outside_is_not_responding(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    os.kill(rig.pids[0], signal.SIGKILL)
    assert rig.wait_for("m", State.NOT_RESPONDING)
    assert "exit code" in rig.instruments.status("m").reason
    assert rig.states("m") == [
        State.CONNECTING,
        State.CONNECTED,
        State.NOT_RESPONDING,
    ]
    rig.assert_gone()


def test_a_held_instrument_is_not_checked(make):
    rig = make()
    rig.instruments.hold(["m"])
    rig.connected()
    rig.flags("m", hang=["identify"])
    assert not rig.wait_for("m", State.NOT_RESPONDING, 0.5)
    assert rig.state("m") is State.CONNECTED
    rig.instruments.release(["m"])
    assert rig.wait_for("m", State.NOT_RESPONDING)


def test_check_every_zero_means_no_check(make):
    rig = make({"m": {"check_every": 0, "connect_timeout": 0.2}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    assert not rig.wait_for("m", State.NOT_RESPONDING, 0.8)
    assert rig.state("m") is State.CONNECTED


def test_checks_do_not_disturb_requests(make):
    rig = make({"m": {"check_every": 0.01}})
    rig.connected()
    for _ in range(40):
        assert rig.instruments.request("m", "identify") == {
            "identity": "File source meter m"
        }
    assert rig.state("m") is State.CONNECTED


def test_instruments_do_not_wait_for_each_other(make):
    rig = make({"slow": {"connect_timeout": 30}, "fast": {"connect_timeout": 5}})
    rig.flags("slow", hang=["connect"])
    results = []
    thread = threading.Thread(
        target=lambda: results.append(rig.instruments.connect("slow")), daemon=True
    )
    thread.start()
    assert rig.wait_pids(1)
    assert rig.wait_for("slow", State.CONNECTING)
    assert rig.instruments.connect("fast").state is State.CONNECTED
    assert rig.instruments.request("fast", "identify") == {
        "identity": "File source meter fast"
    }
    assert rig.state("slow") is State.CONNECTING
    # A disconnect ends the connect that is still waiting.
    rig.instruments.disconnect("slow")
    thread.join(WAIT)
    assert not thread.is_alive()
    assert results[0].state is State.NOT_REACHABLE
    assert rig.state("slow") is State.NOT_CONNECTED
    assert rig.state("fast") is State.CONNECTED


def test_a_remote_error_passes_through_and_keeps_the_state(make):
    rig = make()
    rig.connected()
    with pytest.raises(RemoteError) as caught:
        rig.instruments.request(
            "m", "call", run="nope", name="x", method="measure_voltage", args=[]
        )
    assert caught.value.type == "StaleRun"
    assert rig.state("m") is State.CONNECTED
    assert rig.instruments.request("m", "identify")


def test_a_request_that_times_out_loses_the_instrument(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    with pytest.raises(InstrumentLost) as caught:
        rig.instruments.request("m", "identify", timeout=0.2)
    assert caught.value.name == "m"
    assert "m" in str(caught.value)
    assert rig.state("m") is State.NOT_RESPONDING
    rig.assert_gone()
    with pytest.raises(InstrumentLost, match="not connected"):
        rig.instruments.request("m", "identify")


def test_reconnect_after_not_responding(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    with pytest.raises(InstrumentLost):
        rig.instruments.request("m", "identify", timeout=0.2)
    rig.flags("m")
    status = rig.instruments.reconnect("m")
    assert status.state is State.CONNECTED
    assert filemeter.connects(rig.directory("m")) == 2
    assert rig.instruments.request("m", "identify")


def test_reconnect_makes_one_attempt(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    rig.flags("m", fail_connect_from=2)
    status = rig.instruments.reconnect("m")
    assert status.state is State.NOT_REACHABLE
    assert "connect told to fail" in status.reason
    assert filemeter.connects(rig.directory("m")) == 1
    rig.assert_gone()


def test_pids_lists_the_running_workers_only(make):
    rig = make({"m": {"check_every": 0}})
    assert rig.instruments.pids() == []
    rig.connected()
    (pid,) = rig.instruments.pids()
    rig.instruments.disconnect("m")
    assert rig.instruments.pids() == []
    assert pid


def test_disconnect_stops_the_worker(make):
    rig = make()
    rig.connected()
    rig.instruments.disconnect("m")
    assert rig.state("m") is State.NOT_CONNECTED
    rig.assert_gone()
    assert rig.states("m") == [
        State.CONNECTING,
        State.CONNECTED,
        State.NOT_CONNECTED,
    ]
    rig.instruments.disconnect("m")  # nothing to do, no change reported
    assert len(rig.history["m"]) == 3


def test_disconnect_after_a_loss_goes_to_not_connected(make):
    rig = make({"m": {"check_every": 0}})
    rig.flags("m", fail=["connect"])
    assert rig.instruments.connect("m").state is State.NOT_REACHABLE
    rig.instruments.disconnect("m")
    assert rig.state("m") is State.NOT_CONNECTED
    assert rig.instruments.status("m").reason is None


def test_close_twice_and_as_a_context_manager(make):
    rig = make({"a": {}, "b": {}})
    rig.connected("a")
    rig.connected("b")
    rig.instruments.close()
    rig.instruments.close()
    assert {s.state for s in rig.instruments.all().values()} == {State.NOT_CONNECTED}
    rig.assert_gone()


def test_close_ends_a_call_in_progress(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    errors = []

    def ask():
        try:
            rig.instruments.request("m", "identify", timeout=30)
        except InstrumentLost as exc:
            errors.append(exc)

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    time.sleep(0.2)
    rig.instruments.close()
    thread.join(WAIT)
    assert not thread.is_alive()
    assert len(errors) == 1
    assert rig.state("m") is State.NOT_CONNECTED
    rig.assert_gone()


def test_with_closes(make):
    rig = make()
    with rig.instruments as opened:
        assert opened.connect("m").state is State.CONNECTED
    assert rig.state("m") is State.NOT_CONNECTED
    rig.assert_gone()


def test_request_and_notify_on_a_not_connected_instrument(make):
    rig = make()
    with pytest.raises(InstrumentLost, match="not connected") as caught:
        rig.instruments.request("m", "identify")
    assert caught.value.name == "m"
    assert rig.instruments.notify("m", "run.stop", run="r") is None
    assert rig.pids == []


def test_notify_reaches_a_connected_instrument(make):
    rig = make()
    rig.connected()
    rig.instruments.notify("m", "run.stop", run="nothing")  # an unknown run: ignored
    assert rig.instruments.request("m", "identify")


def test_callbacks_that_raise_change_nothing(make, tmp_path):
    def boom(*args):
        raise RuntimeError("callback failed")

    data = {
        "instruments": {
            "m": {"driver": "file-source-meter", "address": str(tmp_path / "m")}
        }
    }
    rig = make()  # records the pids and closes at the end
    quiet = Instruments(
        bench.parse(data),
        plugins.find([PLUGINS]),
        on_change=boom,
        on_notice=boom,
        on_log=boom,
        env=ENV,
    )
    rig.instruments = quiet
    assert quiet.connect("m").state is State.CONNECTED


def test_quiet_alone_has_no_total_limit(make):
    # call_timeout 0.4 would cut the call; quiet 1.5 s alone must decide.
    rig = make({"m": {"check_every": 0, "call_timeout": 0.4}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    started = time.monotonic()
    with pytest.raises(InstrumentLost):
        rig.instruments.request("m", "identify", quiet=1.5)
    assert time.monotonic() - started >= 1.2


def test_neither_timeout_nor_quiet_falls_back_to_the_call_timeout(make):
    rig = make({"m": {"check_every": 0, "call_timeout": 0.4}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    started = time.monotonic()
    with pytest.raises(InstrumentLost):
        rig.instruments.request("m", "identify")
    assert time.monotonic() - started < 1.2
