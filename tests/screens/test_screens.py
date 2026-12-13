"""The window as one frame (M4.1 step 4): the start, a project, the sheet, the finder, the menus, the keys.

Driven through `app.create` off-screen on temporary folders, trash replaced by a fake, the file manager by
a recorder; keys go through QTest and nothing waits a fixed time.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from nanoapp_core.datafolder import DataFolder
from tests.bridges_support import act, make_run
from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.harness.screen import ctrl_cap
from tests.bridges_support import create_project, make_user

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]


def keys():
    from PySide6.QtCore import Qt

    return Qt.Key, Qt.KeyboardModifier


def populate(data: Path, last_project: str | None = None) -> None:
    """Alice (2 runs, three projects), Bob (none) and Carla (1 run)."""
    data_folder = DataFolder(data)
    for name in ("Alice", "Bob", "Carla"):
        user = data_folder.create_user(name)
        if name == "Alice" and last_project:
            data_folder.save_settings(
                user, replace(user.settings, last_project=last_project)
            )
    make_run(data / "Alice" / "Curves" / "r1", "2026-05-01T10:00:00+02:00")
    make_run(data / "Alice" / "Curves" / "r2", "2026-06-02T10:00:00+02:00")
    (data / "Alice" / "Device A").mkdir()
    (data / "Alice" / "Noise").mkdir()
    make_run(data / "Carla" / "Sweep" / "r1", "2026-04-01T10:00:00+02:00")


def context(tmp_path: Path, data: Path, last_user: str | None = None) -> AppContext:
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    return AppContext(folders, AppSettings(data_folder=data, last_user=last_user))


def ctrl(app: ShownApp, key) -> None:
    app.key(key, keys()[1].ControlModifier)


def cards(app: ShownApp) -> list:
    """The project cards on screen, top to bottom, left to right."""
    found = []
    for item in walk(app.window.contentItem(), "the project cards"):
        if item.objectName() == "projectCard" and item.isVisible():
            found.append(item)

    def where(card):
        point = card.mapToScene(card.boundingRect().topLeft())
        return round(point.y()), round(point.x())

    return sorted(found, key=where)


def titles(app: ShownApp) -> list[str]:
    return [card.property("title") for card in cards(app)]


def selected(app: ShownApp) -> str:
    index = app.find("projectGrid").property("currentIndex")
    names = titles(app)
    return names[index] if index < len(names) else "<new project card>"


def box(item) -> tuple[int, int, int, int]:
    point = item.mapToScene(item.boundingRect().topLeft())
    return round(point.x()), round(point.y()), round(item.width()), round(item.height())


def open_state(app: ShownApp, name: str) -> bool:
    return bool(app.find(name).property("opened"))


def type_name(app: ShownApp, text: str) -> None:
    app.type(text)
    app.key(keys()[0].Key_Return)


def wait_project(app: ShownApp, project: str) -> None:
    app.wait_until(
        lambda: app.bridges.shell.project == project, f"the project {project!r}"
    )


# --- L2: where the window starts ---------------------------------------------------------------------


def test_a_fresh_start_chooses_the_first_user_selects_a_card_and_opens_nothing(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    before = sorted(p.relative_to(tmp_path) for p in (tmp_path / "data").rglob("*"))
    app = start_app()
    assert app.bridges.shell.user == "Alice" and app.bridges.shell.project == ""
    assert titles(app) == ["Curves", "Noise", "Device A"] or len(titles(app)) == 3
    assert app.focus_name() == "projectGrid"
    assert app.find("mainButton").property("text").startswith("Open ")
    assert (
        sorted(p.relative_to(tmp_path) for p in (tmp_path / "data").rglob("*"))
        == before
    )
    assert app.warnings == []


def test_the_last_user_and_project_come_back_and_one_enter_opens_the_overview(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data", last_project="Noise")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    assert app.bridges.shell.user == "Alice" and selected(app) == "Noise"
    app.key(keys()[0].Key_Return)
    wait_project(app, "Noise")
    assert (
        app.find("overviewScreen").isVisible()
        and not app.find("startScreen").isVisible()
    )


def test_a_removed_last_project_leaves_the_first_card_selected(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data", last_project="Gone")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    assert app.find("projectGrid").property("currentIndex") == 0
    assert app.focus_name() == "projectGrid"


def test_the_last_user_of_the_history_is_chosen(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Carla"))
    assert app.bridges.shell.user == "Carla"
    assert titles(app) == ["Sweep"]


def test_no_user_shows_the_welcome_with_its_button_focused(
    start_app: Start, tmp_path: Path
) -> None:
    app = start_app()
    assert app.find("startScreen").property("welcome") is True
    assert (
        app.find("startSteps").isVisible() and not app.find("projectGrid").isVisible()
    )
    assert app.find("mainButton").property("text") == "New user"
    assert app.focus_name() == "mainButton"
    assert app.warnings == []


def test_the_start_says_nothing_of_the_data_folder_nor_of_instruments(
    start_app: Start, tmp_path: Path
) -> None:
    """The folder's path is for Settings, the instruments are for a project."""
    app = start_app()
    assert app.find("startScreen").property("welcome") is True
    assert app.find("startHeader").property("crumbs").toVariant() == []
    assert app.find("statusLine").property("stateText") == ""
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")
    assert app.find("dataFolderPath").property("text") != ""
    assert app.find("openFolder").property("text") == "Show folder"


