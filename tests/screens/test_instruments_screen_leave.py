"""Leaving the instruments: the zeroing sheet, a stuck close and every way out (M5 step 7, test 8)."""

from __future__ import annotations

import threading
from typing import Any

from PySide6.QtCore import Qt

from tools.fakes import instruments as instruments_fake
from tests.harness.instruments import InstrumentsScreen, Make
from tests.bridges_support import until
from tests.harness.items import walk

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def gated(
    make: Make, view: Any = None, stuck: bool = False
) -> tuple[InstrumentsScreen, threading.Event]:
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.zero_gate = gate
        if stuck:
            live.zero_not_safe = instruments_fake.stuck_notes()

    screen = make(view if view is not None else instruments_fake.view(), setup=setup)
    until(lambda: screen.instruments.active, what="the instruments")
    screen.shown.settle()
    return screen, gate


def sheet(screen: InstrumentsScreen) -> Any:
    return screen.handle("popups.zeroing")


def rows(screen: InstrumentsScreen) -> list[str]:
    """The text of each channel the sheet lists."""
    return [
        text for r in screen.shown_in("popups.zeroing.zeroingRows") for text in _dots(r)
    ]


def _dots(handle: Any) -> list[str]:
    """The status text of every status dot below `handle`."""
    return [
        d.property("text")
        for d in walk(handle.item(), "the dots of a zeroing row")
        if d.property("status") is not None
    ]


def at_the_projects(screen: InstrumentsScreen) -> bool:
    return screen.shown.bridges.shell.project == ""


def test_esc_shows_the_sheet_while_the_outputs_go_to_zero_and_nothing_dismisses_it(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.instruments.closing, what="closing")
    screen.open_at("popups.zeroing")
    assert sheet(screen).property("title") == "Bringing outputs to zero…"
    assert sorted(rows(screen)) == ["back gate", "drain"]
    for key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Tab):
        screen.key(key)
    assert sheet(screen).property("opened") is True
    assert screen.shown.bridges.shell.project != ""
    assert screen.handle("shell.statusLine").property("hints").toVariant() == []
    gate.set()
    until(lambda: at_the_projects(screen), what="the projects")
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert screen.live.closed.is_set()
    assert screen.live.calls.index(("zero",)) < screen.live.calls.index(("close",))
    until(lambda: screen.shown.focus_item() is not None, what="a focus")
    assert screen.shown.warnings == []


def test_a_window_close_request_shows_the_sheet_and_closes_after(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    window = screen.shown.window
    assert window.close() is False
    assert window.isVisible()
    screen.open_at("popups.zeroing")
    gate.set()
    until(lambda: not window.isVisible(), what="the window closing")
    assert screen.live.closed.is_set()


# --- the zero leaves channels not safe: the instruments stay open and connected -------------------------------


def stuck(screen: InstrumentsScreen, gate: threading.Event) -> None:
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.instruments.closing, what="closing")
    gate.set()
    until(
        lambda: screen.instruments.stuck and not screen.instruments.closing,
        what="stuck",
    )
    screen.open_at("popups.zeroing")
    until(
        lambda: (
            screen.shown.focus_item() == screen.handle("popups.zeroing.retryButton")
        ),
        what="Try again focused",
    )


def count(screen: InstrumentsScreen, name: str) -> int:
    return len([c for c in screen.live.calls if c[0] == name])


def test_a_stuck_zero_turns_the_sheet_red_lists_the_channels_and_offers_three_ways_on(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen, stuck=True)
    stuck(screen, gate)
    assert sheet(screen).property("opened") is True
    assert sheet(screen).property("stuck") is True
    assert sheet(screen).property("title") == "Some outputs are not at zero"
    assert screen.shown.bridges.shell.project != ""  # nothing changed
    shown = rows(screen)
    assert shown == [
        "smu1 was lost with gate at 2.000 V: check the instrument",
        "drain could not be brought to zero: failed",
    ]
    assert [r["role"] for r in screen.instruments.notSafe] == ["gate", "drain"]
    # Still open and connected: nothing was closed or released.
    assert screen.instruments.active and count(screen, "close") == 0
    assert "still connected" in screen.handle(
        "popups.zeroing.stuckExplanation"
    ).property("text")
    assert screen.handle("popups.zeroing.retryButton").property("text") == "Try again"
    assert screen.handle("popups.zeroing.stayButton").property("text") == "Stay"
    assert (
        screen.handle("popups.zeroing.leaveButton").property("text") == "Leave anyway"
    )
    assert screen.handle("popups.zeroing.leaveButton").property("variant") == "danger"
    assert screen.shown.warnings == []


def test_try_again_zeroes_again_and_leaves_when_the_outputs_are_safe(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen, stuck=True)
    stuck(screen, gate)
    assert count(screen, "zero") == 1
    screen.live.zero_not_safe = ()
    screen.key(Qt.Key.Key_Return)  # Try again has the focus
    until(lambda: at_the_projects(screen), what="the projects")
    assert count(screen, "zero") == 2 and count(screen, "close") == 1
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")


def test_try_again_that_fails_again_stays_stuck_and_the_instruments_open(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen, stuck=True)
    stuck(screen, gate)
    screen.key(Qt.Key.Key_Return)
    until(lambda: count(screen, "zero") == 2, what="a second zero")
    until(
        lambda: screen.instruments.stuck and not screen.instruments.closing,
        what="stuck again",
    )
    assert sheet(screen).property("stuck") is True and not at_the_projects(screen)
    assert count(screen, "close") == 0 and screen.instruments.active
    until(
        lambda: (
            screen.shown.focus_item() == screen.handle("popups.zeroing.retryButton")
        ),
        what="focus",
    )


