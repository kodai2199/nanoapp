"""Rename a project from its card (M6.1, step 5): F2 and the menu, the sheet, its refusals in words,
and the status line. Driven by keys and mouse through `app.create` off-screen on temporary folders."""

from __future__ import annotations

from pathlib import Path

from nanoapp.bridges.base import said
from nanoapp_core.problems import Problem
from tests.conftest import ShownApp
from tests.screens.test_screens import (
    Start,
    cards,
    ctrl,
    keys,
    open_state,
    populate,
    selected,
    titles,
)

pytest_plugins = ("tests.bridges_support",)

SHEET = "renameProjectDialog"


def start(start_app: Start, tmp_path: Path) -> ShownApp:
    populate(tmp_path / "data")
    app = start_app()
    app.wait_until(lambda: len(cards(app)) == 3, "the three project cards")
    return app


def field(app: ShownApp):
    return app.find("renameProjectNameInput")


def error(app: ShownApp) -> str:
    return app.find("renameProjectName").property("errorText")


def retype(app: ShownApp, text: str) -> None:
    """Replace what the field holds with `text`, as a person does."""
    Key, Modifier = keys()
    app.key(Key.Key_A, Modifier.ControlModifier)
    if text:
        app.type(text)
    else:
        app.key(Key.Key_Delete)


def save(app: ShownApp) -> None:
    app.key(keys()[0].Key_Return)


def ask_by_f2(app: ShownApp) -> str:
    """F2 on the card with the focus; returns the name of that card."""
    Key, _ = keys()
    app.wait_until(
        lambda: app.focus_name() == "projectGrid", "the cards have the focus"
    )
    name = selected(app)
    app.key(Key.Key_F2)
    app.wait_until(lambda: open_state(app, SHEET), "F2 opens the sheet")
    return name


def test_f2_opens_the_sheet_with_the_name_and_enter_renames_keeping_the_focus(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    old = ask_by_f2(app)
    assert field(app).property("text") == old
    app.wait_until(lambda: app.focus_name() == "renameProjectNameInput", "the field")
    retype(app, "Fresh curves")
    save(app)
    app.wait_until(lambda: not open_state(app, SHEET), "the sheet closes")
    app.wait_until(lambda: "Fresh curves" in titles(app), "the grid shows the new name")
    assert old not in titles(app)
    assert (tmp_path / "data" / "Alice" / "Fresh curves").is_dir()
    assert not (tmp_path / "data" / "Alice" / old).exists()
    app.wait_until(lambda: selected(app) == "Fresh curves", "the card stays selected")
    app.wait_until(
        lambda: app.focus_name() == "projectGrid", "the focus stays on the cards"
    )
    assert app.bridges.shell.project == ""


def test_the_menu_entry_opens_the_sheet_and_escape_cancels_it(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = start(start_app, tmp_path)
    before = titles(app)
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "menu"), "the card menu")
    items = app.find("menu").property("items").toVariant()
    entry = next(item for item in items if item.get("id") == "rename")
    assert entry["text"] == "Rename…"
    app.key(Key.Key_Down)
    app.key(Key.Key_Return)
    app.wait_until(lambda: open_state(app, SHEET), "the sheet")
    assert field(app).property("text") == before[0]
    retype(app, "Something else")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, SHEET), "Esc closes the sheet")
    assert titles(app) == before
    assert not (tmp_path / "data" / "Alice" / "Something else").exists()
    app.wait_until(lambda: app.focus_name() == "projectGrid", "the focus is back")


def test_the_save_button_renames_too(start_app: Start, tmp_path: Path) -> None:
    app = start(start_app, tmp_path)
    ask_by_f2(app)
    retype(app, "By button")
    app.click(app.find("renameProjectSave"))
    app.wait_until(lambda: "By button" in titles(app), "the new name")


def test_each_refusal_is_said_in_words_under_the_field(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    taken = titles(app)[1]
    ask_by_f2(app)
    cases = [
        (taken.lower(), "already exists"),
        ("", "Type a name"),
        ("a/b", "slash"),
        ("---", "cannot be used"),
    ]
    for text, words in cases:
        retype(app, text)
        save(app)
        app.wait_until(lambda: error(app) != "", f"a message for {text!r}")
        assert words in error(app)
        assert open_state(app, SHEET)
        assert titles(app) == ["Curves", "Device A", "Noise"]
    retype(app, "Fine")
    assert error(app) == "", "typing clears the message"


def test_the_refusals_only_a_bridge_can_give_show_in_words(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    ask_by_f2(app)
    projects = app.bridges.projects
    for code, facts, words in [
        ("project-open", {"name": "Curves"}, "open"),
        ("in-run", {"name": "Curves"}, "run"),
        ("os-error", {"reason": "disk full"}, "disk full"),
        ("not-found", {"name": "Curves"}, "not there any more"),
    ]:
        app.find(SHEET).setProperty("error", "")
        projects.refusedProblem.emit("rename", said(Problem(code, facts)))
        app.wait_until(lambda: error(app) != "", f"the {code} message")
        assert words in error(app)
        assert "Something went wrong" not in error(app)


def test_the_status_line_says_it_once(start_app: Start, tmp_path: Path) -> None:
    app = start(start_app, tmp_path)
    assert not app.find("statusNotice").isVisible()
    old = ask_by_f2(app)
    retype(app, "Fresh curves")
    save(app)
    app.wait_until(lambda: app.find("statusNotice").isVisible(), "the notice")
    assert (
        app.find("statusNoticeText").property("text")
        == f"Renamed {old} to Fresh curves"
    )
    assert not app.find("statusNoticeShow").isVisible()
    assert app.warnings == []


def test_a_name_left_alone_changes_nothing_and_says_nothing(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    before = titles(app)
    ask_by_f2(app)
    save(app)
    app.wait_until(lambda: not open_state(app, SHEET), "the sheet closes")
    assert titles(app) == before
    assert not app.find("statusNotice").isVisible()


def test_f2_does_nothing_off_the_cards_and_in_a_project(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = start(start_app, tmp_path)
    app.key(Key.Key_Left)  # the side bar
    app.key(Key.Key_F2)
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    assert not open_state(app, SHEET)
