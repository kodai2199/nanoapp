"""Plot feeds: several curves, families, maps; the run bridge and the history build them (M6.4 step 6d)."""

from __future__ import annotations

import math
import random
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import table
from nanoapp_core.export import _map_grid
from nanoapp_core.record import RecordWriter
from PySide6.QtCore import QCoreApplication

from nanoapp.mapfeed import MAX_CELLS, MapFeed
from nanoapp.plot import (
    BuiltPlot,
    CurvesFeed,
    LineSpec,
    MapSpec,
    PlotFeed,
    plot_spec,
)
from tests.bridges_support import until
from tests.run_support import RunSet, open_project
from tools.fakes.run import FakeControl, make_offer
from tests.runs_support import record_of

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.runs_support")

REF = "plug:mod:exp"


def rows(n: int, **columns: Any) -> list[dict[str, Any]]:
    return [
        {k: v(i) if callable(v) else v for k, v in columns.items()} for i in range(n)
    ]


# --- the plot declarations ----------------------------------------------------------------------


def test_every_declared_shape_is_read_as_export_reads_it() -> None:
    assert plot_spec(["vg", "i"]) == LineSpec("vg", ["i"], None, False, False)
    assert plot_spec({"x": "a", "y": "b", "log_x": 1, "log_y": True}) == LineSpec(
        "a", ["b"], None, True, True
    )
    assert plot_spec({"x": "a", "y": ["b", "c"]}) == LineSpec(
        "a", ["b", "c"], None, False, False
    )
    assert plot_spec({"x": "a", "y": "b", "by": "g"}) == LineSpec(
        "a", ["b"], "g", False, False
    )
    spec = plot_spec(
        {"map": True, "x": "a", "y": "b", "z": "c", "scale": "log", "xs": [1, 2]}
    )
    assert spec == MapSpec("a", "b", "c", "log", [1.0, 2.0], None, None)
    for bad in (
        "junk",
        ["a"],
        {"x": "a"},
        {"map": True, "x": "a", "y": "b"},
        {"map": True, "x": "a", "y": "b", "z": "c", "scale": "cubic"},
        {"map": True, "x": "a", "y": "b", "z": "c", "xs": ["q"]},
        {"x": "a", "y": []},
    ):
        assert plot_spec(bad) is None


# --- several curves ------------------------------------------------------------------------------


def test_one_curve_per_y_column_shares_axes_and_gets_its_own_colour(qapp: Any) -> None:
    family = CurvesFeed("v", ["a", "b"], units={"v": "V", "a": "A", "b": "A"})
    family.append_rows(
        rows(5, v=lambda i: float(i), a=lambda i: 1.0 * i, b=lambda i: 100.0 * i)
    )
    series = family.series()
    assert [(s["name"], s["colour"], s["others"]) for s in series] == [
        ("a", 0, False),
        ("b", 1, False),
    ]
    assert [s["feed"].count for s in series] == [5, 5]
    assert series[0]["feed"] is family.feed
    # the first curve alone would end at 4; the axes are the two curves' together
    assert series[0]["feed"].yRange == series[1]["feed"].yRange
    assert series[0]["feed"].yRange[1] >= 400.0
    assert series[1]["feed"].yUnit == "A" and series[1]["feed"].xName == "v"


def test_a_row_that_lacks_a_column_counts_for_that_curve_as_not_a_number(
    qapp: Any,
) -> None:
    family = CurvesFeed("v", ["a", "b"])
    family.append_rows([{"v": 1.0, "a": 2.0}, {"v": "bad", "a": None, "b": 3.0}])
    a, b = (s["feed"] for s in family.series())
    assert (a.count, b.count) == (2, 2)
    assert a.dropped == 1 and b.dropped == 2


def test_log_axes_apply_to_every_curve(qapp: Any) -> None:
    family = CurvesFeed("v", ["a", "b"], log_x=True, log_y=True)
    family.append_rows(rows(4, v=lambda i: 10.0**i, a=lambda i: 10.0**i, b=0.0))
    a, b = (s["feed"] for s in family.series())
    assert a.logX and a.logY and b.logX and b.logY
    assert a.xRange == [0.0, 3.0] and a.yRange == [0.0, 3.0]
    assert b.dropped == 4


