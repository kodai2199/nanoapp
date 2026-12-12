"""Before this run (M6.4 F9, R11, step 7c): an experiment that declares a summary opens a dialog when Start
is pressed, with the sample and the plugin's lines. Enter alone never starts, Ctrl+Enter does, Cancel and Esc
start nothing, a stale answer and each refusal of the summary are worded. An experiment without a summary starts
as before. The fake is `confirm-form` (`tools.fakes.run`): gate pulses, a file parameter, the control answers three
lines."""

from __future__ import annotations

import threading
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from nanoapp_core.formcheck import ConfirmResult
from tests.bridges_support import until
from tests.harness.page import open_page, PageScreen
from tests.harness.experiments import ExperimentsScreen, Make
from tests.harness.screen import ctrl_cap

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

DIALOG = "dialogs.beforeRunDialog"
LINES = [
    "Applies 412 gate values from gate-pulses.csv",
    "Takes about 3 min",
    "Gate and drain outputs will be on",
]


def starts(page: PageScreen) -> int:
    return len([c for c in page.calls if c[0] == "start"])


def confirms(page: PageScreen) -> int:
    return len([c for c in page.calls if c[0] == "confirm"])


def pulses(make: Make) -> PageScreen:
    """The gate pulses page, its file read and a sample typed, Start on."""
    screen = make(state="confirm-form", real_open=True)
    page = open_page(screen, run_fake.PULSES)
    screen.seams.fill(page.run)
    until(lambda: page.run.canStart, what="Start enabled")
    screen.shown.settle()
    return page


def dialog(page: PageScreen) -> Any:
    return page.handle(DIALOG)


def line_texts(page: PageScreen) -> list[str]:
    """What the dialog's lines say, as many as show."""
    view = page.handle(f"{DIALOG}.lines")
    return [str(h.property("text")) for h in view.all() if h.shown()]


def is_open(page: PageScreen) -> bool:
    return bool(dialog(page).property("opened"))


def open_dialog(page: PageScreen) -> Any:
    """Start pressed by mouse: the dialog opens with the lines in."""
    page.screen.click(page.visible("header.startButton"))
    return wait_for_lines(page)


def wait_for_lines(page: PageScreen) -> Any:
    shown = page.screen.shown
    shown.wait_until(lambda: is_open(page), "the dialog open")
    shown.wait_until(lambda: len(line_texts(page)) == 3, "the lines")
    shown.settle()
    return dialog(page)


def closed(page: PageScreen) -> None:
    page.screen.shown.wait_until(
        lambda: not dialog(page).property("visible"), "the dialog closed"
    )


def ctrl_enter(page: PageScreen) -> None:
    page.screen.shown.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)


def message(page: PageScreen) -> str:
    """The page's message, or "" while it is not shown (it comes with the refusal, not before)."""
    shown = page.present("messageLine")
    return str(shown[0].property("text")) if shown else ""


# --- the dialog ---------------------------------------------------------------------------------


