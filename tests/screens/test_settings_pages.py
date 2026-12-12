"""Settings in sections, and the Plugins, Doctor and Updates pages (M7 step 6c-1; R5, R7, R8, R10).

The real app on temporary folders, off-screen: the bridges run for real on fakes (a local bare Git
repository, a fake environment, fake checks, a fake release list). Nothing reaches the network, the
real home folder or a real instrument.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import doctor as core_doctor
from nanoapp_core import environments
from nanoapp_core import plugins as core_plugins
from nanoapp_core import sources
from nanoapp_core import updates as core_updates
from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QDesktopServices

from nanoapp.bridges import run as run_module
from nanoapp.bridges import settings as settings_module
from nanoapp.bridges.plugins import Plugins
from tests.bridges_support import until
from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.plugins_support import Remote, fake_ensure, make_plugin, needs_git
from tests.bridges.test_bridges_updates import Handover, Net
from tests.screens.test_screens import context, ctrl, keys, open_state, populate

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]
OTHER = "Other"


class Opener(QObject):
    """Stands for the system opening an address: records it, opens nothing."""

    def __init__(self) -> None:
        super().__init__()
        self.opened: list[str] = []

    @Slot(QUrl)
    def take(self, url: QUrl) -> None:
        self.opened.append(url.toString())


@pytest.fixture
def opened(qapp: Any) -> Any:
    opener = Opener()
    for scheme in ("file", "http", "https"):
        QDesktopServices.setUrlHandler(scheme, opener, "take")
    yield opener.opened
    for scheme in ("file", "http", "https"):
        QDesktopServices.unsetUrlHandler(scheme)


class Checks:
    """Stands for the doctor's checks: the same list every time, and how often it was asked."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, **kwargs: Any) -> list[core_doctor.Check]:
        self.calls += 1
        return [
            core_doctor.Check("uv", "ok", "uv-found", ("0.11.4", "/fake/uv")),
            core_doctor.Check("folder:data", "ok", "folder-writable", ("/the/data",)),
            core_doctor.Check("env:alpha", "ok", "env-ready"),
            core_doctor.Check("system:alpha", "ok", "system-declared", ("linux",)),
            core_doctor.Check(
                "system:beta", "warning", "system-not-declared", ("linux", "windows")
            ),
            core_doctor.Check(
                "requires:beta:NI-VISA",
                "unknown",
                "requires-look",
                ("NI-VISA", "to talk to GPIB", "https://example.org/visa"),
            ),
            core_doctor.Check("git", "missing", "git-missing"),
        ]


class Pages:
    """The app with Settings to open, and what the pages need to run on fakes."""

    def __init__(
        self, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.start, self.tmp, self.monkeypatch = start, tmp_path, monkeypatch
        self.built = fake_ensure(monkeypatch)
        self.checks = Checks()
        self.folders: list[Path] = []

    def folder_plugin(self, name: str) -> Path:
        """A plugin in a folder of the lab, on the list (added as the app adds it)."""
        folder = make_plugin(self.tmp / "lab" / name, name)
        sources.add_folder(self.tmp / "cfg", folder)
        self.folders.append(folder)
        return folder

    def open(self, **more: Any) -> ShownApp:
        populate(self.tmp / "data")
        ctx = context(self.tmp, self.tmp / "data", "Alice")
        ctx.app_root = None  # no checkout: only the plugins this test makes
        app = self.start(context=ctx, **more)
        app.bridges.doctor.checker = self.checks
        app.bridges.doctor.find_uv = lambda: "/fake/uv"
        app.bridges.plugins.git = "no-such-git-program"
        ctrl(app, keys()[0].Key_Comma)
        app.wait_until(lambda: open_state(app, "settingsSheet"), "the settings")
        return app


@pytest.fixture
def pages(start_app: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pages:
    # the stood checks speak of Linux and Windows: the page's own system is Linux on every runner
    monkeypatch.setattr(core_plugins, "current_system", lambda: "linux")
    return Pages(start_app, tmp_path, monkeypatch)


def section(app: ShownApp, name: str) -> None:
    app.find("settingsSheet").setProperty("section", name)
    app.wait_until(lambda: app.find(f"settings{name.capitalize()}").isVisible(), name)


def named(app: ShownApp, root: str, name: str) -> list[Any]:
    """The visible items called `name` under `root`, top to bottom (found anew each time)."""
    found = [
        item
        for item in walk(app.find(root), f"the {name} items")
        if item.objectName() == name and item.isVisible()
    ]
    return sorted(found, key=lambda i: i.mapToScene(i.boundingRect().topLeft()).y())


def rows(app: ShownApp) -> dict[str, dict[str, Any]]:
    """The plugin rows: title -> the words they show."""
    return {
        str(row.property("title")): {
            "source": row.property("source"),
            "state": row.property("stateText"),
            "why": row.property("why"),
            "hidden": row.property("hidden"),
            "update": row.property("updateText"),
        }
        for row in named(app, "settingsPlugins", "pluginRow")
    }


def row(app: ShownApp, title: str) -> Any:
    (found,) = [
        r
        for r in named(app, "settingsPlugins", "pluginRow")
        if r.property("title") == title
    ]
    return found


def pick(app: ShownApp, title: str, entry: str) -> None:
    """What a person does: Tab to the row, the Menu key, the entry's first letter, Enter."""
    Key = keys()[0]
    row(app, title).forceActiveFocus()
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "pluginMenu"), "the menu")
    texts = [
        item.get("text", "")
        for item in app.find("pluginMenu").property("items").toVariant()
    ]
    assert entry in texts, texts
    for _ in range(len(texts)):
        picked = app.find("pluginMenu").property("currentIndex")
        if texts[picked] == entry:
            break
        app.key(Key.Key_Down)
    app.key(Key.Key_Return)
    app.wait_until(lambda: not open_state(app, "pluginMenu"), "the menu closed")


