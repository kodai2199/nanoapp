"""New plugin… and the states of the Plugins page's rows (M10 part L; R28, the States table).

The real app on temporary folders: the plugin is really made and read, its environment is a fake.
"""

from __future__ import annotations

import shutil
import threading
from typing import Any

import pytest
from nanoapp_core import create as making
from nanoapp_core import environments
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import QPointF

from core_support.envs import needs_uv
from nanoapp.bridges import trash
from nanoapp.bridges.base import said
from tests.bridges.test_bridges_authors import created, offline
from tests.bridges.test_bridges_plugins_page import no_dev_group
from tests.bridges_support import until
from tests.screens.test_screens import keys, open_state
from tests.screens.test_settings_pages import (
    Pages,
    menu_texts,
    named,
    pages,
    pick,
    rows,
    section,
    shown,
    text_of,
)

__all__ = ["pages", "offline", "no_dev_group"]  # the fixtures
pytestmark = [needs_uv, pytest.mark.usefixtures("offline", "no_dev_group", "read")]
pytest_plugins = ("tests.bridges_support",)


REAL = {name: getattr(environments, name) for name in ("ensure", "is_ready")}


@pytest.fixture
def read(pages: Pages, monkeypatch: pytest.MonkeyPatch) -> None:
    """The authors' plugins are copied, prepared and read, as in the app (not the fake build)."""
    for name, real in REAL.items():
        monkeypatch.setattr(environments, name, real)
    pages.authors = pages.tmp / "copies"


W7 = "Created “Diode test”. Open its folder to edit it, then reopen NanoApp to use the changes."


def closed(app: Any, name: str) -> None:
    app.wait_until(lambda: not open_state(app, name), f"{name} closed")


def new_plugin(app: Any) -> None:
    section(app, "plugins")
    app.find("newPlugin").forceActiveFocus()
    app.key(keys()[0].Key_Space)
    app.wait_until(lambda: open_state(app, "newPluginDialog"), "the dialog")
    app.wait_until(lambda: app.focus_name() == "newPluginNameInput", "the name")


def test_a_plugin_is_made_by_keyboard_and_its_row_keeps_the_focus(
    pages: Pages,
) -> None:
    Key = keys()[0]
    app = pages.open()
    new_plugin(app)
    submit = app.find("newPluginCreate")
    assert not submit.property("enabled") and not shown(app, "newPluginError")
    assert app.find("newPluginName").property("errorText") == ""
    assert app.find("newPluginExamples").property("current") == 0
    app.key(Key.Key_Down)  # the driver, with the cursor still in the name
    app.type("Diode test")
    assert app.find("newPluginExamples").property("current") == 1
    folder = str(pages.tmp / "cfg" / "plugins" / "diode-test")
    assert folder in text_of(app, "newPluginFolder")
    app.key(Key.Key_Return)
    closed(app, "newPluginDialog")
    app.wait_until(lambda: app.focus_name() == "pluginRow", "the new row")
    until(lambda: rows(app)["Diode test"]["state"] == "Ready", what="ready")
    app.settle()
    assert app.focus_item().property("title") == "Diode test"
    assert text_of(app, "pluginMade") == W7 + (
        " It is listed with the simulated instruments."
    )
    assert shown(app, "madeShowSimulated") and not shown(app, "madeExperiments")
    app.find("madeFolder").forceActiveFocus()
    app.key(Key.Key_Space)  # its own button leaves W7 in place
    assert shown(app, "pluginMade")


