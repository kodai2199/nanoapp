"""A held key never acts twice (M6 step 10, K1): the key repeats while it is down, and a run that
starts, stops and starts again under a held Enter is the harm. Real auto-repeated key events
(`QKeyEvent(..., autorep=True)`) go to `AppButton` and to the page's buttons and keys, the queue's
and the leaving sheet's; a plain press after them still acts once."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent

from tests.bridges_support import until
from tests.experiment_page_support import open_run
from tests.experiments_screen_support import ExperimentsScreen, Make
from tests.screens.test_controls import ACTIVATION
from tests.screens.test_experiment_page import opened_form, starts
from tests.screens.test_experiment_page_queue import form_page, queue_calls, visible_one
from tests.screens.test_experiment_page_run import calls, on_plot
from tests.screens.test_leaving_screen import (
    going,
    late,
    run_of,
    shown_sheet,
    stopping,
    stuck,
    way_escape,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

CTRL = Qt.KeyboardModifier.ControlModifier
CTRL_SHIFT = CTRL | Qt.KeyboardModifier.ShiftModifier
TEXT = {Qt.Key.Key_Return: "\r", Qt.Key.Key_Space: " ", Qt.Key.Key_Period: "."}


def held(
    window: Any, key: Qt.Key, modifiers: Any = Qt.KeyboardModifier.NoModifier
) -> None:
    """The key as the keyboard repeats it while it is held down: a press flagged auto-repeat."""
    for _ in range(3):
        QGuiApplication.sendEvent(
            window,
            QKeyEvent(QEvent.Type.KeyPress, key, modifiers, TEXT.get(key, ""), True),
        )
        QGuiApplication.processEvents()
    QGuiApplication.processEvents()


# --- AppButton itself -----------------------------------------------------------------------


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_a_held_key_does_not_click_a_button_and_a_plain_press_still_does(
    show_window: Callable[..., Any], key: Qt.Key
) -> None:
    shown = show_window(ACTIVATION, scheme="light")
    button = shown.find("button")
    button.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.settle()
    held(shown.window, key)
    assert button.property("clicks") == 0
    shown.key(key)
    assert button.property("clicks") == 1


# --- the page -------------------------------------------------------------------------------


def test_a_held_enter_on_start_does_not_start_and_a_plain_one_starts_once(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    screen.focus_on(screen.one("startButton"))
    held(screen.shown.window, Qt.Key.Key_Return)
    assert starts(page) == 0
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: starts(page) == 1, what="the start")


@pytest.mark.parametrize("focus", ["parameterInput", "runNotesInput", "startButton"])
def test_a_held_ctrl_enter_does_not_start_and_a_plain_one_starts_once(
    experiments_screen: Make, focus: str
) -> None:
    screen, page = opened_form(experiments_screen)
    screen.focus_on(
        screen.items(focus)[0] if focus == "parameterInput" else screen.one(focus)
    )
    held(screen.shown.window, Qt.Key.Key_Return, CTRL)
    assert starts(page) == 0
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: starts(page) == 1, what="the start")


def test_a_held_ctrl_shift_enter_does_not_add_to_the_queue_and_a_plain_one_adds_once(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    screen.focus_on(screen.items("parameterInput")[0])
    added = lambda: [c for c in screen.seams.queues[-1].calls if c[0] == "add"]  # noqa: E731
    held(screen.shown.window, Qt.Key.Key_Return, CTRL_SHIFT)
    assert added() == []
    screen.shown.key(Qt.Key.Key_Return, CTRL_SHIFT)
    until(lambda: len(added()) == 1, what="the add")


def test_a_held_enter_on_stop_does_not_stop_and_a_plain_one_stops_once(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.focus_on(screen.one("stopButton"))
    held(screen.shown.window, Qt.Key.Key_Return)
    assert calls(page, "stop") == 0
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: calls(page, "stop") == 1, what="the stop")


def test_a_held_ctrl_full_stop_does_not_stop_and_a_plain_one_stops_once(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    on_plot(page)
    held(page.screen.shown.window, Qt.Key.Key_Period, CTRL)
    assert calls(page, "stop") == 0
    page.screen.shown.key(Qt.Key.Key_Period, CTRL)
    until(lambda: calls(page, "stop") == 1, what="the stop")


def test_a_held_space_does_not_pause_and_a_plain_one_pauses_once(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    on_plot(page)
    held(page.screen.shown.window, Qt.Key.Key_Space)
    assert calls(page, "pause") == 0 and calls(page, "resume") == 0
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: calls(page, "pause") == 1, what="the pause")


def test_a_held_enter_on_start_after_a_run_does_not_start_and_a_plain_one_starts_once(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    screen.focus_on(screen.one("startButton"))
    held(screen.shown.window, Qt.Key.Key_Return)
    assert starts_of(page) == 0
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: starts_of(page) == 1, what="the start")


def test_a_held_ctrl_enter_after_a_run_does_not_start_the_next(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    page.screen.focus_on(page.screen.one("exportButton"))
    held(page.screen.shown.window, Qt.Key.Key_Return, CTRL)
    assert starts_of(page) == 0


def starts_of(page: Any) -> int:
    return len([c for c in page.calls if c[0] == "start"])


# --- the queue ------------------------------------------------------------------------------


def test_a_held_enter_on_run_the_queue_does_not_run_it_and_a_plain_one_does(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    visible_one(page, "runQueueButton").item().forceActiveFocus(
        Qt.FocusReason.TabFocusReason
    )
    page.screen.shown.settle()
    held(page.screen.shown.window, Qt.Key.Key_Return)
    assert queue_calls(page, "run") == []
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, "run"), what="the queue asked to run")
    assert len(queue_calls(page, "run")) == 1


def test_a_held_enter_on_continue_does_not_continue_and_a_plain_one_does(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-held-stopped")
    visible_one(page, "continueButton").item().forceActiveFocus(
        Qt.FocusReason.TabFocusReason
    )
    page.screen.shown.settle()
    held(page.screen.shown.window, Qt.Key.Key_Return)
    assert queue_calls(page, "proceed") == []
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, "proceed"), what="the queue asked to continue")
    assert len(queue_calls(page, "proceed")) == 1


# --- the leaving sheet ----------------------------------------------------------------------


def test_a_held_enter_on_stop_and_leave_does_not_confirm_and_a_plain_one_does(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    screen.focus_on(screen.one("leavingConfirm"))
    held(screen.shown.window, Qt.Key.Key_Return)
    assert run_of(screen).leaving == "asking"
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: run_of(screen).leaving == "stopping", what="stopping")


def abandons(screen: ExperimentsScreen) -> int:
    return [c[0] for c in screen.seams.controls[-1].calls].count("abandon")


def test_a_held_enter_on_leave_anyway_while_stopping_does_not_abandon(
    experiments_screen: Make,
) -> None:
    screen, clock = stopping(experiments_screen)
    late(screen, clock)
    screen.focus_on(screen.one("leavingForce"))
    held(screen.shown.window, Qt.Key.Key_Return)
    assert abandons(screen) == 0
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: abandons(screen) == 1, what="the abandon")


def test_a_held_enter_on_leave_anyway_when_stuck_does_not_leave(
    experiments_screen: Make,
) -> None:
    screen, asked = stuck(experiments_screen)
    screen.focus_on(screen.one("leavingForce"))
    held(screen.shown.window, Qt.Key.Key_Return)
    assert len(asked) == 1
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: len(asked) == 2, what="the forced abandon")


def test_a_held_delete_removes_one_queue_entry_only(experiments_screen: Make) -> None:
    from tests.screens.test_experiment_page_queue import focus_row

    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 3)
    held(page.screen.shown.window, Qt.Key.Key_Delete)
    assert queue_calls(page, "remove") == []
    page.screen.shown.key(Qt.Key.Key_Delete)
    until(lambda: queue_calls(page, "remove"), what="the remove")
    assert len(queue_calls(page, "remove")) == 1


# --- every Shortcut -----------------------------------------------------------------------

# A Shortcut that may repeat: file name and sequence -> why holding the key is harmless.
MAY_REPEAT: dict[
    tuple[str, str], str
] = {}  # none now: the plot keys are `AppActions`, once per press


def shortcuts() -> list[tuple[str, str, str]]:
    """(file, sequence, body) of every `Shortcut { ... }` in the QML tree, comments blanked."""
    from tests.qml_rules import QML_DIR, strip_comments

    found = []
    for path in sorted(QML_DIR.rglob("*.qml")):
        text = strip_comments(path.read_text(encoding="utf-8"))
        for match in re.finditer(r"\bShortcut\s*\{", text):
            depth, end = 1, match.end()
            while depth and end < len(text):
                depth += {"{": 1, "}": -1}.get(text[end], 0)
                end += 1
            body = text[match.end() : end - 1]
            sequence = re.search(r"\bsequences?\s*:\s*(.+)", body)
            found.append(
                (path.name, sequence.group(1).strip() if sequence else "", body)
            )
    return found


def test_every_shortcut_that_acts_ignores_a_held_key() -> None:
    walked = shortcuts()
    assert walked, "the walk found no Shortcut at all"
    for name, sequence, body in walked:
        if (name, sequence) in MAY_REPEAT:
            continue
        assert re.search(r"\bautoRepeat\s*:\s*false\b", body), (
            f"{name}: Shortcut {sequence}"
        )


def test_the_shortcuts_allowed_to_repeat_still_exist() -> None:
    present = {(name, sequence) for name, sequence, _ in shortcuts()}
    assert set(MAY_REPEAT) <= present
