"""What a plot is, as data: pure Python, standard library only, no drawing.

One place decides what a plot shows. From a plot the experiment declares (`plot_spec`) and the
points of a run it builds a frozen model: the curves with their family and colour, the map grid and
its cells, the axis ranges, the ticks and their labels, the axis titles with unit and SI prefix.
The Qt items (through their bridges) and the PNG exporter only paint it; the live feeds, which grow
point by point, use the same pieces: the spec, the families, the grid, the ticks, the titles.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, NamedTuple

from nanoapp_sdk import InputRun

from nanoapp_core import palette
from nanoapp_core.languages import DEFAULT_LANGUAGE
from nanoapp_core.numbers import (
    PREFIXES,
    axis_scale,
    fixed,
    number_text,
    prefixed,
    significant,
)

SCALES = ("linear", "log", "symmetric")
MAX_CURVES = 200  # a family past this many (a column that is no family) folds its other curves into one grey one
MAX_CELLS = 4_000_000  # a map with no declared grid past this many cells is skipped
MAX_TICKS = 10  # labels on a map axis


# --- the declared plot -------------------------------------------------------------------------------


class RefLine(NamedTuple):
    """A reference line across the plot: at ``x`` or at ``y`` (the other is None)."""

    x: float | None
    y: float | None
    label: object


class PlotOptions(NamedTuple):
    """The options set an author declares on a plot (M9.2), read once for every drawer.

    Unset, a plot looks as it always did. Titles are text or one text per language.
    """

    y2: tuple[str, ...] = ()  # columns on the right axis
    last: int | None = None  # the "Last points" switch and its number
    title: object = None
    x_title: object = None
    y_title: object = None
    y2_title: object = None
    x_range: tuple[float, float] | None = None
    y_range: tuple[float, float] | None = None
    y2_range: tuple[float, float] | None = None
    style: str = "line"  # "line" | "points" | "both"
    colors: Mapping[str, str] = MappingProxyType({})  # column -> palette name
    lines: tuple[RefLine, ...] = ()
    start: Mapping[str, bool] = MappingProxyType({})  # switches that start on or off


_RANGES = ("x_range", "y_range", "y2_range")
_TEXTS = ("title", "x_title", "y_title", "y2_title")


def say(value: object, language: str) -> str:
    """An author's text in ``language`` (text, or one per language; English, then none)."""
    if isinstance(value, Mapping):
        value = value.get(language) or value.get(DEFAULT_LANGUAGE)
    return "" if value is None else str(value)


def spoken(options: PlotOptions, language: str) -> PlotOptions:
    """``options`` with its titles and reference-line labels as text in ``language``."""
    lines = tuple(r._replace(label=say(r.label, language)) for r in options.lines)
    return options._replace(
        lines=lines, **{k: say(getattr(options, k), language) or None for k in _TEXTS}
    )


def plot_options(plot: Mapping) -> PlotOptions:
    """The options of a declared plot (a manifest block); a missing one is its default."""
    y2 = plot.get("y2") or ()
    found: dict[str, object] = {
        "y2": (y2,) if isinstance(y2, str) else tuple(y2),
        "last": plot.get("last"),
        "style": plot.get("style", "line"),
        "colors": dict(plot.get("colors") or {}),
        "start": dict(plot.get("start") or {}),
        "lines": tuple(
            RefLine(r.get("x"), r.get("y"), r.get("label"))
            for r in plot.get("lines") or ()
        ),
    }
    for key in _TEXTS:
        found[key] = plot.get(key)
    for key in _RANGES:
        found[key] = tuple(plot[key]) if plot.get(key) else None
    return PlotOptions(**found)  # type: ignore[arg-type]


class LineSpec(NamedTuple):
    """The curves of one plot: `ys` one by one, or one curve per value of `by`."""

    x: str
    ys: list[str]
    by: str | None
    log_x: bool
    log_y: bool
    directions: bool = False  # drawn there and back: forward solid, backward dashed
    leg: str | None = (
        None  # the column that says "up" or "back": a leg is drawn at a time
    )
    options: PlotOptions = PlotOptions()


class MapSpec(NamedTuple):
    x: str
    y: str
    z: str
    scale: str
    xs: list[float] | None
    ys: list[float] | None
    label: object
    leg: str | None = None


