"""The shell bridge: who is working, in which project, with which theme and window."""

from pathlib import Path

import pytest
from nanoapp.bridges.context import AppContext
from nanoapp_core.store import Store
from nanoapp_core.settings import AppSettings
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.settings import (
    SETTINGS_FILE,
    USER_FORMAT,
    UserSettings,
    write_settings,
)

from tests.bridges_support import Set, act, collect, make_project, watch

pytest_plugins = ("tests.bridges_support",)


def settings_of(bridges: Set, folder: str):
    return DataFolder(bridges.context.data_folder.path).user(folder).settings


def test_the_start_state(bridges: Set) -> None:
    shell = bridges.shell
    assert (shell.user, shell.snapshot["userName"], shell.project) == ("", "", "")
    assert shell.snapshot["scheme"] == "system"
    assert (shell.snapshot["windowWidth"], shell.snapshot["windowHeight"]) == (
        1120,
        720,
    )
    assert shell.snapshot["dataFolder"] == str(bridges.context.folders.data)


def test_choosing_a_user(bridges: Set) -> None:
    folder = bridges.users.create("Élodie")
    chosen: list[str] = []
    bridges.shell.userChosen.connect(chosen.append)
    failures = collect(bridges.shell)
    assert act(bridges.shell, "chooseUser", folder=folder)["ok"]
    assert not failures and chosen == [folder]
    assert bridges.shell.user == folder
    assert bridges.shell.snapshot["userName"] == "Élodie"
    assert bridges.context.settings.last_user == folder
    saved = AppContext.load(bridges.context.folders).settings
    assert saved.last_user == folder


def test_the_first_use_writes_the_settings_of_a_hand_made_folder(
    bridges: Set,
) -> None:
    (bridges.context.data_folder.path / "by hand").mkdir(parents=True)
    bridges.users.refresh()
    assert not (bridges.context.data_folder.path / "by hand" / SETTINGS_FILE).exists()
    assert act(bridges.shell, "chooseUser", folder="by hand")["ok"]
    assert (bridges.context.data_folder.path / "by hand" / SETTINGS_FILE).is_file()
    assert bridges.shell.snapshot["userName"] == "by hand"