def menu_texts(app: ShownApp, title: str) -> list[str]:
    Key = keys()[0]
    row(app, title).forceActiveFocus()
    app.key(Key.Key_Menu)
    app.wait_until(lambda: open_state(app, "pluginMenu"), "the menu")
    texts = [
        item["text"]
        for item in app.find("pluginMenu").property("items").toVariant()
        if item.get("text")
    ]
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "pluginMenu"), "the menu closed")
    return texts


def text_of(app: ShownApp, name: str) -> str:
    return str(app.find(name).property("text"))


def shown(app: ShownApp, name: str) -> bool:
    return bool(app.find(name).property("visible"))


def settled(app: ShownApp) -> None:
    until(lambda: not app.bridges.plugins.busy, what="the plugins job")
    app.settle()


# --- the sections ----------------------------------------------------------------------------------


def test_settings_has_five_sections_and_opens_on_general(pages: Pages) -> None:
    app = pages.open()
    sheet = app.find("settingsSheet")
    assert sheet.property("section") == "general"
    assert app.focus_name() == "settingsLanguage"
    model = app.find("settingsSections").property("model").toVariant()
    assert [m["value"] for m in model] == [
        "general",
        "data",
        "plugins",
        "doctor",
        "updates",
    ]
    assert [m["text"] for m in model] == [
        "General",
        "Data folder",
        "Plugins",
        "Doctor",
        "Updates",
    ]
    assert app.find("settingsGeneral").isVisible()
    for hidden in (
        "settingsData",
        "settingsPlugins",
        "settingsDoctor",
        "settingsUpdates",
    ):
        assert not app.find(hidden).isVisible()


def test_the_keyboard_walks_the_sections_and_one_page_shows(pages: Pages) -> None:
    Key = keys()[0]
    app = pages.open()
    app.key(Key.Key_Backtab)
    assert app.focus_name() == "settingsSections"
    seen = []
    for _ in range(4):
        app.key(Key.Key_Right)
        seen.append(app.find("settingsSheet").property("section"))
        visible = [
            n
            for n in (
                "settingsGeneral",
                "settingsData",
                "settingsPlugins",
                "settingsDoctor",
                "settingsUpdates",
            )
            if app.find(n).isVisible()
        ]
        assert visible == ["settings" + seen[-1].capitalize()]
    assert seen == ["data", "plugins", "doctor", "updates"]
    app.key(Key.Key_Right)  # the last: nowhere further
    assert app.find("settingsSheet").property("section") == "updates"
    app.key(Key.Key_Left)
    assert app.find("settingsSheet").property("section") == "doctor"


