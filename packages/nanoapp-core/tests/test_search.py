"""The search for instruments, against real workers of the `finders` test plugin."""

import dataclasses
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import environments, plugins, search
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.problems import sentence
from nanoapp_core.search import Search, drivers
from nanoapp_core.worker import WorkerProcess
from nanoapp_sdk.problem import Problem

DAMAGED = Problem("manifest", {"detail": "damaged"})

HERE = Path(__file__).resolve().parent
PLUGINS = HERE / "search_plugins"
WAIT = 10.0
ENV = {"offline": True, "python": sys.executable}
SLEEPY = 1.5  # how long a search waits for a driver in the tests that need a timeout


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


def finders():
    return [p for p in plugins.find([PLUGINS]) if p.name == "finders"]


def only(*names):
    """The finders plugin with just these drivers."""
    (plugin,) = finders()
    refs = {f"finders:{name}" for name in names}
    entries = tuple(e for e in plugin.entries if e.ref in refs)
    assert len(entries) == len(names)
    return [dataclasses.replace(plugin, entries=entries)]


def join_threads(got):
    """Wait until every thread of the search has ended."""
    for thread in got.search._threads:
        thread.join(WAIT)
        assert not thread.is_alive()


def key(name):
    return f"finders:finders:{name}"


class Collector:
    """What a search reported, with the time of each thing, and the pids it started."""

    def __init__(self):
        self.found = []
        self.searched = {}
        self.preparing = []
        self.done = 0
        self.at = {}
        self._cond = threading.Condition()

    def on_found(self, item):
        with self._cond:
            self.found.append(item)
            self.at.setdefault(("found", item.driver), time.monotonic())
            self._cond.notify_all()

    def on_searched(self, item):
        with self._cond:
            assert item.driver not in self.searched, "searched twice"
            self.searched[item.driver] = item
            self.at[("searched", item.driver)] = time.monotonic()
            self._cond.notify_all()

    def on_preparing(self, driver):
        with self._cond:
            self.preparing.append(driver)
            self._cond.notify_all()

    def on_done(self):
        with self._cond:
            self.done += 1
            self._cond.notify_all()

    def wait_for(self, predicate, timeout=WAIT):
        with self._cond:
            return self._cond.wait_for(predicate, timeout)

    def addresses(self, driver):
        return [f.address for f in self.found if f.driver == driver]


class FakeBuild:
    """A build that waits for `gate` (or for its `stop`), then really builds."""

    def __init__(self, gate):
        self.gate = gate
        self.calls = []
        self.stops = []
        self.entered = threading.Event()
        self.returned = threading.Event()
        self.real = environments.ensure

    def __call__(self, plugin, folder, *, stop, **kwargs):
        self.calls.append(plugin)
        self.stops.append(stop)
        self.entered.set()
        try:
            while not self.gate.wait(0.01):
                if stop.is_set():
                    raise EnvironmentProblem(plugin, "cancelled", "stopped")
            return self.real(plugin, folder, stop=stop, **kwargs)
        finally:
            self.returned.set()


@pytest.fixture(scope="session", autouse=True)
def finders_environment():
    """Build the finders environment once, outside every timed wait."""
    (plugin,) = finders()
    environments.ensure(plugin.name, plugin.folder, **ENV)


@pytest.fixture
def build(monkeypatch):
    """Every environment needs building, and the build waits for `build.gate`."""
    fake = FakeBuild(threading.Event())
    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", fake)
    yield fake
    fake.gate.set()  # whatever the test did, no build is left waiting


@pytest.fixture
def run(monkeypatch):
    pids = []
    searches = []
    collected = []

    class Recorded(WorkerProcess):
        def start(self, hello_timeout=20.0):
            try:
                return super().start(hello_timeout)
            finally:
                if self.pid is not None:
                    pids.append(self.pid)

    monkeypatch.setattr(search, "WorkerProcess", Recorded)

    def go(plugs=None, *, simulated=True, timeout=WAIT, **kwargs):
        got = Collector()
        found = Search(
            finders() if plugs is None else plugs,
            simulated=simulated,
            on_found=got.on_found,
            on_searched=got.on_searched,
            on_done=got.on_done,
            on_preparing=got.on_preparing,
            timeout=timeout,
            env=ENV,
            **kwargs,
        )
        searches.append(found)
        collected.append(got)
        got.search = found
        got.pids = pids
        return got

    yield go
    for found in searches:
        found.cancel()
    for got in collected:
        if got.search._started:
            assert got.done == 1, "on_done must be called exactly once"
    deadline = time.monotonic() + WAIT
    while any(alive(pid) for pid in pids):
        assert time.monotonic() < deadline, "a worker process is still running"
        time.sleep(0.02)


