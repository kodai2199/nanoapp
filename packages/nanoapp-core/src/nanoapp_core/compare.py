"""Compare: the plots several runs share, drawn on one figure per plot, as PNG and CSV.

`compare(runs)` is the data (one series per run and shared plot, a colour per run, the
legend from what differs among the runs); `write_png` and `write_csv` write it out. The
window draws the same `Comparison` with the run plot (M8 D7).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_core import palette, quantity
from nanoapp_core.analyses import column_numbers, going, same_unit
from nanoapp_core.languages import DEFAULT_LANGUAGE
from nanoapp_core.errors import ProblemValueError, Refused
from nanoapp_core.export import _no_numbers, write_table, free_path
from nanoapp_core.names import folder_name, natural_key, plain_text
from nanoapp_core.numbers import number_text
from nanoapp_core import plotmodel
from nanoapp_core.problems import Problem, sentence
from nanoapp_core.plotmodel import (
    MAX_CURVES,
    LineSpec,
    Part,
    PlotOptions,
    plot_spec,
    say,
    spoken,
    start_log,
)
from nanoapp_core.table import StoredRun

log = logging.getLogger("nanoapp.core.compare")

# How the app words a value for the legend: (value, unit, by_sample, name) -> text; `by_sample`
# is what each sample had when the value is none, `name` the parameter's (or column's) name.
Shown = Callable[[object, str, "Mapping[str, object] | None", str], str]

_SAME = 1e-9  # relative: two numbers closer than this are the same value


@dataclass
class Segment:
    """Some rows of a series: one sweep direction of one cycle (or all rows, forward,
    cycle 1, when the plot has no directions). ``curve`` numbers the curves of a ``by``
    plot (0 for the rest)."""

    direction: str
    cycle: int
    rows: list[int]
    curve: int = 0


@dataclass
class Series:
    """One run's curve on one shared plot: ``x`` and ``y`` in the run's own units, the
    run's legend ``label`` and ``colour`` (the palette's, in run order)."""

    run: str
    label: str
    colour: str
    x: list[float]
    y: list[float]
    segments: list[Segment] = field(default_factory=list)


@dataclass
class ComparedPlot:
    """A shared plot with one series per run; ``directions`` tells that the segments
    are drawn forward solid and backward dashed."""

    name: str
    x: str
    y: str
    x_unit: str
    y_unit: str
    log_x: bool
    log_y: bool
    directions: bool
    series: list[Series]
    # the author's, but for the colours: a run has its own
    options: PlotOptions = field(default_factory=PlotOptions)
    y2: list[list[Series]] = field(
        default_factory=list
    )  # a series per run for each right-axis column
    y2_units: list[str] = field(default_factory=list)


@dataclass
class Comparison:
    """The runs compared (their names), the legend of each and the plots they share."""

    runs: list[str]
    legend: list[str]
    plots: list[ComparedPlot]
    notes: list[str] = field(default_factory=list)  # plots left out, and why
    # The facts behind each note, one per note: (x, y, [(column, unit of the first run, unit of another)])
    clashes: list[tuple[str, str, list[tuple[str, str, str]]]] = field(
        default_factory=list
    )
    # one per note after those of `clashes`: a run that has no column of a plot
    gaps: list[Problem] = field(default_factory=list)
    # plots not in every run, left out: (x, y, the declared title or None); one note for them all
    left_out: list[tuple[str, str, object]] = field(default_factory=list)


def _line_spec(plot: object) -> LineSpec | None:
    """The plot as one curve per run: a single y column (maps and several y do not compare)."""
    spec = plot_spec(plot)
    if isinstance(spec, LineSpec) and len(spec.ys) == 1:
        return spec
    return None


def shared_plots(runs: Sequence[StoredRun]) -> list:
    """The plots every run declares (the same x and y columns), as the first run
    declares them (``by``, ``log_x``, ``log_y`` and ``directions`` are its), in its order."""
    if not runs:
        return []
    keys = [
        {
            (spec.x, spec.ys[0])
            for plot in run.record.get("plots") or []
            if (spec := _line_spec(plot))
        }
        for run in runs
    ]
    found, seen = [], set()
    for plot in runs[0].record.get("plots") or []:
        spec = _line_spec(plot)
        if spec is None:
            continue
        key = (spec.x, spec.ys[0])
        if key in seen or not all(key in other for other in keys[1:]):
            continue
        seen.add(key)
        found.append(plot)
    return found


def unshared_plots(runs: Sequence[StoredRun]) -> list[tuple[str, str, object]]:
    """The line plots some run declares and not every run does: ``(x, y, title)``, in the order
    the runs list them, each once."""
    shared = {(s.x, s.ys[0]) for p in shared_plots(runs) if (s := _line_spec(p))}
    found: dict[tuple[str, str], object] = {}
    for run in runs:
        for plot in run.record.get("plots") or []:
            spec = _line_spec(plot)
            key = (spec.x, spec.ys[0]) if spec else None
            if key and key not in shared and key not in found:
                found[key] = spec.options.title
    return [(x, y, title) for (x, y), title in found.items()]


def _left_out_note(left_out: Sequence[tuple[str, str, object]], runs) -> str:
    """The sentence for the plots not in every run, named in English."""
    names = {}
    for run in runs:
        for column in run.record.get("columns") or ():
            if isinstance(column, Mapping) and column.get("label"):
                names.setdefault(column["name"], say(column["label"], DEFAULT_LANGUAGE))
    named = [
        say(title, DEFAULT_LANGUAGE) or f"{names.get(y, y)} against {names.get(x, x)}"
        for x, y, title in left_out
    ]
    return f"Not in every run, left out: {'; '.join(named)}."


def _name(run: StoredRun) -> str:
    return str(run.record.get("name") or run.record.get("run") or "")


def _same(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=_SAME, abs_tol=0.0) or a == b
    return a == b


def _quantities(
    run: StoredRun, with_columns: bool, parameter_labels: Mapping[str, str] = {}
) -> dict[str, tuple[str, object, str]]:
    """What describes the run: name -> (label, value, unit); its parameters, then its
    columns that hold one value for the whole run."""
    found: dict[str, tuple[str, object, str]] = {}
    for p in run.record.get("parameters") or []:
        if isinstance(p, Mapping) and isinstance(p.get("name"), str):
            label = (
                plain_text(p.get("label"))
                or parameter_labels.get(p["name"])
                or p["name"]
            )
            value, by_sample = p.get("value"), p.get("by_sample")
            if value is None and isinstance(by_sample, Mapping) and by_sample:
                value = dict(by_sample)  # the samples had different values
            found[p["name"]] = (label, value, p.get("unit") or "")
    if with_columns:
        table = run.table()
        labels = {
            c["name"]: plain_text(c.get("label")) or c["name"]
            for c in run.record.get("columns") or []
            if isinstance(c, Mapping) and "name" in c
        }
        for name in table.schema.names:
            if name in found:
                continue
            try:
                values = [v for v in table.column(name).to_pylist() if v is not None]
            except Exception:  # a column Python cannot read as plain values
                continue
            if values and all(_same(values[0], v) for v in values[1:]):
                found[name] = (
                    labels.get(name, name),
                    values[0],
                    run.units.get(name, ""),
                )
    return found


def _text(
    name: str, label: str, value: object, unit: str, shown: Shown | None = None
) -> str:
    if isinstance(value, Mapping):  # what each sample had, in sample order
        ordered = sorted(value.items(), key=lambda one: natural_key(str(one[0])))
        if shown is not None:
            return f"{label} = {shown(None, unit, dict(ordered), name)}"
        return f"{label} = " + " \u00b7 ".join(
            f"{sample}: {number_text(one)}" + (f" {unit}" if unit else "")
            for sample, one in ordered
        )
    if value is None:  # no value: a dash alone, never a unit after it
        return f"{label} = –"
    if isinstance(value, bool):
        value = "yes" if value else "no"
    elif shown is not None:
        return f"{label} = {shown(value, unit, None, name)}"
    return f"{label} = {number_text(value)}" + (f" {unit}" if unit else "")


def legend(
    runs: Sequence[StoredRun],
    parameter_labels: Sequence[Mapping[str, str]] = (),
    shown: Shown | None = None,
    run_names: Sequence[str] | None = None,
) -> list[str]:
    """One legend entry per run: the parameters (and the columns constant within each
    run) whose values differ among the runs, as ``V_DS = 5 V``, joined with ", "; the
    run names when nothing differs. A parameter the samples of a run differ on reads as
    each sample's value. `shown(value, unit, by_sample, name)`, when given, words a value (the
    app's own typed text); without it values read as plain numbers."""
    names = list(run_names) if run_names else [_name(run) for run in runs]
    if len(runs) < 2:
        return names
    if steps := _steps(runs, parameter_labels):
        return steps[0]
    # a column is only a constant of a run that has several points
    with_columns = all(
        (run.record.get("points") or run.table().num_rows) > 1 for run in runs
    )
    per_run = [
        _quantities(
            run, with_columns, parameter_labels[n] if n < len(parameter_labels) else {}
        )
        for n, run in enumerate(runs)
    ]
    order = list(dict.fromkeys(name for found in per_run for name in found))
    differing = []
    for name in order:
        pairs = [found[name][1:] if name in found else (None, "") for found in per_run]
        first, unit = pairs[0]
        # 5 V and 5 mV differ; where there is no value the unit says nothing
        if not all(_same(first, v) and (v is None or u == unit) for v, u in pairs[1:]):
            differing.append(name)
    if not differing:
        return names
    texts = []
    for found in per_run:
        parts = [
            _text(name, *found[name], shown) for name in differing if name in found
        ]
        texts.append(", ".join(parts))
    return [text or name for text, name in zip(texts, names)]


