"""The settings bridge: where the data lives (M4 spec, F8)."""

import os
import sys
from pathlib import Path

import pytest
from nanoapp.bridges import settings as settings_module
from nanoapp.bridges.context import AppContext
from nanoapp_core.settings import AppSettings, read_settings

from tests.bridges_support import Set, collect, make_project

pytest_plugins = ("tests.bridges_support",)


def test_the_defaults(bridges: Set) -> None:
    assert bridges.settings.dataFolder == str(bridges.context.folders.data)
    assert bridges.settings.isDefault


def test_a_good_folder_switches_everything(bridges: Set, tmp_path: Path) -> None:
    bridges.users.create("old")
    bridges.shell.chooseUser("old")
    make_project(bridges, "g")
    assert bridges.shell.chooseProject("g")
    old_data_folder = bridges.context.data_folder
    target = tmp_path / "new data" / "deeper"
    (target.parent).mkdir()
    (target / "found").mkdir(parents=True)
    changes: list[str] = []
    bridges.settings.dataFolderChanged.connect(lambda: changes.append("settings"))
    bridges.shell.dataFolderChanged.connect(lambda: changes.append("shell"))
    failures = collect(bridges.settings)

    assert bridges.settings.setDataFolder(str(target))

    assert not failures and sorted(changes) == ["settings", "shell"]
    assert bridges.settings.dataFolder == str(target)
    assert bridges.shell.dataFolder == str(target)
    assert not bridges.settings.isDefault
    assert bridges.context.data_folder is not old_data_folder
    assert bridges.context.data_folder.path == target
    assert bridges.shell.user == "" and bridges.shell.project == ""
    assert [u["folder"] for u in bridges.users.users] == ["found"]
    assert bridges.projects.projects == []
    saved = read_settings(AppSettings, bridges.context.folders.settings)[0]
    assert saved.data_folder == target
    assert AppContext.load(bridges.context.folders).data_folder.path == target


def test_a_changed_data_folder_clears_the_last_user(
    bridges: Set, tmp_path: Path
) -> None:
    bridges.users.create("Anna")
    bridges.shell.chooseUser("Anna")
    other = tmp_path / "other"
    (other / "Anna").mkdir(parents=True)
    assert bridges.settings.setDataFolder(str(other))
    assert bridges.context.settings.last_user is None
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[0].last_user
        is None
    )
    assert [u["last"] for u in bridges.users.users] == [False]


def test_a_missing_folder_is_made_and_the_probe_is_removed(
    bridges: Set, tmp_path: Path
) -> None:
    target = tmp_path / "made" / "here"
    assert bridges.settings.setDataFolder(str(target))
    assert target.is_dir() and list(target.iterdir()) == []


def test_the_same_folder_changes_nothing(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    failures = collect(bridges.settings)
    assert bridges.settings.setDataFolder(bridges.settings.dataFolder)
    assert not failures and bridges.shell.user == "a"


def test_the_same_folder_still_saves_the_settings(bridges: Set) -> None:
    bridges.settings.setDataFolder(bridges.settings.dataFolder)
    assert read_settings(AppSettings, bridges.context.folders.settings)[
        0
    ].data_folder == Path(bridges.settings.dataFolder)
    assert bridges.settings.resetDataFolder()  # same folder, stored as the default
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[0].data_folder
        is None
    )


def test_a_relative_path_is_invalid(bridges: Set, tmp_path: Path) -> None:
    failures = collect(bridges.settings)
    assert not bridges.settings.setDataFolder("relative/data")
    assert not bridges.settings.setDataFolder("")
    assert [code for code, _ in failures] == ["invalid-value", "invalid-value"]
    assert failures[0][1] == {"value": "relative/data"}
    assert bridges.settings.isDefault
    assert not (bridges.context.folders.settings / "settings.json").exists()


