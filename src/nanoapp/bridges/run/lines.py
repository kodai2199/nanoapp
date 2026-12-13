"""The run's log lines: the model QML lists and the component that fills it."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QTimer,
)

from nanoapp.bridges.base import line_problem, said
from nanoapp_core.numbers import clock
from nanoapp.bridges.run.parts import cut

LOG_CAP = 50_000  # lines the log model keeps (the file keeps all)
OLDER_LINES = "Older lines are in the log file only."


class LogModel(QAbstractListModel):
    """The run's log lines: roles `time`, `level`, `source`, `text` (the core's English words) and
    `key`, `args` (the line's code and facts, "" and {} for a line that has none) and `said` (the
    problem the line carries, said as `base.said` does, {} for none). Appended in batches; at `LOG_CAP` the oldest go and the first line says so (key
    `older-lines`)."""

    TIME, LEVEL, SOURCE, TEXT, KEY, ARGS, SAID = (
        Qt.ItemDataRole.UserRole + n for n in range(1, 8)
    )

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._dropped = False

    def roleNames(self) -> dict:  # noqa: N802
        return {
            self.TIME: b"time",
            self.LEVEL: b"level",
            self.SOURCE: b"source",
            self.TEXT: b"text",
            self.KEY: b"key",
            self.ARGS: b"args",
            self.SAID: b"said",
        }

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()
    ) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        names = {
            self.TIME: "time",
            self.LEVEL: "level",
            self.SOURCE: "source",
            self.TEXT: "text",
            self.KEY: "key",
            self.ARGS: "args",
            self.SAID: "said",
        }
        key = names.get(role)  # type: ignore[call-overload]
        return (
            self._rows[index.row()].get(key, {} if key in ("args", "said") else "")
            if key
            else None
        )

    def clear(self) -> None:
        if self._rows:
            self.beginResetModel()
            self._rows, self._dropped = [], False
            self.endResetModel()

    def keep(self) -> tuple[list[dict[str, Any]], bool]:
        """What `restore` puts back: the lines, and whether the oldest were dropped."""
        return list(self._rows), self._dropped

    def restore(self, kept: tuple[list[dict[str, Any]], bool]) -> None:
        self.beginResetModel()
        self._rows, self._dropped = list(kept[0]), kept[1]
        self.endResetModel()

    def append(self, lines: list[dict[str, Any]]) -> None:
        if not lines:
            return
        if len(lines) > LOG_CAP:  # one batch over the cap: only its end stays
            lines = lines[-LOG_CAP:]
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(lines) - 1)
        self._rows.extend(lines)
        self.endInsertRows()
        excess = len(self._rows) - LOG_CAP - (1 if self._dropped else 0)
        if excess > 0:
            first = 1 if self._dropped else 0
            self.beginRemoveRows(QModelIndex(), first, first + excess - 1)
            del self._rows[first : first + excess]
            self.endRemoveRows()
            if not self._dropped:
                self._dropped = True
                self.beginInsertRows(QModelIndex(), 0, 0)
                self._rows.insert(
                    0,
                    {
                        "time": "",
                        "level": "info",
                        "source": "nanoapp",
                        "text": OLDER_LINES,
                        "key": "older-lines",
                        "args": {},
                        "said": {},
                    },
                )
                self.endInsertRows()


class RunLog(QObject):
    """Owns the log's lines: the feed hands them one by one, they wait a tick and go into
    `model` as a batch. Knows nothing of the run; `keep` and `restore` let the bridge take the
    lines back when a start is refused."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.model = LogModel(self)
        self._pending: list[dict[str, Any]] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._flush)

    def receive(self, run: str, line: dict) -> None:
        """One line of the core's log (`run` is the feed's, unused: the log is the shown run's)."""
        key = str(line.get("key") or "")
        args = line.get("args")
        args = dict(args) if isinstance(args, dict) else {}
        self._pending.append(
            {
                **{k: str(line.get(k, "")) for k in ("level", "source", "text")},
                "time": clock(line.get("time", "")),  # the core's stamp, local HH:MM:SS
                "key": key,
                "args": args,
                "said": said(line_problem(key, args)),
            }
        )
        if not self._timer.isActive():
            self._timer.start()

    def _flush(self) -> None:
        lines, self._pending = self._pending, []
        self.model.append(lines)

    def clear(self) -> None:
        self._pending.clear()
        self.model.clear()

    def keep(self) -> tuple[list[dict[str, Any]], bool]:
        return self.model.keep()

    def restore(self, kept: tuple[list[dict[str, Any]], bool]) -> None:
        self.model.restore(kept)

    def stop(self) -> None:
        self._timer.stop()

    def release(self) -> None:
        self.stop()
        cut(self._timer.timeout, self._flush)
        self._pending = []
