"""The shell bridge: who is working, in which group, with which theme and window."""

from pathlib import Path

import pytest
from nanoapp.bridges.context import AppContext
from nanoapp_core.record import write_json
from nanoapp_core.settings import AppSettings
from nanoapp_core.workspace import PROFILE, Workspace

from tests.bridges_support import Set, collect

pytest_plugins = ("tests.bridges_support",)


def profile_of(bridges: Set, folder: str):
    return Workspace(bridges.context.data_folder).user(folder).profile


def test_the_start_state(bridges: Set) -> None:
    shell = bridges.shell
    assert (shell.user, shell.userName, shell.group) == ("", "", "")
    assert shell.scheme == "system"
    assert (shell.windowWidth, shell.windowHeight) == (960, 640)
    assert shell.dataFolder == str(bridges.context.folders.data)


def test_choosing_a_user(bridges: Set) -> None:
    folder = bridges.users.create("Élodie")
    chosen: list[str] = []
    bridges.shell.userChosen.connect(chosen.append)
    failures = collect(bridges.shell)
    assert bridges.shell.chooseUser(folder)
    assert not failures and chosen == [folder]
    assert bridges.shell.user == folder
    assert bridges.shell.userName == "Élodie"
    assert bridges.context.settings.last_user == folder
    saved = AppContext.load(bridges.context.folders).settings
    assert saved.last_user == folder


def test_the_first_use_writes_the_profile_of_a_hand_made_folder(
    bridges: Set,
) -> None:
    (bridges.context.data_folder / "by hand").mkdir(parents=True)
    bridges.users.refresh()
    assert not (bridges.context.data_folder / "by hand" / PROFILE).exists()
    assert bridges.shell.chooseUser("by hand")
    assert (bridges.context.data_folder / "by hand" / PROFILE).is_file()
    assert bridges.shell.userName == "by hand"


