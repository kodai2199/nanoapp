"""Where the focus goes when a run ends (M6 step 9): the decision is taken once, when the
run ends, while Pause and Stop are still there. On the fake's states; the form's check is
held shut (`gate`) to say "Start is not possible yet" without a sleep."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from PySide6.QtCore import QMetaObject, Qt

from nanoapp.bridges.run import check as check_module
from tests.bridges_support import until
from tests.harness.page import PageScreen, go, open_run, ready_other
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_belongs import other_page

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

PARK = "exportButton"  # the first result action: where the focus waits


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> Iterator[threading.Event]:
    """The form's check waits for this event (open at first; `end_without_start` shuts it):
    shut, `canStart` stays false after an ending."""
    opened = threading.Event()
    opened.set()
    real = check_module._check_form

    def check(*args: Any) -> Any:
        opened.wait(20)
        return real(*args)

    monkeypatch.setattr(check_module, "_check_form", check)
    yield opened
    opened.set()


def where(page: PageScreen) -> str:
    return page.screen.shown.focus_names()[0]


def end_without_start(
    page: PageScreen, gate: threading.Event, state: str = "done"
) -> None:
    """The run ends while Start is still off (the check is out)."""
    page.run._check.form_ok = False
    gate.clear()
    go(page, state)
    assert not page.run.canStart


def allow(page: PageScreen, gate: threading.Event) -> None:
    gate.set()
    until(lambda: page.run.canStart, what="Start possible again")
    page.screen.shown.settle()


HANDLES = {
    "stopButton": "header.stopButton",
    "pauseButton": "header.pauseButton",
    "exportButton": "side.exportButton",
    "addSeriesButton": "form.addSeriesButton",
    "addToQueueButton": "form.addToQueueButton",
    "runNotesInput": "details.notesField.field",
    "experimentsRow": "shell.nav.experimentsRow",
}


def focus(page: PageScreen, name: str) -> None:
    page.screen.focus_on(page.visible(HANDLES[name]))
    assert where(page) == name


@pytest.mark.parametrize("button", ["stopButton", "pauseButton"])
def test_focus_on_a_run_button_goes_to_start_at_once(
    experiments_screen: Make, button: str
) -> None:
    page = open_run(
        experiments_screen, "paused" if button == "pauseButton" else "running"
    )
    focus(page, button)
    go(page, "done")
    # Start is possible once the form's check is back; before that the focus may wait on Export.
    until(lambda: page.run.canStart, what="Start possible")
    page.screen.shown.settle()
    assert where(page) == "startButton"


@pytest.mark.parametrize("button", ["stopButton", "pauseButton"])
def test_focus_waits_on_the_first_action_until_start_is_possible(
    experiments_screen: Make, gate: threading.Event, button: str
) -> None:
    page = open_run(
        experiments_screen, "paused" if button == "pauseButton" else "running"
    )
    focus(page, button)
    end_without_start(page, gate)
    assert where(page) == PARK
    page.screen.shown.tab()
    assert where(page) != PARK  # Tab moves on from it: it is a usable item
    focus(page, PARK)
    allow(page, gate)
    assert where(page) == "startButton"


def test_a_person_who_tabs_away_while_waiting_keeps_the_place(
    experiments_screen: Make, gate: threading.Event
) -> None:
    page = open_run(experiments_screen, "running")
    focus(page, "stopButton")
    end_without_start(page, gate)
    assert where(page) == PARK
    page.screen.shown.tab()
    elsewhere = where(page)
    assert elsewhere not in (PARK, "startButton")
    allow(page, gate)
    assert where(page) == elsewhere


def test_the_notes_keep_the_focus_through_the_ending(
    experiments_screen: Make, gate: threading.Event
) -> None:
    page = open_run(experiments_screen, "running")
    focus(page, "runNotesInput")
    end_without_start(page, gate)
    assert where(page) == "runNotesInput"
    allow(page, gate)
    assert where(page) == "runNotesInput"


def test_the_side_bar_keeps_the_focus_through_the_ending(
    experiments_screen: Make, gate: threading.Event
) -> None:
    page = open_run(experiments_screen, "running")
    focus(page, "experimentsRow")
    end_without_start(page, gate)
    assert where(page) == "experimentsRow"
    allow(page, gate)
    assert where(page) == "experimentsRow"


def test_when_it_is_not_safe_the_focus_stays_on_the_first_action_and_tab_walks_on(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    focus(page, "stopButton")
    go(page, "notsafe")
    assert not page.run.canStart
    assert where(page) == PARK
    page.screen.shown.settle()
    assert where(page) == PARK
    seen = {PARK}
    for _ in range(6):
        page.screen.shown.tab()
        seen.add(where(page))
    assert len(seen) > 3 and "startButton" not in seen


def test_the_gap_between_two_runs_of_the_queue_gives_the_focus_back_to_stop(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    assert page.screen.shown.bridges.queue.on
    focus(page, "stopButton")
    go(page, "done")
    assert page.present("header.startButton") == []
    assert where(page) == PARK
    go(page, "running")
    assert where(page) == "stopButton"


def test_the_window_settling_again_never_moves_the_focus_to_a_field(
    experiments_screen: Make, gate: threading.Event
) -> None:
    page = open_run(experiments_screen, "running")
    focus(page, "stopButton")
    end_without_start(page, gate)
    shown = page.screen.shown

    def settle() -> None:
        QMetaObject.invokeMethod(shown.window, "settle")
        shown.settle()

    for _ in range(50):
        settle()
        assert where(page) == PARK
    allow(page, gate)
    assert where(page) == "startButton"
    for _ in range(50):
        settle()
        assert where(page) == "startButton"


def settle_late(page: PageScreen) -> None:
    """The window's own `settle` net arrives late, after the page set its focus."""
    shown = page.screen.shown
    QMetaObject.invokeMethod(shown.window, "focusMain")
    shown.settle()


