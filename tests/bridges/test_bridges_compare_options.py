"""Compare draws the plot options set (M9.2, C3): every option but the author's colours, which give way to
each run's own."""

from __future__ import annotations

from typing import Any

from tests.bridges.test_bridges_compare import compare, opened, two  # noqa: F401
from tests.runs_support import rig  # noqa: F401  (fixture)

pytest_plugins = ("tests.bridges_support",)

OPTIONS = {
    "x": "vg",
    "y": "i",
    "y2": "ig",
    "colors": {"i": "red", "ig": "purple"},
    "lines": [{"y": 0, "label": "zero"}],
    "style": "both",
    "y_range": [0, 5e-9],
    "title": "Transfer",
}


def test_compare_keeps_run_colours(compare: Any) -> None:  # noqa: F811
    bridge, one = compare
    opened(bridge, *two(one, plots=(OPTIONS,)))
    entry = bridge.plots[0]
    left = [s for s in entry["series"] if s["legend"]]
    assert [s["colour"] for s in left] == [0, 1]
    assert all(
        not s["shades"] for s in entry["series"]
    )  # no named colour, left or right


def test_compare_draws_y2_and_refs(compare: Any) -> None:  # noqa: F811
    bridge, one = compare
    opened(bridge, *two(one, plots=(OPTIONS,)))
    entry = bridge.plots[0]
    assert entry["title"] == "Transfer" and entry["style"] == "both"
    assert [r["label"] for r in entry["refs"]] == ["zero"]
    assert entry["y2Feed"] is not None and entry["y2Feed"].count > 0
    assert entry["feed"].held and entry["feed"].yRange == [0, 5e-9]
    # each run has its curve on the right axis too, with its own colour and no legend entry
    right = [s for s in entry["series"] if not s["legend"]]
    assert [s["colour"] for s in right] == [0, 1] and not any(
        s["legend"] for s in right
    )
    assert len([s for s in entry["series"] if s["legend"]]) == 2


def test_compare_counts_the_points_outside_for_every_run(compare: Any) -> None:  # noqa: F811
    bridge, one = compare
    opened(bridge, *two(one, plots=({**OPTIONS, "y_range": [0, 3.5e-9]},)))
    feed = bridge.plots[0]["feed"]
    feed.flush()
    # 9 points a run, 1 nA a step: A has 6 above 3.5 nA, B (twice the current) has 8
    assert feed.outside == 14
