"""The points of one plot, and the thinned line Qt Graphs draws from them (M6, F11).

`PlotFeed` keeps every point of one (x, y) pair. Qt Graphs gets only the smallest and largest y of
each pixel column of the present plot width (see `plotmath.thin`), at most ten times a second; the
axes, ticks and the reading under the cursor are worked out here and drawn by `AppPlot.qml`.
"""

from __future__ import annotations

import math
import time
from typing import Any

import shiboken6
from PySide6.QtCore import Property, QObject, QPointF, QTimer, Signal, Slot
from PySide6.QtGraphs import QLineSeries
from PySide6.QtQml import qmlRegisterType

from nanoapp.plotmath import (
    PREFIXES,
    Thinner,
    axis_prefix,
    log_ticks,
    nearest,
    nice_bounds,
    nice_ticks,
    si,
    tick_text,
)

URI = "NanoApp.Bridge"
UPDATE_MS = 100  # at most ten updates of the line a second
MARK_LIMIT = 300  # a mark per point only while this few points are drawn
_registered = False


def register_type() -> None:
    """Let QML create a `PlotFeed` (`import NanoApp.Bridge`); once per process."""
    global _registered
    if not _registered:
        qmlRegisterType(PlotFeed, URI, 1, 0, "PlotFeed")
        _registered = True


def _prefixed(unit: str) -> bool:
    from nanoapp.bridges.bench import _prefixed as already

    return already(unit)


def _drawn(y: float, log: bool) -> float:
    if not math.isfinite(y):
        return math.nan
    if not log:
        return y
    return math.log10(abs(y)) if y != 0 else math.nan


