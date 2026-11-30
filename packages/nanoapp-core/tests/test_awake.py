"""Keeping the PC awake: system and failure fakes, a watcher, and one real call."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import textwrap
import threading
import time
import types

import pytest
from nanoapp_core import awake
from nanoapp_core.awake import SleepWatch, keep_awake

WATCHER = "keep-awake-watch"


def watchers() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name in (WATCHER, "keep-awake")]


class FakeProc:
    """A child process: alive until it is told to end, or already gone with `code`."""

    def __init__(self, argv, code=None, error=b"", **kw) -> None:
        self.argv, self.kw, self.code = argv, kw, code
        self.exited = threading.Event()
        self.stdin = io.BytesIO()
        self.stderr = io.BytesIO(error)
        self.terminated = self.killed = False
        self.stubborn = False
        self.waiters: list[int] = []
        if code is not None:
            self.exited.set()

    def poll(self):
        return self.code if self.exited.is_set() else None

    def wait(self, timeout=None):
        self.waiters.append(threading.get_ident())
        if not self.exited.wait(timeout):
            raise subprocess.TimeoutExpired(self.argv, timeout)
        return self.code

    def die(self, code, error=None) -> None:
        if error is not None:
            self.stderr = io.BytesIO(error)
        self.code = code
        self.exited.set()

    def terminate(self) -> None:
        self.terminated = True
        if not self.stubborn:
            self.die(-15)

    def kill(self) -> None:
        self.killed = True
        self.die(-9)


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
        self.calls.append(flags)
        self.threads.append(threading.get_ident())
        return self.result


class FakeWindll:
    def __init__(self, kernel) -> None:
        self.kernel32 = kernel


@pytest.fixture(autouse=True)
def no_exit_hooks(monkeypatch):
    monkeypatch.setattr(awake.atexit, "register", lambda *a, **k: None)
    yield
    assert watchers() == []  # no thread is left behind by any test


# Windows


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


def test_windows_without_the_api_is_a_reason(monkeypatch) -> None:
    monkeypatch.delattr(awake.ctypes, "windll", raising=False)
    hold, why = keep_awake("r", system="windows")
    assert hold is None and "not available" in why


# macOS and Linux


def test_macos_starts_caffeinate_on_our_pid_and_ends_it_on_release() -> None:
    spawn = Spawner()
    hold, why = keep_awake("r", system="macos", spawn=spawn)
    assert why is None
    (proc,) = spawn.made
    assert proc.argv == ["caffeinate", "-i", "-w", str(os.getpid())]
    assert "-d" not in proc.argv  # the screen may still turn off
    assert not proc.terminated
    hold.release()
    assert proc.terminated and proc.stdin.closed
    assert proc.exited.is_set()
    hold.release()  # twice is fine


def test_a_child_gets_a_pipe_for_input_so_it_ends_when_we_die(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/usr/bin/" + name)
    for system in ("linux", "macos"):
        spawn = Spawner()
        hold, _ = keep_awake("r", system=system, spawn=spawn)
        assert spawn.made[0].kw["stdin"] == subprocess.PIPE
        assert spawn.made[0].kw["stderr"] == subprocess.PIPE
        hold.release()


def test_macos_caffeinate_missing_or_refusing_at_once_is_a_reason() -> None:
    def missing(argv, **kw):
        raise FileNotFoundError("caffeinate")

    hold, why = keep_awake("r", system="macos", spawn=missing)
    assert hold is None and "caffeinate" in why
    spawn = Spawner(code=1, error=b"bad\n")
    hold, why = keep_awake("r", system="macos", spawn=spawn)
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


def test_linux_refusal_at_once_gives_what_the_tool_said(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/bin/x")
    spawn = Spawner(code=1, error=b"first\nFailed to inhibit: no bus\n")
    hold, why = keep_awake("r", system="linux", spawn=spawn)
    assert hold is None and "no bus" in why


def test_a_child_that_dies_just_after_it_started_is_a_refusal_not_a_loss(
    monkeypatch,
) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/bin/x")
    lost: list[str] = []

    class Slow(FakeProc):
        """Still running at the first looks, gone at the third (logind said no)."""

        looks = 0

        def poll(self):
            self.looks += 1
            if self.looks == 3:
                self.die(1, b"Failed to inhibit: no session\n")
            return super().poll()

    def spawn(argv, **kw):
        return Slow(argv, **kw)

    for system in ("linux", "macos"):
        hold, why = keep_awake("r", system=system, spawn=spawn, on_lost=lost.append)
        assert hold is None
        assert "refused" in why and "no session" in why
    assert lost == []
    assert watchers() == []


def test_a_spawn_that_raises_is_a_reason(monkeypatch) -> None:
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/bin/x")

    def broken(argv, **kw):
        raise PermissionError("not allowed")

    hold, why = keep_awake("r", system="linux", spawn=broken)
    assert hold is None and "not allowed" in why


def test_an_unknown_system_is_a_reason() -> None:
    hold, why = keep_awake("r", system="plan9")
    assert hold is None and "plan9" in why


# never waits, and tells when the child is lost


def test_keep_awake_does_not_wait_for_the_child() -> None:
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    (proc,) = spawn.made
    assert threading.get_ident() not in proc.waiters  # only the watcher waits
    hold.release()


def test_a_child_that_ends_late_is_told_once_with_what_it_wrote() -> None:
    told: list[str] = []
    heard = threading.Event()

    def on_lost(sentence: str) -> None:
        told.append(sentence)
        heard.set()

    spawn = Spawner()
    hold, why = keep_awake("r", system="macos", spawn=spawn, on_lost=on_lost)
    assert why is None
    (proc,) = spawn.made
    proc.die(1, b"Failed to inhibit:\nlogind was slow\n")
    assert heard.wait(10)
    assert len(told) == 1
    assert "caffeinate" in told[0] and "exit 1" in told[0]
    assert "Failed to inhibit: logind was slow" in told[0]
    hold.release()  # after the loss: fine, and nothing is told again
    hold.release()
    assert len(told) == 1
    assert proc.stderr.closed and proc.stdin.closed


def test_a_child_killed_from_outside_is_told_without_stderr() -> None:
    heard = threading.Event()
    told: list[str] = []
    spawn = Spawner()
    hold, _ = keep_awake(
        "r",
        system="macos",
        spawn=spawn,
        on_lost=lambda s: (told.append(s), heard.set()),
    )
    spawn.made[0].die(-9)
    assert heard.wait(10)
    assert told[0].endswith("(exit -9)")
    hold.release()


def test_release_does_not_tell_that_the_child_was_lost() -> None:
    told: list[str] = []
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn, on_lost=told.append)
    hold.release()
    assert told == []


def test_a_lost_callback_that_raises_does_no_harm() -> None:
    spawn = Spawner()
    ran = threading.Event()

    def on_lost(sentence: str) -> None:
        ran.set()
        raise RuntimeError("boom")

    hold, _ = keep_awake("r", system="macos", spawn=spawn, on_lost=on_lost)
    spawn.made[0].die(1)
    assert ran.wait(10)
    hold.release()


def test_a_child_lost_without_a_callback_is_reaped() -> None:
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    (proc,) = spawn.made
    proc.die(1)
    for thread in watchers():
        thread.join(10)  # the watcher saw it end and finished
    assert watchers() == []
    hold.release()


def test_a_callback_may_release_the_hold() -> None:
    spawn = Spawner()
    holds: list = []
    done = threading.Event()

    def on_lost(sentence: str) -> None:
        holds[0].release()
        done.set()

    hold, _ = keep_awake("r", system="macos", spawn=spawn, on_lost=on_lost)
    holds.append(hold)
    spawn.made[0].die(1)
    assert done.wait(10)
    for thread in watchers():
        thread.join(10)


def test_a_child_that_will_not_end_is_killed_within_about_a_second() -> None:
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    (proc,) = spawn.made
    proc.stubborn = True
    began = time.monotonic()
    hold.release()
    assert proc.terminated and proc.killed
    assert time.monotonic() - began < 2.0
    assert watchers() == []


def test_a_child_that_cannot_be_ended_does_not_raise() -> None:
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    (proc,) = spawn.made

    def boom():
        raise OSError("gone")

    proc.terminate = boom
    proc.kill = boom
    proc.stubborn = True
    hold.release()  # never raises, and does not wait for ever
    proc.die(-9)  # the fake lets the watcher go
    for thread in watchers():
        thread.join(10)


def test_release_returns_even_if_the_windows_thread_is_stuck(monkeypatch) -> None:
    monkeypatch.setattr(awake, "_JOIN", 0.05)
    clear = threading.Event()

    class Stuck(FakeKernel):
        def SetThreadExecutionState(self, flags):
            if flags == 0x80000000:
                clear.wait(10)  # the clearing call never comes back
            return super().SetThreadExecutionState(flags)

    hold, _ = keep_awake("r", system="windows", windll=FakeWindll(Stuck()))
    hold.release()  # returns after the short wait
    clear.set()
    for thread in watchers():
        thread.join(10)


def test_the_hold_is_ended_at_exit_and_not_kept_after_release(monkeypatch) -> None:
    registered, removed = [], []
    monkeypatch.setattr(awake.atexit, "register", lambda f, *a: registered.append(f))
    monkeypatch.setattr(awake.atexit, "unregister", lambda f: removed.append(f))
    spawn = Spawner()
    hold, _ = keep_awake("r", system="macos", spawn=spawn)
    assert registered == [hold.release]
    hold.release()
    assert removed == [hold.release]


@pytest.mark.parametrize("hooks", [True, False])
def test_a_daemon_watcher_does_not_keep_the_interpreter_alive(hooks) -> None:
    code = textwrap.dedent(
        """
        import atexit, subprocess, sys, threading
        from nanoapp_core.awake import keep_awake
        if not {hooks}:
            atexit.register = lambda *a, **k: None  # nothing ends the child at exit

        class Proc:
            stdin = stderr = None
            def __init__(self, argv, **kw):
                self.exited = threading.Event()
            def poll(self):
                return None
            def wait(self, timeout=None):
                self.exited.wait(timeout)
                return 0
            def terminate(self):
                self.exited.set()
            kill = terminate

        hold, why = keep_awake("r", system="macos", spawn=Proc)
        assert hold is not None, why
        sys.exit(0)  # the hold is never released
        """
    ).format(hooks=hooks)
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr


# sleep watch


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
    assert w.slept() is None  # told once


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


def test_a_wall_clock_set_back_gives_none() -> None:
    c = Clocks()
    w = watch(c)
    c.wall -= 100.0
    c.mono += 1.0
    assert w.slept() is None


def test_the_real_clocks_see_no_sleep_in_a_moment() -> None:
    assert SleepWatch().slept() is None


def test_on_windows_a_missing_unbiased_clock_means_no_answer_for_ever(
    monkeypatch,
) -> None:
    monkeypatch.setattr(awake.sys, "platform", "win32")
    monkeypatch.setattr(awake, "_unbiased_clock", lambda: None)
    c = Clocks()
    w = SleepWatch(
        wall=lambda: c.wall
    )  # the default monotonic clock, replaced on Windows
    c.wall += 1000.0
    assert w.slept() is None
    c.wall += 1000.0
    assert w.slept() is None


def test_on_windows_the_unbiased_clock_replaces_the_monotonic_one(monkeypatch) -> None:
    monkeypatch.setattr(awake.sys, "platform", "win32")
    clock = {"now": 50.0}
    monkeypatch.setattr(awake, "_unbiased_clock", lambda: lambda: clock["now"])
    c = Clocks()
    w = SleepWatch(wall=lambda: c.wall)
    c.wall += 600.0
    clock["now"] += 10.0
    assert w.slept() == pytest.approx(590.0)


def test_the_unbiased_clock_reads_100_ns_ticks_and_fails_loudly(monkeypatch) -> None:
    calls = []

    def query(pointer):
        calls.append(pointer)
        return 1

    windll = types.SimpleNamespace(
        kernel32=types.SimpleNamespace(QueryUnbiasedInterruptTime=query)
    )
    monkeypatch.setattr(awake.ctypes, "windll", windll, raising=False)
    now = awake._unbiased_clock()
    assert now is not None and now() == 0.0 and len(calls) == 1
    windll.kernel32.QueryUnbiasedInterruptTime = lambda pointer: 0  # the call fails
    failing = awake._unbiased_clock()
    with pytest.raises(OSError):
        failing()
    monkeypatch.delattr(awake.ctypes, "windll")
    assert awake._unbiased_clock() is None


# the real call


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
