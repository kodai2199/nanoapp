from dataclasses import replace

"""The application context: folders, settings and the `DataFolder` of the data folder."""

import logging
from pathlib import Path

import pytest
from nanoapp.bridges.context import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings, load_settings

pytest_plugins = ("tests.bridges_support",)


def test_load_uses_the_system_folders_by_default() -> None:
    context = AppContext.load()
    assert context.settings == AppSettings()
    assert context.data_folder.path == context.folders.data


def test_the_data_folder_is_the_setting_or_the_default(
    context: AppContext, tmp_path: Path
) -> None:
    assert context.data_folder.path == context.folders.data
    context.settings = replace(context.settings, data_folder=tmp_path / "elsewhere")
    assert context.data_folder.path == tmp_path / "elsewhere"


def test_load_reads_the_saved_settings(
    folders: SystemFolders, context: AppContext
) -> None:
    context.settings = replace(context.settings, last_user="elodie")
    context.save()
    assert AppContext.load(folders).settings.last_user == "elodie"
    assert load_settings(folders.settings).last_user == "elodie"


def test_the_data_folder_follows_the_setting(
    context: AppContext, tmp_path: Path
) -> None:
    first = context.data_folder
    assert first.path == context.folders.data
    assert context.data_folder is first
    context.settings = replace(context.settings, data_folder=tmp_path / "other")
    second = context.data_folder
    assert second is not first
    assert second.path == tmp_path / "other"


def test_a_save_that_fails_is_logged_not_raised(
    folders: SystemFolders, caplog: pytest.LogCaptureFixture
) -> None:
    folders.settings.parent.mkdir(parents=True, exist_ok=True)
    folders.settings.write_text("a file where the folder should be", encoding="utf-8")
    context = AppContext.load(folders)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        context.save()
    assert [r.name for r in caplog.records] == ["nanoapp.app"]
