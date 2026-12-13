"""Where a project opens (M6.5, O7): the side bar's section menu and the Settings choice, in step.
Off-screen, real window."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEventLoop, Qt

from tests.conftest import ShownApp
from tests.screens.test_moving_around import alice
from tests.screens.test_screens import cards, ctrl, keys, open_state, wait_project

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]


@pytest.fixture
def inside(start_app: Start, tmp_path: Path) -> ShownApp:
    """Alice, inside her project, on its overview."""
    app = alice(start_app, tmp_path)
    app.click(cards(app)[0])
    wait_project(app, "Curves")
    app.wait_until(lambda: app.bridges.shell.section == "overview", "the overview")
    return app


def menu_items(app: ShownApp) -> list[dict[str, Any]]:
    return list(app.find("menu").property("items").toVariant())


def focus_row(app: ShownApp, row: str) -> None:
    """Focus ``row`` and wait until the app has no focus move left to take it away.

    After an opening the app moves focus in deferred steps (``Main.changed``, ``settle``). Shift+F10
    reaches the window as Shift, then F10, and the event loop runs between the two: a move still
    queued then lands on the Shift and the F10 goes to the card (the macOS runner's failure). So
    focus the row until the event loop ran dry (a pass that handled nothing) with focus moved nowhere."""
    moves: list[int] = []

    def moved() -> None:
        moves.append(1)

    app.window.activeFocusItemChanged.connect(moved)

    def steady() -> bool:
        app.find(row).forceActiveFocus(
            Qt.FocusReason.TabFocusReason
        )  # found again each pass
        moves.clear()
        loop = QEventLoop()
        for _ in range(100):  # a chain of deferred calls, one posting the next
            if not loop.processEvents():
                break
        return not moves and app.focus_name() == row

    try:
        app.wait_until(steady, f"focus staying on {row}")
    finally:
        app.window.activeFocusItemChanged.disconnect(moved)


def open_row_menu(app: ShownApp, row: str, how: str) -> list[dict[str, Any]]:
    """Open ``row``'s menu by right click or the Menu key or Shift+F10; its items."""
    if how == "click":
        app.click_at(app.find(row), Qt.MouseButton.RightButton)
    else:
        focus_row(app, row)
        if how == "menu":
            app.key(Qt.Key.Key_Menu)
        else:
            app.key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    app.wait_until(lambda: open_state(app, "menu"), f"the menu of {row} by {how}")
    return menu_items(app)


def close_menu(app: ShownApp) -> None:
    app.key(Qt.Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "menu"), "the menu closed")


def landing_choice(app: ShownApp) -> Any:
    return app.find("settingsLanding")


@pytest.mark.parametrize(
    ("row", "section", "key"),
    [
        ("benchRow", "bench", "1"),
        ("experimentsRow", "experiments", "2"),
        ("runsRow", "runs", "3"),
    ],
)
@pytest.mark.parametrize("how", ["click", "menu", "shift-f10"])
def test_a_section_row_opens_its_menu_three_ways(
    inside: ShownApp, row: str, section: str, key: str, how: str
) -> None:
    items = open_row_menu(inside, row, how)
    assert [item["id"] for item in items] == ["landing", "go"]
    assert items[0]["text"] == "Open this when a project opens"
    assert items[0]["checked"] is False
    assert items[1]["text"] == f"Go to {section.capitalize()}"
    assert items[1]["keys"] == [key]
    close_menu(inside)
    assert inside.bridges.shell.snapshot["landing"] == "overview"


def test_the_overview_and_the_other_rows_have_no_such_menu(inside: ShownApp) -> None:
    inside.click_at(inside.find("backRow"), Qt.MouseButton.RightButton)
    inside.settle()
    assert not open_state(inside, "menu")


