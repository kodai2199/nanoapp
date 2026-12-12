"""Helpers for the tests that run list and optional roles through real workers.

A rig over a composed bench, and the
fixture that waits for every worker process to be gone.
"""

import sys
import threading
from pathlib import Path

from core_support.runner import Rig
from nanoapp_core import bench
from nanoapp_core.runner import Runner, RunSettings

TESTS = Path(__file__).resolve().parents[1]
REAL_PLUGINS = TESTS.parents[2] / "plugins"
TEST_PLUGINS = TESTS / "plugins"
ENV = {"offline": True, "python": sys.executable}
WAIT = 20.0


class BenchRig(Rig):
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
