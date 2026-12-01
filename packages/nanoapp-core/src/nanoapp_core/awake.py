"""Keeping the PC awake while a run goes, and noticing that it slept anyway.

Each system gets what it offers and nothing is installed: Windows
`SetThreadExecutionState` (through ctypes), a macOS `caffeinate` child, a Linux
`systemd-inhibit` child. The system is asked not to sleep when idle; the screen may
still turn off or lock. A refusal is a sentence, never an exception: the run goes on
without a hold. A child that ends before the hold is released (the system refused late,
somebody killed it) is told to `on_lost` by a watcher thread. Standard library only.
"""

from __future__ import annotations

import atexit
import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Protocol

from nanoapp_core.plugins import current_system

__all__ = ["Hold", "SleepWatch", "keep_awake"]

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_STOP = 0.4  # seconds a child gets to end after terminate, then again after kill
_THREAD_WAIT = 5.0  # seconds the Windows thread gets to answer (it answers at once)
_JOIN = 0.8  # seconds release waits for the Windows thread
_EARLY = 0.2  # seconds a new child gets to refuse before it counts as holding
_EARLY_STEP = 0.01
_WATCHER = "keep-awake-watch"


class Hold(Protocol):
    """A request not to sleep, in force until `release`."""

    def release(self) -> None:
        """Let the PC sleep again. Idempotent, returns within about a second, never raises."""
        ...


def keep_awake(
    reason: str,
    *,
    on_lost: Callable[[str], None] | None = None,
    system: str | None = None,
    spawn=subprocess.Popen,
    windll=None,
) -> tuple[Hold | None, str | None]:
    """Ask the system not to sleep when idle: `(hold, None)` or `(None, why not)`.

    Windows returns as soon as the thread answers; on Linux and macOS the call waits up to
    0.2 s for a child that refuses at once, and tells that as the reason. `reason` is the sentence the system shows in its list of
    inhibitors. If the child ends before `release`, `on_lost(sentence)` is called once,
    from a watcher thread, with what the child wrote to stderr. `system` is "linux",
    "windows" or "macos" (default: this one); `spawn` starts the child (default
    `subprocess.Popen`) and `windll` stands in for `ctypes.windll`, both for tests.
    Never raises.
    """
    try:
        name = system or current_system()
        if name == "windows":
            return _windows(windll)
        if name == "macos":
            argv = ["caffeinate", "-i", "-w", str(os.getpid())]
            return _child("caffeinate", argv, spawn, on_lost)
        if name == "linux":
            binary = shutil.which("systemd-inhibit")
            if binary is None:
                return None, "systemd-inhibit not found on this PC"
            argv = [
                binary,
                "--what=sleep:idle",
                "--who=NanoApp",
                f"--why={reason}",
                "--mode=block",
                # holds the lock until its input closes: the pipe ends it if we die
                "cat",
            ]
            return _child("systemd-inhibit", argv, spawn, on_lost)
        return None, f"keeping the PC awake is not supported on {name}"
    except Exception as error:
        return None, f"{type(error).__name__}: {error}"


class _Release:
    """A hold made of one function that runs once."""

    def __init__(self, action: Callable[[], None]) -> None:
        self._action: Callable[[], None] | None = action
        self._lock = threading.Lock()

    def release(self) -> None:
        with self._lock:
            action, self._action = self._action, None
        if action is None:
            return
        try:
            action()
        except Exception:
            pass


# Windows


def _windows(windll) -> tuple[Hold | None, str | None]:
    """`SetThreadExecutionState` returns the previous state and 0 only when it fails."""
    if windll is None:
        windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None, "the Windows power API is not available"
    try:  # a 32-bit flag word: without this ctypes may refuse the high bit
        call = windll.kernel32.SetThreadExecutionState
        call.argtypes = [ctypes.c_uint32]
        call.restype = ctypes.c_uint32
    except Exception:
        pass
    kernel = windll.kernel32
    ready = threading.Event()
    stop = threading.Event()
    outcome: list = []

    def hold() -> None:  # the flag belongs to this thread, so the thread stays alive
        try:
            result = kernel.SetThreadExecutionState(
                _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED
            )
        except Exception as error:
            outcome.append(error)
            ready.set()
            return
        outcome.append(result)
        ready.set()
        if result:
            stop.wait()
            try:
                kernel.SetThreadExecutionState(_ES_CONTINUOUS)
            except Exception:
                pass

    thread = threading.Thread(target=hold, name="keep-awake", daemon=True)
    thread.start()
    if not ready.wait(_THREAD_WAIT):
        stop.set()
        return None, "Windows did not answer the request"
    (result,) = outcome
    if isinstance(result, Exception):
        return None, f"{type(result).__name__}: {result}"
    if not result:
        return None, "Windows refused (SetThreadExecutionState returned 0)"

    def release() -> None:
        stop.set()
        thread.join(_JOIN)

    return _Release(release), None


# macOS and Linux: a child that holds the lock


