"""Stop, Pause and Resume of one run. Shared by the dev mode and, in M2, the worker."""

from __future__ import annotations

import threading
import time

from nanoapp_sdk.errors import Aborted

monotonic = time.monotonic  # looked up at each use, so a test can replace it
POLL = 0.05  # longest real wait before the clock and the flags are read again


class Control:
    """The flags of one run. Safe to call from another thread than the run's.

    Every flag lives under one lock, and the run waits on it, so a request from
    another thread is seen at once. The clock is ``monotonic`` of this module, read at
    each use, so a test may replace it.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._stop = False
        self._pause_requested = False  # Pause asked, not yet resumed
        self._paused = False  # the run is waiting inside a checkpoint because of Pause
        self._disarmed = False
        self._finished = False
        self._resumes = 0  # how many times Resume was requested
        self._noted = 0  # the last of those the paused run has taken note of

    def request_stop(self) -> None:
        """Ask the run to end at its next checkpoint. Also ends a pause."""
        with self._cond:
            self._stop = True
            self._cond.notify_all()

    def request_pause(self) -> None:
        """Ask the run to pause at its next checkpoint."""
        with self._cond:
            self._pause_requested = True
            self._cond.notify_all()

    def request_resume(self) -> None:
        """Let a paused run go on. Returns once the run has noted it, or at once if none is paused.

        A sleeping run has then read the clock again, so the time spent paused is
        already left out when this returns.
        """
        with self._cond:
            self._pause_requested = False
            self._resumes += 1
            mine = self._resumes
            self._cond.notify_all()
            while self._paused and self._noted < mine and not self._finished:
                self._cond.wait(POLL)

    @property
    def stop_requested(self) -> bool:
        with self._cond:
            return self._stop

    def checkpoint(self) -> None:
        """Wait here while paused; raise ``Aborted`` once Stop is requested.

        After ``disarm`` it returns at once, whatever the flags.
        """
        with self._cond:
            self._pass()

    def sleep(self, seconds: float) -> None:
        """Wait ``seconds`` of ``monotonic`` time, as a checkpoint throughout.

        Stop cuts the wait short with ``Aborted``. Pause stops the clock: time spent
        paused does not count, and the rest is waited after Resume. Never waits more
        than ``POLL`` real seconds without reading the clock and the flags again.
        After ``disarm`` it simply waits. A negative ``seconds`` is a ``ValueError``.

        On seeing Pause the run reads the clock once more, still under the lock: time up
        to that instant counts and nothing after it.
        """
        if seconds < 0:
            raise ValueError(
                f"cannot wait {seconds} seconds; a wait cannot be negative"
            )
        with self._cond:
            remaining = float(seconds)
            last = monotonic()
            while True:
                now = monotonic()
                remaining -= now - last
                last = now
                last = self._pass(now)
                if remaining <= 0:
                    return
                self._cond.wait(min(remaining, POLL))

    def wait_until_paused(self, timeout: float | None = None) -> bool:
        """Block until the run is paused at a checkpoint.

        Returns True once it is paused, False if ``timeout`` real seconds pass first or the
        run is over (see ``finish``).
        """
        with self._cond:
            self._cond.wait_for(lambda: self._paused or self._finished, timeout)
            return self._paused

    def wait_paused_change(self, was: bool, timeout: float | None = None) -> bool:
        """Block until whether the run is paused differs from ``was``.

        Returns the state at that moment: also when ``timeout`` real seconds pass or the
        run is over (see ``finish``), so the caller compares it with ``was``. The worker
        uses it to tell the app core when Pause took effect.
        """
        with self._cond:
            self._cond.wait_for(lambda: self._paused != was or self._finished, timeout)
            return self._paused

    def disarm(self) -> None:
        """From now on checkpoints pass and sleeps are plain: the safe-state phase."""
        with self._cond:
            self._disarmed = True
            self._cond.notify_all()

    def finish(self) -> None:
        """The run is over: wake anyone in ``wait_until_paused``."""
        with self._cond:
            self._finished = True
            self._cond.notify_all()

    def _pass(self, now: float | None = None) -> float | None:
        """Act on the flags; the lock is held. Returns the clock as read after a pause."""
        if self._disarmed:
            return now
        if self._stop:
            raise Aborted()
        if not self._pause_requested:
            return now
        self._paused = True
        self._cond.notify_all()
        resumes = self._resumes
        try:
            while (
                self._pause_requested
                and self._resumes == resumes
                and not self._stop
                and not self._disarmed
            ):
                self._cond.wait(POLL)
            now = monotonic()  # after seeing the flag, before saying so
        finally:
            self._noted = self._resumes
            self._paused = False
            self._cond.notify_all()
        if self._stop and not self._disarmed:
            raise Aborted()
        return now