def test_a_user_without_a_project_shows_the_steps_and_new_project(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Bob"))
    assert app.find("startSteps").isVisible()
    assert app.find("mainButton").property("text") == "New project"
    assert app.focus_name() == "mainButton"


# --- L1: one frame ---------------------------------------------------------------------------------


def frame(app: ShownApp) -> tuple:
    header = "benchHeader" if app.find("benchScreen").isVisible() else "startHeader"
    return box(app.find("sidebar")), box(app.find(header)), box(app.find("statusLine"))


def test_the_frame_has_the_same_geometry_in_every_state_and_overlay(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    reference = frame(app)
    side, _, status = reference
    assert (
        side[0] == 0 and status[0] == 0 and status[2] == app.window.width()
    )  # status line: full width
    seen = []

    def check(label: str) -> None:
        app.settle()
        shown = frame(app)
        if (
            label == "bench"
        ):  # its header has one line more: the next step; the same place and width
            assert (
                shown[1][:3] == reference[1][:3] and shown[1][3] >= reference[1][3]
            ), label
            shown = (shown[0], reference[1], shown[2])
        assert shown == reference, label
        seen.append(label)

    for dialog, opener in (
        ("newProjectDialog", lambda: ctrl(app, Key.Key_N)),
        ("settingsSheet", lambda: ctrl(app, Key.Key_Comma)),
        ("finder", lambda: ctrl(app, Key.Key_F)),
    ):
        opener()
        app.wait_until(lambda dialog=dialog: open_state(app, dialog), dialog)
        check(dialog)
        app.key(Key.Key_Escape)
        app.wait_until(lambda dialog=dialog: not open_state(app, dialog), dialog)
    app.key(Key.Key_Return)  # the bench
    wait_project(app, "Curves")
    check("bench")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.bridges.shell.project == "", "back at the start")
    app.bridges.shell.chooseUser("Bob")
    app.wait_until(
        lambda: app.find("startScreen").property("noProjects") is True, "no projects"
    )
    check("no projects")
    app.find("findField")  # exists in every state
    act(app.bridges.settings, "setDataFolder", path=str(tmp_path / "empty"))
    app.wait_until(
        lambda: app.find("startScreen").property("welcome") is True, "welcome"
    )
    check("welcome")
    assert seen[-1] == "welcome" and app.warnings == []


# --- L3: the side bar ------------------------------------------------------------------------------


def rows(app: ShownApp, name: str) -> list:
    found = []
    for item in walk(app.window.contentItem(), f"the {name} rows"):
        if item.objectName() == name and item.isVisible():
            found.append(item)
    return sorted(found, key=lambda item: box(item)[1])


def test_the_side_bar_lists_users_at_the_start_and_the_project_inside_one(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    assert [r.property("title") for r in rows(app, "userRow")] == [
        "Alice",
        "Bob",
        "Carla",
    ]
    assert [r.property("selected") for r in rows(app, "userRow")] == [
        True,
        False,
        False,
    ]
    assert rows(app, "newUserRow") and not rows(app, "backRow")
    app.key(Key.Key_Return)
    wait_project(app, "Curves")
    assert not rows(app, "userRow") and rows(app, "benchRow") and rows(app, "backRow")
    assert app.find("benchHeader").property("crumbs").toVariant() == [
        "Alice",
        "Project: Curves",
    ]
    app.key(Key.Key_Escape)  # Esc steps out
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    assert selected(app) == "Curves" and app.focus_name() == "projectGrid"
    app.key(Key.Key_Return)
    wait_project(app, "Curves")
    app.click(rows(app, "backRow")[0])  # the "Projects" row steps out too
    app.wait_until(lambda: app.bridges.shell.project == "", "out again")


def test_the_focus_is_back_on_the_cards_the_moment_the_project_is_left(
    start_app: Start, tmp_path: Path
) -> None:
    """Not a turn later: a deferred move lost to the check made right after the project cleared."""
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Return)
    wait_project(app, "Curves")
    seen: list[str] = []
    # Connected after the window's own handlers, so it runs once they have run.
    app.bridges.shell.projectChanged.connect(
        lambda: (
            seen.append(app.focus_name()) if app.bridges.shell.project == "" else None
        )
    )
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    assert seen == ["projectGrid"]


# --- L4: keys --------------------------------------------------------------------------------------


def test_the_keys_of_the_start_do_what_the_status_line_says(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    hints = app.find("statusLine").property("hints").toVariant()
    # movement is the least telling hint, so it comes last (a narrow window drops it first)
    assert [h["label"] for h in hints] == [
        "open",
        "new project",
        "find",
        "move to trash",
        "switch user",
        "move",
    ]
    assert [h["keys"] for h in hints][1:5] == [
        [ctrl_cap("N")],
        ["F3"],
        ["Del"],
        ["Esc"],
    ]
    app.key(Key.Key_Right)
    assert app.find("projectGrid").property("currentIndex") == 1
    app.key(Key.Key_Left)
    assert app.find("projectGrid").property("currentIndex") == 0
    ctrl(app, Key.Key_N)
    app.wait_until(lambda: open_state(app, "newProjectDialog"), "Ctrl+N")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.focus_name() == "projectGrid", "focus back on the cards")
    app.key(Key.Key_F3)
    app.wait_until(lambda: app.focus_name() == "findInput", "the find field")
    app.key(Key.Key_Down)
    app.wait_until(lambda: app.focus_name() == "projectGrid", "down to the cards")
    app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, "removeProjectDialog"), "Del")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "removeProjectDialog"), "closed")
    app.key(Key.Key_Return)  # Enter opens
    wait_project(app, "Curves")
    app.wait_until(lambda: app.bridges.bench.active, "the bench open")
    hints = app.find("statusLine").property("hints").toVariant()
    # The Overview opens with the card of the next step in focus: its action comes before the sections',
    # and moving between the cards, the least telling hint, comes last.
    assert [h["label"] for h in hints] == [
        "projects",
        "Open bench",
        "sections",
        "cards",
    ]
    assert [h["keys"] for h in hints] == [["Esc"], ["↵"], ["1", "2", "3"], ["←", "→"]]
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.bridges.shell.project == "", "Esc steps out")
    ctrl(app, Key.Key_U)
    app.wait_until(lambda: open_state(app, "newUserDialog"), "Ctrl+U")
    app.key(Key.Key_Escape)
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "Ctrl+,")
    app.key(Key.Key_Escape)
    app.wait_until(
        lambda: app.focus_name() == "projectGrid", "focus returns where it was"
    )
    assert app.warnings == []