def test_leave_anyway_closes_the_instruments_and_leaves(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen, stuck=True)
    stuck(screen, gate)
    screen.shown.click(screen.handle("popups.zeroing.leaveButton"))
    until(lambda: at_the_projects(screen), what="the projects")
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert count(screen, "close") == 1 and screen.live.closed.is_set()
    assert screen.shown.warnings == []


def test_stay_goes_back_to_the_same_open_instruments_and_loses_nothing(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen, stuck=True)
    stuck(screen, gate)
    screen.shown.click(screen.handle("popups.zeroing.stayButton"))
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert not at_the_projects(screen) and screen.instruments.active
    assert not screen.instruments.stuck and not screen.instruments.opening
    assert len(screen.fake.made) == 1 and count(screen, "close") == 0
    assert [i["name"] for i in screen.instruments.instruments] == ["smu1"]
    screen.to_instruments()
    until(lambda: screen.shown.focus_item() is not None, what="a focus")
    # The channels are still not safe, and the instruments say so where the user works.
    until(lambda: screen.handle("banners.notSafeMessage").shown(), what="the banner")
    # The user can leave again later, and it tries the zero again.
    screen.live.zero_not_safe = ()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: at_the_projects(screen), what="the projects")
    assert count(screen, "zero") == 2 and count(screen, "close") == 1


def test_a_close_that_fails_after_a_clean_zero_leaves_and_says_so_on_the_next_screen(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    screen.live.not_safe = instruments_fake.stuck_notes()
    gate.set()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: at_the_projects(screen), what="the projects")
    until(screen.handle("shell.start.startMessage").shown, what="the message")
    text = screen.handle("shell.start.startMessage").property("text")
    assert "Check the instruments" in text and "gate smu1 · a" in text
    assert "drain smu1 · b" in text
    assert screen.shown.warnings == []


def test_a_reload_that_is_stuck_offers_no_leave_anyway(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen, stuck=True)
    screen.instruments.reload()
    gate.set()
    until(lambda: screen.instruments.stuck, what="stuck")
    screen.shown.settle()
    assert screen.handle("popups.zeroing.retryButton").shown()
    assert screen.handle("popups.zeroing.stayButton").property("text") == "Cancel"
    assert not screen.handle("popups.zeroing.leaveButton").shown()
    assert screen.handle("popups.zeroing.stuckExplanation").property("text") == (
        "Nothing was reconnected. Connect the instrument again and bring its output "
        "to zero, then try again."
    )
    assert screen.shown.warnings == []


def test_a_slow_zero_of_a_reload_offers_no_leave_anyway(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    sheet(screen).setProperty("lateAfter", 0)
    screen.instruments.reload()
    until(lambda: count(screen, "zero"), what="the zero")
    screen.live.fire()  # the view now says the zero runs
    until(lambda: sheet(screen).property("late"), what="late")
    assert screen.handle("popups.zeroing.stayButton").shown()
    assert not screen.handle("popups.zeroing.leaveButton").shown()
    text = screen.handle("popups.zeroing.waitingExplanation").property("text")
    assert "Leave anyway" not in text and "“Cancel”" in text
    gate.set()


def test_a_reconnect_that_could_not_close_cleanly_says_so_in_the_project_until_read(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    screen.live.not_safe = instruments_fake.stuck_notes()
    gate.set()
    old = screen.live
    screen.instruments.reload()
    until(lambda: screen.live is not old and screen.instruments.active, what="reopened")
    screen.shown.settle()
    banner = screen.handle("shell.leftBanner")
    assert banner.shown() and "gate" in banner.property("text")
    screen.shown.bridges.shell.setSection("overview")
    screen.shown.settle()
    assert banner.shown()
    until(lambda: not sheet(screen).property("visible"), what="the sheet gone")
    screen.shown.click(screen.handle("shell.leftBanner.actionButton"))
    screen.shown.settle()
    assert not banner.shown()


def test_a_zero_waiting_to_connect_says_so_and_can_be_left_at_once(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    screen.live.zero_waiting = ("smu2",)
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.instruments.closing, what="closing")
    screen.open_at("popups.zeroing")
    until(lambda: screen.live.called("zero"), what="the zero")
    screen.live.fire("zero")
    label = screen.handle("popups.zeroing.awaitedLabel")
    until(lambda: label.shown(), what="what is waited for")
    assert "Waiting for smu2 to connect" in label.property("text")
    screen.shown.click(screen.handle("popups.zeroing.leaveButton"))  # at once
    until(lambda: at_the_projects(screen), what="the projects")
    assert screen.live.waited is False
    gate.set()


def test_once_the_instruments_are_let_go_no_button_is_left_to_press(
    instruments_screen: Make,
) -> None:
    screen, gate = gated(instruments_screen)
    screen.live.close_gate = hold = threading.Event()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    screen.open_at("popups.zeroing")
    until(lambda: screen.live.called("zero"), what="the zero")
    screen.live.fire("zero")
    until(lambda: screen.instruments.zeroing, what="zeroing")
    sheet(screen).setProperty("late", True)
    leave = screen.handle("popups.zeroing.leaveButton")
    screen.shown.click(leave)
    until(lambda: screen.live.closing.is_set(), what="closing")
    assert screen.instruments.closing and screen.instruments.zeroing  # still on its way
    until(lambda: not leave.shown(), what="no dead Leave anyway")
    assert not screen.handle("popups.zeroing.stayButton").shown()
    # with nothing to press, the sheet still says what is going on
    says = screen.handle("popups.zeroing.introLabel").property("text")
    assert says == "NanoApp is letting go of the instruments."
    hold.set()
    gate.set()
    until(lambda: at_the_projects(screen), what="the projects")
