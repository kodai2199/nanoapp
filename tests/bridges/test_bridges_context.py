"""The application context: folders, settings and the `DataFolder` of the data folder."""

from dataclasses import replace
from pathlib import Path

from nanoapp.bridges.context import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings, read_settings, write_settings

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
    write_settings(folders.settings, replace(context.settings, last_user="elodie"))
    assert AppContext.load(folders).settings.last_user == "elodie"
    assert read_settings(AppSettings, folders.settings)[0].last_user == "elodie"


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