def test_choosing_an_unknown_user_changes_nothing(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    failures = collect(bridges.shell)
    chosen: list[str] = []
    bridges.shell.userChosen.connect(chosen.append)
    for folder in ("nobody", "", "../a", "a/b"):
        assert not bridges.shell.chooseUser(folder)
    assert [code for code, _ in failures] == ["not-found"] * 4
    assert failures[0][1] == "nobody"
    assert bridges.shell.user == "a" and chosen == []
    assert bridges.context.settings.last_user == "a"


def test_leaving_a_user(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    bridges.groups.create("g")
    bridges.shell.chooseGroup("g")
    bridges.shell.leaveUser()
    assert (bridges.shell.user, bridges.shell.userName, bridges.shell.group) == (
        "",
        "",
        "",
    )
    assert bridges.shell.scheme == "system"
    assert bridges.context.settings.last_user == "a"


def test_choosing_a_user_clears_the_group(bridges: Set) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    bridges.shell.chooseUser("a")
    bridges.groups.create("g")
    bridges.shell.chooseGroup("g")
    bridges.shell.chooseUser("b")
    assert bridges.shell.group == ""


def test_choosing_a_group(bridges: Set) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    bridges.groups.create("x/y")
    failures = collect(bridges.shell)
    assert bridges.shell.chooseGroup("x/y")
    assert bridges.shell.group == "x/y" and not failures
    assert profile_of(bridges, folder).last_group == "x/y"
    bridges.shell.leaveGroup()
    assert bridges.shell.group == ""
    assert profile_of(bridges, folder).last_group == "x/y"


@pytest.mark.parametrize("path", ["nope", "", "../a", "x/nope", "x/../x"])
def test_choosing_an_unknown_group_changes_nothing(bridges: Set, path: str) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    bridges.groups.create("x")
    bridges.shell.chooseGroup("x")
    failures = collect(bridges.shell)
    assert not bridges.shell.chooseGroup(path)
    assert [code for code, _ in failures] == ["not-found"]
    assert bridges.shell.group == "x"
    assert profile_of(bridges, folder).last_group == "x"


def test_choosing_a_group_with_no_user(bridges: Set) -> None:
    failures = collect(bridges.shell)
    assert not bridges.shell.chooseGroup("x")
    assert [code for code, _ in failures] == ["not-found"]


def test_the_scheme_is_the_profiles_and_falls_back_to_system(bridges: Set) -> None:
    for name in ("dark one", "plain", "odd"):
        bridges.users.create(name)
    root = bridges.context.data_folder
    write_json(root / "dark one" / PROFILE, {"format": 1, "theme": "dark"})
    write_json(root / "odd" / PROFILE, {"format": 1, "theme": "purple"})
    bridges.shell.chooseUser("dark one")
    assert bridges.shell.scheme == "dark"
    bridges.shell.chooseUser("plain")
    assert bridges.shell.scheme == "system"
    bridges.shell.chooseUser("odd")
    assert bridges.shell.scheme == "system"


def test_setting_the_scheme_is_saved_in_the_profile(bridges: Set) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    seen: list[str] = []
    bridges.shell.schemeChanged.connect(lambda: seen.append(bridges.shell.scheme))
    assert bridges.shell.setScheme("light")
    assert bridges.shell.scheme == "light" and seen == ["light"]
    assert profile_of(bridges, folder).theme == "light"
    bridges.shell.leaveUser()
    bridges.shell.chooseUser(folder)
    assert bridges.shell.scheme == "light"


@pytest.mark.parametrize("value", ["", "Dark", "blue", "light "])
def test_an_unknown_scheme_is_invalid(bridges: Set, value: str) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    failures = collect(bridges.shell)
    assert not bridges.shell.setScheme(value)
    assert failures == [("invalid", value)]
    assert bridges.shell.scheme == "system"
    assert profile_of(bridges, folder).theme == "system"


def test_the_scheme_with_no_user_is_kept_for_the_session(bridges: Set) -> None:
    assert bridges.shell.setScheme("dark")
    assert bridges.shell.scheme == "dark"
    assert not bridges.context.folders.settings.exists()
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    assert bridges.shell.scheme == "system"


def test_the_window_size_comes_from_the_settings(
    make_set, folders, context: AppContext
) -> None:
    context.settings = AppSettings(window=(1280, 800))
    one = make_set(context)
    assert (one.shell.windowWidth, one.shell.windowHeight) == (1280, 800)


def test_the_window_size_is_saved(bridges: Set) -> None:
    bridges.shell.saveWindowSize(1024, 700)
    assert (bridges.shell.windowWidth, bridges.shell.windowHeight) == (1024, 700)
    assert bridges.context.settings.window == (1024, 700)
    assert AppContext.load(bridges.context.folders).settings.window == (1024, 700)


@pytest.mark.parametrize(
    ("width", "height"),
    [(199, 640), (960, 199), (20001, 640), (960, 20001), (0, 0), (-5, 700)],
)
def test_a_size_out_of_bounds_is_ignored(bridges: Set, width: int, height: int) -> None:
    failures = collect(bridges.shell)
    bridges.shell.saveWindowSize(width, height)
    assert (bridges.shell.windowWidth, bridges.shell.windowHeight) == (960, 640)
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
    shutil.rmtree(bridges.context.data_folder / folder)
    failures = collect(bridges.shell)
    assert not bridges.shell.setScheme("dark")
    assert [code for code, _ in failures] == ["os-error"] or [
        code for code, _ in failures
    ] == ["not-writable"]
    assert bridges.shell.scheme == "system"


DAMAGED = b'{"name": "Anna Maria", "theme": "dark", BROKEN'


def damaged_user(bridges: Set) -> tuple[str, Path]:
    folder = bridges.users.create("Anna")
    path = bridges.context.data_folder / folder / PROFILE
    path.write_bytes(DAMAGED)
    return folder, path


def test_choosing_a_user_with_a_damaged_profile_works_and_writes_nothing(
    bridges: Set,
) -> None:
    folder, path = damaged_user(bridges)
    failures = collect(bridges.shell)
    assert bridges.shell.chooseUser(folder)
    assert bridges.shell.user == folder and not failures
    assert path.read_bytes() == DAMAGED


def test_a_damaged_profile_is_never_overwritten_by_the_scheme(bridges: Set) -> None:
    folder, path = damaged_user(bridges)
    bridges.shell.chooseUser(folder)
    failures = collect(bridges.shell)
    assert bridges.shell.setScheme("light")  # for the session
    assert bridges.shell.scheme == "light"
    assert failures == [("damaged-profile", str(path))]
    assert path.read_bytes() == DAMAGED


def test_a_damaged_profile_is_never_overwritten_by_the_group(bridges: Set) -> None:
    folder, path = damaged_user(bridges)
    bridges.shell.chooseUser(folder)
    bridges.groups.create("g")
    failures = collect(bridges.shell)
    assert bridges.shell.chooseGroup("g")  # for the session
    assert bridges.shell.group == "g"
    assert failures == [("damaged-profile", str(path))]
    assert path.read_bytes() == DAMAGED


def test_the_scheme_chosen_with_no_user_is_the_sessions(bridges: Set) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    assert bridges.shell.setScheme("dark")
    bridges.shell.chooseUser("a")
    assert bridges.shell.scheme == "system"  # a's own
    assert bridges.shell.setScheme("light")
    bridges.shell.leaveUser()
    assert bridges.shell.scheme == "dark"
    seen: list[str] = []
    bridges.shell.schemeChanged.connect(lambda: seen.append(bridges.shell.scheme))
    bridges.shell.chooseUser("b")
    assert bridges.shell.scheme == "system"
    bridges.shell.leaveUser()
    assert bridges.shell.scheme == "dark" and seen == ["system", "dark"]
    bridges.shell.leaveUser()
    assert bridges.shell.scheme == "dark" and len(seen) == 2


def test_the_session_scheme_survives_a_data_folder_change(
    bridges: Set, tmp_path: Path
) -> None:
    assert bridges.shell.setScheme("dark")
    assert bridges.settings.setDataFolder(str(tmp_path / "elsewhere"))
    assert bridges.shell.scheme == "dark"


def test_the_last_group_follows_the_chosen_user(bridges: Set) -> None:
    folder = bridges.users.create("Anna")
    bridges.shell.chooseUser(folder)
    bridges.groups.create("x/y")
    seen: list[str] = []
    bridges.shell.lastGroupChanged.connect(lambda: seen.append(bridges.shell.lastGroup))
    assert bridges.shell.lastGroup == ""
    assert bridges.shell.chooseGroup("x/y")
    assert bridges.shell.lastGroup == "x/y"
    assert seen == ["x/y"]
    bridges.shell.leaveGroup()
    assert bridges.shell.lastGroup == "x/y"  # remembered in the profile
    bridges.shell.chooseUser(folder)
    assert bridges.shell.lastGroup == "x/y"
    bridges.shell.leaveUser()
    assert bridges.shell.lastGroup == ""


def test_the_font_starts_as_inter(bridges: Set) -> None:
    assert (bridges.shell.font, bridges.shell.fontFamily) == ("inter", "Inter")


def test_set_font_applies_at_once_and_is_saved(bridges: Set, keep_app_font) -> None:
    from PySide6.QtGui import QGuiApplication

    from nanoapp import fonts

    shell = bridges.shell
    failures = collect(shell)
    changed: list[str] = []
    shell.fontFamilyChanged.connect(lambda: changed.append(shell.fontFamily))
    assert shell.setFont("system")
    assert (shell.font, shell.fontFamily) == ("system", fonts.system_family())
    assert QGuiApplication.font().family() == fonts.system_family()
    assert AppContext.load(bridges.context.folders).settings.font == "system"
    assert shell.setFont("inter")
    assert (shell.font, shell.fontFamily) == ("inter", "Inter")
    assert QGuiApplication.font().family() == "Inter"
    assert AppContext.load(bridges.context.folders).settings.font == "inter"
    assert changed[-1] == "Inter" and not failures


@pytest.mark.parametrize("value", ["", "Inter", "arial", "system "])
def test_set_font_refuses_anything_else(bridges: Set, value: str) -> None:
    failures = collect(bridges.shell)
    assert not bridges.shell.setFont(value)
    assert failures == [("invalid", value)]
    assert bridges.shell.font == "inter"
    assert not (bridges.context.folders.settings / "settings.json").exists()


def test_a_saved_system_font_starts_as_the_system_family(make_set, folders) -> None:
    from nanoapp import fonts
    from nanoapp_core.settings import save_settings

    save_settings(folders.settings, AppSettings(font="system"))
    shell = make_set().shell
    assert (shell.font, shell.fontFamily) == ("system", fonts.system_family())


def test_a_missing_inter_falls_back_to_the_system_family(
    make_set, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp import fonts

    monkeypatch.setattr(fonts, "load", lambda: "")
    shell = make_set().shell
    assert (shell.font, shell.fontFamily) == ("inter", fonts.system_family())


def start_of(bridges: Set) -> dict:
    return bridges.shell.startState


def test_where_to_start_with_nothing(bridges: Set) -> None:
    assert start_of(bridges) == {"user": "", "group": ""}
    assert not bridges.shell.restore()
    assert bridges.shell.user == ""


def test_where_to_start_in_an_empty_data_folder(bridges: Set) -> None:
    bridges.context.data_folder.mkdir(parents=True)
    assert start_of(bridges) == {"user": "", "group": ""}
    assert not bridges.shell.restore()


def test_where_to_start_without_settings_is_the_first_user(bridges: Set) -> None:
    bridges.users.create("Zoe")
    bridges.users.create("anna")
    assert bridges.context.settings.last_user is None
    assert start_of(bridges) == {"user": "anna", "group": ""}
    assert bridges.shell.restore()
    assert bridges.shell.user == "anna"
    assert bridges.shell.group == ""


def test_where_to_start_is_the_last_user_and_its_last_group(
    bridges: Set, make_set
) -> None:
    bridges.users.create("anna")
    zoe = bridges.users.create("Zoe")
    bridges.shell.chooseUser(zoe)
    bridges.groups.create("a/b")
    bridges.shell.chooseGroup("a/b")
    again = make_set(AppContext.load(bridges.context.folders))
    assert start_of(again) == {"user": zoe, "group": "a/b"}
    assert again.shell.restore()
    # The group is selected by the window, not opened here.
    assert again.shell.user == zoe and again.shell.group == ""
    assert again.shell.lastGroup == "a/b"


def test_where_to_start_when_the_last_user_was_removed(
    bridges: Set, make_set, trashed: list[Path]
) -> None:
    bridges.users.create("anna")
    zoe = bridges.users.create("Zoe")
    bridges.shell.chooseUser(zoe)
    import shutil

    shutil.rmtree(bridges.context.data_folder / zoe)
    again = make_set(AppContext.load(bridges.context.folders))
    assert again.context.settings.last_user == zoe
    assert start_of(again) == {"user": "anna", "group": ""}
    assert again.shell.restore() and again.shell.user == "anna"


def test_where_to_start_when_the_last_group_was_removed(bridges: Set, make_set) -> None:
    import shutil

    zoe = bridges.users.create("Zoe")
    bridges.shell.chooseUser(zoe)
    bridges.groups.create("g")
    bridges.shell.chooseGroup("g")
    shutil.rmtree(bridges.context.data_folder / zoe / "g")
    again = make_set(AppContext.load(bridges.context.folders))
    assert start_of(again) == {"user": zoe, "group": ""}
    assert again.shell.restore() and again.shell.user == zoe


def test_the_start_state_follows_the_data(bridges: Set) -> None:
    seen: list[int] = []
    bridges.shell.startStateChanged.connect(lambda: seen.append(1))
    anna = bridges.users.create("anna")
    assert seen and start_of(bridges)["user"] == anna
    bridges.shell.chooseUser(anna)
    bridges.groups.create("g")
    seen.clear()
    bridges.shell.chooseGroup("g")
    assert seen and start_of(bridges)["group"] == "g"


def test_restore_changes_nothing_on_disk(bridges: Set) -> None:
    anna = bridges.users.create("anna")
    before = sorted(p.name for p in bridges.context.data_folder.iterdir())
    assert bridges.shell.restore() and bridges.shell.user == anna
    assert sorted(p.name for p in bridges.context.data_folder.iterdir()) == before


def test_restoring_the_start_writes_no_settings(bridges: Set, make_set) -> None:
    bridges.users.create("anna")
    zoe = bridges.users.create("Zoe")
    folders = bridges.context.folders
    assert not (folders.settings / "settings.json").exists()
    again = make_set(AppContext.load(folders))
    assert again.shell.restore() and again.shell.user == "anna"
    assert not (folders.settings / "settings.json").exists()
    # Choosing on purpose is remembered.
    assert again.shell.chooseUser(zoe)
    assert (folders.settings / "settings.json").exists()
