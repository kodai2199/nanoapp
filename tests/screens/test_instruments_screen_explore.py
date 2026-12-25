"""What the exploratory test of the instruments found, on the screen (M5, explore fixes): zeroing can always be left
and says how long it takes, one address per instrument, the words the window owes, banners that go with
their cause, fields that empty, restore, never hide a bound channel or a reading, a reopened instruments close
its sheets.

Items are found through the `InstrumentsScreen` handles; nothing here keeps a wrapper across a wait, key or click.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import ZeroView
from PySide6.QtCore import Qt

from tools.fakes import instruments as instruments_fake
from tests.harness.instruments import InstrumentsScreen, Make, open_add, ready
from tests.bridges_support import until
from tests.screens.test_instruments_screen_leave import (
    at_the_projects,
    sheet,
)
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def calls(screen: InstrumentsScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == name]


def switch(screen: InstrumentsScreen, language: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(language)
    until(lambda: screen.shown.bridges.language.language == language, what="language")
    screen.shown.settle()


def banner(screen: InstrumentsScreen) -> bool:
    return screen.handle("banners.messageBanner").shown()


# --- A.3: zeroing can be left, and says how long it takes ----------------------------------------------


def zeroing(
    make: Make, seconds: float = 12.0
) -> tuple[InstrumentsScreen, threading.Event]:
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.zero_gate = gate
        live.zero_seconds = seconds

    screen = make(instruments_fake.view(), setup=setup)
    until(lambda: screen.instruments.active, what="the instruments")
    screen.shown.settle()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.instruments.closing, what="closing")
    until(lambda: ("zero",) in screen.live.calls, what="the zero started")
    screen.live.fire("zero")  # what the core says when a zero begins
    until(lambda: screen.instruments.zeroing, what="the zero in the view")
    screen.open_at("popups.zeroing")
    screen.wait(screen.handle("popups.zeroing.zeroEstimate").shown, "the estimate")
    return screen, gate


def test_the_zeroing_sheet_says_how_long_and_offers_stay_at_once(
    instruments_screen: Make,
) -> None:
    screen, gate = zeroing(instruments_screen)
    try:
        assert screen.instruments.zeroRemaining == 12
        assert (
            screen.handle("popups.zeroing.zeroEstimate").property("text")
            == "about 12 s"
        )
        assert screen.handle("popups.zeroing.stayButton").property("text") == "Stay"
        assert not screen.handle(
            "popups.zeroing.leaveButton"
        ).shown()  # not before 10 s
        assert not screen.handle("popups.zeroing.retryButton").shown()
        assert screen.handle("popups.zeroing").property("lateAfter") == 10000
        assert "keep going to zero" in screen.handle(
            "popups.zeroing.waitingExplanation"
        ).property("text")
        until(
            lambda: screen.focus_name() == "stayButton",
            what="the focus on Stay",
        )
        screen.key(Qt.Key.Key_Escape)  # still cannot be dismissed
        assert sheet(screen).property("opened") is True and screen.instruments.closing
    finally:
        gate.set()


def test_leave_anyway_comes_after_the_wait_and_leaves_the_project(
    instruments_screen: Make,
) -> None:
    screen, gate = zeroing(instruments_screen)
    try:
        screen.handle("popups.zeroing").setProperty(
            "lateAfter", 1
        )  # the 10 s, made short
        screen.wait(
            lambda: screen.handle("popups.zeroing.leaveButton").shown(), "Leave anyway"
        )
        screen.shown.settle()  # the button is laid out where it is clicked
        assert (
            screen.handle("popups.zeroing.leaveButton").property("text")
            == "Leave anyway"
        )
        assert (
            screen.handle("popups.zeroing.leaveButton").property("variant") == "danger"
        )
        assert "taking long" in screen.handle(
            "popups.zeroing.waitingExplanation"
        ).property("text")
        screen.shown.click(screen.handle("popups.zeroing.leaveButton"))
        until(lambda: at_the_projects(screen), what="the projects")
        until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
        assert screen.live.closed.is_set()
        assert screen.shown.warnings == []
    finally:
        gate.set()


def test_stay_goes_back_to_the_instruments_where_the_zero_goes_on(
    instruments_screen: Make,
) -> None:
    screen, gate = zeroing(instruments_screen)
    try:
        screen.shown.click(screen.handle("popups.zeroing.stayButton"))
        until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
        screen.to_instruments()
        assert not screen.instruments.closing and screen.instruments.active
        assert not at_the_projects(screen) and count_close(screen) == 0
        assert screen.instruments.zeroing and screen.instruments.zeroRemaining == 12
        assert (
            screen.handle("header.zeroButton").property("text") == "To 0 V · about 12 s"
        )
        assert screen.handle("header.zeroButton").property("enabled") is False
        gate.set()
        until(lambda: not screen.instruments.zeroing, what="the zero ending")
        assert (
            screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"
        )
        assert screen.shown.warnings == []
    finally:
        gate.set()


def count_close(screen: InstrumentsScreen) -> int:
    return len(calls(screen, "close"))


# --- B: one address, one instrument --------------------------------------------------------------------


# --- C2: an instrument that is back with an output up ---------------------------------------------------


def test_the_banner_for_an_instrument_that_is_back_says_what_to_do_and_offers_it(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.not_safe_view())
    assert "is back" not in screen.handle("banners.notSafeMessage").property("text")
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "Try again"
    )
    back = instruments_fake.back_view()
    unknown = replace(back.zero.not_safe[0], value=None)
    screen.show(replace(back, zero=replace(back.zero, not_safe=(unknown,))))
    assert "is back" in screen.handle("banners.notSafeMessage").property("text")
    screen.show(back)
    assert (
        screen.handle("banners.notSafeMessage").property("text")
        == "smu1 is back. Bring outputs to zero to clear this."
    )
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "All outputs to 0 V"
    )
    screen.shown.click(screen.handle("banners.notSafeMessage.actionButton"))
    until(lambda: ("zero",) in screen.live.calls, what="the zero")
    screen.show(instruments_fake.view())  # the zero succeeded: it clears
    assert not screen.handle("banners.notSafeMessage").shown()


# --- C3: one word per state -----------------------------------------------------------------------------


# --- C4: the refusal banner ----------------------------------------------------------------------------


def zero_running_view() -> Any:
    return instruments_fake.view(zero=ZeroView("running"))


@pytest.mark.parametrize(
    ("code", "facts", "start", "end"),
    [
        ("busy", {"name": "gate"}, zero_running_view, instruments_fake.view),
    ],
)
def test_the_banner_goes_when_the_thing_it_waits_for_is_over(
    instruments_screen: Make, code: str, facts: dict[str, Any], start: Any, end: Any
) -> None:
    screen = ready(instruments_screen, start())
    screen.live.refuse["disconnect"] = Refused(Problem(code, facts))
    screen.instruments.disconnectInstrument("smu1")
    until(lambda: banner(screen), what="the banner")
    screen.show(end())
    until(lambda: not banner(screen), what="the banner to go with its cause")


# --- D5: a reopened instruments close its sheets ----------------------------------------------------------------


def in_the_instruments(screen: InstrumentsScreen) -> bool:
    item = screen.shown.focus_item()
    return item is not None and screen.handle("").contains(item)


def test_turning_simulated_instruments_off_closes_the_add_sheet_first(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    open_add(screen)
    assert screen.handle("popups.addSheet").property("opened") is True
    screen.shown.bridges.settings.setShowSimulated(False)
    until(
        lambda: not screen.handle("popups.addSheet").property("visible"),
        what="the sheet closed",
    )
    screen.wait(lambda: in_the_instruments(screen), "the focus on the instruments")
    assert screen.shown.warnings == []


# --- the words of the two reasons a close can fail ------------------------------------------------------
