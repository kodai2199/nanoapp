"""The points of one plot, and the thinned line Qt Quick Shapes draw from them (M6, F11).

`PlotFeed` keeps every point of one (x, y) pair. The line is only the smallest and largest y of
each pixel column of the present plot width (see `plotmath.Thinner`), at most ten times a second,
handed to `AppPlot.qml` as pixel `paths`; the axes, ticks and the reading under the cursor are
worked out here and drawn there.
"""

from __future__ import annotations

import bisect
import math
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import shiboken6
from PySide6.QtCore import Property, QObject, QPointF, QTimer, Signal, Slot
from PySide6.QtQml import qmlRegisterType

from nanoapp_core.numbers import (
    axis_title,
    reading_parts,
)
from nanoapp_core import palette
from nanoapp_core.plotmodel import (
    MAX_CURVES,
    LineSpec,
    MapSpec,
    PlotOptions,
    decades,
    family_label,
    linear_ticks,
    log_labels,
    nice_bounds,
    say,
    spoken,
)

from nanoapp.mapfeed import MapFeed
from nanoapp.mapitem import register as register_map_types
from nanoapp.plotmath import Thinner, nearest

URI = "NanoApp.Bridge"
UPDATE_MS = 100  # at most ten updates of the line a second
MARK_LIMIT = 300  # a mark per point only while this few points are drawn
_registered = False


def register_type() -> None:
    """Let QML create a `PlotFeed` (`import NanoApp.Bridge`); once per process."""
    global _registered
    if not _registered:
        qmlRegisterType(PlotFeed, URI, 1, 0, "PlotFeed")
        register_map_types()
        _registered = True


def _drawn(y: float, log: bool) -> float:
    if not math.isfinite(y):
        return math.nan
    if not log:
        return y
    return math.log10(abs(y)) if y != 0 else math.nan


def _switch(kind: type, key: str, signal: Signal) -> Property:
    """A switch of the view, held once for every curve of a plot (`CurvesFeed.view`)."""
    return Property(
        kind,
        lambda self: self._family.view[key] if self._family else kind(),
        lambda self, value: self._family.set_view(**{key: kind(value)}),
        notify=signal,
    )


