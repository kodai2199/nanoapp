"""Helpers for the tests that run list and optional roles through real workers.

A rig over a composed bench, and the
fixture that waits for every worker process to be gone.
"""

import sys
import threading
from pathlib import Path

from core_support.runner import RunnerRig
from nanoapp_core import bench, plugins
from nanoapp_core.runcontrol import Request
from nanoapp_core.runner import Runner, RunSettings

TESTS = Path(__file__).resolve().parents[1]
REAL_PLUGINS = TESTS.parents[2] / "plugins"
TEST_PLUGINS = TESTS / "plugins"
ENV = {"offline": True, "python": sys.executable}
WAIT = 20.0
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


class BenchRig(RunnerRig):
    """A runner over a bench that is already composed."""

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
    """The bench for `{name: Instrument}` and `{role: ProjectRole}`."""
    return bench.compose(instrument_list, bench.ProjectBench(project)).bench


def lockin(**keys):
    keys = {"check_every": 0.0, "connect_timeout": 5.0, **keys}
    return bench.Instrument("lockin1", "sim-lock-in", "SIM830::1", {}, {}, **keys)


def found(*folders, only=None):
    return [p for p in plugins.find(list(folders)) if only is None or p.name in only]


def lockin_plugins():
    """The test and first-party plugins the lock-in sweep needs."""
    return found(TEST_PLUGINS, REAL_PLUGINS, only=("lockin-sweep", "sim-lock-in"))


def sweep(roles=None, **values):
    """A request for the lock-in sweep, quick enough for a test."""
    return Request(SWEEP, {"tau": 0.01, **values}, roles=roles)