class _ChildHold:
    """A child process that holds the lock, and a thread that waits for it to end."""

    def __init__(self, name: str, proc, on_lost: Callable[[str], None] | None) -> None:
        self._name = name
        self._proc = proc
        self._on_lost = on_lost
        self._lock = threading.Lock()
        self._released = False
        self._watcher = threading.Thread(target=self._watch, name=_WATCHER, daemon=True)

    def start(self) -> None:
        self._watcher.start()

    def _watch(self) -> None:
        try:
            code = self._proc.wait()  # also reaps the child
        except Exception:
            return
        with self._lock:
            if self._released:
                return
            self._released = True  # lost: nothing is left to release
        atexit.unregister(self.release)
        _close(self._proc.stdin)  # lets a leftover `cat` end, so stderr reaches its end
        text = _stderr_text(self._proc)
        _close(self._proc.stderr)
        if self._on_lost is None:
            return
        sentence = f"{self._name} ended while the run was going (exit {code})"
        try:
            self._on_lost(sentence + (f": {text}" if text else ""))
        except Exception:
            pass

    def release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
        try:
            atexit.unregister(self.release)
        except Exception:
            pass
        proc = self._proc
        _close(proc.stdin)
        try:
            proc.terminate()
        except Exception:
            pass
        mine = self._watcher is threading.current_thread()
        if not mine and self._watcher.is_alive():
            self._watcher.join(_STOP)
            if self._watcher.is_alive():
                try:
                    proc.kill()
                except Exception:
                    pass
                self._watcher.join(_STOP)
        _close(proc.stderr)


def _child(
    name: str, argv: list[str], spawn, on_lost: Callable[[str], None] | None
) -> tuple[Hold | None, str | None]:
    try:
        proc = spawn(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError:
        return None, f"{name} not found on this PC"
    except Exception as error:
        return None, f"{name} could not be started: {error}"
    code = _early_exit(proc)
    if code is not None:  # gone already: refused at once
        text = _stderr_text(proc)
        _close(proc.stdin)
        _close(proc.stderr)
        return None, f"{name} refused (exit {code})" + (f": {text}" if text else "")
    hold = _ChildHold(name, proc, on_lost)
    try:
        hold.start()
    except Exception as error:  # no thread: do not leave a child nobody watches
        hold.release()
        return None, f"{name}: {error}"
    atexit.register(hold.release)  # the child never outlives us
    return hold, None


def _early_exit(proc) -> int | None:
    """The exit code if the child ends within `_EARLY` seconds of starting, else None.

    A system that refuses (no login session) ends the child a few milliseconds after it
    starts, which one `poll` right after `Popen` can miss.
    """
    deadline = time.monotonic() + _EARLY
    while True:
        try:
            code = proc.poll()
        except Exception:
            return None
        if code is not None or time.monotonic() >= deadline:
            return code
        time.sleep(_EARLY_STEP)


def _stderr_text(proc) -> str:
    """What the child wrote to stderr, on one line, at most 300 characters."""
    try:
        data = proc.stderr.read()
        text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
        return " ".join(text.split())[:300]
    except Exception:
        return ""


def _close(stream) -> None:
    try:
        stream.close()
    except Exception:
        pass


# noticing a sleep


def _unbiased_clock() -> Callable[[], float] | None:
    """Windows: seconds of interrupt time, which stops counting while the PC sleeps."""
    try:
        call = ctypes.windll.kernel32.QueryUnbiasedInterruptTime
        call.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
    except Exception:
        return None

    def now() -> float:
        ticks = ctypes.c_uint64()
        if not call(ctypes.byref(ticks)):
            raise OSError("QueryUnbiasedInterruptTime failed")
        return ticks.value / 1e7  # 100 ns units

    return now


class SleepWatch:
    """Tells how long the PC slept between two calls, by two clocks that disagree.

    The wall clock goes on while the PC sleeps; the monotonic clock stops in suspend on
    Linux and macOS. `time.monotonic` keeps counting through sleep on Windows, so there
    the default clock is `QueryUnbiasedInterruptTime` (through ctypes), which does not;
    if that is not available `slept` always returns None. A change of the wall clock by
    hand or by the network also shows as a sleep: it is a hint, not a proof.
    """

    def __init__(
        self,
        *,
        wall: Callable[[], float] = time.time,
        mono: Callable[[], float] = time.monotonic,
        slack: float = 5.0,
    ) -> None:
        self._broken = False
        if mono is time.monotonic and sys.platform.startswith("win"):
            unbiased = _unbiased_clock()
            if unbiased is None:
                self._broken = True
            else:
                mono = unbiased
        self._wall = wall
        self._mono = mono
        self._slack = slack
        self._last = self._now()

    def _now(self) -> tuple[float, float] | None:
        try:
            return self._wall(), self._mono()
        except Exception:
            return None

    def slept(self) -> float | None:
        """Seconds the PC slept since the last call (or since the start), else None."""
        now, last = self._now(), self._last
        self._last = now
        if self._broken or now is None or last is None:
            return None
        gap = (now[0] - last[0]) - (now[1] - last[1])
        return gap if gap > self._slack else None