def grid_values(value: object) -> list[float] | None | bool:
    """A declared grid as floats; None when absent, False when it is not a list of numbers."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or not value:
        return False
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value):
        return False
    grid = [float(v) for v in value]
    return grid if all(math.isfinite(v) for v in grid) else False


def _leg(plot: Mapping) -> str | None:
    leg = plot.get("leg")
    return leg if isinstance(leg, str) and leg else None


def start_log(plot: Any) -> tuple[bool, bool]:
    """Whether the x and y axes are log at the start: the options' start keys, else the declaration."""
    start = plot.options.start
    return start.get("log_x", plot.log_x), start.get("log_y", plot.log_y)


def plot_spec(plot: object) -> LineSpec | MapSpec | None:
    """A declared plot (as the manifest, the layout and a record give it); None if it is none."""
    if isinstance(plot, (list, tuple)) and len(plot) == 2:
        x, y = plot
        if isinstance(x, str) and isinstance(y, str):
            return LineSpec(x, [y], None, False, False)
        return None
    if not isinstance(plot, Mapping):
        return None
    x, y = plot.get("x"), plot.get("y")
    if not isinstance(x, str):
        return None
    if plot.get("map"):
        z, scale = plot.get("z"), plot.get("scale", "linear")
        xs, ys = grid_values(plot.get("xs")), grid_values(plot.get("ys"))
        if not isinstance(y, str) or not isinstance(z, str) or scale not in SCALES:
            return None
        if xs is False or ys is False:
            return None
        return MapSpec(x, y, z, scale, xs, ys, plot.get("label"), _leg(plot))  # type: ignore[arg-type]
    directions = bool(plot.get("directions"))
    try:
        options = plot_options(plot)
    except TypeError, AttributeError, ValueError:
        return None
    log_x, log_y = bool(plot.get("log_x")), bool(plot.get("log_y"))
    by = plot.get("by")
    if by is not None:
        if not isinstance(by, str) or not isinstance(y, str):
            return None
        return LineSpec(x, [y], by, log_x, log_y, directions, _leg(plot), options)
    if isinstance(y, str):
        return LineSpec(x, [y], None, log_x, log_y, directions, _leg(plot), options)
    if isinstance(y, list) and y and all(isinstance(n, str) for n in y):
        return LineSpec(x, list(y), None, log_x, log_y, directions, _leg(plot), options)
    return None


# --- families of curves ------------------------------------------------------------------------------


def family_label(name: str, value: object, unit: str) -> str:
    """The legend text of one curve of a family: ``Gate 1.2 V``."""
    return f"{name} {number_text(value)}" + (f" {unit}" if unit else "")


def families(
    values: Sequence[object], limit: int = MAX_CURVES
) -> tuple[list[tuple[object, list[int]]], list[int]]:
    """Row indices of each distinct value in order of first appearance, and the rest.

    The first ``limit`` values get a family of their own; the rows of every later value come back
    together (in row order). Empty cells and NaN belong to no family.
    """
    found: dict[object, list[int]] = {}
    others: list[int] = []
    for index, value in enumerate(values):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            continue
        if value in found:
            found[value].append(index)
        elif len(found) < limit:
            found[value] = [index]
        else:
            others.append(
                index
            )  # a value past the limit may repeat: its rows are in `others`
    return list(found.items()), others


class Part(NamedTuple):
    """One run of rows of a curve: a sweep direction (``curve`` tells the curves of a family apart)."""

    direction: str
    cycle: int
    rows: list[int]
    curve: int = 0


def parts(
    xs: Sequence[float], rows: Sequence[int] | None = None, curve: int = 0
) -> list[Part]:
    """The ``rows`` of a curve cut at the turns of ``xs`` by the SDK's rule (``segments``);
    a row whose x is not a number belongs to no part."""
    kept = [
        i for i in (range(len(xs)) if rows is None else rows) if math.isfinite(xs[i])
    ]
    run = InputRun("", "", None, {}, {}, {"x": [xs[i] for i in kept]})
    return [
        Part(seg.direction, seg.cycle, kept[seg.start : seg.stop], curve)
        for seg in run.segments("x")
    ]


# --- the grid of a map -------------------------------------------------------------------------------


