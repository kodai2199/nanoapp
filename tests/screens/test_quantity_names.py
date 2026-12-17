"""A quantity's name on a plot or map (spec Q4, Q5): V_g reads V with a g below, and no "_" shows."""

from __future__ import annotations

from typing import Any

from PySide6.QtQml import QQmlEngine, QQmlExpression

from nanoapp.mapfeed import MapFeed
from nanoapp.plot import CurvesFeed
from tests.harness.items import walk
from tests.screens.test_app_map import MAP
from tests.screens.test_controls_frame import child_named
from tests.screens.test_plot_curves import PLOT, UNITS, family_rows, give

NAMES = {"vds": "V_ds", "vg": "V_g", "ids": "i_ds", "ig": "i_g"}


def rich(item: Any) -> bool:
    """Whether the Text draws its text as rich text (its `<sub>` is a subscript, not letters)."""
    context = QQmlEngine.contextForObject(item)
    found = QQmlExpression(context, item, "textFormat").evaluate()
    return found == (1, False)  # Text.RichText


def texts(root: Any) -> list[Any]:
    """Every item under `root` that has a text of its own."""
    return [i for i in walk(root, "texts") if i.property("text") not in (None, "")]


def test_a_plot_draws_its_axis_titles_and_family_legend_with_subscripts(
    show_window: Any,
) -> None:
    feed = CurvesFeed(
        "vds", ["ids"], "vg", label=lambda name: NAMES.get(name, name), units=UNITS
    )
    feed.append_rows(family_rows([1.0, 0.5, -2.0]))
    shown = show_window(PLOT, width=800, height=500)
    give(shown, feed)
    plot = shown.find("plot")
    xtitle, ytitle = child_named(plot, "xTitle"), child_named(plot, "yTitle")
    assert xtitle.property("text") == "V<sub>ds</sub> (V)"
    assert ytitle.property("text").startswith("i<sub>ds</sub>")
    labels = [i for i in walk(plot, "legend") if i.objectName() == "legendLabel"]
    assert sorted(i.property("text") for i in labels) == [
        "V<sub>g</sub> -2 V",
        "V<sub>g</sub> 0.5 V",
        "V<sub>g</sub> 1 V",
    ]
    for item in (xtitle, ytitle, *labels):
        assert rich(item)
    shown.settle()
    assert not [i for i in texts(plot) if "_" in i.property("text")]
    assert shown.warnings == []


def test_a_map_draws_its_axis_titles_and_colour_bar_title_with_subscripts(
    show_window: Any,
) -> None:
    feed = MapFeed("linear", [0.0, 0.5, 1.0], [0.0, 0.2])
    feed.xName, feed.xUnit = "V_g", "V"
    feed.yName, feed.yUnit = "V_ds", "V"
    feed.zName, feed.zUnit = "i_ds", "A"
    feed.append([0.0, 0.5, 1.0], [0.0, 0.0, 0.0], [1.0, 2.0, 3.0])
    shown = show_window(MAP, width=760, height=440)
    shown.window.setProperty("feed", feed)
    feed.flush()
    shown.settle()
    shown.wait_until(
        lambda: (
            "i<sub>ds</sub>"
            in child_named(shown.find("map"), "zTitle").property("text")
        ),
        "the colour bar's title",
    )
    map_ = shown.find("map")
    assert child_named(map_, "xTitle").property("text") == "V<sub>g</sub> (V)"
    assert child_named(map_, "yTitle").property("text") == "V<sub>ds</sub> (mV)"
    for name in ("xTitle", "yTitle", "zTitle"):
        assert rich(child_named(map_, name))
    assert not [i for i in texts(map_) if "_" in i.property("text")]


LABELS = """
AppLabel { objectName: "sub"; quantity: "Drain voltage V_ds <b>" }
AppLabel { objectName: "plain"; quantity: "Gate <b>bold</b>" }
AppSegmented { objectName: "seg"; label: "Plot"; quantities: true
    model: [{ value: 0, text: "i_ds against V_g" }, { value: 1, text: "Plain" }] }
AppCard { objectName: "card"; title: "i_g against V_g"; quantities: true; width: 400; height: 100 }
AppLegend { objectName: "runs"; entries: [
    { label: "V_g 1 V", colour: 0 },
    { label: "chip_01", colour: 1, quantity: false },
    { label: "a very long name_ending that has to be elided somewhere because the legend is narrow", colour: 2, quantity: false }
]; maximumWidth: 120 }
"""


def test_a_label_draws_a_subscript_and_never_shows_an_underscore(
    show_window: Any,
) -> None:
    shown = show_window(LABELS, width=600, height=500)
    sub, plain = shown.find("sub"), shown.find("plain")
    assert sub.property("text") == "Drain voltage V<sub>ds</sub> &lt;b&gt;" and rich(
        sub
    )
    # no subscript: plain text, markup in it written as it is
    assert plain.property("text") == "Gate <b>bold</b>" and not rich(plain)
    segments = [
        i
        for i in walk(shown.find("seg"), "seg")
        if i.property("text") in ("i<sub>ds</sub> against V<sub>g</sub>", "Plain")
    ]
    assert len(segments) == 2 and sum(rich(i) for i in segments) == 1
    card = [
        i
        for i in walk(shown.find("card"), "card")
        if i.property("text") == "i<sub>g</sub> against V<sub>g</sub>"
    ]
    assert len(card) == 1 and rich(card[0])


def test_a_legend_of_run_names_keeps_the_names_as_typed(show_window: Any) -> None:
    shown = show_window(LABELS, width=600, height=500)
    found = {
        i.property("text"): i
        for i in walk(shown.find("runs"), "legend")
        if i.objectName() == "legendLabel"
    }
    assert set(found) >= {"V<sub>g</sub> 1 V", "chip_01"}
    assert rich(found["V<sub>g</sub> 1 V"]) and not rich(found["chip_01"])


SEGMENTS = """
AppSegmented {
    objectName: "tabs"
    x: 0; y: 0
    quantities: true
    model: [{ text: "i_ds against V_ds", value: 0 }, { text: "i_ds against V_g", value: 1 }]
}
"""


def test_a_subscript_in_a_tab_keeps_its_tail(show_window: Any) -> None:
    # the g of V_g hangs below the line: a label cut to its own height read it as a q
    shown = show_window(SEGMENTS, width=800, height=200)
    shown.settle()
    labels = [
        i
        for i in walk(shown.find("tabs"), "texts")
        if "<sub>" in str(i.property("text"))
    ]
    assert len(labels) == 2
    for label in labels:
        assert rich(label) and label.property("clip") is False
