"""Jobs a worker thread runs and the notifier that brings them back (kept for the Compare bridge's tests)."""

from __future__ import annotations

import threading
import weakref
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot


# `_Job`, `_Notifier`, `_Relay`, `_nothing`, `_one_line` and `_write_code` stay for the Compare
# bridge, which has not moved onto the kit yet; Runs itself uses none of them.
def _nothing(*args: Any) -> None:
    """What a job holds once it ended, and a relay once released: no closure, no bridge."""


def _one_line(text: object) -> str:
    return " ".join(str(text).split())


class _Job:
    """One thing the bridge does off the GUI thread; its result is plain data."""

    def __init__(self, kind: str, epoch: int, token: int, work: Callable[[], Any]):
        self.kind = kind
        self.epoch = epoch
        self.token = token
        self.work: Callable[[], Any] = work
        self.outcome: Any = None
        self.error: BaseException | None = None
        self.busy: frozenset[Path] = frozenset()  # run folders it reads or writes
        self.on_done: Callable[[_Job], None] = _nothing
        self.thread = threading.Thread(
            target=self.run, name=f"nanoapp-runs-{kind}", daemon=True
        )

    def run(self) -> None:
        try:
            self.outcome = self.work()
        except BaseException as error:  # reported on the GUI thread
            self.error = error
        finally:
            self.work = (
                _nothing  # the thread must not keep what the work captured alive
            )
            on_done, self.on_done = self.on_done, _nothing
            on_done(self)


class _Notifier:
    """What the jobs hold: a way to the GUI thread that never owns the bridge, only the relay, weakly."""

    def __init__(self, relay: _Relay) -> None:
        self._relay = weakref.ref(relay)

    def finished(self, job: _Job) -> None:
        relay = self._relay()
        if relay is None:
            return
        try:
            relay.finished.emit(job)
        except RuntimeError:  # the bridge is gone
            pass


class _Relay(QObject):
    """Carries the end of a job to the GUI thread (a queued signal)."""

    finished = Signal(object)

    def __init__(self, on_job: Callable[[_Job], None], parent: QObject) -> None:
        super().__init__(parent)
        self._on_job = on_job
        self.finished.connect(self._job, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def _job(self, job: Any) -> None:
        self._on_job(job)
