"""The instruments' usability (M6 words, step 4b): the zero button says why it is off, and the header buttons
never cut their text."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.harness.instruments import Make, ready
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


# --- U20: zero button and readings -------------------------------------------------------------
def test_the_zero_reason_shows_on_hover_of_the_off_button(
    instruments_screen: Make,
) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    screen = ready(instruments_screen, instruments_fake.empty_view())
    button = screen.handle("header.zeroButton")
    centre = button.item().mapToScene(button.item().boundingRect().center()).toPoint()
    QTest.mouseMove(screen.shown.window, QPoint(0, 0))
    QTest.mouseMove(screen.shown.window, centre)
    screen.wait(
        lambda: screen.handle("header.zeroReason").property("visible"),
        "the reason on hover",
    )


# --- the header's buttons never elide ----------------------------------------------------------
@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("width", [960, 1120, 1400])
@pytest.mark.parametrize(
    "make_view",
    [
        instruments_fake.empty_view,
        instruments_fake.attention_view,
        instruments_fake.view,
    ],
)
def test_the_header_buttons_keep_their_whole_text(
    instruments_screen: Make, code: str, width: int, make_view: Callable[[], Any]
) -> None:
    from tests.screens.test_instruments_screen import language

    screen = ready(instruments_screen, make_view())
    language(screen, code)
    window = screen.shown.window
    window.resize(width, 700)
    screen.shown.wait_until(lambda: window.width() == width, "the width")
    screen.shown.settle()
    window.grabWindow()
    shown = [
        p
        for p in ("header.zeroButton", "header.mainButton")
        if screen.handle(p).shown()
    ]
    assert shown
    for name in shown:
        button = screen.visible(name)
        assert button.width() >= button.property("implicitWidth") - 1, name
        right = button.item().mapToScene(button.item().boundingRect().topRight()).x()
        assert right <= width, name
    assert screen.shown.warnings == []
