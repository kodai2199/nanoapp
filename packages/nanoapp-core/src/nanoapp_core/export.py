"""Getting data out: CSV, Feather and PNG of a run, and the list of runs as CSV or Feather."""

from __future__ import annotations

import bisect
import contextlib
import csv
import logging
import math
import os
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Protocol

import pyarrow as pa
import pyarrow.feather as feather
from nanoapp_sdk.declare.analysis import InputRun

from nanoapp_core import palette
from nanoapp_core.names import folder_name, plain_text
from nanoapp_core.record import EXPORTS_DIR, read_record
from nanoapp_core.table import StoredRun, append_log, open_run

log = logging.getLogger("nanoapp.core.export")

_ENCODING = "utf-8-sig"  # the BOM makes Excel show µ and Ω
_FIGURE_SIZE = (6.4, 4.8)
_DPI = 300

# matplotlib lists the system's fonts when it first builds its font cache; on macOS that is
# `system_profiler SPFontsDataType`, which can take minutes, and the first export after a run
# waited on it. The PNGs use matplotlib's own DejaVu fonts, so the system's are never looked at.
os.environ.setdefault("MPL_IGNORE_SYSTEM_FONTS", "1")


class Exporter(Protocol):
    """One way of writing a run out: a ``name`` and ``export``, which returns the files written."""

    name: str

    def export(self, run: StoredRun, out: Path) -> list[Path]:
        """Write the run into the folder ``out`` and return the files; never overwrite one."""
        ...


def free_path(folder: Path, filename: str) -> Path:
    """``folder / filename``, or ``points (2).csv``, ``points (3).csv`` ... when it is taken.

    A name is taken when any entry of ``folder`` has it ignoring case. Nothing is created
    and a missing ``folder`` has nothing taken.

    >>> free_path(Path("/nonexistent"), "points.csv").name
    'points.csv'
    """
    folder = Path(folder)
    try:
        taken = {entry.name.casefold() for entry in folder.iterdir()}
    except FileNotFoundError:
        taken = set()
    stem, suffix = Path(filename).stem, Path(filename).suffix
    n = 1
    while True:
        candidate = filename if n == 1 else f"{stem} ({n}){suffix}"
        if candidate.casefold() not in taken:
            return folder / candidate
        n += 1


