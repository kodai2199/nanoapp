"""Moving around (M6 words, step 4a): how cards open, the side bar card and its menu, the crumbs that are
links, and the mouse Back button. Off-screen, the real window; folders only under `tmp_path`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from pathlib import Path

import pytest

from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.screens.test_screens import (
    cards,
    context,
    keys,
    open_state,
    populate,
    rows,
    titles,
    wait_project,
)

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]


def alice(start_app: Start, tmp_path: Path) -> ShownApp:
    populate(tmp_path / "data")
    return start_app(context=context(tmp_path, tmp_path / "data", "Alice"))


# --- U3 / Q8: how cards open -------------------------------------------------------------------


def test_one_click_on_a_project_card_opens_it(start_app: Start, tmp_path: Path) -> None:
    app = alice(start_app, tmp_path)
    name = titles(app)[1]
    app.click(cards(app)[1])
    wait_project(app, name)


def test_enter_opens_the_selected_project_card(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    name = titles(app)[1]
    app.key(Key.Key_Right)
    app.key(Key.Key_Return)
    wait_project(app, name)


def test_a_user_row_selects_on_one_click_and_opens_nothing(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    app.click(rows(app, "userRow")[1])
    app.wait_until(lambda: app.bridges.shell.user == "Bob", "Bob chosen")
    assert app.bridges.shell.project == ""


def test_enter_on_a_user_row_shows_the_projects_and_the_hint_says_so(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    app.key(Key.Key_Left)  # off the first card: into the side bar
    app.wait_until(lambda: app.focus_name() == "userRow", "on a user row")
    app.key(Key.Key_Down)
    hints = app.find("statusLine").property("hints").toVariant()
    assert ("show projects", ["\u21b5"]) in [(h["label"], h["keys"]) for h in hints]
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.bridges.shell.user == "Bob", "Bob's projects")
    assert app.bridges.shell.project == ""
    assert app.focus_name() != "userRow"


# --- U4 / Q7: the side bar card and its menu ---------------------------------------------------


def inside(app: ShownApp) -> None:
    """Open the first project (Alice's Curves) and wait for its bench."""
    app.click(cards(app)[0])
    wait_project(app, "Curves")
    app.bridges.shell.setSection("bench")  # a project opens on its overview
    app.wait_until(lambda: app.focus_name() == "mainButton", "the bench's focus")


def menu_ids(app: ShownApp) -> list[str]:
    items = app.find("menu").property("items").toVariant()
    return [i["id"] for i in items if i.get("id")]


def menu_entry(app: ShownApp, item_id: str):
    for item in walk(app.window.contentItem(), "the menu's entries"):
        data = item.property("modelData")
        if item.isVisible() and data and data.get("id") == item_id:
            return item
    raise AssertionError(f"no menu entry {item_id!r}")


def test_the_card_opens_its_menu_on_a_click(start_app: Start, tmp_path: Path) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    app.click(app.find("userProjectCard"))
    app.wait_until(lambda: open_state(app, "menu"), "the card's menu")
    assert menu_ids(app) == ["projects", "user"]


def test_the_card_opens_its_menu_on_enter_and_on_space(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    inside(app)
    app.find("userProjectCard").forceActiveFocus()
    for key in (Key.Key_Return, Key.Key_Space):
        app.key(key)
        app.wait_until(lambda: open_state(app, "menu"), "the card's menu")
        app.key(Key.Key_Escape)
        app.wait_until(lambda: not open_state(app, "menu"), "the menu closed")
        assert app.bridges.shell.project != ""  # Esc closed the menu only
        app.wait_until(lambda: app.focus_name() == "userProjectCard", "focus back")


def test_the_menu_entry_all_projects_leaves_the_project(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    inside(app)
    app.click(app.find("userProjectCard"))
    app.wait_until(lambda: open_state(app, "menu"), "the menu")
    app.key(Key.Key_Return)  # the first entry
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    assert app.bridges.shell.user == "Alice"


def test_the_menu_entry_change_user_goes_to_the_users(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    app.click(app.find("userProjectCard"))
    app.wait_until(lambda: open_state(app, "menu"), "the menu")
    app.click(menu_entry(app, "user"))
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    app.wait_until(lambda: app.focus_name() == "userRow", "on the users")
    assert rows(app, "userRow")


def test_all_projects_sits_right_under_the_card(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    card = app.find("userProjectCard")
    row = app.find("backRow")
    below = card.mapToScene(card.boundingRect().bottomLeft()).y()
    assert 0 <= row.mapToScene(row.boundingRect().topLeft()).y() - below <= 16
    assert row.property("visible")


def test_change_user_by_keys_leaves_and_puts_the_focus_on_the_users(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    inside(app)
    app.find("userProjectCard").forceActiveFocus()
    app.key(Key.Key_Return)
    app.wait_until(lambda: open_state(app, "menu"), "the menu")
    app.key(Key.Key_Down)
    app.key(Key.Key_Return)  # Change user
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    app.wait_until(lambda: app.focus_name() == "userRow", "on the users")


# --- the back button of the mouse --------------------------------------------------------------


def mouse_back(app: ShownApp, button: str = "BackButton") -> None:
    """A real press and release of that button of the mouse, near the top right corner."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app.window.grabWindow()
    middle = QPoint(app.window.width() - 8, 8)
    QTest.mouseClick(
        app.window,
        getattr(Qt.MouseButton, button),
        Qt.KeyboardModifier.NoModifier,
        middle,
    )
    app.settle()


def test_mouse_back_leaves_the_project_as_esc_does(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    mouse_back(app)  # from the bench to the overview, as Esc does
    app.wait_until(lambda: app.bridges.shell.section == "overview", "the overview")
    mouse_back(app)
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")


def test_mouse_forward_does_nothing(start_app: Start, tmp_path: Path) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    mouse_back(app, "ForwardButton")
    app.settle()
    assert app.bridges.shell.project == "Curves"


def test_mouse_back_closes_an_open_sheet_first(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    inside(app)
    app.key(Key.Key_Comma, keys()[1].ControlModifier)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the settings")
    mouse_back(app)
    app.wait_until(lambda: not open_state(app, "settingsSheet"), "the sheet closed")
    assert app.bridges.shell.project == "Curves"
    mouse_back(app)
    app.wait_until(lambda: app.bridges.shell.section == "overview", "the overview")
    mouse_back(app)
    app.wait_until(lambda: app.bridges.shell.project == "", "then out")


# --- U21: crumbs are links -------------------------------------------------------------------------
HEADERS = {
    "bench": "benchHeader",
    "experiments": "experimentsHeader",
    "runs": "runsHeader",
}


def crumb(app: ShownApp, section: str, index: int) -> Any:
    return app.find(f"{HEADERS[section]}Crumb{index}")


def go_to(app: ShownApp, section: str) -> None:
    keys_ = keys()[0]
    app.key({"experiments": keys_.Key_2, "runs": keys_.Key_3}[section])
    app.wait_until(lambda: app.bridges.shell.section == section, f"section {section}")


@pytest.mark.parametrize("section", ["bench", "experiments", "runs"])
def test_the_user_crumb_is_a_link_to_the_projects(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    if section != "bench":
        go_to(app, section)
    link = crumb(app, section, 0)
    assert link.property("activeFocusOnTab") is True
    app.click(link)
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    assert app.bridges.shell.user == "Alice"


@pytest.mark.parametrize("section", ["experiments", "runs"])
def test_the_project_crumb_is_a_link_to_the_overview(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    go_to(app, section)
    link = crumb(app, section, 1)
    assert link.property("activeFocusOnTab") is True
    app.click(link)
    app.wait_until(lambda: app.bridges.shell.section == "overview", "the overview")
    assert app.bridges.shell.project == "Curves"


def test_the_last_crumb_is_not_a_link(start_app: Start, tmp_path: Path) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    app.bridges.shell.setSection("overview")
    app.wait_until(lambda: app.find("overviewScreen").property("visible"), "overview")
    assert app.find("overviewHeaderCrumb0") is not None
    with pytest.raises(AssertionError):  # the project: this is its overview
        app.find("overviewHeaderCrumb1")


@pytest.mark.parametrize("key", ["Key_Return", "Key_Enter", "Key_Space"])
def test_enter_on_a_focused_crumb_follows_it(
    start_app: Start, tmp_path: Path, key: str
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    inside(app)
    go_to(app, "experiments")
    crumb(app, "experiments", 1).forceActiveFocus()
    app.wait_until(
        lambda: app.focus_name() == "experimentsHeaderCrumb1", "on the crumb"
    )
    app.key(getattr(Key, key))
    app.wait_until(lambda: app.bridges.shell.section == "overview", "the overview")


def test_enter_on_the_user_crumb_leaves_the_project(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    inside(app)
    crumb(app, "bench", 0).forceActiveFocus()
    app.wait_until(lambda: app.focus_name() == "benchHeaderCrumb0", "on the crumb")
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")


def test_the_crumbs_are_in_the_tab_order(start_app: Start, tmp_path: Path) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    go_to(app, "experiments")
    seen: set[str] = set()
    for _ in range(30):
        app.tab()
        seen.add(app.focus_name())
    assert {"experimentsHeaderCrumb0", "experimentsHeaderCrumb1"} <= seen
