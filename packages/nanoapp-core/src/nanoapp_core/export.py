"""Getting data out: CSV, Feather and PNG of a run, and the list of runs as CSV or Feather."""

from __future__ import annotations

import csv
import logging
import math
import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.feather as feather

from nanoapp_core import palette, quantity
from nanoapp_core.languages import DEFAULT_LANGUAGE
from nanoapp_core.names import folder_name, plain_text
from nanoapp_core.plotmodel import (
    Axis,
    LinesModel,
    LineSpec,
    MapSpec,
    PlotOptions,
    column_title,
    families,
    family_label,
    lines_model,
    map_model,
    plot_spec,
    spoken,
)
from nanoapp_core.record import EXPORTS_DIR, read_record
from nanoapp_core.store import Store
from nanoapp_core.table import StoredRun, append_log, numbers, open_run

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


def write_table(
    folder: Path,
    filename: str,
    kind: str,
    names: Sequence[str],
    rows: Sequence[Sequence[object]],
) -> Path:
    """One table written as ``csv`` or ``feather`` in ``folder``, under a name made free
    (see ``free_path``); return the path written. Every export of rows goes through here:
    the run's points, the list of runs and the comparison."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = free_path(folder, filename)
    if kind == "csv":
        with (
            Store(path, None).writing() as part,
            open(part, "w", encoding=_ENCODING, newline="") as f,
        ):
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(names)
            writer.writerows([_cell(value) for value in row] for row in rows)
    else:
        columns = [_column([row[i] for row in rows]) for i in range(len(names))]
        with Store(path, None).writing() as part:
            feather.write_feather(
                pa.Table.from_arrays(columns, names=list(names)), part
            )
    return path


def _column(values: list[object]) -> pa.Array:
    """Values as an Arrow array, or as text when Arrow cannot hold them together."""
    try:
        return pa.array(values)
    except pa.ArrowInvalid, pa.ArrowTypeError:
        return pa.array(
            [None if v is None else str(v) for v in values], type=pa.string()
        )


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
        return [write_table(out, "points.csv", "csv", header, list(zip(*columns)))]


class _Feather:
    name = "feather"

    def export(self, run: StoredRun, out: Path) -> list[Path]:
        """``points.feather``: the table as it is, with the units and the record inside."""
        path = free_path(out, "points.feather")
        with Store(path, None).writing() as part:
            feather.write_feather(run.table(), part)
        return [path]


def _numbers(table: pa.Table, name: str) -> list[float] | None:
    """A column as floats (null as NaN), or None when it is missing or not numeric."""
    try:
        return [math.nan if v is None else v for v in numbers(table, name)]
    except ValueError:
        return None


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


_MAX_LEGEND = 8  # entries go outside the axes, so they cover no curve
_EMPTY = palette.EMPTY[False]  # an empty cell: the screen's, on the light theme


def _cmap(scale: str):
    """The colour map of ``scale``: the screen's stops (``palette.STOPS``), a cell with no
    value clear so the axes background, the screen's empty colour, shows."""
    from matplotlib.colors import LinearSegmentedColormap

    return LinearSegmentedColormap.from_list(
        scale, palette.STOPS[scale], N=256
    ).with_extremes(bad=(0.0, 0.0, 0.0, 0.0))


_REF = {"color": "grey", "linewidth": 0.8, "linestyle": "--", "gid": "reference"}


def _pieces(axes, model: LinesModel, x: Axis, style: str) -> int:
    """Draw ``model``'s pieces on ``axes`` over ``x`` (one x axis, both sides); points drawn."""
    for piece in model.pieces:
        kwargs = {"color": piece.colour} if piece.colour is not None else {}
        axes.plot(
            [v / x.factor for v in piece.xs],
            [v / model.y.factor for v in piece.ys],
            marker="o",
            markersize=3,
            linewidth=1,
            linestyle="None" if style == "points" else "--" if piece.backward else "-",
            label=piece.label,
            **kwargs,
        )
    return sum(len(piece.xs) for piece in model.pieces)


