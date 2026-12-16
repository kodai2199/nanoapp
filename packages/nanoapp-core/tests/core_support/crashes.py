"""What the crash tests share: a set of instruments slow enough to be interrupted, and the checks that a
killed or hung worker leaves the instruments safe."""

import os
import signal
import subprocess
import sys
import time

from core_support.runner import SLOW, alive, instruments_data, exp

WAIT = 15.0
ZERO = {"a": 0.0, "b": 0.0}
LONG = {"stop": 20, "step": 1}


def force_kill(pid):
    """Clean-up for a failed test, so a leftover worker does not outlive the suite."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
        )
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def wait_gone(pids, timeout=WAIT):
    deadline = time.monotonic() + timeout
    while any(alive(pid) for pid in pids):
        assert time.monotonic() < deadline, "a worker process still running"
        time.sleep(0.02)


def instruments(tmp_path, roles=None, second=False, **instrument):
    """A set of instruments over file meters ``m`` (and ``n``), slow enough to be interrupted."""
    extra = {}
    if second:
        extra["n"] = {
            "plugin": "file-source-meter",
            "address": str(tmp_path / "n"),
            "connect_timeout": 30,  # a slow runner is not a lost instrument
            "check_every": 0,
            "limits": SLOW,
        }
    # Short, so a hung call is found quickly; not so short that a loaded runner misses the
    # restarted driver's first answers (its 'safe') and the test sees a second hang.
    instrument.setdefault("call_timeout", 2.0)
    if second and roles is None:
        roles = {"gate": "m:a", "drain": "m:b", "inst": "n"}
    return instruments_data(
        tmp_path, limits=SLOW, roles=roles, extra=extra, **instrument
    )


def driver_pid(rig, name="m"):
    (pid,) = [p for n, p in rig.pids if n == name and alive(p)]
    return pid


def start_slow(rig, params=LONG, **kwargs):
    run = rig.runner.start(exp("sweep"), params, **kwargs)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    return run


def core_logs(rig):
    return rig.logs("core")


def assert_safe_story(rig, name="m"):
    logs = core_logs(rig)
    assert any(t.startswith(f"{name} stopped answering: ") for t in logs), logs
    assert f"{name} was started again and reconnected" in logs, logs
    assert f"{name} is at its safe state" in logs, logs
