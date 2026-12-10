"""A background thread with a name, started and joined the same way everywhere. Standard library only.

For a thread the core owns by hand (a watcher, a poller). The actors and lanes (`actor.py`) and the
runner's own threads have their own design and do not use it.
"""

from __future__ import annotations

import threading
from collections.abc import Callable


class Service:
    """A daemon thread that runs ``target(*args)``: ``start``, ``alive``, and a ``join`` that cannot fail.

    Daemon, so a service left running never keeps the interpreter alive. Stopping it is the
    owner's job (an event the target waits on); ``join`` only waits for the end.
    """

    def __init__(self, target: Callable[..., object], *args: object, name: str) -> None:
        self._thread = threading.Thread(
            target=target, args=args, name=name, daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def join(self, timeout: float | None = None) -> bool:
        """Wait up to ``timeout`` seconds; True when the thread has ended, False when it is still running.

        A service never started, or the caller's own thread (it cannot wait for itself), counts as
        ended: there is nothing to wait for, and no error.
        """
        thread = self._thread
        if thread.ident is None or thread is threading.current_thread():
            return True
        thread.join(timeout)
        return not thread.is_alive()