def test_the_sheet_opens_on_general_again_and_a_page_keeps_its_own_message(
    pages: Pages, tmp_path: Path
) -> None:
    app = pages.open()
    sheet = app.find("settingsSheet")
    (tmp_path / "file").write_text("x", encoding="utf-8")
    section(app, "data")
    sheet.useFolder(QUrl.fromLocalFile(str(tmp_path / "file" / "data")).toString())
    app.wait_until(lambda: shown(app, "settingsMessage"), "the reason")
    section(app, "general")
    assert not shown(app, "settingsMessage")  # the page it belongs to is gone
    section(app, "plugins")
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: not open_state(app, "settingsSheet"), "closed")
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "reopened")
    assert app.find("settingsSheet").property("section") == "general"
    assert app.focus_name() == "settingsLanguage"


def test_the_data_folder_page_keeps_todays_buttons(pages: Pages) -> None:
    app = pages.open()
    section(app, "data")
    assert text_of(app, "openFolder") == "Show folder"
    assert text_of(app, "dataFolderPath") == str(pages.tmp / "data")
    assert (
        app.find("defaultFolder").property("enabled") is True
    )  # another folder is in use


# --- Plugins (picture D) ---------------------------------------------------------------------------


def test_the_plugins_page_lists_each_plugin_with_its_source_and_state(
    pages: Pages,
) -> None:
    pages.folder_plugin("alpha")
    make_plugin(
        pages.tmp / "cfg" / "plugins" / "beta", "beta"
    )  # in the user plugins folder
    app = pages.open()
    section(app, "plugins")
    listed = rows(app)
    assert list(listed) == ["Alpha", "Beta"]
    folder = pages.folders[0]
    assert listed["Alpha"]["source"] == f"Folder · v0.1.0 · {folder}"
    assert listed["Beta"]["source"].startswith("Your plugins folder · v0.1.0 · ")
    assert (
        listed["Alpha"]["state"] == "To prepare" and listed["Alpha"]["hidden"] is False
    )
    assert text_of(app, "pluginCount") == "2 plugins"
    assert not shown(app, "pluginsEmpty") and not shown(app, "pluginsMessage")


def test_an_empty_list_says_what_to_do(pages: Pages) -> None:
    app = pages.open()
    section(app, "plugins")
    assert rows(app) == {} and shown(app, "pluginsEmpty")
    assert text_of(app, "pluginCount") == "0 plugins"


def test_prepare_again_builds_the_environment_and_the_row_says_ready(
    pages: Pages,
) -> None:
    pages.folder_plugin("alpha")
    app = pages.open()
    section(app, "plugins")
    pick(app, "Alpha", "Prepare again")
    app.wait_until(lambda: rows(app)["Alpha"]["state"] == "Ready", "ready")
    assert [name for name, _, _ in pages.built] == ["alpha"]
    assert shown(app, "pluginsNotice") and text_of(app, "pluginsNotice") == "Ready."


