"""The cells of one map: z over an (x, y) grid, filled in any order as points arrive (M6.4, D9).

`MapFeed` keeps the grid (declared, or the sorted distinct x and y values met so far), the value of
every cell that has one (in one flat array of floats, NaN where a point has not come: 4 000 000
cells take 32 MB), and what a painted item needs to draw them: the size, the axes, a cell's
value, the range of z for the scale, and the cell under the mouse. `changed` comes at most ten
times a second however fast the points arrive. The placing of points on a declared grid is the
same rule as the export's (`nanoapp_core.plotmodel.GridAxis`); `tests/bridges/test_plot_feeds.py`
holds the two to the same answers.
"""

from __future__ import annotations

import bisect
import math
from array import array
import time
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from nanoapp_core.numbers import reading_parts
from nanoapp_core.plotmodel import MAX_CELLS, SCALES, GridAxis

UPDATE_MS = 100  # at most ten `changed` a second


class _Axis:
    """One axis grid: declared (in the order given) or growing (sorted, distinct). `place` gives the
    index a value lands on; `grew` is where a growing axis took a new value (until the feed has
    moved its cells)."""

    def __init__(self, declared: Sequence[float] | None) -> None:
        self.declared = declared is not None
        self._grid = GridAxis(declared) if declared is not None else None
        self.values: list[float] = self._grid.values if self._grid else []
        self.grew: int | None = None
        self._hit: dict[float, int] = {}  # declared values met exactly: no search

    def place(self, value: float) -> int | None:
        """The index a point lands on; None past an end of a declared grid by more than that
        end's gap (the export's rule, `GridAxis.place`). On a growing axis a new `value` is added."""
        if self._grid is None:
            at = bisect.bisect_left(self.values, value)
            if at == len(self.values) or self.values[at] != value:
                self.values.insert(at, value)
                self.grew = at
            return at
        at = self._hit.get(value)
        if at is None:
            at = self._grid.place(value)
            if at is not None and self.values[at] == value:
                self._hit[value] = at
        return at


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
            if value == value:  # NaN: no point came
                self.add(value, None)


