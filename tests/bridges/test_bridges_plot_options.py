"""The plot options set in the app's feeds (M9.2, C2): the right axis and its families, the range that
holds and the points outside it, the named colours in each theme."""

from __future__ import annotations

from typing import Any

from nanoapp_core import palette
from nanoapp_core.plotmodel import plot_spec

from nanoapp.plot import BuiltPlot

pytest_plugins = ("tests.bridges_support",)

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
    assert [(s["named"], s["tone"]) for s in left] == [("blue", 0), ("blue", 1)]
    assert [(s["named"], s["tone"]) for s in right] == [("green", 0), ("green", 1)]
    assert [s["colour"] for s in right] == [
        s["colour"] for s in left
    ]  # one key to hide both
    assert all(s["legend"] is False for s in right)
    assert entry["feed"].yRange != entry["y2Feed"].yRange  # each axis its own
    assert entry["y2Feed"].yTitle.startswith("ids")
    # without by=, each column is a curve of its own, and the right one is named and listed
    plain = built({"y2": "ids"}, rows, qapp).entry()["series"]
    assert [s["named"] for s in plain] == ["", "green"]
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


def test_named_colour_shade_per_theme(qapp: Any, show_window: Any) -> None:
    rows = [{"vds": 0.0, "vg": 1.0, "ids": 2.0}]
    entry = built({"colors": {"vg": "purple", "ids": "red"}}, rows, qapp).entry()
    assert [s["named"] for s in entry["series"]] == ["purple"]
    for scheme, dark in (("light", False), ("dark", True)):
        shown = show_window(
            'property color found: Theme.namedColor("purple")', scheme=scheme
        )
        assert shown.window.property("found").name() == palette.named("purple", dark)