def test_each_kind_of_plugin_has_its_own_menu(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages.folder_plugin("alpha")
    shipped = pages.tmp / "shipped"
    make_plugin(shipped / "gamma", "gamma")
    from nanoapp.bridges import plugins as plugins_module

    monkeypatch.setattr(plugins_module, "shipped_plugins", lambda: shipped)
    app = pages.open()
    section(app, "plugins")
    assert menu_texts(app, "Alpha") == ["Show folder", "Prepare again", "Forget"]
    assert menu_texts(app, "Gamma") == ["Show folder", "Prepare again", "Hide"]
    assert rows(app)["Gamma"]["source"].startswith("With NanoApp · v0.1.0")


def test_show_folder_asks_the_system_to_show_the_plugins_folder(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = pages.folder_plugin("alpha")
    asked: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: asked.append(Path(path)) or True
    )
    app = pages.open()
    section(app, "plugins")
    pick(app, "Alpha", "Show folder")
    app.wait_until(lambda: asked == [folder], "the folder shown")


def test_forget_drops_a_folder_plugin_and_leaves_its_folder(pages: Pages) -> None:
    folder = pages.folder_plugin("alpha")
    pages.folder_plugin("delta")
    app = pages.open()
    section(app, "plugins")
    pick(app, "Alpha", "Forget")
    app.wait_until(lambda: list(rows(app)) == ["Delta"], "forgotten")
    assert (folder / "pyproject.toml").is_file()
    assert text_of(app, "pluginsNotice") == "Forgotten. Its folder was not touched."


def test_a_shipped_plugin_is_hidden_dimmed_and_shown_again(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    shipped = pages.tmp / "shipped"
    make_plugin(shipped / "gamma", "gamma")
    from nanoapp.bridges import plugins as plugins_module

    monkeypatch.setattr(plugins_module, "shipped_plugins", lambda: shipped)
    app = pages.open()
    section(app, "plugins")
    pick(app, "Gamma", "Hide")
    app.wait_until(lambda: rows(app)["Gamma"]["hidden"] is True, "hidden")
    assert row(app, "Gamma").property("opacity") < 1
    tag = named(app, "settingsPlugins", "pluginHidden")
    assert [t.property("text") for t in tag] == ["Hidden"]
    assert menu_texts(app, "Gamma")[-1] == "Show"
    pick(app, "Gamma", "Show")
    app.wait_until(lambda: rows(app)["Gamma"]["hidden"] is False, "shown again")
    assert row(app, "Gamma").property("opacity") == 1


def test_add_from_a_folder_adds_it_where_it_is_and_a_bad_folder_says_why(
    pages: Pages,
) -> None:
    app = pages.open()
    section(app, "plugins")
    page = app.find("settingsPlugins")
    folder = make_plugin(pages.tmp / "lab" / "alpha", "alpha")
    page.addFolderAt(QUrl.fromLocalFile(str(folder)).toString())
    app.wait_until(lambda: list(rows(app)) == ["Alpha"], "added")
    assert text_of(app, "pluginsNotice") == f"Added the plugin in {folder}."
    empty = pages.tmp / "lab" / "empty"
    empty.mkdir()
    page.addFolderAt(QUrl.fromLocalFile(str(empty)).toString())
    app.wait_until(lambda: shown(app, "pluginsMessage"), "the refusal")
    assert text_of(app, "pluginsMessage").startswith(
        "That folder holds no NanoApp plugin"
    )
    assert list(rows(app)) == ["Alpha"] and not shown(app, "pluginsNotice")
    page.addFolderAt(QUrl.fromLocalFile(str(folder)).toString())  # the same again
    app.wait_until(
        lambda: text_of(app, "pluginsMessage") == "That plugin is in the list already.",
        "the refusal",
    )


def test_a_plugin_a_run_uses_is_refused_with_its_reason(pages: Pages) -> None:
    pages.folder_plugin("alpha")
    app = pages.open()
    app.bridges.bench.hub.uses_plugin = lambda name: True
    section(app, "plugins")
    pick(app, "Alpha", "Forget")
    app.wait_until(lambda: shown(app, "pluginsMessage"), "the refusal")
    assert text_of(app, "pluginsMessage") == (
        "A run or the queue is using this plugin. Try again when it ends."
    )
    assert list(rows(app)) == ["Alpha"]


def test_look_for_updates_without_git_says_how_to_get_it(pages: Pages) -> None:
    app = pages.open()
    section(app, "plugins")
    # a Git plugin on the list, so there is something to ask
    git_folder = make_plugin(pages.tmp / "cfg" / "plugins" / "remote", "remote")
    sources._write(
        pages.tmp / "cfg",
        [sources.Source("git", git_folder, "https://example.org/r", "")],
    )
    app.bridges.plugins.refresh()
    app.wait_until(lambda: list(rows(app)) == ["Remote"], "listed")
    app.click(app.find("checkUpdates"))
    app.wait_until(lambda: shown(app, "pluginsMessage"), "the answer")
    assert text_of(app, "pluginsMessage").startswith("Git is not installed.")


@needs_git
def test_add_from_git_by_keyboard_then_look_for_updates_and_update(
    pages: Pages,
) -> None:
    Key = keys()[0]
    remote = Remote(pages.tmp / "remote", "remote-plugin", "v1.0")
    app = pages.open()
    app.bridges.plugins.git = "git"
    section(app, "plugins")
    app.click(app.find("addGit"))
    app.wait_until(lambda: open_state(app, "gitDialog"), "the dialog")
    assert app.focus_name() == "gitAddressInput"
    app.key(Key.Key_Return)  # no address yet
    assert text_of(app, "gitAddress") == "" and open_state(app, "gitDialog")
    assert app.find("gitAddress").property("errorText") == "Type an address first."
    app.type(remote.url)
    app.key(Key.Key_Return)
    app.wait_until(lambda: not open_state(app, "gitDialog"), "the dialog closed")
    app.wait_until(lambda: list(rows(app)) == ["Remote plugin"], "cloned")
    assert rows(app)["Remote plugin"]["source"].startswith("Git · v1.0.0")
    assert text_of(app, "pluginsNotice") == "Added the plugin from Git."
    # a newer tag is out: Look for updates offers Update on its row
    app.wait_until(
        lambda: not shown(app, "gitDialog"), "the dialog gone"
    )  # its fade-out
    remote.release("v1.1", "1.1.0")
    app.click(app.find("checkUpdates"))
    app.wait_until(lambda: rows(app)["Remote plugin"]["update"] == "Update", "offered")
    assert "update: v1.1" in rows(app)["Remote plugin"]["source"]
    assert menu_texts(app, "Remote plugin") == [
        "Show folder",
        "Update",
        "Prepare again",
        "Remove",
    ]
    (button,) = named(app, "settingsPlugins", "pluginUpdate")
    app.click(button)
    app.wait_until(
        lambda: rows(app)["Remote plugin"]["source"].startswith("Git · v1.1.0"),
        "updated",
    )
    assert rows(app)["Remote plugin"]["update"] == ""
    assert text_of(app, "pluginsNotice") == "Updated."


@needs_git
def test_an_update_whose_environment_fails_shows_the_failure_not_updated(
    pages: Pages,
) -> None:
    remote = Remote(pages.tmp / "remote", "remote-plugin", "v1.0")
    app = pages.open()
    app.bridges.plugins.git = "git"
    section(app, "plugins")
    app.bridges.plugins.addGit(remote.url, "")
    app.wait_until(lambda: list(rows(app)) == ["Remote plugin"], "cloned")
    remote.release("v1.1", "1.1.0")
    app.click(app.find("checkUpdates"))
    app.wait_until(lambda: rows(app)["Remote plugin"]["update"] == "Update", "offered")
    fake_ensure(
        pages.monkeypatch,
        error=environments.EnvironmentProblem(
            "remote-plugin", "lock-missing", "Plugin remote-plugin has no uv.lock."
        ),
    )
    (button,) = named(app, "settingsPlugins", "pluginUpdate")
    app.click(button)
    app.wait_until(lambda: shown(app, "pluginsMessage"), "the failure")
    # said once: the banner points to the plugin's row, the row says why
    assert text_of(app, "pluginsMessage") == (
        "The plugin “remote-plugin” could not be prepared. Its row says why."
    )
    assert "no lock file" in rows(app)["Remote plugin"]["why"]
    assert not shown(app, "pluginsNotice")
    assert rows(app)["Remote plugin"]["source"].startswith("Git · v1.1.0")


@needs_git
def test_remove_moves_a_git_plugin_to_the_trash(
    pages: Pages, trashed: list[Path]
) -> None:
    remote = Remote(pages.tmp / "remote", "remote-plugin", "v1.0")
    app = pages.open()
    app.bridges.plugins.git = "git"
    section(app, "plugins")
    app.bridges.plugins.addGit(remote.url, "")
    app.wait_until(lambda: list(rows(app)) == ["Remote plugin"], "cloned")
    pick(app, "Remote plugin", "Remove")
    app.wait_until(lambda: rows(app) == {}, "removed")
    assert len(trashed) == 1 and trashed[0].name.endswith("remote-plugin")
    assert "trash" in text_of(app, "pluginsNotice")


def test_the_git_dialog_closes_with_escape_and_adds_nothing(pages: Pages) -> None:
    Key = keys()[0]
    app = pages.open()
    section(app, "plugins")
    app.click(app.find("addGit"))
    app.wait_until(lambda: open_state(app, "gitDialog"), "the dialog")
    app.key(Key.Key_Escape)
    app.wait_until(lambda: not open_state(app, "gitDialog"), "closed")
    assert open_state(app, "settingsSheet") and rows(app) == {}


# --- Doctor (picture E) ----------------------------------------------------------------------------


def lines(app: ShownApp) -> list[tuple[str, str, str]]:
    """The check lines: (title, state word, text)."""
    found = []
    for line in named(app, "settingsDoctor", "doctorLine"):
        parts = {
            n: [i for i in walk(line, "a check line") if i.objectName() == n]
            for n in ("doctorTitle", "doctorState", "doctorText")
        }
        found.append(
            tuple(str(parts[n][0].property("text")) for n in parts)  # type: ignore[arg-type]
        )
    return found


def test_the_doctor_checks_when_the_page_opens_and_words_every_line(
    pages: Pages,
) -> None:
    app = pages.open()
    assert pages.checks.calls == 0  # nothing runs before the page is asked for
    section(app, "doctor")
    app.wait_until(lambda: lines(app), "the checks")
    assert pages.checks.calls == 1
    assert (
        text_of(app, "doctorHeading") == f"NanoApp {app.bridges.shell.version} · Linux"
    )
    # a plugin the list does not hold keeps its folder name as its label
    assert lines(app) == [
        ("uv", "Fine", "Version 0.11.4"),
        ("Data folder", "Fine", "/the/data · can be written"),
        ("alpha", "Fine", "Its environment is ready."),
        ("beta", "Warning", "It does not say it is made for Linux; it says Windows."),
        ("NI-VISA", "Look yourself", "beta needs it: “to talk to GPIB”"),
        ("Git", "Problem", "A plugin comes from Git, and Git is not installed."),
    ]


def test_a_line_that_can_be_acted_on_offers_its_action(
    pages: Pages, opened: list[str]
) -> None:
    app = pages.open()
    section(app, "doctor")
    app.wait_until(lambda: lines(app), "the checks")
    acts = named(app, "settingsDoctor", "doctorAct")
    assert [a.property("text") for a in acts] == ["Open the page", "How to install it"]
    app.click(acts[0])
    app.wait_until(lambda: opened == ["https://example.org/visa"], "the page")
    app.click(named(app, "settingsDoctor", "doctorAct")[1])
    app.wait_until(lambda: opened[-1] == "https://git-scm.com/downloads", "git's page")


def test_check_again_asks_again_and_the_keyboard_reaches_every_button(
    pages: Pages,
) -> None:
    Key = keys()[0]
    app = pages.open()
    section(app, "doctor")
    app.wait_until(lambda: lines(app), "the checks")
    app.find("settingsSections").forceActiveFocus()
    reached = []
    for _ in range(8):
        app.key(Key.Key_Tab)
        reached.append(app.focus_name())
    assert reached[:2] == ["copyReport", "checkAgain"]
    assert (
        "doctorAct" in reached and "makeIcons" in reached and "closeSettings" in reached
    )
    app.find("checkAgain").forceActiveFocus()
    app.key(Key.Key_Space)
    app.wait_until(lambda: pages.checks.calls == 2, "the second check")


def test_copy_the_report_puts_the_text_on_the_clipboard(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied: list[str] = []
    monkeypatch.setattr(run_module, "copy_text", copied.append)
    app = pages.open()
    section(app, "doctor")
    assert app.find("copyReport").property("enabled") is False  # nothing to copy yet
    app.wait_until(lambda: lines(app), "the checks")
    app.click(app.find("copyReport"))
    app.wait_until(lambda: len(copied) == 1, "the copy")
    assert copied[0].startswith(f"NanoApp {app.bridges.shell.version}\nSystem: linux")
    assert text_of(app, "doctorNotice") == "The report is copied."


def test_make_the_icons_runs_off_the_page_and_a_zip_install_says_why(
    pages: Pages,
) -> None:
    app = pages.open()
    made: list[int] = []
    app.bridges.doctor.make_icons = lambda: made.append(1) or []
    app.bridges.doctor.icons_refusal = lambda: None
    section(app, "doctor")
    app.wait_until(lambda: lines(app), "the checks")
    app.click(app.find("makeIcons"))
    app.wait_until(
        lambda: text_of(app, "doctorNotice") == "The icons are made.", "made"
    )
    assert made == [1]
    app.bridges.doctor.icons_refusal = lambda: "a zip install makes no icons"
    app.click(app.find("makeIcons"))
    app.wait_until(lambda: shown(app, "doctorMessage"), "the refusal")
    assert text_of(app, "doctorMessage").startswith(
        "This copy of NanoApp runs from where"
    )
    assert made == [1]


# --- Updates (picture F) ---------------------------------------------------------------------------


class Releases:
    """A newer release is out, and what installing it needs, on fakes."""

    def __init__(self, pages: Pages, how: tuple[str, str] = ("self", "")) -> None:
        self.net, self.handover = Net(), Handover()
        pages.monkeypatch.setattr(core_updates, "how_to_update", lambda install: how)
        self.pages = pages

    def open(self, available: bool = True) -> ShownApp:
        app = self.pages.open()
        bridge = app.bridges.updates
        bridge.fetch, bridge.fetch_text = self.net.fetch, self.net.fetch_text
        bridge.starter = self.handover
        bridge.launcher = lambda: ["/fake/nanoapp-gui"]
        bridge.find_uv = lambda: "/fake/uv"
        bridge.work_folder = lambda: self.pages.tmp / "update"
        (self.pages.tmp / "update").mkdir(exist_ok=True)
        if available:
            self.net.releases = [
                {
                    "tag_name": "v9.9.0",
                    "html_url": "https://example.org/releases/v9.9.0",
                }
            ]
            bridge.start()
            app.wait_until(lambda: bridge.available != {}, "the release")
        return app


def test_the_updates_page_says_the_version_and_the_switch_follows_the_setting(
    pages: Pages,
) -> None:
    Key = keys()[0]
    app = Releases(pages).open(available=False)
    section(app, "updates")
    assert text_of(app, "updatesVersion") == f"NanoApp {app.bridges.shell.version}"
    switch = app.find("updatesEnabled")
    assert switch.property("checked") is True
    assert switch.property("label") == "Look for a new version once a day"
    assert text_of(app, "updatesState") == "NanoApp is up to date."
    switch.forceActiveFocus()
    app.key(Key.Key_Space)
    app.wait_until(lambda: not app.bridges.updates.enabled, "off")
    assert app.context.settings.update_check is False
    assert switch.property("checked") is False
    assert text_of(app, "updatesState") == "Not looking for a new version."


def test_a_new_version_is_said_and_update_prepares_the_hand_over(
    pages: Pages,
) -> None:
    kit = Releases(pages)
    app = kit.open()
    section(app, "updates")
    assert text_of(app, "updatesState") == (
        f"NanoApp 9.9.0 is out. You have {app.bridges.shell.version}."
    )
    button = app.find("updateNow")
    assert button.property("text") == "Update to 9.9.0" and button.property("enabled")
    left: list[int] = []
    app.bridges.updates.readyToLeave.connect(lambda: left.append(1))
    app.click(button)
    until(lambda: left and kit.handover.started, what="the hand-over")
    assert len(kit.handover.started) == 1 and left == [
        1
    ]  # the bridge says it is ready to leave
    assert not shown(app, "updatesMessage")


def test_update_is_refused_while_a_run_or_the_queue_goes(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = Releases(pages).open()
    monkeypatch.setattr(app.bridges.bench.hub, "has_work", lambda: True)
    section(app, "updates")
    app.click(app.find("updateNow"))
    app.wait_until(lambda: shown(app, "updatesMessage"), "the refusal")
    assert (
        text_of(app, "updatesMessage")
        == "A run or the queue is going. Update when it ends."
    )


def test_a_zip_install_gets_the_release_page_and_a_package_manager_its_command(
    pages: Pages, opened: list[str]
) -> None:
    app = Releases(pages, ("page", "")).open()
    section(app, "updates")
    assert not shown(app, "updateNow") and shown(app, "settingsUpdatePage")
    app.click(app.find("settingsUpdatePage"))
    app.wait_until(
        lambda: opened == ["https://example.org/releases/v9.9.0"], "the page"
    )


def test_a_package_manager_install_shows_its_command_to_select(pages: Pages) -> None:
    app = Releases(pages, ("command", "winget upgrade kodai2199.NanoApp")).open()
    section(app, "updates")
    assert not shown(app, "updateNow") and not shown(app, "settingsUpdatePage")
    field = app.find("settingsUpdateCommand")
    assert (
        field.property("visible")
        and field.property("text") == "winget upgrade kodai2199.NanoApp"
    )
    assert field.property("readOnly") is True


def test_every_new_page_has_italian_words(pages: Pages, tmp_path: Path) -> None:
    app = pages.open()
    app.bridges.language.setLanguage("it")
    app.wait_until(lambda: app.bridges.language.language == "it", "Italian")
    model = app.find("settingsSections").property("model").toVariant()
    assert [m["text"] for m in model] == [
        "Generale",
        "Cartella dei dati",
        "Plugin",
        "Diagnostica",
        "Aggiornamenti",
    ]
    app.bridges.language.setLanguage("en")


def test_plugins_bridge_is_the_one_the_page_talks_to(pages: Pages) -> None:
    app = pages.open()
    assert isinstance(app.bridges.plugins, Plugins)


def test_the_git_dialog_keeps_what_was_typed_when_the_add_is_refused(
    pages: Pages,
) -> None:
    Key = keys()[0]
    app = pages.open()
    section(app, "plugins")
    app.click(app.find("addGit"))
    app.wait_until(lambda: open_state(app, "gitDialog"), "the dialog")
    app.type("https://example.org/lab/plugin.git")
    app.key(Key.Key_Tab)
    app.type("v2")
    plugins = app.bridges.plugins
    plugins.launching = lambda key=None: (
        True
    )  # something else is being done: addGit is refused as busy
    app.key(Key.Key_Return)
    app.settle()
    assert open_state(app, "gitDialog")
    assert text_of(app, "gitAddress") == "https://example.org/lab/plugin.git"
    assert text_of(app, "gitRef") == "v2"
    assert app.find("gitAddress").property("errorText") != ""
    del plugins.launching


@needs_git
def test_an_update_whose_environment_fails_shows_the_failure_and_not_updated(
    pages: Pages, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp_core import environments

    from tests.plugins_support import fake_ensure

    remote = Remote(pages.tmp / "remote", "remote-plugin", "v1.0")
    app = pages.open()
    app.bridges.plugins.git = "git"
    section(app, "plugins")
    app.bridges.plugins.addGit(remote.url, "")
    app.wait_until(lambda: list(rows(app)) == ["Remote plugin"], "cloned")
    fake_ensure(
        monkeypatch,
        error=environments.EnvironmentProblem(
            "remote-plugin", "lock-outdated", "The lock file is out of date."
        ),
    )
    remote.release("v1.1", "1.1.0")
    pick(app, "Remote plugin", "Update")
    app.wait_until(
        lambda: rows(app)["Remote plugin"]["source"].startswith("Git · v1.1.0"),
        "updated",
    )
    app.wait_until(lambda: shown(app, "pluginsMessage"), "the failure")
    assert (
        not shown(app, "pluginsNotice") or text_of(app, "pluginsNotice") != "Updated."
    )
    assert "Its row says why" in text_of(app, "pluginsMessage")
    assert "lock file" in rows(app)["Remote plugin"]["why"]


def test_the_plugins_page_shows_the_notes_as_notes_in_both_languages(
    pages: Pages,
) -> None:
    folder = pages.folder_plugin("alpha")
    path = folder / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    assert "check = true\n" in text
    path.write_text(
        text.replace(
            "check = true\n", 'check = true\nanalyses = ["gone:x", "gone:y"]\n', 1
        ),
        encoding="utf-8",
    )
    pages.folder_plugin("beta")  # no note, no line
    app = pages.open()
    section(app, "plugins")
    shown_row = row(app, "Alpha")
    assert shown_row.property("why") == ""  # a note is not a problem
    assert shown_row.property("note") == (
        "The plugin “gone” is not installed. Suggestions left out: “gone:x”, “gone:y”, "
        "in pulses:pulses."
    )
    assert row(app, "Beta").property("note") == ""
    (note_label,) = [i for i in named(app, "settingsPlugins", "pluginNote")]
    assert note_label.property("text") == shown_row.property("note")
    assert not [i for i in named(app, "settingsPlugins", "pluginWhy")]
    app.bridges.language.setLanguage("it")
    app.wait_until(
        lambda: "non è installato" in str(row(app, "Alpha").property("note")), "Italian"
    )
    assert "“gone:x”" in str(row(app, "Alpha").property("note"))
    app.bridges.language.setLanguage("en")
