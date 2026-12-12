"""The queue on an experiment's page at the three window sizes (M6 step 9, part D): nothing
overlaps or clips in the fake's queue states and with the series dialog open, and a form with no
numeric parameter cannot add a series."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import pytest
from PySide6.QtCore import QRectF, Qt

from tests.harness.page import form_offer, open_page, open_run, PageScreen
from tests.harness.experiments import Make
from tests.screens.test_experiment_page import OTHER, inside_window
from tests.screens.test_experiment_page_layout import LANGUAGES, speak
from tests.screens.test_experiment_page_queue import (
    draw,
    slots,
    open_series,
    series_says,
    type_series,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

SIZES = [(960, 600), (1120, 700), (1400, 800)]


def rect_of(page: PageScreen, path: str) -> QRectF:
    """The rectangle of a visible object in the window's coordinates (plain data)."""
    return QRectF(page.visible(path).rect_in(page.visible("body")))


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
    body = page.visible("body")
    width = QRectF(0, 0, body.width(), body.height()).width()
    card = rect_of(page, "queueCard")
    assert card.width() > 0 and card.right() <= width + 1 and card.left() >= -1
    # the card sits under the form in its column, clear of the other cards
    blocks = {
        name: rect_of(page, name)
        for name in (
            "paramsCard",
            "details",
            "instrumentsCard",
            "queueCard",
        )
        if page.present(name)
    }
    disjoint(blocks)
    # what is inside the card stays in it, and none of it meets another part
    parts = {
        name: rect_of(page, name)
        for name in (
            "queueCard.countTag",
            "queueCard.heldText",
            "queueCard.continueButton",
            "queueCard.clearButton",
            "queueCard.runQueueButton",
            "queueCard.list",
        )
        if page.present(name)
    }
    assert "queueCard.countTag" in parts and "queueCard.list" in parts
    inside(parts, card)
    disjoint(parts)
    for name in (
        "queueCard.continueButton",
        "queueCard.clearButton",
        "queueCard.runQueueButton",
    ):
        if name in parts:
            button = page.visible(name)
            assert button.property("implicitWidth") <= button.width() + 2, name
    if state == "queue-held-refused":
        assert {
            "queueCard.heldText",
            "queueCard.continueButton",
            "queueCard.clearButton",
        } <= parts.keys()
        assert page.visible("queueCard.heldText").property("text") != ""
    # the two buttons beside the form stay whole and apart
    buttons = {
        n: rect_of(page, n) for n in ("form.addToQueueButton", "form.addSeriesButton")
    }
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
        f"{kind}{i}": QRectF(h.rect_in(page.visible("body")))
        for kind, hold in (("row", False), ("hold", True))
        for i, h in enumerate(slots(page, hold))
    }
    assert len(entries) == 5
    inside(entries, card)
    disjoint(entries)
    # a hold's x and its label stay whole inside it
    for hold in slots(page, hold=True):
        box = hold.rect_in(page.visible("body"))
        for name in ("holdLabel", "removeHoldButton"):
            part = hold.part(name).rect_in(page.visible("body"))
            assert QRectF(box).adjusted(-1, -1, 1, 1).contains(QRectF(part)), name
        button = hold.part("removeHoldButton")
        assert button.property("implicitWidth") <= button.width() + 2
    # the header: the hold row and Pause and Stop stay inside it and apart
    header = QRectF(page.visible("header").rect_in(page.visible("header")))
    parts = {
        name: QRectF(page.visible(name).rect_in(page.visible("header")))
        for name in ("header.holdRow", "header.pauseButton", "header.stopButton")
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
    row = slots(page, hold=False)[1]
    row.item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    screen.shown.settle()
    draw(page)
    box = QRectF(row.rect_in(page.visible("body")))
    keys = QRectF(row.part("keysLine").rect_in(page.visible("body")))
    assert box.adjusted(-1, -1, 1, 1).contains(keys), (keys, box)
    link = QRectF(row.part("editLink").rect_in(page.visible("body")))
    assert box.adjusted(-1, -1, 1, 1).contains(link), (link, box)
    more = QRectF(row.part("moreButton").rect_in(page.visible("body")))
    assert not more.adjusted(1, 1, -1, -1).intersects(link), (more, link)


def scene_rect(page: PageScreen, name: str) -> QRectF:
    """An object of the dialog's layer, in the window (no event loop runs here)."""
    handle = page.handle(name)
    if name == "dialogs.seriesDialog":  # a popup: its own coordinates are the window's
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
    dialog = scene_rect(page, "dialogs.seriesDialog")
    assert window.adjusted(-1, -1, 1, 1).contains(dialog), (dialog, window)
    parts = {
        name: scene_rect(page, name)
        for name in (
            "dialogs.seriesDialog.parameterBox",
            "dialogs.seriesDialog.valuesField",
            "dialogs.seriesDialog.previewLine",
            "dialogs.seriesDialog.cancelButton",
            "dialogs.seriesDialog.submitButton",
        )
    }
    inside(parts, dialog)
    disjoint(parts)
    preview = page.handle("dialogs.seriesDialog.previewLine")
    assert preview.property("text") != ""
    assert preview.property("truncated") in (False, None)
    for name in (
        "dialogs.seriesDialog.cancelButton",
        "dialogs.seriesDialog.submitButton",
    ):
        button = page.handle(name)
        assert button.property("implicitWidth") <= button.width() + 2, name
    # and a good series: the one-line preview changes nothing of the fit
    series_says(page, ((0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8), None))
    type_series(page, "0.1:0.8:0.1")
    draw(page)
    dialog = scene_rect(page, "dialogs.seriesDialog")
    assert window.adjusted(-1, -1, 1, 1).contains(dialog)
    assert page.handle("dialogs.seriesDialog.submitButton").property("enabled")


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
    page = open_page(screen, plain.ref)
    screen.shown.settle()
    series = page.visible("form.addSeriesButton")
    assert not series.property("enabled")
    assert page.visible("form.addToQueueButton").property("enabled")
    screen.click(series)
    screen.shown.settle()
    assert not page.handle("dialogs.seriesDialog").property("opened")


def test_a_form_with_a_numeric_parameter_can(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "form")
    assert page.visible("form.addSeriesButton").property("enabled")


@pytest.mark.parametrize("language", LANGUAGES)
def test_more_than_one_run_is_said_and_seen_without_scrolling_at_1280_by_800(
    experiments_screen: Make, language: str
) -> None:
    page = open_run(experiments_screen, "form", size=(1280, 800))
    speak(page, language)
    draw(page)
    if language == "en":
        assert page.texts_at("form.moreRunsTitle") == ["More than one run?"]
        assert page.texts_at("form.addToQueueNote") == [
            "Run several, one after the other"
        ]
        assert page.texts_at("form.addSeriesNote") == [
            "One run for each value of a parameter"
        ]
    body = QRectF(
        0,
        0,
        page.visible("body").property("width"),
        page.visible("body").property("height"),
    )
    for name in (
        "form.queueActions",
        "form.addToQueueNote",
        "form.addSeriesNote",
        "form.addSeriesButton",
    ):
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
    row = slots(page, hold=False)[0]
    body = page.visible("body")
    title = row.part("experimentLabel")
    values = row.part("parametersLabel")
    tag = row.part("tagLabel")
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
