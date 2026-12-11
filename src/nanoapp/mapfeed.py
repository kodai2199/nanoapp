"""The cells of one map: z over an (x, y) grid, filled in any order as points arrive (M6.4, D9).

`MapFeed` keeps the grid (declared, or the sorted distinct x and y values met so far), the value of
every cell that has one, and what a painted item needs to draw them: the size, the axes, a cell's
value, the range of z for the scale, and the cell under the mouse. `changed` comes at most ten
times a second however fast the points arrive. The placing of points on a declared grid is the
same rule as Export's (`nanoapp_core.export._within`), mirrored here because the export module
needs pyarrow to import; `tests/bridges/test_plot_feeds_m64.py` holds the two to the same answers.
"""

from __future__ import annotations

import bisect
import math
import time
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from nanoapp.formatting import reading_parts

UPDATE_MS = 100  # at most ten `changed` a second
MAX_CELLS = (
    400 * 400
)  # a map whose grid is not declared past this many cells is skipped
SCALES = ("linear", "log", "symmetric")


def _nearest(order: list[int], ordered: list[float], value: float) -> int:
    """The index (in the grid as given) of the grid value closest to `value` (the lower on a tie)."""
    at = bisect.bisect_left(ordered, value)
    if at == 0:
        pick = 0
    elif at == len(ordered) or value - ordered[at - 1] <= ordered[at] - value:
        pick = at - 1
    else:
        pick = at
    return order[pick]


class _Axis:
    """One axis of the grid: declared (in the order given) or growing (sorted, distinct)."""

    def __init__(self, declared: Sequence[float] | None) -> None:
        self.declared = declared is not None
        if declared is not None:
            self.values: list[float] = list(dict.fromkeys(float(v) for v in declared))
            self.order = sorted(range(len(self.values)), key=self.values.__getitem__)
            self.ordered = [self.values[i] for i in self.order]
            self.low = (
                self.ordered[1] - self.ordered[0] if len(self.ordered) > 1 else math.inf
            )
            self.high = (
                self.ordered[-1] - self.ordered[-2]
                if len(self.ordered) > 1
                else math.inf
            )
        else:
            self.values = []
            self.known: set[float] = set()

    def place(self, value: float) -> float | None:
        """The grid value this point lands on; None when it is past an end of a declared grid by
        more than the end's gap (Export's rule), or the axis is growing and `value` is new (then
        it is added)."""
        if not self.declared:
            if value not in self.known:
                self.known.add(value)
                bisect.insort(self.values, value)
            return value
        if not self.ordered:
            return None
        pick = _nearest(self.order, self.ordered, value)
        past_low = self.ordered[0] - value > self.low * (1 + 1e-9)
        past_high = value - self.ordered[-1] > self.high * (1 + 1e-9)
        return None if past_low or past_high else self.values[pick]


class _Stats:
    """What the colour scale needs of the cells' values, kept as they arrive: how many, the
    extremes, how many are positive and their extremes, the largest magnitude. A cell written
    again that was an extreme leaves them `stale`: the feed counts them over from the cells."""

    def __init__(self) -> None:
        self.count = 0
        self.low = math.inf
        self.high = -math.inf
        self.positive = 0
        self.pos_low = math.inf
        self.pos_high = -math.inf
        self.big = 0.0
        self.stale = False

    def add(self, value: float, old: float | None) -> None:
        if old is not None:
            self.count -= 1
            self.positive -= old > 0
            if (
                old <= self.low
                or old >= self.high
                or abs(old) >= self.big
                or (old > 0 and (old <= self.pos_low or old >= self.pos_high))
            ):
                self.stale = True
        self.count += 1
        self.low = min(self.low, value)
        self.high = max(self.high, value)
        self.big = max(self.big, abs(value))
        if value > 0:
            self.positive += 1
            self.pos_low = min(self.pos_low, value)
            self.pos_high = max(self.pos_high, value)

    def recount(self, values: Sequence[float]) -> None:
        self.__init__()  # type: ignore[misc]
        for value in values:
            self.add(value, None)