def paint_lines(
    axes,
    model: LinesModel,
    options: PlotOptions = PlotOptions(),
    right: LinesModel | None = None,
) -> None:
    """Paint ``model`` on ``axes``, ``right`` on a second y axis, with ``options``' ranges, lines, style."""
    sides = [(axes, model)] + ([(axes.twinx(), right)] if right else [])
    for ax, side in sides:
        drawn = _pieces(ax, side, model.x, options.style)
        if model.x.log and drawn:  # a log axis with no point to show cannot be drawn
            ax.set_xscale("log")
        if side.y.log and drawn:
            ax.set_yscale("log")
        ax.set_ylabel(_math(side.y.title))
    if dropped := sum(side.dropped for _, side in sides):
        axes.text(
            0.02,
            0.02,
            f"{dropped} point(s) not shown: zero on log axis",
            transform=axes.transAxes,
            fontsize=8,
        )
    handles, texts = [], []
    for ax, _ in sides:
        found = ax.get_legend_handles_labels()
        handles, texts = handles + found[0], texts + found[1]
    n = len(texts)
    if n > 1:  # past _MAX_LEGEND it goes outside the axes, so it covers no curve
        outside = {
            "loc": "upper left",
            "bbox_to_anchor": (1.01, 1.0),
            "borderaxespad": 0.0,
        }
        sides[-1][0].legend(  # the last axes: its legend lies over both
            handles,
            texts,
            fontsize=7 if n > 6 else None,
            ncol=2 if n > (16 if n > _MAX_LEGEND else 12) else 1,
            **(outside if n > _MAX_LEGEND else {}),
        )
    held = [
        (axes, "x", options.x_range, model.x),
        (axes, "y", options.y_range, model.y),
    ]
    held += [(sides[1][0], "y", options.y2_range, right.y)] if right else []
    for ax, name, found, axis in held:
        if found and not (axis.log and found[0] <= 0):  # 0 has no place on a log axis
            getattr(ax, f"set_{name}lim")(*(v / axis.factor for v in found))
    axes.set_xlim(axes.get_xlim())  # a reference line does not move the view
    axes.set_ylim(axes.get_ylim())
    for ref in options.lines:
        for value, axis, across in ((ref.x, model.x, True), (ref.y, model.y, False)):
            if value is None or (axis.log and value <= 0):
                continue
            at = value / axis.factor
            axes.axvline(at, **_REF) if across else axes.axhline(at, **_REF)
            if ref.label:
                where = (
                    {"rotation": 90, "ha": "right", "va": "top"}
                    if across
                    else {"ha": "left", "va": "bottom"}
                )
                trans = (
                    axes.get_xaxis_transform() if across else axes.get_yaxis_transform()
                )
                xy = (at, 1.0) if across else (0.0, at)
                axes.text(
                    *xy, _math(str(ref.label)), transform=trans, fontsize=7, **where
                )
    axes.grid(True)
    axes.set_xlabel(_math(model.x.title))


def _family_label(
    by: str,
    value: object,
    units: Mapping[str, str],
    labels: Mapping[str, object] | None = None,
) -> str:
    """The legend text of one curve of a family, as on screen: ``Gate 1.2 V``.

    The column's label (its English text) stands in for its id when the record has one.
    """
    name = plain_text((labels or {}).get(by)) or by
    return family_label(name, value, units.get(by, ""))


def _names(labels: Mapping[str, object] | None) -> dict[str, str]:
    """The text each labelled column goes by in a picture (its English label)."""
    return {name: plain_text(label) for name, label in (labels or {}).items()}


def _math(title: str | None) -> str | None:
    return None if title is None else quantity.mathtext(title)


def _no_numbers(y: str, x: str, column: str) -> None:
    log.warning(
        "Plot %s against %s has no numbers to draw: column '%s' is text or missing.",
        y,
        x,
        column,
    )


def paint_curves(
    axes,
    x: str,
    left: tuple[list[str], list[tuple]],
    right: tuple[list[str], list[tuple]] | None,
    o: PlotOptions,
    units: Mapping[str, str],
    view: tuple[bool, bool, bool],
    names: Mapping[str, str] | None = None,
) -> None:
    """Paint each side's (columns, curves) of (label, x, y, colour); ``view``: log x, log y, directions."""
    titles = (o.x_title, o.y_title), (None, o.y2_title)
    models = [
        lines_model(curves, x, ys, units, *view, names, *shown)
        for (ys, curves), shown in zip(filter(None, (left, right)), titles)
    ]
    paint_lines(axes, models[0], o, *models[1:])


def _hue(o: PlotOptions, y: str, right: bool, family: bool) -> str:
    """The named colour of ``y``: the author's, the right axis' own, or a family's blue beside one."""
    return o.colors.get(y) or (
        palette.RIGHT[o.y2.index(y) % len(palette.RIGHT)]
        if right
        else "blue"
        if family and o.y2
        else ""
    )