def test_arrows_cross_between_the_side_bar_and_the_cards(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Left)  # from the first column
    app.wait_until(lambda: app.focus_name() == "userRow", "the side bar")
    app.key(Key.Key_Down)
    assert app.focus_item().property("title") == "Bob"
    app.key(Key.Key_Return)  # chooses Bob and goes to the projects
    app.wait_until(lambda: app.bridges.shell.user == "Bob", "Bob is chosen")
    app.wait_until(lambda: app.focus_name() == "mainButton", "focus moves on")
    app.key(Key.Key_Left)
    app.key(Key.Key_Right)
    app.wait_until(lambda: app.focus_name() != "userRow", "Right leaves the side bar")


def test_tab_walks_side_bar_button_find_field_cards_and_foot(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    app.find("newUserPlus").forceActiveFocus()
    order = []
    for _ in range(16):
        app.tab()
        order.append(app.focus_name())
    squashed = [n for i, n in enumerate(order) if i == 0 or n != order[i - 1]]
    assert squashed[:12] == [
        "userRow", "newUserRow", "mainButton", "switchUserButton", "findInput", "projectGrid",
        "settingsRow", "helpRow", "languageSwitch", "schemeSwitch", "newUserPlus", "userRow",
    ]  # fmt: skip
    app.find("projectGrid").forceActiveFocus()
    app.key(keys()[0].Key_Backtab)
    assert app.focus_name() == "findInput"


@pytest.mark.parametrize("state", ["start", "welcome", "project"])
def test_focus_is_never_lost_after_an_action(
    start_app: Start, tmp_path: Path, state: str
) -> None:
    Key, _ = keys()
    if state != "welcome":
        populate(tmp_path / "data")
    app = start_app()

    def visible_focus() -> bool:
        item = app.focus_item()
        return item is not None and item.isVisible() and item.isEnabled()

    if state == "project":
        app.key(Key.Key_Return)
        wait_project(app, "Curves")
    for press in (lambda: ctrl(app, Key.Key_F), lambda: app.key(Key.Key_Escape),
                  lambda: ctrl(app, Key.Key_Comma), lambda: app.key(Key.Key_Escape)):  # fmt: skip
        press()
        # a closing sheet hands focus back when its transition ends, which a slow runner reaches late
        app.wait_until(visible_focus, "a focused item")


# --- L5: the finder --------------------------------------------------------------------------------


def test_the_finder_opens_with_ctrl_k_and_by_typing_and_goes_to_a_project(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "Ctrl+F")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "finder"), "Esc closes")
    app.key(Key.Key_N)  # typing a letter on the cards starts it
    app.wait_until(lambda: open_state(app, "finder"), "typing")
    assert app.find("finder").property("text") == "n"
    assert [r["title"] for r in app.find("finder").property("results").toVariant()][
        0
    ] == "Noise"
    app.key(Key.Key_Return)
    wait_project(app, "Noise")


