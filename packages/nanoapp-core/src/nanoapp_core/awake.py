"""Keeping the PC awake while a run goes, and noticing that it slept anyway.

Each system gets what it offers and nothing is installed: Windows
`SetThreadExecutionState` (through ctypes), macOS a `caffeinate` child, Linux a
`systemd-inhibit` child. The system is asked not to sleep when idle; the screen may
still turn off or lock. A refusal is a sentence, never an exception: a run goes on
without the hold. Standard library only.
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
_GRACE = 0.3  # seconds a child gets to refuse (it exits at once when it does)
_STOP = 3.0  # seconds a child gets to end after terminate, then it is killed
_THREAD_WAIT = 5.0


class Hold(Protocol):
    """A request not to sleep that is in force until `release`."""

    def release(self) -> None:
        """Let the PC sleep again. Idempotent, never raises."""
        ...


def keep_awake(
    reason: str,
    *,
    system: str | None = None,
    spawn=subprocess.Popen,
    windll=None,
) -> tuple[Hold | None, str | None]:
    """Ask the system not to sleep when idle: `(hold, None)` or `(None, why not)`.

    `reason` is the sentence the system shows in its list of inhibitors. `system` is
    "linux", "windows" or "macos" (default: this one); `spawn` starts a child process
    (as `subprocess.Popen`) and `windll` stands for `ctypes.windll`, both for tests.
    Never raises.
    """
    try:
        name = system or current_system()
        if name == "windows":
            return _windows(windll)
        if name == "macos":
            argv = ["caffeinate", "-i", "-w", str(os.getpid())]
            return _child("caffeinate", argv, spawn)
        if name == "linux":
            binary = shutil.which("systemd-inhibit")
            if binary is None:
                return None, "systemd-inhibit was not found on this PC"
            argv = [
                binary,
                "--what=sleep:idle",
                "--who=NanoApp",
                f"--why={reason}",
                "--mode=block",
                # holds the lock until its input closes: the pipe ends it if we die
                "cat",
            ]
            return _child("systemd-inhibit", argv, spawn)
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

    def hold() -> None:  # the flag belongs to this thread, so this thread stays alive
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
        thread.join(_THREAD_WAIT)

    return _Release(release), None


# macOS and Linux: a child that holds the lock


def _child(name: str, argv: list[str], spawn) -> tuple[Hold | None, str | None]:
    try:
        proc = spawn(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except Exception as error:
        return None, f"{name} could not be started: {error}"
    try:
        code = proc.wait(timeout=_GRACE)
    except subprocess.TimeoutExpired:
        pass  # still there: the system agreed
    except Exception as error:
        _end(proc)
        return None, f"{name}: {error}"
    else:
        text = _last_line(proc)
        _end(proc)
        return None, f"{name} refused (exit {code})" + (f": {text}" if text else "")
    hold = _Release(lambda: _end(proc))
    atexit.register(hold.release)  # a child never outlives us
    return hold, None


def _last_line(proc) -> str:
    try:
        data = proc.stderr.read()
        text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return lines[-1][:200] if lines else ""
    except Exception:
        return ""


def _end(proc) -> None:
    """Close, terminate, and if need be kill the child; never raises."""
    try:
        proc.stdin.close()
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=_STOP)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=_STOP)
        except Exception:
            pass
    except Exception:
        pass
    try:
        proc.stderr.close()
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