def test_the_menu_checks_and_unchecks_where_a_project_opens(inside: ShownApp) -> None:
    shell = inside.bridges.shell
    open_row_menu(inside, "experimentsRow", "click")
    inside.key(keys()[0].Key_Return)  # the first entry: open this when a project opens
    inside.wait_until(
        lambda: shell.snapshot["landing"] == "experiments", "the landing set"
    )
    inside.wait_until(lambda: not open_state(inside, "menu"), "the menu closed")
    # The same row says so, and no other row does.
    assert open_row_menu(inside, "experimentsRow", "menu")[0]["checked"] is True
    close_menu(inside)
    assert open_row_menu(inside, "runsRow", "menu")[0]["checked"] is False
    close_menu(inside)
    # Checking another one moves it.
    open_row_menu(inside, "runsRow", "menu")
    inside.key(keys()[0].Key_Return)
    inside.wait_until(lambda: shell.snapshot["landing"] == "runs", "the landing moved")
    inside.wait_until(lambda: not open_state(inside, "menu"), "the menu closed")
    assert open_row_menu(inside, "experimentsRow", "menu")[0]["checked"] is False
    close_menu(inside)
    # Unchecking goes back to the overview.
    assert open_row_menu(inside, "runsRow", "menu")[0]["checked"] is True
    inside.key(keys()[0].Key_Return)
    inside.wait_until(
        lambda: shell.snapshot["landing"] == "overview", "the landing back"
    )


def test_go_to_opens_the_section(inside: ShownApp) -> None:
    open_row_menu(inside, "runsRow", "click")
    inside.key(keys()[0].Key_Down)
    inside.key(keys()[0].Key_Return)
    inside.wait_until(
        lambda: inside.bridges.shell.section == "runs", "the Runs section"
    )
    assert inside.bridges.shell.snapshot["landing"] == "overview"


def test_a_project_then_opens_where_the_menu_said(inside: ShownApp) -> None:
    shell = inside.bridges.shell
    open_row_menu(inside, "benchRow", "click")
    inside.key(keys()[0].Key_Return)
    inside.wait_until(lambda: shell.snapshot["landing"] == "bench", "the landing set")
    shell.leaveProject()
    inside.wait_until(lambda: shell.project == "", "out of the project")
    inside.click(cards(inside)[0])
    wait_project(inside, "Curves")
    inside.wait_until(lambda: shell.section == "bench", "the Bench section")


def test_settings_offers_the_five_choices_and_follows_the_menu(
    inside: ShownApp,
) -> None:
    ctrl(inside, keys()[0].Key_Comma)
    inside.wait_until(lambda: open_state(inside, "settingsSheet"), "the settings")
    choice = landing_choice(inside)
    assert choice.isVisible()
    assert [entry["value"] for entry in choice.property("model").toVariant()] == [
        "overview",
        "bench",
        "experiments",
        "runs",
        "last",
    ]
    assert choice.property("currentValue") == "overview"
    inside.bridges.shell.setLanding("runs")
    inside.wait_until(
        lambda: choice.property("currentValue") == "runs", "the choice follows"
    )


def test_a_choice_in_settings_applies_at_once_and_the_menu_follows(
    inside: ShownApp,
) -> None:
    shell = inside.bridges.shell
    ctrl(inside, keys()[0].Key_Comma)
    inside.wait_until(lambda: open_state(inside, "settingsSheet"), "the settings")
    choice = landing_choice(inside)
    for _ in range(6):  # Tab from the language to this choice
        if inside.focus_name() == "settingsLanding":
            break
        inside.tab()
    assert inside.focus_name() == "settingsLanding"
    inside.key(keys()[0].Key_Down)  # overview -> bench
    inside.wait_until(
        lambda: shell.snapshot["landing"] == "bench", "the choice applied"
    )
    assert choice.property("currentValue") == "bench"
    inside.key(keys()[0].Key_End)
    inside.wait_until(
        lambda: shell.snapshot["landing"] == "last", "the last choice applied"
    )
    inside.key(keys()[0].Key_Escape)
    inside.wait_until(lambda: not open_state(inside, "settingsSheet"), "closed")
    for row in ("benchRow", "experimentsRow", "runsRow"):
        assert open_row_menu(inside, row, "menu")[0]["checked"] is False
        close_menu(inside)
    shell.setLanding("experiments")
    assert open_row_menu(inside, "experimentsRow", "menu")[0]["checked"] is True


def test_the_choice_is_only_there_with_a_user_chosen(inside: ShownApp) -> None:
    shell = inside.bridges.shell
    shell.leaveProject()
    inside.wait_until(lambda: shell.project == "", "out of the project")
    shell.leaveUser()
    inside.wait_until(lambda: shell.user == "", "no user")
    ctrl(inside, keys()[0].Key_Comma)
    inside.wait_until(lambda: open_state(inside, "settingsSheet"), "the settings")
    assert not landing_choice(inside).isVisible()
    assert not inside.find("settingsLandingRow").isVisible()
