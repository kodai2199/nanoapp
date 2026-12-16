"""The instruments header's buttons: "Go to experiments" (white) and "Add instrument", whatever the instruments say (M8.2, C2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from tools.fakes import instruments as instruments_fake

from tests.harness.instruments import Make, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def test_go_to_experiments_is_a_white_button_that_opens_the_experiments(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    go = screen.handle("header.experimentsButton")
    assert go.property("text") == "Go to experiments"
    assert go.property("variant") == "plain" and go.property("enabled")
    screen.focus_on(go)
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.shown.bridges.shell.section == "experiments", "section")
    assert screen.handle("shell.experiments").property("visible")


def test_a_set_of_instruments_that_is_not_ready_still_offers_both_buttons(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.attention_view())
    assert not screen.instruments.ready
    for name in ("experimentsButton", "addButton"):
        assert screen.handle(f"header.{name}").shown()
