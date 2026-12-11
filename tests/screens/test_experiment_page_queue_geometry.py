"""The queue on an experiment's page at the three window sizes (M6 step 9, part D): nothing
overlaps or clips in the fake's queue states and with the series dialog open, and a form with no
numeric parameter cannot add a series."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import pytest
from PySide6.QtCore import QRectF, Qt

from tests.experiment_page_support import PageScreen, form_offer, open_page, open_run
from tests.experiments_screen_support import Make
from tests.screens.test_experiment_page import OTHER, inside_window
from tests.screens.test_experiment_page_layout import LANGUAGES, speak
from tests.screens.test_experiment_page_queue import (
    draw,
    open_series,
    series_says,
    type_series,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

SIZES = [(960, 600), (1120, 700), (1400, 800)]


def rect_of(page: PageScreen, name: str) -> QRectF:
    """The rectangle of a visible object in the window's coordinates (plain data)."""
    return QRectF(page.screen.one(name).rect_in(page.screen.one("experimentBody")))


def disjoint(rects: dict[str, QRectF]) -> None:
    for (a, one), (b, two) in combinations(rects.items(), 2):
        assert not one.adjusted(1, 1, -1, -1).intersects(two), (a, one, b, two)


def inside(rects: dict[str, QRectF], whole: QRectF) -> None:
    for name, rect in rects.items():
        assert whole.adjusted(-1, -1, 1, 1).contains(rect), (name, rect, whole)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("state", ["queue", "queue-held-refused"])
@pytest.mark.parametrize("size", SIZES)
def test_the_queue_states_overlap_and_clip_nothing(
    experiments_screen: Make, state: str, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, state, size=size)
    speak(page, language)
    draw(page)
    screen = page.screen
    inside_window(screen)
    body = screen.one("experimentBody")
    width = QRectF(0, 0, body.width(), body.height()).width()
    card = rect_of(page, "queueCard")
    assert card.width() > 0 and card.right() <= width + 1 and card.left() >= -1
    # the card sits under the form in its column, clear of the other cards
    blocks = {
        name: rect_of(page, name)
        for name in (
            "runParametersCard",
            "runDetailsCard",
            "runInstrumentsCard",
            "queueCard",
        )
        if screen.items(name)
    }
    disjoint(blocks)
    # what is inside the card stays in it, and none of it meets another part
    parts = {
        name: rect_of(page, name)
        for name in (
            "queueCount",
            "queueHeldText",
            "continueButton",
            "clearQueueButton",
            "runQueueButton",
            "queueList",
        )
        if screen.items(name)
    }
    assert "queueCount" in parts and "queueList" in parts
    inside(parts, card)
    disjoint(parts)
    for name in ("continueButton", "clearQueueButton", "runQueueButton"):
        if name in parts:
            button = screen.one(name)
            assert button.property("implicitWidth") <= button.width() + 2, name
    if state == "queue-held-refused":
        assert {"queueHeldText", "continueButton", "clearQueueButton"} <= parts.keys()
        assert screen.one("queueHeldText").property("text") != ""
    # the two buttons beside the form stay whole and apart
    buttons = {n: rect_of(page, n) for n in ("addToQueueButton", "addSeriesButton")}
    disjoint({**buttons, "queueCard": card})
    inside_window(screen)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_the_card_with_hold_points_keeps_rows_and_holds_apart_inside_the_card(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "queue-holds", size=size)
    speak(page, language)
    draw(page)
    screen = page.screen
    inside_window(screen)
    card = rect_of(page, "queueCard")
    entries = {
        f"{kind}{i}": QRectF(h.rect_in(screen.one("experimentBody")))
        for kind in ("queueRow", "queueHold")
        for i, h in enumerate(screen.items(kind))
    }
    assert len(entries) == 5
    inside(entries, card)
    disjoint(entries)
    # a hold's x and its label stay whole inside it
    for hold in screen.items("queueHold"):
        box = hold.rect_in(screen.one("experimentBody"))
        for name in ("holdLabel", "removeHoldButton"):
            part = hold.named_below(name).rect_in(screen.one("experimentBody"))
            assert QRectF(box).adjusted(-1, -1, 1, 1).contains(QRectF(part)), name
        button = hold.named_below("removeHoldButton")
        assert button.property("implicitWidth") <= button.width() + 2
    # the header: the hold row and Pause and Stop stay inside it and apart
    header = QRectF(
        screen.one("experimentHeader").rect_in(screen.one("experimentHeader"))
    )
    parts = {
        name: QRectF(screen.one(name).rect_in(screen.one("experimentHeader")))
        for name in ("holdRow", "pauseButton", "stopButton")
    }
    inside(parts, header)
    disjoint(parts)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_a_focused_run_row_keeps_its_keys_line_inside_it(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "queue-holds", size=size)
    speak(page, language)
    draw(page)
    screen = page.screen
    row = screen.items("queueRow")[1]
    row.item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    screen.shown.settle()
    draw(page)
    box = QRectF(row.rect_in(screen.one("experimentBody")))
    keys = QRectF(row.named_below("keysLine").rect_in(screen.one("experimentBody")))
    assert box.adjusted(-1, -1, 1, 1).contains(keys), (keys, box)
    link = QRectF(row.named_below("editLink").rect_in(screen.one("experimentBody")))
    assert box.adjusted(-1, -1, 1, 1).contains(link), (link, box)
    more = QRectF(row.named_below("moreButton").rect_in(screen.one("experimentBody")))
    assert not more.adjusted(1, 1, -1, -1).intersects(link), (more, link)


