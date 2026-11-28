"""Qt-side adapter between a `Session` and the QML window.

The session puts events on a `queue.Queue` from background threads. Nothing here
touches Qt state from those threads: a QTimer on the Qt thread drains the queue
in small batches and turns what it finds into properties and signals.
"""

import queue
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtQml import QJSValue

TICK_MS = 33
MAX_EVENTS_PER_TICK = 500


class Backend(QObject):
    manifestChanged = Signal()
    runStateChanged = Signal()
    runningChanged = Signal()
    errorTextChanged = Signal()
    progressChanged = Signal()
    monitorChanged = Signal()
    pointCountChanged = Signal()

    pointsAppended = Signal(list)
    runStarted = Signal()
    logLine = Signal(str)

    def __init__(
        self, session: Any, parent: QObject | None = None, tick_ms: int = TICK_MS
    ):
        super().__init__(parent)
        self._session = session
        self._manifest: dict = {}
        self._run_state = "idle"
        self._error_text = ""
        self._progress = 0.0
        self._monitor: dict = {}
        self._point_count = 0
        self._timer = QTimer(self)
        self._timer.setInterval(tick_ms)
        self._timer.timeout.connect(self.drain)

    # --- properties -------------------------------------------------------

    @Property("QVariant", notify=manifestChanged)
    def manifest(self) -> dict:
        return self._manifest

    @Property(str, notify=runStateChanged)
    def runState(self) -> str:
        return self._run_state

    @Property(bool, notify=runningChanged)
    def running(self) -> bool:
        return self._run_state in ("running", "aborting")

    @Property(str, notify=errorTextChanged)
    def errorText(self) -> str:
        return self._error_text

    @Property(float, notify=progressChanged)
    def progress(self) -> float:
        return self._progress

    @Property("QVariantMap", notify=monitorChanged)
    def monitor(self) -> dict:
        return self._monitor

    @Property(int, notify=pointCountChanged)
    def pointCount(self) -> int:
        return self._point_count

    # --- slots ------------------------------------------------------------

    @Slot()
    def open(self) -> None:
        self._manifest = self._session.open()
        self.manifestChanged.emit()
        self._timer.start()

    @Slot("QVariant")
    def start(self, params: Any) -> None:
        self.drain()  # events of the previous run must not leak into this one
        self._set_error("")
        try:
            self._session.start(_to_dict(params))
        except (ValueError, RuntimeError) as exc:
            self._set_error(str(exc))
            return
        self._point_count = 0
        self.pointCountChanged.emit()
        self._set_progress(0.0)
        self._set_run_state("running")
        self.runStarted.emit()

    @Slot()
    def abort(self) -> None:
        if self._run_state == "running":
            self._set_run_state("aborting")
        self._session.abort()

    @Slot()
    def close(self) -> None:
        self._timer.stop()
        self.drain()
        self._session.close()

    # --- queue draining (Qt thread only) -----------------------------------

    def drain(self) -> None:
        """Handle up to MAX_EVENTS_PER_TICK queued events; emit batched signals once."""
        points: list[dict] = []
        monitor_changed = False
        events = self._session.events
        for _ in range(MAX_EVENTS_PER_TICK):
            try:
                name, data = events.get_nowait()
            except queue.Empty:
                break
            if name == "run.points":
                points.extend(data["points"])
            elif name == "run.state":
                self._on_run_state(data)
            elif name == "run.progress":
                total = data.get("total") or 0
                self._set_progress(min(1.0, data["done"] / total) if total else 0.0)
            elif name == "monitor":
                self._monitor[data["instrument"]] = data["channels"]
                monitor_changed = True
            elif name == "log":
                self.logLine.emit(f"[{data['worker']}] {data['line']}")
        if points:
            self._point_count += len(points)
            self.pointCountChanged.emit()
            self.pointsAppended.emit(points)
        if monitor_changed:
            self.monitorChanged.emit()

    def _on_run_state(self, data: dict) -> None:
        state = data["state"]
        if state == "running" and self._run_state == "aborting":
            return
        if state == "failed":
            error = data.get("error") or {}
            head = (
                f"{error.get('type', 'Error')}: {error.get('message', 'unknown error')}"
            )
            self._set_error("\n".join(filter(None, (head, error.get("traceback")))))
        elif state == "done":
            self._set_progress(1.0)
        self._set_run_state(state)

    # --- helpers ----------------------------------------------------------

    def _set_run_state(self, state: str) -> None:
        if state == self._run_state:
            return
        was_running = self.running
        self._run_state = state
        self.runStateChanged.emit()
        if was_running != self.running:
            self.runningChanged.emit()

    def _set_error(self, text: str) -> None:
        if text != self._error_text:
            self._error_text = text
            self.errorTextChanged.emit()

    def _set_progress(self, value: float) -> None:
        if value != self._progress:
            self._progress = value
            self.progressChanged.emit()


def _to_dict(params: Any) -> dict:
    """Turn what QML hands over (QJSValue, QVariantMap or dict) into a plain dict."""
    if isinstance(params, QJSValue):
        params = params.toVariant()
    return dict(params or {})
