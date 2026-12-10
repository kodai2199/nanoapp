"""The bench's change notices: a version, the parts changed since the last call, and the thread that calls `on_change`."""

import threading
import time

from nanoapp_core.service import Service

_GAP = 0.05  # least time between two `on_change` calls: at most 20 a second


class Notifier:
    """Counts the changes, collects which parts of the view changed, and tells the owner from its own thread (never under the bench's lock)."""

    def __init__(self, lock: threading.RLock, on_change):
        self._lock = lock
        self._on_change = on_change
        self._version = 0
        self._pending: set[str] = set()
        self._wake = threading.Event()
        self._call_lock = threading.RLock()
        self._silent = False
        self._thread: Service | None = None
        self._ident: int | None = None  # the notifying thread, once it runs

    @property
    def version(self) -> int:
        """A number that grows with every change: a cached view is good while it stays."""
        return self._version

    def bump(self) -> None:
        """Count a change that names no part (a view is built again)."""
        with self._lock:
            self._version += 1

    def start(self) -> None:
        """Start the notifying thread."""
        self._thread = Service(self._loop, name="livebench-notify")
        self._thread.start()

    def on_thread(self) -> bool:
        """The caller is the notifying thread (that is, inside `on_change`)."""
        return threading.get_ident() == self._ident

    def stop(self) -> None:
        """No `on_change` call starts any more; wait for the one in progress, and the thread."""
        self._silent = True
        self._wake.set()
        if self._call_lock.acquire(timeout=1.0):  # a call in progress ends first
            self._call_lock.release()
        if self._thread is not None:
            self._thread.join(1.0)  # from the notifying thread itself: no wait

    def mark(self, *parts: str) -> None:
        with self._lock:
            self._version += 1
            self._pending.update(parts)
        self._wake.set()

    def _loop(self) -> None:
        self._ident = threading.get_ident()
        last = 0.0
        while True:
            self._wake.wait()
            gap = _GAP - (time.monotonic() - last)
            if gap > 0:
                time.sleep(gap)  # coalesces: a flood of changes is one call
            with self._call_lock:
                if self._silent:
                    return
                with self._lock:
                    parts = frozenset(self._pending)
                    self._pending.clear()
                    self._wake.clear()
                if parts:
                    try:
                        self._on_change(parts)
                    except Exception:
                        pass
            last = time.monotonic()