def _segments(spec: LineSpec, xs: list[float], by_values: list | None) -> list[Segment]:
    """The rows of one run's curve: by family (when ``by``), and by direction when asked."""
    if by_values is None:
        curves = [list(range(len(xs)))]
    else:
        try:
            families, others = plotmodel.families(by_values, MAX_CURVES)
        except TypeError:  # values that cannot tell curves apart: one curve
            families, others = [(None, list(range(len(xs))))], []
        curves = [rows for _, rows in families]
        if others:
            curves.append(others)
    found: list[Segment] = []
    for curve, rows in enumerate(curves):
        if spec.directions:
            parts = plotmodel.parts(xs, rows, curve)
        else:
            parts = [Part("forward", 1, rows, curve)]
        found.extend(Segment(p.direction, p.cycle, p.rows, p.curve) for p in parts)
    return found


def _points(run: StoredRun, table, name: str, units: Mapping[str, str]) -> list[float]:
    """The floats of `name` in the first run's unit, a gap NaN: the analyses' read.
    ProblemValueError when the column is missing or not numbers."""
    found = column_numbers(
        table, name, run.units.get(name, ""), units.get(name, ""), _name(run)
    )
    return [math.nan if v is None else v for v in found]


def _unit_note(x: str, y: str, found: list[tuple[str, str, str]]) -> str:
    """Why a plot is left out: the units the first run and another give a column."""
    parts = [
        f"{name} in {a or 'no unit'} and in {b or 'no unit'}" for name, a, b in found
    ]
    return (
        f"Plot {y} against {x} is left out: not the same quantity ({'; '.join(parts)})."
    )