class PlotFeed(QObject):
    """Every point of one (x, y) pair, the axes that fit them, and the line for the plot width.

    Properties (read by QML): `count`, `drawn` (points in the thinned line), `pending` (points not in
    the line yet), `xTitle`/`yTitle` ("Vg (V)", "Ids (µA)"), `xTicks`/`yTicks` (`{at: 0..1, label}`),
    `xRange`/`yRange` ([lo, hi] of the axes, in the drawn space: log10 of |y| on a log axis),
    `marks` (`{x, y}` fractions of the drawn points, only while few), `dropped` (points not drawn:
    not a number, and on a log axis also zeros),
    `paths` (the line in pixels of the plot area, y down: one list of points for each unbroken run).
    Writable: `xName`, `xUnit`, `yName`, `yUnit`, `logY`.
    """

    countChanged = Signal()
    namesChanged = Signal()
    axesChanged = Signal()
    logYChanged = Signal()
    logXChanged = Signal()
    viewChanged = Signal()  # "Last points", its number or "Fit to data"
    droppedChanged = Signal()
    pathsChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._xs: list[float] = []
        self._ys: list[float] = []
        self._ty: list[
            float
        ] = []  # y as drawn: the same numbers, or log10 of their size
        self._tx: list[float] = []  # x as drawn, the same way
        self._from = (
            0  # the first point shown: "Last points" leaves the earlier ones out
        )
        self._family: CurvesFeed | None = None  # the curves that share these axes
        self._names = {"x": "", "xu": "", "y": "", "yu": ""}
        self._axis_y: tuple[str, str] | None = (
            None  # (name, unit) of the y axis of several curves
        )
        self._outside: set[int] = set()  # rows with a point outside a held range
        self._rows: list[int] = []  # the row each point came from
        self._dropped = 0
        self._xmin = self._ymin = math.inf
        self._xmax = self._ymax = -math.inf
        # plot area in logical pixels (QML's): the paths are drawn in these; the line is thinned
        # to device pixels (width * ratio), so it stays smooth on a HiDPI screen
        self._width = 800
        self._ratio = 1.0
        self._columns = 800  # width in device pixels
        self._height = 400
        self._paths: list[list[QPointF]] = []
        self._series: Any = None
        self._thinner: Thinner | None = None
        self._fed = 0
        self._line: tuple[list[float], list[float]] = ([], [])
        self._marks: list[dict[str, float]] = []
        self._near = -1
        self._last_flush = -1e9
        self._order: tuple[int, bool] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)

    # --- the data ----------------------------------------------------------------------------------

    @Slot("QVariantList", "QVariantList")
    def append(
        self, xs: list[float], ys: list[float], rows: Sequence[int] | None = None
    ) -> None:
        """Add points at the end (a batch as a run sends it)."""
        n = min(len(xs), len(ys))
        if n == 0:
            return
        xs, ys = [float(v) for v in xs[:n]], [float(v) for v in ys[:n]]
        self._xs.extend(xs)
        self._ys.extend(ys)
        tys = ys if not self._log else [_drawn(y, True) for y in ys]
        txs = xs if not self._log_x else [_drawn(x, True) for x in xs]
        self._ty.extend(tys)
        self._tx.extend(txs)
        base = len(self._rows)
        self._rows.extend(rows[:n] if rows is not None else range(base, base + n))
        if self._from == self._start():
            self._take_ranges(txs, tys)
        else:
            self._refresh()  # the window of "Last points" moved on
        self.countChanged.emit()
        self._schedule()
        if self._family is not None:
            self._family.touched(self)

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

    def _start(self) -> int:
        """The first point "Last points" shows: those of the last N rows of the plot."""
        f = self._family
        if f is None or not f.view["last"]:
            return 0
        return bisect.bisect_left(self._rows, f._row - f.view["n"])

    def _slide(self) -> None:
        if self._from != self._start():
            self._refresh()

    def _refresh(self, scales: bool = False) -> None:
        """A switch turned, or the window moved: work out what is shown again (`scales`: the points
        as drawn too, as a log axis changes them)."""
        self._from = self._start()
        self._thinner = self._order = None
        if scales:
            self._ty = [_drawn(y, self._log) for y in self._ys]
            self._tx = [_drawn(x, self._log_x) for x in self._xs]
        self._xmin = self._ymin = math.inf
        self._xmax = self._ymax = -math.inf
        self._dropped = 0
        self._take_ranges(self._tx[self._from :], self._ty[self._from :])
        self.droppedChanged.emit()
        self._schedule()

    @Slot()
    def clear(self) -> None:
        self._xs, self._ys, self._ty, self._tx, self._rows = [], [], [], [], []
        self._xmin = self._ymin = math.inf
        self._xmax = self._ymax = -math.inf
        self._dropped = 0
        self._thinner, self._fed, self._near, self._order = None, 0, -1, None
        self.countChanged.emit()
        self.droppedChanged.emit()
        self._schedule()

    @Slot(QObject)
    def attach(self, series: Any) -> None:
        """Draw for this item: a Shape reads `paths`; one with `replace(list of QPointF)` also gets the
        thinned points, in data space."""
        self._series = series
        self._thinner = None
        if series is not None and self._xs:
            self.flush()  # points that were there first (a saved run) are drawn at once
        else:
            self._schedule()

    @Slot(int)
    def setWidth(self, pixels: int) -> None:
        width = max(10, int(pixels))
        if width != self._width:
            self._width = width
            self._set_columns()

    @Slot(float)
    def setPixelRatio(self, ratio: float) -> None:
        """Device pixels per logical pixel (the screen's): the line is thinned to one min/max
        pair per device column, so it stays smooth on a HiDPI screen."""
        ratio = max(1.0, float(ratio))
        if ratio != self._ratio:
            self._ratio = ratio
            self._set_columns()

    def _set_columns(self) -> None:
        columns = max(10, round(self._width * self._ratio))
        if columns != self._columns:
            self._columns = columns
            self._schedule()

    @Slot(int)
    def setHeight(self, pixels: int) -> None:
        height = max(10, int(pixels))
        if height != self._height:
            self._height = height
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
        xr = self._xrange()
        thinner = self._thinner
        if (
            thinner is None
            or (thinner.lo, thinner.hi) != xr
            or thinner.columns != self._columns
        ):
            thinner = self._thinner = Thinner(xr[0], xr[1], self._columns)
            self._fed = self._from
        xs, tys = self._tx[self._fed :], self._ty[self._fed :]
        if not thinner.extend(xs, tys):  # a fixed range leaves some of the points out
            lo, hi = xr
            outside = [not (lo <= x <= hi) for x in xs]
            thinner.extend([math.nan if o else x for x, o in zip(xs, outside)], tys)
        self._fed = len(self._xs)
        self._line = thinner.points()
        if self._series is not None and not shiboken6.isValid(self._series):
            self._series = None  # its window is gone
        if self._series is not None:
            replace = getattr(self._series, "replace", None)
            if replace is not None:
                points = [QPointF(x, y) for x, y in zip(*self._line)]
                if points:
                    replace(points)
                elif hasattr(self._series, "clear"):
                    self._series.clear()
        self._paths = self._pixel_paths(xr, self._yrange())
        self.pathsChanged.emit()
        self._marks = self._make_marks(xr)
        self._last_flush = time.monotonic()
        self._count_outside(xr)
        self.axesChanged.emit()

    def _count_outside(self, xr: tuple[float, float]) -> None:
        """Find the rows outside the held ranges once per flush, not on every read."""
        before, yr, f = self._outside, self._yrange(), self._from  # the points shown
        self._outside = {
            row
            for row, x, y in (
                zip(self._rows[f:], self._tx[f:], self._ty[f:]) if self.held else ()
            )
            if math.isfinite(x + y)
            if not (xr[0] <= x <= xr[1] and yr[0] <= y <= yr[1])
        }
        if (
            self._family and self._outside != before
        ):  # read from the family's first feed
            self._family.feed.axesChanged.emit()

    def _pixel_paths(
        self, xr: tuple[float, float], yr: tuple[float, float]
    ) -> list[list[QPointF]]:
        """The thinned line in pixels of the plot area (y down), cut into runs at a point that is
        not a number."""
        width, height = float(self._width), float(self._height)
        sx = width / ((xr[1] - xr[0]) or 1.0)
        sy = height / ((yr[1] - yr[0]) or 1.0)
        paths: list[list[QPointF]] = []
        run: list[QPointF] = []
        for x, y in zip(*self._line):
            if math.isfinite(x) and math.isfinite(y):
                run.append(QPointF((x - xr[0]) * sx, height - (y - yr[0]) * sy))
            elif run:
                paths.append(run)
                run = []
        if run:
            paths.append(run)
        return paths

    def _make_marks(self, xr: tuple[float, float]) -> list[dict[str, float]]:
        xs, ys = self._line
        dots = self._family is not None and self._family.options.style != "line"
        if not xs or (len(xs) > MARK_LIMIT and not dots):
            return []
        yr = self._yrange()
        return [{"x": _fraction(x, xr), "y": _fraction(y, yr)} for x, y in zip(xs, ys)]

    # --- the axes ----------------------------------------------------------------------------------

    def _extent(self) -> tuple[float, float, float, float]:
        """The smallest and largest x and y drawn: of this curve, or of all that share the axes."""
        if self._family is not None:
            return self._family.extent()
        return self._xmin, self._xmax, self._ymin, self._ymax

    def _xrange(self) -> tuple[float, float]:
        if held := self._family and self._family.held("x"):
            return held
        xmin, xmax, _, _ = self._extent()
        if xmin > xmax:
            return (-1.0, 0.0) if self._log_x else (0.0, 1.0)
        if self._log_x:
            return decades(xmin, xmax)
        return nice_bounds(xmin, xmax, 6)

    def _yrange(self) -> tuple[float, float]:
        if held := self._family and self._family.held("y"):
            return held
        _, _, ymin, ymax = self._extent()
        if ymin > ymax:
            return (-1.0, 0.0) if self._log else (0.0, 1.0)
        if self._log:
            return decades(ymin, ymax)
        return nice_bounds(ymin, ymax, 5)

    def _y_axis(self) -> tuple[str, str]:
        """The name and unit of the y axis: the curve's own, or what all the curves share."""
        return self._axis_y or (self._names["y"], self._names["yu"])

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._xs)

    @Property("QVariantList", notify=pathsChanged)
    def paths(self) -> list[list[QPointF]]:
        return self._paths

    @Property(int, notify=axesChanged)
    def drawn(self) -> int:
        return len(self._line[0])

    @Property(int, notify=axesChanged)
    def pending(self) -> int:
        return len(self._xs) - self._fed if self._thinner is not None else len(self._xs)

    @Property(bool, notify=axesChanged)
    def held(self) -> bool:
        f = self._family
        return bool(f and (f.held("x") or f.held("y")))

    @Property(int, notify=axesChanged)
    def outside(self) -> int:
        """Points outside the held ranges, of the whole plot (`CurvesFeed.outside`)."""
        return self._family.outside() if self._family else len(self._outside)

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
        return axis_title(
            self._names["x"], self._names["xu"], lo, hi, prefix=not self._log_x
        )

    @Property(str, notify=axesChanged)
    def yTitle(self) -> str:
        lo, hi = self._yrange()
        name, unit = self._y_axis()
        return axis_title(name, unit, lo, hi, prefix=not self._log)

    @Property("QVariantList", notify=axesChanged)
    def xTicks(self) -> list[dict[str, Any]]:
        lo, hi = self._xrange()
        if self._log_x:
            return log_labels(lo, hi, self._names["xu"])
        return linear_ticks(lo, hi, self._names["xu"])

    @Property("QVariantList", notify=axesChanged)
    def yTicks(self) -> list[dict[str, Any]]:
        lo, hi = self._yrange()
        unit = self._y_axis()[1]
        if self._log:
            return log_labels(lo, hi, unit)
        return linear_ticks(lo, hi, unit)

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

    logY = _switch(bool, "log_y", logYChanged)
    logX = _switch(bool, "log_x", logXChanged)
    last = _switch(bool, "last", viewChanged)
    lastN = _switch(int, "n", viewChanged)
    fit = _switch(bool, "fit", viewChanged)

    @property
    def _log(self) -> bool:
        return self.logY

    @property
    def _log_x(self) -> bool:
        return self.logX

    # --- the reading under the cursor --------------------------------------------------------------

    def _ordered(self) -> bool:
        n = len(self._tx)
        if self._order is None or self._order[0] != n:
            xs = self._tx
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
            "xText": _say(self._names["x"], reading_parts(x, self._names["xu"])),
            "yText": _say(self._names["y"], reading_parts(y, self._names["yu"])),
            "xAt": _fraction(self._tx[index], xr)
            if math.isfinite(self._tx[index])
            else 0.0,
            "yAt": _fraction(ty, yr) if math.isfinite(ty) else 0.0,
        }

    @Slot(float, result="QVariantMap")
    def nearestIndex(self, fraction: float) -> dict[str, Any]:
        """The reading of the point nearest to a place on the x axis (0 left edge, 1 right edge)."""
        lo, hi = self._xrange()
        found = nearest(
            self._tx, lo + fraction * (hi - lo), self._near, self._ordered()
        )
        self._near = found
        return self.reading(found)