def _cell(value: object) -> str:
    """One CSV cell: shortest round-trip floats, NaN, inf, true/false, null as empty."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return repr(value)
    return str(value)


@contextlib.contextmanager
def _whole(path: Path) -> Iterator[Path]:
    """The path to write instead of ``path``: the file takes its name once it is complete, so
    nobody reading the folder meets it empty or cut short (a failed write leaves nothing)."""
    part = path.with_name(f".{path.name}.part")
    try:
        yield part
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _write_csv(
    path: Path, header: Sequence[str], rows: Sequence[Sequence[object]]
) -> None:
    with _whole(path) as part, open(part, "w", encoding=_ENCODING, newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([_cell(value) for value in row] for row in rows)


class _Csv:
    name = "csv"

    def export(self, run: StoredRun, out: Path) -> list[Path]:
        """``points.csv``: a header of ``name [unit]``, then every point in order."""
        table = run.table()
        units = run.units
        header = [
            f"{name} [{units[name]}]" if units.get(name) else name
            for name in table.schema.names
        ]
        columns = [column.to_pylist() for column in table.columns]
        path = free_path(out, "points.csv")
        _write_csv(path, header, list(zip(*columns)) if columns else [])
        return [path]


class _Feather:
    name = "feather"

    def export(self, run: StoredRun, out: Path) -> list[Path]:
        """``points.feather``: the table as it is, with the units and the record inside."""
        path = free_path(out, "points.feather")
        with _whole(path) as part:
            feather.write_feather(run.table(), part)
        return [path]


def _numbers(table: pa.Table, name: str) -> list[float] | None:
    """A column as floats (null as NaN), or None when it is missing or not numeric."""
    if name not in table.schema.names:
        return None
    column = table.column(name)
    if not (pa.types.is_floating(column.type) or pa.types.is_integer(column.type)):
        return None
    return [math.nan if v is None else float(v) for v in column.to_pylist()]


def _label(
    name: str, units: Mapping[str, str], absolute: bool = False, prefix: str = ""
) -> str:
    shown = f"|{name}|" if absolute else name
    return f"{shown} [{prefix}{units[name]}]" if units.get(name) else shown


def _for_log(
    xs: list[float], ys: list[float], log_x: bool, log_y: bool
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


def _title(record: Mapping) -> str:
    found = read_record(record)
    experiment = plain_text(found.made_by.get("name"))
    started = record.get("started")
    date = ""
    if isinstance(started, str):
        try:
            date = datetime.fromisoformat(started).date().isoformat()
        except ValueError:
            date = started[:10]
    parts = [experiment, record.get("name"), date]
    text = " · ".join(str(part) for part in parts if part)
    if found.simulated:
        text += " (simulated)"
    return text


_MAX_CURVES = 24  # a family past this folds its other curves into one grey one
_SCALES = ("linear", "log", "symmetric")
_MAX_TICKS = 10
_MAX_LEGEND = 8  # more entries than this go outside the axes, so they cover no curve
_MAX_CELLS = 400 * 400  # cells of a map with an undeclared grid axis, past which no map
_EMPTY = palette.EMPTY[False]  # an empty cell: the screen's, on the light theme


class _Lines(NamedTuple):
    """Curves of one plot: ``ys`` one by one, or one curve per value of ``by``."""

    x: str
    ys: list[str]
    by: str | None
    log_x: bool
    log_y: bool
    directions: bool = False


class _MapSpec(NamedTuple):
    x: str
    y: str
    z: str
    scale: str
    xs: list[float] | None
    ys: list[float] | None
    label: str | None


def _grid_values(value: object) -> list[float] | None | bool:
    """A declared grid as floats; None when absent, False when not a number list."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or not value:
        return False
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value):
        return False
    grid = [float(v) for v in value]
    return grid if all(math.isfinite(v) for v in grid) else False


def _plot_spec(plot: object) -> _Lines | _MapSpec | None:
    """A declared plot: a pair, a mapping of curves or a map; None if none of them."""
    if isinstance(plot, (list, tuple)) and len(plot) == 2:
        x, y = plot
        if isinstance(x, str) and isinstance(y, str):
            return _Lines(x, [y], None, False, False)
        return None
    if not isinstance(plot, Mapping):
        return None
    x, y = plot.get("x"), plot.get("y")
    if not isinstance(x, str):
        return None
    if plot.get("map"):
        z, scale = plot.get("z"), plot.get("scale", "linear")
        xs, ys = _grid_values(plot.get("xs")), _grid_values(plot.get("ys"))
        label = plot.get("label")
        if not isinstance(y, str) or not isinstance(z, str) or scale not in _SCALES:
            return None
        if xs is False or ys is False:
            return None
        return _MapSpec(
            x, y, z, scale, xs, ys, label if isinstance(label, str) else None
        )
    log_x, log_y = bool(plot.get("log_x")), bool(plot.get("log_y"))
    directions = bool(plot.get("directions"))
    by = plot.get("by")
    if by is not None:
        if not isinstance(by, str) or not isinstance(y, str):
            return None
        return _Lines(x, [y], by, log_x, log_y, directions)
    if isinstance(y, str):
        return _Lines(x, [y], None, log_x, log_y, directions)
    if isinstance(y, list) and y and all(isinstance(name, str) for name in y):
        return _Lines(x, list(y), None, log_x, log_y, directions)
    return None


def _number_text(value: object) -> str:
    """A value as short text: up to six significant digits (``0.3``, ``1.2``)."""
    if isinstance(value, float):
        return format(value, ".6g")
    return str(value)


