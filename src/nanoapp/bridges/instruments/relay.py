"""The way from the core's threads to the GUI thread: a weak notifier and a queued relay."""

from __future__ import annotations

import threading
import weakref
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot


def _nothing(*args: Any, **kwargs: Any) -> None:
    """What a relay holds once the bridge is released: no closure, no bridge."""


class _Notifier:
    """What the threads of the core hold: a way to the GUI thread, never the bridge.

    A PySide wrapper is destroyed on the thread that drops its last reference, and a QObject must go on the
    GUI thread. So nothing a worker thread holds may own the bridge: this holds the relay, which the bridge
    parents (the bridge's children are kept by C++, so a reference taken for an instant here is never the
    last one), and only weakly.
    """

    def __init__(self, relay: _Relay) -> None:
        self._relay = weakref.ref(relay)

    def core_changed(self, gen: int) -> None:
        relay = self._relay()
        if relay is None:
            return
        try:
            relay.want_core(gen)
        except RuntimeError:  # the bridge is gone
            pass


class _Relay(QObject):
    """Carries what happens on other threads to the GUI thread (a queued signal each)."""

    core_changed = Signal(int)

    def __init__(self, on_core: Callable[[int], None], parent: QObject) -> None:
        super().__init__(parent)
        self._on_core = on_core
        self._wanted_lock = threading.Lock()
        self._wanted: int | None = None  # the newest generation told and not yet taken
        queued = Qt.ConnectionType.QueuedConnection
        self.core_changed.connect(self._core, queued)

    def want_core(self, gen: int) -> None:
        """From any thread: the core changed. Changes told before the GUI thread takes one
        are one delivery (the newest generation): a refresh can take longer than the gap
        between two changes, and a queue of them would keep the event loop on old news."""
        with self._wanted_lock:
            first = self._wanted is None
            self._wanted = gen
        if first:
            self.core_changed.emit(gen)

    def detach(self) -> None:
        """The bridge is released: what arrives is dropped (no closure, no bridge)."""
        self._on_core = _nothing

    @Slot(int)
    def _core(self, gen: int) -> None:
        with self._wanted_lock:
            newest, self._wanted = self._wanted, None
        if newest is not None:
            self._on_core(newest)