def test_a_good_driver_reports_while_a_sleeping_one_is_still_running(run):
    got = run(only("Pair", "Sleeper"), timeout=5.0)
    got.search.start()
    assert got.wait_for(lambda: key("Pair") in got.searched)
    # The sleeper has not ended yet, and the search is not done.
    assert key("Sleeper") not in got.searched and got.done == 0
    pair = got.addresses(key("Pair"))
    assert pair == ["PAIR::1", "PAIR::2"]
    first = got.found[0]
    assert (first.plugin, first.driver_name) == ("finders", "Pair finder")
    assert (first.description, first.simulated) == ("First of two", False)
    assert got.searched[key("Pair")].outcome == "found"
    assert got.search.wait(WAIT)
    sleeper = got.searched[key("Sleeper")]
    assert (sleeper.outcome, sleeper.driver_name) == ("timeout", "Sleeping finder")
    assert sleeper.detail == Problem("search-timeout", {"seconds": 5.0})
    assert got.done == 1
    assert not any(alive(pid) for pid in got.pids)  # the sleeper was killed


def test_every_way_a_driver_can_end(run):
    got = run(only("Bare", "Empty", "Raiser", "Crasher", "Plain"), timeout=5.0)
    got.search.start()
    assert got.search.wait(WAIT)
    outcomes = {k.rpartition(":")[2]: s for k, s in got.searched.items()}
    assert {name: s.outcome for name, s in outcomes.items()} == {
        "Bare": "found",
        "Empty": "nothing",
        "Raiser": "failed",
        "Crasher": "failed",
        "Plain": "cannot-search",
    }
    assert [(f.address, f.description) for f in got.found] == [("BARE::1", None)]
    assert "the bus is on fire" in sentence(outcomes["Raiser"].detail)
    assert "exit code 3" in sentence(outcomes["Crasher"].detail)
    assert outcomes["Plain"].detail == Problem("cannot-search")
    assert outcomes["Empty"].detail is None
    assert len(got.pids) == 4  # the driver that cannot search got no worker
    assert got.done == 1


def test_a_driver_that_raises_or_crashes_loses_nothing_of_the_others(run):
    got = run(only("Pair", "Raiser", "Crasher", "Pretend"), timeout=5.0)
    got.search.start()
    assert got.search.wait(WAIT)
    assert got.addresses(key("Pair")) == ["PAIR::1", "PAIR::2"]
    assert got.addresses(key("Pretend")) == ["PRETEND::1"]
    assert len(got.searched) == 4


def test_simulated_drivers_are_searched_only_when_asked_for(run):
    off = run(only("Pair", "Pretend"), simulated=False)
    off.search.start()
    assert off.search.wait(WAIT)
    assert list(off.searched) == [key("Pair")]
    assert {f.driver for f in off.found} == {key("Pair")}
    on = run(only("Pair", "Pretend"), simulated=True)
    on.search.start()
    assert on.search.wait(WAIT)
    assert set(on.searched) == {key("Pair"), key("Pretend")}
    (pretend,) = [f for f in on.found if f.driver == key("Pretend")]
    assert pretend.simulated and pretend.description == "Pretending to be there"


def test_a_plugin_not_for_this_system_starts_no_worker(run, monkeypatch):
    (plugin,) = only("Pair")
    other = tuple(
        s for s in ("linux", "windows", "macos") if s != plugins.current_system()
    )
    elsewhere = dataclasses.replace(plugin, systems=other)
    got = run([elsewhere])
    got.search.start()
    assert got.search.wait(WAIT)
    (result,) = got.searched.values()
    assert result.outcome == "unsupported-system"
    assert result.detail.code == "wrong-system"
    assert result.detail.facts["system"] == plugins.current_system()
    assert got.pids == [] and got.found == []