def _family_label(
    by: str,
    value: object,
    units: Mapping[str, str],
    labels: Mapping[str, object] | None = None,
) -> str:
    """The legend text of one curve of a family, as on the screen: ``Gate 1.2 V``.

    The column's label (its English text) stands for its id when the record has one.
    """
    name = plain_text((labels or {}).get(by)) or by
    unit = units.get(by)
    return f"{name} {_number_text(value)}" + (f" {unit}" if unit else "")


def _families(
    values: Sequence[object], limit: int = _MAX_CURVES
) -> tuple[list[tuple[object, list[int]]], list[int]]:
    """Row indices by distinct value in order of first appearance, and the rest.

    The first ``limit`` values get a family of their own; the rows of every later value come back
    together (in row order). Empty cells and NaN belong to no family.
    """
    families: dict[object, list[int]] = {}
    others: list[int] = []
    for index, value in enumerate(values):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            continue
        if value in families:
            families[value].append(index)
        elif len(families) < limit:
            families[value] = [index]
        else:
            others.append(index)
    # a value past the limit may repeat: its rows are in ``others``, none is lost
    return list(families.items()), others


def _nearest(grid: Sequence[float], values: Sequence[float]) -> list[int]:
    """For each value the index of the closest grid value (the lower one on a tie). A value
    the grid repeats counts once, at its first place."""
    grid = list(dict.fromkeys(grid))
    order = sorted(range(len(grid)), key=grid.__getitem__)
    ordered = [grid[i] for i in order]
    found = []
    for value in values:
        at = bisect.bisect_left(ordered, value)
        if at == 0:
            pick = 0
        elif at == len(ordered) or value - ordered[at - 1] <= ordered[at] - value:
            pick = at - 1 if at else 0
        else:
            pick = at
        found.append(order[pick])
    return found


def _within(grid: Sequence[float], values: Sequence[float]) -> list[int | None]:
    """`_nearest`, but None for a value past an end of the grid by more than that end's gap.

    The gap is the spacing between the end value and its neighbour; a value between two
    grid values is always kept, and a one-value grid has no gap, so it keeps every value.
    """
    grid = list(dict.fromkeys(grid))
    ordered = sorted(grid)
    if not ordered:
        return [None] * len(values)
    low = ordered[1] - ordered[0] if len(ordered) > 1 else math.inf
    high = ordered[-1] - ordered[-2] if len(ordered) > 1 else math.inf
    found: list[int | None] = []
    for value, pick in zip(values, _nearest(grid, values)):
        past_low = ordered[0] - value > low * (1 + 1e-9)
        past_high = value - ordered[-1] > high * (1 + 1e-9)
        found.append(None if past_low or past_high else pick)
    return found


def _map_grid(
    xs: Sequence[float],
    ys: Sequence[float],
    zs: Sequence[float],
    grid_x: Sequence[float] | None,
    grid_y: Sequence[float] | None,
) -> tuple[list[float], list[float], list[list[float]], int]:
    """`_map_cells` and how many points a declared grid left out (too far from it)."""
    points = [p for p in zip(xs, ys, zs) if all(math.isfinite(v) for v in p)]
    px, py, pz = ([p[i] for p in points] for i in range(3))
    gx = list(dict.fromkeys(grid_x)) if grid_x else sorted(set(px))
    gy = list(dict.fromkeys(grid_y)) if grid_y else sorted(set(py))
    cells = [[math.nan] * len(gx) for _ in gy]
    off = 0
    if points and gx and gy:
        for row, column, value in zip(_within(gy, py), _within(gx, px), pz):
            if row is None or column is None:
                off += 1
            else:
                cells[row][column] = value
    return gx, gy, cells, off


