"""Help and run bar (M6 words, step 4e): the "?" beside Settings, F1, the Help sheet.
Off-screen, real window; folders only under `tmp_path`; no real file manager or browser."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from tests.conftest import ShownApp
from tests.item_walk import walk
from tests.test_screens import (
    box,
    cards,
    context,
    ctrl,
    keys,
    open_state,
    populate,
    titles,
    wait_project,
)

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]


def alice(start_app: Start, tmp_path: Path) -> ShownApp:
    populate(tmp_path / "data")
    return start_app(context=context(tmp_path, tmp_path / "data", "Alice"))


def named(app: ShownApp, name: str) -> list:
    """The visible items called `name`, top to bottom."""
    found = [
        item
        for item in walk(app.window.contentItem(), name)
        if item.objectName() == name and item.isVisible()
    ]
    return sorted(found, key=lambda item: box(item)[1::-1])


def texts(app: ShownApp, name: str) -> list[str]:
    return [str(item.property("text")) for item in named(app, name)]


def help_open(app: ShownApp) -> bool:
    return open_state(app, "helpSheet")


def help_gone(app: ShownApp) -> bool:
    """Closed and faded out: the scrim no longer takes a click."""
    return not app.find("helpSheet").property("visible")


def open_help(app: ShownApp) -> None:
    app.key(keys()[0].Key_F1)
    app.wait_until(lambda: help_open(app), "the help sheet")
    app.settle()


# --- Q4: the item, the key, the command ------------------------------------------------------


def test_the_help_item_sits_beside_settings_in_the_tab_order(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    settings, help_item = app.find("settingsRow"), app.find("helpRow")
    assert help_item.isVisible()
    s, h = box(settings), box(help_item)
    assert h[0] >= s[0] + s[2] and abs(h[1] - s[1]) <= 2, "beside Settings, same row"
    app.find("settingsRow").forceActiveFocus()
    app.tab()
    assert app.focus_name() == "helpRow"
    app.tab()
    assert app.focus_name() == "languageSwitch"


def test_a_click_opens_the_sheet_and_esc_closes_it_with_the_focus_back(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    app.click(app.find("helpRow"))
    app.wait_until(lambda: help_open(app), "a click")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not help_open(app), "Esc")
    app.wait_until(lambda: app.focus_name() == "helpRow", "the focus is back")


def test_enter_and_space_on_the_item_open_it(start_app: Start, tmp_path: Path) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    for key in (Key.Key_Return, Key.Key_Space):
        app.find("helpRow").forceActiveFocus()
        app.key(key)
        app.wait_until(lambda: help_open(app), "the key")
        app.key(Key.Key_Escape)
        app.wait_until(lambda: help_gone(app), "closed")


@pytest.mark.parametrize("where", ["start", "grid", "project"])
def test_f1_opens_the_sheet_anywhere_and_the_focus_returns_to_where_it_was(
    start_app: Start, tmp_path: Path, where: str
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    if where == "project":
        app.click(cards(app)[0])
        wait_project(app, titles(app)[0] if titles(app) else "Curves")
    app.settle()
    before = app.focus_name()
    assert before != ""
    open_help(app)
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not help_open(app), "Esc")
    app.wait_until(lambda: app.focus_name() == before, f"the focus is on {before}")


def test_the_finder_has_a_help_command(start_app: Start, tmp_path: Path) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    ctrl(app, Key.Key_K)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    app.type("help")
    app.wait_until(
        lambda: any(
            r["kind"] == "command" and r["title"] == "Help"
            for r in app.find("finder").property("results").toVariant()
        ),
        "the command",
    )
    app.key(Key.Key_Return)
    app.wait_until(lambda: help_open(app), "the command opened the sheet")


# --- the sheet: how it fits, keys here, guide ------------------------------------------------

_ENGLISH = {
    "User": "User",
    "Project": "Project",
    "Bench": "Bench",
    "Experiment": "Experiment",
    "Run": "Run",
}
_ENGLISH_LINES = [
    "Who is measuring",
    "One line of work",
    "The instruments connected to this PC",
    "A kind of measurement that a plugin offers",
    "One measurement",
]
_ITALIAN = {
    "User": "Utente",
    "Project": "Progetto",
    "Bench": "Banco",
    "Experiment": "Esperimento",
    "Run": "Misura",
}


def test_the_sheet_tells_how_things_fit_together_in_two_languages(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    for code, names in (("en", _ENGLISH), ("it", _ITALIAN)):
        app.bridges.language.setLanguage(code)
        app.settle()
        open_help(app)
        lines = texts(app, "helpFits")
        assert texts(app, "helpName") == list(names.values()), code
        assert len(lines) == 5, (code, lines)
        if code == "en":
            for line, start in zip(lines, _ENGLISH_LINES):
                assert line.startswith(start), line
        else:
            assert not any(line.startswith(s) for line, s in zip(lines, _ENGLISH_LINES))
        assert texts(app, "helpChain"), code
        app.key(Key.Key_Escape)
        app.wait_until(lambda: help_gone(app), "closed")
    app.bridges.language.setLanguage("en")
    app.settle()
    open_help(app)
    assert "User" in texts(app, "helpChain")[0] and "Runs" in texts(app, "helpChain")[0]


def test_the_keys_come_from_the_status_line_of_the_screen_you_are_on(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    app = alice(start_app, tmp_path)
    for project in (False, True):
        if project:
            app.click(cards(app)[0])
            app.wait_until(lambda: app.bridges.shell.project != "", "a project")
        app.settle()
        wanted = [
            h["label"] for h in app.find("statusLine").property("hints").toVariant()
        ]
        assert wanted
        open_help(app)
        assert texts(app, "helpKeyLabel") == wanted
        app.key(Key.Key_Escape)
        app.wait_until(lambda: help_gone(app), "closed")


def test_the_guide_row_is_absent_until_a_guide_ships(
    start_app: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import shell as shell_module

    monkeypatch.setattr(shell_module, "GUIDE_FILE", tmp_path / "guide" / "index.html")
    app = alice(start_app, tmp_path)
    assert app.bridges.shell.guideFile == ""
    open_help(app)
    assert named(app, "openGuide") == []


def test_the_guide_row_opens_the_guide_that_ships(
    start_app: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import settings as settings_module
    from nanoapp.bridges import shell as shell_module

    guide = tmp_path / "guide" / "index.html"
    guide.parent.mkdir()
    guide.write_text("<html></html>", encoding="utf-8")
    asked: list[Path] = []
    monkeypatch.setattr(shell_module, "GUIDE_FILE", guide)
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: asked.append(Path(path)) or True
    )
    app = alice(start_app, tmp_path)
    assert app.bridges.shell.guideFile == str(guide)
    open_help(app)
    row = named(app, "openGuide")
    assert len(row) == 1
    app.click(row[0])
    app.wait_until(lambda: asked == [guide], "the guide is opened")


def test_the_shipped_guide_file_exists_when_the_bridge_names_one(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    path = app.bridges.shell.guideFile
    assert path == "" or Path(path).is_file()