def test_a_plugin_with_a_problem_is_reported_failed(run):
    broken = dataclasses.replace(only("Pair")[0], entries=(), problem=DAMAGED)
    got = run([broken])
    got.search.start()
    assert got.search.wait(WAIT)
    (result,) = got.searched.values()
    assert (result.outcome, result.detail) == ("failed", DAMAGED)
    assert got.pids == []


def test_an_environment_to_prepare_is_announced_first(run, build):
    got = run(only("Pair", "Bare"))
    got.search.start()
    assert got.wait_for(lambda: len(got.preparing) == 2)
    assert sorted(got.preparing) == [key("Bare"), key("Pair")]
    assert got.found == [] and got.pids == []
    build.gate.set()
    assert got.search.wait(WAIT)
    assert len(got.found) == 3


def test_a_failed_build_ends_that_driver_with_the_reason(run, monkeypatch):
    def broken(plugin, folder, **kwargs):
        raise EnvironmentProblem(plugin, "uv-missing", "uv was not found; install it")

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", broken)
    got = run(only("Pair"))
    got.search.start()
    assert got.search.wait(WAIT)
    (result,) = got.searched.values()
    assert (result.outcome, result.detail) == (
        "preparing-failed",
        Problem(
            "environment", {"plugin": "finders", "cause": "uv-missing", "detail": ""}
        ),
    )
    assert got.pids == []


def test_a_failed_build_detail_carries_its_cause_and_uvs_words(run, monkeypatch):
    def broken(plugin, folder, **kwargs):
        raise EnvironmentProblem(
            plugin, "lock-outdated", "the uv.lock is old", "error: uv said"
        )

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", broken)
    got = run(only("Pair"))
    got.search.start()
    assert got.search.wait(WAIT)
    (result,) = got.searched.values()
    assert result.detail == Problem(
        "environment",
        {"plugin": "finders", "cause": "lock-outdated", "detail": "error: uv said"},
    )


def test_a_failed_build_is_tried_once_per_plugin(run, monkeypatch):
    calls = []

    def broken(plugin, folder, **kwargs):
        calls.append(plugin)
        raise EnvironmentProblem(plugin, "build-failed", "the build broke")

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", broken)
    got = run(only("Pair", "Bare", "Empty", "Plain"))
    got.search.start()
    assert got.search.wait(WAIT)
    outcomes = {s.driver: (s.outcome, s.detail) for s in got.searched.values()}
    assert outcomes[key("Pair")] == (
        "preparing-failed",
        Problem(
            "environment", {"plugin": "finders", "cause": "build-failed", "detail": ""}
        ),
    )
    assert outcomes[key("Bare")] == outcomes[key("Empty")] == outcomes[key("Pair")]
    assert outcomes[key("Plain")][0] == "cannot-search"
    assert len(calls) == 1
    assert got.pids == []


def test_cancel_ends_every_worker_and_silences_the_callbacks(run):
    got = run(only("Pair", "Sleeper"), timeout=60.0)
    got.search.start()
    assert got.wait_for(lambda: key("Pair") in got.searched)
    assert got.wait_for(lambda: len(got.pids) == 2)
    got.search.cancel()
    assert not any(alive(pid) for pid in got.pids)  # gone by the time cancel returns
    assert got.done == 1
    assert got.search.wait(0)
    calls = (len(got.found), len(got.searched))
    join_threads(got)  # the threads end without calling anything
    assert (len(got.found), len(got.searched)) == calls
    assert key("Sleeper") not in got.searched
    got.search.cancel()
    assert got.done == 1


def test_cancel_does_not_wait_for_a_build_and_stops_it(run, build):
    got = run(only("Pair", "Bare"))
    got.search.start()
    assert build.entered.wait(WAIT)
    started = time.monotonic()
    got.search.cancel()
    assert time.monotonic() - started < 5.0  # the build would wait for ever
    assert got.done == 1
    assert build.returned.wait(WAIT)  # nobody wants the build: uv is stopped
    assert build.stops[0].is_set()
    join_threads(got)
    assert got.found == [] and got.searched == {} and got.pids == []
    assert got.done == 1


