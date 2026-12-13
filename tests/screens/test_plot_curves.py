"""Line plots with several curves, a legend and families (M6.4 step 8b): what `AppPlot` and the run's
plot card draw from the curves a `CurvesFeed` gives, in light and dark."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import QPointF, Qt

from tools.fakes import run as run_fake
from nanoapp_core.plotmodel import MAX_CURVES

from nanoapp.plot import CurvesFeed
from tests.bridges_support import until
from tests.harness.page import open_run
from tests.harness.items import walk
from tests.screens.test_controls_frame import child_named

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

PLOT = """
property var feed: null
property var curves: []
property bool xAllowed: false
AppPlot {
    objectName: "plot"
    x: 0; y: 0; width: 800; height: 500
    feed: win.feed
    curves: win.curves
    othersText: "Others"
    logXAllowed: win.xAllowed
}
"""
NAMES = {"vds": "Vds", "vg": "Vg", "ids": "Ids", "ig": "Ig"}
UNITS = {"vds": "V", "vg": "V", "ids": "A", "ig": "A"}
SCHEMES = ("light", "dark")


def curves_of(ys: list[str], by: str | None = None, **scale: bool) -> CurvesFeed:
    x = "vds" if by else "vg"
    return CurvesFeed(
        x, ys, by, label=lambda name: NAMES.get(name, name), units=UNITS, **scale
    )


def family_rows(values: list[float], points: int = 5) -> list[dict[str, float]]:
    return [
        {"vds": 0.5 * k, "vg": v, "ids": 1e-6 * (k + 1) * (2 + v)}
        for v in values
        for k in range(points)
    ]


def show(show_window: Any, bundle: CurvesFeed, scheme: str = "light") -> Any:
    shown = show_window(PLOT, scheme=scheme, width=800, height=500)
    give(shown, bundle)
    return shown


def give(shown: Any, bundle: CurvesFeed) -> None:
    """Tell the plot the bundle's curves, as the bridge does each time one arrives."""
    for entry in bundle.series():
        entry["feed"].flush()
    shown.window.setProperty("feed", bundle.feed)
    shown.window.setProperty("curves", bundle.series())
    shown.settle()


def entries(shown: Any) -> list[Any]:
    found = [
        i for i in walk(shown.find("plot"), "legend") if i.objectName() == "legendEntry"
    ]
    return sorted(found, key=lambda i: i.mapToScene(QPointF(0, 0)).y())


def words(shown: Any) -> list[str]:
    found = [
        i for i in walk(shown.find("plot"), "labels") if i.objectName() == "legendLabel"
    ]
    found.sort(key=lambda i: i.mapToScene(QPointF(0, 0)).y())
    return [i.property("text") for i in found]


def move_pointer(shown: Any, pad: Any, across: float, down: float) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    at = pad.mapToScene(QPointF(pad.width() * across, pad.height() * down))
    QTest.mouseMove(shown.window, QPoint(0, 0))
    QTest.mouseMove(shown.window, at.toPoint())
    shown.settle()


def lines(shown: Any) -> list[Any]:
    return shown.find("plot").property("lines").toVariant()


# --- several curves ---------------------------------------------------------------------------------


@pytest.mark.parametrize("scheme", SCHEMES)
def test_two_y_columns_are_two_curves_with_a_legend(
    show_window: Any, scheme: str
) -> None:
    bundle = curves_of(["ids", "ig"])
    bundle.append_rows(
        [
            {"vg": float(i), "ids": 1e-6 * (i + 1), "ig": 1e-12 * (i + 2)}
            for i in range(10)
        ]
    )
    shown = show(show_window, bundle, scheme)
    feeds = [e["feed"] for e in bundle.series()]
    assert len(lines(shown)) == 2
    assert all(f._series is not None and f.drawn == 10 for f in feeds)
    assert feeds[0]._series.property("lineColour") != feeds[1]._series.property(
        "lineColour"
    )
    assert words(shown) == ["Ids", "Ig"]
    assert child_named(shown.find("plot"), "plotLegend").isVisible()
    assert feeds[0].yTitle.startswith("Ids, Ig")  # one axis for both
    assert shown.warnings == []


def test_the_axis_of_columns_in_different_units_carries_no_unit() -> None:
    bundle = CurvesFeed(
        "vg",
        ["ids", "vds"],
        label=lambda name: NAMES.get(name, name),
        units={"vg": "V", "ids": "A", "vds": "V"},
    )
    bundle.append_rows(
        [{"vg": float(i), "ids": 1.0 + i, "vds": 2.0 + i} for i in range(4)]
    )
    assert bundle.feed.yTitle == "Ids, Vds"
    assert bundle.feed.xTitle == "Vg (V)"
    bundle.relabel(lambda name: name.upper())  # the language changes
    assert bundle.feed.yTitle == "IDS, VDS"