def test_a_path_that_is_a_file_is_refused_with_the_reason(
    bridges: Set, tmp_path: Path
) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    before = (bridges.context.data_folder.path, bridges.shell.dataFolder)
    afile = tmp_path / "afile"
    afile.write_text("x", encoding="utf-8")
    failures = collect(bridges.settings)
    assert not bridges.settings.setDataFolder(str(afile))
    assert not bridges.settings.setDataFolder(str(afile / "inside"))
    assert [code for code, _ in failures] == ["not-writable", "not-writable"]
    assert all(facts["reason"] for _, facts in failures)
    assert afile.read_text(encoding="utf-8") == "x"
    assert (bridges.context.data_folder.path, bridges.shell.dataFolder) == before
    assert bridges.shell.user == "a"
    assert bridges.context.settings.data_folder is None


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a read-only folder that is enforced",
)
def test_a_read_only_folder_is_refused_with_the_reason(
    bridges: Set, tmp_path: Path
) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    target = tmp_path / "readonly"
    target.mkdir()
    target.chmod(0o500)
    try:
        failures = collect(bridges.settings)
        assert not bridges.settings.setDataFolder(str(target))
        assert [code for code, _ in failures] == ["not-writable"]
        assert failures[0][1]["reason"]
        assert bridges.shell.user == "a"
        assert bridges.context.settings.data_folder is None
        assert list(target.iterdir()) == []
    finally:
        target.chmod(0o700)


def test_reset_goes_back_to_the_default(bridges: Set, tmp_path: Path) -> None:
    assert bridges.settings.setDataFolder(str(tmp_path / "other"))
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    assert bridges.settings.resetDataFolder()
    assert bridges.settings.isDefault
    assert bridges.settings.dataFolder == str(bridges.context.folders.data)
    assert bridges.shell.user == ""
    assert bridges.context.settings.data_folder is None
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[0].data_folder
        is None
    )
    assert bridges.context.folders.data.is_dir()


def test_reset_refuses_when_the_default_cannot_be_used(
    bridges: Set, tmp_path: Path
) -> None:
    assert bridges.settings.setDataFolder(str(tmp_path / "other"))
    bridges.context.folders.documents.mkdir(parents=True)
    bridges.context.folders.data.write_text("a file", encoding="utf-8")
    failures = collect(bridges.settings)
    assert not bridges.settings.resetDataFolder()
    assert [code for code, _ in failures] == ["not-writable"]
    assert bridges.settings.dataFolder == str(tmp_path / "other")


def test_the_probe_file_is_the_only_one_removed_and_leaves_nothing(
    bridges: Set, tmp_path: Path
) -> None:
    target = tmp_path / "probed"
    target.mkdir()
    (target / "mine.txt").write_text("keep", encoding="utf-8")
    assert bridges.settings.setDataFolder(str(target))
    assert [p.name for p in target.iterdir()] == ["mine.txt"]


@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file:///home/elodie/My%20data", "/home/elodie/My data"),
        ("file:///home/elodie/data/", "/home/elodie/data"),
        ("file:///home/elodie/%C3%89lodie", "/home/elodie/Élodie"),
    ],
)
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths")
def test_a_posix_url_becomes_a_local_path(bridges: Set, url: str, path: str) -> None:
    assert bridges.settings.pathFromUrl(url) == path


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file:///C:/Users/elodie/My%20data", "C:\\Users\\elodie\\My data"),
        ("file://server/share/data", "\\\\server\\share\\data"),
    ],
)
def test_a_windows_url_becomes_a_local_path(bridges: Set, url: str, path: str) -> None:
    assert bridges.settings.pathFromUrl(url) == path


@pytest.mark.parametrize("url", ["", "https://example.org/x", "not a url"])
def test_a_url_that_is_not_a_local_file_is_invalid(bridges: Set, url: str) -> None:
    failures = collect(bridges.settings)
    assert bridges.settings.pathFromUrl(url) == ""
    assert failures == [("invalid-value", {"value": url})]


