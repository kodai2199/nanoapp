"""Getting data out: CSV, Feather and PNG of a run, and the list of runs as CSV or Feather."""

from __future__ import annotations

import contextlib
import csv
import logging
import math
import os
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol

import pyarrow as pa
import pyarrow.feather as feather

from nanoapp_core.names import folder_name, plain_text
from nanoapp_core.table import StoredRun, append_log, open_run

log = logging.getLogger("nanoapp.core.export")

_ENCODING = "utf-8-sig"  # the BOM makes Excel show µ and Ω
_FIGURE_SIZE = (6.4, 4.8)
_DPI = 300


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


def _label(name: str, units: Mapping[str, str], absolute: bool = False) -> str:
    shown = f"|{name}|" if absolute else name
    return f"{shown} [{units[name]}]" if units.get(name) else shown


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
    experiment = record.get("experiment")
    if isinstance(experiment, Mapping):
        experiment = plain_text(experiment.get("name"))
    started = record.get("started")
    date = ""
    if isinstance(started, str):
        try:
            date = datetime.fromisoformat(started).date().isoformat()
        except ValueError:
            date = started[:10]
    parts = [experiment, record.get("name"), date]
    text = " · ".join(str(part) for part in parts if part)
    if _simulated(record):
        text += " (simulated)"
    return text


def _simulated(record: Mapping) -> bool:
    """Whether any instrument of the record only pretended (older records say nothing)."""
    instruments = record.get("instruments")
    return isinstance(instruments, list) and any(
        isinstance(item, Mapping) and item.get("simulated") is True
        for item in instruments
    )


def _plot_spec(plot: object) -> tuple[str, str, bool, bool] | None:
    """A declared plot as (x, y, log x, log y): a pair or a mapping; None if neither."""
    if isinstance(plot, Mapping):
        x, y = plot.get("x"), plot.get("y")
        log_x, log_y = bool(plot.get("log_x")), bool(plot.get("log_y"))
    elif isinstance(plot, (list, tuple)) and len(plot) == 2:
        (x, y), log_x, log_y = plot, False, False
    else:
        return None
    if not isinstance(x, str) or not isinstance(y, str):
        return None
    return x, y, log_x, log_y


class _Png:
    name = "png"

    def export(self, run: StoredRun, out: Path) -> list[Path]:
        """One ``x-y.png`` per declared plot, for print at 300 dpi; no window is opened."""
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        table = run.table()
        units = run.units
        title = _title(run.record)
        written = []
        for plot in run.record.get("plots") or []:
            spec = _plot_spec(plot)
            if spec is None:
                log.warning("Plot %r is not a pair of columns or a mapping.", plot)
                continue
            x, y, log_x, log_y = spec
            figure = Figure(figsize=_FIGURE_SIZE, layout="tight")
            FigureCanvasAgg(figure)
            axes = figure.subplots()
            xs, ys = _numbers(table, x), _numbers(table, y)
            if xs is None or ys is None:
                bad = x if xs is None else y
                log.warning(
                    "Plot %s against %s has no numbers to draw: column '%s' is text or missing.",
                    y,
                    x,
                    bad,
                )
            elif xs:
                dropped = 0
                if log_x or log_y:  # absolute values; zero has no place on a log axis
                    xs, ys, dropped = _for_log(xs, ys, log_x, log_y)
                    if log_x:
                        axes.set_xscale("log")
                    if log_y:
                        axes.set_yscale("log")
                if dropped:
                    axes.text(
                        0.02,
                        0.02,
                        f"{dropped} point(s) not shown: zero on a log axis",
                        transform=axes.transAxes,
                        fontsize=8,
                    )
                axes.plot(xs, ys, marker="o", markersize=3, linewidth=1)
            axes.grid(True)
            axes.set_xlabel(_label(x, units, log_x))
            axes.set_ylabel(_label(y, units, log_y))
            axes.set_title(title)
            path = free_path(out, folder_name(f"{x}-{y}", fallback="plot") + ".png")
            with _whole(path) as part:
                figure.savefig(part, dpi=_DPI, format="png")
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
    out = Path(out) if out is not None else run.folder / "exports"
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
