"""The settings bridge: where the data lives (M4 spec, F8)."""

import os
import sys
from pathlib import Path

import pytest
from nanoapp.bridges import settings as settings_module
from nanoapp.bridges.context import AppContext
from nanoapp_core.settings import AppSettings, read_settings

from tests.bridges_support import act, collect, make_project, Set
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)


def test_the_defaults(bridges: Set) -> None:
    assert bridges.settings.snapshot["dataFolder"] == str(bridges.context.folders.data)
    assert bridges.settings.snapshot["isDefault"]


def test_a_good_folder_switches_everything(bridges: Set, tmp_path: Path) -> None:
    make_user(bridges, "old")
    bridges.shell.chooseUser("old")
    make_project(bridges, "g")
    assert act(bridges.shell, "chooseProject", path="g")["ok"]
    old_data_folder = bridges.context.data_folder
    target = tmp_path / "new data" / "deeper"
    (target.parent).mkdir()
    (target / "found").mkdir(parents=True)
    changes: list[str] = []
    bridges.settings.snapshotChanged.connect(lambda: changes.append("settings"))
    bridges.shell.dataFolderChanged.connect(lambda: changes.append("shell"))
    failures = collect(bridges.settings)

    assert act(bridges.settings, "setDataFolder", path=str(target))["ok"]

    assert not failures and "settings" in changes and "shell" in changes
    assert bridges.settings.snapshot["dataFolder"] == str(target)
    assert bridges.shell.snapshot["dataFolder"] == str(target)
    assert not bridges.settings.snapshot["isDefault"]
    assert bridges.context.data_folder is not old_data_folder
    assert bridges.context.data_folder.path == target
    assert bridges.shell.user == "" and bridges.shell.project == ""
    assert [u["folder"] for u in bridges.users.snapshot["users"]] == ["found"]
    assert bridges.projects.snapshot["projects"] == []
    saved = read_settings(AppSettings, bridges.context.folders.settings)[0]
    assert saved.data_folder == target
    assert AppContext.load(bridges.context.folders).data_folder.path == target


def test_a_changed_data_folder_clears_the_last_user(
    bridges: Set, tmp_path: Path
) -> None:
    make_user(bridges, "Anna")
    bridges.shell.chooseUser("Anna")
    other = tmp_path / "other"
    (other / "Anna").mkdir(parents=True)
    assert act(bridges.settings, "setDataFolder", path=str(other))["ok"]
    assert bridges.context.settings.last_user is None
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[0].last_user
        is None
    )
    assert [u["last"] for u in bridges.users.snapshot["users"]] == [False]


def test_a_missing_folder_is_made_and_the_probe_is_removed(
    bridges: Set, tmp_path: Path
) -> None:
    target = tmp_path / "made" / "here"
    assert act(bridges.settings, "setDataFolder", path=str(target))["ok"]
    assert target.is_dir() and list(target.iterdir()) == []


def test_the_same_folder_changes_nothing(bridges: Set) -> None:
    make_user(bridges, "a")
    bridges.shell.chooseUser("a")
    failures = collect(bridges.settings)
    assert act(
        bridges.settings, "setDataFolder", path=bridges.settings.snapshot["dataFolder"]
    )["ok"]
    assert not failures and bridges.shell.user == "a"


def test_the_same_folder_still_saves_the_settings(bridges: Set) -> None:
    act(bridges.settings, "setDataFolder", path=bridges.settings.snapshot["dataFolder"])
    assert read_settings(AppSettings, bridges.context.folders.settings)[
        0
    ].data_folder == Path(bridges.settings.snapshot["dataFolder"])
    assert act(bridges.settings, "resetDataFolder")[
        "ok"
    ]  # same folder, stored as the default
    assert (
        read_settings(AppSettings, bridges.context.folders.settings)[0].data_folder
        is None
    )