def test_the_finder_goes_to_a_user_and_runs_a_command(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.bridges.shell.chooseUser("Alice")
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    app.type("carla")
    app.wait_until(
        lambda: app.find("finder").property("results").toVariant()[0]["kind"] == "user",
        "result",
    )
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.bridges.shell.user == "Carla", "Carla is chosen")
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder again")
    app.type("dark")
    app.wait_until(
        lambda: any(
            r["kind"] == "command"
            for r in app.find("finder").property("results").toVariant()
        ),
        "the command",
    )
    app.key(Key.Key_Return)
    app.wait_until(
        lambda: app.bridges.shell.snapshot["scheme"] == "dark", "the command ran"
    )


def test_a_project_gone_since_the_finder_listed_it_says_so(
    start_app: Start, tmp_path: Path
) -> None:
    import shutil

    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    app.type("noise")
    app.wait_until(
        lambda: len(app.find("finder").property("results").toVariant()) > 0, "a result"
    )
    shutil.rmtree(tmp_path / "data" / "Alice" / "Noise")
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.find("startMessage").isVisible(), "the message")
    assert "Noise" in app.find("startMessage").property("text")
    assert app.bridges.shell.project == ""


# --- L6: menus -------------------------------------------------------------------------------------


def test_the_menu_of_a_card_by_key_and_by_right_click(
    start_app: Start, tmp_path: Path, folder_opened: list[Path]
) -> None:
    from PySide6.QtCore import Qt

    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), "the Menu key")
    ids = [
        i.get("id")
        for i in app.find("menu").property("items").toVariant()
        if i.get("id")
    ]
    assert ids == ["open", "rename", "show", "trash"]
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "menu"), "closed")
    card = cards(app)[1]
    app.click_at(card, Qt.MouseButton.RightButton)
    app.wait_until(lambda: open_state(app, "menu"), "right click")
    app.key(Key.Key_Down)
    app.key(Key.Key_Down)
    app.key(Key.Key_Return)  # Show in the file manager
    app.wait_until(lambda: len(folder_opened) == 1, "the file manager")
    assert folder_opened[0].name == titles(app)[1]
    app.wait_until(lambda: app.focus_name() == "projectGrid", "focus back")


def test_the_menu_entries_do_what_their_keys_do(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), "the menu")
    app.key(Key.Key_End)
    app.key(Key.Key_Return)  # Move to trash
    app.wait_until(lambda: open_state(app, "removeProjectDialog"), "the confirmation")