def test_one_curve_has_no_legend(show_window: Any) -> None:
    bundle = curves_of(["ids"])
    bundle.append_rows([{"vg": float(i), "ids": 1e-6 * (i + 1)} for i in range(5)])
    shown = show(show_window, bundle)
    assert len(lines(shown)) == 1
    assert not child_named(shown.find("plot"), "plotLegend").isVisible()
    assert shown.warnings == []


def test_a_plot_given_only_a_feed_is_one_curve_as_before(show_window: Any) -> None:
    bundle = curves_of(["ids"])
    bundle.append_rows([{"vg": float(i), "ids": 1e-6 * (i + 1)} for i in range(5)])
    shown = show_window(PLOT, width=800, height=500)
    bundle.feed.flush()
    shown.window.setProperty("feed", bundle.feed)
    shown.settle()
    assert len(lines(shown)) == 1 and bundle.feed.drawn == 5
    assert shown.find("plot").property("count") == 5
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_family_is_a_curve_for_each_value_in_arrival_order(
    show_window: Any, scheme: str
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([1.0, 0.5, -2.0]))
    shown = show(show_window, bundle, scheme)
    assert [e["label"] for e in bundle.series()] == ["Vg 1 V", "Vg 0.5 V", "Vg -2 V"]
    assert words(shown) == ["Vg 1 V", "Vg 0.5 V", "Vg -2 V"]
    assert len(lines(shown)) == 3
    colours = {e["feed"]._series.property("lineColour").name() for e in bundle.series()}
    assert len(colours) == 3
    assert shown.find("plot").property("count") == 15
    assert shown.warnings == []


def test_past_24_curves_the_rest_fold_into_others_in_a_neutral_colour(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([float(v) for v in range(MAX_CURVES + 2)], points=3))
    shown = show(show_window, bundle)
    found = bundle.series()
    assert len(found) == MAX_CURVES + 1 and found[-1]["others"]
    assert len(lines(shown)) == MAX_CURVES + 1
    texts = words(shown)
    assert len(texts) == MAX_CURVES + 1 and texts[-1] == "Others"
    assert texts[0] == "Vg 0 V" and texts[MAX_CURVES - 1] == f"Vg {MAX_CURVES - 1} V"
    neutral = found[-1]["feed"]._series.property("lineColour").name()
    assert neutral not in {
        e["feed"]._series.property("lineColour").name() for e in found[:-1]
    }
    assert shown.warnings == []


def test_the_colours_differ_in_light_and_dark_and_stay_apart(show_window: Any) -> None:
    from PySide6.QtGui import QColor

    seen = {}
    for scheme in SCHEMES:
        bundle = curves_of(["ids"], by="vg")
        bundle.append_rows(family_rows([float(v) for v in range(8)], points=3))
        shown = show(show_window, bundle, scheme)
        seen[scheme] = [
            e["feed"]._series.property("lineColour").name() for e in bundle.series()
        ]
        assert len(set(seen[scheme])) == 8, scheme
        shown.window.close()
    assert seen["light"] != seen["dark"]
    assert all(QColor(name).isValid() for name in seen["light"] + seen["dark"])


# --- the legend hides and shows curves --------------------------------------------------------------


def hidden(bundle: CurvesFeed) -> list[bool]:
    return [not e["feed"]._series.isVisible() for e in bundle.series()]


def test_a_click_on_a_legend_entry_hides_the_curve_and_another_shows_it(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([0.0, 1.0, 2.0]))
    shown = show(show_window, bundle)
    assert hidden(bundle) == [False, False, False]
    shown.click(entries(shown)[1])
    assert hidden(bundle) == [False, True, False]
    shown.click(entries(shown)[1])
    assert hidden(bundle) == [False, False, False]
    shown.click(entries(shown)[0])
    shown.click(entries(shown)[2])
    assert hidden(bundle) == [True, False, True]
    assert bundle.feed.count == 5  # only the drawing changes
    assert shown.warnings == []


def test_space_and_enter_on_a_legend_entry_toggle_its_curve(show_window: Any) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([0.0, 1.0, 2.0]))
    shown = show(show_window, bundle)
    shown.tab(2)  # the plot, then its legend
    assert shown.focus_name() == "plotLegend"
    shown.key(Qt.Key.Key_Space)
    assert hidden(bundle) == [True, False, False]
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Return)
    assert hidden(bundle) == [True, True, False]
    shown.key(Qt.Key.Key_Space)
    shown.key(Qt.Key.Key_Up)
    shown.key(Qt.Key.Key_Enter)
    assert hidden(bundle) == [False, False, False]
    shown.key(Qt.Key.Key_End)
    shown.key(Qt.Key.Key_Space)
    assert hidden(bundle) == [False, False, True]
    assert shown.ring_visible(child_named(shown.find("plot"), "plotLegend"))
    assert shown.warnings == []