def test_a_relative_path_is_invalid(bridges: Set, tmp_path: Path) -> None:
    failures = collect(bridges.settings)
    assert not act(bridges.settings, "setDataFolder", path="relative/data")["ok"]
    assert not act(bridges.settings, "setDataFolder", path="")["ok"]
    assert [code for code, _ in failures] == ["invalid-value", "invalid-value"]
    assert failures[0][1] == {"value": "relative/data"}
    assert bridges.settings.snapshot["isDefault"]
    assert not (bridges.context.folders.settings / "settings.json").exists()


def test_a_path_that_is_a_file_is_refused_with_the_reason(
    bridges: Set, tmp_path: Path
) -> None:
    make_user(bridges, "a")
    bridges.shell.chooseUser("a")
    before = (bridges.context.data_folder.path, bridges.shell.snapshot["dataFolder"])
    afile = tmp_path / "afile"
    afile.write_text("x", encoding="utf-8")
    failures = collect(bridges.settings)
    assert not act(bridges.settings, "setDataFolder", path=str(afile))["ok"]
    assert not act(bridges.settings, "setDataFolder", path=str(afile / "inside"))["ok"]
    assert [code for code, _ in failures] == ["not-writable", "not-writable"]
    assert all(facts["reason"] for _, facts in failures)
    assert afile.read_text(encoding="utf-8") == "x"
    assert (
        bridges.context.data_folder.path,
        bridges.shell.snapshot["dataFolder"],
    ) == before
    assert bridges.shell.user == "a"
    assert bridges.context.settings.data_folder is None


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a read-only folder that is enforced",
)
def test_a_read_only_folder_is_refused_with_the_reason(
    bridges: Set, tmp_path: Path
) -> None:
    make_user(bridges, "a")
    bridges.shell.chooseUser("a")
    target = tmp_path / "readonly"
    target.mkdir()
    target.chmod(0o500)
    try:
        failures = collect(bridges.settings)
        assert not act(bridges.settings, "setDataFolder", path=str(target))["ok"]
        assert [code for code, _ in failures] == ["not-writable"]
        assert failures[0][1]["reason"]
        assert bridges.shell.user == "a"
        assert bridges.context.settings.data_folder is None
        assert list(target.iterdir()) == []
    finally:
        target.chmod(0o700)


def test_reset_goes_back_to_the_default(bridges: Set, tmp_path: Path) -> None:
    assert act(bridges.settings, "setDataFolder", path=str(tmp_path / "other"))["ok"]
    make_user(bridges, "a")
    bridges.shell.chooseUser("a")
    assert act(bridges.settings, "resetDataFolder")["ok"]
    assert bridges.settings.snapshot["isDefault"]
    assert bridges.settings.snapshot["dataFolder"] == str(bridges.context.folders.data)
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
    assert act(bridges.settings, "setDataFolder", path=str(tmp_path / "other"))["ok"]
    bridges.context.folders.documents.mkdir(parents=True)
    bridges.context.folders.data.write_text("a file", encoding="utf-8")
    failures = collect(bridges.settings)
    assert not act(bridges.settings, "resetDataFolder")["ok"]
    assert [code for code, _ in failures] == ["not-writable"]
    assert bridges.settings.snapshot["dataFolder"] == str(tmp_path / "other")


def test_the_probe_file_is_the_only_one_removed_and_leaves_nothing(
    bridges: Set, tmp_path: Path
) -> None:
    target = tmp_path / "probed"
    target.mkdir()
    (target / "mine.txt").write_text("keep", encoding="utf-8")
    assert act(bridges.settings, "setDataFolder", path=str(target))["ok"]
    assert [p.name for p in target.iterdir()] == ["mine.txt"]


@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file:///home/elodie/My%20data", "/home/elodie/My data"),
        ("file:///home/elodie/data/", "/home/elodie/data"),
        ("file:///home/elodie/%C3%89lodie", "/home/elodie/Élodie"),
        ("file://localhost/home/elodie/data", "/home/elodie/data"),
        ("FILE:///home/elodie/data", "/home/elodie/data"),
        ("File:///home/elodie/My%20data/", "/home/elodie/My data"),
    ],
)
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths")
def test_a_posix_url_becomes_a_local_path(bridges: Set, url: str, path: str) -> None:
    assert act(bridges.settings, "pathFromUrl", url=url)["detail"] == {"path": path}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file:///C:/Users/elodie/My%20data", "C:\\Users\\elodie\\My data"),
        ("file://server/share/data", "\\\\server\\share\\data"),
    ],
)
def test_a_windows_url_becomes_a_local_path(bridges: Set, url: str, path: str) -> None:
    assert act(bridges.settings, "pathFromUrl", url=url)["detail"] == {"path": path}


