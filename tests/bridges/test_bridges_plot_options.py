"""The plot options set in the app's feeds (M9.2, C2): the right axis and its families, the range that
holds and the points outside it, the named colours in each theme."""

from __future__ import annotations

from typing import Any

from nanoapp_core import palette
from nanoapp_core.plotmodel import plot_spec

from nanoapp.plot import BuiltPlot
from tests.bridges.test_plot_feeds import write_run

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

UNITS = {"vg": "V", "ids": "A", "vds": "V"}


def built(plot: dict[str, Any], rows: list[dict[str, Any]], owner: Any) -> BuiltPlot:
    spec = plot_spec({"x": "vds", "y": "vg", **plot})
    assert spec is not None
    found = BuiltPlot(spec, {}, UNITS, "en", owner)
    found.append_rows(rows)
    found.flush()
    return found


def test_y2_feed_and_families(qapp: Any) -> None:
    rows = [
        {"vds": 0.1 * k, "vg": float(r), "ids": 1e-6 * r * (k + 1), "rep": r}
        for r in (1, 2)
        for k in range(4)
    ]
    entry = built({"y2": "ids", "by": "rep"}, rows, qapp).entry()
    series = entry["series"]
    left, right = series[:2], series[2:]
    assert len(series) == 4 and entry["y2Feed"] is right[0]["feed"]
    # one family per value on each axis: the left in blue, the right in green, a shade each
    assert [s["shades"] for s in left] == [
        list(palette.tinted("blue", t)) for t in (0, 1)
    ]
    assert [s["shades"] for s in right] == [
        list(palette.tinted("green", t)) for t in (0, 1)
    ]
    assert [s["colour"] for s in right] == [
        s["colour"] for s in left
    ]  # one key to hide both
    assert all(s["legend"] is False for s in right)
    assert entry["feed"].yRange != entry["y2Feed"].yRange  # each axis its own
    assert entry["y2Feed"].yTitle.startswith("ids")
    # without by=, each column is a curve of its own, and the right one is named and listed
    plain = built({"y2": "ids"}, rows, qapp).entry()["series"]
    assert [s["shades"] for s in plain] == [None, list(palette.NAMED["green"])]
    assert plain[0]["colour"] != plain[1]["colour"] and plain[1]["legend"]


def test_range_holds_and_counts_outside(qapp: Any) -> None:
    rows = [{"vds": float(k), "vg": k / 3} for k in range(13)]
    plot = {"x_range": [0, 10], "y_range": [0, 2]}
    entry = built(plot, rows, qapp).entry()
    feed = entry["feed"]
    assert (feed.xRange, feed.yRange, feed.held) == ([0, 10], [0, 2], True)
    assert feed.outside == 6  # x 7 to 12 (y is 2 at x = 6)
    feed.fit = True
    feed.flush()
    assert feed.xRange == [0, 12] and feed.outside == 0 and not feed.held
    feed.fit = False
    feed.flush()
    assert feed.xRange == [0, 10] and feed.outside == 6
    # a plot with no range has nothing to hold
    assert not built({}, rows, qapp).entry()["feed"].held


def test_a_named_column_is_sent_as_its_two_shades(qapp: Any) -> None:
    rows = [{"vds": 0.0, "vg": 1.0, "ids": 2.0}]
    entry = built({"colors": {"vg": "purple", "ids": "red"}}, rows, qapp).entry()
    assert [s["shades"] for s in entry["series"]] == [list(palette.NAMED["purple"])]
    by = built({"by": "ids"}, rows, qapp).entry()["series"]
    assert [s["shades"] for s in by] == [
        None
    ]  # a family with no named colour keeps its hues


def test_a_saved_run_loads_the_right_axis_columns(rig: Any) -> None:
    project = rig()
    points = [{"vds": float(k), "vg": 1.0 * k, "ids": 5.0} for k in range(4)]
    cols = [{"name": n, "unit": "V"} for n in ("vds", "vg", "ids")]
    folder = write_run(
        project.project / "m", points, cols, [{"x": "vds", "y": "vg", "y2": "ids"}]
    )
    project.reload()
    assert project.open(folder) == []
    (plot,) = project.runs.plots
    assert plot["y2Feed"].count == 4 and plot["feed"].count == 4