class MapFeed(QObject):
    """The cells of one map.

    Properties (read by QML): `columns`, `rows` (the grid's size), `xs`, `ys` (its axes), `filled`
    (cells with a value), `zRange` ([lo, hi] of the scale, [] while nothing can be drawn), `hidden`
    (cells a log scale cannot show: not positive), `canLog` (some cell is positive), `skipped` (the grid was not declared and has
    more than 160,000 cells: nothing is kept), `off` (points left out: past the end of a declared
    grid), `dropped` (points with no number in them), `declaredScale`; writable `scale` (the view's, which starts as the declared one), `xName`, `xUnit`, `yName`,
    `yUnit`, `zName`, `zUnit`. `changed` is the one signal, at most ten a second.
    """

    changed = Signal()
    namesChanged = Signal()
    scaleChanged = Signal()

    def __init__(
        self,
        scale: str = "linear",
        xs: Sequence[float] | None = None,
        ys: Sequence[float] | None = None,
        parent: QObject | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent)
        self._scale = scale if scale in SCALES else "linear"
        self._declared_scale = self._scale
        self._declared = (xs, ys)
        self._clock = clock
        self._names = {"x": "", "xu": "", "y": "", "yu": "", "z": "", "zu": ""}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)
        self._last = -1e9
        self._init_data()

    def _init_data(self) -> None:
        xs, ys = self._declared
        self._x = _Axis(xs)
        self._y = _Axis(ys)
        self._cells: dict[tuple[float, float], float] = {}
        self._off = 0
        self._dropped = 0
        self._skipped = False
        self._range: tuple[list[float], int] | None = None
        self._stats = _Stats()
        self._dirty: dict[tuple[float, float], None] = {}
        # grid changes (a new axis value, a clear): the item's image is made again
        self._epoch = getattr(self, "_epoch", 0) + 1
        self._index: tuple[dict[float, int], dict[float, int]] | None = None

    # --- the data ----------------------------------------------------------------------------------

    @Slot("QVariantList", "QVariantList", "QVariantList")
    def append(self, xs: list[float], ys: list[float], zs: list[float]) -> None:
        """Add points (a batch as a run sends it); each fills the cell it lands on."""
        if self._skipped:
            return
        cells, gx, gy = self._cells, self._x, self._y
        grown = False
        for x, y, z in zip(xs, ys, zs):
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                self._dropped += 1
                continue
            before = len(gx.values), len(gy.values)
            px, py = gx.place(x), gy.place(y)
            # an off-grid point can still have grown the other, growing axis
            if before != (len(gx.values), len(gy.values)):
                grown = True
                if self._too_big():
                    self._skip()
                    break
            if px is None or py is None:
                self._off += 1
                continue
            key = (px, py)
            self._stats.add(z, cells.get(key))
            cells[key] = z
            self._dirty[key] = None
        if grown:
            self._index = None
            self._epoch += 1
        self._range = None
        self._schedule()

    def _too_big(self) -> bool:
        """Export's rule: a grid not declared (on both axes) is skipped past the cap."""
        if self._x.declared and self._y.declared:
            return False
        return len(self._x.values) * len(self._y.values) > MAX_CELLS

    def _skip(self) -> None:
        self._skipped = True
        self._cells = {}
        self._stats = _Stats()
        self._dirty = {}
        self._epoch += 1
        self._x = _Axis(self._declared[0] if self._x.declared else None)
        self._y = _Axis(self._declared[1] if self._y.declared else None)

    @Slot()
    def clear(self) -> None:
        self._init_data()
        self._schedule()

    # --- the updates, at most ten a second ---------------------------------------------------------

    def _schedule(self) -> None:
        if self._timer.isActive():
            return
        since = (self._clock() - self._last) * 1000
        self._timer.start(max(0, int(UPDATE_MS - since)))

    @Slot()
    def flush(self) -> None:
        """Tell the painted item now (what the timer does, at most ten times a second)."""
        self._timer.stop()
        self._last = self._clock()
        self.changed.emit()

    # --- what an item draws ------------------------------------------------------------------------

    def _indices(self) -> tuple[dict[float, int], dict[float, int]]:
        if self._index is None:
            self._index = (
                {v: i for i, v in enumerate(self._x.values)},
                {v: i for i, v in enumerate(self._y.values)},
            )
        return self._index

    @Slot(int, int, result="QVariant")
    def cell(self, column: int, row: int) -> float | None:
        """The value of the cell at `column` (x) and `row` (y); None when empty or off the grid."""
        xs, ys = self._x.values, self._y.values
        if not (0 <= column < len(xs) and 0 <= row < len(ys)):
            return None
        return self._cells.get((xs[column], ys[row]))

    def filled_cells(self) -> list[tuple[int, int, float]]:
        """Every cell that has a value as (column, row, z): what an item paints."""
        ix, iy = self._indices()
        return [(ix[x], iy[y], z) for (x, y), z in self._cells.items()]

    @property
    def epoch(self) -> int:
        """Counts grid changes (an axis grew, a clear, a skip): `take_changes` is only the
        cells since the last call while this stays the same."""
        return self._epoch

    def take_changes(self) -> list[tuple[int, int, float]]:
        """The cells written since the last call, `(column, row, z)`: the item paints just those."""
        ix, iy = self._indices()
        cells = self._cells
        out = [(ix[x], iy[y], cells[(x, y)]) for x, y in self._dirty if (x, y) in cells]
        self._dirty = {}
        return out

    def drop_changes(self) -> None:
        self._dirty = {}

    def _counted(self) -> _Stats:
        stats = self._stats
        if stats.stale:
            stats.recount(self._cells.values())
        return stats

    def _zrange(self) -> tuple[list[float], int]:
        if self._range is None:
            stats = self._counted()
            hidden = 0
            out: list[float] = []
            if stats.count:
                if self._scale == "log":
                    hidden = stats.count - stats.positive
                    if stats.positive:
                        out = [stats.pos_low, stats.pos_high]
                elif self._scale == "symmetric":
                    largest = stats.big or 1.0
                    out = [-largest, largest]
                else:
                    out = [stats.low, stats.high]
            self._range = (out, hidden)
        return self._range

    def norm(self, z: float) -> float | None:
        """Where `z` lies on the colour scale, 0..1; None when the scale cannot show it (not
        positive on a log scale, or nothing to scale yet)."""
        span = self._zrange()[0]
        if not span:
            return None
        lo, hi = span
        if self._scale == "log":
            if z <= 0:
                return None
            lo, hi, z = math.log10(lo), math.log10(hi), math.log10(z)
        return (z - lo) / ((hi - lo) or 1.0)

    @Slot(int, int, result="QVariantMap")
    def at(self, column: int, row: int) -> dict[str, Any]:
        """The reading of a cell: `{column, row, x, y, z, xText, yText, zText}` (z None and no
        text when empty); `{}` off the grid."""
        xs, ys = self._x.values, self._y.values
        if not (0 <= column < len(xs) and 0 <= row < len(ys)):
            return {}
        x, y, z = xs[column], ys[row], self.cell(column, row)
        n = self._names
        return {
            "column": column,
            "row": row,
            "x": x,
            "y": y,
            "z": z,
            "xText": _say(n["x"], reading_parts(x, n["xu"])),
            "yText": _say(n["y"], reading_parts(y, n["yu"])),
            "zText": "" if z is None else _say(n["z"], reading_parts(z, n["zu"])),
        }

    @Slot(float, float, result="QVariantMap")
    def atFraction(self, fx: float, fy: float) -> dict[str, Any]:
        """The cell under a place on the drawn grid: `fx` from the left edge, `fy` from the bottom
        edge, both 0..1 (every cell is as wide as the next); `{}` outside."""
        nx, ny = len(self._x.values), len(self._y.values)
        if not (nx and ny and 0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
            return {}
        return self.at(min(int(fx * nx), nx - 1), min(int(fy * ny), ny - 1))

    # --- properties --------------------------------------------------------------------------------

    @Property(int, notify=changed)
    def columns(self) -> int:
        return len(self._x.values)

    @Property(int, notify=changed)
    def rows(self) -> int:
        return len(self._y.values)

    @Property("QVariantList", notify=changed)
    def xs(self) -> list[float]:
        return list(self._x.values)

    @Property("QVariantList", notify=changed)
    def ys(self) -> list[float]:
        return list(self._y.values)

    @Property(int, notify=changed)
    def filled(self) -> int:
        return len(self._cells)

    @Property("QVariantList", notify=changed)
    def zRange(self) -> list[float]:
        return list(self._zrange()[0])

    @Property(int, notify=changed)
    def hidden(self) -> int:
        return self._zrange()[1]

    @Property(bool, notify=changed)
    def canLog(self) -> bool:
        """Whether any cell is positive: the log scale has something to show."""
        return self._counted().positive > 0

    @Property(bool, notify=changed)
    def skipped(self) -> bool:
        return self._skipped

    @Property(int, notify=changed)
    def off(self) -> int:
        return self._off

    @Property(int, notify=changed)
    def dropped(self) -> int:
        return self._dropped

    def _set_scale(self, value: str) -> None:
        """The view's colour scale (the map card's Linear | Log | Symmetric); the declared one
        until it is chosen."""
        if value in SCALES and value != self._scale:
            self._scale = value
            self._range = None
            self.scaleChanged.emit()
            self.flush()

    scale = Property(str, lambda self: self._scale, _set_scale, notify=scaleChanged)

    @Property(str, constant=True)
    def declaredScale(self) -> str:
        return self._declared_scale

    def _set_name(self, key: str, value: str) -> None:
        if self._names[key] != value:
            self._names[key] = value
            self.namesChanged.emit()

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
    zName = Property(
        str,
        lambda self: self._names["z"],
        lambda self, v: self._set_name("z", v),
        notify=namesChanged,
    )
    zUnit = Property(
        str,
        lambda self: self._names["zu"],
        lambda self, v: self._set_name("zu", v),
        notify=namesChanged,
    )


def _say(name: str, parts: tuple[str, str]) -> str:
    number, unit = parts
    return " ".join(p for p in (name, number, unit) if p)