def test_a_build_that_ends_after_cancel_starts_no_worker(run, build):
    got = run(only("Pair"))
    got.search.start()
    assert build.entered.wait(WAIT)
    got.search.cancel()
    build.gate.set()  # the build succeeds all the same
    assert build.returned.wait(WAIT)
    join_threads(got)
    assert got.pids == [] and got.found == [] and got.searched == {}


def test_a_cancel_just_before_a_worker_launches_starts_no_process(run, monkeypatch):
    # the search thread has made its worker but not launched it when `cancel` kills it
    about_to_launch, go = threading.Event(), threading.Event()
    made = []
    Base = search.WorkerProcess

    class Slow(Base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

        def start(self, hello_timeout=20.0):
            about_to_launch.set()
            assert go.wait(WAIT)
            return super().start(hello_timeout)

    monkeypatch.setattr(search, "WorkerProcess", Slow)
    got = run(only("Pair"))
    got.search.start()
    assert about_to_launch.wait(WAIT)
    got.search.cancel()
    go.set()
    join_threads(got)
    assert [w.pid for w in made] == [None]  # no process was started
    assert got.pids == [] and got.found == [] and got.searched == {}


def test_start_after_cancel_does_nothing(run, monkeypatch):
    asked = []
    monkeypatch.setattr(environments, "is_ready", lambda *a: asked.append(a) or True)
    got = run(only("Pair"))
    got.search.cancel()
    assert got.done == 1
    got.search.start()
    join_threads(got)
    assert asked == [] and got.pids == [] and got.done == 1


def test_cancel_from_inside_a_callback_neither_deadlocks_nor_stalls(run):
    got = run(only("Pair", "Sleeper"), timeout=60.0)
    took = []
    real = got.on_found

    def first_found(item):
        real(item)
        started = time.monotonic()
        got.search.cancel()
        took.append(time.monotonic() - started)

    got.search._on_found = first_found
    got.search.start()
    assert got.search.wait(WAIT)
    assert took and took[0] < 3.0  # killing the sleeper's worker is all it takes
    assert got.done == 1
    join_threads(got)
    assert len(got.found) == 1  # nothing after the cancel


def test_a_slow_callback_delays_no_other_driver(run):
    release = threading.Event()
    got = run(only("Pair", "Bare"))
    real = got.on_found

    def slow(item):
        real(item)
        if item.driver == key("Pair"):
            assert release.wait(WAIT)

    got.search._on_found = slow
    got.search.start()
    try:
        assert got.wait_for(lambda: key("Bare") in got.searched)
        assert key("Pair") not in got.searched  # still inside its callback
    finally:
        release.set()
    assert got.search.wait(WAIT)


def test_cancel_returns_while_a_callback_is_still_running(run):
    release = threading.Event()
    inside = threading.Event()
    got = run(only("Pair"))

    def stuck(item):
        inside.set()
        assert release.wait(WAIT)

    got.search._on_found = stuck
    got.search.start()
    try:
        assert inside.wait(WAIT)
        got.search.cancel()  # does not wait for the callback in progress
        assert got.search.wait(0)
    finally:
        release.set()
    join_threads(got)
    assert got.searched == {}  # the callbacks after the stuck one were not made


def test_a_slow_start_is_no_discover_timeout(run):
    got = run(only("Pair"), hello_timeout=0.001)
    got.search.start()
    assert got.search.wait(WAIT)
    (result,) = got.searched.values()
    assert result.outcome == "failed"
    assert result.detail.code == "start-timeout"


def test_the_discover_timeout_is_for_discover_only(run):
    got = run(only("Pair", "Sleeper"), timeout=2.0, hello_timeout=WAIT)
    got.search.start()
    assert got.search.wait(WAIT)
    assert got.searched[key("Pair")].outcome == "found"
    assert got.searched[key("Sleeper")].outcome == "timeout"
    assert got.searched[key("Sleeper")].detail == Problem(
        "search-timeout", {"seconds": 2.0}
    )


def test_nothing_to_search_is_done_at_once(run):
    got = run([])
    got.search.start()
    assert got.search.wait(WAIT)
    assert got.done == 1 and got.searched == {}
    with pytest.raises(RuntimeError, match="started already"):
        got.search.start()


def test_callbacks_that_raise_do_not_stop_the_search(run):
    def boom(*args):
        raise RuntimeError("callback failed")

    (plugin,) = only("Pair", "Bare")
    ended = threading.Event()
    found = Search(
        [plugin],
        simulated=True,
        on_found=boom,
        on_searched=boom,
        on_done=ended.set,
        on_preparing=boom,
        timeout=5.0,
        env=ENV,
    )
    found.start()
    try:
        assert ended.wait(WAIT)
        assert found.wait(WAIT)
    finally:
        found.cancel()


# the drivers a user can choose


def test_drivers_lists_every_choice_by_name_with_its_flags():
    everything = plugins.find([PLUGINS, HERE / "plugins"])
    listed = drivers(everything, simulated=True)
    assert [d.name for d in listed] == [
        "Bare finder",
        "Crashing finder",
        "Empty finder",
        "File source meter",
        "Kind probe",
        "Pair finder",
        "Plain driver",
        "Pretend finder",
        "Raising finder",
        "Sleeping finder",
    ]
    by_name = {d.name: d for d in listed}
    pair = by_name["Pair finder"]
    assert pair == search.DriverInfo(
        plugin="finders",
        driver="finders:finders:Pair",
        name="Pair finder",
        channels=("a",),
        kinds=("SourceMeter",),
        simulated=False,
        can_search=True,
        problem=None,
    )
    assert by_name["Plain driver"].can_search is False
    assert by_name["Pretend finder"].simulated is True
    meter = by_name["File source meter"]
    assert (
        meter.driver == "file-source-meter"
    )  # the plugin's only driver: its name is enough
    assert meter.channels == ("a", "b") and meter.kinds == ("SourceMeter", "Raw")
    assert drivers(everything, simulated=True) == listed  # stable


def test_drivers_leaves_out_simulated_ones_when_turned_off():
    listed = drivers(plugins.find([PLUGINS]), simulated=False)
    assert "Pretend finder" not in [d.name for d in listed]
    assert "Pair finder" in [d.name for d in listed]


def test_drivers_says_what_is_wrong_with_a_plugin():
    (plugin,) = only("Pair")
    other = tuple(
        s for s in ("linux", "windows", "macos") if s != plugins.current_system()
    )
    elsewhere = dataclasses.replace(plugin, systems=other)
    broken = dataclasses.replace(plugin, name="broken", entries=(), problem=DAMAGED)
    needing = dataclasses.replace(
        plugin,
        name="needy",
        requires=(
            {"name": "VISA", "why": "talks to GPIB", "url": "https://x.example"},
        ),
    )
    listed = {
        d.plugin: d for d in drivers([elsewhere, broken, needing], simulated=True)
    }
    assert listed["finders"].problem.code == "wrong-system"
    assert listed["finders"].problem.facts["system"] == plugins.current_system()
    assert listed["broken"].problem == DAMAGED
    assert listed["broken"].can_search is False
    assert listed["needy"].problem is None
    assert listed["needy"].needs == ("VISA: talks to GPIB (https://x.example)",)


def test_the_ways_a_search_ends_carry_a_code_and_facts(run):
    got = run(only("Raiser", "Crasher", "Sleeper"), timeout=2.0)
    got.search.start()
    assert got.search.wait(WAIT)
    by = {k.rpartition(":")[2]: s for k, s in got.searched.items()}
    assert by["Raiser"].detail.code == "driver-said"
    assert "the bus is on fire" in by["Raiser"].detail.facts["detail"]
    assert by["Crasher"].detail.code in ("died-waiting", "not-running")
    assert by["Sleeper"].detail.code == "search-timeout"
    assert by["Sleeper"].detail.facts == {"seconds": 2.0}


def test_a_worker_that_does_not_start_in_time_says_how_long(run):
    got = run(only("Pair"), hello_timeout=0.001)
    got.search.start()
    assert got.search.wait(WAIT)
    (result,) = got.searched.values()
    assert result.detail.code == "start-timeout"
    assert result.detail.facts == {"seconds": 0.001}
