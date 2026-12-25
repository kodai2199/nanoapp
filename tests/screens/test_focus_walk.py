"""The rule of the focus (M4.1 step 5): after every change of state it is on the main item of the state shown.

One walk performs every action of the window in sequence, twice over, and after each asserts that the focused
item is visible, enabled and inside the frame or the open overlay, that it shows its ring (every action here
came from the keyboard) and that no QML warning was logged. Nothing waits a fixed time.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QObject, Qt

from nanoapp_core.datafolder import DataFolder
from tests.bridges_support import settle
from tests.conftest import ShownApp
from tests.harness.items import within
from tests.screens.test_screens import (
    Start,
    keys,
    open_state,
    populate,
    rows,
    titles,
    wait_project,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

OVERLAYS = (
    "newUserDialog",
    "newProjectDialog",
    "renameProjectDialog",
    "removeUserDialog",
    "removeProjectDialog",
    "settingsSheet",
    "finder",
    "menu",
)


def faded(app: ShownApp, name: str) -> bool:
    """The overlay is closed and its fade is over: `opened` goes false as the fade begins, and a
    popup gives the focus back only when the fade ends, on a busy machine well after the next key."""
    return not app.find(name).property("visible")


def usable(app: ShownApp) -> bool:
    """The focus sits on a visible, enabled item of the open overlay, or of the frame when none is open."""
    item = app.focus_item()
    if item is None or not item.isVisible() or not item.isEnabled():
        return False
    opened = [name for name in OVERLAYS if open_state(app, name)]
    if opened:
        return any(
            within(item, app.find(name).property("contentItem")) for name in opened
        )
    return within(item, app.find("frame"))


def check(app: ShownApp, what: str, ring: bool = True) -> None:
    # What the action queued for the next turn of the loop (a deferred focus move) runs first: the
    # next key of the walk comes after it, as it does from a person.
    settle()
    try:
        app.wait_until(lambda: usable(app), f"a usable focus after: {what}")
    except pytest.fail.Exception:
        opened = [n for n in OVERLAYS if open_state(app, n)]
        pytest.fail(
            f"no usable focus after: {what} (on {app.focus_names()}, "
            f"item {app.focus_item()}, overlays open: {opened})"
        )
    if ring:
        # The state changed by the keyboard: the ring is on.
        app.wait_until(
            lambda: app.focus_item().property("visualFocus") is not False,
            f"the ring after: {what} (on {app.focus_names()})",
        )
    assert app.warnings == [], f"{what}: {app.warnings}"


def settled(app: ShownApp, what: str) -> None:
    """No overlay is open any more (a closing one fades out first), and the focus is usable."""
    app.wait_until(
        lambda: all(faded(app, name) for name in OVERLAYS),
        f"the overlay closed after: {what}",
    )
    check(app, what)


def instruments_main(app: ShownApp) -> str:
    """The item an open instruments puts the focus on: its grid when it shows one, else its main action, else the Instruments row."""
    instruments = app.bridges.instruments
    if app.find("instrumentGrid").isVisible():
        return "instrumentGrid"
    if app.find("emptyAdd").isVisible():
        return "emptyAdd"
    return "experimentsButton" if instruments.active else "instrumentsRow"


def in_the_project(app: ShownApp, what: str) -> None:
    """A project was opened: once its instruments have finished opening, the focus is on the instruments' main item.

    The instruments open on a thread, so before that the focus is on the Instruments row and after it on the main
    action (when the instruments have one): both orders end on the same item, which is what this waits for.
    """
    instruments = app.bridges.instruments
    app.bridges.shell.setSection("instruments")  # a project opens on its overview
    app.wait_until(
        lambda: (
            instruments.active
            and not instruments.opening
            and not instruments.closing
            and app.focus_name() == instruments_main(app)
        ),
        f"the focus on {instruments_main(app)} once the instruments opened, after: {what} "
        f"(on {app.focus_names()})",
    )


def walk(app: ShownApp, folder_opened: list[Path], round_: int) -> None:
    from PySide6.QtCore import Qt

    Key, Mod = keys()
    shell = app.bridges.shell

    def press(key, what: str, modifier=None) -> None:
        app.key(key, modifier)
        check(app, what)

    def ctrl(key, what: str) -> None:
        press(key, what, Mod.ControlModifier)

    def opened(name: str, what: str) -> None:
        app.wait_until(lambda: open_state(app, name), what)
        check(app, what)

    def cancel(name: str) -> None:
        app.key(Key.Key_Escape)
        app.wait_until(lambda: faded(app, name), f"{name} closed")
        check(app, f"{name} cancelled")

    def confirm_removal(name: str) -> None:
        app.tab()  # Cancel has focus, the danger button is next
        app.key(Key.Key_Return)
        app.wait_until(lambda: faded(app, name), f"{name} closed")
        check(app, f"{name} confirmed")

    def leave() -> None:
        if shell.project != "":
            app.key(Key.Key_Escape)  # the instruments go back to the overview
            app.wait_until(lambda: shell.section == "overview", "the overview")
            app.key(Key.Key_Escape)
            app.wait_until(lambda: shell.project == "", "out of the project")
        check(app, "stepped out")
        assert app.focus_name() == "projectGrid"

    def enter_project(what: str) -> None:
        app.key(Key.Key_Return)
        wait_project(
            app, shell.project or app.find("projectGrid").property("model")[0]["path"]
        )
        check(app, what)
        in_the_project(app, what)

    check(app, "the start")
    app.find("projectGrid").setProperty("currentIndex", 0)
    assert app.focus_name() == "projectGrid"

    # Open a project, step out, open it again.
    enter_project("open a project")
    leave()
    enter_project("open it again")
    leave()
    # The header button.
    app.find("mainButton").forceActiveFocus()
    enter_project("the header button")
    leave()
    # Esc in the grid with nothing to clear does nothing harmful.
    press(Key.Key_Left, "left to the side bar")
    press(Key.Key_Right, "right to the cards")
    # The finder: by key, to a project, by typing, closed.
    ctrl(Key.Key_F, "Ctrl+F")
    opened("finder", "the finder opens")
    app.type("Noise")
    app.key(Key.Key_Return)
    app.wait_until(lambda: shell.project == "Noise", "the finder goes to the project")
    settled(app, "the finder went to a project")
    in_the_project(app, "the finder went to a project")
    leave()
    app.type("n")
    opened("finder", "typing opens the finder")
    cancel("finder")
    # The finder runs a command (a new project dialog), then cancel.
    ctrl(Key.Key_F, "Ctrl+F again")
    opened("finder", "the finder opens again")
    app.type("new project")
    app.key(Key.Key_Return)
    opened("newProjectDialog", "the finder ran New project")
    cancel("newProjectDialog")
    # The find field of the start.
    press(Key.Key_F3, "the find field")
    app.type("zzz")
    check(app, "nothing found")
    press(Key.Key_Escape, "clear the filter")
    # Esc in the field clears it and the focus stays there; Down goes on to the cards.
    app.wait_until(lambda: app.focus_name() == "findInput", "focus in the find field")
    press(Key.Key_Down, "down to the cards")
    app.wait_until(lambda: app.focus_name() == "projectGrid", "focus on the cards")
    # Each menu entry of a project.
    for entry, downs in (("open", 0), ("rename", 1), ("show", 2), ("trash", 3)):
        press(Key.Key_Menu, f"the project menu for {entry}")
        opened("menu", f"the project menu opens for {entry}")
        for _ in range(downs):
            app.key(Key.Key_Down)
        before = len(folder_opened)
        app.key(Key.Key_Return)
        if entry == "open":
            app.wait_until(lambda: shell.project != "", "the menu opened the project")
            settled(app, "menu: open")
            in_the_project(app, "menu: open")
            leave()
        elif entry == "rename":
            opened("renameProjectDialog", "menu: rename")
            cancel("renameProjectDialog")
            assert app.focus_name() == "projectGrid"
        elif entry == "show":
            app.wait_until(lambda: len(folder_opened) > before, "menu: show")
            settled(app, "menu: show")
            assert app.focus_name() == "projectGrid"
        else:
            opened("removeProjectDialog", "menu: trash")
            cancel("removeProjectDialog")
            assert app.focus_name() == "projectGrid"
    # Each menu entry of a user.
    press(Key.Key_Left, "to the users")
    assert app.focus_name() == "userRow"
    for entry, downs in (("show", 0), ("trash", 1)):
        press(Key.Key_Menu, f"the user menu for {entry}")
        opened("menu", f"the user menu opens for {entry}")
        for _ in range(downs):
            app.key(Key.Key_Down)
        before = len(folder_opened)
        app.key(Key.Key_Return)
        if entry == "show":
            app.wait_until(lambda: len(folder_opened) > before, "user menu: show")
            settled(app, "user menu: show")
        else:
            opened("removeUserDialog", "user menu: trash")
            cancel("removeUserDialog")
    press(Key.Key_Right, "back to the cards")
    # The dialogs, confirmed and cancelled.
    ctrl(Key.Key_N, "Ctrl+N")
    opened("newProjectDialog", "new project")
    cancel("newProjectDialog")
    ctrl(Key.Key_N, "Ctrl+N again")
    opened("newProjectDialog", "new project again")
    app.type(f"Fresh{round_}")
    app.key(Key.Key_Return)
    settled(app, "new project created")
    assert app.focus_name() == "projectGrid"
    ctrl(Key.Key_U, "Ctrl+U")
    opened("newUserDialog", "new user")
    cancel("newUserDialog")
    ctrl(Key.Key_U, "Ctrl+U again")
    opened("newUserDialog", "new user again")
    app.type(f"Zed{round_}")
    app.key(Key.Key_Return)
    app.wait_until(lambda: shell.user == f"Zed{round_}", "the new user is chosen")
    settled(app, "new user created")
    # The settings sheet, left by Esc and by its button.
    ctrl(Key.Key_Comma, "Ctrl+,")
    opened("settingsSheet", "settings")
    cancel("settingsSheet")
    ctrl(Key.Key_Comma, "Ctrl+, again")
    opened("settingsSheet", "settings again")
    app.find("closeSettings").forceActiveFocus()
    app.key(Key.Key_Return)
    settled(app, "settings closed by its button")
    # Remove the user just made, then go back to Alice and remove the project just made.
    chosen = next(
        row for row in rows(app, "userRow") if row.property("title") == f"Zed{round_}"
    )
    chosen.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    check(app, "the user row")
    press(Key.Key_Delete, "Delete on the user")
    opened("removeUserDialog", "remove user")
    cancel("removeUserDialog")
    press(Key.Key_Delete, "Delete on the user again")
    opened("removeUserDialog", "remove user again")
    confirm_removal("removeUserDialog")
    app.wait_until(lambda: shell.user != f"Zed{round_}", "the user is gone")
    settled(app, "user removed")
    # No user is chosen for us: the screen of users shows; Alice's card and Enter bring the projects back.
    app.wait_until(
        lambda: shell.user == "" and app.find("userSelect").isVisible(),
        "the screen of users",
    )
    app.wait_until(
        lambda: app.focus_name() == "userGrid", "the focus on the user cards"
    )
    names = [u["name"] for u in app.bridges.users.property("users")]
    app.find("userGrid").setProperty("currentIndex", names.index("Alice"))
    press(Key.Key_Return, "Enter on Alice")
    app.wait_until(lambda: shell.user == "Alice", "back to Alice")
    settled(app, "Alice chosen")
    app.wait_until(lambda: f"Fresh{round_}" in titles(app), "the project card")
    app.find("projectGrid").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    # Select the new project card by name, remove it.
    index = titles(app).index(f"Fresh{round_}")
    app.find("projectGrid").setProperty("currentIndex", index)
    press(Key.Key_Delete, "Delete on the project")
    opened("removeProjectDialog", "remove project")
    cancel("removeProjectDialog")
    press(Key.Key_Delete, "Delete on the project again")
    opened("removeProjectDialog", "remove project again")
    confirm_removal("removeProjectDialog")
    app.wait_until(lambda: f"Fresh{round_}" not in titles(app), "the project is gone")
    settled(app, "project removed")
    assert app.focus_name() == "projectGrid"


def test_every_action_leaves_the_focus_on_the_main_item_of_the_state(
    start_app: Start,
    tmp_path: Path,
    folder_opened: list[Path],
    trashed: list[Path],
) -> None:
    data = tmp_path / "data"
    populate(data)
    app = start_app()
    shell = app.bridges.shell
    for round_ in (1, 2):
        walk(app, folder_opened, round_)
    # The data folder changed from inside a project: the welcome, then back to the users.
    app.key(keys()[0].Key_Return)
    wait_project(app, shell.project or "Curves")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert app.bridges.settings.setDataFolder(str(empty))
    app.wait_until(lambda: shell.project == "" and shell.user == "", "the welcome")
    check(app, "the data folder emptied")
    assert app.focus_name() == "mainButton"
    assert app.bridges.settings.setDataFolder(str(data))
    # The users are there again, but none is chosen for us: the screen of users has the focus.
    app.wait_until(
        lambda: app.find("userSelect").isVisible() and app.focus_name() == "userGrid",
        "the screen of users",
    )
    assert shell.user == ""
    check(app, "the data folder back")
    assert DataFolder(data).users()


def test_the_focus_ends_on_the_instruments_item_when_the_instruments_open_first(
    instruments_screen,  # noqa: ANN001
) -> None:
    from tools.fakes import instruments as instruments_fake
    from tests.bridges_support import until

    screen = instruments_screen(instruments_fake.empty_view())
    until(lambda: screen.instruments.active, what="the instruments opened")
    screen.shown.wait_until(
        lambda: screen.shown.focus_name() == "emptyAdd", "the empty card's button"
    )
    assert screen.shown.warnings == []


def test_the_focus_ends_on_the_instruments_item_when_the_instruments_open_after(
    instruments_screen,  # noqa: ANN001
) -> None:
    """The open is held until the focus has settled on the Instruments row, then it ends."""
    import threading

    from tools.fakes import instruments as instruments_fake
    from tests.bridges_support import until

    released = threading.Event()
    screen = instruments_screen(
        instruments_fake.empty_view(), setup=lambda live: released.wait(10)
    )
    try:
        screen.shown.wait_until(
            lambda: screen.shown.focus_name() == "instrumentsRow",
            "the Instruments row first",
        )
        assert not screen.instruments.active
    finally:
        released.set()
    until(lambda: screen.instruments.active, what="the instruments opened")
    screen.shown.wait_until(
        lambda: screen.shown.focus_name() == "emptyAdd", "the empty card's button"
    )
    assert screen.shown.warnings == []


# --- the instruments screen (M5 step 7) ------------------------------------------------------------------

INSTRUMENTS_OVERLAYS = (
    "addInstrumentSheet",
    "removeInstrumentDialog",
    "renameDialog",
    "addressDialog",
    "instrumentMenu",
    "finder",
    "settingsSheet",
)


def test_the_focus_is_always_usable_walking_the_instruments_and_its_overlays(
    instruments_screen,
) -> None:  # noqa: ANN001
    from PySide6.QtCore import Qt

    from tools.fakes import instruments as instruments_fake
    from tests.bridges_support import until

    screen = instruments_screen(instruments_fake.attention_view())
    until(lambda: screen.instruments.active, what="the instruments")
    app = screen.shown
    app.settle()

    def good(what: str) -> None:
        app.wait_until(
            lambda: (
                app.focus_item() is not None
                and app.focus_item().isVisible()
                and app.focus_item().isEnabled()
            ),
            f"a usable focus after: {what} (on {app.focus_names()})",
        )
        assert app.warnings == [], f"{what}: {app.warnings}"

    good("entering")
    for step in range(40):
        app.key(Qt.Key.Key_Tab)
        good(f"Tab {step}")
    for step in range(40):
        app.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        good(f"Shift+Tab {step}")
    for name, open_it in (
        ("addInstrumentSheet", lambda: screen.ctrl(Qt.Key.Key_I)),
        ("finder", lambda: screen.ctrl(Qt.Key.Key_F)),
        ("settingsSheet", lambda: screen.ctrl(Qt.Key.Key_Comma)),
    ):
        screen.focus_on(app.find("instrumentGrid"))
        open_it()
        screen.open_sheet(name)
        good(f"{name} opened")
        for step in range(8):
            app.key(Qt.Key.Key_Tab)
            good(f"{name}: Tab {step}")
        app.key(Qt.Key.Key_Escape)
        app.wait_until(
            lambda: not any(app.opened(n) for n in INSTRUMENTS_OVERLAYS),
            f"{name} closed",
        )
        good(f"{name} closed")
        assert "instrumentGrid" in app.focus_names() or app.focus_item() is not None


def test_tab_from_the_last_item_reaches_settings_after_every_change_of_section(
    experiments_screen: Any,
) -> None:
    screen = experiments_screen(size=(1280, 800), section="experiments")
    shown = screen.shown
    for section in ("experiments", "runs", "instruments", "experiments", "runs"):
        shown.bridges.shell.setSection(section)
        for _ in range(3):
            screen.settle()
        screen.focus_on(screen.find("settingsRow"))
        shown.key(Qt.Key.Key_Backtab)
        assert shown.focus_name() != "settingsRow"
        shown.key(Qt.Key.Key_Tab)
        assert shown.focus_name() == "settingsRow", section


@pytest.mark.parametrize("where", ["project", "users"])
def test_shift_tab_from_the_top_of_the_side_bar_goes_to_its_bottom(
    experiments_screen: Any, where: str
) -> None:
    screen = experiments_screen(size=(1280, 800), section="experiments")
    shown = screen.shown
    top = "userProjectCard"
    if where == "users":
        shown.bridges.shell.leaveProject()
        screen.wait(
            lambda: (
                not shown.bridges.shell.project
                and not shown.window.findChild(QObject, "zeroingSheet").property(
                    "visible"
                )
            ),
            "the project left",
        )
        top = "newUserPlus"
    for _ in range(3):
        screen.settle()
    screen.focus_on(screen.find(top))
    shown.key(Qt.Key.Key_Backtab)
    assert shown.focus_name() == "schemeSwitch"
    shown.key(Qt.Key.Key_Tab)
    assert shown.focus_name() == top