def _fraction(value: float, span: tuple[float, float]) -> float:
    lo, hi = span
    return (value - lo) / ((hi - lo) or 1.0)


def _say(name: str, parts: tuple[str, str]) -> str:
    number, unit = parts
    return " ".join(p for p in (name, number, unit) if p)


# --- several curves on one pair of axes (M6.4, D9) ---------------------------------------------------

_SAME = (
    1e-9  # relative: a step this small is no step (as the SDK's `InputRun.segments`)
)
_OTHERS = object()  # the key of that curve


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return math.nan
    return float(value)


class _Curve:
    """One drawn line. A curve that is drawn there and back is several of them (`parts`, the first is
    the curve itself, the one with the legend entry): forward ones solid, backward ones dashed."""

    def __init__(
        self,
        key: object,
        feed: PlotFeed,
        y: str,
        colour: int,
        *,
        legend: bool = True,
        dashed: bool = False,
        cycle: int = 1,
        text: str | None = None,
    ) -> None:
        # an author's palette colour in the light and the dark theme
        self.shades: tuple[str, str] | None = None
        self.name = ""  # Compare: the run's own name, which `text` is when nothing else tells the runs apart
        self.key, self.feed, self.y, self.colour = key, feed, y, colour
        self.legend, self.dashed, self.cycle, self.text = legend, dashed, cycle, text
        self.distinct: set[object] = set()  # "others": the values folded into it
        self.parts: list[_Curve] = [self]
        # where a curve that arrives point by point turns (see `CurvesFeed._put`)
        self.last: tuple[float, float, int] | None = None
        self.sign = 0
        self.cycles = 1
        self.span = (math.inf, -math.inf)


