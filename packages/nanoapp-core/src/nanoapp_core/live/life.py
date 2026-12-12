"""Where the bench is in its life: not open, open, closing, closed."""

import threading

from nanoapp_core.errors import Refused
from nanoapp_core.live.views import NotSafe
from nanoapp_sdk.problem import Problem


class Lifecycle:
    """The flags of opening and closing, and the answer a close gave.

    Every action asks it first (`check_open`). It owns its flags; the bench's lock (passed in,
    held by the callers that need an answer to stay true) guards them.
    """

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self._opened = False
        self._open_done = threading.Event()
        self._closing = False
        self._closed = False
        self._closed_event = threading.Event()
        self._result: tuple[NotSafe, ...] | None = None
        self._close_error: BaseException | None = None

    @property
    def opened(self) -> bool:
        """`open()` was called."""
        return self._opened

    @property
    def closing(self) -> bool:
        """A `close()` has begun."""
        return self._closing

    def begin_open(self) -> None:
        """Take the one opening; refused when the bench is open or closed already."""
        with self._lock:
            if self._opened or self._closing:
                raise RuntimeError("the bench is open or closed already")
            self._opened = True

    def end_open(self) -> None:
        """The opening is over (actions are allowed from here)."""
        self._open_done.set()

    def wait_open(self, seconds: float) -> None:
        """Wait for the opening to end."""
        self._open_done.wait(seconds)

    def check_open(self) -> None:
        """Refuse "closed" unless the bench is open and not closing."""
        if (
            self._closing
            or self._closed
            or not self._opened
            or not self._open_done.is_set()
        ):
            raise Refused(Problem("closed"))

    def claim_close(self, *, in_run: bool) -> str:
        """Take the closing: "done" (it has an answer), "waiting" (another is closing) or
        "claimed" (the caller closes). Refused "in-run" for a first close during a run."""
        with self._lock:
            if self._result is not None:
                return "done"
            if in_run and not self._closing:
                raise Refused(Problem("in-run"))  # the caller ends the run first
            waiter = self._closing
            self._closing = True
        return "waiting" if waiter else "claimed"

    def wait_closed(self, seconds: float) -> None:
        """Wait for the closing in progress to end."""
        self._closed_event.wait(seconds)

    def finish(
        self, report: tuple[NotSafe, ...], error: Exception | None = None
    ) -> tuple[NotSafe, ...]:
        """Keep the closing's answer (or its error) for every later `close()`."""
        if error is not None:
            self._close_error = error
        self._result = report
        self._closed = True
        self._closed_event.set()
        return report

    def answer(self) -> tuple[NotSafe, ...]:
        """What the closing answered; raises the error it raised."""
        if self._close_error is not None:
            raise self._close_error
        assert self._result is not None
        return self._result

    @property
    def answered(self) -> bool:
        """The closing has its answer."""
        return self._result is not None
