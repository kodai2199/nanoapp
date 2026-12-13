"""Plots drawn there and back (M8 step 7b, R2): forward parts solid, backward ones dashed, later cycles lighter,
as the points arrive in a run and from a stored one; each axis keeps its own unit prefix."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from nanoapp_core import palette
from PySide6.QtCore import QPointF
from nanoapp_core.plotmodel import LineSpec, plot_spec

from nanoapp.plot import BuiltPlot, CurvesFeed

from tests.harness.compare import BACK, compare_run
from tests.harness.items import walk
from tests.runs_support import Rig, rig  # noqa: F401  (a fixture)
from tests.screens.test_plot_curves import PLOT, give

pytestmark = pytest.mark.usefixtures("qapp")
pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)
NAMES = {"vg": "Vg", "ids": "Ids", "ig": "Ig"}
UNITS = {"vg": "V", "ids": "A", "ig": "A"}


def feed_of(**more: Any) -> CurvesFeed:
    return CurvesFeed(
        "vg",
        ["ids"],
        label=lambda name: NAMES.get(name, name),
        units=UNITS,
        directions=True,
        **more,
    )


def rows(gate: list[float], first: int = 0) -> list[dict[str, float]]:
    return [
        {"vg": v, "ids": 1e-9 * (first + k + 1), "ig": 1e-12 * (k + 1)}
        for k, v in enumerate(gate)
    ]


def parts(bundle: CurvesFeed) -> list[tuple[bool, int, bool, int]]:
    """(dashed, cycle, legend, points) of each part."""
    return [
        (s["dashed"], s["cycle"], s["legend"], s["feed"].count) for s in bundle.series()
    ]


def test_a_there_and_back_curve_is_cut_where_x_turns_round() -> None:
    bundle = feed_of()
    bundle.append_rows(rows(BACK))
    # each part after the first starts at the turn point of the one before: the line stays whole
    assert parts(bundle) == [
        (False, 1, True, 3),
        (True, 1, False, 3),
        (False, 2, False, 3),
        (True, 2, False, 3),
    ]
    assert {s["colour"] for s in bundle.series()} == {0}
    assert [s["feed"].reading(0)["xText"] for s in bundle.series()][1].endswith(
        "2.000 V"
    )


def test_points_one_at_a_time_give_the_same_parts_as_one_batch() -> None:
    whole, single = feed_of(), feed_of()
    whole.append_rows(rows(BACK))
    for row in rows(BACK):
        single.append_rows([row])
    assert parts(single) == parts(whole)
    odd = feed_of()
    for chunk in (BACK[:2], BACK[2:3], BACK[3:7], BACK[7:]):
        odd.append_rows(rows(chunk))
    assert parts(odd) == parts(whole)


def test_a_sweep_that_starts_backward_begins_dashed() -> None:
    bundle = feed_of()
    bundle.append_rows(rows([2.0, 1.0, 0.0, 1.0, 2.0]))
    assert parts(bundle) == [(True, 1, True, 3), (False, 1, False, 3)]


def test_a_repeated_x_and_a_tiny_step_make_no_part() -> None:
    bundle = feed_of()
    bundle.append_rows(rows([0.0, 1.0, 1.0, 2.0, 2.0 - 1e-12, 3.0]))
    assert parts(bundle) == [(False, 1, True, 6)]


def test_a_part_that_appears_is_told_once() -> None:
    bundle = feed_of()
    told: list[int] = []
    bundle.seriesChanged.connect(lambda: told.append(len(bundle.series())))
    bundle.append_rows(rows(BACK[:3]))
    assert told == []
    bundle.append_rows(rows(BACK[3:4]))
    assert told == [2]
    bundle.append_rows(rows(BACK[4:5]))  # still going back
    assert told == [2]


def test_without_directions_nothing_is_cut() -> None:
    bundle = CurvesFeed("vg", ["ids"], units=UNITS)
    bundle.append_rows(rows(BACK))
    assert parts(bundle) == [(False, 1, True, 9)]


def test_a_family_curve_is_cut_on_its_own() -> None:
    bundle = CurvesFeed("vg", ["ids"], by="vds", units=UNITS, directions=True)
    out = []
    for vds in (0.1, 0.5):
        out += [{**row, "vds": vds} for row in rows(BACK[:5])]
    bundle.append_rows(out)
    series = bundle.series()
    # the curves come first, in the order they appeared; the parts that were cut after them
    assert [(s["colour"], s["dashed"], s["legend"]) for s in series] == [
        (0, False, True),
        (1, False, True),
        (0, True, False),
        (1, True, False),
    ]
    assert [s["label"] for s in series if s["legend"]] == ["vds 0.1", "vds 0.5"]


def test_the_axes_are_the_whole_curves_not_a_part() -> None:
    bundle = feed_of()
    bundle.append_rows(rows(BACK))
    xs = {tuple(s["feed"].xRange) for s in bundle.series()}
    ys = {tuple(s["feed"].yRange) for s in bundle.series()}
    assert len(xs) == 1 and len(ys) == 1
    assert bundle.feed.xTitle == "Vg (V)"


# --- drawn ------------------------------------------------------------------------------------------


def test_the_plot_draws_backward_parts_dashed_and_later_cycles_lighter(
    show_window: Any,
) -> None:
    bundle = feed_of()
    bundle.append_rows(rows(BACK))
    shown = show_window(PLOT, width=800, height=500)
    give(shown, bundle)
    feeds = [s["feed"] for s in bundle.series()]
    drawn = [f._series for f in feeds]
    assert all(s is not None for s in drawn)
    assert [s.property("dashed") for s in drawn] == [False, True, False, True]
    colours = [s.property("lineColour").name() for s in drawn]
    assert colours[0] == colours[1]  # the same cycle, the same shade
    assert colours[2] == colours[3] != colours[0]
    base = palette.CURVE_HUES[False][0]
    want = palette.cycle_colour(base, 2)
    assert all(abs(a - b) <= 2 for a, b in zip(rgb(colours[2]), rgb(want)))
    assert shown.warnings == []


def rgb(text: str) -> list[int]:
    return [int(text[i : i + 2], 16) for i in (1, 3, 5)]


def test_the_points_of_a_run_appear_part_by_part_while_it_goes(
    show_window: Any,
) -> None:
    bundle = feed_of()
    shown = show_window(PLOT, width=800, height=500)
    seen = []
    for chunk in (BACK[:3], BACK[3:5], BACK[5:7], BACK[7:]):
        bundle.append_rows(rows(chunk))
        give(shown, bundle)
        seen.append([f["feed"]._series.property("dashed") for f in bundle.series()])
    assert seen == [
        [False],
        [False, True],
        [False, True, False],
        [False, True, False, True],
    ]


def test_hiding_a_curve_hides_all_its_parts(show_window: Any) -> None:
    bundle = CurvesFeed("vg", ["ids"], by="vds", units=UNITS, directions=True)
    out = []
    for vds in (0.1, 0.5):
        out += [{**row, "vds": vds} for row in rows(BACK[:5])]
    bundle.append_rows(out)
    shown = show_window(PLOT, width=800, height=500)
    give(shown, bundle)
    entries = [
        i for i in walk(shown.find("plot"), "legend") if i.objectName() == "legendEntry"
    ]
    assert len(entries) == 2  # a curve, not a part, has its entry
    entries.sort(key=lambda i: i.mapToScene(QPointF(0, 0)).y())
    shown.click(entries[0])
    shown.settle()
    assert [
        (s["colour"], s["feed"]._series.property("visible")) for s in bundle.series()
    ] == [(0, False), (1, True), (0, False), (1, True)]


# --- a stored run, and the prefix of each axis ---------------------------------------------------------


def test_a_stored_run_is_drawn_there_and_back(rig: Callable[..., Rig]) -> None:  # noqa: F811
    one = rig()
    folder = compare_run(one.project / "a", "A")
    assert one.open(folder) == []
    first, second = one.runs.plots
    assert [(s["dashed"], s["cycle"], s["legend"]) for s in first["series"]] == [
        (False, 1, True),
        (True, 1, False),
        (False, 2, False),
        (True, 2, False),
    ]
    assert first["directions"] is True and second["directions"] is False
    assert [s["dashed"] for s in second["series"]] == [False]


def test_each_axis_and_each_plot_keeps_its_own_prefix(rig: Callable[..., Rig]) -> None:  # noqa: F811
    one = rig()
    folder = compare_run(
        one.project / "a", "A", vg=[0.0, 0.002, 0.004, 0.002, 0.0], scale=1.0
    )
    assert one.open(folder) == []
    first, second = one.runs.plots
    # x in a few mV, the current in nA, the leakage in pA: three prefixes, one each
    assert first["feed"].xTitle.endswith("(mV)")
    assert first["feed"].yTitle.endswith("(nA)")
    assert second["feed"].yTitle.endswith("(pA)")


def test_a_declared_plot_carries_its_directions_to_the_figure(qapp: Any) -> None:
    declared = {"x": "vg", "y": "ids", "directions": True}
    spec = plot_spec(declared)
    assert spec == LineSpec("vg", ["ids"], None, False, False, True)
    assert plot_spec(["vg", "ids"]) == LineSpec(
        "vg", ["ids"], None, False, False, False
    )
    assert plot_spec({"x": "vg", "y": ["ids", "ig"], "directions": True}).directions
    from PySide6.QtCore import QObject

    owner = QObject()
    built = BuiltPlot(spec, {}, UNITS, "en", owner)
    built.append_rows(rows(BACK))  # what a run's rows do, live
    assert built.entry()["directions"] is True
    assert sum(1 for s in built.entry()["series"] if s["dashed"]) == 2
