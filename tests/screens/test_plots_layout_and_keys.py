"""Plots and the map, review fixes (M6.4 fix 78d D3 to D11): what is laid out around a plot or a
map is measured, never guessed, and a click or a key reaches it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QRectF, QTranslator
from tests.harness.items import checked, walk
from tests.screens.test_app_map import lockin
from tests.screens.test_controls import QML_DIR
from tests.screens.test_controls_frame import child_named
from tests.screens.test_plot_curves import curves_of, family_rows, give

from nanoapp.mapfeed import MapFeed
from nanoapp.plot import CurvesFeed


def elided_texts(root: Any) -> list[str]:
    return sorted(
        item.property("text")
        for item in walk(root)
        if item.isVisible() and item.property("truncated") is True
    )


pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

MAP = """
    property var feed: null
    AppMap {{ objectName: "map"; x: 0; y: 0; width: {width}; height: 440; feed: win.feed; emptyText: "No points yet" }}
"""
PLOT = """
    property var feed: null
    property var curves: []
    AppPlot {{ objectName: "plot"; x: 0; y: 0; width: {width}; height: 460; feed: win.feed; curves: win.curves; othersText: "Others" }}
"""


@contextmanager
def language(code: str) -> Iterator[None]:
    translator = QTranslator()
    if code == "it":
        assert translator.load(str(QML_DIR.parents[1] / "i18n" / "app_it.qm"))
        QCoreApplication.installTranslator(translator)
    try:
        yield
    finally:
        QCoreApplication.removeTranslator(translator)


def scene_rect(item: Any) -> QRectF:
    """Where the item is drawn in the window (a rotated one by its bounding box)."""
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))


def named(root: Any, name: str) -> list[Any]:
    return [item for item in walk(root, name) if item.objectName() == name]


def shown_map(show_window: Callable[..., Any], feed: MapFeed, width: int = 760) -> Any:
    shown = show_window(MAP.format(width=width), width=width, height=440)
    shown.window.setProperty("feed", feed)
    feed.flush()
    shown.settle()
    return shown


def wide_feed(z_name: str = "R", z_unit: str = "V") -> MapFeed:
    """A map whose y axis has no unit and long labels (0.000123 ...), and a z of few digits."""
    ys = [0.000123, 0.000456, 0.000789]
    feed = MapFeed("linear", [0.0, 1.0, 2.0], ys)
    feed.xName, feed.xUnit = "gate", "V"
    feed.yName, feed.yUnit = "bias", ""
    feed.zName, feed.zUnit = z_name, z_unit
    feed.append([0.0, 1.0, 2.0], ys, [1.0, 2.0, 4.0])
    return feed


# --- D3: the scale choice fits its words, in Italian too -----------------------------------------


@pytest.mark.parametrize("code", ["en", "it"])
def test_the_scale_choice_shows_every_word_at_a_900_px_windows_card_width(
    qapp: Any, show_window: Callable[..., Any], code: str
) -> None:
    with language(code):
        shown = shown_map(show_window, lockin(), width=366)
        choice = shown.find("scaleChoice")
        words = {i.property("text") for i in walk(choice) if i.property("text")}
        assert ("Simmetrica" if code == "it" else "Symmetric") in words
        assert elided_texts(choice) == []
        assert scene_rect(choice).right() <= shown.find("map").width()
    assert shown.warnings == []


# --- D4: the colour bar's title is never cut ----------------------------------------------------


@pytest.mark.parametrize("width", [366, 560, 760])
def test_the_colour_bars_title_is_whole_and_inside_the_map(
    qapp: Any, show_window: Callable[..., Any], width: int
) -> None:
    feed = wide_feed("Resistance", "kΩ")
    feed.zUnit = "Ω"
    feed.append([0.0, 1.0], [0.000123, 0.000456], [1000.0, 4000.0])
    shown = shown_map(show_window, feed, width=width)
    title = child_named(shown.find("map"), "zTitle")
    assert title.property("text") == "Resistance (kΩ)"
    assert title.property("truncated") is False
    box = scene_rect(title)
    assert box.left() >= 0 and box.right() <= width
    choice = scene_rect(shown.find("scaleChoice"))
    if box.top() < choice.bottom():  # on the row of the scale choice: beside it
        assert box.left() >= choice.right()
    assert shown.warnings == []


# --- D5: the y labels are measured --------------------------------------------------------------


def test_wide_y_labels_of_a_map_stay_clear_of_the_rotated_title(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    shown = shown_map(show_window, wide_feed())
    root = shown.find("map")
    labels = named(root, "yLabel")
    assert len(labels) == 3
    title = scene_rect(child_named(root, "yTitle"))
    for label in labels:
        box = scene_rect(label)
        assert box.left() >= title.right(), label.property("text")
        assert box.left() >= 0
    assert shown.warnings == []


def test_wide_y_labels_of_a_plot_stay_clear_of_the_rotated_title(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    bundle = CurvesFeed("vg", ["ids"], None, label=lambda n: n, units={})
    bundle.append_rows([{"vg": 0.0, "ids": 0.000123}, {"vg": 1.0, "ids": 0.000789}])
    shown = show_window(PLOT.format(width=800), width=800, height=460)
    give(shown, bundle)
    root = shown.find("plot")
    labels = named(root, "yLabel")
    assert labels
    title = scene_rect(child_named(root, "yTitle"))
    for label in labels:
        box = scene_rect(label)
        assert box.left() >= title.right(), label.property("text")
    assert shown.warnings == []


# --- D10: a click gives focus ----------------------------------------------------------------


def test_a_click_on_the_map_focuses_it(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    shown = shown_map(show_window, lockin())
    pad = shown.find("mapPad")
    assert shown.window.activeFocusItem() is not shown.find("map")
    shown.press(pad)
    shown.release(pad)
    assert checked(shown.find("map")).property("activeFocus") is True


def test_a_click_on_the_plot_focuses_it(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    bundle = curves_of(["ids"])
    bundle.append_rows(family_rows([0.0], 5))
    shown = show_window(PLOT.format(width=800), width=800, height=460)
    give(shown, bundle)
    pad = shown.find("plotPad")
    shown.press(pad)
    shown.release(pad)
    assert checked(shown.find("plot")).property("activeFocus") is True


# --- D9: a legend that hides rows says so ----------------------------------------------------


LEGEND = """
    property var entries: []
    AppLegend {{ objectName: "legend"; x: 0; y: 0; entries: win.entries; maximumHeight: {height}; maximumWidth: 300 }}