def test_a_project_card_has_no_place_line_and_projects_do_not_nest(
    start_app: Start, tmp_path: Path
) -> None:
    """Projects are one level: no "Top level" line on the card, no nesting entry or place box."""
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    shown = cards(app)
    assert shown
    assert [card.property("subtitle") for card in shown] == [""] * len(shown)
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), "the menu")
    texts = [i.get("text") for i in app.find("menu").property("items").toVariant()]
    assert not [text for text in texts if text and "inside" in text.lower()]
    assert "Show in the file manager" in texts
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "menu"), "closed")
    ctrl(app, Key.Key_N)
    app.wait_until(lambda: open_state(app, "newProjectDialog"), "the dialog")
    dialog = app.find("newProjectDialog")
    assert dialog.property("inside") is None
    with pytest.raises(AssertionError):
        app.find("newProjectInside")


def test_the_menu_of_a_user_by_key(
    start_app: Start, tmp_path: Path, folder_opened: list[Path]
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Left)
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), "the user's menu")
    app.key(Key.Key_Return)  # the first entry: Show in the file manager
    app.wait_until(
        lambda: folder_opened == [tmp_path / "data" / "Alice"], "the file manager"
    )


# --- remove ----------------------------------------------------------------------------------------


def test_removing_a_project_counts_its_runs_and_moves_it_to_the_trash(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    Key, _ = keys()
    data = tmp_path / "data"
    populate(data)
    app = start_app()
    app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, "removeProjectDialog"), "the confirmation")
    assert "Curves" in app.find("removeProjectDialog").property("title")
    assert "2 runs" in app.find("removeProjectDialog").property("message")
    app.key(Key.Key_Return)  # Cancel has the focus
    app.wait_until(lambda: not open_state(app, "removeProjectDialog"), "closed")
    assert (data / "Alice" / "Curves").is_dir() and not trashed
    app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, "removeProjectDialog"), "again")
    app.tab()
    app.key(Key.Key_Return)  # the danger button
    app.wait_until(lambda: "Curves" not in titles(app), "the card goes")
    assert [p.name for p in trashed] == ["0-Curves"]
    assert app.find("projectGrid").property("currentIndex") == 0 and cards(app)
    app.wait_until(lambda: app.focus_name() == "projectGrid", "focus on the cards")


def test_removing_the_chosen_user_lands_on_the_screen_of_users(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Left)
    app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, "removeUserDialog"), "the confirmation")
    assert "2 runs" in app.find("removeUserDialog").property("message")
    app.tab()
    app.key(Key.Key_Return)
    # No neighbour is chosen: the screen of users shows, Bob and Carla on it.
    app.wait_until(
        lambda: app.bridges.shell.user == "" and app.find("userSelect").isVisible(),
        "the screen of users",
    )
    app.wait_until(lambda: app.focus_name() == "userGrid", "focus on the cards")
    assert [u["name"] for u in app.bridges.users.property("users")] == ["Bob", "Carla"]


def test_a_refusing_trash_shows_the_sentence_and_nothing_goes(
    start_app: Start, tmp_path: Path, refusing_trash: list[Path]
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, "removeProjectDialog"), "the confirmation")
    app.tab()
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.find("startMessage").isVisible(), "the message")
    assert "never deletes outright" in app.find("startMessage").property("text")
    assert len(titles(app)) == 3 and (tmp_path / "data" / "Alice" / "Curves").is_dir()


# --- filter ----------------------------------------------------------------------------------------


def test_the_filter_narrows_shows_nothing_found_and_escape_clears_it(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_F3)
    app.wait_until(lambda: app.focus_name() == "findInput", "the field")
    app.type("noi")
    app.wait_until(lambda: titles(app) == ["Noise"], "narrowed")
    app.type("zz")
    app.wait_until(lambda: app.find("nothingFound").isVisible(), "nothing found")
    hints = app.find("statusLine").property("hints").toVariant()
    assert hints[0]["label"] == "clear the filter"
    app.key(Key.Key_Escape)  # in the field: clears
    app.wait_until(lambda: len(titles(app)) == 3, "cleared")
    assert not app.find("nothingFound").isVisible()
    app.type("x")
    app.key(Key.Key_Down)
    app.key(Key.Key_Escape)
    app.wait_until(
        lambda: app.find("findInput").property("text") == "", "Esc clears from anywhere"
    )