class MapFeed(QObject):
    """The cells of one map.

    Properties (read by QML): `columns`, `rows` (the grid's size), `xs`, `ys` (its axes), `filled`
    (cells with a value), `zRange` ([lo, hi] of the scale, [] while nothing can be drawn), `hidden`
    (cells a log scale cannot show: not positive), `canLog` (some cell is positive), `skipped` (the grid was not declared and has
    more than 4,000,000 cells: nothing is kept), `off` (points left out: past the end of a declared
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
        # z of the cell (column, row) at column * rows + row; NaN while no point has come
        self._z = _blank(len(self._x.values) * len(self._y.values))
        self._filled = 0
        self._off = 0
        self._dropped = 0
        self._skipped = False
        self._range: tuple[list[float], int] | None = None
        self._stats = _Stats()
        self._dirty = array(
            "I"
        )  # indexes into `_z` written since `take_changes`, each once
        self._flag = bytearray(len(self._z))  # which are in `_dirty`
        # grid changes (a new axis value, a clear): the item's image is made again
        self._epoch = getattr(self, "_epoch", 0) + 1

    # --- the data ----------------------------------------------------------------------------------

    @Slot("QVariantList", "QVariantList", "QVariantList")
    def append(self, xs: list[float], ys: list[float], zs: list[float]) -> None:
        """Add points (a batch as a run sends them); each fills the cell it lands on."""
        if self._skipped:
            return
        gx, gy, z_all, stats = self._x, self._y, self._z, self._stats
        dirty, flag = self._dirty, self._flag
        for x, y, z in zip(xs, ys, zs):
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                self._dropped += 1
                continue
            ix, iy = gx.place(x), gy.place(y)
            # an off-grid point can still have grown the other, growing axis
            if gx.grew is not None or gy.grew is not None:
                if self._too_big():
                    self._skip()
                    break
                self._grow()
                z_all, dirty, flag = self._z, self._dirty, self._flag
            if ix is None or iy is None:
                self._off += 1
                continue
            at = ix * len(gy.values) + iy
            old = z_all[at]
            if old != old:
                self._filled += 1
                old = None
            stats.add(z, old)
            z_all[at] = z
            if not flag[at]:
                flag[at] = 1
                dirty.append(at)
        self._range = None
        self._schedule()

    def _too_big(self) -> bool:
        """Export's rule: a grid not declared (on both axes) is skipped past the cap."""
        if self._x.declared and self._y.declared:
            return False
        return len(self._x.values) * len(self._y.values) > MAX_CELLS

    def _grow(self) -> None:
        """An axis took a value: the cells move to their places in the bigger array."""
        gx, gy = self._x, self._y
        nx, ny = len(gx.values), len(gy.values)
        ox, oy = nx - (gx.grew is not None), ny - (gy.grew is not None)
        old = self._z
        if gy.grew is None and gx.grew in (
            None,
            ox,
        ):  # nothing moves: new cells at the end
            old.extend(_blank(nx * ny - len(old)))
        else:
            new = _blank(nx * ny)
            for column in range(ox):
                to = (column + (gx.grew is not None and column >= gx.grew)) * ny
                if gy.grew is None:
                    new[to : to + oy] = old[column * oy : (column + 1) * oy]
                else:  # the rows from the new one on move one up
                    row = column * oy
                    new[to : to + gy.grew] = old[row : row + gy.grew]
                    new[to + gy.grew + 1 : to + ny] = old[row + gy.grew : row + oy]
            self._z = new
        gx.grew = gy.grew = None
        self.drop_changes()
        self._epoch += 1

    def _skip(self) -> None:
        self._skipped = True
        self._z = _blank(0)
        self._filled = 0
        self._stats = _Stats()
        self.drop_changes()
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

    @Slot(int, int, result="QVariant")
    def cell(self, column: int, row: int) -> float | None:
        """The value of the cell at `column` (x) and `row` (y); None when empty or off the grid."""
        ny = len(self._y.values)
        if not (0 <= column < len(self._x.values) and 0 <= row < ny):
            return None
        z = self._z[column * ny + row]
        return None if z != z else z

    def filled_cells(
        self, first: int = 0, stop: int | None = None
    ) -> list[tuple[int, int, float]]:
        """The cells that have a value, as (column, row, z), in the columns `first` up to `stop`:
        what an item paints."""
        ny = len(self._y.values)
        stop = len(self._x.values) if stop is None else stop
        out = []
        for column in range(first, stop):
            base = column * ny
            out += [
                (column, row, z)
                for row, z in enumerate(self._z[base : base + ny])
                if z == z
            ]
        return out

    @property
    def epoch(self) -> int:
        """Counts grid changes (an axis grew, a clear, a skip): `take_changes` is only the
        cells since the last call while this stays the same."""
        return self._epoch

    def take_changes(self, limit: int | None = None) -> list[tuple[int, int, float]]:
        """The cells written since the last call, `(column, row, z)`, the first `limit` of them
        (the rest stay for the next call): the item paints just those."""
        taken, self._dirty = (
            self._dirty[:limit],
            (array("I") if limit is None else self._dirty[limit:]),
        )
        ny, z, flag = len(self._y.values), self._z, self._flag
        for i in taken:
            flag[i] = 0
        return [(i // ny, i % ny, z[i]) for i in taken]

    def drop_changes(self) -> None:
        self._dirty = array("I")
        self._flag = bytearray(len(self._z))

    def _counted(self) -> _Stats:
        stats = self._stats
        if stats.stale:
            stats.recount(self._z)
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
        return self._filled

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


def _blank(n: int) -> array:
    """`n` cells that no point has come to."""
    return array("d", [math.nan]) * n


def _say(name: str, parts: tuple[str, str]) -> str:
    number, unit = parts
    return " ".join(p for p in (name, number, unit) if p)
