"""Every state and overlay of the window (M4.1 step 5): hinted keys, menus, text fields, Tab and sizes.

The states are the start, the start with no user, with no project, with a filter that finds nothing, and
inside a project; the overlays are the sheets, dialogs, finder and menu. Nothing waits a fixed time.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.screens.test_screens import (
    Start,
    box,
    cards,
    context,
    ctrl,
    keys,
    open_state,
    populate,
    app_items,
    rows,
    wait_project,
)
from tests.bridges_support import act, create_project, make_user

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")

OVERLAYS = (
    "newUserDialog",
    "newProjectDialog",
    "removeUserDialog",
    "removeProjectDialog",
    "settingsSheet",
    "finder",
    "menu",
)
STATES = ("start", "welcome", "noprojects", "nothing", "project")


def reach(start_app: Start, tmp_path: Path, state: str) -> ShownApp:
    """The window in `state`, on a temporary data folder."""
    Key, _ = keys()
    if state == "welcome":
        return start_app()
    populate(tmp_path / "data")
    app = start_app(
        context=context(
            tmp_path, tmp_path / "data", "Bob" if state == "noprojects" else "Alice"
        )
    )
    if state == "nothing":
        app.key(Key.Key_F3)
        app.type("zzzz")
        app.wait_until(
            lambda: app.find("startScreen").property("nothingFound") is True,
            "nothing found",
        )
    elif state == "project":
        app.key(Key.Key_Return)
        wait_project(app, "Curves")
        app.wait_until(lambda: app.bridges.bench.active, "the bench open")
    return app


def opened(app: ShownApp) -> list[str]:
    return [name for name in OVERLAYS if open_state(app, name)]


def close_all(app: ShownApp) -> None:
    Key, _ = keys()
    for _ in range(4):
        if not opened(app):
            break
        app.key(Key.Key_Escape)
        app.wait_until(lambda: len(opened(app)) < 4, "an overlay closing")
    app.wait_until(lambda: opened(app) == [], "every overlay closed")
    app.wait_until(lambda: app.focus_item() is not None, "a focus after closing")


def open_overlay(app: ShownApp, name: str) -> None:
    Key, _ = keys()
    if name == "newUserDialog":
        ctrl(app, Key.Key_U)
    elif name == "newProjectDialog":
        ctrl(app, Key.Key_N)
    elif name == "settingsSheet":
        ctrl(app, Key.Key_Comma)
    elif name == "finder":
        ctrl(app, Key.Key_F)
    elif name == "menu":
        app.key(Key.Key_Menu)
    elif name == "removeProjectDialog":
        app.key(Key.Key_Delete)
    elif name == "removeUserDialog":
        app.key(Key.Key_Left)
        app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, name), name)


# --- hinted keys -----------------------------------------------------------------------------------


def press_hint(app: ShownApp, state: str, label: str) -> None:
    """Press the key a hint names and check what it says happens; leaves the window as it was."""
    Key, _ = keys()
    if label == "new user":
        ctrl(app, Key.Key_U)
        app.wait_until(lambda: open_state(app, "newUserDialog"), label)
    elif label == "new project":
        ctrl(app, Key.Key_N)
        app.wait_until(lambda: open_state(app, "newProjectDialog"), label)
    elif label == "add instrument":
        ctrl(app, Key.Key_I)
        app.wait_until(lambda: app.opened("addInstrumentSheet"), label)
        app.key(Key.Key_Escape)
        app.wait_until(lambda: not app.opened("addInstrumentSheet"), "sheet closed")
    elif label == "find" and state == "start":
        app.key(Key.Key_F3)
        app.wait_until(lambda: app.focus_name() == "findInput", label)
    elif label == "find":
        ctrl(app, Key.Key_F)
        app.wait_until(lambda: open_state(app, "finder"), label)
    elif label == "cards":
        first = app.focus_name()
        assert first == "benchCard"  # a new project: the card of the next step
        # The cards stand side by side once the layout has its width; a key before that does nothing.
        app.wait_until(
            lambda: app.find("overviewScreen").property("stacked") is False,
            "side by side",
        )
        app.key(Key.Key_Right)
        app.wait_until(lambda: app.focus_name() == "experimentsCard", label)
        app.key(Key.Key_Left)
        app.wait_until(lambda: app.focus_name() == first, "back on the first card")
    elif label == "Open bench":  # Enter acts on the card in focus: its first action
        app.key(Key.Key_Return)
        app.wait_until(lambda: app.bridges.shell.section == "bench", label)
        app.key(Key.Key_Escape)
        app.wait_until(lambda: app.bridges.shell.section == "overview", "overview")
    elif label == "sections":
        app.key(Key.Key_2)
        app.wait_until(lambda: app.bridges.shell.section == "experiments", label)
        app.key(Key.Key_Escape)  # back on the overview, where the hints are
        app.wait_until(lambda: app.bridges.shell.section == "overview", "overview")
    elif label == "projects":
        app.key(Key.Key_Escape)
        app.wait_until(lambda: app.bridges.shell.project == "", label)
    elif label == "clear the filter":
        app.key(Key.Key_Escape)
        app.wait_until(
            lambda: app.find("startScreen").property("nothingFound") is False, label
        )
    elif label == "move":
        before = app.find("projectGrid").property("currentIndex")
        app.key(Key.Key_Right)
        assert app.find("projectGrid").property("currentIndex") == before + 1
        app.key(Key.Key_Left)
    elif label == "move to trash":
        app.key(Key.Key_Delete)
        app.wait_until(lambda: open_state(app, "removeProjectDialog"), label)
    elif label == "open":
        app.key(Key.Key_Return)
        wait_project(app, "Curves")
    elif label == "switch user":
        user = app.bridges.shell.user
        app.key(Key.Key_Escape)
        app.wait_until(
            lambda: app.bridges.shell.user == "" and app.find("userSelect").isVisible(),
            label,
        )
        assert act(app.bridges.shell, "chooseUser", folder=user)[
            "ok"
        ]  # back where the state was
        app.wait_until(
            lambda: app.focus_name() in ("projectGrid", "mainButton"), "back on start"
        )
    else:
        pytest.fail(f"a hint nobody tests: {label!r}")
    if opened(app):
        close_all(app)
    elif state == "start" and app.focus_name() == "findInput":
        app.key(Key.Key_Escape)
        app.wait_until(lambda: app.focus_name() == "projectGrid", "back on the cards")


@pytest.mark.parametrize("state", STATES)
def test_every_hinted_key_does_what_its_hint_says(
    start_app: Start, tmp_path: Path, state: str
) -> None:
    app = reach(start_app, tmp_path, state)
    hints = app.find("statusLine").property("hints").toVariant()
    labels = [hint["label"] for hint in hints]
    assert labels, state
    # Opening a project changes the state, and so does leaving it: those go last.
    for label in sorted(labels, key=lambda text: text in ("open", "projects")):
        press_hint(app, state, label)
    assert app.warnings == []


@pytest.mark.parametrize(
    "overlay", [name for name in OVERLAYS if name != "removeUserDialog"]
)
def test_no_hinted_key_acts_behind_an_overlay(
    start_app: Start, tmp_path: Path, overlay: str
) -> None:
    Key, _ = keys()
    app = reach(start_app, tmp_path, "start")
    before = sorted(
        path.relative_to(tmp_path) for path in (tmp_path / "data").rglob("*")
    )
    open_overlay(app, overlay)
    for key, modifier in (
        (Key.Key_N, "ctrl"),
        (Key.Key_U, "ctrl"),
        (Key.Key_Comma, "ctrl"),
        (Key.Key_F, "ctrl"),
        (Key.Key_Delete, None),
        (Key.Key_F3, None),
        (Key.Key_Menu, None),
    ):
        if overlay == "menu" and key == Key.Key_Menu:
            continue  # the key of the menu itself
        if not opened(app):
            open_overlay(app, overlay)
        app.key(key, keys()[1].ControlModifier if modifier else None)
        others = [name for name in opened(app) if name != overlay]
        assert others == [], f"{overlay}: {key} opened {others}"
        assert app.bridges.shell.project == "" and app.bridges.shell.user == "Alice"
    close_all(app)
    assert (
        sorted(path.relative_to(tmp_path) for path in (tmp_path / "data").rglob("*"))
        == before
    )
    assert app.warnings == []


# --- text fields -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field", ["findInput", "newProjectNameInput", "newUserNameInput"]
)
def test_a_text_field_never_triggers_a_shortcut_meant_for_the_lists(
    start_app: Start, tmp_path: Path, field: str
) -> None:
    Key, _ = keys()
    app = reach(start_app, tmp_path, "start")
    if field == "findInput":
        app.key(Key.Key_F3)
    else:
        open_overlay(
            app,
            "newProjectDialog" if field == "newProjectNameInput" else "newUserDialog",
        )
    app.wait_until(lambda: app.focus_name() == field, field)
    app.type("abc")
    for key in (Key.Key_Delete, Key.Key_Left, Key.Key_Right, Key.Key_Menu):
        app.key(key)
    app.type("n/d")
    assert app.focus_name() == field
    assert app.find(field).property("text") in (
        "abcn/d",
        "abcn/d"[:-1],
        "abc" + "n/d"[:2],
        "abc",
    ), field
    assert app.bridges.shell.project == ""
    assert [
        name
        for name in opened(app)
        if name not in ("newProjectDialog", "newUserDialog")
    ] == []
    if field == "findInput":
        assert opened(app) == []
    # Chords meant for the window work from the field, but never a second dialog on top of a dialog.
    ctrl(app, Key.Key_N)
    assert len(opened(app)) <= 1
    close_all(app)
    assert app.warnings == []


# --- menus -----------------------------------------------------------------------------------------


def child_named(item: Any, name: str) -> Any:
    """The first item called `name` at or below `item`; a missing one fails the test."""
    for child in walk(item, f"looking for {name!r}"):
        if child.objectName() == name:
            return child
    pytest.fail(f"no item called {name!r} below the given one")


def ask_menu(app: ShownApp, kind: str, how: str) -> None:
    """Open the menu of the first user row or project card by `how`: button, right click or key."""
    from PySide6.QtCore import Qt

    Key, _ = keys()

    def first() -> Any:
        """The row or card, found now: the screen may rebuild it between events."""
        return rows(app, "userRow")[0] if kind == "user" else cards(app)[0]

    if how == "button":
        app.hover(first())
        app.click(child_named(first(), "moreButton"))
    elif how == "right click":
        item = first()
        app.click_at(item, Qt.MouseButton.RightButton, across=1 / 3)
    else:
        if kind == "user":
            app.key(Key.Key_Left)
        app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), f"the {kind} menu by {how}")


def menu_ids(app: ShownApp) -> list[str]:
    return [
        item["id"]
        for item in app.find("menu").property("items").toVariant()
        if item.get("id")
    ]


def choose(app: ShownApp, entry: str) -> None:
    Key, _ = keys()
    for _ in range(menu_ids(app).index(entry)):
        app.key(Key.Key_Down)
    app.key(Key.Key_Return)


ENTRIES = [("user", "show"), ("user", "trash")] + [
    ("project", entry) for entry in ("open", "rename", "show", "trash")
]


@pytest.mark.parametrize("how", ["button", "right click", "key"])
@pytest.mark.parametrize(("kind", "entry"), ENTRIES)
def test_the_menu_of_a_user_and_of_a_project_by_button_right_click_and_key(
    start_app: Start,
    tmp_path: Path,
    folder_opened: list[Path],
    kind: str,
    entry: str,
    how: str,
) -> None:
    app = reach(start_app, tmp_path, "start")
    ask_menu(app, kind, how)
    assert menu_ids(app) == [e for k, e in ENTRIES if k == kind]
    choose(app, entry)
    if entry == "show":
        app.wait_until(lambda: len(folder_opened) == 1, "the file manager")
        assert folder_opened[0].parent == tmp_path / "data" / (
            "" if kind == "user" else "Alice"
        )
    elif entry == "trash":
        dialog = "removeUserDialog" if kind == "user" else "removeProjectDialog"
        app.wait_until(lambda: open_state(app, dialog), dialog)
    elif entry == "rename":
        app.wait_until(
            lambda: open_state(app, "renameProjectDialog"), "the rename sheet"
        )
    else:
        wait_project(app, app.bridges.shell.project or "Curves")
        assert app.bridges.shell.project != ""
    app.wait_until(lambda: app.focus_item() is not None, "a focus")
    assert app.warnings == []


# --- Tab, targets, long names, wide font ------------------------------------------------------------

CASES = [
    ("start", None),
    *[("start", name) for name in OVERLAYS],
    *[("welcome", name) for name in (None, "newUserDialog", "settingsSheet", "finder")],
    *[
        ("noprojects", name)
        for name in (
            None,
            "newProjectDialog",
            "newUserDialog",
            "settingsSheet",
            "finder",
        )
    ],
    ("nothing", None),
    ("nothing", "settingsSheet"),
    *[("project", name) for name in (None, "settingsSheet", "finder")],
]


def interactive(app: ShownApp) -> dict[str, object]:
    """objectName -> item of everything visible that takes Tab, each at least 28 high and named."""
    found: dict[str, object] = {}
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
        found.setdefault(owner.objectName(), item)
    return found


@pytest.mark.parametrize(("state", "overlay"), CASES)
@pytest.mark.parametrize("wide", [False, True], ids=["plain", "long-and-wide"])
def test_tab_reaches_every_item_which_is_28_high_and_nothing_paints_outside(
    start_app: Start,
    tmp_path: Path,
    widen_font: Callable[[int], None],
    state: str,
    overlay: str | None,
    wide: bool,
) -> None:
    if wide:
        widen_font(130)
    app = reach(start_app, tmp_path, state)
    if wide and state != "welcome":
        user = make_user(app.bridges, "N" * 60)
        assert user != ""
        create_project(app.bridges, "G" * 60)
        app.settle()
    if overlay:
        open_overlay(app, overlay)
    app.settle()
    names = interactive(app)
    assert names, (state, overlay)
    reached = set()
    for _ in range(len(names) + 12):
        reached.add(app.focus_name())
        app.tab()
    # The tail of the cycle may sit on items only the frame behind has: those are not reached
    # while an overlay holds the focus.
    behind = {"sidebar", "startScreen", "frame"}
    missing = {name for name in names if name not in reached and name not in behind}
    if overlay:
        inside = {
            name
            for name, item in names.items()
            if app.find(overlay).property("contentItem") is not None
        }
        missing &= inside
        missing = {
            name
            for name in missing
            if _inside(names[name], app.find(overlay).property("contentItem"))
        }
    assert missing == set(), (state, overlay, missing)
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
                item.objectName(),
                x,
                y,
                w,
                h,
            )
    assert app.warnings == []


def _inside(item, ancestor) -> bool:
    while item is not None:
        if item == ancestor:
            return True
        item = item.parentItem()
    return False


# --- live switches ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("state", "overlay"), CASES)
def test_scheme_and_language_switch_live_in_every_state_and_overlay(
    start_app: Start, tmp_path: Path, state: str, overlay: str | None
) -> None:
    app = reach(start_app, tmp_path, state)
    if overlay:
        open_overlay(app, overlay)
    index = app.find("projectGrid").property("currentIndex")
    project, user = app.bridges.shell.project, app.bridges.shell.user
    assert (
        act(app.bridges.shell, "setScheme", value="dark")["ok"]
        or app.bridges.shell.snapshot["scheme"] == "dark"
    )
    assert act(app.bridges.language, "setLanguage", code="it")["ok"]
    app.settle()
    assert act(app.bridges.language, "setLanguage", code="en")["ok"]
    app.bridges.shell.setScheme("light")
    app.settle()
    assert (app.bridges.shell.project, app.bridges.shell.user) == (project, user)
    assert app.find("projectGrid").property("currentIndex") == index
    if overlay:
        assert open_state(app, overlay), "the switch closed the overlay"
    assert app.focus_item() is not None and app.focus_item().isVisible()
    assert app.warnings == []


# --- widths: the status text, the grid and the content column ----------------------------------------

WIDTHS = (960, 1120, 1600, 2560)
PADDING = 16 + 4  # the status line's side margin, Theme.space4 + Theme.space1


def resized(app: ShownApp, width: int, height: int = 720) -> None:
    app.window.resize(width, height)
    app.wait_until(lambda: app.window.width() == width, f"the width {width}")
    app.settle()


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("state", STATES)
def test_the_status_text_is_flush_right_at_the_content_padding(
    start_app: Start, tmp_path: Path, state: str, width: int
) -> None:
    app = reach(start_app, tmp_path, state)
    resized(app, width)
    line = app.find("statusLine")
    text = line.property("stateText")
    if (
        state != "project"
    ):  # before a project is open it says nothing about instruments (U19)
        assert text == ""
        return
    labels = [
        item
        for item in walk(line, "the status line")
        if item.property("text") == text and item is not line
    ]
    assert labels, f"no item shows the state text {text!r}"
    label = labels[0]
    assert label.mapToScene(label.boundingRect().topRight()).x() == width - PADDING
    assert app.warnings == []


@pytest.mark.parametrize("width", WIDTHS)
def test_the_grid_shows_two_to_four_columns_and_the_content_has_a_maximum_width(
    start_app: Start, tmp_path: Path, width: int
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    for number in range(30):
        assert create_project(app.bridges, f"Extra {number:02d}") != ""
    app.settle()
    resized(app, width, 1440 if width > 1600 else 720)
    columns = app.find("projectGrid").property("columns")
    assert 2 <= columns <= 4, columns
    if width >= 1600:
        assert columns == 4
    # No gap left on the right: the row of cards fills the grid.
    first = cards(app)[0]
    tops = {box(card)[1] for card in cards(app)[:columns]}
    assert len(tops) == 1
    last = max(cards(app)[:columns], key=lambda card: box(card)[0])
    grid = box(app.find("projectGrid"))
    assert abs((box(last)[0] + box(last)[2]) - (grid[0] + grid[2])) <= 8 + 3 + 2 + 8
    assert box(first)[2] >= 280
    assert box(app.find("startHeader"))[2] <= 1280
    assert box(app.find("projectGrid"))[2] <= 1280 + 2 * 8
    app.key(keys()[0].Key_Return)
    wait_project(app, app.bridges.shell.project or "Curves")
    app.settle()
    assert box(app.find("benchHeader"))[2] <= 1280
    assert app.warnings == []


@pytest.mark.parametrize("code", ["en", "it"])
def test_the_folder_warning_never_clips_its_action(
    start_app: Start, tmp_path: Path, code: str
) -> None:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    app = start_app(data=tmp_path / "file" / "data")
    assert act(app.bridges.language, "setLanguage", code=code)["ok"]
    app.settle()
    button = app.find("folderWarningAction")
    assert button.isVisible()
    assert button.property("width") >= button.property("implicitWidth")
    assert button.property("text") != "" and button.property("truncated") is not True


# --- the bench states (M5 step 7) -----------------------------------------------------------------


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("language", ["en", "it"])
def test_every_bench_state_keeps_a_usable_focus_and_its_hints_in_both_schemes_and_languages(
    bench_screen,
    scheme: str,
    language: str,  # noqa: ANN001
) -> None:
    from tools.fakes import bench as bench_fake
    from tests.bridges_support import until

    views = bench_fake.STATES  # every state of the bench screen
    screen = bench_screen(bench_fake.view())
    until(lambda: screen.bench.active, what="the bench")
    app = screen.shown
    app.find("schemeSwitch").activated.emit(scheme)
    app.find("languageSwitch").activated.emit(language)
    until(
        lambda: app.bridges.language.snapshot["language"] == language,
        what="the language",
    )
    app.settle()
    for name, make in views.items():
        screen.show(make())
        app.wait_until(
            lambda: (
                app.focus_item() is not None
                and app.focus_item().isVisible()
                and app.focus_item().isEnabled()
            ),
            f"a usable focus in {name} (on {app.focus_names()})",
        )
        hints = app.find("statusLine").property("hints").toVariant()
        assert hints and all(h["label"] and h["keys"] for h in hints), name
        assert app.find("benchStatus").property("text") != "", name
    assert app.warnings == []
