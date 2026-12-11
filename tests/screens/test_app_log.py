"""The app writes its log in the context's log folder and takes the handler off when it closes."""

import json
import logging
from pathlib import Path

import pytest
from nanoapp_core.settings import LOG_FILE

from tests.conftest import ShownApp

pytest_plugins = ("tests.bridges_support",)


def app_handlers() -> list[logging.Handler]:
    return [
        h
        for h in logging.getLogger("nanoapp").handlers
        if isinstance(h, logging.FileHandler)
    ]


def test_the_log_goes_to_the_context_folder_and_the_handler_goes_with_the_app(
    start_app, tmp_path: Path
) -> None:
    before = app_handlers()
    app: ShownApp = start_app()
    assert len(app_handlers()) == len(before) + 1
    logging.getLogger("nanoapp.app").warning("something to find %s", "here")
    for handler in app_handlers():
        handler.flush()
    lines = (tmp_path / "logs" / LOG_FILE).read_text(encoding="utf-8").splitlines()
    assert "something to find here" in [json.loads(line)["message"] for line in lines]
    app.running.close()
    assert app_handlers() == before


def test_a_damaged_settings_file_leaves_a_line_in_the_log(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import nanoapp.app as app_module
    from nanoapp_core.names import SystemFolders
    from nanoapp_core.settings import SETTINGS_FILE

    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    folders.settings.mkdir()
    (folders.settings / SETTINGS_FILE).write_text("{oops", encoding="utf-8")
    monkeypatch.setattr(app_module, "system_folders", lambda: folders)
    running = app_module.create()  # no context: the app finds the folders itself
    try:
        assert running.window is not None
        for handler in app_handlers():
            handler.flush()
    finally:
        running.close()
    text = (tmp_path / "logs" / LOG_FILE).read_text(encoding="utf-8")
    assert "Settings file" in text and "unusable" in text