def _map_cells(
    xs: Sequence[float],
    ys: Sequence[float],
    zs: Sequence[float],
    grid_x: Sequence[float] | None,
    grid_y: Sequence[float] | None,
) -> tuple[list[float], list[float], list[list[float]]]:
    """The grid and its cells (rows are y, columns are x; NaN where nothing arrived).

    The grid is the one given (in the order given), else the sorted distinct x and y of the
    points. A point off a given grid goes to the nearest cell, unless it lies past an end of
    the grid by more than that end's gap, and then it is left out; two points in one cell leave
    the later one. Points with a NaN or infinite value are left out.
    """
    return _map_grid(xs, ys, zs, grid_x, grid_y)[:3]


def _cmap(scale: str):
    """The colour map of ``scale``: the screen's stops (``palette.STOPS``), a cell with no
    value clear so the axes background, the screen's empty colour, shows."""
    from matplotlib.colors import LinearSegmentedColormap

    return LinearSegmentedColormap.from_list(
        scale, palette.STOPS[scale], N=256
    ).with_extremes(bad=(0.0, 0.0, 0.0, 0.0))


def _map_scale(scale: str, cells: Sequence[Sequence[float]]):
    """(norm, colormap, cells hidden) for a map, or None when nothing can be drawn.

    ``log`` hides the cells that are not positive; ``symmetric`` runs from -max|z|
    to +max|z| around zero with a diverging colormap.
    """
    from matplotlib.colors import LogNorm, Normalize

    finite = [v for row in cells for v in row if math.isfinite(v)]
    if not finite:
        return None
    cmap = _cmap(scale)
    if scale == "log":
        positive = [v for v in finite if v > 0]
        if not positive:
            return None
        norm = LogNorm(vmin=min(positive), vmax=max(positive))
        return norm, cmap, len(finite) - len(positive)
    if scale == "symmetric":
        largest = max(abs(v) for v in finite) or 1.0
        return Normalize(vmin=-largest, vmax=largest), cmap, 0
    return Normalize(vmin=min(finite), vmax=max(finite)), cmap, 0


def _ticks(axis_set, grid: Sequence[float], set_labels) -> None:
    """At most ``_MAX_TICKS`` ticks, labelled with the grid values at those cells."""
    count = min(len(grid), _MAX_TICKS)
    last = len(grid) - 1
    at = sorted({round(i * last / max(count - 1, 1)) for i in range(count)})
    axis_set(at)
    set_labels([_number_text(grid[i]) for i in at])


