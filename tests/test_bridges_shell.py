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