def _side(
    table: pa.Table,
    xs: list[float],
    spec: LineSpec,
    o: PlotOptions,
    ys: list[str],
    right: bool,
    units: Mapping[str, str],
    labels: Mapping[str, object] | None,
) -> list[tuple] | None:
    """The curves of one axis, as (label, x, y, colour); None (and a warning) when a family
    cannot be told apart. A right axis' family is in the legend by the left one's entries."""
    curves: list[tuple] = []
    if spec.by is None:
        for y in ys:
            found = _numbers(table, y)
            if found is None:
                _no_numbers(y, spec.x, y)
            elif xs:
                hue = _hue(o, y, right, False)
                colour = (
                    palette.tinted(hue)[0] if hue else palette.curve_colour(len(curves))
                )
                title = column_title(y, units, spec.log_y, "", _names(labels))
                curves.append((quantity.mathtext(title), xs, found, colour))
        return curves
    y = ys[0]
    found = _numbers(table, y)
    by_values = (
        table.column(spec.by).to_pylist() if spec.by in table.schema.names else None
    )
    if found is None or by_values is None:
        _no_numbers(y, spec.x, y if found is None else spec.by)
    elif xs:
        try:
            values, others = families(by_values)
        except TypeError:  # a value list cannot tell curves apart
            log.warning(
                "Plot %s against %s skipped: column '%s' cannot be told apart "
                "(lists, for example).",
                y,
                spec.x,
                spec.by,
            )
            return None
        hue = _hue(o, y, right, True)

        def curve(label: str, rows: list[int], colour: str) -> tuple:
            return label, [xs[i] for i in rows], [found[i] for i in rows], colour

        for i, (value, rows) in enumerate(values):
            label = "" if right else _family_label(spec.by, value, units, labels)
            colour = palette.tinted(hue, i)[0] if hue else palette.curve_colour(i)
            curves.append(curve(quantity.mathtext(label), rows, colour))
        # one grey curve: the later values' rows, drawn value by value
        rest: dict[object, list[int]] = {}
        for i in others:
            rest.setdefault(by_values[i], []).append(i)
        for n, rows in enumerate(rest.values()):
            label = f"others ({len(rest)})" if n == 0 and not right else ""
            curves.append(curve(label, rows, palette.OTHERS[False]))
    return curves


def _draw_lines(
    axes,
    table: pa.Table,
    units: Mapping[str, str],
    spec: LineSpec,
    labels: Mapping[str, object] | None = None,
) -> bool:
    """The curves of ``spec`` on ``axes``; False (and a warning) if the plot is skipped."""
    o = spoken(spec.options, DEFAULT_LANGUAGE)
    xs = _numbers(table, spec.x)
    if xs is None:
        _no_numbers(spec.ys[0], spec.x, spec.x)
        xs = []
    sides = [(list(spec.ys), False)] + ([(list(o.y2), True)] if o.y2 else [])
    found = [_side(table, xs, spec, o, ys, right, units, labels) for ys, right in sides]
    if None in found:
        return False
    right = (list(o.y2[:1] if spec.by else o.y2), found[1]) if o.y2 else None
    paint_curves(
        axes,
        spec.x,
        (list(spec.ys), found[0]),
        right,
        o,
        units,
        (spec.log_x, spec.log_y, spec.directions),
        _names(labels),
    )
    return True


def _draw_map(
    figure,
    axes,
    table: pa.Table,
    units: Mapping[str, str],
    spec: MapSpec,
    labels: Mapping[str, object] | None = None,
) -> bool:
    """The map of ``spec`` with its colour bar; False (and a warning) if nothing to draw."""
    from matplotlib.colors import LogNorm, Normalize

    columns = [_numbers(table, name) for name in (spec.x, spec.y, spec.z)]
    if any(c is None for c in columns):
        bad = [n for n, c in zip((spec.x, spec.y, spec.z), columns) if c is None]
        log.warning(
            "Map of %s has no numbers to draw: column '%s' is text or missing.",
            spec.z,
            bad[0],
        )
        return False
    try:
        model = map_model(spec, columns, units, _names(labels))
    except ValueError as refused:
        log.warning("%s", refused)
        return False
    if model.off:
        log.warning(
            "Map of %s: %d point(s) lie past an end of the declared "
            "grid by more than its end gap and are left out.",
            spec.z,
            model.off,
        )
    norm = (
        LogNorm(vmin=model.lo, vmax=model.hi)
        if model.scale == "log"
        else Normalize(vmin=model.lo, vmax=model.hi)
    )
    image = axes.imshow(
        model.cells,
        origin="lower",
        aspect="auto",
        interpolation="nearest",
        cmap=_cmap(model.scale),
        norm=norm,
    )
    axes.set_xticks(model.x_at)
    axes.set_xticklabels(model.x_labels)
    axes.set_yticks(model.y_at)
    axes.set_yticklabels(model.y_labels)
    axes.set_xlabel(quantity.mathtext(model.x_title))
    axes.set_ylabel(quantity.mathtext(model.y_title))
    axes.set_facecolor(_EMPTY)
    figure.colorbar(image, ax=axes, label=quantity.mathtext(model.z_title))
    if model.hidden:
        axes.text(
            0.02,
            0.02,
            f"{model.hidden} cell(s) not shown: not positive on log scale",
            transform=axes.transAxes,
            fontsize=8,
        )
    return True