def test_a_taken_name_and_a_folder_that_cannot_be_written_are_said_in_the_dialog(
    pages: Pages,
) -> None:
    Key = keys()[0]
    pages.folder_plugin("alpha")
    app = pages.open()
    new_plugin(app)
    app.type("alpha")
    name = app.find("newPluginName")
    assert "already a plugin named" in name.property("errorText")
    assert not app.find("newPluginCreate").property("enabled")
    app.find("newPluginNameInput").setProperty("text", "Diode test")
    plugins = pages.tmp / "cfg" / "plugins"
    shutil.rmtree(plugins, ignore_errors=True)
    plugins.write_text("x", encoding="utf-8")  # no folder can be made in a file
    app.key(Key.Key_Return)
    app.wait_until(lambda: shown(app, "newPluginError"), "the reason")
    assert "cannot be written" in text_of(app, "newPluginError")
    assert open_state(app, "newPluginDialog") and name.property("text") == "Diode test"
    app.wait_until(lambda: app.focus_name() == "newPluginNameInput", "back in the name")
    assert not shown(app, "pluginsMessage")  # said once
    plugins.unlink()
    app.key(Key.Key_Return)
    closed(app, "newPluginDialog")
    app.key(Key.Key_Escape)


def test_each_state_of_a_row_says_itself_and_offers_its_next_step(pages: Pages) -> None:
    pages.folder_plugin("alpha")
    app = pages.open()
    section(app, "plugins")
    bridge = app.bridges.plugins
    base = dict(bridge.items[0])
    reading = said(Problem("plugin-reading", {"plugin": "alpha"}))
    lines = "[project]\ndependencies  # nanoapp-sdk"

    def like(label: str, **more: Any) -> dict[str, Any]:
        item = {**base, "label": label, "path": label, "author": True, "again": False}
        return {**item, "problem": {}, "why": {}, **more}

    bridge.items = [
        like("A", reading="reading", problem=reading, why=reading, env="to-prepare"),
        like("B", reading="preparing", problem=reading, why=reading, env="preparing"),
        like(
            "C",
            reading="mistake",
            again=True,
            problem=said(Problem("sdk-old", {"lines": lines})),
            why=said(Problem("sdk-old", {"lines": lines})),
        ),
        like("D", reading="ready", env="ready", needsRefresh=True),
    ]
    app.settle()
    assert [rows(app)[n]["state"] for n in "ABCD"] == [
        "Reading…",
        "Preparing…",
        "Cannot be used",
        "Ready",
    ]
    assert rows(app)["A"]["why"] == "" and rows(app)["B"]["why"] == ""
    assert len(named(app, "settingsPlugins", "pluginAgain")) == 1
    assert len(named(app, "settingsPlugins", "pluginFolder")) == 4
    (copy,) = named(app, "settingsPlugins", "pluginCopy")
    assert copy.property("value") == lines
    (wait,) = named(app, "settingsPlugins", "pluginWaits")
    assert wait.property("text") == "New; refresh the instruments to list it"

    asked: list[bool] = []
    app.bridges.instruments._life.reload = lambda: asked.append(True)
    (refresh,) = named(app, "settingsPlugins", "pluginRefresh")
    refresh.forceActiveFocus()
    app.key(keys()[0].Key_Space)
    assert asked == [True]
    app.bridges.instruments.refusedProblem.emit(
        "reload", said(Problem("runs-waiting", {}))
    )
    app.wait_until(lambda: shown(app, "settingsMessage"), "the reason")
    assert app.find("settingsMessage").property("actionLabel") == "Open the queue"
    app.bridges.instruments.refusedProblem.emit("reload", said(Problem("in-run", {})))
    app.wait_until(lambda: "run is going" in text_of(app, "settingsMessage"), "in run")
    app.bridges.instruments.lentChanged.emit()  # no run now: the reason goes
    app.wait_until(lambda: not shown(app, "settingsMessage"), "gone")