def test_a_log_x_axis_ranges_in_decades_and_reads_back_the_nearest_point(
    qapp: Any,
) -> None:
    feed = PlotFeed()
    feed.logX = True
    feed.xName, feed.xUnit = "f", "Hz"
    feed.append([1.0, 10.0, 100.0, 1000.0], [1.0, 2.0, 3.0, 4.0])
    assert feed.xRange == [0.0, 3.0]
    labels = [t["label"] for t in feed.xTicks]
    assert "1" in labels and "10" in labels and "1k" in labels
    assert feed.xTitle == "f (Hz)"
    reading = feed.nearestIndex(0.34)
    assert reading["index"] == 1 and abs(reading["xAt"] - 1 / 3) < 1e-9


def test_one_pair_feed_is_unchanged_by_the_family_it_may_join(qapp: Any) -> None:
    feed = PlotFeed()
    feed.append([0.0, 1.0], [0.0, 2.0])
    assert feed.xRange == [0.0, 1.0] and feed.yRange == [0.0, 2.0] and not feed.logX


# --- families ------------------------------------------------------------------------------------


def family_rows(values: int, per: int = 3) -> list[dict[str, Any]]:
    out = []
    for step in range(per):
        for v in range(values):
            out.append({"vd": float(step), "id": float(v * 10 + step), "vg": float(v)})
    return out


def test_a_family_has_one_curve_per_value_in_order_of_first_appearance(
    qapp: Any,
) -> None:
    family = CurvesFeed("vd", ["id"], "vg", units={"vg": "V", "id": "A"})
    family.append_rows(
        [{"vd": 0.0, "id": 1.0, "vg": 2.0}, {"vd": 0.0, "id": 2.0, "vg": 1.0}]
    )
    family.append_rows([{"vd": 1.0, "id": 3.0, "vg": 2.0}])
    series = family.series()
    assert [s["value"] for s in series] == [2.0, 1.0]
    assert [s["label"] for s in series] == ["vg 2 V", "vg 1 V"]
    assert [s["feed"].count for s in series] == [2, 1]
    assert [s["colour"] for s in series] == [0, 1]


def test_a_family_of_thirty_has_twenty_four_curves_and_one_others(qapp: Any) -> None:
    family = CurvesFeed("vd", ["id"], "vg")
    told: list[int] = []
    family.seriesChanged.connect(lambda: told.append(len(family.series())))
    family.append_rows(family_rows(30))
    series = family.series()
    assert len(series) == 25
    assert [s["value"] for s in series[:24]] == [float(v) for v in range(24)]
    last = series[24]
    assert last["others"] and last["colour"] == -1 and last["count"] == 6
    assert last["feed"].count == 18  # 6 values of 3 points: none lost
    assert sum(s["feed"].count for s in series) == 90
    assert told == [25]  # told once for the batch
    # a later point of a folded value joins the others; a new curve is not made
    family.append_rows([{"vd": 9.0, "id": 1.0, "vg": 29.0}])
    assert len(family.series()) == 25 and family.series()[24]["feed"].count == 19


def test_family_rows_with_no_value_to_tell_them_apart_are_left_out(qapp: Any) -> None:
    family = CurvesFeed("x", ["y"], "g")
    family.append_rows(
        [
            {"x": 1.0, "y": 1.0, "g": None},
            {"x": 1.0, "y": 1.0, "g": math.nan},
            {"x": 1.0, "y": 1.0, "g": [1, 2]},
            {"x": 1.0, "y": 1.0, "g": 1.0},
        ]
    )
    assert [s["feed"].count for s in family.series()] == [1]


def test_relabelling_names_the_curves_in_the_new_language(qapp: Any) -> None:
    family = CurvesFeed("v", ["a"], label=lambda n: n.upper())
    family.append_rows([{"v": 1.0, "a": 1.0}])
    assert family.series()[0]["label"] == "A" and family.feed.yName == "A"
    family.relabel(lambda n: f"<{n}>")
    assert family.series()[0]["label"] == "<a>" and family.feed.yName == "<a>"


# --- maps ----------------------------------------------------------------------------------------


def fill(feed: MapFeed, points: list[tuple[float, float, float]]) -> None:
    feed.append([p[0] for p in points], [p[1] for p in points], [p[2] for p in points])


