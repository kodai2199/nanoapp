"""Keeping the PC awake: every system and every failure with fakes, and one real call."""

from __future__ import annotations

import io
import os
import subprocess
import sys

import pytest
from nanoapp_core import awake
from nanoapp_core.awake import SleepWatch, keep_awake


class FakeProc:
    """A child process: alive until it is told to end, or already gone with a code."""

    def __init__(self, argv, code=None, error=b"", **kw) -> None:
        self.argv, self.kw = argv, kw
        self.code = code
        self.stdin = io.BytesIO()
        self.stderr = io.BytesIO(error)
        self.terminated = self.killed = False
        self.stubborn = False

    def wait(self, timeout=None):
        if self.code is None and not (self.terminated and not self.stubborn):
            if not self.killed:
                raise subprocess.TimeoutExpired(self.argv, timeout)
        return self.code if self.code is not None else -15

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True


class Spawner:
    def __init__(self, **kw) -> None:
        self.kw, self.made = kw, []

    def __call__(self, argv, **kw) -> FakeProc:
        proc = FakeProc(argv, **self.kw, **kw)
        self.made.append(proc)
        return proc


class FakeKernel:
    def __init__(self, result=1) -> None:
        self.result, self.calls = result, []
        self.threads = []

    def SetThreadExecutionState(self, flags):
        import threading

        self.calls.append(flags)
        self.threads.append(threading.get_ident())
        return self.result


class FakeWindll:
    def __init__(self, kernel) -> None:
        self.kernel32 = kernel


@pytest.fixture(autouse=True)
def no_exit_hooks(monkeypatch):
    monkeypatch.setattr(awake.atexit, "register", lambda *a, **k: None)


def test_windows_sets_the_flag_on_a_thread_that_stays_and_clears_it() -> None:
    kernel = FakeKernel()
    hold, why = keep_awake("a run", system="windows", windll=FakeWindll(kernel))
    assert why is None and hold is not None
    assert kernel.calls == [0x80000001]
    hold.release()
    assert kernel.calls == [0x80000001, 0x80000000]
    assert len(set(kernel.threads)) == 1  # the same thread set it and cleared it
    hold.release()  # twice is fine
    assert len(kernel.calls) == 2


def test_windows_refusing_is_a_reason() -> None:
    kernel = FakeKernel(result=0)
    hold, why = keep_awake("r", system="windows", windll=FakeWindll(kernel))
    assert hold is None and "returned 0" in why
    assert kernel.calls == [0x80000001]  # nothing to clear


def test_windows_call_raising_is_a_reason() -> None:
    class Broken:
        def SetThreadExecutionState(self, flags):
            raise OSError("no power api")

    hold, why = keep_awake("r", system="windows", windll=FakeWindll(Broken()))
    assert hold is None and "no power api" in why


def test_macos_starts_caffeinate_on_our_pid_and_kills_it_on_release() -> None:
    spawn = Spawner()
    hold, why = keep_awake("r", system="macos", spawn=spawn)
    assert why is None
    (proc,) = spawn.made
    assert proc.argv == ["caffeinate", "-i", "-w", str(os.getpid())]
    assert "-d" not in proc.argv  # the screen may still turn off
    assert not proc.terminated
    hold.release()
    assert proc.terminated and proc.stdin.closed
    hold.release()  # twice is fine


def test_macos_caffeinate_missing_or_refusing_is_a_reason() -> None:
    def missing(argv, **kw):
        raise FileNotFoundError("caffeinate")

    hold, why = keep_awake("r", system="macos", spawn=missing)
    assert hold is None and "caffeinate" in why
    hold, why = keep_awake("r", system="macos", spawn=Spawner(code=1, error=b"bad\n"))
    assert hold is None and "refused" in why and "bad" in why


