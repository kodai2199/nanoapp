"""The window and its four screens, driven through `app.create` off-screen (M4 spec, F2 to F6, F8).

Every test works on a temporary data and settings folder with the trash replaced by a fake;
keys go through QTest and nothing waits a fixed time.
"""

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from nanoapp.bridges import AppContext
from nanoapp_core.workspace import Workspace

from tests.bridges_support import make_run
from tests.conftest import ShownApp

pytest_plugins = ("tests.bridges_support",)

SCREENS = Path(__file__).resolve().parent.parent / "src/nanoapp/qml/NanoApp/Screens"
Start = Callable[..., ShownApp]

DARK_SURFACE = "#12161d"
LIGHT_SURFACE = "#f6f8fb"


def keys():
    from PySide6.QtCore import Qt

    return Qt.Key, Qt.KeyboardModifier


def populate(data: Path) -> None:
    """Alice (2 runs, in two groups), Bob (none) and Carla (1 run)."""
    workspace = Workspace(data)
    for name in ("Alice", "Bob", "Carla"):
        workspace.create_user(name)
    make_run(data / "Alice" / "Curves" / "r1", "2026-05-01T10:00:00+02:00")
    make_run(data / "Alice" / "Curves" / "Device A" / "r2", "2026-06-02T10:00:00+02:00")
    (data / "Alice" / "Noise").mkdir()
    make_run(data / "Carla" / "Sweep" / "r1", "2026-04-01T10:00:00+02:00")


def ctrl(app: ShownApp, key) -> None:
    app.key(key, keys()[1].ControlModifier)


def goto_groups(app: ShownApp) -> None:
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: app.screen() == "groupsScreen", "the groups screen")


def goto_bench(app: ShownApp) -> None:
    goto_groups(app)
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: app.screen() == "benchScreen", "the bench screen")


def open_dialog(app: ShownApp, name: str) -> None:
    ctrl(app, keys()[0].Key_N)
    app.wait_until(lambda: app.opened(name), f"{name} to open")


def test_the_example_flow_by_keyboard_alone(start_app: Start, tmp_path: Path) -> None:
    Key, _ = keys()
    app = start_app()
    assert app.screen() == "usersScreen"
    assert app.find("usersWelcome").isVisible()
    assert tmp_path.joinpath("data").exists() is False  # looking made nothing

    open_dialog(app, "newUserDialog")
    app.type("anna")
    app.key(Key.Key_Return)
    app.wait_until(
        lambda: app.row_titles("usersList") == ["anna"], "the new user is listed"
    )
    app.wait_until(lambda: app.focus_name() == "usersList", "focus back on the list")
    assert app.current_row("usersList") == "anna"
    assert not app.find("usersWelcome").isVisible()

    goto_groups(app)
    assert app.bridges.shell.userName == "anna"
    open_dialog(app, "newGroupDialog")
    app.type("curves")
    app.key(Key.Key_Return)
    app.wait_until(
        lambda: app.row_titles("groupsList") == ["curves"], "the new group is listed"
    )
    app.wait_until(lambda: app.focus_name() == "groupsList", "focus back on the list")
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.screen() == "benchScreen", "the bench screen")
    assert "anna" in app.find("benchUser").property("text")
    assert "curves" in app.find("benchGroup").property("text")
    assert app.find("pageHeader").property("path").toVariant() == ["anna", "curves"]
    assert not app.warnings

    workspace = Workspace(tmp_path / "data")
    (user,) = workspace.users()
    assert user.profile.name == "anna"
    assert workspace.groups(user) == ["curves"]


@pytest.mark.parametrize("how", ["escape", "alt-left"])
def test_going_back_leaves_the_group_then_the_user(
    start_app: Start, tmp_path: Path, how: str
) -> None:
    Key, Mod = keys()
    populate(tmp_path / "data")
    app = start_app()

    def back() -> None:
        if how == "escape":
            app.key(Key.Key_Escape)
        else:
            app.key(Key.Key_Left, Mod.AltModifier)

    goto_bench(app)
    assert app.bridges.shell.group != "" and app.bridges.shell.user != ""
    back()
    app.wait_until(lambda: app.screen() == "groupsScreen", "back at the groups")
    assert app.bridges.shell.group == "" and app.bridges.shell.user == "Alice"
    back()
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    assert app.bridges.shell.user == ""
    back()  # nowhere to go
    app.settle()
    assert app.screen() == "usersScreen" and app.depth() == 1


def test_escape_with_a_dialog_open_closes_only_the_dialog(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    open_dialog(app, "newGroupDialog")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not app.opened("newGroupDialog"), "the dialog to close")
    assert app.screen() == "groupsScreen" and app.bridges.shell.user == "Alice"
    app.wait_until(lambda: app.focus_name() == "groupsList", "focus back on the list")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.screen() == "usersScreen", "the next Escape goes back")


