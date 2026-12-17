"""Helpers for the tests that run list and optional roles through real workers.

A rig over a composed instruments, and the
fixture that waits for every worker process to be gone.
"""

from core_support.rolespec import Role, RoleChannel, Roles
import sys
import threading
from pathlib import Path

from core_support import rolespec
from core_support.runner import RunnerRig
from nanoapp_core import instrument_files, plugins
from nanoapp_core.runcontrol import Request
from nanoapp_core import runner as runner_module
from nanoapp_core.runner import Runner, RunSettings

TESTS = Path(__file__).resolve().parents[1]
REAL_PLUGINS = TESTS.parents[2] / "plugins"
TEST_PLUGINS = TESTS / "plugins"
ENV = {"offline": True, "python": sys.executable}
WAIT = 20.0
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}
REF_LIMITS = {"max_frequency": 102000.0}
FOLDERS = (TEST_PLUGINS, REAL_PLUGINS)


class InstrumentsRig(RunnerRig):
    """A runner over a set of instruments that is already composed."""

    def __init__(self, built, pids, folders, protocols=None, **settings):
        self.protocols = protocols if protocols is not None else []
        self.events = []
        self._hook = None
        self.pids = pids
        self._cond = threading.Condition()
        self.runner = Runner(
            list(folders),
            built,
            on_event=self._on_event,
            settings=RunSettings(env={**ENV, **settings.pop("env", {})}, **settings),
        )


def compose(instrument_list, project):
    """The instruments for `{name: Instrument}` and `{role: ProjectRole}`."""
    return rolespec.compose(instrument_list, Roles(project)).instruments


def lockin(**keys):
    keys = {"check_every": 0.0, "connect_timeout": 30.0, **keys}
    return instrument_files.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, **keys
    )


def found(*folders, only=None):
    return [p for p in plugins.find(list(folders)) if only is None or p.name in only]


def lockin_plugins():
    """The test and first-party plugins the lock-in sweep needs."""
    return found(TEST_PLUGINS, REAL_PLUGINS, only=("lockin-sweep", "sim-lock-in"))


def sweep(roles=None, **values):
    """A request for the lock-in sweep, quick enough for a test."""
    return Request(SWEEP, {"tau": 0.01, **values}, roles=roles)


def ghost_rig(rig_for):
    """A lock-in sweep instruments whose second source is on an instrument this PC lacks."""
    instrument = instrument_files.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": Role("lockin1:ref", REF_LIMITS),
        "sources": Role(
            channels=(
                RoleChannel("lockin1:aux1", LIMITS),
                RoleChannel("ghost:aux2", LIMITS),
            )
        ),
    }
    built = compose({"lockin1": instrument}, roles)
    assert built.absent == {"sources[1]": "ghost"}
    return rig_for(built, FOLDERS, env={"offline": False})


def fake_run():
    """A runner with a made-up run: its notices can be sent by hand; `drain()` waits until
    every event queued so far reached `on_event`."""
    events = []
    drained = threading.Event()

    def on_event(event):
        if event.kind == "drained":
            drained.set()
        else:
            events.append(event)

    runner = Runner(
        [TEST_PLUGINS],
        compose({}, {}),
        on_event=on_event,
        settings=RunSettings(),
    )
    fake = runner_module._Run("r1", {}, [])
    # the runner's current run is the model's: let the model have this one, already over
    runner._remember(fake)
    for event in (
        runner_module.StartRequested(),
        runner_module.Reached(fake.id),
        runner_module.BodyEnded(fake.id, "done"),
        runner_module.MadeSafe(fake.id),
        runner_module.RecordClosed(fake.id),
    ):
        runner._actor.ask(event)
    runner._actor.send(runner_module.StartOver())

    def drain():
        drained.clear()
        runner._publish(runner_module.Event("drained", None, {}))
        assert drained.wait(10)

    drain()  # the changes of the setup are delivered, and not the test's business
    events.clear()
    return runner, fake, events, drain