class CurvesFeed(QObject):
    """The curves of one line plot, drawn on the same axes: one `PlotFeed` per y column, or per
    distinct value of the `by` column (in order of first appearance, at most MAX_CURVES, then one "others").

    Every curve's `PlotFeed` reads its axes from all of them, so the ticks and the line agree.
    `feed` is the first curve's (an empty one before any arrives); `series()` lists them as
    `{name, label, unit, colour, feed, value, others, count}` (`colour` is the index of the curve,
    -1 for "others"; `value` is the `by` value, None for a y column; `count` is how many values
    "others" holds); each also says `legend` (False for the later parts of a curve drawn there and
    back), `dashed` (a backward part) and `cycle` (1, 2 ...: the shade). `seriesChanged` follows a
    curve or a part appearing.

    With `directions` a curve that arrives point by point is cut where x turns round (as the SDK cuts a
    run, `InputRun.segments`): forward parts solid, backward ones dashed, a cycle after the other. With
    `explicit` no curve is made from the columns: `add_run` gives each one, parts and all (Compare).
    """

    seriesChanged = Signal()

    def __init__(
        self,
        x: str,
        ys: list[str],
        by: str | None = None,
        log_x: bool = False,
        log_y: bool = False,
        label: Callable[[str], str] | None = None,
        units: Mapping[str, str] | None = None,
        parent: QObject | None = None,
        *,
        directions: bool = False,
        explicit: bool = False,
        options: PlotOptions = PlotOptions(),
        right: bool = False,
        slot: int = 0,
    ) -> None:
        super().__init__(parent)
        self.x, self.ys, self.by = x, list(ys), by
        self.directions = directions
        self.options, self.right = options, right
        self.explicit = explicit
        start = options.start
        # the view's switches, shared with the right axis: log scales, "Last points" with its number, "Fit to data"
        self.view: dict[str, Any] = {
            "log_x": start.get("log_x", log_x),
            "log_y": start.get("log_y", log_y),
            "last": bool(start.get("last")) and not explicit,
            "n": options.last or 0,
            "fit": bool(start.get("fit")),
        }
        # the right axis reads its x extent from the left one; `_made` (curves made) is the next colour
        self.peer: CurvesFeed | None = None
        self._slot = self._made = slot
        self._dirty = False  # a part appeared, or changed how it is drawn
        self._label = label or (lambda name: name)
        self._units: Mapping[str, str] = units or {}
        self._curves: list[_Curve] = []
        self._by: dict[object, _Curve] = {}
        self._others: _Curve | None = None
        self._row = 0  # rows taken so far: both sides number them alike
        self._seen: tuple[float, float, float, float] | None = None  # extent last told
        self._spare: PlotFeed | None = self._new_feed(
            self.ys[0]
        )  # the first curve's, ready
        if by is None and not explicit:
            for y in self.ys:
                self._add(y, y)

    def held(self, axis: str) -> tuple[float, float] | None:
        """The declared range of an axis, as drawn (log10 on a log axis), while it holds."""
        o, log = self.options, self.view["log_" + axis]
        found = o.x_range if axis == "x" else o.y2_range if self.right else o.y_range
        if (
            found is None or self.view["fit"] or (log and found[0] <= 0)
        ):  # a log axis cannot draw 0
            return None
        return (math.log10(found[0]), math.log10(found[1])) if log else found

    def outside(self) -> int:
        """The rows (of both sides) where ANY plotted column (x, a y, the y2, a family's
        values) lies outside a held range: a row counts once however many columns or
        parts (a direction's turn point) show it."""
        sides = [self, self.peer] if self.peer else [self]
        # in Compare each run numbers its rows alike: a row is the run's and the row
        found = {
            (c.key if self.explicit else 0, r)
            for s in sides
            for c in s._curves
            for r in c.feed._outside
        }
        return len(found)

    def set_view(self, **changed: Any) -> None:
        """A switch turned: every curve, on both axes, follows (and so do the ones still to come)."""
        if all(self.view[key] == value for key, value in changed.items()):
            return
        self.view.update(changed)
        for side in (self, self.peer) if self.peer else (self,):
            for feed in [c.feed for c in side._curves] + [side._spare]:
                if feed is None:
                    continue
                if (
                    "log_x" in changed
                    or "log_y" in changed
                    or "last" in changed
                    or "n" in changed
                ):
                    feed._refresh(scales="log_x" in changed or "log_y" in changed)
                else:  # fit: the points stay, the axes are read again on the next flush
                    feed._schedule()
                if "log_x" in changed:
                    feed.logXChanged.emit()
                if "log_y" in changed:
                    feed.logYChanged.emit()
                feed.viewChanged.emit()

    def _new_feed(self, y: str) -> PlotFeed:
        feed = PlotFeed(self)
        feed._family = (
            self  # after the scales: a curve that is new takes the ones the others have
        )
        self._name(feed, y)
        return feed

    def _name(self, feed: PlotFeed, y: str) -> None:
        o, x = self.options, self.x
        title = o.y2_title if self.right else o.y_title  # replaces the quantity's name
        feed.xName, feed.xUnit = o.x_title or self._label(x), self._units.get(x, "")
        feed.yName, feed.yUnit = title or self._label(y), self._units.get(y, "")
        feed._axis_y = None
        if self.by is None and len(self.ys) > 1:  # the axis serves every y column
            units = {self._units.get(n, "") for n in self.ys}
            names = title or ", ".join(self._label(n) for n in self.ys)
            feed._axis_y = (names, units.pop() if len(units) == 1 else "")
        feed.axesChanged.emit()

    def _add(self, key: object, y: str, text: str | None = None) -> _Curve:
        feed = self._spare or self._new_feed(y)
        self._name(feed, y)
        o = self.options
        named = o.colors.get(y) or (
            palette.RIGHT[o.y2.index(y) % len(palette.RIGHT)]
            if self.right and not self.explicit
            else ""
        )
        if self.by and o.y2 and not named:
            named = "blue"  # a family beside a right one: a hue each, a shade for every value
        tone = self._made - self._slot if self.by else 0
        curve = _Curve(key, feed, y, -1 if key is _OTHERS else self._made, text=text)
        curve.legend = not (
            self.right and (self.by or self.explicit)
        )  # one family, one entry
        if named and key is not _OTHERS:
            curve.shades = palette.tinted(named, tone)
        self._made += key is not _OTHERS
        self._curves.append(curve)
        self._spare = None  # the spare is the first curve's feed: never without both
        return curve

    def _add_part(
        self, head: _Curve, dashed: bool, cycle: int, text: str | None = None
    ) -> _Curve:
        """A further part of the curve `head`: the same colour, no legend entry of its own."""
        feed = self._new_feed(head.y)
        part = _Curve(
            head.key,
            feed,
            head.y,
            head.colour,
            legend=False,
            dashed=dashed,
            cycle=cycle,
            text=head.text if text is None else text,
        )
        part.shades = head.shades
        self._curves.append(part)
        head.parts.append(part)
        self._dirty = True
        return part

    def add_run(
        self,
        text: str,
        colour: int,
        xs: Sequence[float],
        ys: Sequence[float],
        parts: Sequence[tuple[bool, int, Sequence[int], int]],
        name: str = "",
        y: str | None = None,
    ) -> None:
        """One whole curve (Compare), labelled `text`, in palette slot `colour`, from its points and its
        `parts` (backward?, cycle, row indices, group). A part starts at the last point of the one
        before it when they are of one group, so the line stays whole; a plot that does not draw
        directions gives `(False, 1, ...)` parts."""
        key = len([c for c in self._curves if c.legend])
        head: _Curve | None = None
        before: tuple[int, Sequence[int]] | None = None
        for backward, cycle, rows, group in parts or [(False, 1, range(len(xs)), 0)]:
            px = [float(xs[i]) for i in rows]
            py = [float(ys[i]) for i in rows]
            ids = list(rows)  # the run's own row numbers, the same on both axes
            if before is not None and before[0] == group and before[1]:
                px.insert(0, float(xs[before[1][-1]]))
                py.insert(0, float(ys[before[1][-1]]))
                ids.insert(0, before[1][-1])
            if head is None:
                head = self._add(key, y or self.ys[0], text)
                head.colour = colour
                head.dashed, head.cycle = backward, cycle
                part = head
            else:
                part = self._add_part(head, backward, cycle)
            part.feed.append(px, py, ids)
            before = (group, rows)
        if head is None:  # no points at all: the curve is still named
            head = self._add(key, y or self.ys[0], text)
            head.colour = colour
        for curve in head.parts:
            curve.name = name
        self.seriesChanged.emit()

    @property
    def feed(self) -> PlotFeed:
        """The first curve's feed (the one the axes are read from)."""
        return self._curves[0].feed if self._curves else self._spare  # type: ignore[return-value]

    def _own(self) -> tuple[float, float, float, float]:
        feeds = [c.feed for c in self._curves] or [self._spare]
        for f in feeds:
            f._slide()  # type: ignore[union-attr]
        return (
            min(f._xmin for f in feeds if f is not None),
            max(f._xmax for f in feeds if f is not None),
            min(f._ymin for f in feeds if f is not None),
            max(f._ymax for f in feeds if f is not None),
        )

    def extent(self) -> tuple[float, float, float, float]:
        """One x axis for both sides: the union of what each side holds."""
        x0, x1, y0, y1 = self._own()
        if self.peer:
            x0, x1 = min(x0, self.peer._own()[0]), max(x1, self.peer._own()[1])
        return x0, x1, y0, y1

    def touched(self, feed: PlotFeed) -> None:
        """A curve took points: the others redraw too, when the axes may have moved (the
        extent of the family changed)."""
        extent = self.extent()
        if extent == self._seen and not self.view["last"]:
            return
        self._seen = extent
        for curve in self._curves + (self.peer._curves if self.peer else []):
            if curve.feed is not feed:
                curve.feed._schedule()

    # --- the data ----------------------------------------------------------------------------------

    def append_rows(self, rows: list[Mapping[str, object]]) -> None:
        """Add points as a run sends them (a column a row lacks is not a number)."""
        names = dict.fromkeys([self.x, *self.ys, *([self.by] if self.by else [])])
        self.append_columns({n: [row.get(n) for row in rows] for n in names})

    def append_columns(self, columns: Mapping[str, Sequence[object]]) -> None:
        """Add points by column (a saved run). A y column that is missing adds nothing."""
        xs = [_number(v) for v in columns.get(self.x, ())]
        rows = range(self._row, self._row + len(xs))
        self._row += len(xs)
        if self.by is None:
            for curve in [c for c in self._curves if c.legend]:
                ys = [_number(v) for v in columns.get(curve.y, ())]
                self._put(curve, xs, ys, rows)
            self._told()
            return
        y = self.ys[0]
        ys = [_number(v) for v in columns.get(y, ())]
        values = columns.get(self.by, ())
        buckets: dict[int, tuple[_Curve, list[float], list[float], list[int]]] = {}
        before = len(self._curves)
        for i in range(min(len(xs), len(ys), len(values))):
            value = values[i]
            if value is None or (isinstance(value, float) and math.isnan(value)):
                continue
            try:
                curve = self._curve_for(value, y)
            except TypeError:  # a list cannot tell curves apart
                continue
            bucket = buckets.setdefault(id(curve), (curve, [], [], []))
            bucket[1].append(xs[i])
            bucket[2].append(ys[i])
            bucket[3].append(rows[i])
        for curve, cx, cy, cr in buckets.values():
            if curve in self._curves:  # not one a later value of the batch pushed out
                self._put(curve, cx, cy, cr)
        if len(self._curves) != before:
            self._dirty = True
        self._told()

    def _told(self) -> None:
        if self._dirty:
            self._dirty = False
            self.seriesChanged.emit()

    def _put(
        self, head: _Curve, xs: list[float], ys: list[float], rows: Sequence[int]
    ) -> None:
        """Add points to the curve `head`; with directions, at the end of its last part or of a new one
        where x turns round (the turn point ends its part; the next part starts from it, so the line
        stays whole)."""
        if not self.directions:
            head.feed.append(xs, ys, rows)
            return
        part = head.parts[-1]
        run_x: list[float] = []
        run_y: list[float] = []
        run_r: list[int] = []
        for x, y, r in zip(xs, ys, rows):
            if math.isfinite(x):
                head.span = (min(head.span[0], x), max(head.span[1], x))
                if head.last is not None:
                    step = x - head.last[0]
                    if abs(step) > _SAME * (head.span[1] - head.span[0]):
                        now = 1 if step > 0 else -1
                        if head.sign == 0:
                            head.sign = now
                            if now < 0:  # it began going back
                                head.dashed, head.cycles, self._dirty = True, 0, True
                        elif now != head.sign:
                            head.sign = now
                            if run_x:
                                part.feed.append(run_x, run_y, run_r)
                            head.cycles += 1 if now > 0 else 0
                            part = self._add_part(head, now < 0, max(head.cycles, 1))
                            run_x, run_y, run_r = map(list, zip(head.last))
                head.last = (x, y, r)
            run_x.append(x)
            run_y.append(y)
            run_r.append(r)
        if run_x:
            part.feed.append(run_x, run_y, run_r)

    def _curve_for(self, value: object, y: str) -> _Curve:
        found = self._by.get(value)
        if found is not None:
            return found
        if len(self._by) < MAX_CURVES:
            found = self._by[value] = self._add(value, y)
            return found
        if self._others is None:
            self._others = self._add(_OTHERS, y)
        self._others.distinct.add(value)
        return self._others

    # --- what QML reads ----------------------------------------------------------------------------

    def series(self) -> list[dict[str, Any]]:
        out = []
        for curve in self._curves:
            others = curve.key is _OTHERS
            if curve.text is not None:
                label, value = curve.text, curve.key
            elif self.by is None:
                label, value = self._label(curve.y), None
            elif others:
                label, value = "", None
            else:
                label, value = self._family_label(curve.key), curve.key
            out.append(
                {
                    "name": curve.y if self.by is None else self.by,
                    "label": label,
                    "unit": self._units.get(curve.y, ""),
                    "colour": curve.colour,
                    "feed": curve.feed,
                    "value": value,
                    "others": others,
                    "count": len(curve.distinct) if others else 1,
                    "legend": curve.legend,
                    "dashed": curve.dashed,
                    "cycle": curve.cycle,
                    "shades": curve.shades and list(curve.shades),  # a list for QML
                    "quantity": curve.text is None
                    or curve.text != curve.name,  # else a run's name: the user's words
                }
            )
        return out

    def _family_label(self, value: object) -> str:
        assert self.by is not None
        unit = self._units.get(self.by, "")
        return family_label(self._label(self.by), value, unit)

    def retext(self, texts: Sequence[str], names: Sequence[str]) -> None:
        """Compare: the legend's texts and the runs' names, one each per whole curve in the order `add_run` made them."""
        heads = [c for c in self._curves if c.legend]
        for head, text, name in zip(heads, texts, names):
            for curve in head.parts:
                curve.text, curve.name = text, name

    def relabel(self, label: Callable[[str], str]) -> None:
        """The app's language changed."""
        self._label = label
        for curve in self._curves:
            self._name(curve.feed, curve.y)
        if self._spare is not None:
            self._name(self._spare, self.ys[0])