class GridAxis:
    """One declared grid axis: where a value lands among its cells.

    A value goes to the nearest grid value (the lower one on a tie), unless it lies past an end of
    the grid by more than that end's gap: then it lands nowhere. A one-value grid has no gap, so it
    keeps every value. A value that repeats in the grid counts once, at its first place.
    """

    def __init__(self, declared: Sequence[float]) -> None:
        self.values = list(dict.fromkeys(float(v) for v in declared))
        self.order = sorted(range(len(self.values)), key=self.values.__getitem__)
        self.ordered = [self.values[i] for i in self.order]
        many = len(self.ordered) > 1
        self.low = self.ordered[1] - self.ordered[0] if many else math.inf
        self.high = self.ordered[-1] - self.ordered[-2] if many else math.inf

    def nearest(self, value: float) -> int | None:
        """The index (in the grid as given) of the grid value closest to `value`."""
        if not self.ordered:
            return None
        at = bisect.bisect_left(self.ordered, value)
        if at == 0:
            pick = 0
        elif at == len(self.ordered) or value - self.ordered[at - 1] <= (
            self.ordered[at] - value
        ):
            pick = at - 1
        else:
            pick = at
        return self.order[pick]

    def place(self, value: float) -> int | None:
        """`nearest`, but None for a value past an end of the grid by more than that end's gap."""
        pick = self.nearest(value)
        if pick is None:
            return None
        if self.ordered[0] - value > self.low * (1 + 1e-9):
            return None
        if value - self.ordered[-1] > self.high * (1 + 1e-9):
            return None
        return pick


def map_grid(
    xs: Sequence[float],
    ys: Sequence[float],
    zs: Sequence[float],
    grid_x: Sequence[float] | None,
    grid_y: Sequence[float] | None,
) -> tuple[list[float], list[float], list[list[float]], int]:
    """The grid, its cells (rows are y, columns x; NaN where nothing arrived) and how many points
    the declared grid left out (too far from it).

    The grid is the given one (in the order given), else the sorted distinct x and y of the
    points. A point off a given grid goes to the nearest cell unless it lies past an end by more
    than that end's gap; two points in one cell leave the later one. Points with a NaN or infinite
    value are left out.
    """
    points = [p for p in zip(xs, ys, zs) if all(math.isfinite(v) for v in p)]
    px, py, pz = ([p[i] for p in points] for i in range(3))
    ax = GridAxis(grid_x if grid_x else sorted(set(px)))
    ay = GridAxis(grid_y if grid_y else sorted(set(py)))
    cells = [[math.nan] * len(ax.values) for _ in ay.values]
    off = 0
    if points and ax.values and ay.values:
        for x, y, z in zip(px, py, pz):
            row, column = ay.place(y), ax.place(x)
            if row is None or column is None:
                off += 1
            else:
                cells[row][column] = z
    return ax.values, ay.values, cells, off


# --- ticks -------------------------------------------------------------------------------------------


def _clean(value: float) -> float:
    """A multiple of a step without float noise (0.30000000000000004 -> 0.3)."""
    return float(f"{value:.12g}") + 0.0


def _step(span: float, about: int) -> float:
    raw = span / max(1, about)
    power = 10.0 ** math.floor(math.log10(raw))
    for factor in (1, 2, 5, 10):
        if raw <= factor * power * 1.0000001:
            return factor * power
    return 10 * power  # pragma: no cover


def nice_ticks(lo: float, hi: float, about: int = 5) -> list[float]:
    """Ticks inside `lo`..`hi` stepping by 1, 2 or 5 times a power of ten; about `about` of them."""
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
    """The range widened to its ticks; a single value gets room on both sides."""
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
    """A tick label with only the digits its step needs ("0.5", "2", "1500", never "-0")."""
    if step > 0 and math.isfinite(step):
        decimals = max(0, min(12, -math.floor(math.log10(step) + 1e-9)))
    else:
        decimals = 0
    return fixed(value, decimals)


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


def decades(lo: float, hi: float) -> tuple[float, float]:
    """The whole decades (exponents) that hold `lo` and `hi`, both already log10."""
    a, b = math.floor(lo + 1e-9), math.ceil(hi - 1e-9)
    return (float(a), float(b if b > a else a + 1))


def linear_ticks(
    lo: float, hi: float, unit: str, about: int = 6
) -> list[dict[str, float | str]]:
    """The `{at, label}` ticks of a linear axis (`at` 0..1 along it), in the axis's one prefix."""
    ticks = nice_ticks(lo, hi, about)
    factor = axis_scale(unit, lo, hi)[1]
    step = (ticks[1] - ticks[0]) if len(ticks) > 1 else (hi - lo)
    span = hi - lo or 1.0
    return [
        {"at": (t - lo) / span, "label": tick_text(t / factor, step / factor)}
        for t in ticks
    ]