def serpentine(nx: int, ny: int, skip: set[tuple[int, int]] = frozenset()):  # type: ignore[assignment]
    for j in range(ny):
        order = range(nx) if j % 2 == 0 else range(nx - 1, -1, -1)
        for i in order:
            if (i, j) not in skip:
                yield (float(i), float(j), float(i * 10 + j))


def test_a_serpentine_map_fills_its_cells_in_any_order_and_leaves_missing_ones_empty(
    qapp: Any,
) -> None:
    feed = MapFeed()
    fill(feed, list(serpentine(4, 3, skip={(1, 1), (3, 2)})))
    assert (feed.columns, feed.rows, feed.filled) == (4, 3, 10)
    assert feed.xs == [0.0, 1.0, 2.0, 3.0] and feed.ys == [0.0, 1.0, 2.0]
    assert (
        feed.cell(2, 1) == 21.0 and feed.cell(1, 1) is None and feed.cell(3, 2) is None
    )
    assert feed.cell(9, 9) is None
    assert sorted(feed.filled_cells())[:2] == [(0, 0, 0.0), (0, 1, 1.0)]


def test_a_grid_that_is_not_declared_grows_sorted_as_new_values_arrive(
    qapp: Any,
) -> None:
    feed = MapFeed()
    fill(feed, [(5.0, 1.0, 1.0)])
    fill(feed, [(2.0, 1.0, 2.0), (9.0, 0.5, 3.0)])
    assert feed.xs == [2.0, 5.0, 9.0] and feed.ys == [0.5, 1.0]
    assert (feed.cell(0, 1), feed.cell(1, 1), feed.cell(2, 0)) == (2.0, 1.0, 3.0)
    # a point in a cell again replaces it; points with no number are counted and left out
    fill(feed, [(5.0, 1.0, 7.0), (math.nan, 1.0, 1.0), (1.0, 1.0, math.inf)])
    assert feed.cell(1, 1) == 7.0 and feed.filled == 3 and feed.dropped == 2
    assert feed.xs == [2.0, 5.0, 9.0]


def test_points_off_a_declared_grid_go_to_the_nearest_cell_unless_past_an_end(
    qapp: Any,
) -> None:
    feed = MapFeed(xs=[0, 1, 2, 3], ys=[10, 20])
    fill(
        feed,
        [
            (0.2, 10.0, 1.0),  # nearest column 0
            (1.6, 21.0, 2.0),  # column 2, row 1
            (3.9, 20.0, 3.0),  # past the end by less than the gap (1): column 3
            (4.6, 20.0, 4.0),  # past the end by more than the gap: left out
            (-0.4, 10.0, 5.0),  # before the start by less than the gap: column 0
        ],
    )
    assert feed.columns == 4 and feed.rows == 2
    assert feed.cell(0, 0) == 5.0  # the later point in the cell wins
    assert feed.cell(2, 1) == 2.0 and feed.cell(3, 1) == 3.0
    assert feed.off == 1 and feed.filled == 3


def test_a_declared_grid_keeps_its_order_and_a_one_value_axis_keeps_every_point(
    qapp: Any,
) -> None:
    feed = MapFeed(xs=[3, 1, 2], ys=[5])
    fill(feed, [(1.0, 99.0, 1.0), (3.0, -5.0, 2.0)])
    assert (
        feed.xs == [3.0, 1.0, 2.0] and feed.cell(0, 0) == 2.0 and feed.cell(1, 0) == 1.0
    )
    assert feed.off == 0


@pytest.mark.parametrize("seed", range(5))
def test_placing_points_on_a_declared_grid_agrees_with_exports(
    qapp: Any, seed: int
) -> None:
    rnd = random.Random(seed)
    gx = rnd.sample(range(-20, 20), 6)
    gy = [round(rnd.uniform(-1, 1), 3) for _ in range(5)]
    pts = [
        (rnd.uniform(-24, 24), rnd.uniform(-1.6, 1.6), rnd.uniform(-5, 5))
        for _ in range(300)
    ]
    feed = MapFeed(xs=gx, ys=gy)
    fill(feed, pts)
    ex, ey, cells, off = _map_grid(
        [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts], gx, gy
    )
    assert feed.xs == ex and feed.ys == ey and feed.off == off
    for r, line in enumerate(cells):
        for c, value in enumerate(line):
            expected = None if math.isnan(value) else value
            assert feed.cell(c, r) == expected


