"""What the runner's tests share: a rig over a real runner, recording its events, and the instruments
that goes with it."""

import os
import sys
import threading
from pathlib import Path

import pytest

from nanoapp_core import instrument_files
from nanoapp_core.runner import Runner, RunSettings

TESTS = Path(__file__).resolve().parents[1]
REPO = TESTS.parents[2]
PLUGINS = TESTS / "plugins"
REAL_PLUGINS = REPO / "plugins"
WAIT = 10.0
ENV = {"offline": True, "python": sys.executable}
LIMITS = {"max_voltage": 10, "max_step": 0.5}
SLOW = {"max_voltage": 30, "max_step": 0.1, "step_delay": 0.02}
ROLES = {"gate": "m:a", "drain": "m:b", "inst": "m"}

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")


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


def instruments_data(tmp_path, limits=LIMITS, roles=None, extra=None, **instrument):
    meter = {
        "plugin": "file-source-meter",
        "address": str(tmp_path / "m"),
        "connect_timeout": 30,  # a slow runner is not a lost instrument
        "check_every": 0,
        "limits": limits,
        **instrument,
    }
    return {
        "instruments": {"m": meter, **(extra or {})},
        "roles": ROLES if roles is None else roles,
    }


class RunnerRig:
    """A runner over file meters, recording every event."""

    def __init__(self, data, pids, folders=(PLUGINS,), hook=None, **settings):
        self.events = []
        self._hook = hook
        self.pids = pids
        self._cond = threading.Condition()
        self.runner = Runner(
            list(folders),
            instrument_files.parse(data),
            on_event=self._on_event,
            settings=RunSettings(env={**ENV, **settings.pop("env", {})}, **settings),
        )

    def _on_event(self, event):
        with self._cond:
            self.events.append(event)
            self._cond.notify_all()
        if self._hook is not None:
            self._hook(event)

    def wait_for(self, predicate, timeout=WAIT):
        with self._cond:
            return self._cond.wait_for(lambda: predicate(list(self.events)), timeout)

    def wait_event(self, kind, timeout=WAIT, **data):
        def found(events):
            return any(matches(e, kind, data) for e in events)

        assert self.wait_for(found, timeout), f"no {kind} event {data}"
        with self._cond:
            return next(e for e in self.events if matches(e, kind, data))

    def of_kind(self, kind):
        with self._cond:
            return [e for e in self.events if e.kind == kind]

    def points(self):
        """The points as dev mode gives them: without the ``elapsed`` the SDK adds."""
        return [
            {k: v for k, v in p.items() if k != "elapsed"}
            for e in self.of_kind("points")
            for p in e.data["points"]
        ]

    def states(self, run=None):
        return [
            e.data["state"] for e in self.of_kind("run") if run is None or e.run == run
        ]

    def logs(self, source=None):
        return [
            e.data["text"]
            for e in self.of_kind("log")
            if source is None or e.data["source"] == source
        ]

    def count_points(self):
        return len(self.points())

    def wait_final(self, run=None, timeout=WAIT):
        """Wait until the listener has been given the run's final state: the runner
        delivers events on its own thread, so a run can be over (`wait()` returns, a
        failed `start()` raises) before the last event has reached `events`."""

        def final(events):
            return any(
                e.kind == "run"
                and e.data["state"] in ("done", "stopped", "failed")
                and (run is None or e.run == run)
                for e in events
            )

        assert self.wait_for(final, timeout), "the final run event was not delivered"

    def finish(self, timeout=20.0, final_event=True):
        """The run's result, once its final event has been delivered too (not for a run
        whose state machine was broken on purpose: it says no final state)."""
        result = self.runner.wait(timeout)
        assert result is not None, "the run did not end"
        if final_event:
            self.wait_final(result.run)  # in order: all earlier events are in too
        return result

    def run(self, experiment, params=None, **kwargs):
        self.runner.start(experiment, params, **kwargs)
        return self.finish()

    def experiment_pids(self):
        return [pid for name, pid in self.pids if name == "experiment"]


def matches(event, kind, data):
    return event.kind == kind and all(
        event.data.get(key) == value for key, value in data.items()
    )


def exp(name):
    return f"scenarios:scenarios:{name}"


def steps_within(voltages, largest):
    last = {"a": 0.0, "b": 0.0}
    for channel, volts in voltages:
        if abs(volts - last[channel]) > largest + 1e-9:
            return False
        last[channel] = volts
    return True
