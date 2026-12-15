"""AppMap: the map's axes, colour bar, reading by mouse and keys, scale choice (M6.4 step 8a)."""

from __future__ import annotations

from typing import Any

import pytest

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from nanoapp.mapfeed import MapFeed
from nanoapp.mapitem import colour_at, empty_colour
from tests.harness.items import walk
from tests.screens.test_controls_frame import child_named, values

MAP = """
    property var feed: null
    AppMap { objectName: "map"; x: 0; y: 0; width: 760; height: 440; feed: win.feed; emptyText: "No points yet" }
"""


def lockin(scale: str = "linear") -> MapFeed:
    """Three gates by two biases, a serpentine fill half done: the bottom row, then half the next."""
    feed = MapFeed(scale, [0.0, 0.5, 1.0], [0.0, 0.2])
    feed.xName, feed.xUnit = "gate", "V"
    feed.yName, feed.yUnit = "bias", "V"
    feed.zName, feed.zUnit = "R", "V"
    feed.append([0.0, 0.5, 1.0, 1.0], [0.0, 0.0, 0.0, 0.2], [1e-6, 2e-6, 3.1e-6, 4e-6])
    return feed


def shown_map(show_window: Any, feed: MapFeed, scheme: str = "light") -> Any:
    shown = show_window(MAP, scheme=scheme, width=760, height=440)
    shown.window.setProperty("feed", feed)
    feed.flush()
    shown.settle()
    return shown


def move_to(shown: Any, fx: float, fy: float) -> None:
    """The pointer over the picture at `fx` from its left and `fy` from its bottom edge."""
    cells = shown.find("mapPad")
    at = cells.mapToScene(QPointF(cells.width() * fx, cells.height() * (1 - fy)))
    QTest.mouseMove(shown.window, QPoint(0, 0))
    QTest.mouseMove(shown.window, at.toPoint())
    shown.settle()


def text_of(shown: Any, name: str) -> str:
    return child_named(shown.find("map"), name).property("text")


def test_the_axes_and_the_colour_bar_are_drawn_around_the_cells(
    show_window: Any, qapp: Any
) -> None:
    shown = shown_map(show_window, lockin())
    shown.wait_until(
        lambda: text_of(shown, "zTitle") == "R (µV)", "the colour bar's title"
    )
    assert text_of(shown, "xTitle") == "gate (V)"
    assert text_of(shown, "yTitle") == "bias (mV)"
    bar = shown.find("colourBar")
    assert bar.isVisible() and bar.height() == shown.find("mapCells").height()
    labels = [
        item.property("text")
        for item in walk(shown.find("map"), "the colour bar's labels")
        if item.objectName() == "zLabel"
    ]
    assert sorted(labels) == [
        "1",
        "4",
    ]  # the unit is in the title, the labels share its prefix
    assert shown.warnings == []


def test_the_pointer_reads_the_cell_under_it(show_window: Any, qapp: Any) -> None:
    shown = shown_map(show_window, lockin())
    tip = child_named(shown.find("map"), "readingLabel")
    assert not tip.isVisible()
    move_to(shown, 5 / 6, 1 / 4)  # the third gate, the first bias
    shown.wait_until(tip.isVisible, "the reading under the pointer")
    assert text_of(shown, "readingX") == "gate 1.000 V"
    assert text_of(shown, "readingY") == "bias 0.000 V"
    assert text_of(shown, "readingZ") == "R 3.10 µV"
    assert child_named(shown.find("map"), "cellMark").isVisible()
    move_to(shown, 1 / 6, 3 / 4)  # no point has come to the first gate, second bias
    assert text_of(shown, "readingX") == "gate 0.000 V"
    assert text_of(shown, "readingY") == "bias 0.200 V"
    assert text_of(shown, "readingZ") == "No value yet"
    QTest.mouseMove(shown.window, QPoint(2, 2))  # off the picture: nothing shown
    shown.wait_until(lambda: not tip.isVisible(), "the reading going away")
    assert shown.warnings == []


def test_the_reading_follows_the_map_while_it_fills(
    show_window: Any, qapp: Any
) -> None:
    feed = lockin()
    shown = shown_map(show_window, feed)
    move_to(shown, 1 / 6, 3 / 4)
    assert text_of(shown, "readingZ") == "No value yet"
    feed.append([0.0], [0.2], [7e-6])
    feed.flush()
    shown.wait_until(
        lambda: text_of(shown, "readingZ") == "R 7.00 µV", "the cell filling in"
    )


def test_arrow_keys_move_a_cell_cursor_and_read_it(show_window: Any, qapp: Any) -> None:
    shown = shown_map(show_window, lockin())
    tip = child_named(shown.find("map"), "readingLabel")
    shown.tab()  # the map is one Tab stop, the scale choice the next
    assert shown.window.activeFocusItem().objectName() == "map"
    assert not tip.isVisible()
    shown.key(Qt.Key.Key_Right)  # the first press lands on the first cell
    assert tip.isVisible() and text_of(shown, "readingX") == "gate 0.000 V"
    shown.key(Qt.Key.Key_Right)
    assert text_of(shown, "readingZ") == "R 2.00 µV"
    shown.key(Qt.Key.Key_Up)
    assert text_of(shown, "readingY") == "bias 0.200 V"
    assert text_of(shown, "readingZ") == "No value yet"
    shown.key(Qt.Key.Key_Right)
    shown.key(Qt.Key.Key_Right)  # the end of the row: it stays
    assert text_of(shown, "readingX") == "gate 1.000 V"
    assert text_of(shown, "readingZ") == "R 4.00 µV"
    shown.key(Qt.Key.Key_Home)
    assert text_of(shown, "readingX") == "gate 0.000 V"
    shown.key(Qt.Key.Key_End)
    assert text_of(shown, "readingX") == "gate 1.000 V"
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Down)  # the bottom: it stays
    assert text_of(shown, "readingY") == "bias 0.000 V"
    shown.key(Qt.Key.Key_Escape)
    assert not tip.isVisible()
    assert shown.warnings == []