def log_labels(lo: float, hi: float, unit: str) -> list[dict[str, float | str]]:
    """The `{at, label}` ticks of a log axis from 10**lo to 10**hi: each label has its own prefix."""
    plain = bool(unit) and not prefixed(unit)  # only a plain unit takes a prefix
    out = []
    for value in log_ticks(10.0**lo, 10.0**hi):
        group = (
            max(-15, min(9, math.floor(math.log10(value) / 3 + 1e-9) * 3))
            if plain
            else 0
        )
        label = significant(value / 10.0**group) + (PREFIXES[group] if plain else "")
        out.append(
            {"at": (math.log10(value) - lo) / ((hi - lo) or 1.0), "label": label}
        )
    return out


def grid_ticks(grid: Sequence[float]) -> tuple[list[int], list[str]]:
    """At most ``MAX_TICKS`` cells of a grid, and their labels."""
    count = min(len(grid), MAX_TICKS)
    last = len(grid) - 1
    at = sorted({round(i * last / max(count - 1, 1)) for i in range(count)})
    return at, [number_text(grid[i]) for i in at]


# --- the model ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Piece:
    """One drawn line: a part of a curve, in its colour; only a curve's first piece has a label."""

    label: str
    xs: tuple[float, ...]
    ys: tuple[float, ...]
    colour: str | None
    backward: bool = False


@dataclass(frozen=True)
class Axis:
    """An axis: its title (None when it has none), and the SI prefix and factor its numbers share."""

    title: str | None
    prefix: str = ""
    factor: float = 1.0
    log: bool = False


@dataclass(frozen=True)
class LinesModel:
    pieces: tuple[Piece, ...]
    x: Axis
    y: Axis
    curves: int  # whole curves (a curve drawn there and back is several pieces)
    dropped: int  # points left out because zero has no place on a log axis


@dataclass(frozen=True)
class MapModel:
    """A map: its grid, cells (rows are y) and the colour range, with titles and axis labels."""

    x: tuple[float, ...]
    y: tuple[float, ...]
    cells: tuple[tuple[float, ...], ...]  # NaN where nothing arrived
    scale: str
    lo: float
    hi: float
    hidden: int  # cells not positive, left out on a log scale
    off: int  # points past the declared grid
    x_title: str
    y_title: str
    z_title: str
    x_at: tuple[int, ...]
    x_labels: tuple[str, ...]
    y_at: tuple[int, ...]
    y_labels: tuple[str, ...]


def column_title(
    name: str,
    units: Mapping[str, str],
    absolute: bool = False,
    prefix: str = "",
    names: Mapping[str, str] | None = None,
) -> str:
    """A column as an axis names it: ``Vg [mV]`` (``|I| [µA]`` on a log axis); ``names`` gives
    the text a column goes by instead of its id (its label)."""
    text = (names or {}).get(name, name)
    shown = f"|{text}|" if absolute else text
    return f"{shown} [{prefix}{units[name]}]" if units.get(name) else shown


def _for_log(
    xs: Sequence[float], ys: Sequence[float], log_x: bool, log_y: bool
) -> tuple[list[float], list[float], int]:
    """The points with absolute values on the log axes, and how many had to go (zero)."""
    kept_x: list[float] = []
    kept_y: list[float] = []
    for x, y in zip(xs, ys):
        x, y = (abs(x) if log_x else x), (abs(y) if log_y else y)
        if (log_x and x == 0) or (log_y and y == 0):
            continue
        kept_x.append(x)
        kept_y.append(y)
    return kept_x, kept_y, len(xs) - len(kept_x)


def _prefix(unit: str, arrays: Sequence[Sequence[float]]) -> tuple[str, float]:
    finite = [v for a in arrays for v in a if math.isfinite(v)]
    return axis_scale(unit, min(finite), max(finite)) if finite else ("", 1.0)