def test_a_hidden_curve_gives_no_reading_but_the_others_do(show_window: Any) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([0.0, 1.0]))
    shown = show(show_window, bundle)
    plot = shown.find("plot")
    shown.tab()
    shown.key(Qt.Key.Key_Home)  # the first curve's first point
    assert child_named(plot, "readingLabel").isVisible()
    assert child_named(plot, "readingCurve").property("text") == "Vg 0 V"
    shown.click(entries(shown)[0])  # hide it: the reading was on it
    assert not child_named(plot, "readingLabel").isVisible()
    plot.forceActiveFocus()
    shown.key(Qt.Key.Key_Home)
    assert child_named(plot, "readingCurve").property("text") == "Vg 1 V"
    assert shown.warnings == []


def test_up_and_down_move_the_reading_to_another_curve_at_the_same_x(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([0.0, 1.0, 2.0]))
    shown = show(show_window, bundle)
    plot = shown.find("plot")
    shown.tab()
    shown.key(Qt.Key.Key_Home)
    x = child_named(plot, "readingX").property("text")
    shown.key(Qt.Key.Key_Down)
    assert child_named(plot, "readingCurve").property("text") == "Vg 1 V"
    assert child_named(plot, "readingX").property("text") == x
    shown.key(Qt.Key.Key_Up)
    shown.key(Qt.Key.Key_Up)  # round the other way
    assert child_named(plot, "readingCurve").property("text") == "Vg 2 V"
    assert shown.warnings == []