def click_segment(shown: Any, fraction: float) -> None:
    shown.click_at(shown.find("scaleChoice"), across=fraction)


def test_the_scale_choice_starts_at_the_declared_scale_and_repaints(
    show_window: Any, qapp: Any
) -> None:
    feed = lockin()
    shown = shown_map(show_window, feed)
    cells = shown.find("mapCells")
    choice = shown.find("scaleChoice")
    assert choice.property("currentValue") == "linear" == feed.declaredScale
    assert cells.property("colourScale") == "linear"
    click_segment(shown, 5 / 6)  # Symmetric
    shown.wait_until(lambda: feed.scale == "symmetric", "the scale following the click")
    assert choice.property("currentValue") == "symmetric"
    assert feed.zRange == [-4e-6, 4e-6] and feed.declaredScale == "linear"
    shown.wait_until(
        lambda: (
            text_of(shown, "zTitle") == "R (µV)"
            and values(cells.property("zTicks"))[1]["label"] == "0"
        ),
        "the colour bar's middle at zero",
    )
    click_segment(shown, 3 / 6)  # Log
    shown.wait_until(lambda: feed.scale == "log", "the scale following the click")
    assert [t["label"] for t in values(cells.property("zTicks"))][0] == "1.00 µV"
    click_segment(shown, 1 / 6)  # Linear
    shown.wait_until(lambda: feed.scale == "linear", "back to linear")
    assert shown.warnings == []


def test_the_scale_choice_by_keys(show_window: Any, qapp: Any) -> None:
    feed = lockin()
    shown = shown_map(show_window, feed)
    shown.tab(2)
    assert shown.window.activeFocusItem().objectName() == "scaleChoice"
    shown.key(Qt.Key.Key_Right)
    assert feed.scale == "log"
    shown.key(Qt.Key.Key_Right)
    assert feed.scale == "symmetric"
    shown.key(Qt.Key.Key_Left)
    shown.key(Qt.Key.Key_Left)
    assert feed.scale == "linear"


def test_log_is_off_with_a_reason_while_no_value_is_above_zero(
    show_window: Any, qapp: Any
) -> None:
    feed = MapFeed("linear", [0.0, 1.0], [0.0])
    feed.append([0.0, 1.0], [0.0, 0.0], [-2.0, 0.0])
    shown = shown_map(show_window, feed)
    choice = shown.find("scaleChoice")
    log = next(e for e in values(choice.property("model")) if e["value"] == "log")
    assert log["enabled"] is False and log["reason"] == "Needs a value above zero"
    click_segment(shown, 3 / 6)
    assert feed.scale == "linear"  # the click does nothing
    shown.tab(2)
    shown.key(Qt.Key.Key_Right)
    assert feed.scale == "symmetric"  # the key goes past it
    feed.append([1.0], [0.0], [5.0])
    feed.flush()
    shown.wait_until(
        lambda: next(
            e for e in values(choice.property("model")) if e["value"] == "log"
        ).get("enabled", True),
        "log turning on",
    )
    click_segment(shown, 3 / 6)
    shown.wait_until(lambda: feed.scale == "log", "the log scale chosen")
    assert shown.warnings == []


def test_cells_a_log_scale_cannot_show_are_said(show_window: Any, qapp: Any) -> None:
    feed = MapFeed("log", [0.0, 1.0, 2.0], [0.0])
    feed.append([0.0, 1.0, 2.0], [0.0, 0.0, 0.0], [-1.0, 0.0, 5.0])
    shown = shown_map(show_window, feed)
    note = child_named(shown.find("map"), "hiddenNote")
    assert (
        note.isVisible()
        and note.property("text") == "2 cell(s) not above zero, shown grey"
    )
    feed.scale = "linear"
    shown.wait_until(lambda: not note.isVisible(), "the note going")


def test_an_empty_map_and_a_grid_too_big_are_worded(
    show_window: Any, qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "nanoapp.mapfeed.MAX_CELLS", 400 * 400
    )  # the real cap is 4 000 000
    feed = MapFeed()
    shown = shown_map(show_window, feed)
    empty = child_named(shown.find("map"), "emptyText")
    skipped = child_named(shown.find("map"), "skippedText")
    assert empty.isVisible() and empty.property("text") == "No points yet"
    assert not skipped.isVisible() and not shown.find("colourBar").isVisible()
    feed.append(
        [float(i) for i in range(401)],
        [float(i % 400) for i in range(401)],
        [1.0] * 401,
    )
    feed.flush()
    shown.wait_until(skipped.isVisible, "the skipped grid said")
    assert not empty.isVisible()
    assert skipped.property("text") == "This grid has too many cells to draw"


def test_the_picture_is_the_feeds_cells_in_light_and_dark(
    show_window: Any, qapp: Any
) -> None:
    for scheme in ("light", "dark"):
        shown = shown_map(show_window, lockin(), scheme)
        cells = shown.find("mapCells")
        assert cells.property("dark") is (scheme == "dark")
        shown.wait_until(lambda: not cells.image().isNull(), "the picture")
        image = cells.image()
        assert (image.width(), image.height()) == (3, 2)
        top_left = image.pixelColor(0, 0)  # first gate, second bias: no value yet
        assert (top_left.red(), top_left.green(), top_left.blue()) == empty_colour(
            scheme == "dark"
        )
        low = image.pixelColor(0, 1)
        assert (low.red(), low.green(), low.blue()) == colour_at("linear", 0.0)
