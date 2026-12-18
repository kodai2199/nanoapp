"""One row per plot option: what each place must show (M9.2, C4, rule P2).

The places: the model (`plot_spec`), the app's feed for Live and Runs, the app's feed for Compare and
the PNG's matplotlib axes. A new field of `PlotOptions` without a row fails `test_every_option_has_a_row`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import export as export_module
from nanoapp_core import palette
from nanoapp_core.export import export
from nanoapp_core.plotmodel import PlotOptions, RefLine, plot_spec
from nanoapp_core.record import RecordWriter
from nanoapp_core.table import open_run, seal

from nanoapp.plot import BuiltPlot
from tests.bridges.test_bridges_compare import compare, opened  # noqa: F401  (fixture)
from tests.bridges_support import (  # noqa: F401  (fixtures)
    bridges,
    context,
    folders,
    make_set,
)
from tests.runs_support import record_of, rig, stamp  # noqa: F401  (fixture)

STARTED = "2026-11-28T13:02:13.512+00:00"
COLUMNS = [
    {"name": "vds", "unit": "V"},
    {"name": "vg", "unit": "V"},
    {"name": "ids", "unit": "A"},
]
UNITS = {c["name"]: c["unit"] for c in COLUMNS}
# 13 rows: x 0 to 12 V, y 1 to 13 V, y2 1 to 13 µA
ROWS = [{"vds": float(k), "vg": k + 1.0, "ids": (k + 1) * 1e-6} for k in range(13)]
BASE = {"x": "vds", "y": "vg"}


def never(_: Any) -> bool:
    return False


def right_of(figure: Any) -> Any:
    return figure.axes[1]


def data(axes: Any) -> list[Any]:
    return [ln for ln in axes.lines if ln.get_gid() != "reference"]


@dataclass(frozen=True)
class Row:
    """``declare`` is the plot's extra keys; each check reads what one place shows (True = right)."""

    option: str  # the field of PlotOptions
    declare: dict[str, Any]
    model: Any  # what ``plot_spec(...).options.<option>`` holds
    live: Callable[[dict[str, Any]], bool]  # the entry of Live and Runs
    compare: Callable[[dict[str, Any]], bool]  # the entry of Compare
    png: Callable[[Any], bool]  # the figure
    note: str = field(default="", compare=False)


def series_shades(entry: dict[str, Any]) -> list[Any]:
    return [s["shades"] for s in entry["series"]]


START = {"log_x": True, "log_y": True, "last": True, "fit": True}
TABLE = [
    Row(
        "y2",
        {"y2": "ids"},
        ("ids",),
        lambda e: e["y2Feed"] is not None and e["y2Feed"].count == 13,
        lambda e: (
            e["y2Feed"] is not None
            and [s["feed"].count for s in e["series"] if not s["legend"]] == [13, 13]
        ),  # a curve a run
        lambda f: len(f.axes) == 2 and len(data(right_of(f))) == 1,
    ),
    Row(
        "last",
        {"last": 3},
        3,
        lambda e: e["last"] == 3,
        lambda e: e["last"] == 0,  # not offered in Compare
        lambda f: len(data(f.axes[0])[0].get_xdata()) == 13,  # the whole run, no switch
        "Compare shows stored runs: no Last points",
    ),
    Row(
        "title",
        {"title": "Gate_g pulses"},
        "Gate_g pulses",
        lambda e: e["title"] == "Gate_g pulses",
        lambda e: e["title"] == "Gate_g pulses",
        lambda f: f.axes[0].get_title().startswith(r"Gate$_\mathregular{g}$ pulses · "),
    ),
    Row(
        "x_title",
        {"x_title": "Point"},
        "Point",
        lambda e: e["feed"].xTitle.startswith("Point"),
        lambda e: e["feed"].xTitle.startswith("Point"),
        lambda f: f.axes[0].get_xlabel() == "Point [V]",
    ),
    Row(
        "y_title",
        {"y_title": "Gate"},
        "Gate",
        lambda e: e["feed"].yTitle.startswith("Gate"),
        lambda e: e["feed"].yTitle.startswith("Gate"),
        lambda f: f.axes[0].get_ylabel() == "Gate [V]",
    ),
    Row(
        "y2_title",
        {"y2": "ids", "y2_title": "Drain"},
        "Drain",
        lambda e: e["y2Feed"].yTitle.startswith("Drain"),
        lambda e: e["y2Feed"].yTitle.startswith("Drain"),
        lambda f: right_of(f).get_ylabel() == "Drain [µA]",
    ),
    Row(
        "x_range",
        {"x_range": [0, 10]},
        (0, 10),
        lambda e: e["feed"].xRange == [0, 10] and e["feed"].held,
        lambda e: e["feed"].xRange == [0, 10] and e["feed"].held,
        lambda f: f.axes[0].get_xlim() == pytest.approx((0, 10)),
    ),
    Row(
        "y_range",
        {"y_range": [2, 9]},
        (2, 9),
        lambda e: e["feed"].yRange == [2, 9] and e["feed"].held,
        lambda e: e["feed"].yRange == [2, 9] and e["feed"].held,
        lambda f: f.axes[0].get_ylim() == pytest.approx((2, 9)),
    ),
    Row(
        "y2_range",
        {"y2": "ids", "y2_range": [0, 5e-6]},
        (0, 5e-6),
        lambda e: e["y2Feed"].yRange == [0, 5e-6],
        lambda e: e["y2Feed"].yRange == [0, 5e-6],
        lambda f: right_of(f).get_ylim() == pytest.approx((0, 5)),  # µA on the axis
    ),
    Row(
        "style",
        {"style": "points"},
        "points",
        lambda e: e["style"] == "points",
        lambda e: e["style"] == "points",
        lambda f: data(f.axes[0])[0].get_linestyle() == "None",
    ),
    Row(
        "colors",
        {"colors": {"vg": "purple"}},
        {"vg": "purple"},
        lambda e: series_shades(e) == [list(palette.NAMED["purple"])],
        lambda e: not any(series_shades(e)),  # Compare keeps each run's own colour
        lambda f: data(f.axes[0])[0].get_color() == palette.named("purple"),
        "a run has its own colour in Compare",
    ),
    Row(
        "lines",
        {"lines": [{"y": 4, "label": "four"}]},
        (RefLine(None, 4, "four"),),
        lambda e: [(r["y"], r["label"]) for r in e["refs"]] == [(4, "four")],
        lambda e: [(r["y"], r["label"]) for r in e["refs"]] == [(4, "four")],
        lambda f: (
            [
                list(ln.get_ydata())
                for ln in f.axes[0].lines
                if ln.get_gid() == "reference"
            ]
            == [[4, 4]]
            and "four" in [t.get_text() for t in f.axes[0].texts]
        ),
    ),
    Row(
        "start",
        {"last": 3, "start": START},
        START,
        lambda e: (
            e["feed"].logX and e["feed"].logY and e["feed"].last and e["feed"].fit
        ),
        lambda e: e["feed"].logX and e["feed"].logY and not e["feed"].last,
        lambda f: (f.axes[0].get_xscale(), f.axes[0].get_yscale()) == ("log", "log"),
        "Compare and the PNG show whole runs: log axes only",
    ),
]
ROW_IDS = [row.option for row in TABLE]