_BASE_UNITS = {"V", "A", "Ω", "Ohm", "W", "S", "Hz", "s", "F", "H", "C", "J"}
_PREFIXES = {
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


def _axis_prefix(lo: float, hi: float) -> tuple[str, float]:
    """One SI prefix and its factor ("µ", 1e-6) for a whole axis, from its larger end.

    A value of 500 or more moves up to the next prefix (0.9 A stays "0.9 A", not "900 mA"),
    as the screen's axes do.
    """
    biggest = max((abs(v) for v in (lo, hi) if math.isfinite(v)), default=0.0)
    if biggest == 0:
        return "", 1.0
    power = math.floor(math.log10(biggest) / 3) * 3
    if biggest / 10.0**power >= 500 and power < 9:
        power += 3
    power = max(-15, min(9, power))
    return _PREFIXES[power], 10.0**power


def _axis_scale(unit: str, arrays: Sequence[Sequence[float]]) -> tuple[str, float]:
    """The prefix and factor an axis of ``unit`` holding ``arrays`` takes: each axis
    picks its own from its own numbers; a unit that is not a plain SI one keeps its own."""
    if unit not in _BASE_UNITS:
        return "", 1.0
    finite = [v for values in arrays for v in values if math.isfinite(v)]
    if not finite:
        return "", 1.0
    return _axis_prefix(min(finite), max(finite))


class _Part(NamedTuple):
    """One run of rows of a curve: a sweep direction (``curve`` tells curves of a
    family apart)."""

    direction: str
    cycle: int
    rows: list[int]
    curve: int = 0


def _parts(
    xs: Sequence[float], rows: Sequence[int] | None = None, curve: int = 0
) -> list[_Part]:
    """The ``rows`` of a curve cut where ``xs`` turns, by the SDK's rule (``segments``);
    a row whose x is not a number belongs to no part."""
    kept = [
        i for i in (range(len(xs)) if rows is None else rows) if math.isfinite(xs[i])
    ]
    run = InputRun("", "", None, {}, {}, {"x": [xs[i] for i in kept]})
    return [
        _Part(seg.direction, seg.cycle, kept[seg.start : seg.stop], curve)
        for seg in run.segments("x")
    ]


def _plot_curves(
    axes,
    curves: Sequence[tuple],
    x_name: str,
    y_names: Sequence[str],
    units: Mapping[str, str],
    log_x: bool,
    log_y: bool,
    directions: bool,
) -> None:
    """Draw ``curves`` (label, x, y, colour, and optionally their ``_Part`` list) on
    ``axes``: log axes, a prefix on each linear axis, a legend, the axis labels.

    With ``directions`` a forward part is solid and a backward one dashed, each cycle a
    lighter shade of the curve's colour; a part starts at the last point of the one before.
    """
    pieces: list[tuple[str, list[float], list[float], object, str]] = []
    dropped = 0
    for label, cx, cy, colour, *more in curves:
        if log_x or log_y:  # absolute values; zero has no place on a log axis
            dropped += _for_log(cx, cy, log_x, log_y)[2]
        if more:
            parts = more[0]
        elif directions:
            parts = _parts(cx)
        else:
            parts = [_Part("forward", 1, list(range(len(cx))))]
        before = None
        for n, part in enumerate(parts):
            rows = part.rows
            if directions and before is not None and before.curve == part.curve:
                rows = [before.rows[-1], *rows]
            before = part
            px, py = [cx[i] for i in rows], [cy[i] for i in rows]
            if log_x or log_y:
                px, py, _ = _for_log(px, py, log_x, log_y)
            back = directions and part.direction == "backward"
            shade = colour
            if directions and colour is not None:
                shade = palette.cycle_colour(colour, part.cycle)
            pieces.append(
                (label if n == 0 else "", px, py, shade, "--" if back else "-")
            )
    drawn = sum(len(piece[1]) for piece in pieces)
    y_units = {units.get(name, "") for name in y_names}
    x_prefix, x_factor = (
        ("", 1.0)
        if log_x
        else _axis_scale(units.get(x_name, ""), [p[1] for p in pieces])
    )
    y_prefix, y_factor = (
        ("", 1.0)
        if log_y or len(y_units) != 1
        else _axis_scale(next(iter(y_units)), [p[2] for p in pieces])
    )
    for label, px, py, colour, style in pieces:
        kwargs = {"color": colour} if colour is not None else {}
        axes.plot(
            [v / x_factor for v in px],
            [v / y_factor for v in py],
            marker="o",
            markersize=3,
            linewidth=1,
            linestyle=style,
            label=label,
            **kwargs,
        )
    if log_x and drawn:  # a log axis with no point to show cannot be drawn
        axes.set_xscale("log")
    if log_y and drawn:
        axes.set_yscale("log")
    if dropped:
        axes.text(
            0.02,
            0.02,
            f"{dropped} point(s) not shown: zero on log axis",
            transform=axes.transAxes,
            fontsize=8,
        )
    entries = sum(1 for piece in pieces if piece[0])
    if entries > _MAX_LEGEND:
        axes.legend(
            fontsize=7,
            ncol=2 if entries > 16 else 1,
            loc="upper left",
            bbox_to_anchor=(1.01, 1.0),
            borderaxespad=0.0,
        )
    elif len(curves) > 1:
        axes.legend(
            fontsize=7 if len(curves) > 6 else None, ncol=2 if len(curves) > 12 else 1
        )
    axes.grid(True)
    axes.set_xlabel(_label(x_name, units, log_x, x_prefix))
    if len(y_names) == 1:
        axes.set_ylabel(_label(y_names[0], units, log_y, y_prefix))
    elif len(y_units) == 1 and (unit := next(iter(y_units))):
        axes.set_ylabel(f"[{y_prefix}{unit}]")


def _draw_lines(
    axes,
    table: pa.Table,
    units: Mapping[str, str],
    spec: _Lines,
    labels: Mapping[str, object] | None = None,
) -> bool:
    """The curves of ``spec`` on ``axes``; a column missing or text is a warning.

    False (and a warning) when the plot is skipped: a family value that cannot be hashed.
    """
    xs = _numbers(table, spec.x)
    if xs is None:
        log.warning(
            "Plot %s against %s has no numbers to draw: column '%s' is text or missing.",
            spec.ys[0],
            spec.x,
            spec.x,
        )
        xs = []
    curves: list[tuple[str, list[float], list[float], object]] = []
    # label, x, y, colour (the screen's palette, in order)
    if spec.by is not None:
        y = spec.ys[0]
        ys = _numbers(table, y)
        by_values = (
            table.column(spec.by).to_pylist() if spec.by in table.schema.names else None
        )
        if ys is None or by_values is None:
            bad = y if ys is None else spec.by
            log.warning(
                "Plot %s against %s has no numbers to draw: column '%s' is text or missing.",
                y,
                spec.x,
                bad,
            )
        elif xs:
            try:
                families, others = _families(by_values)
            except TypeError:  # a value such as a list cannot tell curves apart
                log.warning(
                    "Plot %s against %s skipped: column '%s' has values that cannot "
                    "be told apart (lists, for example).",
                    y,
                    spec.x,
                    spec.by,
                )
                return False
            colours = [palette.curve_colour(i) for i in range(len(families))]
            for (value, rows), colour in zip(families, colours):
                curves.append(
                    (
                        _family_label(spec.by, value, units, labels),
                        [xs[i] for i in rows],
                        [ys[i] for i in rows],
                        colour,
                    )
                )
            if others:
                # one grey curve: the later values' rows, drawn value by value
                rest: dict[object, list[int]] = {}
                for i in others:
                    rest.setdefault(by_values[i], []).append(i)
                for n, rows in enumerate(rest.values()):
                    label = f"others ({len(rest)})" if n == 0 else ""
                    curves.append(
                        (
                            label,
                            [xs[i] for i in rows],
                            [ys[i] for i in rows],
                            palette.OTHERS[False],
                        )
                    )
    else:
        for y in spec.ys:
            ys = _numbers(table, y)
            if ys is None:
                log.warning(
                    "Plot %s against %s has no numbers to draw: column '%s' is text or missing.",
                    y,
                    spec.x,
                    y,
                )
            elif xs:
                curves.append(
                    (
                        _label(y, units, spec.log_y),
                        xs,
                        ys,
                        palette.curve_colour(len(curves)),
                    )
                )
    _plot_curves(
        axes, curves, spec.x, spec.ys, units, spec.log_x, spec.log_y, spec.directions
    )
    return True


def _draw_map(
    figure, axes, table: pa.Table, units: Mapping[str, str], spec: _MapSpec
) -> bool:
    """The map of ``spec`` with its colour bar; False (and a warning) if nothing to draw."""
    columns = [_numbers(table, name) for name in (spec.x, spec.y, spec.z)]
    if any(c is None for c in columns):
        bad = [n for n, c in zip((spec.x, spec.y, spec.z), columns) if c is None]
        log.warning(
            "Map of %s has no numbers to draw: column '%s' is text or missing.",
            spec.z,
            bad[0],
        )
        return False
    if not (spec.xs and spec.ys):
        counts = [
            len(declared) if declared else len({v for v in values if math.isfinite(v)})
            for values, declared in ((columns[0], spec.xs), (columns[1], spec.ys))
        ]
        if counts[0] * counts[1] > _MAX_CELLS:
            log.warning(
                "Map of %s skipped: %d x %d distinct values is more than %d cells and "
                "no grid is declared; declare the grid (xs and ys) for this map.",
                spec.z,
                counts[0],
                counts[1],
                _MAX_CELLS,
            )
            return False
    grid_x, grid_y, cells, off = _map_grid(*columns, spec.xs, spec.ys)
    if off:
        log.warning(
            "Map of %s: %d point(s) lie past an end of the declared "
            "grid by more than its end gap and are left out.",
            spec.z,
            off,
        )
    scale = _map_scale(spec.scale, cells)
    if scale is None:
        log.warning("Map of %s has nothing to draw on a %s scale.", spec.z, spec.scale)
        return False
    norm, cmap, hidden = scale
    shown = cells  # NaN cells are masked by the image; so are the log's not positive
    if spec.scale == "log":
        shown = [[v if v > 0 else math.nan for v in row] for row in cells]
    image = axes.imshow(
        shown,
        origin="lower",
        aspect="auto",
        interpolation="nearest",
        cmap=cmap,
        norm=norm,
    )
    _ticks(axes.set_xticks, grid_x, axes.set_xticklabels)
    _ticks(axes.set_yticks, grid_y, axes.set_yticklabels)
    axes.set_xlabel(_label(spec.x, units))
    axes.set_ylabel(_label(spec.y, units))
    axes.set_facecolor(_EMPTY)
    caption = _label(spec.z, units)
    if any(math.isnan(v) for row in cells for v in row):
        caption += "\n(grey: no point)"
    figure.colorbar(image, ax=axes, label=caption)
    if hidden:
        axes.text(
            0.02,
            0.02,
            f"{hidden} cell(s) not shown: not positive on log scale",
            transform=axes.transAxes,
            fontsize=8,
        )
    return True


def _png_name(spec: _Lines | _MapSpec, shared_z: set[str]) -> str:
    if isinstance(spec, _MapSpec):
        if spec.z in shared_z:
            return folder_name(f"map-{spec.z}-{spec.x}-{spec.y}", fallback="map")
        return folder_name(f"map-{spec.z}", fallback="map")
    name = "-".join([spec.x, *spec.ys])
    if spec.by is not None:
        name += f"-by-{spec.by}"
    return folder_name(name, fallback="plot")


def _new_axes():
    """A new figure of the PNG export's size and its axes; no window is opened."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=_FIGURE_SIZE, layout="tight")
    FigureCanvasAgg(figure)
    return figure, figure.subplots()


def _save_figure(figure, path: Path) -> None:
    """``figure`` as a 300 dpi PNG at ``path``, whole or not at all."""
    with _whole(path) as part:
        figure.savefig(part, dpi=_DPI, format="png")


class _Png:
    name = "png"

    def export(self, run: StoredRun, out: Path) -> list[Path]:
        """One PNG per declared plot (curves, a family or a map), print quality, 300 dpi.

        Line plots are ``x-y.png`` (``x-a-b.png``, ``x-y-by-g.png``); a map is
        ``map-z.png``, or ``map-z-x-y.png`` when two maps share their z. No window
        is opened.

        The drawing is the screen's, on the light theme: its curve palette, its map colour
        stops (``nanoapp_core.palette``), its empty-cell colour, and a family's legend
        names the column's label. A map keeps the colour scale the plot declares: a scale
        picked on the screen is a view state, and is not saved with the run.
        """
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        table = run.table()
        units = run.units
        labels = {
            c["name"]: c["label"]
            for c in run.record.get("columns") or []
            if isinstance(c, Mapping) and c.get("label")
        }
        title = _title(run.record)
        specs: list[_Lines | _MapSpec] = []
        for plot in run.record.get("plots") or []:
            spec = _plot_spec(plot)
            if spec is None:
                log.warning(
                    "Plot %r is not a pair of columns or a known mapping.", plot
                )
            else:
                specs.append(spec)
        z_names = [s.z for s in specs if isinstance(s, _MapSpec)]
        shared_z = {z for z in z_names if z_names.count(z) > 1}
        written = []
        for spec in specs:
            figure = Figure(figsize=_FIGURE_SIZE, layout="tight")
            FigureCanvasAgg(figure)
            axes = figure.subplots()
            name = _png_name(spec, shared_z)
            try:  # one plot that cannot be drawn must not lose the others
                if isinstance(spec, _MapSpec):
                    if not _draw_map(figure, axes, table, units, spec):
                        continue
                    shown = f"{spec.label} · {title}" if spec.label else title
                else:
                    if not _draw_lines(axes, table, units, spec, labels):
                        continue
                    shown = title
                axes.set_title(shown)
                path = free_path(out, name + ".png")
                with _whole(path) as part:
                    figure.savefig(part, dpi=_DPI, format="png")
            except Exception as error:
                log.warning("Plot %s skipped: it cannot be drawn (%s).", name, error)
                continue
            written.append(path)
        return written


EXPORTERS: dict[str, Exporter] = {
    exporter.name: exporter for exporter in (_Csv(), _Feather(), _Png())
}


def export(run: StoredRun, kinds: Sequence[str], out: Path | None = None) -> list[Path]:
    """Export ``run`` in each of ``kinds`` and return every file written, in order.

    ``out`` is a folder, made if needed; it defaults to ``exports/`` inside the run's folder.
    An unknown kind raises ValueError naming it and listing the known ones, before anything
    is written. No existing file is overwritten: a new name is chosen (see ``free_path``).
    Works on a run in any state, including one opened as interrupted.
    """
    for kind in kinds:
        if kind not in EXPORTERS:
            raise ValueError(
                f"Unknown export '{kind}'; the known ones are: {', '.join(EXPORTERS)}."
            )
    out = Path(out) if out is not None else run.folder / EXPORTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    return [path for kind in kinds for path in EXPORTERS[kind].export(run, out)]


def after_run(folder: Path, kinds: Sequence[str]) -> tuple[list[Path], list[str]]:
    """Export a finished run into its `exports/` folder, one kind at a time.

    Returns the files written and one sentence for every kind that failed. A failure is
    also a line in the run's log; it never raises and never changes how the run ended.
    """
    written: list[Path] = []
    problems: list[str] = []
    for kind in kinds:
        try:
            written.extend(export(open_run(folder), [kind]))
        except Exception as error:
            reason = str(error).replace("\r", " ").replace("\n", " ")
            text = f"Export to {kind} failed: {reason}"
            problems.append(text)
            try:
                append_log(folder, [text])
            except OSError:
                pass
    return written, problems


def _column(values: list[object]) -> pa.Array:
    """Values as an Arrow array, or as text when Arrow cannot hold them together."""
    try:
        return pa.array(values)
    except pa.ArrowInvalid, pa.ArrowTypeError:
        return pa.array(
            [None if v is None else str(v) for v in values], type=pa.string()
        )


def export_run_list(
    rows: Sequence[Mapping[str, object]], path: Path, kind: str
) -> Path:
    """The list of runs as ``csv`` or ``feather`` at ``path``; return the path written.

    Rows are flat dicts. The columns are the keys in the order first seen across the rows;
    a key a row lacks is empty (null in Feather). ``path`` is made free, never overwritten.
    Any other ``kind`` raises ValueError.
    """
    if kind not in ("csv", "feather"):
        raise ValueError(f"Unknown list format '{kind}'; use csv or feather.")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = free_path(path.parent, path.name)
    keys = list(dict.fromkeys(key for row in rows for key in row))
    columns = [[row.get(key) for row in rows] for key in keys]
    if kind == "csv":
        _write_csv(path, keys, list(zip(*columns)) if rows else [])
    else:
        table = pa.Table.from_arrays(
            [_column(values) for values in columns], names=keys
        )
        with _whole(path) as part:
            feather.write_feather(table, part)
    return path
