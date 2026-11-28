"""Stop, Pause and Resume of one run. Shared by the dev mode and, in M2, the worker."""

from __future__ import annotations

import time

monotonic = time.monotonic  # looked up at each use, so a test can replace it
POLL = 0.05  # longest real wait before the clock and the flags are read again


class Control:
    """The flags of one run. Safe to call from another thread than the run's."""

    def request_stop(self) -> None:
        """Ask the run to end at its next checkpoint. Also ends a pause."""
        raise NotImplementedError

    def request_pause(self) -> None:
        raise NotImplementedError

    def request_resume(self) -> None:
        raise NotImplementedError

    @property
    def stop_requested(self) -> bool:
        raise NotImplementedError

    def checkpoint(self) -> None:
        """Hold while paused; raise ``Aborted`` once Stop is requested.

        After ``disarm`` it returns at once, whatever the flags.
        """
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:
        """Wait ``seconds`` of ``monotonic`` time, as a checkpoint throughout.

        Stop cuts the wait short with ``Aborted``. Pause stops the clock: time spent
        paused does not count, and the rest is waited after Resume. Never waits more
        than ``POLL`` real seconds without reading the clock and the flags again.
        After ``disarm`` it simply waits. A negative ``seconds`` is a ``ValueError``.
        """
        raise NotImplementedError

    def wait_until_held(self, timeout: float | None = None) -> bool:
        """Block until the run is holding at a checkpoint because of Pause.

        Returns True once it holds, False if ``timeout`` real seconds pass first or the
        run is over (see ``finish``).
        """
        raise NotImplementedError

    def disarm(self) -> None:
        """From now on checkpoints pass and sleeps are plain: the safe-state phase."""
        raise NotImplementedError

    def finish(self) -> None:
        """The run is over: wake anyone in ``wait_until_held``."""
        raise NotImplementedError