def test_the_three_scales_have_their_ranges(qapp: Any) -> None:
    points = [(0.0, 0.0, -2.0), (1.0, 0.0, 0.0), (2.0, 0.0, 5.0), (3.0, 0.0, 1.0)]
    linear, log, sym = MapFeed("linear"), MapFeed("log"), MapFeed("symmetric")
    for feed in (linear, log, sym):
        fill(feed, points)
    assert linear.zRange == [-2.0, 5.0] and linear.hidden == 0
    assert log.zRange == [1.0, 5.0] and log.hidden == 2
    assert sym.zRange == [-5.0, 5.0] and sym.hidden == 0
    assert linear.norm(5.0) == 1.0 and linear.norm(-2.0) == 0.0
    assert sym.norm(0.0) == 0.5
    assert log.norm(5.0) == 1.0 and log.norm(0.0) is None and log.norm(-1.0) is None
    assert MapFeed().zRange == [] and MapFeed("log").norm(1.0) is None
    only_negative = MapFeed("log")
    fill(only_negative, [(0.0, 0.0, -1.0)])
    assert only_negative.zRange == [] and only_negative.hidden == 1
    zero = MapFeed("symmetric")
    fill(zero, [(0.0, 0.0, 0.0)])
    assert zero.zRange == [-1.0, 1.0]


def test_the_range_follows_a_cell_that_is_overwritten(qapp: Any) -> None:
    feed = MapFeed()
    fill(feed, [(0.0, 0.0, 100.0), (1.0, 0.0, 1.0)])
    assert feed.zRange == [1.0, 100.0]
    fill(feed, [(0.0, 0.0, 3.0)])
    assert feed.zRange == [1.0, 3.0]


def test_a_grid_that_is_not_declared_is_skipped_past_the_cell_cap(qapp: Any) -> None:
    feed = MapFeed()
    nx, ny = 401, 400
    assert nx * ny > MAX_CELLS
    fill(feed, [(float(i), float(i % ny), 1.0) for i in range(nx)])
    assert feed.skipped and feed.filled == 0 and feed.columns == 0
    fill(feed, [(0.0, 0.0, 1.0)])  # nothing is kept after
    assert feed.skipped and feed.filled == 0
    feed.clear()
    assert not feed.skipped
    # a declared grid is never skipped, however large
    big = MapFeed(xs=range(401), ys=range(400))
    fill(big, [(0.0, 0.0, 1.0)])
    assert not big.skipped and big.filled == 1 and big.columns == 401
    # at the cap exactly it is drawn
    edge = MapFeed()
    fill(edge, [(float(i), float(i % 400), 1.0) for i in range(400)])
    assert not edge.skipped


def test_a_two_hundred_square_map_filled_point_by_point_stays_fast(qapp: Any) -> None:
    feed = MapFeed()
    began = time.perf_counter()
    for x, y, z in serpentine(200, 200):
        feed.append([x], [y], [z])
    feed.zRange  # noqa: B018
    feed.filled_cells()
    assert time.perf_counter() - began < 3.0
    assert feed.filled == 40_000 and (feed.columns, feed.rows) == (200, 200)
    assert feed.cell(199, 199) == 2189.0
    assert feed.cell(7, 9) == 79.0