def test_the_pointer_reads_the_nearest_point_of_the_nearest_curve(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(
        family_rows([0.0, 4.0])
    )  # Ids at the last point: 2 µA * 5, 6 µA * 5
    shown = show(show_window, bundle)
    plot = shown.find("plot")
    pad = child_named(plot, "plotPad")
    label = child_named(plot, "readingLabel")
    move_pointer(shown, pad, 0.9, 0.08)  # up by the top curve
    shown.wait_until(label.isVisible, "the reading under the pointer")
    assert child_named(plot, "readingCurve").property("text") == "Vg 4 V"
    move_pointer(shown, pad, 0.9, 0.9)  # down by the bottom one
    shown.wait_until(
        lambda: child_named(plot, "readingCurve").property("text") == "Vg 0 V",
        "the reading on the other curve",
    )
    assert shown.warnings == []


# --- the axes ---------------------------------------------------------------------------------------


def test_a_log_x_axis_is_drawn_in_decades_and_shift_l_turns_it_off(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids", "ig"], log_x=True)
    bundle.append_rows(
        [
            {"vg": 10.0 ** (i / 2), "ids": 1e-6 * (i + 1), "ig": 1e-9 * (i + 1)}
            for i in range(9)
        ]
    )
    shown = show(show_window, bundle)
    shown.window.setProperty("xAllowed", True)
    feeds = [e["feed"] for e in bundle.series()]
    assert all(f.logX for f in feeds)
    assert [t["label"] for t in feeds[0].xTicks] == ["1", "10", "100", "1k", "10k"]
    shown.tab()
    shown.key(Qt.Key.Key_L, Qt.KeyboardModifier.ShiftModifier)
    assert [f.logX for f in feeds] == [False, False]  # every curve follows
    assert feeds[0].xRange[0] == 0.0
    shown.key(Qt.Key.Key_L, Qt.KeyboardModifier.ShiftModifier)
    assert [f.logX for f in feeds] == [True, True]
    assert shown.warnings == []


def test_shift_l_does_nothing_when_the_plot_does_not_allow_a_log_x(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids", "ig"])
    bundle.append_rows(
        [{"vg": float(i), "ids": 1.0 + i, "ig": 2.0 + i} for i in range(4)]
    )
    shown = show(show_window, bundle)
    shown.tab()
    shown.key(Qt.Key.Key_L, Qt.KeyboardModifier.ShiftModifier)
    assert not bundle.feed.logX
    assert shown.warnings == []


def test_l_turns_every_curve_log_and_a_curve_that_arrives_after_follows(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([1.0, 2.0]))
    shown = show(show_window, bundle)
    shown.tab()
    shown.key(Qt.Key.Key_L)
    assert [e["feed"].logY for e in bundle.series()] == [True, True]
    bundle.append_rows(family_rows([3.0]))
    assert [e["feed"].logY for e in bundle.series()] == [True, True, True]
    shown.key(Qt.Key.Key_L)
    assert [e["feed"].logY for e in bundle.series()] == [False, False, False]
    assert shown.warnings == []


# --- a curve that arrives ---------------------------------------------------------------------------


def test_a_curve_that_arrives_keeps_the_other_lines_the_hiding_and_the_reading(
    show_window: Any,
) -> None:
    bundle = curves_of(["ids"], by="vg")
    bundle.append_rows(family_rows([0.0, 1.0]))
    shown = show(show_window, bundle)
    plot = shown.find("plot")
    first, second = (e["feed"] for e in bundle.series())
    kept = first._series, second._series
    shown.click(entries(shown)[1])  # hide the second
    shown.tab()
    shown.key(Qt.Key.Key_Home)
    pinned = child_named(plot, "readingX").property("text")
    bundle.append_rows(family_rows([2.0]))  # a third curve
    give(shown, bundle)
    assert len(lines(shown)) == 3
    assert (first._series, second._series) == kept  # the same lines, not made again
    assert hidden(bundle) == [False, True, False]
    assert child_named(plot, "readingLabel").isVisible()
    assert child_named(plot, "readingX").property("text") == pinned
    assert words(shown) == ["Vg 0 V", "Vg 1 V", "Vg 2 V"]
    assert shown.warnings == []


def test_a_new_plot_gives_each_curve_back_to_its_own_feed(show_window: Any) -> None:
    bundle, other = curves_of(["ids", "ig"]), curves_of(["ids"], by="vg")
    bundle.append_rows(
        [{"vg": float(i), "ids": 1.0 + i, "ig": 2.0 + i} for i in range(4)]
    )
    other.append_rows(family_rows([0.0]))
    shown = show(show_window, bundle)
    old = [e["feed"] for e in bundle.series()]
    give(shown, other)
    assert len(lines(shown)) == 1
    assert all(
        f._series is None for f in old
    )  # no longer drawn into the lines of another
    give(shown, bundle)
    assert all(f._series is not None for f in old) and len(lines(shown)) == 2
    assert shown.warnings == []


# --- the run's plot card ----------------------------------------------------------------------------


def legend_words(page: Any) -> list[str]:
    plot = page.screen.one("runPlot").item()
    if not child_named(plot, "plotLegend").isVisible():
        return []
    found = [i for i in walk(plot, "labels") if i.objectName() == "legendLabel"]
    found.sort(key=lambda i: i.mapToScene(QPointF(0, 0)).y())
    return [i.property("text") for i in found]


def test_the_card_titles_the_plots_from_their_names_and_draws_the_curves(
    experiments_screen: Any,
) -> None:
    page = open_run(experiments_screen, "curves")
    screen = page.screen
    entries_ = screen.one("plotChooser").property("model").toVariant()
    assert [e["text"] for e in entries_] == ["Ids, Ig against Vg", "Ids against Vg"]
    assert screen.one("runPlot").property("accessibleTitle") == "Ids, Ig against Vg"
    assert legend_words(page) == ["Ids", "Ig"]
    assert screen.one("logSwitch").property("label") == "Logarithmic scale"
    assert screen.items("logXSwitch") == []  # the plot's x axis is not declared log
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second plot")
    screen.shown.settle()
    assert legend_words(page) == []  # one curve: no legend
    assert screen.shown.warnings == []


def arrive(page: Any, upto: int) -> None:
    control = page.screen.seams.controls[-1]
    rows = list(run_fake.output_curve(upto))[len(control.scene.points) :]
    control.scene = replace(
        control.scene, points=tuple(control.scene.points) + tuple(rows)
    )
    control.on_points(run_fake.RUN, rows)


def test_a_family_in_the_card_grows_a_curve_at_a_time_and_the_plot_shown_stays(
    experiments_screen: Any,
) -> None:
    page = open_run(experiments_screen, "family")
    screen = page.screen
    assert legend_words(page) == ["Vg -10 V", "Vg -5 V", "Vg 0 V", "Vg 5 V"]
    assert screen.one("runPlot").property("accessibleTitle") == "Ids against Vds"
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second plot")
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 0, what="the first plot")
    plot = screen.one("runPlot").item()
    feeds = [e["feed"] for e in page.run.plots[0]["series"]]
    kept = [f._series for f in feeds]
    screen.shown.click(entries_in(plot)[0])
    assert not feeds[0]._series.isVisible()
    arrive(page, run_fake.OUTPUT_TOTAL)  # the fifth gate value
    until(lambda: len(page.run.plots[0]["series"]) == 5, what="the fifth curve")
    until(lambda: len(legend_words(page)) == 5, what="its legend entry")
    assert legend_words(page)[-1] == "Vg 10 V"
    assert page.run.plot == 0
    assert screen.one("runPlotCard").property("currentPlot") == 0
    assert [f._series for f in feeds] == kept  # the lines drawn are the same
    assert not feeds[0]._series.isVisible()  # and the hiding stays
    assert screen.shown.warnings == []


def entries_in(plot: Any) -> list[Any]:
    found = [i for i in walk(plot, "legend") if i.objectName() == "legendEntry"]
    return sorted(found, key=lambda i: i.mapToScene(QPointF(0, 0)).y())