LEGS = ("up", "back")  # what a leg column holds


def title_parts(
    spec: LineSpec | MapSpec, label: Callable[[str], str], language: str
) -> dict[str, Any]:
    """`title` and `titleLabels` (`{x, ys}`, `label`led names): what QML words a title from.
    A declared title is the entry's `title` as it is, with no labels."""
    ids = title_ids(spec)
    if isinstance(spec, LineSpec) and spec.options.title:
        return {"title": say(spec.options.title, language)}
    labels = {"x": label(ids["x"]), "ys": [label(n) for n in ids["ys"]]}
    if isinstance(spec, MapSpec):  # a map's title names its other axis too
        labels["y"] = label(spec.y)
    return {"titleLabels": labels}


def built_plots(
    spec: LineSpec | MapSpec,
    labels: Mapping[str, object],
    units: Mapping[str, str],
    language: str,
    parent: QObject,
    on_series: Callable[[], None] | None = None,
    explicit: bool = False,
) -> list[BuiltPlot]:
    """The feeds of one declared plot: one, or one for each leg when it names a leg column."""
    return [
        BuiltPlot(spec, labels, units, language, parent, on_series, explicit, leg)
        for leg in (LEGS if spec.leg is not None else ("",))
    ]


# --- the plots a run or a record declares, as feeds ---------------------------------------------------


