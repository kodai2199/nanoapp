"""Instruments against real workers running the file source meter plugin."""

import collections
import dataclasses
import importlib.util
import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import bench, environments, instruments, plugins
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.instruments import (
    InstrumentBusy,
    InstrumentExists,
    InstrumentLost,
    Instruments,
    State,
)
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk.transport.protocol import RemoteError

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


def late(status):
    """Whether a connect failed only by answering after its timeout (a loaded machine)."""
    return status.state is State.NOT_REACHABLE and (status.reason or "").startswith(
        "no answer within"
    )


class Rig:
    """Instruments over a bench of file source meters, recording what they report."""

    def __init__(self, tmp_path, specs, **kwargs):
        self.tmp_path = tmp_path
        data = {
            name: {
                "plugin": "file-source-meter",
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

    def instrument(self, name, **extra):
        """An instrument of the same kind as the rig's, not yet in it."""
        spec = {
            "plugin": "file-source-meter",
            "address": str(self.directory(name)),
            **DEFAULTS,
            **extra,
        }
        return bench.parse({"instruments": {name: spec}}).instruments[name]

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
        """Connect `name`; a connect that is only late, on a loaded machine, is tried again.

        The short answer timeouts are for the checks a test makes after: how fast a busy runner
        answers the first connect is not its business."""
        deadline = time.monotonic() + WAIT
        while True:
            status = self.instruments.connect(name)
            if not late(status) or time.monotonic() >= deadline:
                break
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
        "plugin": "file-source-meter",
        "address": str(tmp_path / "m"),
        **DEFAULTS,
        "connect_timeout": WAIT,  # about the folder, not about how fast a runner answers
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
    rig = make({"m": {"connect_timeout": WAIT}})  # a late connect is not what is tested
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
    rig = make({"m": {}, "x": {"plugin": "no-such-driver"}})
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
    rig = make({"m": {"plugin": "no-such-driver"}})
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
    rig = make({"m": {"check_every": 0, "connect_timeout": WAIT}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    with pytest.raises(InstrumentLost):
        rig.instruments.request("m", "identify", timeout=0.2)
    rig.flags("m")
    before = filemeter.connects(rig.directory("m"))  # more than 1 if the first was late
    status = rig.instruments.reconnect("m")
    assert status.state is State.CONNECTED
    assert filemeter.connects(rig.directory("m")) == before + 1
    assert rig.instruments.request("m", "identify")


def test_reconnect_makes_one_attempt(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    # a first connect that was only late is tried again, so more than one may have succeeded
    before = filemeter.connects(rig.directory("m"))
    rig.flags("m", fail_connect_from=before + 1)
    status = rig.instruments.reconnect("m")
    assert status.state is State.NOT_REACHABLE
    assert "connect told to fail" in status.reason
    assert filemeter.connects(rig.directory("m")) == before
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
    rig = make({"m": {"connect_timeout": WAIT}})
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
            "m": {"plugin": "file-source-meter", "address": str(tmp_path / "m")}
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
    # ends at the 0.4 s call timeout; the bound is wide so a loaded machine cannot reach it, yet
    # far below any other limit the call could be waiting on
    assert time.monotonic() - started < 4.0


# instruments that change while the object lives


def test_add_takes_an_instrument_not_connected(make):
    rig = make({"a": {}})
    status = rig.instruments.add(rig.instrument("b"))
    assert status.state is State.NOT_CONNECTED
    assert status.address == str(rig.directory("b"))
    assert rig.instruments.names() == ["a", "b"]
    assert rig.pids == []
    assert rig.connected("b").identity == "File source meter b"
    assert rig.instruments.status("a").state is State.NOT_CONNECTED


def test_add_refuses_a_name_in_use_and_a_closed_object(make):
    rig = make({"a": {}})
    with pytest.raises(InstrumentExists, match="named 'a'") as caught:
        rig.instruments.add(rig.instrument("a"))
    assert isinstance(caught.value, KeyError)
    assert rig.instruments.names() == ["a"]
    rig.instruments.close()
    with pytest.raises(RuntimeError, match="closed"):
        rig.instruments.add(rig.instrument("b"))
    with pytest.raises(RuntimeError, match="closed"):
        rig.instruments.replace("a", rig.instrument("a", address="/x"))


def test_remove_ends_the_worker_and_forgets_the_instrument(make):
    rig = make({"a": {}, "b": {}})
    rig.connected("a")
    rig.instruments.remove("a")
    assert rig.instruments.names() == ["b"]
    assert rig.states("a") == [State.CONNECTING, State.CONNECTED, State.NOT_CONNECTED]
    with pytest.raises(KeyError):
        rig.instruments.status("a")
    with pytest.raises(KeyError):
        rig.instruments.remove("a")
    rig.assert_gone()
    rig.instruments.add(rig.instrument("a"))  # the name is free again
    assert rig.state("a") is State.NOT_CONNECTED


def test_replace_with_a_new_address_disconnects(make):
    rig = make({"a": {}})
    rig.connected("a")
    other = rig.directory("elsewhere")
    status = rig.instruments.replace("a", rig.instrument("a", address=str(other)))
    assert status.state is State.NOT_CONNECTED
    assert status.address == str(other)
    assert rig.states("a")[-1] is State.NOT_CONNECTED
    rig.assert_gone()
    assert rig.connected("a").address == str(other)
    assert filemeter.connects(other) == 1


@pytest.mark.parametrize(
    "change", [{"call_timeout": 7.0}, {"connect_timeout": 0.7}, {"check_every": 0.3}]
)
def test_replace_with_new_timeouts_disconnects(make, change):
    rig = make({"a": {}})
    rig.connected("a")
    status = rig.instruments.replace("a", rig.instrument("a", **change))
    assert status.state is State.NOT_CONNECTED
    rig.assert_gone()


def test_replace_with_another_driver_disconnects(make):
    rig = make({"a": {}})
    rig.connected("a")
    status = rig.instruments.replace("a", rig.instrument("a", plugin="no-such-driver"))
    assert status.state is State.NOT_CONNECTED
    assert status.driver == "no-such-driver"
    assert rig.instruments.connect("a").state is State.NOT_REACHABLE
    rig.assert_gone()


def test_replace_of_a_not_reachable_instrument_starts_afresh(make):
    rig = make({"a": {}})
    rig.flags("a", fail=["connect"])
    assert rig.instruments.connect("a").state is State.NOT_REACHABLE
    status = rig.instruments.replace(
        "a", rig.instrument("a", address=str(rig.directory("b")))
    )
    assert (status.state, status.reason) == (State.NOT_CONNECTED, None)


def test_a_rename_keeps_a_live_connection(make):
    rig = make({"a": {}})
    rig.connected("a")
    # A slow first connect (Windows) may have been tried again: count what is live and
    # what was started, not what the rig recorded.
    (pid,) = rig.instruments.pids()
    started, connects = len(rig.pids), filemeter.connects(rig.directory("a"))
    status = rig.instruments.replace(
        "a", rig.instrument("z", address=str(rig.directory("a")))
    )
    assert (status.name, status.state) == ("z", State.CONNECTED)
    assert rig.instruments.names() == ["z"]
    assert rig.instruments.pids() == [pid]
    assert rig.instruments.request("z", "identify")
    with pytest.raises(KeyError):
        rig.instruments.request("a", "identify")
    assert rig.states("a") == [State.CONNECTING, State.CONNECTED]
    assert rig.history["z"][-1].name == "z"  # the change is told under the new name
    assert len(rig.pids) == started  # no new worker
    assert filemeter.connects(rig.directory("a")) == connects


def test_new_limits_keep_a_live_connection_silently(make):
    rig = make({"a": {}})
    rig.connected("a")
    before = list(rig.history["a"])
    new = dataclasses.replace(rig.instrument("a"), limits={"max_voltage": 3.0})
    status = rig.instruments.replace("a", new)
    assert status.state is State.CONNECTED
    assert rig.history["a"] == before
    assert len(rig.pids) == 1
    assert rig.instruments.pids() == rig.pids


def test_a_rename_to_a_name_in_use_changes_nothing(make):
    rig = make({"a": {}, "b": {}})
    rig.connected("a")
    with pytest.raises(InstrumentExists):
        rig.instruments.replace("a", rig.instrument("b"))
    assert rig.instruments.names() == ["a", "b"]
    assert rig.state("a") is State.CONNECTED


def test_changing_one_instrument_never_touches_another(make):
    rig = make({"a": {}, "b": {}})
    rig.connected("a")
    rig.connected("b")
    pid_b = rig.pids[1]
    before = rig.instruments.status("b")
    history = list(rig.history["b"])
    instruments_ = rig.instruments
    instruments_.replace("a", rig.instrument("a", address=str(rig.directory("a2"))))
    instruments_.connect("a")
    instruments_.replace("a", rig.instrument("c", address=str(rig.directory("a2"))))
    instruments_.replace(
        "c", dataclasses.replace(rig.instrument("c"), limits={"x": 1.0})
    )
    instruments_.add(rig.instrument("d"))
    instruments_.connect("d")
    instruments_.remove("d")
    instruments_.remove("c")
    assert instruments_.names() == ["b"]
    assert instruments_.status("b") == before
    assert instruments_.pids() == [pid_b]
    assert rig.history["b"] == history
    assert filemeter.connects(rig.directory("b")) == 1


def test_a_held_instrument_cannot_be_removed_or_disconnected_by_replace(make):
    rig = make({"a": {}})
    rig.connected("a")
    rig.instruments.hold(["a"])
    with pytest.raises(InstrumentBusy) as caught:
        rig.instruments.remove("a")
    assert caught.value.name == "a"
    with pytest.raises(InstrumentBusy):
        rig.instruments.replace("a", rig.instrument("a", address="/elsewhere"))
    assert rig.state("a") is State.CONNECTED
    # a change that disconnects nothing is fine, and the hold follows a rename
    rig.instruments.replace(
        "a", dataclasses.replace(rig.instrument("a"), limits={"x": 1.0})
    )
    rig.instruments.replace("a", rig.instrument("z", address=str(rig.directory("a"))))
    with pytest.raises(InstrumentBusy):
        rig.instruments.remove("z")
    rig.instruments.release(["z"])
    rig.instruments.remove("z")
    assert rig.instruments.names() == []
    rig.assert_gone()


def test_the_idle_check_watches_an_instrument_added_later(make):
    rig = make({"a": {"check_every": 0}})  # no check thread yet
    rig.instruments.add(rig.instrument("n"))
    rig.connected("n")
    rig.flags("n", hang=["identify"])
    assert rig.wait_for("n", State.NOT_RESPONDING)
    assert "identify" in rig.instruments.status("n").reason
    rig.assert_gone()


def test_the_idle_check_forgets_a_removed_instrument(make):
    rig = make({"a": {}, "b": {}})
    rig.connected("a")
    rig.connected("b")
    rig.instruments.remove("a")
    rig.flags("b", hang=["identify"])
    assert rig.wait_for("b", State.NOT_RESPONDING)  # the check still goes round
    assert rig.states("a")[-1] is State.NOT_CONNECTED
    assert rig.instruments.names() == ["b"]


# preparing the driver


def test_a_driver_to_prepare_goes_through_preparing(make, monkeypatch):
    gate = threading.Event()
    real = environments.ensure

    def slow(plugin, folder, **kwargs):
        assert gate.wait(WAIT)
        return real(plugin, folder, **kwargs)

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", slow)
    rig = make({"m": {"connect_timeout": WAIT}})  # a late connect is not what is tested
    thread = threading.Thread(target=rig.instruments.connect, args=("m",), daemon=True)
    thread.start()
    assert rig.wait_for("m", State.PREPARING)
    assert rig.pids == []
    gate.set()
    thread.join(WAIT)
    assert rig.states("m") == [State.PREPARING, State.CONNECTING, State.CONNECTED]


def test_a_ready_environment_skips_preparing(make, monkeypatch):
    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: True)
    rig = make()
    rig.connected()
    assert rig.states("m") == [State.CONNECTING, State.CONNECTED]


@pytest.mark.parametrize(
    "cause, message, words",
    [
        ("uv-missing", "uv was not found; install uv and try again", "install uv"),
        ("lock-outdated", "the uv.lock is old; run `uv lock` in the folder", "uv lock"),
        ("build-failed", "Building the environment failed.\nerror: no", "error: no"),
    ],
)
def test_a_failed_build_is_not_reachable_with_the_reason(
    make, monkeypatch, cause, message, words
):
    def broken(plugin, folder, **kwargs):
        raise EnvironmentProblem(plugin, cause, message)

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", broken)
    rig = make()
    status = rig.instruments.connect("m")
    assert status.state is State.NOT_REACHABLE
    assert status.reason == message and words in status.reason
    assert rig.states("m") == [State.PREPARING, State.NOT_REACHABLE]
    assert rig.pids == []


@pytest.mark.parametrize(
    "cause, timeout, said",
    [
        ("uv-missing", None, "uv-missing"),
        ("lock-outdated", None, "lock-outdated"),
        ("lock-missing", None, "lock-missing"),
        ("build-failed", None, "build-failed"),
        ("build-failed", 30.0, "build-timeout"),
    ],
)
def test_a_failed_build_reason_carries_its_cause_and_uvs_words(
    make, monkeypatch, cause, timeout, said
):
    def broken(plugin, folder, **kwargs):
        raise EnvironmentProblem(plugin, cause, "English.", "error: uv said", timeout)

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", broken)
    status = make().instruments.connect("m")
    assert status.reason == "English."
    assert status.reason.code == "environment"
    assert dict(status.reason.facts) == {
        "plugin": "file-source-meter",
        "cause": said,
        "detail": "error: uv said",
    }


# changes that race, and holds that follow a rename


def in_thread(call, *args):
    """Run `call(*args)` on a thread; returns the thread and a list for its result or error."""
    out = []

    def body():
        try:
            out.append(call(*args))
        except BaseException as exc:
            out.append(exc)

    thread = threading.Thread(target=body, daemon=True)
    thread.start()
    return thread, out


def test_two_concurrent_renames_of_one_instrument_leave_the_map_consistent(make):
    rig = make({"seed": {}})
    for round_ in range(40):
        old = f"a{round_}"
        rig.instruments.add(rig.instrument(old))
        barrier = threading.Barrier(2)

        def rename(new, old=old, barrier=barrier):
            barrier.wait(WAIT)
            return rig.instruments.replace(old, rig.instrument(new))

        first, one = in_thread(rename, f"b{round_}")
        second, two = in_thread(rename, f"c{round_}")
        first.join(WAIT)
        second.join(WAIT)
        results = one + two
        assert len(results) == 2
        won = [r for r in results if not isinstance(r, BaseException)]
        lost = [r for r in results if isinstance(r, BaseException)]
        assert len(won) == 1 and len(lost) == 1, results
        assert isinstance(lost[0], KeyError), lost  # the old name had vanished
        (new,) = [n for n in rig.instruments.names() if n.endswith(str(round_))]
        assert new == won[0].name
        # Key, status and instrument all say the same.
        assert rig.instruments.status(new).name == new
        assert rig.instruments.entry(new)
    assert len(rig.instruments.names()) == 41


def test_two_concurrent_removes_of_one_instrument_leave_one_error(make):
    rig = make({"a": {}})
    rig.connected("a")
    barrier = threading.Barrier(2)

    def remove():
        barrier.wait(WAIT)
        return rig.instruments.remove("a")

    first, one = in_thread(remove)
    second, two = in_thread(remove)
    first.join(WAIT)
    second.join(WAIT)
    results = one + two
    assert sorted(type(r).__name__ for r in results) == ["KeyError", "NoneType"]
    assert rig.instruments.names() == []
    rig.assert_gone()


def test_release_by_the_old_name_after_a_rename_drops_the_hold(make):
    rig = make({"a": {}})
    rig.connected("a")
    rig.instruments.hold(["a"])
    rig.instruments.replace("a", rig.instrument("z", address=str(rig.directory("a"))))
    with pytest.raises(InstrumentBusy):
        rig.instruments.remove("z")
    rig.instruments.release(["a"])
    rig.instruments.remove("z")
    assert rig.instruments.names() == []
    rig.assert_gone()


def test_release_by_the_new_name_after_a_rename_drops_the_hold(make):
    rig = make({"a": {}})
    rig.connected("a")
    rig.instruments.hold(["a"])
    rig.instruments.replace("a", rig.instrument("z", address=str(rig.directory("a"))))
    rig.instruments.release(["z"])
    rig.instruments.remove("z")
    assert rig.instruments.names() == []
    rig.assert_gone()


def test_a_release_that_does_not_match_changes_nothing(make):
    rig = make({"a": {}})
    rig.connected("a")
    rig.instruments.hold(["a"])
    rig.instruments.release(["nobody"])
    with pytest.raises(InstrumentBusy):
        rig.instruments.remove("a")
    rig.instruments.release(["a"])
    rig.instruments.release(["a"])  # more releases than holds: harmless
    rig.instruments.remove("a")


def test_a_hold_cannot_slip_in_while_the_instrument_is_being_removed(make):
    rig = make({"a": {"call_timeout": 1.5}})
    rig.connected("a")
    rig.flags("a", hang=["disconnect"])  # the removal takes its while
    thread, out = in_thread(rig.instruments.remove, "a")
    slot = rig.instruments._slots["a"]
    deadline = time.monotonic() + WAIT
    while slot.going is None:
        assert time.monotonic() < deadline
        time.sleep(0.005)
    with pytest.raises(KeyError, match="being removed"):
        rig.instruments.hold(["a"])
    thread.join(WAIT)
    assert out == [None]
    assert rig.instruments.names() == []
    with pytest.raises(KeyError):
        rig.instruments.hold(["a"])
    assert slot.held == 0
    rig.assert_gone()


# a build or a connect in progress never blocks a change or `close`


class Build:
    """An environment that is never ready, built by a function the test controls."""

    def __init__(self):
        self.gate = threading.Event()
        self.calls = []
        self.stops = []
        self.entered = threading.Event()
        self.real = environments.ensure

    def __call__(self, plugin, folder, *, stop, **kwargs):
        self.calls.append(plugin)
        self.stops.append(stop)
        self.entered.set()
        while not self.gate.wait(0.01):
            if stop.is_set():
                raise EnvironmentProblem(plugin, "cancelled", "stopped")
        return self.real(plugin, folder, stop=stop, **kwargs)


@pytest.fixture
def slow_build(monkeypatch):
    build = Build()
    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", build)
    yield build
    build.gate.set()  # no build is left waiting, whatever the test did


QUICK = 1.5  # what "returns at once" means here, on a loaded machine


def preparing(rig, build, name="m"):
    """Start `connect(name)` and wait until it is in its build."""
    thread, out = in_thread(rig.instruments.connect, name)
    assert rig.wait_for(name, State.PREPARING)
    assert build.entered.wait(WAIT)
    return thread, out


def timed(call, *args):
    started = time.monotonic()
    result = call(*args)
    assert time.monotonic() - started < QUICK
    return result


def test_remove_during_a_build_returns_at_once_and_starts_no_worker(make, slow_build):
    rig = make()
    thread, out = preparing(rig, slow_build)
    timed(rig.instruments.remove, "m")
    thread.join(WAIT)
    assert not thread.is_alive()
    assert out[0].state is State.NOT_CONNECTED
    assert rig.instruments.names() == []
    assert slow_build.stops[0].is_set()  # nobody else wants the build
    slow_build.gate.set()
    assert rig.pids == []  # the abandoned connect never started a worker
    assert rig.states("m") == [State.PREPARING, State.NOT_CONNECTED]


def test_disconnect_during_a_build_returns_at_once(make, slow_build):
    rig = make()
    thread, out = preparing(rig, slow_build)
    timed(rig.instruments.disconnect, "m")
    thread.join(WAIT)
    assert out[0].state is State.NOT_CONNECTED
    assert rig.state("m") is State.NOT_CONNECTED
    slow_build.gate.set()
    assert rig.pids == []
    rig.connected("m")  # and it still can


def test_a_replace_that_disconnects_during_a_build_returns_at_once(make, slow_build):
    rig = make()
    thread, out = preparing(rig, slow_build)
    other = str(rig.directory("elsewhere"))
    status = timed(rig.instruments.replace, "m", rig.instrument("m", address=other))
    assert (status.state, status.address) == (State.NOT_CONNECTED, other)
    thread.join(WAIT)
    assert out[0].state is State.NOT_CONNECTED
    slow_build.gate.set()
    assert rig.pids == []


def test_a_rename_during_a_build_waits_for_nothing_and_the_connect_goes_on(
    make, slow_build
):
    rig = make()
    thread, out = preparing(rig, slow_build)
    status = timed(
        rig.instruments.replace,
        "m",
        rig.instrument("z", address=str(rig.directory("m"))),
    )
    assert (status.name, status.state) == ("z", State.PREPARING)
    assert not slow_build.stops[0].is_set()
    slow_build.gate.set()
    thread.join(WAIT)
    assert out[0].name == "z"
    if late(
        out[0]
    ):  # the connect went on but answered late: it connects when tried again
        rig.connected("z")
    else:
        assert out[0].state is State.CONNECTED, out[0]
    assert rig.instruments.request("z", "identify")


def test_close_during_a_build_returns_at_once(make, slow_build):
    rig = make()
    thread, out = preparing(rig, slow_build)
    timed(rig.instruments.close)
    thread.join(WAIT)
    assert not thread.is_alive()
    assert rig.state("m") is State.NOT_CONNECTED
    assert slow_build.stops[0].is_set()
    slow_build.gate.set()
    assert rig.pids == []


def test_leaving_one_waiter_does_not_fail_the_other_on_the_same_build(make, slow_build):
    rig = make({"a": {}, "b": {}})
    # Both file-source-meter instruments wait for the same plugin's build.
    first, one = in_thread(rig.instruments.connect, "a")
    second, two = in_thread(rig.instruments.connect, "b")
    assert rig.wait_for("a", State.PREPARING) and rig.wait_for("b", State.PREPARING)
    assert slow_build.entered.wait(WAIT)
    deadline = time.monotonic() + WAIT
    while len(rig.instruments._builds._running["file-source-meter"].waiters) < 2:
        assert time.monotonic() < deadline  # until both are really waiting
        time.sleep(0.005)
    timed(rig.instruments.remove, "a")
    first.join(WAIT)
    assert one[0].state is State.NOT_CONNECTED
    assert not slow_build.stops[0].is_set()  # b still wants it
    slow_build.gate.set()
    second.join(WAIT)
    assert two[0].state is State.CONNECTED
    assert len(slow_build.calls) == 1
    assert len(rig.pids) == 1


def test_a_connect_stopped_while_its_worker_starts_never_touches_the_instrument(make):
    rig = make({"m": {"connect_timeout": 30}})
    rig.flags("m", hang=["connect"])
    thread, out = in_thread(rig.instruments.connect, "m")
    assert rig.wait_pids(1)
    timed(rig.instruments.remove, "m")
    thread.join(WAIT)
    assert not thread.is_alive()
    rig.assert_gone()


# what the window words: the reason of a status keeps its code and facts


def test_a_connect_that_never_answers_says_how_long_it_waited(make):
    rig = make()
    rig.flags("m", hang=["connect"])
    status = rig.instruments.connect("m")
    assert status.reason.code == "connect-timeout"
    assert status.reason.facts == {"seconds": 0.5}


def test_a_driver_that_fails_is_quoted_as_its_own_words(make):
    rig = make()
    rig.flags("m", fail=["connect"])
    status = rig.instruments.connect("m")
    assert status.reason.code == "driver-said"
    assert "connect told to fail" in status.reason.facts["detail"]


def test_a_check_that_gets_no_answer_says_so_with_the_wait(make):
    rig = make()
    rig.connected()
    rig.flags("m", hang=["identify"])
    assert rig.wait_for("m", State.NOT_RESPONDING)
    reason = rig.instruments.status("m").reason
    assert reason.code == "identify-timeout" and reason.facts["seconds"] == 0.5


@pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
def test_a_worker_killed_from_outside_says_its_exit_code(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    os.kill(rig.pids[0], signal.SIGKILL)
    assert rig.wait_for("m", State.NOT_RESPONDING)
    reason = rig.instruments.status("m").reason
    assert reason.code == "process-ended" and reason.facts["exit_code"] == -9


def test_a_lost_instrument_hands_its_reason_on(make):
    rig = make({"m": {"check_every": 0}})
    rig.connected()
    rig.flags("m", hang=["identify"])
    with pytest.raises(InstrumentLost) as lost:
        rig.instruments.request("m", "identify", timeout=0.3)
    assert lost.value.reason.code == "call-timeout"
    with pytest.raises(InstrumentLost) as again:
        rig.instruments.request("m", "identify")
    assert again.value.reason.code == "call-timeout"
