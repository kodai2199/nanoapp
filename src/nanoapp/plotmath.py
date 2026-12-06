"""The arithmetic of the plot: thinning a curve to its pixels, ticks, SI parts, the nearest point.

Pure Python, no Qt. The curve is drawn by Qt Quick Shapes from the thinned points only; everything the
eye reads (ticks, labels, the reading under the cursor) comes from here.
"""

from __future__ import annotations

import math
from bisect import bisect_left

PREFIXES = {
    -15: "f",
    -12: "p",
    -9: "n",
    -6: "µ",
    -3: "m",
    0: "",
    3: "k",
    6: "M",
    9: "G",
}
_BIG = 1_000_000  # more points than this are never scanned one by one for a hover


def si(value: float | None, unit: str) -> tuple[str, str]:
    """The parts ("6.00", "µA") of a reading: the bench's own formatter, shared."""
    from nanoapp.bridges.bench import (
        format_reading,
    )  # late: the bridges import the plot

    return format_reading(value, unit)


def _finite_all(values: list[float]) -> bool:
    # A sum that is finite has no nan or inf in it (an overflow only sends us to the slow path).
    try:
        return math.isfinite(sum(values))
    except TypeError:
        return False


class _Run:
    """The consecutive points that fall in one pixel column: first, smallest, largest, last."""

    __slots__ = ("col", "first", "last", "lo", "hi")

    def __init__(self, col: int, point: tuple[int, float, float]) -> None:
        self.col = col
        self.first = self.last = self.lo = self.hi = point

    def add(self, point: tuple[int, float, float]) -> None:
        self.last = point
        if point[2] < self.lo[2]:
            self.lo = point
        if point[2] > self.hi[2]:
            self.hi = point


class Thinner:
    """A curve reduced to the smallest and largest y of each pixel column, grown a batch at a time.

    The x range `lo`..`hi` is cut into `columns`. Points are taken in order of arrival, so a loop
    that comes back over its own x (a hysteresis sweep) keeps its two passes apart: a column is a
    run of consecutive points, and every run gives its smallest and largest y. The first and the
    last point are always kept. Points that are not finite are left out. Appending costs time in
    the new points only; a point outside the range is refused (`extend` returns False and changes
    nothing), and the caller builds a new `Thinner` for the new range.
    """

    def __init__(self, lo: float, hi: float, columns: int) -> None:
        self.lo = float(lo)
        self.hi = float(hi)
        self.columns = max(1, int(columns))
        self._scale = self.columns / (self.hi - self.lo) if self.hi > self.lo else 0.0
        self._done: list[tuple[int, float, float]] = []
        self._run: _Run | None = None
        self._first_run = True
        self._seen = 0  # points received, finite or not: the arrival index
        self._last_x = -math.inf

    def _col(self, x: float) -> int:
        return min(self.columns - 1, max(0, int((x - self.lo) * self._scale)))

    def _close(self) -> None:
        run = self._run
        assert run is not None
        found = {run.lo, run.hi}
        if self._first_run:
            found.add(run.first)
            self._first_run = False
        self._done.extend(sorted(found))

    def extend(self, xs: list[float], ys: list[float]) -> bool:
        """Take the next points; False (and nothing taken) if one lies outside the range."""
        n = len(xs)
        if n == 0:
            return True
        if n >= 8 and _finite_all(xs) and _finite_all(ys) and xs == sorted(xs):
            if xs[0] < self.lo or xs[-1] > self.hi:
                return False
            if xs[0] >= self._last_x:
                self._extend_sorted(xs, ys)
                return True
        elif any(math.isfinite(x) and not self.lo <= x <= self.hi for x in xs):
            return False
        for x, y in zip(xs, ys):
            self._seen += 1
            if not (math.isfinite(x) and math.isfinite(y)):
                continue
            if not self.lo <= x <= self.hi:
                continue
            self._last_x = x
            point = (self._seen - 1, x, y)
            col = self._col(x)
            if self._run is None:
                self._run = _Run(col, point)
            elif self._run.col == col:
                self._run.add(point)
            else:
                self._close()
                self._run = _Run(col, point)
        return True

    def _extend_sorted(self, xs: list[float], ys: list[float]) -> None:
        """A batch in ascending x: one slice per column, found by bisection, min and max in C."""
        n = len(xs)
        base = self._seen
        self._seen += n
        start = 0
        while start < n:
            col = self._col(xs[start])
            end = (
                n
                if col == self.columns - 1
                else bisect_left(xs, col + 1, start, n, key=self._col)
            )
            window = ys[start:end]
            low, high = min(window), max(window)
            lo_at = start + window.index(low)
            hi_at = start + window.index(high)
            last = end - 1
            if self._run is not None and self._run.col == col:
                run = self._run
                if low < run.lo[2]:
                    run.lo = (base + lo_at, xs[lo_at], low)
                if high > run.hi[2]:
                    run.hi = (base + hi_at, xs[hi_at], high)
                run.last = (base + last, xs[last], ys[last])
            else:
                if self._run is not None:
                    self._close()
                run = _Run(col, (base + start, xs[start], ys[start]))
                run.lo = (base + lo_at, xs[lo_at], low)
                run.hi = (base + hi_at, xs[hi_at], high)
                run.last = (base + last, xs[last], ys[last])
                self._run = run
            start = end
        self._last_x = xs[-1]

    def points(self) -> tuple[list[float], list[float]]:
        """The thinned line: x and y lists, in order of arrival."""
        found = list(self._done)
        run = self._run
        if run is not None:
            extra = {run.lo, run.hi, run.last}
            if self._first_run:
                extra.add(run.first)
            found.extend(sorted(extra))
        return [p[1] for p in found], [p[2] for p in found]


