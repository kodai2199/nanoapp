"""The queue on an experiment's page at the three window sizes (M6 step 9, part D): nothing
overlaps or clips in the fake's queue states and with the series dialog open, and a form with no
numeric parameter cannot add a series."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import pytest
from PySide6.QtCore import QRectF

from tests.harness.page import (
    form_offer,
    open_page,
    open_run,
    PageScreen,
    queue_card,
    queue_cards,
    queue_popup,
)
from tests.harness.experiments import Make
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
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZES = [(1024, 768), (1280, 800), (2560, 1440)]


def rect_of(page: PageScreen, path: str) -> QRectF:
    """The rectangle of a visible object in the window's coordinates (plain data)."""
    return QRectF(page.visible(path).rect_in(page.visible("body")))


def disjoint(rects: dict[str, QRectF]) -> None:
    for (a, one), (b, two) in combinations(rects.items(), 2):
        assert not one.adjusted(1, 1, -1, -1).intersects(two), (a, one, b, two)


def inside(rects: dict[str, QRectF], whole: QRectF) -> None:
    for name, rect in rects.items():
        assert whole.adjusted(-1, -1, 1, 1).contains(rect), (name, rect, whole)


def listed_rect(part: Any) -> QRectF:
    """A part of the list's card, in the window's coordinates."""
    item = part.item()
    return QRectF(item.mapRectToScene(QRectF(0, 0, item.width(), item.height())))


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
    # the page has no queue card of its own: its blocks stay clear of each other
    assert queue_cards(screen) == []
    blocks = {
        name: rect_of(page, name)
        for name in (
            "form.connections",
            "form.setup",
            "form.previewBox",
            "form.nextRun",
            "side",
        )
        if page.present(name)
    }
    disjoint(blocks)
    # the list hangs under the chip, in the window, and what is in it stays in it
    queue_card(page)
    draw(page)
    window = QRectF(0, 0, size[0], size[1])
    popup = queue_popup(screen)
    shell = QRectF(*(float(popup.property(p)) for p in ("x", "y", "width", "height")))
    assert window.adjusted(-1, -1, 1, 1).contains(shell), (shell, window)
    card = listed_rect(queue_card(page))
    inside({"queueCard": card}, shell)
    parts = {
        name: listed_rect(queue_card(page, name))
        for name in (
            "countTag",
            "heldText",
            "continueButton",
            "clearButton",
            "runQueueButton",
            "list",
        )
        if queue_card(page, name).shown()
    }
    assert "countTag" in parts and "list" in parts
    inside(parts, card)
    disjoint(parts)
    for name in ("continueButton", "clearButton", "runQueueButton"):
        if name in parts:
            button = queue_card(page, name)
            assert button.property("implicitWidth") <= button.width() + 2, name
    if state == "queue-held-refused":
        assert {"heldText", "continueButton", "clearButton"} <= parts.keys()
        assert queue_card(page, "heldText").property("text") != ""
    # the form's foot buttons (not shown while the page's run goes) stay whole and apart
    buttons = {
        n: rect_of(page, n)
        for n in ("form.addToQueueButton", "form.addSeriesButton")
        if page.handle(n).shown()
    }
    disjoint(buttons)
    inside_window(screen)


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