@pytest.mark.parametrize("linked", [False, True])
def test_remove_asks_first_and_the_focus_stays(
    pages: Pages, monkeypatch: pytest.MonkeyPatch, linked: bool
) -> None:
    Key = keys()[0]
    trashed: list[str] = []

    def bin_it(path: Any) -> tuple[bool, str]:
        trashed.append(str(path))
        shutil.rmtree(path)
        return True, ""

    monkeypatch.setattr(trash, "move_to_trash", bin_it)
    own = pages.tmp / "cfg" / "plugins" / "gamma"
    if linked:
        (pages.tmp / "elsewhere").mkdir()
        target = created("iv-curve", "gamma", pages.tmp / "elsewhere")
        own.parent.mkdir(parents=True)
        own.symlink_to(target, target_is_directory=True)
    else:
        own.parent.mkdir(parents=True)
        created("iv-curve", "gamma", own.parent)
    app = pages.open()
    section(app, "plugins")
    until(lambda: rows(app)["Gamma"]["state"] == "Ready", what="ready")
    assert "Remove" in menu_texts(app, "Gamma")
    assert "Forget" not in menu_texts(app, "Gamma")
    pick(app, "Gamma", "Remove")
    app.wait_until(lambda: open_state(app, "removePluginDialog"), "the question")
    words = app.find("removePluginDialog").property("message")
    assert ("Its link in your plugins folder goes" in words) is linked
    assert ("goes to the trash" in words) is not linked
    app.key(Key.Key_Escape)
    closed(app, "removePluginDialog")
    app.wait_until(lambda: app.focus_name() == "pluginRow", "back on the row")
    pick(app, "Gamma", "Remove")
    app.wait_until(lambda: open_state(app, "removePluginDialog"), "the question")
    app.key(Key.Key_Tab)  # from Cancel to Remove
    app.key(Key.Key_Space)
    until(lambda: not rows(app), what="removed")
    app.wait_until(lambda: app.focus_name() == "newPlugin", "a next step has focus")
    assert shown(app, "pluginsNotice")
    assert ("not touched" in text_of(app, "pluginsNotice")) is linked
    assert bool(trashed) is not linked


def test_the_finder_offers_new_plugin(pages: Pages) -> None:
    found = pages.open().bridges.finder.find("new plugin")
    assert "New plugin…" in [entry["title"] for entry in found]


def test_a_git_plugin_is_asked_about_before_it_goes(pages: Pages) -> None:
    pages.folder_plugin("alpha")
    app = pages.open()
    section(app, "plugins")
    bridge, removed = app.bridges.plugins, []
    bridge.remove = removed.append
    bridge.items = [{**bridge.items[0], "sourceKind": "git", "author": False}]
    app.settle()
    pick(app, "Alpha", "Remove")
    app.wait_until(lambda: open_state(app, "removePluginDialog"), "the question")
    assert not removed


def test_the_new_row_is_in_sight_and_tab_brings_the_rest(pages: Pages) -> None:
    for letter in "abcdef":
        pages.folder_plugin(letter)
    app = pages.open()
    app.window.resize(1024, 768)
    new_plugin(app)
    app.type("Zed")
    app.key(keys()[0].Key_Return)
    closed(app, "newPluginDialog")
    until(lambda: rows(app)["Zed"]["state"] == "Ready", what="ready")

    def in_sight() -> bool:
        item = app.focus_item()
        top = item.mapToScene(QPointF(0, 0)).y()
        return 0 <= top and top + item.height() <= app.window.height()

    app.wait_until(lambda: app.focus_name() == "pluginRow" and in_sight(), "the row")
    assert app.focus_item().property("title") == "Zed"
    for _ in range(4):
        app.key(keys()[0].Key_Backtab)
        app.wait_until(in_sight, f"{app.focus_name()} in sight")


def test_what_was_asked_for_is_what_is_said_to_be_made(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = pages.open()
    new_plugin(app)
    app.type("Diode test")
    real, gate = making.create, threading.Event()
    monkeypatch.setattr(
        making, "create", lambda *a, **k: gate.wait(30) and real(*a, **k)
    )
    app.key(keys()[0].Key_Return)
    app.type("x")  # typed while "Creating…"
    gate.set()
    closed(app, "newPluginDialog")
    assert "“Diode test”" in text_of(app, "pluginMade")