@pytest.mark.parametrize("start_at", ["usersScreen", "groupsScreen", "benchScreen"])
def test_settings_open_from_everywhere_once_and_escape_returns(
    start_app: Start, tmp_path: Path, start_at: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    if start_at == "groupsScreen":
        goto_groups(app)
    elif start_at == "benchScreen":
        goto_bench(app)
    depth = app.depth()
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    ctrl(app, Key.Key_Comma)
    app.settle()
    assert app.depth() == depth + 1
    assert not app.find("settingsButton").property("enabled")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.screen() == start_at, "back where we were")
    assert app.depth() == depth
    if start_at == "benchScreen":
        assert (
            app.bridges.shell.group != ""
        )  # opening settings does not leave the group
    assert not app.warnings


def test_the_settings_button_opens_the_settings(start_app: Start) -> None:
    app = start_app()
    assert app.find("pageHeader").property("backLabel") == ""
    app.click(app.find("settingsButton"))
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    assert app.depth() == 2
    assert app.find("pageHeader").property("backLabel") == "Back"


def test_search_filters_and_typing_on_the_list_starts_it(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    assert app.row_titles("usersList") == ["Alice", "Bob", "Carla"]
    assert app.focus_name() == "usersList"
    app.type("b")
    app.wait_until(
        lambda: app.focus_name() == "usersSearchInput", "focus in the search field"
    )
    assert app.find("usersSearch").property("text") == "b"
    app.wait_until(
        lambda: app.row_titles("usersList") == ["Bob"], "the list is filtered"
    )
    assert app.current_row("usersList") == "Bob"
    app.type("zz")
    app.wait_until(lambda: app.row_titles("usersList") == [], "nothing matches")
    assert not app.find("openUser").property("enabled")
    app.key(Key.Key_Escape)
    app.wait_until(
        lambda: app.row_titles("usersList") == ["Alice", "Bob", "Carla"], "cleared"
    )
    assert app.find("usersSearch").property("text") == ""
    assert app.screen() == "usersScreen"  # that Escape only cleared the search

    goto_groups(app)
    assert app.row_titles("groupsList") == ["Curves", "Device A", "Noise"]
    app.type("dev")
    app.wait_until(
        lambda: app.row_titles("groupsList") == ["Device A"], "the groups are filtered"
    )
    app.key(Key.Key_Escape)
    app.wait_until(lambda: len(app.row_titles("groupsList")) == 3, "cleared")


def test_the_last_used_user_is_first_and_selected(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    first = start_app()
    first.bridges.shell.chooseUser("Carla")
    second = start_app(context=first.context)
    assert second.row_titles("usersList") == ["Carla", "Alice", "Bob"]
    assert second.current_row("usersList") == "Carla"


def test_the_last_group_is_selected(start_app: Start, tmp_path: Path) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    app.key(Key.Key_Down)
    assert app.current_row("groupsList") != ""
    chosen = app.current_row("groupsList")
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.screen() == "benchScreen", "the bench")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.screen() == "groupsScreen", "the groups")
    assert app.current_row("groupsList") == chosen