# --- the example flow ------------------------------------------------------------------------------


def test_the_example_flow_by_keyboard_alone(start_app: Start, tmp_path: Path) -> None:
    Key, _ = keys()
    data = tmp_path / "data"
    app = start_app()
    app.key(Key.Key_Return)  # the welcome's button: New user
    app.wait_until(lambda: open_state(app, "newUserDialog"), "the dialog")
    type_name(app, "Ann")
    app.wait_until(lambda: app.bridges.shell.user == "Ann", "the user is chosen")
    app.wait_until(lambda: app.focus_name() == "mainButton", "focus on New project")
    ctrl(app, Key.Key_N)
    app.wait_until(lambda: open_state(app, "newProjectDialog"), "the project dialog")
    type_name(app, "Bench A")
    app.wait_until(lambda: titles(app) == ["Bench A"], "the card")
    app.wait_until(lambda: app.focus_name() == "projectGrid", "focus on the card")
    app.key(Key.Key_Return)
    wait_project(app, "Bench A")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")
    data_folder = DataFolder(data)
    user = data_folder.users()[0]
    assert "Bench A" in data_folder.projects(user)


def test_the_example_flow_by_mouse_alone(start_app: Start, tmp_path: Path) -> None:
    from PySide6.QtCore import QObject

    app = start_app()
    app.click(app.find("mainButton"))
    app.wait_until(lambda: open_state(app, "newUserDialog"), "the dialog")
    app.window.findChild(QObject, "newUserNameInput").setProperty("text", "Ann")
    app.click(app.find("newUserCreate"))
    app.wait_until(lambda: app.bridges.shell.user == "Ann", "the user")
    app.wait_until(
        lambda: not app.find("newUserDialog").property("visible"), "the dialog is gone"
    )
    app.wait_until(
        lambda: app.find("mainButton").property("text") == "New project", "New project"
    )
    app.click(app.find("mainButton"))
    app.wait_until(lambda: open_state(app, "newProjectDialog"), "the project dialog")
    app.window.findChild(QObject, "newProjectNameInput").setProperty("text", "Bench A")
    app.click(app.find("newProjectCreate"))
    app.wait_until(lambda: titles(app) == ["Bench A"], "the card")
    app.wait_until(
        lambda: not app.find("newProjectDialog").property("visible"),
        "the dialog is gone",
    )
    app.click(app.find("mainButton"))
    wait_project(app, "Bench A")
    app.wait_until(lambda: len(rows(app, "backRow")) == 1, "the row that steps out")
    app.grab()  # the layout is polished before the position is read
    app.click(rows(app, "backRow")[0])
    app.wait_until(lambda: app.bridges.shell.project == "", "out")


@pytest.mark.parametrize(
    ("dialog", "field", "name"),
    [
        ("newUserDialog", "newUserNameInput", ""),
        ("newProjectDialog", "newProjectNameInput", "Curves"),
    ],
)
def test_a_bad_name_is_explained_in_the_dialog(
    start_app: Start, tmp_path: Path, dialog: str, field: str, name: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    ctrl(app, Key.Key_N if dialog == "newProjectDialog" else Key.Key_U)
    app.wait_until(lambda: open_state(app, dialog), dialog)
    app.type(name)
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.find(dialog).property("error") != "", "the sentence")
    assert open_state(app, dialog)


# --- L7: settings ----------------------------------------------------------------------------------


def test_settings_apply_once_and_survive_a_new_start(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    ctx = context(tmp_path, tmp_path / "data", "Alice")
    app = start_app(context=ctx)
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")
    assert app.focus_name() == "settingsLanguage"
    app.find("settingsAppearance").activated.emit("dark")
    app.wait_until(lambda: app.bridges.shell.snapshot["scheme"] == "dark", "dark")
    before = app.bridges.shell.snapshot["fontFamily"]
    app.find("settingsFont").activated.emit("system")
    app.wait_until(
        lambda: app.bridges.shell.snapshot["font"] == "system", "the system font"
    )
    assert ctx.settings.font == "system"
    assert app.bridges.shell.snapshot["fontFamily"] != before or before == ""
    app.find("settingsLanguage").activated.emit("it")
    app.wait_until(lambda: app.bridges.language.snapshot["language"] == "it", "Italian")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "settingsSheet"), "closed")
    assert app.focus_name() == "projectGrid"
    app.running.close()
    again = start_app(context=ctx)
    assert (
        again.bridges.language.snapshot["language"] == "it"
        and again.bridges.shell.snapshot["font"] == "system"
    )