def lines_model(
    curves: Sequence[tuple],
    x_name: str,
    y_names: Sequence[str],
    units: Mapping[str, str],
    log_x: bool,
    log_y: bool,
    directions: bool,
    names: Mapping[str, str] | None = None,
    x_title: str | None = None,
    y_title: str | None = None,
) -> LinesModel:
    """The pieces and axes of ``curves`` (label, x, y, colour and optionally a ``Part`` list).

    ``directions``: the forward part is solid and the backward one dashed, each cycle a lighter
    shade of the curve's colour; a part starts at the last point of the one before.
    """
    pieces: list[Piece] = []
    dropped = 0
    for label, cx, cy, colour, *more in curves:
        if log_x or log_y:  # absolute values; zero has no place on a log axis
            dropped += _for_log(cx, cy, log_x, log_y)[2]
        if more:
            cut = more[0]
        elif directions:
            cut = parts(cx)
        else:
            cut = [Part("forward", 1, list(range(len(cx))))]
        before = None
        for n, part in enumerate(cut):
            rows = part.rows
            if directions and before is not None and before.curve == part.curve:
                rows = [before.rows[-1], *rows]
            before = part
            px, py = [cx[i] for i in rows], [cy[i] for i in rows]
            if log_x or log_y:
                px, py, _ = _for_log(px, py, log_x, log_y)
            shade = colour
            if directions and colour is not None:
                shade = palette.cycle_colour(colour, part.cycle)
            pieces.append(
                Piece(
                    label if n == 0 else "",
                    tuple(px),
                    tuple(py),
                    shade,
                    directions and part.direction == "backward",
                )
            )
    y_units = {units.get(name, "") for name in y_names}
    x_prefix, x_factor = (
        ("", 1.0) if log_x else _prefix(units.get(x_name, ""), [p.xs for p in pieces])
    )
    y_prefix, y_factor = (
        ("", 1.0)
        if log_y or len(y_units) != 1
        else _prefix(next(iter(y_units)), [p.ys for p in pieces])
    )

    def title(name: str, log: bool, prefix: str, given: str | None) -> str:
        names_ = {name: given} if given else names
        return column_title(name, units, log and not given, prefix, names_)

    shown = y_title
    if len(y_names) == 1:
        shown = title(y_names[0], log_y, y_prefix, y_title)
    elif len(y_units) == 1 and (unit := next(iter(y_units))):
        shown = " ".join(filter(None, [y_title, f"[{y_prefix}{unit}]"]))
    return LinesModel(
        tuple(pieces),
        Axis(
            title(x_name, log_x, x_prefix, x_title),
            x_prefix,
            x_factor,
            log_x,
        ),
        Axis(shown, y_prefix, y_factor, log_y),
        len(curves),
        dropped,
    )


def map_model(
    spec: MapSpec,
    columns: Sequence[Sequence[float]],
    units: Mapping[str, str],
    names: Mapping[str, str] | None = None,
) -> MapModel:
    """The map of ``spec`` from its x, y and z columns.

    Raises ValueError, with the reason, when it cannot be drawn: too many cells with no declared
    grid, or no value on its scale (``log`` shows only positive cells).
    """
    if not (spec.xs and spec.ys):
        counts = [
            len(declared) if declared else len({v for v in values if math.isfinite(v)})
            for values, declared in ((columns[0], spec.xs), (columns[1], spec.ys))
        ]
        if counts[0] * counts[1] > MAX_CELLS:
            raise ValueError(
                f"Map of {spec.z} skipped: {counts[0]} x {counts[1]} distinct values is more "
                f"than {MAX_CELLS} cells and no grid is declared; declare the grid (xs and ys) "
                "for this map."
            )
    grid_x, grid_y, cells, off = map_grid(*columns, spec.xs, spec.ys)
    finite = [v for row in cells for v in row if math.isfinite(v)]
    hidden = 0
    if spec.scale == "log":
        positive = [v for v in finite if v > 0]
        lo, hi = (min(positive), max(positive)) if positive else (math.nan, math.nan)
        hidden = len(finite) - len(positive)
        shown = [[v if v > 0 else math.nan for v in row] for row in cells]
    else:
        shown = cells
        if finite and spec.scale == "symmetric":
            big = max(abs(v) for v in finite) or 1.0
            lo, hi = -big, big
        elif finite:
            lo, hi = min(finite), max(finite)
        else:
            lo, hi = math.nan, math.nan
    if math.isnan(lo):
        raise ValueError(
            f"Map of {spec.z} has nothing to draw on a {spec.scale} scale."
        )
    z_title = column_title(spec.z, units, names=names)
    if any(math.isnan(v) for row in cells for v in row):
        z_title += "\n(grey: no point)"
    x_at, x_labels = grid_ticks(grid_x)
    y_at, y_labels = grid_ticks(grid_y)
    return MapModel(
        tuple(grid_x),
        tuple(grid_y),
        tuple(tuple(row) for row in shown),
        spec.scale,
        lo,
        hi,
        hidden,
        off,
        column_title(spec.x, units, names=names),
        column_title(spec.y, units, names=names),
        z_title,
        tuple(x_at),
        tuple(x_labels),
        tuple(y_at),
        tuple(y_labels),
    )
