"""The first screen: who is measuring (the app no longer re-opens on the last user).

Driven through `app.create` off-screen on temporary folders; the transition is waited on by its effects
(`userSelect.visible`, `Shell.user`), never by a fixed time.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.screens.test_screens import (
    Start,
    context,
    ctrl,
    keys,
    open_state,
    populate,
    selected,
    titles,
)


pytest_plugins = ("tests.bridges_support",)


def user_cards(app: ShownApp) -> list[Any]:
    """The user cards on screen, left to right."""
    found = [
        item
        for item in walk(app.window.contentItem(), "the user cards")
        if item.objectName() == "userCard" and item.isVisible()
    ]
    return sorted(
        found,
        key=lambda card: (
            round(card.mapToScene(card.boundingRect().topLeft()).y()),
            round(card.mapToScene(card.boundingRect().topLeft()).x()),
        ),
    )


def card_titles(app: ShownApp) -> list[str]:
    return [card.property("title") for card in user_cards(app)]


def highlighted(app: ShownApp) -> str:
    index = app.find("userGrid").property("currentIndex")
    names = card_titles(app)
    return names[index] if 0 <= index < len(names) else "<new user card>"


def on_select(app: ShownApp) -> bool:
    return bool(app.find("userSelect").property("visible"))


def wait_select(app: ShownApp) -> None:
    app.wait_until(
        lambda: on_select(app) and app.focus_name() == "userGrid",
        "the screen of users with the focus on its cards",
    )
    # The entrance of the screen played to its end.
    app.wait_until(
        lambda: app.find("userSelect").property("opacity") == 1, "the select screen in"
    )


def wait_projects(app: ShownApp, user: str) -> None:
    app.wait_until(
        lambda: (
            app.bridges.shell.user == user
            and not on_select(app)
            and app.find("startScreen").property("visible")
            and not app.find("startScreen").property("entering")
            and app.focus_name() in ("projectGrid", "mainButton")
        ),
        f"the projects of {user}",
    )


@pytest.fixture
def opened(start_app: Start, tmp_path: Path) -> ShownApp:
    """The app on three users (Alice, Bob, Carla), Bob the last used, on the screen of users."""
    populate(tmp_path / "data", last_project="Noise")
    app = start_app(
        context=context(tmp_path, tmp_path / "data", "Bob"), pick_user=False
    )
    wait_select(app)
    return app


def test_it_opens_on_the_users_with_the_last_one_highlighted_and_not_chosen(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    settings = tmp_path / "cfg"
    data = tmp_path / "data"
    before = sorted(p.relative_to(data) for p in data.rglob("*"))
    contents = {p: p.read_bytes() for p in settings.rglob("*") if p.is_file()}
    app = start_app(
        context=context(tmp_path, tmp_path / "data", "Carla"), pick_user=False
    )
    wait_select(app)
    assert app.bridges.shell.user == "" and app.bridges.shell.project == ""
    assert card_titles(app) == ["Carla", "Alice", "Bob"]  # the last first
    assert highlighted(app) == "Carla"
    tags = [card.property("tag") for card in user_cards(app)]
    assert tags == ["Last used", "", ""]
    assert not app.find("startScreen").property("visible")
    assert app.find("userSelectHeader").property("title") == "Who is measuring?"
    assert app.find("userSelectHeader").property("subtitle") == "3 users"
    assert app.find("newUserCard").isVisible()
    assert app.find("statusLine").property("hints").toVariant()[0]["label"] == "choose"
    assert app.warnings == []
    assert {p: p.read_bytes() for p in settings.rglob("*") if p.is_file()} == contents
    assert sorted(p.relative_to(data) for p in data.rglob("*")) == before


def test_without_a_remembered_user_the_first_card_is_highlighted(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(pick_user=False)
    wait_select(app)
    assert highlighted(app) == card_titles(app)[0]
    assert app.bridges.shell.user == ""


def test_enter_chooses_the_highlighted_user_and_lands_on_the_last_project(
    opened: ShownApp,
) -> None:
    app = opened
    app.key(keys()[0].Key_Return)
    wait_projects(app, "Bob")
    assert app.bridges.shell.project == ""
    # Bob has no projects: the focus is on the main button, not on a card.
    assert app.focus_name() == "mainButton"
    assert app.find("startScreen").property("noProjects") is True


def test_enter_lands_with_the_focus_on_the_last_project(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data", last_project="Noise")
    app = start_app(
        context=context(tmp_path, tmp_path / "data", "Alice"), pick_user=False
    )
    wait_select(app)
    app.key(keys()[0].Key_Return)
    wait_projects(app, "Alice")
    assert selected(app) == "Noise"
    assert app.bridges.shell.project == ""


def test_space_and_a_click_choose_too(start_app: Start, tmp_path: Path) -> None:
    populate(tmp_path / "data")
    app = start_app(
        context=context(tmp_path, tmp_path / "data", "Alice"), pick_user=False
    )
    wait_select(app)
    app.key(keys()[0].Key_Right)
    assert highlighted(app) == "Bob" or highlighted(app) == "Carla"
    app.key(keys()[0].Key_Space)
    app.wait_until(lambda: app.bridges.shell.user != "", "the user chosen by Space")
    wait_projects(app, app.bridges.shell.user)
    app.key(keys()[0].Key_Escape)
    wait_select(app)
    target = next(c for c in user_cards(app) if c.property("title") == "Carla")
    app.click(target)
    wait_projects(app, "Carla")


def test_input_is_ignored_while_the_transition_plays(opened: ShownApp) -> None:
    app = opened
    Key = keys()[0]
    app.key(Key.Key_Return)
    # Straight on: a second choice, Esc, Ctrl+U and a click while the card rings and the screen slides.
    app.key(Key.Key_Right)
    app.key(Key.Key_Return)
    ctrl(app, Key.Key_U)
    app.click(user_cards(app)[0]) if user_cards(app) else None
    wait_projects(app, "Bob")
    assert not open_state(app, "newUserDialog")
    assert app.bridges.shell.user == "Bob"


def test_the_chosen_card_is_ringed_and_the_others_dim(opened: ShownApp) -> None:
    app = opened
    app.key(keys()[0].Key_Return)
    cards = user_cards(app)
    chosen = [c for c in cards if c.property("chosen")]
    assert [c.property("title") for c in chosen] == ["Bob"]
    app.wait_until(
        lambda: (
            all(
                c.property("opacity") < 0.5
                for c in user_cards(app)
                if not c.property("chosen")
            )
            or not on_select(app)
        ),
        "the others fade",
    )
    wait_projects(app, "Bob")


@pytest.mark.parametrize("way", ["escape", "button", "finder"])
def test_escape_the_button_and_the_finder_come_back_with_that_user_highlighted(
    opened: ShownApp, way: str
) -> None:
    app = opened
    Key = keys()[0]
    app.key(Key.Key_Right)  # Alice is after Bob (the last first, then by name)
    chosen = highlighted(app)
    app.key(Key.Key_Return)
    wait_projects(app, chosen)
    assert app.find("switchUserButton").isVisible()
    if way == "escape":
        app.key(Key.Key_Escape)
    elif way == "button":
        app.click(app.find("switchUserButton"))
    else:
        ctrl(app, Key.Key_F)
        app.wait_until(lambda: open_state(app, "finder"), "the finder")
        app.type("switch user")
        app.wait_until(
            lambda: any(
                r["kind"] == "command" and r["title"] == "Switch user"
                for r in app.find("finder").property("results").toVariant()
            ),
            "the command",
        )
        app.key(Key.Key_Return)
    wait_select(app)
    assert app.bridges.shell.user == ""
    assert highlighted(app) == chosen
    assert not app.find("startScreen").property("visible")


def test_a_typed_filter_is_cleared_by_escape_before_the_user_is_left(
    start_app: Start, tmp_path: Path
) -> None:
    Key = keys()[0]
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    app.key(Key.Key_F3)
    app.wait_until(lambda: app.focus_name() == "findInput", "the find field")
    app.type("no")
    app.wait_until(lambda: app.find("startScreen").property("query") == "no", "typed")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.find("startScreen").property("query") == "", "cleared")
    assert app.bridges.shell.user == "Alice"
    app.key(Key.Key_Escape)  # out of the empty field, back to the cards
    app.wait_until(lambda: app.focus_name() == "projectGrid", "back on the cards")
    assert app.bridges.shell.user == "Alice"
    app.key(Key.Key_Escape)
    wait_select(app)


def test_the_side_bar_hides_its_list_on_the_select_screen_and_shows_it_after(
    opened: ShownApp,
) -> None:
    app = opened

    def side_rows() -> int:
        return len(
            [
                i
                for i in walk(app.find("sidebar"), "the side bar rows")
                if i.objectName() == "userRow" and i.isVisible()
            ]
        )

    assert side_rows() == 0
    assert not app.find("newUserRow").isVisible()
    assert app.find("settingsRow").isVisible() and app.find("schemeSwitch").isVisible()
    app.key(keys()[0].Key_Return)
    wait_projects(app, "Bob")
    assert side_rows() == 3


def test_tab_is_a_closed_loop_on_the_select_screen(opened: ShownApp) -> None:
    app = opened
    first = app.focus_name()
    seen = [first]
    for _ in range(10):
        app.tab()
        name = app.focus_name()
        seen.append(name)
        if name == first:
            break
    assert seen[-1] == first, seen
    assert "settingsRow" in seen and "schemeSwitch" in seen
    app.key(keys()[0].Key_Backtab)
    assert app.focus_name() == "schemeSwitch"


def test_removing_a_user_lands_on_the_select_screen(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    assert app.bridges.shell.user == "Alice"
    app.bridges.users.remove("Alice", app.bridges.users.runCount("Alice"))
    app.wait_until(
        lambda: app.bridges.shell.user == "" and on_select(app), "the select screen"
    )
    assert app.bridges.shell.user == ""
    app.wait_until(lambda: app.focus_name() == "userGrid", "the focus on the cards")
    assert sorted(card_titles(app)) == ["Bob", "Carla"]


def test_the_trash_key_asks_to_remove_the_highlighted_user(opened: ShownApp) -> None:
    app = opened
    app.key(keys()[0].Key_Delete)
    app.wait_until(lambda: open_state(app, "removeUserDialog"), "the dialog")
    assert "Bob" in app.find("removeUserDialog").property("title")
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: not open_state(app, "removeUserDialog"), "closed")
    assert app.bridges.shell.user == ""


def test_the_menu_key_opens_the_user_menu(opened: ShownApp) -> None:
    app = opened
    app.key(keys()[0].Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), "the menu")
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: not open_state(app, "menu"), "closed")
    assert app.bridges.shell.user == ""
    app.wait_until(lambda: app.focus_name() == "userGrid", "the focus is back")


def test_changing_the_data_folder_lands_on_the_select_screen(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    other = tmp_path / "other"
    populate(other)
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    assert app.bridges.shell.user == "Alice"
    app.bridges.settings.setDataFolder(str(other))
    app.wait_until(
        lambda: app.bridges.shell.user == "" and on_select(app), "the select screen"
    )
    assert sorted(card_titles(app)) == ["Alice", "Bob", "Carla"]


def test_ctrl_u_on_the_select_screen_makes_a_user_who_is_chosen(
    opened: ShownApp,
) -> None:
    app = opened
    ctrl(app, keys()[0].Key_U)
    app.wait_until(lambda: open_state(app, "newUserDialog"), "the dialog")
    app.type("Dora")
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: app.bridges.shell.user == "Dora", "Dora chosen")
    wait_projects(app, "Dora")
    assert app.find("startScreen").property("noProjects") is True


def test_the_new_user_card_opens_the_dialog(opened: ShownApp) -> None:
    app = opened
    app.key(keys()[0].Key_End)
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: open_state(app, "newUserDialog"), "the dialog")
    assert app.bridges.shell.user == ""


def test_no_users_shows_the_welcome_not_the_select_screen(
    start_app: Start, tmp_path: Path
) -> None:
    app = start_app()
    assert app.bridges.shell.user == ""
    assert not on_select(app)
    assert app.find("startScreen").property("welcome") is True
    assert app.find("startScreen").isVisible()
    assert not app.find("switchUserButton").isVisible()


def test_a_blocked_folder_without_users_keeps_the_warning(
    start_app: Start, tmp_path: Path
) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("a file where the folder must be")
    app = start_app(data=blocked)
    assert not on_select(app)
    assert app.find("folderWarning").isVisible()
    assert app.find("mainButton").property("text") == "Settings"


def test_the_projects_screen_lists_the_switch_hint(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    labels = [h["label"] for h in app.find("statusLine").property("hints").toVariant()]
    assert "switch user" in labels
    assert titles(app)