def test_choosing_an_unknown_user_changes_nothing(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    failures = collect(bridges.shell)
    chosen: list[str] = []
    bridges.shell.userChosen.connect(chosen.append)
    for folder in ("nobody", "", "../a", "a/b"):
        assert not act(bridges.shell, "chooseUser", folder=folder)["ok"]
    assert [code for code, _ in failures] == ["not-found"] * 4
    assert failures[0][1] == {"what": "folder", "name": "nobody"}
    assert bridges.shell.user == "a" and chosen == []
    assert bridges.context.settings.last_user == "a"


def test_leaving_a_user(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    make_project(bridges, "g")
    bridges.shell.chooseProject("g")
    bridges.shell.leaveUser()
    assert (
        bridges.shell.user,
        bridges.shell.snapshot["userName"],
        bridges.shell.project,
    ) == (
        "",
        "",
        "",
    )
    assert bridges.shell.snapshot["scheme"] == "system"
    assert bridges.context.settings.last_user == "a"


def test_choosing_a_user_clears_the_project(bridges: Set) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    bridges.shell.chooseUser("a")
    make_project(bridges, "g")
    bridges.shell.chooseProject("g")
    bridges.shell.chooseUser("b")
    assert bridges.shell.project == ""


def test_choosing_a_project(bridges: Set) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    make_project(bridges, "xy")
    failures = collect(bridges.shell)
    assert act(bridges.shell, "chooseProject", path="xy")["ok"]
    assert bridges.shell.project == "xy" and not failures
    assert settings_of(bridges, folder).last_project == "xy"
    bridges.shell.leaveProject()
    assert bridges.shell.project == ""
    assert settings_of(bridges, folder).last_project == "xy"


@pytest.mark.parametrize("path", ["nope", "", "../a", "x/nope", "x/../x"])
def test_choosing_an_unknown_project_changes_nothing(bridges: Set, path: str) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    make_project(bridges, "x")
    bridges.shell.chooseProject("x")
    failures = collect(bridges.shell)
    assert not act(bridges.shell, "chooseProject", path=path)["ok"]
    assert [code for code, _ in failures] == ["not-found"]
    assert bridges.shell.project == "x"
    assert settings_of(bridges, folder).last_project == "x"


def test_choosing_a_project_with_no_user(bridges: Set) -> None:
    failures = collect(bridges.shell)
    assert not act(bridges.shell, "chooseProject", path="x")["ok"]
    assert [code for code, _ in failures] == ["not-found"]


def test_the_scheme_is_the_settings_and_falls_back_to_system(bridges: Set) -> None:
    for name in ("dark one", "plain", "odd"):
        bridges.users.create(name)
    root = bridges.context.data_folder.path
    write_settings(root / "dark one", UserSettings(name="dark one", theme="dark"))
    Store(root / "odd" / SETTINGS_FILE, USER_FORMAT).write(
        {"name": "odd", "theme": "purple"}
    )
    bridges.shell.chooseUser("dark one")
    assert bridges.shell.snapshot["scheme"] == "dark"
    bridges.shell.chooseUser("plain")
    assert bridges.shell.snapshot["scheme"] == "system"
    bridges.shell.chooseUser("odd")
    assert bridges.shell.snapshot["scheme"] == "system"


def test_setting_the_scheme_is_saved_in_the_settings(bridges: Set) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    seen = watch(bridges.shell, "scheme")
    assert act(bridges.shell, "setScheme", value="light")["ok"]
    assert bridges.shell.snapshot["scheme"] == "light" and seen == ["light"]
    assert settings_of(bridges, folder).theme == "light"
    bridges.shell.leaveUser()
    bridges.shell.chooseUser(folder)
    assert bridges.shell.snapshot["scheme"] == "light"


@pytest.mark.parametrize("value", ["", "Dark", "blue", "light "])
def test_an_unknown_scheme_is_invalid(bridges: Set, value: str) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    failures = collect(bridges.shell)
    assert not act(bridges.shell, "setScheme", value=value)["ok"]
    assert failures == [("invalid-value", {"value": value})]
    assert bridges.shell.snapshot["scheme"] == "system"
    assert settings_of(bridges, folder).theme == "system"


def test_the_scheme_with_no_user_is_kept_for_the_session(bridges: Set) -> None:
    assert act(bridges.shell, "setScheme", value="dark")["ok"]
    assert bridges.shell.snapshot["scheme"] == "dark"
    assert not bridges.context.folders.settings.exists()
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    assert bridges.shell.snapshot["scheme"] == "system"


def test_the_window_size_comes_from_the_settings(
    make_set, folders, context: AppContext
) -> None:
    context.settings = AppSettings(window=(1280, 800))
    one = make_set(context)
    assert (one.shell.snapshot["windowWidth"], one.shell.snapshot["windowHeight"]) == (
        1280,
        800,
    )


def test_the_window_size_is_saved(bridges: Set) -> None:
    bridges.shell.saveWindowSize(1024, 700)
    assert (
        bridges.shell.snapshot["windowWidth"],
        bridges.shell.snapshot["windowHeight"],
    ) == (1024, 700)
    assert bridges.context.settings.window == (1024, 700)
    assert AppContext.load(bridges.context.folders).settings.window == (1024, 700)


@pytest.mark.parametrize(
    ("width", "height"),
    [(199, 640), (960, 199), (20001, 640), (960, 20001), (0, 0), (-5, 700)],
)
def test_a_size_out_of_bounds_is_ignored(bridges: Set, width: int, height: int) -> None:
    failures = collect(bridges.shell)
    bridges.shell.saveWindowSize(width, height)
    assert (
        bridges.shell.snapshot["windowWidth"],
        bridges.shell.snapshot["windowHeight"],
    ) == (1120, 720)
    assert bridges.context.settings.window is None
    assert not bridges.context.folders.settings.exists()
    assert not failures


@pytest.mark.parametrize("size", [(200, 200), (20000, 20000)])
def test_the_bounds_themselves_are_good(bridges: Set, size: tuple[int, int]) -> None:
    bridges.shell.saveWindowSize(*size)
    assert bridges.context.settings.window == size


def test_the_user_folder_removed_behind_our_back_is_reported_not_raised(
    bridges: Set, tmp_path: Path
) -> None:
    import shutil

    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    shutil.rmtree(bridges.context.data_folder.path / folder)
    failures = collect(bridges.shell)
    assert not act(bridges.shell, "setScheme", value="dark")["ok"]
    assert [code for code, _ in failures] == ["os-error"] or [
        code for code, _ in failures
    ] == ["not-writable"]
    assert bridges.shell.snapshot["scheme"] == "system"


def test_a_user_with_a_damaged_settings_is_chosen_and_the_copy_is_reported(
    bridges: Set,
) -> None:
    folder = bridges.users.create("Anna")
    path = bridges.context.data_folder.path / folder / SETTINGS_FILE
    path.write_bytes(b'{"name": "Anna Maria", "theme": "dark", BROKEN')
    told = watch(bridges.shell, "settingsProblem")
    failures = collect(bridges.shell)
    assert act(bridges.shell, "chooseUser", folder=folder)["ok"]
    assert bridges.shell.user == folder and not failures
    assert (
        act(bridges.shell, "setScheme", value="light")["ok"]
        and bridges.shell.snapshot["scheme"] == "light"
    )
    assert told and bridges.shell.snapshot["settingsProblem"].endswith(".damaged")


def test_the_scheme_chosen_with_no_user_is_the_sessions(bridges: Set) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    assert act(bridges.shell, "setScheme", value="dark")["ok"]
    bridges.shell.chooseUser("a")
    assert bridges.shell.snapshot["scheme"] == "system"  # a's own
    assert act(bridges.shell, "setScheme", value="light")["ok"]
    bridges.shell.leaveUser()
    assert bridges.shell.snapshot["scheme"] == "dark"
    seen = watch(bridges.shell, "scheme")
    bridges.shell.chooseUser("b")
    assert bridges.shell.snapshot["scheme"] == "system"
    bridges.shell.leaveUser()
    assert bridges.shell.snapshot["scheme"] == "dark" and seen == ["system", "dark"]
    bridges.shell.leaveUser()
    assert bridges.shell.snapshot["scheme"] == "dark" and len(seen) == 2


def test_the_session_scheme_survives_a_data_folder_change(
    bridges: Set, tmp_path: Path
) -> None:
    assert act(bridges.shell, "setScheme", value="dark")["ok"]
    assert act(bridges.settings, "setDataFolder", path=str(tmp_path / "elsewhere"))[
        "ok"
    ]
    assert bridges.shell.snapshot["scheme"] == "dark"


def test_the_last_project_follows_the_chosen_user(bridges: Set) -> None:
    folder = bridges.users.create("Anna")
    bridges.shell.chooseUser(folder)
    make_project(bridges, "xy")
    seen: list[str] = []
    bridges.shell.lastProjectChanged.connect(
        lambda: seen.append(bridges.shell.lastProject)
    )
    assert bridges.shell.lastProject == ""
    assert act(bridges.shell, "chooseProject", path="xy")["ok"]
    assert bridges.shell.lastProject == "xy"
    assert seen == ["xy"]
    bridges.shell.leaveProject()
    assert bridges.shell.lastProject == "xy"  # remembered in the settings
    bridges.shell.chooseUser(folder)
    assert bridges.shell.lastProject == "xy"
    bridges.shell.leaveUser()
    assert bridges.shell.lastProject == ""


def test_the_font_starts_as_inter(bridges: Set) -> None:
    assert (bridges.shell.snapshot["font"], bridges.shell.snapshot["fontFamily"]) == (
        "inter",
        "Inter",
    )


def test_set_font_applies_at_once_and_is_saved(bridges: Set, keep_app_font) -> None:
    from PySide6.QtGui import QGuiApplication

    from nanoapp import fonts

    shell = bridges.shell
    failures = collect(shell)
    changed = watch(shell, "fontFamily")
    assert act(shell, "setFont", value="system")["ok"]
    assert (shell.snapshot["font"], shell.snapshot["fontFamily"]) == (
        "system",
        fonts.system_family(),
    )
    assert QGuiApplication.font().family() == fonts.system_family()
    assert AppContext.load(bridges.context.folders).settings.font == "system"
    assert act(shell, "setFont", value="inter")["ok"]
    assert (shell.snapshot["font"], shell.snapshot["fontFamily"]) == ("inter", "Inter")
    assert QGuiApplication.font().family() == "Inter"
    assert AppContext.load(bridges.context.folders).settings.font == "inter"
    assert changed[-1] == "Inter" and not failures


@pytest.mark.parametrize("value", ["", "Inter", "arial", "system "])
def test_set_font_refuses_anything_else(bridges: Set, value: str) -> None:
    failures = collect(bridges.shell)
    assert not act(bridges.shell, "setFont", value=value)["ok"]
    assert failures == [("invalid-value", {"value": value})]
    assert bridges.shell.snapshot["font"] == "inter"
    assert not (bridges.context.folders.settings / "settings.json").exists()


def test_a_saved_system_font_starts_as_the_system_family(make_set, folders) -> None:
    from nanoapp import fonts
    from nanoapp_core.settings import write_settings

    write_settings(folders.settings, AppSettings(font="system"))
    shell = make_set().shell
    assert (shell.snapshot["font"], shell.snapshot["fontFamily"]) == (
        "system",
        fonts.system_family(),
    )


def test_a_missing_inter_falls_back_to_the_system_family(
    make_set, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp import fonts

    monkeypatch.setattr(fonts, "load", lambda: "")
    shell = make_set().shell
    assert (shell.snapshot["font"], shell.snapshot["fontFamily"]) == (
        "inter",
        fonts.system_family(),
    )


def start_of(bridges: Set) -> dict:
    user, project = bridges.shell._start()
    return {"user": user, "project": project}


def test_where_to_start_with_nothing(bridges: Set) -> None:
    assert start_of(bridges) == {"user": "", "project": ""}
    assert not bridges.shell.restore()
    assert bridges.shell.user == ""


def test_where_to_start_in_an_empty_data_folder(bridges: Set) -> None:
    bridges.context.data_folder.path.mkdir(parents=True)
    assert start_of(bridges) == {"user": "", "project": ""}
    assert not bridges.shell.restore()


def test_where_to_start_without_settings_is_the_first_user(bridges: Set) -> None:
    bridges.users.create("Zoe")
    bridges.users.create("anna")
    assert bridges.context.settings.last_user is None
    assert start_of(bridges) == {"user": "anna", "project": ""}
    assert bridges.shell.restore()
    assert bridges.shell.user == "anna"
    assert bridges.shell.project == ""


def test_where_to_start_is_the_last_user_and_its_last_project(
    bridges: Set, make_set
) -> None:
    bridges.users.create("anna")
    zoe = bridges.users.create("Zoe")
    bridges.shell.chooseUser(zoe)
    make_project(bridges, "ab")
    bridges.shell.chooseProject("ab")
    again = make_set(AppContext.load(bridges.context.folders))
    assert start_of(again) == {"user": zoe, "project": "ab"}
    assert again.shell.restore()
    # The project is selected by the window, not opened here.
    assert again.shell.user == zoe and again.shell.project == ""
    assert again.shell.lastProject == "ab"


def test_where_to_start_when_the_last_user_was_removed(
    bridges: Set, make_set, trashed: list[Path]
) -> None:
    bridges.users.create("anna")
    zoe = bridges.users.create("Zoe")
    bridges.shell.chooseUser(zoe)
    import shutil

    shutil.rmtree(bridges.context.data_folder.path / zoe)
    again = make_set(AppContext.load(bridges.context.folders))
    assert again.context.settings.last_user == zoe
    assert start_of(again) == {"user": "anna", "project": ""}
    assert again.shell.restore() and again.shell.user == "anna"


def test_where_to_start_when_the_last_project_was_removed(
    bridges: Set, make_set
) -> None:
    import shutil

    zoe = bridges.users.create("Zoe")
    bridges.shell.chooseUser(zoe)
    make_project(bridges, "g")
    bridges.shell.chooseProject("g")
    shutil.rmtree(bridges.context.data_folder.path / zoe / "g")
    again = make_set(AppContext.load(bridges.context.folders))
    assert start_of(again) == {"user": zoe, "project": ""}
    assert again.shell.restore() and again.shell.user == zoe


def test_restore_changes_nothing_on_disk(bridges: Set) -> None:
    anna = bridges.users.create("anna")
    before = sorted(p.name for p in bridges.context.data_folder.path.iterdir())
    assert bridges.shell.restore() and bridges.shell.user == anna
    assert sorted(p.name for p in bridges.context.data_folder.path.iterdir()) == before


def test_restoring_the_start_writes_no_settings(bridges: Set, make_set) -> None:
    bridges.users.create("anna")
    zoe = bridges.users.create("Zoe")
    folders = bridges.context.folders
    assert not (folders.settings / "settings.json").exists()
    again = make_set(AppContext.load(folders))
    assert again.shell.restore() and again.shell.user == "anna"
    assert not (folders.settings / "settings.json").exists()
    # Choosing on purpose is remembered.
    assert act(again.shell, "chooseUser", folder=zoe)["ok"]
    assert (folders.settings / "settings.json").exists()