@pytest.mark.parametrize("url", ["", "https://example.org/x", "not a url"])
def test_a_url_that_is_not_a_local_file_is_invalid(bridges: Set, url: str) -> None:
    failures = collect(bridges.settings)
    assert not act(bridges.settings, "pathFromUrl", url=url)["ok"]
    assert failures == [("invalid-value", {"value": url})]


def test_open_data_folder_goes_through_the_module_function(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    failures = collect(bridges.settings)
    act(bridges.settings, "openDataFolder")
    assert opened == [bridges.context.data_folder.path] and not failures


def test_open_data_folder_reports_a_desktop_that_refuses(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings_module, "open_folder", lambda path: False)
    failures = collect(bridges.settings)
    act(bridges.settings, "openDataFolder")
    assert failures == [
        ("cannot-open", {"path": str(bridges.context.data_folder.path)})
    ]


@pytest.mark.parametrize("path", ["/tmp/a\0b", "\0", "/" + "x" * 5000])
def test_a_hostile_path_is_refused_not_raised(bridges: Set, path: str) -> None:
    failures = collect(bridges.settings)
    assert not act(bridges.settings, "setDataFolder", path=path)["ok"]
    assert len(failures) == 1 and failures[0][0] in ("invalid-value", "not-writable")
    assert bridges.settings.snapshot["isDefault"]


def test_the_probe_has_a_name_of_its_own_each_time(
    bridges: Set, tmp_path: Path
) -> None:
    target = tmp_path / "probed"
    target.mkdir()
    stale = target / f".nanoapp-probe-{os.getpid()}"
    stale.write_text("left by a crash", encoding="utf-8")
    assert act(bridges.settings, "setDataFolder", path=str(target))["ok"]
    assert stale.read_text(encoding="utf-8") == "left by a crash"


def test_a_probe_that_cannot_be_removed_is_not_writable(
    bridges: Set, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "unlink", refuse)
    failures = collect(bridges.settings)
    assert not act(bridges.settings, "setDataFolder", path=str(tmp_path / "target"))[
        "ok"
    ]
    assert [code for code, _ in failures] == ["not-writable"]
    assert bridges.settings.snapshot["isDefault"]


@pytest.mark.parametrize(
    ("name", "field", "default"),
    [
        ("queue_notifications", "queueNotifications", True),
        ("intro_seen", "introSeen", False),
    ],
)
def test_an_app_switch_is_saved_and_tells_the_snapshot_once(
    bridges: Set, name: str, field: str, default: bool
) -> None:
    assert bridges.settings.snapshot[field] is default
    told: list[int] = []
    bridges.settings.snapshotChanged.connect(lambda: told.append(1))
    act(bridges.settings, "set", scope="app", name=name, value=default)  # no change
    assert told == []
    act(bridges.settings, "set", scope="app", name=name, value=not default)
    assert bridges.settings.snapshot[field] is not default and told == [1]
    saved = read_settings(AppSettings, bridges.context.folders.settings)[0]
    assert getattr(saved, name) is not default
    assert getattr(AppContext.load(bridges.context.folders).settings, name) is (
        not default
    )


def test_an_app_switch_that_cannot_be_saved_changes_nothing(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(folder: Path, settings: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(settings_module, "write_settings", refuse)
    failures = collect(bridges.settings)
    told: list[int] = []
    bridges.settings.snapshotChanged.connect(lambda: told.append(1))
    act(bridges.settings, "set", scope="app", name="intro_seen", value=True)
    assert bridges.settings.snapshot["introSeen"] is False and told == []
    assert failures and failures[0][0] == "os-error"