"""


def test_a_legend_with_hidden_rows_says_how_many(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    shown = show_window(LEGEND.format(height=300), width=400, height=400)
    shown.window.setProperty(
        "entries",
        [{"label": f"Vg {i} V", "colour": i, "others": False} for i in range(24)],
    )
    shown.settle()
    legend = shown.find("legend")
    rows = sum(1 for item in named(legend, "legendEntry") if item.isVisible())
    more = child_named(legend, "legendMore")
    assert more.isVisible()
    assert "%d" % (24 - legend.property("listRows")) in more.property("text")
    assert legend.height() <= 300
    assert rows >= 1
    shown.window.setProperty("entries", [{"label": "a", "colour": 0, "others": False}])
    shown.settle()
    assert not child_named(legend, "legendMore").isVisible()
    assert shown.warnings == []


# --- D6, D11: the plot card's header ----------------------------------------------------------

CARD = """
    property var plots: []
    Loader {{
        id: card
        x: 0; y: 0
        source: "{url}"
        onLoaded: {{ item.width = {width}; item.plots = Qt.binding(() => win.plots) }}
    }}
"""


def card_of(show_window: Callable[..., Any], titles: list[str], width: int) -> Any:
    url = (QML_DIR / "Screens" / "RunPlotCard.qml").as_uri()
    shown = show_window(CARD.format(url=url, width=width), width=width + 40, height=700)
    entries = []
    for title in titles:
        bundle = curves_of(["ids"])
        bundle.append_rows(family_rows([0.0], 5))
        entries.append(
            {
                "title": title,
                "kind": "lines",
                "feed": bundle.feed,
                "logX": False,
                "logY": False,
                "series": bundle.series(),
                "map": {},
            }
        )
    shown.window.setProperty("plots", entries)
    shown.settle()
    shown.wait_until(
        lambda: (
            shown.window.findChild(type(shown.window), "runPlotCard") is not None
            or bool(named(shown.window.contentItem(), "runPlotCard"))
        ),
        "the card",
    )
    shown.settle()
    shown.settle()
    return shown


@pytest.mark.parametrize(
    "titles",
    [
        ["Ids against Vds", "Ids against Vg"],
        ["Drain current against drain voltage", "Drain current against gate voltage"],
        ["A very long title of a plot indeed, longer than the card is wide"] * 3,
    ],
)
def test_the_header_rule_and_the_switches_stay_inside_the_card_at_every_width(
    qapp: Any, show_window: Callable[..., Any], titles: list[str]
) -> None:
    shown = card_of(show_window, titles, 640)
    card = named(shown.window.contentItem(), "runPlotCard")[0]
    for width in range(400, 700, 3):
        card.setWidth(width)
        for _ in range(2):  # a layout is polished on the next frame
            shown.settle()
            shown.window.grabWindow()
        edge = scene_rect(card).right() + 0.5
        [rule] = named(card, "resultRule")
        assert scene_rect(rule).right() <= edge, (width, titles)
        for item in named(card, "plotChooser") + named(card, "logSwitch"):
            assert scene_rect(item).right() <= edge - 12, (width, item.objectName())


def test_a_log_switch_that_wraps_lines_up_with_the_cards_right_edge(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    titles = [
        "Drain current against drain voltage",
        "Drain current against gate voltage",
    ]
    shown = card_of(show_window, titles, 430)
    card = named(shown.window.contentItem(), "runPlotCard")[0]
    chooser = scene_rect(named(card, "plotChooser")[0])
    switch = scene_rect(named(card, "logSwitch")[0])
    assert switch.top() >= chooser.bottom() - 0.5  # it wrapped under the chooser
    right = scene_rect(card).right() - 12  # the card's inner margin, Theme.space3
    assert abs(switch.right() - right) <= 1.5