def test_linux_starts_systemd_inhibit_for_sleep_and_idle(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: f"/usr/bin/{name}")
    spawn = Spawner()
    hold, why = keep_awake("A run is going", system="linux", spawn=spawn)
    assert why is None
    (proc,) = spawn.made
    assert proc.argv[0] == "/usr/bin/systemd-inhibit"
    assert "--what=sleep:idle" in proc.argv
    assert "--who=NanoApp" in proc.argv
    assert "--why=A run is going" in proc.argv
    assert "--mode=block" in proc.argv
    assert not any("display" in part or "idle:" in part for part in proc.argv)
    hold.release()
    assert proc.terminated


def test_linux_without_the_binary_says_so(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: None)
    spawn = Spawner()
    hold, why = keep_awake("r", system="linux", spawn=spawn)
    assert hold is None and "systemd-inhibit" in why and "not found" in why
    assert spawn.made == []


def test_linux_refusal_gives_what_the_tool_said(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/bin/x")
    spawn = Spawner(code=1, error=b"first\nFailed to inhibit: no bus\n")
    hold, why = keep_awake("r", system="linux", spawn=spawn)
    assert hold is None and "no bus" in why


def test_a_spawn_that_raises_is_a_reason(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/bin/x")

    def broken(argv, **kw):
        raise PermissionError("not allowed")

    hold, why = keep_awake("r", system="linux", spawn=broken)
    assert hold is None and "not allowed" in why


def test_a_child_that_will_not_end_is_killed(monkeypatch) -> None:
    monkeypatch.setattr(awake, "_STOP", 0.01)
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    (proc,) = spawn.made
    proc.stubborn = True
    hold.release()
    assert proc.terminated and proc.killed


def test_a_child_that_cannot_be_ended_does_not_raise() -> None:
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    (proc,) = spawn.made

    def boom():
        raise OSError("gone")

    proc.terminate = boom
    hold.release()  # never raises


def test_an_unknown_system_is_a_reason() -> None:
    hold, why = keep_awake("r", system="plan9")
    assert hold is None and "plan9" in why


def test_the_child_is_ended_at_exit(monkeypatch) -> None:
    registered = []
    monkeypatch.setattr(awake.atexit, "register", lambda f, *a: registered.append(f))
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    assert registered == [hold.release]


# the sleep watch


class Clocks:
    def __init__(self) -> None:
        self.wall = self.mono = 1000.0


def watch(clocks, slack=5.0) -> SleepWatch:
    return SleepWatch(wall=lambda: clocks.wall, mono=lambda: clocks.mono, slack=slack)


def test_no_sleep_when_both_clocks_agree() -> None:
    c = Clocks()
    w = watch(c)
    c.wall += 10.0
    c.mono += 10.0
    assert w.slept() is None


def test_a_sleep_is_the_gap_between_the_clocks_once() -> None:
    c = Clocks()
    w = watch(c)
    c.wall += 730.0
    c.mono += 10.0
    assert w.slept() == pytest.approx(720.0)
    c.wall += 1.0
    c.mono += 1.0
    assert w.slept() is None  # it is told once


def test_a_gap_within_the_slack_is_not_a_sleep() -> None:
    c = Clocks()
    w = watch(c, slack=5.0)
    c.wall += 14.9
    c.mono += 10.0
    assert w.slept() is None


def test_a_clock_that_fails_gives_none() -> None:
    def boom() -> float:
        raise OSError("no clock")

    w = SleepWatch(wall=boom, mono=lambda: 1.0)
    assert w.slept() is None


def test_the_real_clocks_see_no_sleep_in_a_moment() -> None:
    assert SleepWatch().slept() is None


def test_the_real_keep_awake_does_not_fail() -> None:
    made: list[subprocess.Popen] = []

    def spawn(argv, **kw):
        proc = subprocess.Popen(argv, **kw)
        made.append(proc)
        return proc

    hold, why = keep_awake("NanoApp test", spawn=spawn)
    try:
        assert (hold is None) != (why is None)
        if hold is None:
            assert isinstance(why, str) and why
    finally:
        if hold is not None:
            hold.release()
    for proc in made:  # no child is left
        assert proc.poll() is not None, f"{proc.args} still runs on {sys.platform}"
