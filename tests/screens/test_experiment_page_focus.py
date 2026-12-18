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
from tests.harness.page import PageScreen, foot_row, go, open_run, ready_other, unfold
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_belongs import other_page

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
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


def test_the_notes_keep_the_focus_through_the_ending(
    experiments_screen: Make, gate: threading.Event
) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    focus(page, "runNotesInput")
    end_without_start(page, gate)
    assert where(page) == "runNotesInput"
    allow(page, gate)
    assert where(page) == "runNotesInput"


def test_the_gap_between_two_runs_of_the_queue_gives_the_focus_back_to_stop(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    assert page.screen.shown.bridges.queue.on
    focus(page, "stopButton")
    go(page, "done")
    assert page.present("form.startButton") == []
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


# Keyboard reach: what follows the plot on the page (the sidebar's foot is Tab's next stop only after it)


def walk(page: PageScreen, start: Any, key: Qt.Key, steps: int) -> list[str]:
    """The names of the items the focus visits, `steps` presses of `key` from `start`."""
    shown = page.screen.shown
    page.screen.focus_on(start)
    shown.settle()
    seen = []
    for _ in range(steps):
        shown.key(key)
        shown.settle()
        seen.append(shown.focus_name())
    return seen


def test_tab_from_the_plot_goes_on_to_the_foot_while_there_is_no_log(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form")
    assert not page.handle("logCard").property("visible")
    assert walk(page, page.visible("side.plotCard.plotItem"), Qt.Key.Key_Tab, 1) == [
        "settingsRow"
    ]
    assert walk(page, foot_row(page.screen), Qt.Key.Key_Backtab, 1)[0] == "runPlot"


@pytest.mark.parametrize("state", ["running", "done"])
def test_tab_from_the_plot_goes_through_the_log_to_the_foot_and_back(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    assert page.handle("logCard").property("visible")
    plot = page.visible("side.plotCard.plotItem")
    assert walk(page, plot, Qt.Key.Key_Tab, 3) == [
        "lines",
        "onlyProblems",
        "settingsRow",
    ]
    foot = foot_row(page.screen)
    assert walk(page, foot, Qt.Key.Key_Backtab, 3) == [
        "onlyProblems",
        "lines",
        "runPlot",
    ]


def test_the_log_appearing_after_the_first_run_starts_does_not_skip_it(
    experiments_screen: Make,
) -> None:
    """The page's last stop moves from the plot to the log; the plot must not keep
    Tab pointed at the foot, as the foot's own back link set when it came first."""
    page = open_run(experiments_screen, "form")
    go(page, "running")
    assert page.handle("logCard").property("visible")
    plot = page.visible("side.plotCard.plotItem")
    assert walk(page, plot, Qt.Key.Key_Tab, 3) == [
        "lines",
        "onlyProblems",
        "settingsRow",
    ]


@pytest.mark.parametrize("state", ["form", "running", "done"])
def test_shift_tab_from_the_first_crumb_leaves_the_page_for_the_side_bar(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    assert walk(page, page.visible("header.backButton"), Qt.Key.Key_Backtab, 1) == [
        "runsRow"
    ]

