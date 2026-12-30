"""A double click on a queued run while the run above has the keys line: the line stays for as
long as a second press can come, so the rows do not move from under the pointer."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_queue import (
    draw,
    focus_row,
    form_page,
    queue_calls,
    row,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def send(window: Any, at: QPointF, kind: QEvent.Type) -> None:
    down = kind != QEvent.Type.MouseButtonRelease
    QCoreApplication.sendEvent(
        window,
        QMouseEvent(
            kind,
            at,
            at,
            window.mapToGlobal(at),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton if down else Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )


def test_a_double_click_edits_the_run_clicked(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-idle")
    shown = page.screen.shown
    focus_row(page, 1)  # by keys: it shows its keys line
    draw(page)
    target = row(page, 2).item()
    shown.scroll_into_view(target)
    draw(page)
    runs = [e["id"] for e in shown.bridges.queue.entries if e["kind"] == "run"]
    at = target.mapToScene(QPointF(target.width() * 0.3, target.height() * 0.6))
    window = shown.window
    send(window, at, QEvent.Type.MouseButtonPress)
    send(window, at, QEvent.Type.MouseButtonRelease)
    draw(page)  # a frame before the second press, at the same point
    send(window, at, QEvent.Type.MouseButtonPress)
    send(window, at, QEvent.Type.MouseButtonDblClick)
    send(window, at, QEvent.Type.MouseButtonRelease)
    shown.settle()
    assert [call[1] for call in queue_calls(page, "take")] == [runs[1]]


def test_the_keys_line_folds_late_for_a_click_and_at_once_for_the_keys(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    shown = page.screen.shown
    first = row(page, 1).part("keysLine")
    focus_row(page, 1)
    focus_row(page, 2)
    assert not first.shown()

    focus_row(page, 1)
    draw(page)
    shown.click(row(page, 2).item())
    assert first.shown()
    until(lambda: not first.shown(), what="folded after the double-click interval")


def test_a_row_that_gets_the_focus_back_at_once_keeps_its_keys_line(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    draw(page)
    for position in (1, 2, 1):  # no turn of the event loop between them
        row(page, position).item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.settle()
    assert row(page, 1).part("keysLine").shown()
