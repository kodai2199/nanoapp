"""A data folder that cannot be used, and a damaged settings file, are said at once (M4 spec, F6)."""

from dataclasses import replace
import os
import sys
from pathlib import Path

import pytest
from nanoapp.bridges.context import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.store import DAMAGED_SUFFIX
from nanoapp_core.settings import (
    APP_FORMAT,
    SETTINGS_FILE,
    AppSettings,
    read_settings,
)

from tests.bridges_support import act, Set
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)

can_chmod = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a system where a read-only folder refuses writing, and a user who is not root",
)


def with_data(context: AppContext, folder: Path) -> AppContext:
    context.settings = replace(context.settings, data_folder=folder)
    return context


def test_a_usable_folder_has_no_problem_and_nothing_is_made(
    make_set, context: AppContext, tmp_path: Path
) -> None:
    bridges: Set = make_set(with_data(context, tmp_path / "new" / "deeper"))
    assert (
        bridges.settings.snapshot["problem"] == ""
        and bridges.settings.snapshot["problemDetail"] == ""
    )
    assert not (tmp_path / "new").exists()  # looking made nothing


def test_a_folder_under_a_file_is_a_problem_at_once(
    make_set, context: AppContext, tmp_path: Path
) -> None:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    bridges: Set = make_set(with_data(context, tmp_path / "file" / "data"))
    assert bridges.settings.snapshot["problem"] == "not-writable"
    assert "Not a directory" in bridges.settings.snapshot["problemDetail"]
    assert str(tmp_path / "file" / "data") in bridges.settings.snapshot["problemDetail"]
    assert not (tmp_path / "file" / "data").exists()


def test_a_data_folder_that_is_a_file_is_a_problem(
    make_set, context: AppContext, tmp_path: Path
) -> None:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    bridges: Set = make_set(with_data(context, tmp_path / "file"))
    assert bridges.settings.snapshot["problem"] == "not-writable"


@can_chmod
def test_a_read_only_folder_is_a_problem_even_when_not_made_yet(
    make_set, context: AppContext, tmp_path: Path
) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        existing: Set = make_set(with_data(context, locked))
        assert existing.settings.snapshot["problem"] == "not-writable"
        missing: Set = make_set(
            with_data(AppContext.load(context.folders), locked / "data")
        )
        assert missing.settings.snapshot["problem"] == "not-writable"
        assert "Permission denied" in missing.settings.snapshot["problemDetail"]
        assert not (locked / "data").exists()
    finally:
        locked.chmod(0o700)


def test_the_problem_follows_the_folder_and_the_refresh(
    make_set, context: AppContext, tmp_path: Path
) -> None:
    bridges: Set = make_set(context)
    changes: list[str] = []
    bridges.settings.snapshotChanged.connect(
        lambda: (
            changes.append(bridges.settings.snapshot["problem"])
            if bridges.settings.snapshot["problem"] != (changes[-1:] or [""])[0]
            else None
        )
    )
    assert bridges.settings.snapshot["problem"] == ""
    # The folder goes bad behind the app's back; the Users screen refresh finds out.
    (tmp_path / "file").write_text("x", encoding="utf-8")
    context.settings = replace(context.settings, data_folder=tmp_path / "file" / "data")
    assert bridges.settings.snapshot["problem"] == ""
    act(bridges.settings, "refreshProblem")
    assert bridges.settings.snapshot["problem"] == "not-writable"
    act(bridges.settings, "refreshProblem")  # no change: no new snapshot
    assert changes == ["not-writable"]
    # Choosing a good folder clears it.
    assert act(bridges.settings, "setDataFolder", path=str(tmp_path / "good"))["ok"]
    assert (
        bridges.settings.snapshot["problem"] == ""
        and bridges.settings.snapshot["problemDetail"] == ""
    )
    assert changes == ["not-writable", ""]


# --- a damaged settings file ---


def damaged_folders(
    tmp_path: Path, content: bytes = b'{"data_folder": "/lab"'
) -> SystemFolders:
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    folders.settings.mkdir()
    (folders.settings / SETTINGS_FILE).write_bytes(content)
    return folders


def test_a_damaged_file_is_set_aside_at_start_and_the_copy_is_reported(
    make_set, tmp_path: Path
) -> None:
    folders = damaged_folders(tmp_path)
    context = AppContext.load(folders)
    kept = folders.settings / (SETTINGS_FILE + DAMAGED_SUFFIX)
    assert kept.read_bytes() == b'{"data_folder": "/lab"'
    assert context.settings_problem == str(kept)
    bridges: Set = make_set(context)
    assert bridges.shell.snapshot["settingsProblem"] == str(kept)
    # The first save replaces the damaged file; the copy stays as it was.
    make_user(bridges, "Anna")
    bridges.shell.chooseUser("Anna")
    assert read_settings(AppSettings, folders.settings)[0].last_user == "Anna"
    assert kept.read_bytes() == b'{"data_folder": "/lab"'


def test_a_good_or_missing_file_reports_nothing(make_set, tmp_path: Path) -> None:
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    assert AppContext.load(folders).settings_problem == ""
    assert not folders.settings.exists()  # looking made nothing
    folders.settings.mkdir()
    (folders.settings / SETTINGS_FILE).write_text(
        f'{{"format": {APP_FORMAT}, "window": "wide"}}', encoding="utf-8"
    )
    context = AppContext.load(folders)
    assert context.settings_problem == ""
    assert make_set(context).shell.snapshot["settingsProblem"] == ""
    assert not (folders.settings / (SETTINGS_FILE + DAMAGED_SUFFIX)).exists()


def test_the_defaults_after_a_damaged_file_are_plain_defaults(tmp_path: Path) -> None:
    context = AppContext.load(damaged_folders(tmp_path))
    assert context.settings == AppSettings()