class PlotFeed(QObject):
    """Every point of one (x, y) pair, the axes that fit them, and the line for the plot width.

    Properties (read by QML): `count`, `drawn` (points in the thinned line), `pending` (points not in
    the line yet), `xTitle`/`yTitle` ("Vg (V)", "Ids (µA)"), `xTicks`/`yTicks` (`{at: 0..1, label}`),
    `xRange`/`yRange` ([lo, hi] of the axes, in the drawn space: log10 of |y| on a log axis),
    `marks` (`{x, y}` fractions of the drawn points, only while few), `dropped` (points not drawn:
    not a number, and on a log axis also zeros), `worstMs` (the slowest update of the line).
    Writable: `xName`, `xUnit`, `yName`, `yUnit`, `logY`.
    """

    countChanged = Signal()
    namesChanged = Signal()
    axesChanged = Signal()
    logYChanged = Signal()
    droppedChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._xs: list[float] = []
        self._ys: list[float] = []
        self._ty: list[
            float
        ] = []  # y as drawn: the same numbers, or log10 of their size
        self._names = {"x": "", "xu": "", "y": "", "yu": ""}
        self._log = False
        self._dropped = 0
        self._xmin = self._ymin = math.inf
        self._xmax = self._ymax = -math.inf
        self._fixed: tuple[float, float] | None = None
        self._columns = 800
        self._series: Any = None
        self._thinner: Thinner | None = None
        self._fed = 0
        self._line: tuple[list[float], list[float]] = ([], [])
        self._marks: list[dict[str, float]] = []
        self._near = -1
        self._worst = 0.0
        self._last_flush = -1e9
        self._order: tuple[int, bool] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)

    # --- the data ----------------------------------------------------------------------------------

    @Slot("QVariantList", "QVariantList")
    def append(self, xs: list[float], ys: list[float]) -> None:
        """Add points at the end (a batch as a run sends it)."""
        n = min(len(xs), len(ys))
        if n == 0:
            return
        xs, ys = [float(v) for v in xs[:n]], [float(v) for v in ys[:n]]
        self._xs.extend(xs)
        self._ys.extend(ys)
        tys = ys if not self._log else [_drawn(y, True) for y in ys]
        self._ty.extend(tys)
        self._take_ranges(xs, tys)
        self.countChanged.emit()
        self._schedule()

    def _take_ranges(self, xs: list[float], tys: list[float]) -> None:
        if math.isfinite(sum(xs)) and math.isfinite(sum(tys)):
            good_x, good_y = xs, tys
        else:
            pairs = [
                (x, y) for x, y in zip(xs, tys) if math.isfinite(x) and math.isfinite(y)
            ]
            before = self._dropped
            self._dropped += len(xs) - len(pairs)
            good_x, good_y = [p[0] for p in pairs], [p[1] for p in pairs]
            if self._dropped != before:
                self.droppedChanged.emit()
        if good_x:
            self._xmin = min(self._xmin, min(good_x))
            self._xmax = max(self._xmax, max(good_x))
            self._ymin = min(self._ymin, min(good_y))
            self._ymax = max(self._ymax, max(good_y))

    def _retake(self) -> None:
        """Work everything out again from the raw points (the scale changed)."""
        self._ty = [_drawn(y, self._log) for y in self._ys]
        self._xmin = self._ymin = math.inf
        self._xmax = self._ymax = -math.inf
        self._dropped = 0
        self._take_ranges(self._xs, self._ty)
        self.droppedChanged.emit()

    @Slot()
    def clear(self) -> None:
        self._xs, self._ys, self._ty = [], [], []
        self._xmin = self._ymin = math.inf
        self._xmax = self._ymax = -math.inf
        self._dropped = 0
        self._thinner, self._fed, self._near, self._order = None, 0, -1, None
        self._worst = 0.0
        self.countChanged.emit()
        self.droppedChanged.emit()
        self._schedule()

    @Slot(QLineSeries)
    def attach(self, series: Any) -> None:
        """Feed this Qt Graphs line series (anything with `replace(list of QPointF)`)."""
        self._series = series
        self._thinner = None
        if series is not None and self._xs:
            self.flush()  # points that were there first (a saved run) are drawn at once
        else:
            self._schedule()

    @Slot(int)
    def setWidth(self, pixels: int) -> None:
        columns = max(10, int(pixels))
        if columns != self._columns:
            self._columns = columns
            self._schedule()

    @Slot(float, float)
    def setXRange(self, lo: float, hi: float) -> None:
        """Hold the x axis at `lo`..`hi` (a sweep knows its range before it starts)."""
        self._fixed = (min(lo, hi), max(lo, hi)) if lo != hi else None
        self._schedule()

    @Slot()
    def autoXRange(self) -> None:
        self._fixed = None
        self._schedule()

    # --- the updates, at most ten a second ---------------------------------------------------------

    def _schedule(self) -> None:
        if self._timer.isActive():
            return
        since = (time.monotonic() - self._last_flush) * 1000
        self._timer.start(max(0, int(UPDATE_MS - since)))

    @Slot()
    def flush(self) -> None:
        """Update the line and the axes now (what the timer does, at most ten times a second)."""
        self._timer.stop()
        began = time.perf_counter()
        xr = self._xrange()
        thinner = self._thinner
        if (
            thinner is None
            or (thinner.lo, thinner.hi) != xr
            or thinner.columns != self._columns
        ):
            thinner = self._thinner = Thinner(xr[0], xr[1], self._columns)
            self._fed = 0
        xs, tys = self._xs[self._fed :], self._ty[self._fed :]
        if not thinner.extend(xs, tys):  # a fixed range leaves some of the points out
            lo, hi = xr
            outside = [not (lo <= x <= hi) for x in xs]
            thinner.extend([math.nan if o else x for x, o in zip(xs, outside)], tys)
        self._fed = len(self._xs)
        self._line = thinner.points()
        if self._series is not None and not shiboken6.isValid(self._series):
            self._series = None  # its window is gone
        if self._series is not None:
            points = [QPointF(x, y) for x, y in zip(*self._line)]
            if points:
                self._series.replace(points)
            elif hasattr(self._series, "clear"):
                self._series.clear()
        self._marks = self._make_marks(xr)
        self._last_flush = time.monotonic()
        self.axesChanged.emit()
        self._worst = max(self._worst, (time.perf_counter() - began) * 1000)

    def _make_marks(self, xr: tuple[float, float]) -> list[dict[str, float]]:
        xs, ys = self._line
        if not xs or len(xs) > MARK_LIMIT:
            return []
        yr = self._yrange()
        return [{"x": _fraction(x, xr), "y": _fraction(y, yr)} for x, y in zip(xs, ys)]

    # --- the axes ----------------------------------------------------------------------------------

    def _xrange(self) -> tuple[float, float]:
        if self._fixed is not None:
            return self._fixed
        if self._xmin > self._xmax:
            return (0.0, 1.0)
        return nice_bounds(self._xmin, self._xmax, 6)

    def _yrange(self) -> tuple[float, float]:
        if self._ymin > self._ymax:
            return (-1.0, 0.0) if self._log else (0.0, 1.0)
        if self._log:
            lo, hi = math.floor(self._ymin + 1e-9), math.ceil(self._ymax - 1e-9)
            return (float(lo), float(hi if hi > lo else lo + 1))
        return nice_bounds(self._ymin, self._ymax, 5)

    def _title(self, name: str, unit: str, lo: float, hi: float, log: bool) -> str:
        if not unit:
            return name
        if log or _prefixed(unit):
            return f"{name} ({unit})"
        return f"{name} ({axis_prefix(lo, hi)[0]}{unit})"

    def _linear_ticks(self, lo: float, hi: float, unit: str) -> list[dict[str, Any]]:
        ticks = nice_ticks(lo, hi, 6)
        factor = 1.0 if (not unit or _prefixed(unit)) else axis_prefix(lo, hi)[1]
        step = (ticks[1] - ticks[0]) if len(ticks) > 1 else (hi - lo)
        span = hi - lo or 1.0
        return [
            {
                "at": (t - lo) / span,
                "label": tick_text(t / factor, step / factor),
            }
            for t in ticks
        ]

    def _log_labels(self, lo: float, hi: float, unit: str) -> list[dict[str, Any]]:
        out = []
        for value in log_ticks(10.0**lo, 10.0**hi):
            group = max(-15, min(9, math.floor(math.log10(value) / 3 + 1e-9) * 3))
            scaled = value / 10.0**group
            shown = f"{scaled:.3g}" if "e" not in f"{scaled:.3g}" else f"{scaled:g}"
            label = shown + (PREFIXES[group] if unit and not _prefixed(unit) else "")
            out.append(
                {"at": (math.log10(value) - lo) / ((hi - lo) or 1.0), "label": label}
            )
        return out

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._xs)

    @Property(int, notify=axesChanged)
    def drawn(self) -> int:
        return len(self._line[0])

    @Property(int, notify=axesChanged)
    def pending(self) -> int:
        return len(self._xs) - self._fed if self._thinner is not None else len(self._xs)

    @Property(float, notify=axesChanged)
    def worstMs(self) -> float:
        return self._worst

    @Property(int, notify=droppedChanged)
    def dropped(self) -> int:
        return self._dropped

    @Property("QVariantList", notify=axesChanged)
    def xRange(self) -> list[float]:
        return list(self._xrange())

    @Property("QVariantList", notify=axesChanged)
    def yRange(self) -> list[float]:
        return list(self._yrange())

    @Property(str, notify=axesChanged)
    def xTitle(self) -> str:
        lo, hi = self._xrange()
        return self._title(self._names["x"], self._names["xu"], lo, hi, False)

    @Property(str, notify=axesChanged)
    def yTitle(self) -> str:
        lo, hi = self._yrange()
        if self._log:
            return self._title(self._names["y"], self._names["yu"], lo, hi, True)
        return self._title(self._names["y"], self._names["yu"], lo, hi, False)

    @Property("QVariantList", notify=axesChanged)
    def xTicks(self) -> list[dict[str, Any]]:
        lo, hi = self._xrange()
        return self._linear_ticks(lo, hi, self._names["xu"])

    @Property("QVariantList", notify=axesChanged)
    def yTicks(self) -> list[dict[str, Any]]:
        lo, hi = self._yrange()
        if self._log:
            return self._log_labels(lo, hi, self._names["yu"])
        return self._linear_ticks(lo, hi, self._names["yu"])

    @Property("QVariantList", notify=axesChanged)
    def marks(self) -> list[dict[str, float]]:
        return self._marks

    # --- names and scale ---------------------------------------------------------------------------

    def _set_name(self, key: str, value: str) -> None:
        if self._names[key] != value:
            self._names[key] = value
            self.namesChanged.emit()
            self.axesChanged.emit()

    xName = Property(
        str,
        lambda self: self._names["x"],
        lambda self, v: self._set_name("x", v),
        notify=namesChanged,
    )
    xUnit = Property(
        str,
        lambda self: self._names["xu"],
        lambda self, v: self._set_name("xu", v),
        notify=namesChanged,
    )
    yName = Property(
        str,
        lambda self: self._names["y"],
        lambda self, v: self._set_name("y", v),
        notify=namesChanged,
    )
    yUnit = Property(
        str,
        lambda self: self._names["yu"],
        lambda self, v: self._set_name("yu", v),
        notify=namesChanged,
    )

    def _get_log(self) -> bool:
        return self._log

    def _set_log(self, value: bool) -> None:
        if bool(value) != self._log:
            self._log = bool(value)
            self._thinner = None
            self._retake()
            self.logYChanged.emit()
            self._schedule()

    logY = Property(bool, _get_log, _set_log, notify=logYChanged)

    # --- the reading under the cursor --------------------------------------------------------------

    def _ordered(self) -> bool:
        n = len(self._xs)
        if self._order is None or self._order[0] != n:
            xs = self._xs
            ok = math.isfinite(sum(xs)) and (
                xs == sorted(xs) or xs == sorted(xs, reverse=True)
            )
            self._order = (n, ok)
        return self._order[1]

    @Slot(int, result="QVariantMap")
    def reading(self, index: int) -> dict[str, Any]:
        """`{index, xText, yText, xAt, yAt}` of the point `index` (-1 and no text if there is none)."""
        if not 0 <= index < len(self._xs):
            return {"index": -1, "xText": "", "yText": "", "xAt": 0.0, "yAt": 0.0}
        x, y = self._xs[index], self._ys[index]
        ty = self._ty[index]
        xr, yr = self._xrange(), self._yrange()
        return {
            "index": index,
            "xText": _say(self._names["x"], si(x, self._names["xu"])),
            "yText": _say(self._names["y"], si(y, self._names["yu"])),
            "xAt": _fraction(x, xr),
            "yAt": _fraction(ty, yr) if math.isfinite(ty) else 0.0,
        }

    @Slot(float, result="QVariantMap")
    def nearestIndex(self, fraction: float) -> dict[str, Any]:
        """The reading of the point nearest to a place on the x axis (0 left edge, 1 right edge)."""
        lo, hi = self._xrange()
        found = nearest(
            self._xs, lo + fraction * (hi - lo), self._near, self._ordered()
        )
        self._near = found
        return self.reading(found)


def _fraction(value: float, span: tuple[float, float]) -> float:
    lo, hi = span
    return (value - lo) / ((hi - lo) or 1.0)


def _say(name: str, parts: tuple[str, str]) -> str:
    number, unit = parts
    return " ".join(p for p in (name, number, unit) if p)
