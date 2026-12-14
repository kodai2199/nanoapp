"""A series over the bench's temperature, on a real worker (M8.1 R6, P5): a simulated
cryostat, and a test `temperature` plugin standing in for the first-party one, which waits a
real minute. Set temperature precedes each step, a failure holds the queue and the step's
run waits, and the controller stays kept through all of it. Events, never fixed sleeps."""

import pytest

from nanoapp_core import bench, plugins, runcontrol
from nanoapp_core import runner as runner_module
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunState

from core_support import runcontrol_rig
from core_support.lend import until
from core_support.live import PLUGINS, REPO, WAIT, project
from core_support.runcontrol_rig import Bundle, FakeAwake

COLD = {"max_temperature": 400.0, "max_rate": 6000.0}  # a set point in one step
RUNS_WAIT = 3 * WAIT


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.02)


class Rig:
    """A control and a queue on a bench with a simulated cryostat as `controller`."""

    def __init__(self, make_rig, tmp_path, monkeypatch):
        root = tmp_path / "plugins"
        root.mkdir()
        (root / "sim-cryostat").symlink_to(REPO / "plugins" / "sim-cryostat")
        test_plugin = PLUGINS.parent / "temperature_plugins" / "temperature"
        (root / "temperature").symlink_to(test_plugin)
        monkeypatch.setattr(runcontrol_rig, "FOLDERS", [root])
        cryostat = bench.Instrument(
            "cryo", "sim-cryostat", "SIM::0", {}, {}, check_every=0.0
        )
        self.bench = make_rig(
            instruments=[cryostat],
            roles=project(controller=("cryo:sample", COLD)),
            simulated=True,
            plugins_=plugins.find([root]),
        ).open()
        self.bench.connected("cryo")
        self.bench.wait_until(
            lambda v: self.bench.role("controller").readings[0].value is not None,
            what="a reading",
        )
        self.control = Bundle(self.bench, tmp_path, monkeypatch)
        self.started = []
        real = self.control.rc.start

        def start(request):
            self.started.append(request)
            return real(request)

        self.control.rc.start = start
        self.queue = RunQueue(self.control.rc, keep_awake=FakeAwake([]))
        self.read = next(
            o.ref for o in self.control.rc.offers() if o.name == "Read temperature"
        )

    def over(self):
        """The queue is off and its last run is whole."""
        until(lambda: not self.queue.view().on, "the queue to switch off", RUNS_WAIT)
        self.quiet()

    def held(self):
        until(lambda: self.queue.view().held is not None, "a hold", RUNS_WAIT)
        self.quiet()
        return self.queue.view().held

    def quiet(self):
        until(lambda: not self.control.rc.view().busy, "the run to end", RUNS_WAIT)
        until(lambda: not self.bench.view().lent, "the bench to be free", RUNS_WAIT)

    def kept(self):
        return self.bench.role("controller").kept

    def ran(self):
        return [r.values.get("target", "read") for r in self.started]


@pytest.fixture
def rig(make_rig, tmp_path, monkeypatch, token):
    built = Rig(make_rig, tmp_path, monkeypatch)
    yield built
    built.queue.close()
    built.control.rc.close()


def test_a_set_temperature_precedes_each_step_and_the_controller_stays_kept(rig):
    rig.queue.add_series(Request(rig.read, {}), "temperature", "100; 200")
    rig.queue.run()
    rig.over()
    assert rig.ran() == [100.0, "read", 200.0, "read"]
    assert [x.state for x in rig.control.spy.given] == [RunState.DONE] * 4
    assert rig.kept() == (200.0, "K")  # kept through the step and after the series


def test_a_set_temperature_that_fails_holds_the_queue_and_the_steps_run_waits(rig):
    rig.queue.add_series(Request(rig.read, {}), "temperature", "100; 400; 200")
    rig.queue.run()
    held = rig.held()
    assert held.code == "held-failed" and "79.2 K" in held.facts["error"]
    assert rig.ran() == [100.0, "read", 400.0]  # the read of step 2 did not start
    assert rig.kept() == (400.0, "K")  # kept through a held queue
    entries = rig.queue.view().entries
    assert entries[0].request.values == {"target": 400.0}  # it is first again
    assert entries[1].request.experiment == rig.read


def test_continue_retries_the_set_temperature_and_remove_skips_it(rig):
    rig.queue.add_series(Request(rig.read, {}), "temperature", "400; 200")
    rig.queue.run()
    rig.held()
    rig.queue.proceed()  # retried: it fails again
    until(lambda: len(rig.started) == 2, "the retry", RUNS_WAIT)
    rig.held()
    assert rig.ran() == [400.0, 400.0]
    rig.queue.remove(rig.queue.view().entries[0].id)
    rig.queue.proceed()
    rig.over()
    assert rig.ran() == [400.0, 400.0, "read", 200.0, "read"]