def declared(row: Row, **more: Any) -> dict[str, Any]:
    return {**BASE, **row.declare, **more}


def live_entry(plot: dict[str, Any], owner: Any) -> dict[str, Any]:
    spec = plot_spec(plot)
    assert spec is not None
    built = BuiltPlot(spec, {}, UNITS, "en", owner)
    built.append_rows(ROWS)
    built.flush()
    return built.entry()


def stored_run(folder: Path, name: str, plot: dict[str, Any]) -> Path:
    folder.mkdir(parents=True)
    record = record_of(name=name, plots=(plot,), started=stamp(0), ended=stamp(1))
    record["columns"] = COLUMNS
    state, ended = record.pop("state"), record.pop("ended")
    writer = RecordWriter(folder, record)
    writer.points(ROWS)
    seal(folder, writer.close(state=state, ended=ended))
    return folder


def compare_entry(plot: dict[str, Any], compare: Any) -> dict[str, Any]:  # noqa: F811
    """The entry the Compare bridge makes of two stored runs that declare ``plot``."""
    bridge, one = compare
    opened(bridge, *(stored_run(one.project / n, n, plot) for n in ("a", "b")))
    return bridge.plots[0]


def png_figure(plot: dict[str, Any], folder: Path, monkeypatch: Any) -> Any:
    seen: list[Any] = []
    monkeypatch.setattr(export_module, "_save_figure", lambda f, path: seen.append(f))
    record = {
        "run": "r1",
        "name": "S12",
        "made_by": {"kind": "experiment", "name": "Table"},
        "source": {"bench": {}},
        "columns": COLUMNS,
        "plots": [plot],
        "started": STARTED,
        "safe": True,
    }
    folder.mkdir(parents=True)
    writer = RecordWriter(folder, record)
    writer.points(ROWS)
    writer.close(state="done", ended=STARTED, safe=True)
    seal(folder, writer.record)
    export(open_run(folder), ["png"], folder / "out")
    (figure,) = seen
    return figure


def test_every_option_has_a_row() -> None:
    assert sorted(ROW_IDS) == sorted(PlotOptions._fields)
    assert len(set(ROW_IDS)) == len(ROW_IDS)


@pytest.mark.parametrize("row", TABLE, ids=ROW_IDS)
def test_the_model_holds_it(row: Row) -> None:
    spec = plot_spec(declared(row))
    assert spec is not None
    assert getattr(spec.options, row.option) == row.model


@pytest.mark.parametrize("row", TABLE, ids=ROW_IDS)
def test_live_and_runs_show_it(row: Row, qapp: Any) -> None:
    assert row.live(live_entry(declared(row), qapp)), row.option


@pytest.mark.parametrize("row", TABLE, ids=ROW_IDS)
def test_compare_shows_it(row: Row, compare: Any) -> None:  # noqa: F811
    assert row.compare(compare_entry(declared(row), compare)), row.option


@pytest.mark.parametrize("row", TABLE, ids=ROW_IDS)
def test_the_png_shows_it(row: Row, tmp_path: Path, monkeypatch: Any) -> None:
    figure = png_figure(declared(row), tmp_path / "run", monkeypatch)
    assert row.png(figure), row.option


def test_a_log_axis_has_no_place_for_a_zero_range(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """A range from 0 on a log axis is left to the axis (the start key makes y log here)."""
    plot = {**BASE, "y_range": [0, 10], "start": {"log_y": True}}
    axes = png_figure(plot, tmp_path / "run", monkeypatch).axes[0]
    assert axes.get_yscale() == "log" and axes.get_ylim()[0] > 0
