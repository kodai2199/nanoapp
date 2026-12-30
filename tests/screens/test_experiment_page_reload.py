"""The instruments opened again (Refresh, the plugins, the simulated switch) with a page open:
what the page holds is bound on the new ones, and a channel without limits can still be
accepted. Real instruments, simulated source meter, short warning."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from tests.bridges_support import until, worker_token  # noqa: F401
from tests.harness.instruments import InstrumentsScreen
from tests.harness.keys import Keys
from tests.screens.test_experiment_page_no_limits import (
    Start,
    buttons,
    finish,
    open_without_limits,
)

pytest_plugins = ("tests.bridges_support",)


def accept_all(keys: Keys) -> None:
    while buttons(keys):
        keys.shown.click(buttons(keys)[0].item())
        keys.wait(
            lambda: keys.handle("form.noLimitsDialog").shown(), "the dialog opens"
        )
        keys.wait(
            lambda: keys.reading("form.noLimitsDialog.confirmButton", "enabled"),
            "the countdown ends",
        )
        keys.shown.click(keys.handle("form.noLimitsDialog.confirmButton").item())
        keys.wait(lambda: not keys.handle("form.noLimitsDialog").shown(), "closed")


def refresh(keys: Keys) -> None:
    """Ctrl+1, the Refresh button of the Instruments page, Ctrl+2."""
    instruments = keys.bridges.instruments
    old = instruments._life.live
    keys.ctrl(Qt.Key.Key_1)
    screen = InstrumentsScreen(keys.shown, None)
    keys.wait(lambda: screen.handle("header.refreshButton").shown(), "Refresh")
    keys.shown.click(screen.handle("header.refreshButton").item())
    until(
        lambda: instruments._life.live not in (old, None) and instruments.active,
        what="opened again",
        timeout=60,
    )
    until(lambda: instruments.hub.control is not None, what="control")
    until(lambda: instruments.instruments[0]["state"] == "connected", what="connected")
    keys.ctrl(Qt.Key.Key_2)
    keys.wait(lambda: keys.page_shown(), "the page")


def test_refresh_keeps_the_no_limits_button(
    start_app: Start,
    tmp_path: Path,
    worker_token: Any,  # noqa: F811
) -> None:
    keys, _ = open_without_limits(start_app, tmp_path)
    keys.wait(lambda: keys.run.blocker.get("code") == "no-limits", "the refusal")
    refresh(keys)
    keys.wait(lambda: len(buttons(keys)) == 2, "both rows offer it again")
    finish(keys)


def test_a_confirmed_card_stands_open_for_a_channel_without_limits(
    start_app: Start,
    tmp_path: Path,
    worker_token: Any,  # noqa: F811
) -> None:
    keys, _ = open_without_limits(start_app, tmp_path)
    keys.wait(lambda: keys.run.blocker.get("code") == "no-limits", "the refusal")
    accept_all(keys)
    keys.confirm_connections()
    keys.wait(lambda: keys.run.canStart, "Start allowed")
    refresh(keys)  # what was accepted was accepted for the instruments closed
    assert keys.run.confirmed
    keys.wait(lambda: len(buttons(keys)) == 2, "the card stands open")
    hide = keys.handle("form.connections.toggle")
    keys.shown.click(hide.item())  # the person folds it all the same
    keys.wait(lambda: not buttons(keys), "folded")
    keys.shown.settle()
    assert not buttons(keys)
    finish(keys)