def test_open_data_folder_goes_through_the_module_function(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    failures = collect(bridges.settings)
    bridges.settings.openDataFolder()
    assert opened == [bridges.context.data_folder.path] and not failures


def test_open_data_folder_reports_a_desktop_that_refuses(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings_module, "open_folder", lambda path: False)
    failures = collect(bridges.settings)
    bridges.settings.openDataFolder()
    assert failures == [
        ("cannot-open", {"path": str(bridges.context.data_folder.path)})
    ]


@pytest.mark.parametrize("path", ["/tmp/a\0b", "\0", "/" + "x" * 5000])
def test_a_hostile_path_is_refused_not_raised(bridges: Set, path: str) -> None:
    failures = collect(bridges.settings)
    assert not bridges.settings.setDataFolder(path)
    assert len(failures) == 1 and failures[0][0] in ("invalid-value", "not-writable")
    assert bridges.settings.isDefault


def test_the_probe_has_a_name_of_its_own_each_time(
    bridges: Set, tmp_path: Path
) -> None:
    target = tmp_path / "probed"
    target.mkdir()
    stale = target / f".nanoapp-probe-{os.getpid()}"
    stale.write_text("left by a crash", encoding="utf-8")
    assert bridges.settings.setDataFolder(str(target))
    assert stale.read_text(encoding="utf-8") == "left by a crash"


def test_a_probe_that_cannot_be_removed_is_not_writable(
    bridges: Set, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "unlink", refuse)
    failures = collect(bridges.settings)
    assert not bridges.settings.setDataFolder(str(tmp_path / "target"))
    assert [code for code, _ in failures] == ["not-writable"]
    assert bridges.settings.isDefault


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths")
@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file://localhost/home/elodie/data", "/home/elodie/data"),
        ("FILE:///home/elodie/data", "/home/elodie/data"),
        ("File:///home/elodie/My%20data/", "/home/elodie/My data"),
    ],
)
def test_other_forms_of_a_file_url(bridges: Set, url: str, path: str) -> None:
    assert bridges.settings.pathFromUrl(url) == path


def test_queue_notifications_are_on_by_default_and_the_switch_is_saved(
    bridges: Set,
) -> None:
    assert bridges.settings.queueNotifications is True
    told: list[int] = []
    bridges.settings.queueNotificationsChanged.connect(lambda: told.append(1))
    bridges.settings.set("app", "queue_notifications", True)  # no change: nothing told
    assert told == []
    bridges.settings.set("app", "queue_notifications", False)
    assert bridges.settings.queueNotifications is False and told == [1]
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[
            0
        ].queue_notifications
        is False
    )
    again = AppContext.load(bridges.context.folders)
    assert again.settings.queue_notifications is False
    bridges.settings.set("app", "queue_notifications", True)
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[
            0
        ].queue_notifications
        is True
    )


def test_a_queue_notifications_switch_that_cannot_be_saved_changes_nothing(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(folder: Path, settings: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(settings_module, "write_settings", refuse)
    failures = collect(bridges.settings)
    bridges.settings.set("app", "queue_notifications", False)
    assert bridges.settings.queueNotifications is True
    assert failures and failures[0][0] == "os-error"


def test_the_intro_is_unseen_until_marked_and_the_mark_is_saved(bridges: Set) -> None:
    assert bridges.settings.introSeen is False
    told: list[int] = []
    bridges.settings.introSeenChanged.connect(lambda: told.append(1))
    bridges.settings.set("app", "intro_seen", True)
    assert bridges.settings.introSeen is True and told == [1]
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[0].intro_seen
        is True
    )
    assert AppContext.load(bridges.context.folders).settings.intro_seen is True
    bridges.settings.set("app", "intro_seen", True)  # already seen: nothing told
    assert told == [1]


def test_an_intro_mark_that_cannot_be_saved_changes_nothing(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(folder: Path, settings: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(settings_module, "write_settings", refuse)
    failures = collect(bridges.settings)
    told: list[int] = []
    bridges.settings.introSeenChanged.connect(lambda: told.append(1))
    bridges.settings.set("app", "intro_seen", True)
    assert bridges.settings.introSeen is False and told == []
    assert failures and failures[0][0] == "os-error"