def thin(
    xs: list[float],
    ys: list[float],
    columns: int,
    lo: float | None = None,
    hi: float | None = None,
) -> tuple[list[float], list[float]]:
    """The smallest and the largest y of each pixel column, in order; about 2 points a column.

    The range defaults to that of the finite x. Few points come back as they are.
    """
    if lo is None or hi is None:
        finite = [x for x in xs if math.isfinite(x)]
        if not finite:
            return [], []
        lo, hi = min(finite), max(finite)
    if len(xs) <= 2 * columns:
        keep = [(x, y) for x, y in zip(xs, ys) if math.isfinite(x) and math.isfinite(y)]
        if len(keep) == len(xs):
            return list(xs), list(ys)
        return [p[0] for p in keep], [p[1] for p in keep]
    thinner = Thinner(lo, hi, columns)
    thinner.extend(xs, ys)
    return thinner.points()


# --- ticks -----------------------------------------------------------------------------------------


def _clean(value: float) -> float:
    """A multiple of a step without the float noise (0.30000000000000004 -> 0.3)."""
    return float(f"{value:.12g}") + 0.0


def _step(span: float, about: int) -> float:
    raw = span / max(1, about)
    power = 10.0 ** math.floor(math.log10(raw))
    for factor in (1, 2, 5, 10):
        if raw <= factor * power * 1.0000001:
            return factor * power
    return 10 * power  # pragma: no cover


def nice_ticks(lo: float, hi: float, about: int = 5) -> list[float]:
    """Ticks inside `lo`..`hi` stepping by 1, 2 or 5 times a power of ten; `about` of them."""
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return []
    lo, hi = min(lo, hi), max(lo, hi)
    if lo == hi:
        return [lo]
    step = _step(hi - lo, about)
    first = math.ceil(lo / step - 1e-9)
    last = math.floor(hi / step + 1e-9)
    return [_clean(i * step) for i in range(first, last + 1)]


def nice_bounds(lo: float, hi: float, about: int = 5) -> tuple[float, float]:
    """The range widened to the ticks around it; a single value gets room on both sides."""
    lo, hi = min(lo, hi), max(lo, hi)
    if lo == hi:
        pad = abs(lo) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    step = _step(hi - lo, about)
    return (
        _clean(math.floor(lo / step + 1e-9) * step),
        _clean(math.ceil(hi / step - 1e-9) * step),
    )


def tick_text(value: float, step: float) -> str:
    """A tick label with only the digits the step needs ("0.5", "2", "1500", never "-0")."""
    if step > 0 and math.isfinite(step):
        decimals = max(0, min(12, -math.floor(math.log10(step) + 1e-9)))
    else:
        decimals = 0
    text = f"{value:.{decimals}f}"
    if float(text) == 0:
        text = f"{0:.{decimals}f}"
    return text


def _decade(value: float) -> float:
    exponent = math.log10(value)
    rounded = round(exponent)
    return float(rounded) if abs(exponent - rounded) < 1e-9 else exponent


def log_ticks(lo: float, hi: float) -> list[float]:
    """Ticks at the decades in `lo`..`hi` (positive); with 2 and 5 too when there are few decades."""
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo <= 0 or hi <= 0:
        return []
    lo, hi = min(lo, hi), max(lo, hi)
    first, last = math.floor(_decade(lo)), math.ceil(_decade(hi))
    multipliers = (1, 2, 5) if last - first <= 3 else (1,)
    found = []
    for exponent in range(first, last + 1):
        for factor in multipliers:
            value = float(f"{factor}e{exponent}")
            if lo * (1 - 1e-9) <= value <= hi * (1 + 1e-9):
                found.append(value)
    return found


def axis_prefix(lo: float, hi: float) -> tuple[str, float]:
    """One SI prefix and its factor for a whole axis ("µ", 1e-6), chosen from the larger end.

    A value of 500 or more of the next smaller prefix moves up (0.9 A is "0.9 A", not "900 mA").
    """
    biggest = max(
        (abs(v) for v in (lo, hi) if math.isfinite(v)),
        default=0.0,
    )
    if biggest == 0:
        return "", 1.0
    group = math.floor(math.log10(biggest) / 3) * 3
    if biggest / 10.0**group >= 500 and group < 9:
        group += 3
    group = max(-15, min(9, group))
    return PREFIXES[group], 10.0**group


# --- the nearest point -----------------------------------------------------------------------------


def nearest(
    xs: list[float], x: float, near: int = -1, ordered: bool | None = None
) -> int:
    """The index of the point whose x is closest to `x` (-1 if no x is finite).

    A sweep that only goes up or only goes down is a bisection. A loop (hysteresis) has several
    points at one x: the closest wins, and among equals the one nearest in order of arrival to
    `near` (the last point shown), else the first to arrive.
    """
    n = len(xs)
    if n == 0 or not math.isfinite(x):
        return -1
    if ordered is None:
        ordered = _finite_all(xs) and (
            xs == sorted(xs) or xs == sorted(xs, reverse=True)
        )
    if ordered and n > 1:
        ascending = xs[0] <= xs[-1]
        at = bisect_left(xs, x) if ascending else bisect_left(xs, -x, key=lambda v: -v)
        best = [i for i in (at - 1, at) if 0 <= i < n]
        return min(best, key=lambda i: (abs(xs[i] - x), i))
    best_at, best_gap = -1, math.inf
    for i in range(min(n, _BIG)):
        gap = abs(xs[i] - x)
        if gap < best_gap:
            best_at, best_gap = i, gap
        elif gap == best_gap and near >= 0 and abs(i - near) < abs(best_at - near):
            best_at = i
    return best_at