def title_ids(spec: LineSpec | MapSpec) -> dict[str, Any]:
    """The column ids a plot's title is made of: `{x, ys}` (a map names its z column)."""
    ys = [spec.z] if isinstance(spec, MapSpec) else list(spec.ys)
    return {"x": spec.x, "ys": ys}


class BuiltPlot:
    """One declared plot as its feed: a `CurvesFeed` for lines, a `MapFeed` for a map, named in
    `language` from the column `labels` and `units`. `entry()` is what the bridges give QML."""

    def __init__(
        self,
        spec: LineSpec | MapSpec,
        labels: Mapping[str, object],
        units: Mapping[str, str],
        language: str,
        parent: QObject,
        on_series: Callable[[], None] | None = None,
        explicit: bool = False,
        leg: str = "",
    ) -> None:
        # a plot that names a leg column ("up" or "back") is built once for each leg, which takes
        # only its leg's points; a run whose points have no leg is drawn whole by the "up" one
        self.leg, self.legged = leg, False
        self.spec, self.labels, self.units, self.language = (
            spec,
            labels,
            units,
            language,
        )
        self.curves: CurvesFeed | None = None
        self.y2: CurvesFeed | None = None  # the right axis's curves
        self.map: MapFeed | None = None
        if isinstance(spec, LineSpec):
            options = spoken(spec.options, language)
            for right in (False, True) if options.y2 else (False,):
                made = CurvesFeed(
                    spec.x,
                    list(options.y2) if right else spec.ys,
                    spec.by,
                    spec.log_x,
                    spec.log_y,
                    self._label,
                    units,
                    parent,
                    directions=spec.directions,
                    explicit=explicit,
                    options=options,
                    right=right,
                    slot=0 if spec.by or not right else len(spec.ys),
                )
                if on_series is not None:
                    made.seriesChanged.connect(on_series)
                if right:
                    self.y2, made.peer, self.curves.peer = made, self.curves, made
                    made.view = self.curves.view
                else:
                    self.curves = made
            self.feed: QObject = self.curves.feed  # type: ignore[union-attr]
        else:
            self.map = MapFeed(spec.scale, spec.xs, spec.ys, parent)
            self._name_map()
            self.feed = self.map

    def _label(self, name: str) -> str:
        from nanoapp.bridges._text import column_label

        return column_label(self.labels, name, self.language)

    def _each(self) -> list[CurvesFeed]:
        return [c for c in (self.curves, self.y2) if c is not None]

    def _name_map(self) -> None:
        spec, units = self.spec, self.units
        assert isinstance(spec, MapSpec) and self.map is not None
        self.map.xName, self.map.xUnit = self._label(spec.x), units.get(spec.x, "")
        self.map.yName, self.map.yUnit = self._label(spec.y), units.get(spec.y, "")
        self.map.zName, self.map.zUnit = self._label(spec.z), units.get(spec.z, "")

    def _mine(self, leg: object) -> bool:
        """Whether a point with this leg value is drawn here."""
        if leg in LEGS:
            self.legged = True
            return leg == self.leg
        return self.leg == LEGS[0]

    def append_rows(self, rows: list[Mapping[str, object]]) -> None:
        column = getattr(self.spec, "leg", None)
        if column is not None:
            rows = [row for row in rows if self._mine(row.get(column))]
        for curves in self._each():
            curves.append_rows(rows)
        if self.map is not None:
            spec = self.spec
            assert isinstance(spec, MapSpec)
            self.map.append(
                [_number(r.get(spec.x)) for r in rows],
                [_number(r.get(spec.y)) for r in rows],
                [_number(r.get(spec.z)) for r in rows],
            )

    def append_columns(self, columns: Mapping[str, Sequence[object]]) -> None:
        column = getattr(self.spec, "leg", None)
        if column is not None:
            first = next(iter(columns.values()), ())
            legs = columns.get(column) or [None] * len(first)
            mine = [self._mine(leg) for leg in legs]
            columns = {
                name: [v for v, keep in zip(values, mine) if keep]
                for name, values in columns.items()
            }
        for curves in self._each():
            curves.append_columns(columns)
        if self.map is not None:
            spec = self.spec
            assert isinstance(spec, MapSpec)
            xs, ys, zs = (
                [_number(v) for v in columns.get(name, ())]
                for name in (spec.x, spec.y, spec.z)
            )
            n = min(len(xs), len(ys), len(zs))
            self.map.append(xs[:n], ys[:n], zs[:n])

    def relabel(self, language: str) -> None:
        self.language = language
        for curves in self._each():
            curves.options = spoken(self.spec.options, language)  # type: ignore[union-attr]
            curves.relabel(self._label)
        if self.map is not None:
            self._name_map()

    def title(self) -> str:
        spec = self.spec
        if isinstance(spec, MapSpec):
            return say(spec.label, self.language) or self._label(spec.z)
        return (
            say(spec.options.title, self.language) or f"{', '.join(spec.ys)} / {spec.x}"
        )

    def flush(self) -> None:
        """Bring the feeds up to date now (a saved run is drawn at once)."""
        for curves in self._each():
            for entry in curves.series():
                entry["feed"].flush()
        if self.map is not None:
            self.map.flush()

    def entry(self) -> dict[str, Any]:
        spec = self.spec
        if isinstance(spec, MapSpec):
            return {
                "title": self.title(),
                **title_parts(self.spec, self._label, self.language),
                "kind": "map",
                "feed": self.feed,
                "logX": False,
                "logY": False,
                "series": [],
                "map": {"x": spec.x, "y": spec.y, "z": spec.z, "scale": spec.scale},
                "leg": self.leg,
                "legged": self.legged,
            }
        assert self.curves is not None
        o = spec.options
        return {
            "title": self.title(),
            **title_parts(self.spec, self._label, self.language),
            "kind": "lines",
            "feed": self.curves.feed,
            "logX": spec.log_x
            or bool(o.start.get("log_x")),  # a start key may turn the axis log
            "logY": spec.log_y,
            "directions": spec.directions,
            "series": [s for curves in self._each() for s in curves.series()],
            "y2Feed": self.y2.feed if self.y2 else None,
            "last": 0 if self.curves.explicit else o.last or 0,
            "ranged": any((o.x_range, o.y_range, o.y2_range)),
            "style": spec.options.style,
            "refs": [r._asdict() for r in self.curves.options.lines],  # type: ignore[union-attr]
            "map": {},
            "leg": self.leg,
            "legged": self.legged,
        }

    def delete(self) -> None:
        for feeds in (*self._each(), self.map):
            if feeds is not None:
                feeds.deleteLater()
