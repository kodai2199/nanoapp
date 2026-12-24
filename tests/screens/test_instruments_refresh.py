"""Refresh of the instruments: the button, its refusals and the words of the sheets it opens."""

from __future__ import annotations

from typing import Any

import pytest
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication
from tools.fakes import instruments as instruments_fake
from tools.fakes import run as run_fake

from nanoapp.bridges.base import said

from tests.bridges_support import until
from tests.harness.experiments import Make as MakeExperiments
from tests.harness.experiments import offer
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.harness.page import FORM, open_page
from tests.screens.test_experiment_page import LISTED

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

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


def test_the_settings_refusal_stays_on_settings(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    screen.shown.bridges.settings.reopen_refusal = lambda: "runs-waiting"
    screen.shown.bridges.navigator.open("settings", {})
    screen.open_sheet("settingsSheet")
    screen.shown.bridges.settings.setShowSimulated(False)
    screen.shown.settle()
    assert screen.find("settingsMessage").property("visible")
    assert not screen.handle("banners.messageBanner").shown()
    assert screen.shown.window.property("message") == ""


@pytest.mark.parametrize("cause", ["queue", "lent"])
def test_a_refusal_for_a_run_goes_when_the_run_has_gone(
    instruments_screen: Make, monkeypatch: pytest.MonkeyPatch, cause: str
) -> None:
    screen = ready(instruments_screen)
    queue = screen.shown.bridges.queue
    if cause == "queue":
        queue.assign(on=True)
    else:
        screen.instruments.assign(lent=True)
    screen.shown.bridges.instruments.refusedProblem.emit(
        "reload", said(Problem("in-run"))
    )
    screen.shown.settle()
    banner = screen.handle("banners.messageBanner")
    assert banner.shown()
    if cause == "queue":
        queue.assign(on=False)
    else:
        screen.instruments.assign(lent=False)
    screen.shown.settle()
    assert not banner.shown()


def test_tab_from_refresh_goes_on_with_nothing_to_zero(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    screen.instruments.assign(canZero=False)
    screen.shown.settle()
    screen.focus_on(button(screen))
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "experimentsButton"
    screen.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert screen.focus_name() == "headerRefreshButton"


def test_refresh_is_off_with_its_reason_in_a_run(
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


@pytest.mark.parametrize(
    ("code", "action"),
    [("driver-replaced", "Go to the instruments"), ("form-outdated", "Open")],
)
def test_a_form_that_cannot_start_has_its_way_out(
    experiments_screen: MakeExperiments,
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    action: str,
) -> None:
    check = run_fake.StillControl.check

    def blocked_check(self: Any, request: Any) -> Any:
        values, problems, blockers = check(self, request)
        return values, problems, [*blockers, Problem(code, {"plugin": "p"})]

    monkeypatch.setattr(run_fake.StillControl, "check", blocked_check)
    screen = experiments_screen(LISTED, real_open=True)
    page = open_page(screen, FORM.ref)
    opened = []
    screen.shown.bridges.experiments.done.connect(lambda *said: opened.append(said))
    button_ = page.visible("header.startAction")
    assert button_.property("text") == action
    assert page.visible("header.startLine")
    screen.click(button_)
    where = "instruments" if code == "driver-replaced" else "experiments"
    assert screen.shown.bridges.shell.section == where
    # opened anew, not only the page shown: that is what cures a stale form
    assert opened == ([("open", FORM.ref)] if code == "form-outdated" else [])


def test_a_plugin_being_read_is_not_shown_as_broken(
    experiments_screen: MakeExperiments,
) -> None:
    reading = Problem("plugin-reading", {"plugin": "iv"})
    screen = experiments_screen((offer("IV", problem=reading),))
    card = screen.card(0)
    assert card.property("statusText") == "Reading…"
    assert (card.property("tag"), card.property("actionText")) == ("", "")
    assert card.property("problem") == ""  # no red card
    assert "still being read" in card.part("rolesLabel").property("text")


def test_a_plugin_being_read_is_not_counted_and_enter_says_so(
    experiments_screen: MakeExperiments,
) -> None:
    reading = Problem("plugin-reading", {"plugin": "iv"})
    broken = Problem("manifest", {"reason": "x"})
    screen = experiments_screen(
        (offer("IV", problem=reading), offer("Bad", problem=broken)), real_open=True
    )
    line = screen.find("experimentsHeader").property("subtitle")
    assert line == "0 experiments found · 1 plugin cannot be read"
    refused: list = []
    screen.shown.bridges.experiments.refusedProblem.connect(
        lambda action, problem: refused.append(problem["code"])
    )
    screen.shown.bridges.experiments.open("iv:iv:iv")
    assert refused == ["plugin-reading"]


def test_an_sdk_too_old_gives_its_lines_to_copy_by_key(
    experiments_screen: MakeExperiments,
) -> None:
    lines = "requires = 1  # [a]\nrequires = 2  # [b]"
    old = offer("IV", problem=Problem("sdk-old", {"lines": lines}))
    screen = experiments_screen((old,))
    card = screen.card(0)
    screen.focus_on(screen.find("experimentGrid"))
    assert not card.part("copyButton").shown()
    screen.key(Qt.Key.Key_D)
    assert card.part("copyButton").shown()
    assert not card.part("faultLabel").property("truncated")
    QGuiApplication.clipboard().clear()
    screen.key(Qt.Key.Key_C)
    assert QGuiApplication.clipboard().text() == lines


def test_the_opening_says_what_is_prepared(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    screen.instruments.assign(opening=True, openingProgress={"step": "resolving"})
    screen.shown.settle()
    line = screen.find("openingPreparing")
    assert line.property("visible") and line.property("text").startswith("Preparing…")
    screen.instruments.assign(opening=False)
    assert not line.property("visible")


def test_refresh_tries_an_open_that_failed_again(instruments_screen: Make) -> None:
    tried = []

    def fails_once(live: Any) -> None:
        opens = live.open

        def open_() -> None:
            tried.append(1)
            if len(tried) == 1:
                raise OSError("no bus")
            opens()

        live.open = open_

    screen = instruments_screen(setup=fails_once)
    until(lambda: tried and not screen.instruments.opening, what="the failed open")
    screen.shown.settle()
    assert not screen.instruments.active and button(screen).property("enabled")
    screen.shown.click(button(screen))
    until(lambda: screen.instruments.active, what="opened")


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("width", [1024, 1120])
# runs waiting put the queue chip there; a zero makes its button say how long (the two
# together still do not fit: open)
@pytest.mark.parametrize(("waiting", "zeroing"), [(0, False), (3, False), (0, True)])
def test_nothing_beside_the_title_is_under_a_button(
    instruments_screen: Make, width: int, language: str, waiting: int, zeroing: bool
) -> None:
    screen = ready(instruments_screen)
    screen.shown.bridges.language.setLanguage(language)
    screen.shown.window.resize(width, 768)
    screen.shown.settle()
    screen.shown.bridges.queue.assign(waiting=waiting)
    screen.instruments.assign(zeroing=zeroing, zeroRemaining=75 if zeroing else -1)
    screen.shown.settle()
    screen.shown.window.grabWindow()
    screen.shown.settle()
    said_beside = [screen.find("instrumentCounts")] + [
        chip.item() for chip in screen.items("queueChip")
    ]
    assert len(said_beside) == 1 + bool(waiting)
    actions = screen.find("experimentsButton").parentItem().childItems()
    assert len(actions) == 3
    for item in [one for one in said_beside if one.isVisible()]:
        for action in actions:
            assert not _scene(item).intersects(_scene(action)), (item, action)


def _scene(item: Any) -> QRectF:
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