def _png_name(spec: LineSpec | MapSpec, shared_z: set[str]) -> str:
    if isinstance(spec, MapSpec):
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
    with Store(path, None).writing() as part:
        figure.savefig(part, dpi=_DPI, format="png")


def _by_leg(
    specs: Sequence[LineSpec | MapSpec], table: pa.Table
) -> list[tuple[LineSpec | MapSpec, str]]:
    """Each plot with the leg it draws: a plot that names a leg column gives one picture for each
    leg the points have ("up", "back"), any other (and a run with no leg) one."""
    found: list[tuple[LineSpec | MapSpec, str]] = []
    for spec in specs:
        present = (
            set(table.column(spec.leg).to_pylist())
            if spec.leg and spec.leg in table.schema.names
            else set()
        )
        legs = [leg for leg in ("up", "back") if leg in present]
        found += [(spec, leg) for leg in legs] if legs else [(spec, "")]
    return found


def _only_leg(table: pa.Table, spec: LineSpec | MapSpec, leg: str) -> pa.Table:
    if not leg or not spec.leg:
        return table
    return table.filter(pc.equal(table.column(spec.leg), leg))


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
        table = run.table()
        units = run.units
        labels = {
            c["name"]: c["label"]
            for c in run.record.get("columns") or []
            if isinstance(c, Mapping) and c.get("label")
        }
        title = _title(run.record)
        specs: list[LineSpec | MapSpec] = []
        for plot in run.record.get("plots") or []:
            spec = plot_spec(plot)
            if spec is None:
                log.warning(
                    "Plot %r is not a pair of columns or a known mapping.", plot
                )
            else:
                specs.append(spec)
        z_names = [s.z for s in specs if isinstance(s, MapSpec)]
        shared_z = {z for z in z_names if z_names.count(z) > 1}
        written = []
        for spec, leg in _by_leg(specs, table):
            figure, axes = _new_axes()
            name = _png_name(spec, shared_z) + (f"-{leg}" if leg else "")
            drawn = _only_leg(table, spec, leg)
            try:  # one plot that cannot be drawn must not lose the others
                if isinstance(spec, MapSpec):
                    if not _draw_map(figure, axes, drawn, units, spec, labels):
                        continue
                    own = spec.label
                else:
                    if not _draw_lines(axes, drawn, units, spec, labels):
                        continue
                    own = spec.options.title
                own = plain_text(own)
                shown = f"{_math(own)} · {title}" if own else title
                axes.set_title(f"{shown} · {leg}" if leg else shown)
                path = free_path(out, name + ".png")
                _save_figure(figure, path)
            except Exception as error:
                log.warning("Plot %s skipped: it cannot be drawn (%s).", name, error)
                continue
            written.append(path)
        return written


EXPORTERS: dict[str, Exporter] = {
    exporter.name: exporter for exporter in (_Csv(), _Feather(), _Png())
}

EXPORT_KINDS = tuple(EXPORTERS)
LIST_KINDS = ("csv", "feather")  # what a list of runs can be written as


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


def export_run_list(
    rows: Sequence[Mapping[str, object]], path: Path, kind: str
) -> Path:
    """The list of runs as ``csv`` or ``feather`` at ``path``; return the path written.

    Rows are flat dicts. The columns are the keys in the order first seen across the rows;
    a key a row lacks is empty (null in Feather). ``path`` is made free, never overwritten.
    Any other ``kind`` raises ValueError.
    """
    if kind not in LIST_KINDS:
        raise ValueError(f"Unknown list format '{kind}'; use csv or feather.")
    path = Path(path)
    keys = list(dict.fromkeys(key for row in rows for key in row))
    return write_table(
        path.parent,
        path.name,
        kind,
        keys,
        [[row.get(key) for key in keys] for row in rows],
    )
