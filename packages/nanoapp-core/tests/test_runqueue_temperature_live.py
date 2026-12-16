"""A series over the instruments' temperature, on a real worker (M8.1 R6, P5): a simulated
cryostat, and a test `temperature` plugin standing in for the first-party one, which waits a
real minute. Set temperature precedes each step, a failure holds the queue and the step's
run waits, and the controller stays kept through all of it. Events, never fixed sleeps."""

import pytest

from nanoapp_core import instrument_files, environments, plugins, runcontrol
from nanoapp_core import runner as runner_module
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunState

from core_support import runcontrol_rig
from core_support.lend import until
from core_support.live import ENV, PLUGINS, REPO, WAIT, project
from core_support.runcontrol_rig import Bundle, FakeAwake

COLD = {"max_temperature": 400.0, "max_rate": 6000.0}  # a set point in one step
RUNS_WAIT = 3 * WAIT


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.02)


class Rig:
    """A control and a queue on a set of instruments with a simulated cryostat as `controller`."""

    def __init__(self, make_rig, tmp_path, monkeypatch):
        # the test plugin first: it is `temperature`, the first-party one a duplicate
        roots = [PLUGINS.parent / "temperature_plugins", REPO / "plugins"]
        monkeypatch.setattr(runcontrol_rig, "FOLDERS", roots)
        # only what the series uses: a first-party VISA plugin (keithley, ...) needs packages that
        # an offline build cannot fetch
        found = [
            p for p in plugins.find(roots) if p.name in ("temperature", "sim-cryostat")
        ]
        for plugin in found:  # built here, so no run is told "preparing"
            environments.ensure(plugin.name, plugin.folder, **ENV)
        cryostat = instrument_files.Instrument(
            "cryo", "sim-cryostat", "CRYO::0", {}, {}, check_every=0.0
        )
        self.instruments = make_rig(
            instruments=[cryostat],
            roles=project(controller=("cryo:sample", COLD)),
            simulated=True,
            plugins_=found,
        ).open()
        self.instruments.connected("cryo")
        self.instruments.wait_until(
            lambda v: self.instruments.role("controller").readings[0].value is not None,
            what="a reading",
        )
        self.control = Bundle(self.instruments, tmp_path, monkeypatch)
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
        until(
            lambda: not self.instruments.view().lent,
            "the instruments to be free",
            RUNS_WAIT,
        )

    def kept(self):
        """The kept temperature, as the instruments read it (the simulation never lands exactly)."""
        kept = self.instruments.role("controller").kept
        return kept and (round(kept[0]), kept[1])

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
    assert rig.kept() == (200, "K")  # kept through the step and after the series


def test_a_set_temperature_that_fails_holds_the_queue_and_the_steps_run_waits(rig):
    rig.queue.add_series(Request(rig.read, {}), "temperature", "100; 400; 200")
    rig.queue.run()
    held = rig.held()
    assert held.code == "held-failed" and "79.2 K" in held.facts["error"]
    assert rig.ran() == [100.0, "read", 400.0]  # the read of step 2 did not start
    # a held queue leaves the controller where it is: no safe state walks it away
    rig.instruments.wait_until(
        lambda v: round(rig.instruments.role("controller").readings[0].value) == 400,
        what="the controller to stay at its set point",
    )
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
