"""The bench screen, polish: the finder's search, the status line's right side at the narrowest window,
and the "preparing" timer that runs only while it is needed."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, NamedTuple

import pytest
from nanoapp import _bench_fake as bench_fake
from PySide6.QtCore import Qt
from tests.bench_screen_support import searches, Make, Screen, ready
from tests.bridges_support import until
from tests.item_walk import checked, walk

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

MIN_WIDTH = 960  # Theme.windowMinWidth


def language(screen: Screen, code: str) -> None:
    screen.find("languageSwitch").activated.emit(code)
    until(lambda: screen.shown.bridges.language.language == code, what=code)
    screen.shown.settle()


# --- "Search for instruments" is not "Add instrument" ---------------------------------------


def test_search_for_instruments_searches_even_when_the_sheet_is_already_open(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.ctrl(Qt.Key.Key_I)
    screen.open_sheet("addInstrumentSheet")
    until(lambda: searches(screen) == 1, what="the search of the opening")
    screen.find("benchScreen").invoke("searchInstruments")
    until(lambda: searches(screen) == 2, what="a fresh search")
    assert screen.find("addInstrumentSheet").property("opened")
    assert screen.shown.warnings == []


def test_search_for_instruments_opens_the_sheet_and_searches_once(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    assert searches(screen) == 0
    screen.find("benchScreen").invoke("searchInstruments")
    screen.open_sheet("addInstrumentSheet")
    until(lambda: searches(screen) == 1, what="the search")
    screen.shown.settle()
    assert searches(screen) == 1


# --- the right side of the status line elides from its left ---------------------------------


def long_status_view() -> Any:
    """Two instruments with long names and a gate that works without limits: the longest right side."""
    base = bench_fake.accepted_view()
    first = replace(base.instruments[0], name="source-meter-one")
    second = replace(first, name="source-meter-two", channels=("two:a", "two:b"))
    return replace(base, instruments=(first, second))


class Label(NamedTuple):
    truncated: bool
    content: float
    width: float


class Entry(NamedTuple):
    """One entry of the status line, measured at one instant: plain data, no item."""

    left: float
    right: float
    width: float
    elide: Any
    natural: Any
    labels: list[Label]


class Strip(NamedTuple):
    width: float
    left: float  # on the scene
    right: float
    entries: list[Entry]


def entry_boxes(screen: Screen) -> Strip:
    """The container of the entries and the entries shown in it, left to right."""
    box = screen.one("statusEntries").item()
    shown = []
    for child in box.childItems():
        child = checked(child, "an entry of the status line")
        if not (child.isVisible() and child.width() > 0):
            continue
        # the entry itself comes first in the walk: its labels are what is below it
        below = list(walk(child, "an entry of the status line"))[1:]
        labels = [
            Label(
                i.property("truncated") is True,
                i.property("contentWidth") or 0,
                i.width(),
            )
            for i in below
            if i.property("truncated") is not None
        ]
        shown.append(
            Entry(
                child.x(),
                child.x() + child.width(),
                child.width(),
                child.property("elide"),
                child.property("naturalWidth"),
                labels,
            )
        )
    return Strip(
        box.width(),
        box.mapToScene(box.boundingRect().topLeft()).x(),
        box.mapToScene(box.boundingRect().topRight()).x(),
        sorted(shown, key=lambda found: found.left),
    )


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("width", [MIN_WIDTH, 1100, 1400])
def test_the_status_entries_elide_from_the_left_and_never_cut_a_glyph(
    bench_screen: Make, code: str, width: int
) -> None:
    screen = ready(bench_screen, long_status_view())
    language(screen, code)
    window = screen.shown.window
    window.resize(width, 700)
    screen.shown.wait_until(lambda: window.width() == width, "the width")
    screen.shown.settle()
    window.grabWindow()  # lays out what is waiting
    texts = [text for _status, text in screen.entries()]
    assert len(texts) == 3
    assert any("gate" in text for text in texts)
    strip = entry_boxes(screen)
    assert strip.entries, "something stays visible"
    assert strip.right <= screen.prop("statusLine", "width") + 1
    assert strip.left >= 0
    for (
        entry
    ) in strip.entries:  # whole entries inside the clipped box: no glyph is cut off
        assert entry.left >= -1 and entry.right <= strip.width + 1, (
            entry.left,
            entry.right,
            strip.width,
        )
        assert entry.labels
        if entry.labels[0].truncated:
            assert entry.width >= 90, "a cut entry shows a readable part"
        assert entry.elide == Qt.TextElideMode.ElideLeft.value
        for label in entry.labels:
            if label.truncated:
                assert label.content <= label.width + 2
    for before, after in zip(strip.entries, strip.entries[1:], strict=False):
        assert after.left >= before.right, "entries do not overlap"
    hints = screen.items("statusHint")
    if hints and strip.entries:
        last = max(h.mapToScene(h.boundingRect().topRight()).x() for h in hints)
        assert strip.left >= last - 1, "the entries do not reach the keys"
    assert screen.shown.warnings == []


def test_at_the_narrowest_window_the_longest_right_side_is_cut_not_dropped(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, long_status_view())
    window = screen.shown.window
    window.resize(MIN_WIDTH, 700)
    screen.shown.wait_until(lambda: window.width() == MIN_WIDTH, "the width")
    screen.shown.settle()
    window.grabWindow()
    strip = entry_boxes(screen)
    last = strip.entries[
        -1
    ]  # the rightmost entry shows whole: its text is the gate's or an instrument's
    assert abs(last.right - strip.width) <= 1
    assert last.labels and not any(label.truncated for label in last.labels)
    wide = window.width() * 2
    window.resize(wide, 700)
    screen.shown.wait_until(lambda: window.width() == wide, "the width")
    screen.shown.settle()
    window.grabWindow()
    assert len(entry_boxes(screen).entries) == 3  # there is room, all show


# --- the elapsed-time timer ---------------------------------------------------------------------


def test_the_preparing_timer_runs_only_while_preparing_and_the_screen_is_shown(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.preparing_view())
    timer = screen.find("preparingTimer")
    bench = screen.find("benchScreen")
    assert timer.property("running") is True
    bench.setProperty("visible", False)  # the user is somewhere else
    screen.shown.settle()
    assert timer.property("running") is False
    bench.setProperty("visible", True)
    screen.shown.settle()
    assert timer.property("running") is True
    screen.show(bench_fake.view())  # nothing is preparing
    assert timer.property("running") is False
    assert screen.shown.warnings == []


def test_the_screen_hidden_stops_the_timer_even_if_something_is_preparing(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.preparing_view())
    bench = screen.find("benchScreen")
    bench.setProperty("visible", False)
    screen.shown.settle()
    timer = screen.find("preparingTimer")
    assert screen.find("benchScreen").property("preparing") is True
    assert timer.property("running") is False


def test_an_entry_that_only_partly_fits_is_cut_with_an_ellipsis_not_dropped(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, long_status_view())
    window = screen.shown.window
    window.resize(1100, 700)
    screen.shown.wait_until(lambda: window.width() == 1100, "the width")
    screen.shown.settle()
    window.grabWindow()
    first = entry_boxes(screen).entries
    assert len(first) == 3
    labels = first[0].labels
    assert labels[0].truncated is True
    assert first[0].width < first[0].natural
