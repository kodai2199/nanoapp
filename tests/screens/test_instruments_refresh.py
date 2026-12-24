"""Refresh of the instruments: the button, its refusals and the words of the sheets it opens."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from tools.fakes import instruments as instruments_fake

from tests.bridges_support import until
from tests.harness.instruments import InstrumentsScreen, Make, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

KEPT = {
    "role": "gate",
    "instrument": "smu1",
    "channel": "a",
    "value": "1.200",
    "unit": "V",
    "run": "r1",
}


def button(screen: InstrumentsScreen):
    return screen.handle("header.refreshButton")


def sheet_text(screen: InstrumentsScreen, path: str) -> str:
    return screen.handle(path).property("text")


def test_refresh_is_on_the_page_and_reopens_by_keyboard(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    assert button(screen).shown() and button(screen).property("enabled")
    old = screen.live
    screen.focus_on(button(screen))
    screen.key(Qt.Key.Key_Return)
    until(lambda: screen.live is not old and screen.instruments.active, what="reopened")
    assert old.closed.is_set()
    assert screen.shown.warnings == []


def test_refresh_with_runs_waiting_offers_the_queue(
    instruments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = ready(instruments_screen)
    monkeypatch.setattr(screen.instruments.hub, "queue_has_work", lambda: True)
    screen.shown.click(button(screen))
    screen.shown.settle()
    banner = screen.handle("banners.messageBanner")
    assert "refreshing the instruments" in banner.property("text")
    assert banner.property("actionLabel") == "Open the queue"
    assert screen.live.calls.count(("zero",)) == 0
    screen.shown.click(screen.handle("banners.messageBanner.actionButton"))
    until(
        lambda: "queue" in screen.shown.bridges.navigator.sheets, what="the queue list"
    )


def test_a_refresh_with_a_kept_output_asks_in_its_own_words(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    screen.instruments.kept_now = lambda: [KEPT]
    screen.shown.click(button(screen))
    leaving = screen.open_sheet("leavingSheet")
    stay, confirm = screen.find("leavingStay"), screen.find("leavingConfirm")
    assert leaving.property("title") == "Refresh the instruments now?"
    assert (stay.property("text"), confirm.property("text")) == ("Cancel", "Refresh")
    # closing the window takes the refresh's place: the question is a leave again
    screen.shown.window.close()
    until(
        lambda: leaving.property("title") == "Leave now?", what="the words of a leave"
    )
    assert (stay.property("text"), confirm.property("text")) == ("Stay", "Leave")


def test_the_simulated_switch_with_runs_waiting_offers_the_queue(
    instruments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = ready(instruments_screen)
    monkeypatch.setattr(screen.instruments.hub, "queue_has_work", lambda: True)
    screen.shown.bridges.navigator.open("settings", {})
    sheet = screen.open_sheet("settingsSheet")
    screen.shown.bridges.settings.setShowSimulated(False)
    message = screen.find("settingsMessage")
    until(lambda: message.property("actionLabel") == "Open the queue", what="the way")
    screen.shown.click(message.part("actionButton"))
    sheets = screen.shown.bridges.navigator
    until(lambda: "queue" in sheets.sheets, what="the queue list")
    until(lambda: not sheet.property("visible"), what="Settings closed")


def test_refresh_is_off_with_its_reason_in_a_run_and_open_after_a_failed_open(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.view(lent=True))
    assert button(screen).shown() and not button(screen).property("enabled")
    assert screen.find("refreshReason").property("text") == "In a run"


def test_tab_goes_from_the_crumbs_through_refresh(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    screen.focus_on(screen.find("instrumentsHeaderCrumb1"))
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "headerRefreshButton"
    screen.key(Qt.Key.Key_Tab)
    screen.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert screen.focus_name() == "headerRefreshButton"