def test_the_log_switch_ignores_a_held_range_it_cannot_draw(qapp: Any) -> None:
    rows = [{"vds": k + 1.0, "vg": k + 1.0, "ids": k + 1.0} for k in range(6)]
    plot = {"y_range": [-2, 2], "x_range": [0, 5], "y2": "ids", "y2_range": [0, 9]}
    entry = built(plot, rows, qapp).entry()
    feed, right = entry["feed"], entry["y2Feed"]
    feed.logY = feed.logX = right.logY = right.logX = (
        True  # QML binds the right to the left
    )
    feed.flush()
    right.flush()
    assert feed.yRange == [0, 1] and feed.xRange == [0, 1]  # decades of the data
    assert right.yRange == [0, 1] and not feed.held


def test_the_right_axis_shares_the_left_axis_x_extent(qapp: Any) -> None:
    rows = [
        {"vds": float(k), "vg": 1.0 * k, "ids": None if k < 3 else 1.0 * k}
        for k in range(10)
    ]
    entry = built({"y2": "ids"}, rows, qapp).entry()
    assert entry["feed"].xRange == entry["y2Feed"].xRange == [0, 10]


def test_outside_counts_rows_not_curve_points(qapp: Any) -> None:
    rows = [{"vds": float(k), "vg": 1.0, "ids": 1.0} for k in range(13)]
    plot = {"y": ["vg", "ids"], "x_range": [0, 10]}
    assert built(plot, rows, qapp).entry()["feed"].outside == 2  # 11 and 12, once each
    both = built({**plot, "y": "vg", "y2": "ids"}, rows, qapp).entry()
    assert both["feed"].outside == both["y2Feed"].outside == 2


def test_the_left_axis_sparse_does_not_hide_the_right_axis_points(qapp: Any) -> None:
    """Both sides take the union of the two x extents: neither loses points to the other."""
    rows = [{"vds": float(k), "vg": 1.0 * k, "ids": 1.0 * k} for k in range(10)]
    for blanks in ({0, 1, 2}, {0, 9}):
        sparse = [
            {**r, "vg": None if int(r["vds"]) in blanks else r["vg"]} for r in rows
        ]
        entry = built({"y2": "ids"}, sparse, qapp).entry()
        left, right = entry["feed"], entry["y2Feed"]
        assert left.xRange == right.xRange == [0, 10]
        assert right.drawn == right.count == 10


def test_a_turn_point_is_outside_once(qapp: Any) -> None:
    rows = [{"vds": float(x), "vg": 1.0} for x in (0, 1, 2, 3, 4, 5, 4, 3, 2, 1, 0)]
    plot = built({"x_range": [0, 4.5], "directions": True}, rows, qapp)
    assert plot.entry()["feed"].outside == 1


def test_outside_counts_the_rows_where_any_column_is_outside(qapp: Any) -> None:
    rows = [
        {"vds": float(k), "vg": 5.0 if k < 3 else 0.5, "ids": 5.0 if k >= 5 else 0.5}
        for k in range(10)
    ]
    entry = built({"y": ["vg", "ids"], "y_range": [0, 1]}, rows, qapp).entry()
    assert entry["feed"].outside == 8  # rows 0-2 and 5-9: each row once
    both = built(
        {"y": "vg", "y2": "ids", "y_range": [0, 1], "y2_range": [0, 1]}, rows, qapp
    )
    assert both.entry()["feed"].outside == 8  # the right side adds its rows
    family = [
        {"vds": float(k), "vg": 5.0 if k % 3 == 0 else 0.5, "rep": k % 2}
        for k in range(10)
    ]
    plot = built({"by": "rep", "y_range": [0, 1]}, family, qapp)
    assert (
        plot.entry()["feed"].outside == 4
    )  # rows 0, 3, 6, 9: values of both curves add