def test_nested_groups_are_indented_and_name_their_parent(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    rows = {row.property("title"): row for row in app.rows("groupsList")}
    assert rows["Device A"].property("leftPadding") > rows["Curves"].property(
        "leftPadding"
    )
    assert "Curves" in rows["Device A"].property("subtitle")
    assert "1 run, the last on" in rows["Device A"].property("subtitle")
    assert "No runs yet" in rows["Noise"].property("subtitle")


def test_a_new_group_inside_another(start_app: Start, tmp_path: Path) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    assert app.current_row("groupsList") == "Curves"
    app.key(Key.Key_Down)  # Device A: the dialog starts inside Curves
    open_dialog(app, "newGroupDialog")
    assert app.find("newGroupInside").property("currentValue") == "Curves"
    app.type("later")
    app.key(Key.Key_Return)
    app.wait_until(lambda: not app.opened("newGroupDialog"), "the dialog to close")
    user = Workspace(tmp_path / "data").user("Alice")
    assert "Curves/later" in Workspace(tmp_path / "data").groups(user)
    assert app.current_row("groupsList") == "later"


def test_removing_a_user_asks_first_and_moves_the_folder(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    Key, _ = keys()
    data = tmp_path / "data"
    populate(data)
    app = start_app()
    app.key(Key.Key_Delete)
    app.wait_until(lambda: app.opened("removeUserDialog"), "the confirmation")
    message = app.find("removeUserDialog").property("message")
    assert "Alice" in message and "with 2 runs," in message
    assert app.focus_name() != "" and (data / "Alice").is_dir()

    app.key(Key.Key_Return)  # focus starts on Cancel
    app.wait_until(lambda: not app.opened("removeUserDialog"), "the dialog to close")
    assert (data / "Alice").is_dir() and not trashed
    assert app.row_titles("usersList") == ["Alice", "Bob", "Carla"]

    app.wait_until(lambda: app.focus_name() == "usersList", "focus back on the list")
    app.key(Key.Key_Delete)
    app.wait_until(lambda: app.opened("removeUserDialog"), "the confirmation")
    app.tab()
    app.key(Key.Key_Return)
    app.wait_until(
        lambda: app.row_titles("usersList") == ["Bob", "Carla"], "the row goes"
    )
    assert not (data / "Alice").exists()
    assert [p.name for p in trashed] == ["0-Alice"]
    app.wait_until(lambda: app.focus_name() == "usersList", "focus back on the list")


def test_removing_a_user_with_the_icon_button(start_app: Start, tmp_path: Path) -> None:
    populate(tmp_path / "data")
    app = start_app()
    buttons = []
    stack = [app.window.contentItem()]
    while stack:
        item = stack.pop()
        if item.objectName() == "removeUser" and item.isVisible():
            buttons.append(item)
        stack.extend(item.childItems())
    assert len(buttons) == 3
    app.click(max(buttons, key=lambda b: b.mapToScene(b.boundingRect().center()).y()))
    app.wait_until(lambda: app.opened("removeUserDialog"), "the confirmation")
    message = app.find("removeUserDialog").property("message")
    assert "Carla" in message and "with 1 run," in message


def test_a_refusing_trash_shows_the_sentence_and_the_row_stays(
    start_app: Start, tmp_path: Path, refusing_trash: list[Path]
) -> None:
    Key, _ = keys()
    data = tmp_path / "data"
    populate(data)
    app = start_app()
    app.key(Key.Key_Delete)
    app.wait_until(lambda: app.opened("removeUserDialog"), "the confirmation")
    app.tab()
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.find("usersMessage").isVisible(), "the message")
    text = app.find("usersMessage").property("text")
    assert "no trash here" in text and "never deletes outright" in text
    assert (data / "Alice").is_dir()
    assert app.row_titles("usersList") == ["Alice", "Bob", "Carla"]
    assert len(refusing_trash) == 1


def test_removing_a_group_names_the_runs_and_goes_to_the_trash(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    Key, _ = keys()
    data = tmp_path / "data"
    populate(data)
    app = start_app()
    goto_groups(app)
    app.key(Key.Key_Delete)  # Curves: two runs, one inside Device A
    app.wait_until(lambda: app.opened("removeGroupDialog"), "the confirmation")
    assert "its subgroups and 2 runs move" in app.find("removeGroupDialog").property(
        "message"
    )
    app.tab()
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.row_titles("groupsList") == ["Noise"], "the groups go")
    assert not (data / "Alice" / "Curves").exists()
    assert len(trashed) == 1


@pytest.mark.parametrize(
    ("typed", "expected"),
    [("", "name first"), ("bob", "already exists")],
)
def test_a_bad_user_name_is_explained_in_the_dialog(
    start_app: Start, tmp_path: Path, typed: str, expected: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    open_dialog(app, "newUserDialog")
    app.type(typed)
    app.key(Key.Key_Return)
    app.wait_until(
        lambda: app.find("newUserName").property("errorText") != "", "the error"
    )
    assert expected in app.find("newUserName").property("errorText")
    assert app.opened("newUserDialog")
    assert len(Workspace(tmp_path / "data").users()) == 3
    app.type("x")  # editing takes the error away
    assert app.find("newUserName").property("errorText") == ""


@pytest.mark.parametrize(
    ("typed", "expected"),
    [("", "name first"), ("noise", "already exists")],
)
def test_a_bad_group_name_is_explained_in_the_dialog(
    start_app: Start, tmp_path: Path, typed: str, expected: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    app.key(Key.Key_Down)
    app.key(Key.Key_Down)  # Noise, top level
    open_dialog(app, "newGroupDialog")
    app.type(typed)
    app.key(Key.Key_Return)
    app.wait_until(
        lambda: app.find("newGroupName").property("errorText") != "", "the error"
    )
    assert expected in app.find("newGroupName").property("errorText")
    assert app.opened("newGroupDialog")


DARK_RAISED = "#1a2029"
LIGHT_RAISED = "#ffffff"


@pytest.mark.parametrize(
    ("scheme", "downs", "surface", "raised"),
    [("dark", 2, DARK_SURFACE, DARK_RAISED), ("light", 1, LIGHT_SURFACE, LIGHT_RAISED)],
)
def test_the_appearance_applies_at_once_and_is_kept_in_the_profile(
    start_app: Start, tmp_path: Path, scheme: str, downs: int, surface: str, raised: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.bridges.shell.chooseUser("Bob")
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    app.find("settingsAppearanceInput").forceActiveFocus()
    for _ in range(downs):
        app.key(Key.Key_Down)
    app.wait_until(lambda: app.bridges.shell.scheme == scheme, f"the scheme {scheme}")
    app.wait_until(lambda: app.window.color().name() == surface, "the window colour")
    # Theme.dark is what colours the header too
    assert app.find("pageHeader").property("color").name() == raised
    assert Workspace(tmp_path / "data").user("Bob").profile.theme == scheme


def test_the_language_choice_is_on_the_users_screen_and_in_the_settings(
    start_app: Start,
) -> None:
    app = start_app()
    assert app.find("languageBox").isVisible()
    assert app.find("languageBox").property("currentValue") == "en"
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    assert app.find("settingsLanguage").property("currentValue") == "en"


def test_a_folder_that_cannot_be_used_is_refused_with_its_reason(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    blocker = tmp_path / "blocker"
    blocker.write_text("not a folder", encoding="utf-8")
    app = start_app()
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    pick_folder(app, blocker / "inside")
    app.wait_until(lambda: app.find("settingsMessage").isVisible(), "the refusal")
    assert "write there" in app.find("settingsMessage").property("text")
    assert app.screen() == "settingsScreen"
    assert app.context.data_folder == tmp_path / "data"
    assert app.find("dataFolderPath").property("text") == str(tmp_path / "data")


def pick_folder(app: ShownApp, folder: Path) -> None:
    """Do what the folder picker does once it is accepted: hand the screen the folder's URL."""
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlEngine, QQmlExpression

    screen = app.find("settingsScreen")
    url = QUrl.fromLocalFile(str(folder)).toString()
    expression = QQmlExpression(
        QQmlEngine.contextForObject(screen), screen, f'useFolder("{url}")'
    )
    expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    app.settle()


def test_a_good_folder_returns_to_the_users_and_lists_its_users(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    other = tmp_path / "other"
    Workspace(other).create_user("Zoe")
    app = start_app()
    goto_groups(app)
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    assert app.find("defaultFolder").property(
        "enabled"
    )  # the data folder is not the default one
    pick_folder(app, other)
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    assert app.depth() == 1
    assert app.row_titles("usersList") == ["Zoe"]
    assert app.bridges.shell.user == ""
    assert AppContext.load(app.context.folders).settings.data_folder == other

    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    assert app.find("defaultFolder").property("enabled")
    app.wait_until(
        lambda: not app.find("stack").property("busy"), "the transition to end"
    )
    app.click(app.find("defaultFolder"))
    app.wait_until(
        lambda: app.screen() == "usersScreen",
        "back at the users: " + app.find("settingsMessage").property("text"),
    )
    assert app.context.data_folder == app.context.folders.data


def test_the_window_size_is_saved_after_a_resize_and_used_next_time(
    start_app: Start, tmp_path: Path
) -> None:
    app = start_app()
    assert (app.window.width(), app.window.height()) == (960, 640)
    app.window.resize(800, 600)
    app.wait_until(
        lambda: app.context.settings.window == (800, 600), "the size to be saved"
    )
    assert AppContext.load(app.context.folders).settings.window == (800, 600)
    again = start_app(context=AppContext.load(app.context.folders))
    assert (again.window.width(), again.window.height()) == (800, 600)


def test_the_window_has_a_minimum_size_and_a_title(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    assert (app.window.minimumWidth(), app.window.minimumHeight()) == (720, 520)
    assert app.window.title() == "NanoApp - Users"
    goto_groups(app)
    assert app.window.title() == "NanoApp - Experiment groups"


def test_every_screen_loads_without_a_qml_warning(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    open_dialog(app, "newUserDialog")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not app.opened("newUserDialog"), "close")
    app.wait_until(lambda: app.focus_name() == "usersList", "focus back on the list")
    app.key(Key.Key_Delete)
    app.wait_until(lambda: app.opened("removeUserDialog"), "confirmation")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not app.opened("removeUserDialog"), "close")
    app.wait_until(lambda: app.focus_name() == "usersList", "focus back on the list")
    goto_bench(app)
    ctrl(app, Key.Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    app.find("settingsAppearanceInput").forceActiveFocus()
    app.key(Key.Key_Down)
    app.key(Key.Key_Down)
    app.wait_until(lambda: app.bridges.shell.scheme == "dark", "dark")
    app.window.resize(720, 520)
    app.settle()
    assert app.warnings == []


def interactive(app: ShownApp) -> set[str]:
    """The names of the visible, enabled items that take Tab."""
    found: set[str] = set()
    stack = [app.window.contentItem()]
    while stack:
        item = stack.pop()
        stack.extend(item.childItems())
        if not (
            item.property("activeFocusOnTab") and item.isVisible() and item.isEnabled()
        ):
            continue
        name = ""
        walker = item
        while walker is not None and not name:
            if walker.objectName() not in ("", "focusRing"):
                name = walker.objectName()
            walker = walker.parentItem()
        assert name, f"an item that takes Tab has no objectName: {item}"
        found.add(name)
    return found


def tab_through(app: ShownApp) -> set[str]:
    """Tab from the screen's first focus until the order comes round; what got focus, with a ring."""
    reached: set[str] = set()
    for _ in range(len(interactive(app)) + 3):
        name = app.focus_name()
        reached.add(name)
        focused = app.focus_item()
        owner = focused
        while owner is not None and owner.objectName() != name:
            owner = owner.parentItem()
        assert ShownApp.ring_visible(owner), f"{name} shows no focus ring"
        app.tab()
    return reached


@pytest.mark.parametrize(
    "state", ["users-empty", "users", "groups-empty", "groups", "settings"]
)
def test_tab_reaches_every_interactive_item_and_each_shows_focus(
    start_app: Start, tmp_path: Path, state: str
) -> None:
    Key, _ = keys()
    if not state.endswith("empty"):
        populate(tmp_path / "data")
    app = start_app()
    if state == "groups-empty":
        app.bridges.users.create("Solo")
        app.wait_until(
            lambda: app.row_titles("usersList") == ["Solo"], "the user is listed"
        )
        app.find("usersList").forceActiveFocus()
        goto_groups(app)
    if state == "groups":
        goto_groups(app)
    if state == "settings":
        ctrl(app, Key.Key_Comma)
        app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    app.settle()
    expected = interactive(app)
    assert expected
    reached = tab_through(app)
    assert expected <= reached, f"Tab never reached {expected - reached}"


def test_only_the_main_window_and_the_settings_import_more_than_quick_and_layouts() -> (
    None
):
    allowed = {
        "Main.qml": {"QtQuick.Controls"},
        "SettingsScreen.qml": {"QtQuick.Dialogs"},
    }
    plain = {
        "QtQuick",
        "QtQuick.Layouts",
        "NanoApp.Theme",
        "NanoApp.Controls",
        "NanoApp.Bridge",
    }
    for path in sorted(SCREENS.glob("*.qml")):
        imports = set(
            re.findall(r"^import\s+([\w.]+)", path.read_text(encoding="utf-8"), re.M)
        )
        extra = imports - plain - allowed.get(path.name, set())
        assert not extra, f"{path.name} imports {extra}"


# --- the stack follows the Shell ---


def settle_transitions(app: ShownApp) -> None:
    app.wait_until(
        lambda: not app.find("stack").property("busy"), "the transition to end"
    )


def open_settings(app: ShownApp) -> None:
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    settle_transitions(app)


@pytest.mark.parametrize("start_at", ["groups", "bench"])
def test_settings_with_the_same_folder_changes_nothing_and_stays(
    start_app: Start, tmp_path: Path, start_at: str
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app) if start_at == "groups" else goto_bench(app)
    before = (app.bridges.shell.user, app.bridges.shell.group, app.depth())
    open_settings(app)
    pick_folder(app, tmp_path / "data")
    app.settle()
    assert app.screen() == "settingsScreen" and app.depth() == before[2] + 1
    assert (app.bridges.shell.user, app.bridges.shell.group) == before[:2]
    assert not app.find("settingsMessage").isVisible()
    app.key(keys()[0].Key_Escape)
    app.wait_until(
        lambda: (
            app.screen() == ("groupsScreen" if start_at == "groups" else "benchScreen")
        ),
        "back",
    )


@pytest.mark.parametrize("start_at", ["groups", "bench"])
def test_settings_with_a_new_folder_leaves_the_user_and_shows_users(
    start_app: Start, tmp_path: Path, start_at: str
) -> None:
    populate(tmp_path / "data")
    Workspace(tmp_path / "other").create_user("Zoe")
    app = start_app()
    goto_groups(app) if start_at == "groups" else goto_bench(app)
    open_settings(app)
    pick_folder(app, tmp_path / "other")
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    assert app.depth() == 1
    assert (app.bridges.shell.user, app.bridges.shell.group) == ("", "")
    assert app.find("pageHeader").property("path").toVariant() == []
    assert app.row_titles("usersList") == ["Zoe"]


def test_a_user_removed_while_chosen_takes_the_stack_back_to_users(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_bench(app)
    assert app.bridges.users.remove("Alice", app.bridges.users.runCount("Alice"))
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    assert app.depth() == 1
    assert (app.bridges.shell.user, app.bridges.shell.group) == ("", "")
    assert app.find("pageHeader").property("path").toVariant() == []
    assert app.row_titles("usersList") == ["Bob", "Carla"]


def test_a_user_removed_under_the_settings_keeps_the_settings_on_users(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    open_settings(app)
    assert app.bridges.users.remove("Alice", app.bridges.users.runCount("Alice"))
    app.settle()
    assert app.screen() == "settingsScreen" and app.depth() == 2
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    assert app.bridges.shell.user == ""


def test_a_group_removed_while_chosen_takes_the_stack_back_to_groups(
    start_app: Start, tmp_path: Path, trashed: list[Path]
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_bench(app)
    path = app.bridges.shell.group
    assert app.bridges.groups.remove(path, app.bridges.groups.runCount(path))
    app.wait_until(lambda: app.screen() == "groupsScreen", "back at the groups")
    assert app.depth() == 2 and app.bridges.shell.group == ""
    assert app.bridges.shell.user == "Alice"


def test_a_failed_choice_of_a_user_leaves_everything_as_it_was(
    start_app: Start, tmp_path: Path
) -> None:
    import shutil

    populate(tmp_path / "data")
    app = start_app()
    shutil.rmtree(tmp_path / "data" / "Alice")
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: app.find("usersMessage").isVisible(), "the message")
    assert "not there any more" in app.find("usersMessage").property("text")
    assert app.screen() == "usersScreen" and app.depth() == 1
    assert app.bridges.shell.user == ""
    # The list was read again: the row is gone and the message does not come back.
    assert app.row_titles("usersList") == ["Bob", "Carla"]
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: app.screen() == "groupsScreen", "the next user opens")
    assert app.bridges.shell.user == "Bob"


# --- lists are never stale ---


def test_the_users_list_follows_the_disk_when_the_window_is_active_again(
    start_app: Start, tmp_path: Path
) -> None:
    import shutil

    data = tmp_path / "data"
    populate(data)
    app = start_app()
    shutil.rmtree(data / "Bob")
    Workspace(data).create_user("Dora")
    assert app.row_titles("usersList") == [
        "Alice",
        "Bob",
        "Carla",
    ]  # nothing has told it yet
    app.window.activeChanged.emit()
    app.wait_until(
        lambda: app.row_titles("usersList") == ["Alice", "Carla", "Dora"],
        "the list to follow",
    )
    assert app.current_row("usersList") == "Alice"


def test_the_groups_list_follows_the_disk_when_the_screen_is_shown_again(
    start_app: Start, tmp_path: Path
) -> None:
    import shutil

    data = tmp_path / "data"
    populate(data)
    app = start_app()
    goto_groups(app)
    open_settings(app)
    shutil.rmtree(data / "Alice" / "Noise")
    (data / "Alice" / "Fresh").mkdir()
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: app.screen() == "groupsScreen", "back at the groups")
    app.wait_until(
        lambda: app.row_titles("groupsList") == ["Curves", "Device A", "Fresh"],
        "the list to follow",
    )


def test_the_users_list_is_read_again_when_the_screen_is_shown_again(
    start_app: Start, tmp_path: Path
) -> None:
    data = tmp_path / "data"
    populate(data)
    app = start_app()
    goto_groups(app)
    Workspace(data).create_user("Dora")
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    app.wait_until(
        lambda: "Dora" in app.row_titles("usersList"), "the new user is listed"
    )


# --- dates, names, focus, layout ---


def italian(tmp_path: Path) -> Path:
    i18n = tmp_path / "i18n"
    i18n.mkdir()
    (i18n / "app_it.qm").write_bytes(
        b""
    )  # a language that is offered; its texts do not matter here
    return i18n


def subtitle(app: ShownApp, title: str) -> str:
    return next(
        r.property("subtitle")
        for r in app.rows("usersList")
        if r.property("title") == title
    )


def test_dates_are_written_out_in_the_language_of_the_app(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(i18n=italian(tmp_path))
    assert "1 Apr 2026" in subtitle(app, "Carla")
    assert "2 Jun 2026" in subtitle(app, "Alice")
    assert app.bridges.language.setLanguage("it")
    app.wait_until(
        lambda: "1 apr 2026" in subtitle(app, "Carla"), "the date in Italian"
    )
    assert "2 giu 2026" in subtitle(app, "Alice")
    assert app.bridges.language.setLanguage("en")
    app.wait_until(
        lambda: "1 Apr 2026" in subtitle(app, "Carla"), "the date in English"
    )


def test_the_name_fields_take_at_most_80_characters(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    open_dialog(app, "newUserDialog")
    assert app.find("newUserNameInput").property("maximumLength") == 80
    app.type("a" * 100)
    assert len(app.find("newUserNameInput").property("text")) == 80
    assert app.find("usersSearchInput").property("maximumLength") == 80
    app.key(keys()[0].Key_Escape)
    goto_groups_after_dialog(app)
    open_dialog(app, "newGroupDialog")
    assert app.find("newGroupNameInput").property("maximumLength") == 80


def goto_groups_after_dialog(app: ShownApp) -> None:
    app.wait_until(lambda: not app.opened("newUserDialog"), "the dialog to close")
    goto_groups(app)


def test_a_name_with_no_letter_or_digit_is_refused_in_the_dialog(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    open_dialog(app, "newUserDialog")
    app.type("..")
    app.key(keys()[0].Key_Return)
    app.wait_until(
        lambda: app.find("newUserName").property("errorText") != "", "the error"
    )
    assert "letter or digit" in app.find("newUserName").property("errorText")
    assert app.opened("newUserDialog")


def test_a_slash_in_a_group_name_makes_one_group(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)
    app.key(keys()[0].Key_Down)
    app.key(keys()[0].Key_Down)
    app.key(keys()[0].Key_Down)  # Noise: top level
    open_dialog(app, "newGroupDialog")
    app.type("x/y")
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: not app.opened("newGroupDialog"), "the dialog to close")
    user = Workspace(tmp_path / "data").user("Alice")
    groups = Workspace(tmp_path / "data").groups(user)
    assert "x_y" in groups and not any(g == "x" or g.startswith("x/") for g in groups)


def test_keys_typed_while_a_dialog_fades_out_reach_the_list(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    assert app.find("usersList").property("currentIndex") == 0
    open_dialog(app, "newUserDialog")
    app.key(Key.Key_Escape)
    app.key(Key.Key_Down)  # no waiting: the dialog is still leaving
    assert app.find("usersList").property("currentIndex") == 1
    assert app.focus_name() == "usersList"


def test_closing_twice_and_after_a_failed_load_is_safe(
    tmp_path: Path, qapp: object
) -> None:
    from nanoapp.app import create
    from nanoapp.bridges import AppContext
    from nanoapp_core.names import SystemFolders
    from nanoapp_core.settings import AppSettings
    from PySide6.QtQml import QQmlEngine

    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    context = AppContext(folders, AppSettings(data_folder=tmp_path / "data"))
    running = create(context)
    running.close()
    running.close()
    assert running.window is None
    broken = tmp_path / "qml" / "NanoApp" / "Screens"
    broken.mkdir(parents=True)
    (broken / "qmldir").write_text(
        "module NanoApp.Screens\nMain 1.0 Main.qml\n", encoding="utf-8"
    )
    (broken / "Main.qml").write_text(
        "import QtQuick\nItem { nope: 1 }\n", encoding="utf-8"
    )
    failed = create(context, qml_dir=tmp_path / "qml")
    assert failed.window is None and failed.warnings
    failed.close()
    failed.close()
    assert QQmlEngine is not None


def test_the_translator_of_a_closed_app_is_gone(tmp_path: Path, qapp: object) -> None:
    from nanoapp.app import create
    from nanoapp.bridges import AppContext
    from nanoapp_core.names import SystemFolders
    from nanoapp_core.settings import AppSettings
    from PySide6.QtCore import QCoreApplication, QTranslator

    from tests.test_bridges_language import compile_qm

    compile_qm(tmp_path / "i18n", "it", "Ciao")
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    context = AppContext(
        folders, AppSettings(data_folder=tmp_path / "data", language="it")
    )
    running = create(context, i18n_dir=tmp_path / "i18n")
    assert QCoreApplication.translate("probe", "Hello") == "Ciao"
    running.close()
    assert QCoreApplication.translate("probe", "Hello") == "Hello"
    assert QTranslator is not None


def top_of(app: ShownApp, name: str) -> float:
    item = app.find(name)
    return item.mapToScene(item.boundingRect().topLeft()).y()


def test_the_search_fields_of_users_and_groups_sit_at_the_same_height(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    users_top = top_of(app, "usersSearch")
    column = app.find("usersList").parentItem()
    search = app.find("usersSearch")
    assert search.width() >= column.width() - 1  # the search field spans the column
    goto_groups(app)
    settle_transitions(app)
    assert top_of(app, "groupsSearch") == users_top


def test_the_language_choice_is_in_the_bottom_row_left_of_the_buttons(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    language, new, open_ = (app.find(n) for n in ("languageBox", "newUser", "openUser"))
    assert abs(top_of(app, "languageBox") - top_of(app, "newUser")) < 2
    assert (
        language.mapToScene(language.boundingRect().topRight()).x()
        < new.mapToScene(new.boundingRect().topLeft()).x()
    )
    assert top_of(app, "languageBox") > top_of(app, "usersList")
    assert not [
        i
        for i in language.childItems()
        if i.property("text") == "Language" and i.isVisible()
    ]
    assert open_.isVisible()


# --- translations: the texts on screen follow the language, with no restart ---


def pick_language(app: ShownApp, box: str, code: str) -> None:
    """Choose `code` in the language box `box` the way a person does: focus it, press Down or Up."""
    Key, _ = keys()
    entries = [e["code"] for e in app.bridges.language.languages]
    now = entries.index(app.bridges.language.language)
    app.find(box + "Input").forceActiveFocus()
    app.settle()
    for _ in range(abs(entries.index(code) - now)):
        app.key(Key.Key_Down if entries.index(code) > now else Key.Key_Up)
    app.wait_until(
        lambda: app.bridges.language.language == code, f"{code} to be chosen"
    )


def test_the_texts_follow_the_language_without_a_restart(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    assert app.find("newUser").property("text") == "New user"
    assert app.find("usersSearch").property("placeholderText") == "Search users"
    assert subtitle(app, "Carla").startswith("1 run, the last on")
    assert subtitle(app, "Alice").startswith("2 runs, the last on")

    assert app.bridges.language.setLanguage("it")
    app.wait_until(
        lambda: app.find("newUser").property("text") == "Nuovo utente", "Italian"
    )
    assert app.find("openUser").property("text") == "Apri"
    assert app.find("usersSearch").property("placeholderText") == "Cerca utenti"
    assert subtitle(app, "Carla").startswith("1 misura, l’ultima il")
    assert subtitle(app, "Alice").startswith("2 misure, l’ultima il")
    assert app.find("pageHeader").property("title") == "Utenti"

    app.key(Key.Key_Delete)
    app.wait_until(lambda: app.opened("removeUserDialog"), "the confirmation")
    dialog = app.find("removeUserDialog")
    assert dialog.property("title") == "Rimuovi utente"
    assert dialog.property("confirmText") == "Sposta nel cestino"
    assert "con\u00a02\u00a0misure," in dialog.property("message")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not app.opened("removeUserDialog"), "the dialog to close")

    assert app.bridges.language.setLanguage("en")
    app.wait_until(
        lambda: app.find("newUser").property("text") == "New user", "English again"
    )
    assert subtitle(app, "Alice").startswith("2 runs, the last on")
    assert not app.warnings


def test_the_screens_after_the_users_are_translated_too(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    goto_groups(app)  # choosing a user brings back that user's language
    assert app.bridges.language.setLanguage("it")
    app.wait_until(
        lambda: app.find("pageHeader").property("title") == "Gruppi di esperimenti",
        "the groups screen in Italian",
    )
    assert app.find("newGroup").property("text") == "Nuovo gruppo"
    assert "1 misura, l’ultima il" in next(
        r.property("subtitle")
        for r in app.rows("groupsList")
        if r.property("title") == "Device A"
    )
    assert (
        next(
            r.property("subtitle")
            for r in app.rows("groupsList")
            if r.property("title") == "Noise"
        )
        == "Ancora nessuna misura"
    )
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    assert app.find("pageHeader").property("title") == "Impostazioni"
    assert app.find("openFolder").property("text") == "Apri nel gestore di file"
    assert app.find("settingsLanguage").property("label") == "Lingua"


def test_the_language_of_a_user_comes_back_when_that_user_is_chosen(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app()
    app.key(Key.Key_Return)  # Alice
    app.wait_until(lambda: app.screen() == "groupsScreen", "the groups screen")
    assert app.bridges.language.setLanguage("it")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    # the profile of the user left keeps Italian, and the window stays in it
    app.key(Key.Key_Down)  # Bob: English
    assert app.current_row("usersList") == "Bob"
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.screen() == "groupsScreen", "Bob's groups")
    assert app.bridges.language.language == "en"
    app.wait_until(
        lambda: app.find("newGroup").property("text") == "New group", "English"
    )
    app.key(Key.Key_Escape)
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    app.wait_until(lambda: app.focus_name() == "usersList", "focus on the list")
    for _ in range(3):  # Alice again; the list puts the last user chosen first
        if app.current_row("usersList") != "Alice":
            app.key(Key.Key_Down)
    assert app.current_row("usersList") == "Alice"
    app.key(Key.Key_Return)
    app.wait_until(lambda: app.screen() == "groupsScreen", "Alice's groups")
    assert app.bridges.language.language == "it"
    app.wait_until(
        lambda: app.find("newGroup").property("text") == "Nuovo gruppo", "Italian"
    )


def test_the_language_box_on_the_users_screen_changes_the_whole_window(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app()
    pick_language(app, "languageBox", "it")
    app.wait_until(
        lambda: app.find("newUser").property("text") == "Nuovo utente",
        "the buttons in Italian",
    )
    assert app.find("pageHeader").property("title") == "Utenti"
    assert subtitle(app, "Alice").startswith("2 misure, l’ultima il")
    assert app.find("languageBox").property("currentValue") == "it"
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    assert app.find("settingsLanguage").property("currentValue") == "it"
    assert app.find("pageHeader").property("title") == "Impostazioni"
    assert not app.warnings


# --- warnings at the start: an unusable data folder, a damaged settings file ---


def test_no_warning_when_all_is_well(start_app: Start) -> None:
    app = start_app()
    assert not app.find("usersFolderWarning").isVisible()
    assert not app.find("usersSettingsWarning").isVisible()


def test_an_unusable_data_folder_is_said_at_once_and_leads_to_the_settings(
    start_app: Start, tmp_path: Path
) -> None:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    app = start_app(data=tmp_path / "file" / "data")
    warning = app.find("usersFolderWarning")
    assert warning.isVisible()
    assert warning.property("tone") == "warning"
    assert "NanoApp may not write there" in warning.property("text")
    assert "Not a directory" in warning.property("text")
    assert not (tmp_path / "file" / "data").exists()  # saying it made nothing
    app.click(app.find("usersFolderWarningAction"))
    app.wait_until(lambda: app.screen() == "settingsScreen", "the settings")
    # Fixing the folder there clears the warning back on the Users screen.
    good = tmp_path / "good"
    assert app.bridges.settings.setDataFolder(str(good))
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: app.screen() == "usersScreen", "back at the users")
    app.wait_until(lambda: not warning.isVisible(), "the warning to go")


def test_the_warning_follows_the_folder_when_the_screen_refreshes(
    start_app: Start, tmp_path: Path
) -> None:
    app = start_app()
    assert not app.find("usersFolderWarning").isVisible()
    (tmp_path / "file").write_text("x", encoding="utf-8")
    app.context.settings.data_folder = tmp_path / "file" / "data"
    app.find("usersScreen").refresh.emit()
    app.wait_until(lambda: app.find("usersFolderWarning").isVisible(), "the warning")


def test_a_damaged_settings_file_is_said_once_and_can_be_closed(
    start_app: Start, tmp_path: Path
) -> None:
    from nanoapp_core.names import SystemFolders
    from nanoapp_core.settings import DAMAGED_SUFFIX, SETTINGS_FILE

    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    folders.settings.mkdir()
    (folders.settings / SETTINGS_FILE).write_text("{oops", encoding="utf-8")
    app = start_app(context=AppContext.load(folders))
    warning = app.find("usersSettingsWarning")
    assert warning.isVisible()
    kept = folders.settings / (SETTINGS_FILE + DAMAGED_SUFFIX)
    assert str(kept) in warning.property("text")
    assert kept.read_text(encoding="utf-8") == "{oops"
    warning.closed.emit()  # what its close button does
    app.wait_until(lambda: not warning.isVisible(), "the warning to close")