def test_changed_comes_at_most_ten_times_a_second_however_fast_points_arrive(
    qapp: Any,
) -> None:
    feed = MapFeed()
    told: list[float] = []
    feed.changed.connect(lambda: told.append(time.monotonic()))
    began = time.monotonic()
    n = 0
    while time.monotonic() - began < 0.55:
        feed.append([float(n % 50)], [float(n // 50 % 50)], [float(n)])
        n += 1
        QCoreApplication.processEvents()
    until(lambda: told, what="the first change")
    QCoreApplication.processEvents()
    assert n > 200 and 2 <= len(told) <= 7
    assert all(b - a >= 0.08 for a, b in zip(told, told[1:]))


def test_the_clock_decides_how_soon_the_next_change_may_come(qapp: Any) -> None:
    now = [100.0]
    feed = MapFeed(clock=lambda: now[0])
    told: list[int] = []
    feed.changed.connect(lambda: told.append(1))
    feed.append([0.0], [0.0], [1.0])
    feed.flush()
    assert told == [1]
    assert feed._timer.isActive() is False
    feed.append([1.0], [0.0], [1.0])  # right after: it waits the rest of the 100 ms
    assert feed._timer.isActive() and feed._timer.interval() == 100
    feed._timer.stop()
    now[0] += 5.0
    feed.append([2.0], [0.0], [1.0])
    assert feed._timer.interval() == 0


def test_hovering_reads_the_cell_under_the_mouse(qapp: Any) -> None:
    feed = MapFeed()
    feed.xName, feed.xUnit = "Vg", "V"
    feed.yName, feed.yUnit = "Vd", "V"
    feed.zName, feed.zUnit = "X", "V"
    fill(feed, [(0.0, 0.0, 0.002), (1.0, 0.0, 1.0), (0.0, 1.0, 2.0)])
    cell = feed.atFraction(0.1, 0.1)
    assert (cell["column"], cell["row"], cell["x"], cell["y"], cell["z"]) == (
        0,
        0,
        0.0,
        0.0,
        0.002,
    )
    assert (
        cell["xText"].startswith("Vg 0")
        and cell["xText"].endswith(" V")
        and cell["zText"].startswith("X 0.002")
    )
    assert feed.atFraction(0.9, 0.9)["z"] is None  # an empty cell
    assert feed.atFraction(0.9, 0.9)["zText"] == ""
    assert feed.atFraction(1.0, 1.0)["column"] == 1  # the edge is the last cell
    assert feed.atFraction(1.2, 0.5) == {} and feed.at(5, 5) == {}
    assert feed.at(0, 1)["z"] == 2.0


# --- the built plots -----------------------------------------------------------------------------


def test_a_built_map_plot_is_named_in_the_language_and_fed_by_rows(qapp: Any) -> None:
    spec = plot_spec(
        {"map": True, "x": "a", "y": "b", "z": "c", "label": {"en": "X", "it": "Ics"}}
    )
    labels = {"c": {"en": "Cee", "it": "Ci"}}
    built = BuiltPlot(spec, labels, {"a": "V", "c": "A"}, "it", qapp)  # type: ignore[arg-type]
    entry = built.entry()
    assert (entry["title"], entry["kind"], entry["series"]) == ("Ics", "map", [])
    assert entry["map"] == {"x": "a", "y": "b", "z": "c", "scale": "linear"}
    assert isinstance(entry["feed"], MapFeed) and entry["feed"].zName == "Ci"
    built.append_rows([{"a": 1, "b": 2, "c": 3.0}, {"a": 1, "b": 3, "c": "bad"}])
    assert built.map is not None and built.map.filled == 1 and built.map.dropped == 1
    built.relabel("en")
    assert built.entry()["title"] == "X" and entry["feed"].zName == "Cee"


def test_a_built_lines_plot_gives_its_series(qapp: Any) -> None:
    built = BuiltPlot(
        plot_spec({"x": "v", "y": ["a", "b"], "log_y": True}), {}, {}, "en", qapp
    )  # type: ignore[arg-type]
    entry = built.entry()
    assert entry["title"] == "a, b / v" and entry["kind"] == "lines" and entry["logY"]
    assert [s["name"] for s in entry["series"]] == ["a", "b"] and entry["map"] == {}
    assert entry["feed"] is entry["series"][0]["feed"] and isinstance(
        entry["feed"], PlotFeed
    )


# --- the run bridge --------------------------------------------------------------------------------


def ready(rs: RunSet) -> FakeControl:
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.folderName, what="the first check")
    return control


def begin(control: FakeControl, rs: RunSet) -> None:
    control.show(
        state="running",
        busy=True,
        run="r1",
        experiment=REF,
        title="x",
        started=100.0,
        folder=Path("/data/u/g/r1"),
    )
    until(lambda: rs.run.started == 100.0, what="the run to begin")


LAYOUT = {
    "columns": [
        {"name": "f", "unit": "Hz", "label": {"en": "Frequency", "it": "Frequenza"}},
        {"name": "X", "unit": "V"},
        {"name": "Y", "unit": "V"},
        {"name": "gate", "unit": "V"},
        {"name": "elapsed", "unit": "s"},
    ],
    "plots": [
        {"x": "f", "y": ["X", "Y"], "log_x": True},
        {"x": "f", "y": "X", "by": "gate"},
        {
            "map": True,
            "x": "gate",
            "y": "f",
            "z": "X",
            "scale": "symmetric",
            "label": "X map",
        },
    ],
}


def test_the_run_bridge_builds_its_plots_from_the_runs_layout(run_set: RunSet) -> None:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    control = ready(run_set)
    # A second check may still be out (slow runner): its answer would replace the layout.
    until(
        lambda: (
            not run_set.run.launching("check")
            and not run_set.run._check.check_timer.isActive()
        ),
        what="the checks done",
    )
    run_set.run.use_layout(REF, LAYOUT)
    begin(control, run_set)
    plots = run_set.run.plots
    assert [(p["kind"], p["title"]) for p in plots] == [
        ("lines", "X, Y / f"),
        ("lines", "X / f"),
        ("map", "X map"),
    ]
    assert [p["logX"] for p in plots] == [True, False, False]
    assert plots[0]["feed"].xName == "Frequency" and plots[0]["feed"].xUnit == "Hz"
    assert [s["name"] for s in plots[0]["series"]] == ["X", "Y"]
    assert plots[1]["series"] == []  # a family has no curve until a point comes
    sent = control.kwargs["on_points"]
    worker = threading.Thread(
        target=lambda: [
            sent(
                "r1",
                [{"f": 10.0 ** (i % 3), "X": i * 0.1, "Y": -i, "gate": float(i % 2)}],
            )
            for i in range(6)
        ]
    )
    worker.start()
    worker.join()
    until(lambda: plots[2]["feed"].filled == 6, what="the map cells")
    assert [s["feed"].count for s in plots[0]["series"]] == [6, 6]
    until(lambda: len(run_set.run.plots[1]["series"]) == 2, what="the family curves")
    assert [s["value"] for s in run_set.run.plots[1]["series"]] == [0.0, 1.0]
    assert (
        run_set.run.plots[0]["feed"] is plots[0]["feed"]
    )  # the same feeds after a rebuild
    assert plots[2]["feed"].zRange == [-0.5, 0.5]


def test_a_run_with_no_layout_takes_the_offers_plots_and_a_layout_of_another_experiment_is_ignored(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    control = ready(run_set)
    run_set.run.use_layout("other:mod:exp", LAYOUT)
    begin(control, run_set)
    (only,) = run_set.run.plots
    assert (only["kind"], only["title"], only["logX"]) == ("lines", "ids / vg", False)
    assert only["series"][0]["name"] == "ids" and only["map"] == {}
    assert only["feed"].xUnit == "V" and only["feed"].yUnit == "A"


def test_a_new_layout_before_the_first_point_replaces_the_plots_and_relabel_follows_the_language(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    control = ready(run_set)
    begin(control, run_set)
    assert len(run_set.run.plots) == 1
    run_set.run.use_layout(REF, LAYOUT)
    run_set.run.apply_layout()
    assert [p["kind"] for p in run_set.run.plots] == ["lines", "lines", "map"]
    seen: list[int] = []
    run_set.run.plotsChanged.connect(lambda: seen.append(1))
    run_set.context.language = "it"
    run_set.run.relabel()
    assert run_set.run.plots[0]["feed"].xName == "Frequenza"


# --- the history --------------------------------------------------------------------------------


def write_run(
    folder: Path, points: list[dict[str, Any]], columns: list[dict], plots: list
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    record = record_of(plots=tuple(plots))
    record["columns"] = columns
    state, ended = record.pop("state"), record.pop("ended")
    writer = RecordWriter(folder, record)
    writer.points(points)
    final = writer.close(state=state, ended=ended)
    table.seal(folder, final)
    return folder


def test_the_history_draws_a_saved_map_and_a_saved_family(rig: Any) -> None:
    project = rig()
    pts = [
        {
            "gate": float(i % 3),
            "f": float(i // 3),
            "X": float(i),
            "id": 1.0 * i,
            "elapsed": 0.1 * i,
        }
        for i in range(12)
    ]
    cols = [
        {"name": "gate", "unit": "V"},
        {"name": "f", "unit": "Hz", "label": "Freq"},
        {"name": "X", "unit": "V"},
        {"name": "id", "unit": "A"},
        {"name": "elapsed", "unit": "s"},
    ]
    folder = write_run(
        project.project / "m",
        pts,
        cols,
        [
            {
                "map": True,
                "x": "gate",
                "y": "f",
                "z": "X",
                "scale": "linear",
                "label": "X map",
            },
            {"x": "f", "y": "id", "by": "gate"},
            {"x": "f", "y": ["X", "id"]},
        ],
    )
    project.reload()
    assert project.open(folder) == []
    amap, family, several = project.runs.plots
    assert (amap["kind"], amap["title"]) == ("map", "X map")
    assert amap["feed"].filled == 12 and (amap["feed"].columns, amap["feed"].rows) == (
        3,
        4,
    )
    assert amap["feed"].zRange == [0.0, 11.0] and amap["feed"].yName == "Freq"
    assert [s["value"] for s in family["series"]] == [0.0, 1.0, 2.0]
    assert [s["feed"].count for s in family["series"]] == [4, 4, 4]
    assert [s["name"] for s in several["series"]] == ["X", "id"]
    assert several["feed"].count == 12 and several["logX"] is False
    project.runs.relabel()
    assert amap["feed"].yName == "Freq"


def test_the_history_still_draws_an_old_record_with_a_pair_and_a_log_y_mapping(
    rig: Any,
) -> None:
    project = rig()
    folder = project.real(
        "old", points=7, plots=(("vg", "i"), {"x": "vg", "y": "i", "log_y": True})
    )
    project.reload()
    assert project.open(folder) == []
    first, second = project.runs.plots
    assert (first["kind"], first["title"], first["logY"], first["logX"]) == (
        "lines",
        "i / vg",
        False,
        False,
    )
    assert second["logY"] is True and first["feed"].count == 7
    assert (
        first["series"][0]["feed"] is first["feed"]
        and first["series"][0]["name"] == "i"
    )
    assert first["feed"].xUnit == "V" and first["feed"].yName == "i"
    # a saved run is drawn at once, not at the next tick
    assert first["feed"].drawn == 7


def _painted_as_read(feed: MapFeed) -> bool:
    return all(feed.cell(i, j) == z for i, j, z in feed.filled_cells())


def test_painted_cells_stay_on_their_row_when_an_off_grid_point_grows_the_other_axis(
    qapp: Any,
) -> None:
    feed = MapFeed(xs=[0, 1, 2])
    fill(feed, [(0.0, 5.0, 1.0)])
    assert feed.filled_cells() == [(0, 0, 1.0)]
    fill(feed, [(100.0, 3.0, 9.0)])  # past the declared end: left out, yet a row is new
    assert feed.ys == [3.0, 5.0] and feed.off == 1
    assert feed.filled_cells() == [(0, 1, 1.0)]
    assert _painted_as_read(feed)


@pytest.mark.parametrize("seed", range(5))
def test_painted_cells_agree_with_the_cell_read_whatever_order_points_arrive_in(
    qapp: Any, seed: int
) -> None:
    rng = random.Random(seed)
    feed = MapFeed(xs=[0, 1, 2, 3])
    for _ in range(40):
        batch = [
            (
                rng.choice([-9.0, 0.0, 1.0, 2.0, 3.0, 40.0]),
                float(rng.randint(0, 9)),
                1.0,
            )
            for _ in range(rng.randint(1, 3))
        ]
        fill(feed, [(x, y, x + y) for x, y, _ in batch])
        assert _painted_as_read(feed)


def test_a_cell_is_read_back_by_cell_at_and_filled_cells_until_clear(qapp: Any) -> None:
    feed = MapFeed()
    feed.setProperty("xName", "gate")
    fill(feed, [(1.0, 2.0, 3.0), (4.0, 2.0, 5.0)])
    assert sorted(feed.filled_cells()) == [(0, 0, 3.0), (1, 0, 5.0)]
    found = feed.at(1, 0)
    assert (found["x"], found["y"], found["z"]) == (4.0, 2.0, 5.0)
    assert feed.at(0, 7) == {}
    feed.clear()
    assert feed.filled_cells() == [] and feed.columns == 0 and feed.at(0, 0) == {}