def _steps(
    runs: Sequence[StoredRun], parameter_labels: Sequence[Mapping[str, str]]
) -> tuple[list[str], list[int]] | None:
    """The runs of one series (two or more, one value each): the legend of each step, ``Gate
    1.2 V`` as a plot's family has it, and its colour slot, the rank of its value. None otherwise."""
    blocks = [run.record.get("series") for run in runs]
    if len(runs) < 2 or not all(isinstance(block, Mapping) for block in blocks):
        return None
    values = [block.get("value") for block in blocks]
    if len({block.get("id") for block in blocks}) != 1 or not all(
        isinstance(v, Mapping) and isinstance(v.get("set"), (int, float))
        for v in values
    ):
        return None
    ranked = sorted({v["set"] for v in values})
    texts = []
    for n, (run, v) in enumerate(zip(runs, values)):
        found = _quantities(
            run, False, parameter_labels[n] if n < len(parameter_labels) else {}
        )
        label = found[v["name"]][0] if v.get("name") in found else str(v.get("name"))
        texts.append(plotmodel.family_label(label, v["set"], v.get("unit") or ""))
    return texts, [ranked.index(v["set"]) for v in values]


def compare(
    runs: Sequence[StoredRun],
    parameter_labels: Sequence[Mapping[str, str]] = (),
    shown: Shown | None = None,
    run_names: Sequence[str] | None = None,
) -> Comparison:
    """The plots the runs share, each with one series per run: its points, the legend
    label, a colour from the palette in run order, and its direction segments.

    A column's unit is that of the first run that has it: another run's in the same unit
    with another prefix (``mA`` for ``A``) is converted. A plot whose columns are not the
    same quantity in every run is left out, and `notes` says so; so is a run that has no
    column, from that curve alone. `Refused` when a run is still being
    recorded."""
    runs = list(runs)
    for run in runs:
        if run.record.get("state") == "running":
            raise Refused(going(run.record))
    labels = legend(runs, parameter_labels, shown, run_names)
    steps = _steps(runs, parameter_labels)
    tables = [run.table() for run in runs]
    shown_names = list(run_names) if run_names else [_name(run) for run in runs]
    plots = []
    notes = []
    clashes = []
    gaps: list[Problem] = []
    for plot in shared_plots(runs):
        spec = _line_spec(plot)
        assert spec is not None
        y, y2 = spec.ys[0], spec.options.y2
        having = {
            name: [r for r, t in zip(runs, tables) if name in t.schema.names]
            for name in (spec.x, y, *y2)
        }
        units = {
            name: found[0].units.get(name, "") if found else ""
            for name, found in having.items()
        }
        clash = [
            (name, units[name], run.units.get(name, ""))
            for name, found in having.items()
            for run in found
            if not same_unit(units[name], run.units.get(name, ""))
        ]
        if clash:
            notes.append(_unit_note(spec.x, y, clash))
            clashes.append((spec.x, y, clash))
            log.warning(notes[-1])
            continue
        found = []
        for column in (y, *y2):
            series = []
            for n, (run, table) in enumerate(zip(runs, tables)):
                lacks = [c for c in (spec.x, column) if c not in table.schema.names]
                if lacks:
                    twin = shown_names.count(shown_names[n]) > 1  # the legend tells
                    said = labels[n] if twin else shown_names[n]
                    facts = {"run": said, "column": lacks[0]}
                    gap = Problem("no-run-column", facts)
                    if gap not in gaps:
                        gaps.append(gap)
                    xs, ys = [], []
                else:
                    try:
                        xs = _points(run, table, spec.x, units)
                        ys = _points(run, table, column, units)
                    except ProblemValueError as error:  # a column that is text
                        _no_numbers(column, spec.x, error.problem.facts["column"])
                        xs, ys = [], []
                by_values = None
                if spec.by is not None and spec.by in table.schema.names and xs:
                    by_values = table.column(spec.by).to_pylist()
                series.append(
                    Series(
                        _name(run),
                        labels[n],
                        palette.curve_colour(steps[1][n] if steps else n),
                        xs,
                        ys,
                        _segments(spec, xs, by_values) if xs else [],
                    )
                )
            found.append(series)
        plots.append(
            ComparedPlot(
                folder_name(f"{spec.x}-{y}", fallback="plot"),
                spec.x,
                y,
                units.get(spec.x, ""),
                units.get(y, ""),
                spec.log_x,
                spec.log_y,
                spec.directions,
                found[0],
                spec.options._replace(colors={}),
                found[1:],
                [units.get(name, "") for name in y2],
            )
        )
    notes += [sentence(gap) for gap in gaps]
    left_out = unshared_plots(runs)
    if left_out:
        notes.append(_left_out_note(left_out, runs))  # last: after clashes and gaps
        log.warning(notes[-1])
    return Comparison(shown_names, labels, plots, notes, clashes, gaps, left_out)