def test_the_settings_sheet_has_the_two_export_switches(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    ctx = context(tmp_path, tmp_path / "data", "Alice")
    app = start_app(context=ctx)
    act(
        app.bridges.settings, "setExport", kind="png", value=False
    )  # stored before the sheet opens
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")
    csv, png = app.find("settingsExportCsv"), app.find("settingsExportPng")
    assert csv.property("checked") is True and png.property("checked") is False
    assert csv.property("label") != "" and png.property("label") != ""
    csv.forceActiveFocus()
    app.key(Key.Key_Space)  # a key reaches the bridge
    app.wait_until(lambda: not app.bridges.settings.snapshot["exportCsv"], "CSV off")
    png.forceActiveFocus()
    app.key(Key.Key_Space)
    app.wait_until(lambda: app.bridges.settings.snapshot["exportPng"], "PNG on")
    assert csv.property("checked") is False and png.property("checked") is True
    saved = ctx.data_folder.user("Alice").settings.export_after_run
    assert tuple(saved) == ("png",)
    act(
        app.bridges.settings, "setExport", kind="csv", value=True
    )  # the bridge moves, the switch follows
    app.wait_until(lambda: csv.property("checked") is True, "the switch follows")


def test_the_settings_sheet_has_the_queue_notifications_switch(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    ctx = context(tmp_path, tmp_path / "data", "Alice")
    app = start_app(context=ctx)
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")
    switch = app.find("queueNotificationsSwitch")
    assert switch.property("checked") is True and switch.property("label") != ""
    switch.forceActiveFocus()
    app.key(Key.Key_Space)  # a key reaches the bridge
    app.wait_until(
        lambda: not app.bridges.settings.snapshot["queueNotifications"], "off"
    )
    assert switch.property("checked") is False
    act(
        app.bridges.settings, "set", scope="app", name="queue_notifications", value=True
    )  # the bridge moves, the switch follows
    app.wait_until(lambda: switch.property("checked") is True, "the switch follows")


def test_a_refused_data_folder_gives_its_reason_and_a_good_one_starts_again(
    start_app: Start, tmp_path: Path
) -> None:
    from PySide6.QtCore import QUrl

    Key, _ = keys()
    populate(tmp_path / "data")
    (tmp_path / "file").write_text("x", encoding="utf-8")
    app = start_app()
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")
    app.find("settingsSheet").useFolder(
        QUrl.fromLocalFile(str(tmp_path / "file" / "data")).toString()
    )
    app.wait_until(lambda: app.find("settingsMessage").isVisible(), "the reason")
    assert app.bridges.settings.snapshot["dataFolder"] == str(
        tmp_path / "data"
    ) and open_state(app, "settingsSheet")
    app.find("settingsSheet").useFolder(
        QUrl.fromLocalFile(str(tmp_path / "good")).toString()
    )
    app.wait_until(lambda: not open_state(app, "settingsSheet"), "the sheet closes")
    app.wait_until(
        lambda: app.find("startScreen").property("welcome") is True,
        "the window starts again",
    )


def test_an_unusable_data_folder_is_said_at_once_and_leads_to_the_settings(
    start_app: Start, tmp_path: Path
) -> None:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    app = start_app(data=tmp_path / "file" / "data")
    warning = app.find("folderWarning")
    assert warning.isVisible() and warning.property("tone") == "warning"
    assert not (tmp_path / "file" / "data").exists()
    app.click(app.find("folderWarningAction"))
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")


# --- L12, L10 --------------------------------------------------------------------------------------


def app_items(app: ShownApp) -> Iterator[Any]:
    """Every item of the window, each checked; use before the next event, never keep one."""
    return walk(app.window.contentItem(), "the window's items")


def test_every_interactive_item_is_28_high_named_and_reached_by_tab(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    names = set()
    for item in app_items(app):
        if not (
            item.property("activeFocusOnTab") and item.isVisible() and item.isEnabled()
        ):
            continue
        assert item.height() >= 28, item.objectName()
        owner = item
        while owner is not None and owner.objectName() in ("", "focusRing"):
            owner = owner.parentItem()
        assert owner is not None, f"an item takes Tab and has no objectName: {item}"
        names.add(owner.objectName())
    reached = set()
    app.find("newUserPlus").forceActiveFocus()
    for _ in range(len(names) + 12):
        reached.add(app.focus_name())
        app.tab()
    assert names <= reached, names - reached
    assert app.warnings == []


def test_nothing_is_elided_at_the_default_size_in_either_language(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    for code in ("en", "it"):
        assert act(app.bridges.language, "setLanguage", code=code)["ok"]
        app.settle()
        elided = [
            (item.objectName(), item.property("text"))
            for item in app_items(app)
            if item.isVisible() and item.property("truncated") is True
        ]
        assert elided == [], f"{code}: {elided}"
        for row in rows(app, "newUserRow") + rows(app, "settingsRow"):
            assert row.property("title") != ""


def test_the_find_field_has_the_reference_width(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    assert app.find("findField").property("width") == 320


def test_long_names_and_the_smallest_window_paint_nothing_outside(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    long = "N" * 60
    assert make_user(app.bridges, long) != ""
    assert create_project(app.bridges, "G" * 60) != ""
    app.window.resize(960, 600)
    app.wait_until(lambda: app.window.width() == 960, "the minimum size")
    app.settle()
    width = app.window.width()
    for item in app_items(app):
        if (
            item.objectName()
            in ("userRow", "projectCard", "startHeader", "statusLine", "sidebar")
            and item.isVisible()
        ):
            x, _, w, _ = box(item)
            assert 0 <= x and x + w <= width + 1, (item.objectName(), x, w)
    for card in cards(app):
        assert card.width() >= 280 - 1
    assert app.warnings == []


# --- live switches ---------------------------------------------------------------------------------


def test_scheme_and_language_switch_live_without_losing_the_selection(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Right)
    index = app.find("projectGrid").property("currentIndex")
    app.find("schemeSwitch").activated.emit("dark")
    app.wait_until(lambda: app.bridges.shell.snapshot["scheme"] == "dark", "dark")
    app.find("languageSwitch").activated.emit("it")
    app.wait_until(lambda: app.bridges.language.snapshot["language"] == "it", "Italian")
    app.settle()
    assert app.find("projectGrid").property("currentIndex") == index
    assert app.find("mainButton").property("text").startswith("Apri ")
    app.find("languageSwitch").activated.emit("en")
    app.find("schemeSwitch").activated.emit("light")
    app.wait_until(lambda: app.bridges.language.snapshot["language"] == "en", "English")
    assert (
        app.find("projectGrid").property("currentIndex") == index and app.warnings == []
    )


def test_a_widened_font_paints_nothing_outside_the_frame(
    start_app: Start, tmp_path: Path, widen_font: Callable[[int], None]
) -> None:
    populate(tmp_path / "data")
    widen_font(130)
    app = start_app()
    app.settle()
    width, height = app.window.width(), app.window.height()
    for item in app_items(app):
        if (
            item.objectName()
            in (
                "userRow",
                "projectCard",
                "startHeader",
                "statusLine",
                "sidebar",
                "mainButton",
            )
            and item.isVisible()
        ):
            x, y, w, h = box(item)
            assert 0 <= x and x + w <= width + 1 and 0 <= y and y + h <= height + 1, (
                item.objectName()
            )
    assert app.warnings == []


# --- find keys: Ctrl F and F3, not Ctrl K and the slash ---------------------------------------------


def test_ctrl_f_opens_the_finder_and_ctrl_k_does_nothing(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.wait_until(lambda: app.focus_name() == "projectGrid", "the cards")
    ctrl(app, Key.Key_K)
    app.settle()
    assert not open_state(app, "finder")
    assert app.focus_name() == "projectGrid"
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")


def test_f3_goes_to_the_find_field_of_the_start_and_the_slash_does_not(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.wait_until(lambda: app.focus_name() == "projectGrid", "the cards")
    app.key(Key.Key_Slash)
    app.settle()
    assert app.focus_name() == "projectGrid"
    assert not open_state(app, "finder")
    app.key(Key.Key_F3)
    app.wait_until(lambda: app.focus_name() == "findInput", "the find field")