def test_a_late_window_focus_during_a_run_never_lands_in_a_parameter(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    focus(page, "stopButton")
    values = dict(page.run.values)
    settle_late(page)
    assert where(page) == "stopButton"
    go(page, "done")
    until(lambda: page.run.canStart, what="Start possible")
    page.screen.shown.settle()
    assert where(page) == "startButton"
    assert "parameterInput" not in page.screen.shown.focus_names()
    page.screen.shown.key(Qt.Key.Key_3)
    until(lambda: page.screen.shown.bridges.shell.section == "runs", what="Runs")
    assert dict(page.run.values) == values


def test_a_late_window_focus_in_the_queue_gap_never_lands_in_a_parameter(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    focus(page, "stopButton")
    values = dict(page.run.values)
    go(page, "done")
    settle_late(page)
    assert where(page) == PARK
    go(page, "running")
    assert where(page) == "stopButton"
    settle_late(page)
    assert where(page) == "stopButton"
    go(page, "done")
    assert "parameterInput" not in page.screen.shown.focus_names()
    page.screen.shown.key(Qt.Key.Key_3)
    until(lambda: page.screen.shown.bridges.shell.section == "runs", what="Runs")
    assert dict(page.run.values) == values


@pytest.mark.parametrize("state", ["running", "queue", "gap"])
def test_the_page_of_another_experiment_opens_on_its_first_field(
    experiments_screen: Make, state: str
) -> None:
    """Start can be off there too (a run goes elsewhere, or the queue is on between two runs), but that is not this
    page's own queue gap: its first field takes the focus, and nothing waits for Start."""
    page = open_run(experiments_screen, "running" if state == "running" else "queue")
    if (
        state == "gap"
    ):  # the queue is on between two runs, and another experiment's page is shown
        go(page, "done")
    else:
        ready_other(page)
    other = other_page(page)
    settle_late(other)  # the window's rule of the focus: the main item of the page
    assert where(other) == "parameterInput"
    assert not other.visible("").property("focusPending")


@pytest.mark.parametrize("button", ["addSeriesButton", "addToQueueButton"])
def test_a_run_that_starts_with_the_focus_on_a_queue_action_takes_it_to_stop(
    experiments_screen: Make, button: str
) -> None:
    page = open_run(experiments_screen, "queue")
    go(page, "done")
    assert where(page) != button
    # the order that keys give only by chance: a queue action holds the focus as the next run starts
    focus(page, button)
    go(page, "running")
    assert where(page) == "stopButton"
    go(page, "done")
    assert where(page) == PARK