def test_start_asks_and_shows_the_sample_and_the_lines(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    assert not is_open(page)
    open_dialog(page)
    assert dialog(page).property("title") == "Before this run"
    assert page.says("dialogs.beforeRunDialog.sampleLine") == "Sample: S12"
    assert line_texts(page) == LINES
    assert page.present("dialogs.beforeRunDialog.busyRow") == []
    assert page.run.confirming and confirms(page) == 1
    assert starts(page) == 0  # asking is not starting
    assert (
        page.visible("dialogs.beforeRunDialog.cancelButton").property("text")
        == "Cancel"
    )
    assert (
        page.visible("dialogs.beforeRunDialog.startButton").property("text") == "Start"
    )
    assert (
        page.visible("dialogs.beforeRunDialog.startButton").property("enabled") is True
    )


def test_the_start_button_carries_the_ctrl_enter_key_cap(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    keys = page.visible("dialogs.beforeRunDialog.startButton").property("keys")
    assert keys.toVariant() == [ctrl_cap("↵")]


def test_focus_starts_on_cancel_never_on_start(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    assert page.has_focus("dialogs.beforeRunDialog.cancelButton")


def test_the_sample_line_is_left_out_without_a_sample(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    page.run.setSample("")
    until(lambda: page.run.sample == "", what="no sample")
    open_dialog(page)
    assert page.present("dialogs.beforeRunDialog.sampleLine") == []


# --- keys (R11) ---------------------------------------------------------------------------------


def test_enter_alone_never_starts(experiments_screen: Make) -> None:
    """Focus is on Cancel, so Enter there is a Cancel: nothing starts, the question is dropped."""
    page = pulses(experiments_screen)
    open_dialog(page)
    page.screen.shown.key(Qt.Key.Key_Return)
    closed(page)
    page.screen.shown.settle()
    assert starts(page) == 0 and page.run.confirming is False


def test_enter_on_the_start_button_does_not_start(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.screen.focus_on(page.visible("dialogs.beforeRunDialog.startButton"))
    page.screen.shown.key(Qt.Key.Key_Return)
    page.screen.shown.key(Qt.Key.Key_Enter)
    page.screen.shown.settle()
    assert starts(page) == 0 and page.run.confirming and is_open(page)


def test_ctrl_enter_starts_with_the_lines_that_were_shown(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    ctrl_enter(page)
    until(lambda: starts(page) == 1, what="the start")
    request = [c for c in page.calls if c[0] == "start"][0][1]
    assert [line["en"] for line in request.confirmation] == LINES
    assert page.run.confirming is False
    closed(page)


def test_a_held_ctrl_enter_starts_once(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    for _ in range(3):
        ctrl_enter(page)
    until(lambda: starts(page) >= 1, what="the start")
    page.screen.shown.settle()
    assert starts(page) == 1


def test_ctrl_enter_on_the_page_asks_first_and_does_not_start(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    page.screen.focus_on(page.visible("header.backButton"))
    ctrl_enter(page)
    wait_for_lines(page)
    assert starts(page) == 0 and confirms(page) == 1
    ctrl_enter(page)  # now the dialog's own Ctrl+Enter
    until(lambda: starts(page) == 1, what="the start")


def test_escape_cancels_and_starts_nothing(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.screen.key(Qt.Key.Key_Escape)
    closed(page)
    assert page.run.confirming is False and page.run.confirmation == []
    page.screen.shown.settle()
    assert starts(page) == 0
    assert (
        page.visible("header.startButton").property("enabled") is True
    )  # Start can ask again


# --- the mouse ----------------------------------------------------------------------------------


def test_cancel_by_mouse_starts_nothing_and_closes(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.screen.click(page.visible("dialogs.beforeRunDialog.cancelButton"))
    closed(page)
    assert page.run.confirming is False and starts(page) == 0


def test_start_by_mouse_starts(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.screen.click(page.visible("dialogs.beforeRunDialog.startButton"))
    until(lambda: starts(page) == 1, what="the start")
    closed(page)


def test_asking_again_after_cancel_shows_the_lines_again(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.screen.click(page.visible("dialogs.beforeRunDialog.cancelButton"))
    closed(page)
    open_dialog(page)
    assert line_texts(page) == LINES and confirms(page) == 2


# --- the lines are not in yet -------------------------------------------------------------------


def test_the_dialog_is_busy_until_the_lines_come(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    control = page.screen.seams.controls[-1]
    gate = threading.Event()
    answer = control.confirm

    def slow(request: Any) -> ConfirmResult:
        gate.wait(10)
        return answer(request)

    control.confirm = slow
    try:
        page.screen.click(page.visible("header.startButton"))
        shown = page.screen.shown
        shown.wait_until(lambda: is_open(page), "the dialog open")
        shown.settle()
        assert len(page.present("dialogs.beforeRunDialog.busyRow")) == 1
        assert line_texts(page) == []
        assert (
            page.visible("dialogs.beforeRunDialog.startButton").property("busy") is True
        )
        ctrl_enter(page)  # nothing to confirm yet
        shown.settle()
        assert starts(page) == 0 and page.run.confirming
    finally:
        gate.set()
    wait_for_lines(page)
    assert page.present("dialogs.beforeRunDialog.busyRow") == []
    assert page.visible("dialogs.beforeRunDialog.startButton").property("busy") is False
    ctrl_enter(page)
    until(lambda: starts(page) == 1, what="the start")


def test_cancel_while_the_lines_are_not_in_drops_the_answer(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    control = page.screen.seams.controls[-1]
    gate = threading.Event()
    answer = control.confirm

    def slow(request: Any) -> ConfirmResult:
        gate.wait(10)
        return answer(request)

    control.confirm = slow
    try:
        page.screen.click(page.visible("header.startButton"))
        page.screen.shown.wait_until(lambda: is_open(page), "the dialog open")
        page.screen.key(Qt.Key.Key_Escape)
        closed(page)
    finally:
        gate.set()
    page.screen.shown.settle()
    page.screen.shown.settle()
    assert page.run.confirming is False and page.run.confirmation == []
    assert not is_open(page) and starts(page) == 0


# --- a stale answer, and each refusal -----------------------------------------------------------


def test_a_form_that_changed_under_the_dialog_is_refused_as_stale(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.run.setValue(
        "wait", "0.5"
    )  # the bridge's form moves while the question is open
    until(lambda: page.run.values["wait"] == "0.5", what="the new value")
    ctrl_enter(page)
    closed(page)
    page.screen.shown.wait_until(lambda: message(page) != "", "the message")
    assert (
        message(page)
        == "Could not start: The form changed while the summary was made: start again"
    )
    assert starts(page) == 0 and page.run.confirming is False


def refuse(page: PageScreen, result: Any) -> None:
    control = page.screen.seams.controls[-1]
    if isinstance(result, Exception):

        def raising(request: Any) -> ConfirmResult:
            raise result

        control.confirm = raising
    else:
        control.confirm = lambda request: result


REFUSALS = [
    (
        RuntimeError("the worker is gone"),
        "Could not start: The summary could not be made: the worker is gone",
    ),
    (
        ConfirmResult((), error={"type": "ValueError", "message": "bad value"}),
        "Could not start: The summary stopped with an error: bad value",
    ),
    (
        ConfirmResult((), problems=({"field": "wait", "message": "too long"},)),
        "Could not start: The summary was refused: Wait after each: too long",
    ),
    (
        ConfirmResult((), problems=({"field": "", "message": "nothing to apply"},)),
        "Could not start: The summary was refused: nothing to apply",
    ),
]


@pytest.mark.parametrize(("result", "text"), REFUSALS)
def test_a_summary_that_fails_closes_the_dialog_and_says_why(
    experiments_screen: Make, result: Any, text: str
) -> None:
    page = pulses(experiments_screen)
    refuse(page, result)
    page.screen.click(page.visible("header.startButton"))
    page.screen.shown.wait_until(lambda: message(page) != "", "the message")
    assert message(page) == text
    assert not page.run.confirming and starts(page) == 0
    page.screen.shown.settle()
    assert not dialog(page).property("opened")
    assert page.visible("header.startButton").property("enabled") is True


def test_asking_while_a_question_is_open_is_said_in_words(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    open_dialog(page)
    page.run.start()  # a second ask, as a key behind the dialog would
    page.screen.shown.wait_until(lambda: message(page) != "", "the message")
    assert (
        message(page) == "Could not start: A summary is already waiting for your answer"
    )
    assert page.run.confirming and starts(page) == 0


def test_confirming_with_nothing_asked_is_said_in_words(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    page.run.confirmStart()
    page.screen.shown.wait_until(lambda: message(page) != "", "the message")
    assert message(page) == "Could not start: There is no summary to confirm"
    assert starts(page) == 0 and not is_open(page)


# --- an experiment without a summary starts as it did --------------------------------------------


def test_an_experiment_without_a_summary_starts_with_no_dialog(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="form", real_open=True)
    page = open_page(screen, run_fake.REF)
    until(lambda: page.run.canStart, what="Start enabled")
    assert page.run.experiment["confirms"] is False
    ctrl_enter(page)
    until(lambda: starts(page) == 1, what="the start")
    assert confirms(page) == 0 and not is_open(page)
    assert page.run.confirming is False
    assert isinstance(screen, ExperimentsScreen)