def write_png(comparison: Comparison, out_folder: Path) -> list[Path]:
    """One PNG per shared plot, ``compare-x-y.png``: the run export's look, the legend
    inside, y linear or log as the plot says (|y| on a log axis). Returns the files
    written; never overwrites one."""
    from nanoapp_core.export import _new_axes, _save_figure, paint_curves

    out = Path(out_folder)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for plot in comparison.plots:
        figure, axes = _new_axes()
        options = spoken(plot.options, DEFAULT_LANGUAGE)
        units = {
            plot.x: plot.x_unit,
            plot.y: plot.y_unit,
            **dict(zip(options.y2, plot.y2_units)),
        }

        def curves(series: list[Series]) -> list[tuple]:
            # a parameter legend names quantities (V_ds); a run's name is the user's own
            return [
                (
                    s.label
                    if s.label == comparison.runs[n]
                    else quantity.mathtext(s.label),
                    s.x,
                    s.y,
                    s.colour,
                    [Part(g.direction, g.cycle, g.rows, g.curve) for g in s.segments],
                )
                for n, s in enumerate(series)
            ]

        right = [("", *c[1:]) for group in plot.y2 for c in curves(group)]
        paint_curves(
            axes,
            plot.x,
            ([plot.y], curves(plot.series)),
            (list(options.y2), right) if options.y2 else None,
            options,
            units,
            (*start_log(plot), plot.directions),
        )
        title = f"Comparison of {len(plot.series)} runs"
        axes.set_title(
            f"{quantity.mathtext(options.title)} · {title}" if options.title else title
        )
        path = free_path(out, f"compare-{plot.name}.png")
        _save_figure(figure, path)
        written.append(path)
    return written


def write_csv(comparison: Comparison, out_folder: Path) -> list[Path]:
    """``compare.csv`` in long format: run, plot, x, y, direction, cycle. Direction and
    cycle are empty for a plot without directions. Returns the file written."""
    rows = []
    for plot in comparison.plots:
        for s in plot.series:
            for seg in s.segments:
                for i in seg.rows:
                    rows.append(
                        [
                            s.run,
                            plot.name,
                            s.x[i],
                            s.y[i],
                            seg.direction if plot.directions else "",
                            seg.cycle if plot.directions else "",
                        ]
                    )
    names = ["run", "plot", "x", "y", "direction", "cycle"]
    return [write_table(out_folder, "compare.csv", "csv", names, rows)]
