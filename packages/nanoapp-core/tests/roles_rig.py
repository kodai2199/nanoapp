"""Helpers for the tests that run list and optional roles through real workers.

Loaded by path (the tests do not import each other): a rig over a composed bench, and the
fixture that waits for every worker process to be gone.
"""

import importlib.util
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import bench, instruments
from nanoapp_core import runner as runner_module
from nanoapp_core.runner import Runner, RunSettings
from nanoapp_core.worker import WorkerProcess

HERE = Path(__file__).resolve().parent
REAL_PLUGINS = HERE.parents[2] / "plugins"
TEST_PLUGINS = HERE / "plugins"
ENV = {"offline": True, "python": sys.executable}
WAIT = 20.0

_spec = importlib.util.spec_from_file_location("runner_rig", HERE / "test_runner.py")
_runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_runner)
alive = _runner.alive


class BenchRig(_runner.Rig):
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


@pytest.fixture
def rig_for(monkeypatch):
    rigs, pids, protocols = [], [], []

    class Recorded(WorkerProcess):
        def start(self, hello_timeout=20.0):
            try:
                hello = super().start(hello_timeout)
                protocols.append((self.name, hello.protocol))
                return hello
            finally:
                if self.pid is not None:
                    pids.append((self.name, self.pid))

    monkeypatch.setattr(runner_module, "WorkerProcess", Recorded)
    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def build(built, folders, **settings):
        rig = BenchRig(built, pids, folders, protocols, **settings)
        rigs.append(rig)
        return rig

    yield build
    for rig in rigs:
        rig.runner.close()
    deadline = time.monotonic() + WAIT
    for _, pid in pids:
        while alive(pid):
            assert time.monotonic() < deadline, "a worker process still running"
            time.sleep(0.02)