def scene_rect(page: PageScreen, name: str) -> QRectF:
    """An object of the dialog's layer, in the window (no event loop runs here)."""
    handle = page.screen.find(name)
    if name == "seriesDialog":  # a popup: its own coordinates are the window's
        return QRectF(
            *(float(handle.property(p)) for p in ("x", "y", "width", "height"))
        )
    item = handle.item()
    return QRectF(item.mapRectToScene(QRectF(0, 0, item.width(), item.height())))


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_the_series_dialog_fits_the_window_with_a_long_problem_said(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "form", size=size)
    speak(page, language)
    series_says(
        page, ((), ("not-a-choice", (3.0, tuple(float(n) for n in range(20)), "")))
    )
    open_series(page)
    type_series(page, "x")
    draw(page)
    window = QRectF(0, 0, size[0], size[1])
    dialog = scene_rect(page, "seriesDialog")
    assert window.adjusted(-1, -1, 1, 1).contains(dialog), (dialog, window)
    parts = {
        name: scene_rect(page, name)
        for name in (
            "seriesParameter",
            "seriesValues",
            "seriesPreview",
            "seriesCancel",
            "seriesAdd",
        )
    }
    inside(parts, dialog)
    disjoint(parts)
    preview = page.screen.find("seriesPreview")
    assert preview.property("text") != ""
    assert preview.property("truncated") in (False, None)
    for name in ("seriesCancel", "seriesAdd"):
        button = page.screen.find(name)
        assert button.property("implicitWidth") <= button.width() + 2, name
    # and a good series: the one-line preview changes nothing of the fit
    series_says(page, ((0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8), None))
    type_series(page, "0.1:0.8:0.1")
    draw(page)
    dialog = scene_rect(page, "seriesDialog")
    assert window.adjusted(-1, -1, 1, 1).contains(dialog)
    assert page.screen.find("seriesAdd").property("enabled")


NO_NUMBER: tuple[dict[str, Any], ...] = (
    {"name": "mode", "label": "Mode", "help": "", "type": "str", "choices": ["a", "b"], "default": "a"},
    {"name": "fast", "label": "Fast", "help": "", "type": "bool", "default": False},
    {"name": "tag", "label": "Tag", "help": "", "type": "str", "default": ""},
)  # fmt: skip


def test_a_form_with_no_numeric_parameter_cannot_add_a_series(
    experiments_screen: Make,
) -> None:
    plain = form_offer("Plain", parameters=NO_NUMBER)
    screen = experiments_screen((plain, OTHER), real_open=True)
    open_page(screen, plain.ref)
    screen.shown.settle()
    series = screen.one("addSeriesButton")
    assert not series.property("enabled")
    assert screen.one("addToQueueButton").property("enabled")
    screen.click(series)
    screen.shown.settle()
    assert not screen.find("seriesDialog").property("opened")


def test_a_form_with_a_numeric_parameter_can(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "form")
    assert page.screen.one("addSeriesButton").property("enabled")


@pytest.mark.parametrize("language", LANGUAGES)
def test_more_than_one_run_is_said_and_seen_without_scrolling_at_1280_by_800(
    experiments_screen: Make, language: str
) -> None:
    page = open_run(experiments_screen, "form", size=(1280, 800))
    speak(page, language)
    draw(page)
    screen = page.screen
    if language == "en":
        assert screen.texts("moreRunsTitle") == ["More than one run?"]
        assert screen.texts("addToQueueNote") == ["Run several, one after the other"]
        assert screen.texts("addSeriesNote") == [
            "One run for each value of a parameter"
        ]
    body = QRectF(
        0,
        0,
        screen.one("experimentBody").property("width"),
        screen.one("experimentBody").property("height"),
    )
    for name in ("queueActions", "addToQueueNote", "addSeriesNote", "addSeriesButton"):
        rect = rect_of(page, name)
        assert body.adjusted(-1, -1, 1, 1).contains(rect), (name, rect, body)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_the_next_tag_never_takes_room_from_the_title_or_the_values(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "queue-holds", size=size)
    speak(page, language)
    draw(page)
    row = page.screen.items("queueRow")[0]
    body = page.screen.one("experimentBody")
    title = row.named_below("experiment")
    values = row.named_below("parameters")
    tag = row.named_below("tag")
    assert tag.item().isVisible()
    # neither is cut: the title and the values paint whole, whatever the tag does
    for text in (title, values):
        assert text.item().width() >= text.property("implicitWidth") - 1, text
    first = QRectF(title.rect_in(body))
    mark = QRectF(tag.rect_in(body))
    inline = mark.top() < first.bottom()
    assert inline == (
        size[0] >= 1400
    )  # the narrow card puts it under, the wide keeps it
    if inline:  # on the first line, after the values
        assert mark.left() >= QRectF(values.rect_in(body)).right() - 1
    else:  # under them, left-aligned with the title
        assert abs(mark.left() - first.left()) <= 1
