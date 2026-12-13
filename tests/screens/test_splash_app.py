"""The startup screen in the real window (logo spec, "The startup"): only `create(splash=True)` shows it.

Nothing waits on the splash's timings (R7): the full opening is cut short with a key.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QElapsedTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from tests.conftest import require_exposed
from nanoapp.app import create
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings, read_settings


@pytest.fixture
def start(qapp: Any, tmp_path: Path) -> Iterator[Callable[..., tuple[Any, Any]]]:
    started: list[Any] = []

    def run(*, intro_seen: bool, splash: bool = True) -> tuple[Any, Any]:
        folders = SystemFolders(
            settings=tmp_path / "cfg",
            logs=tmp_path / "logs",
            documents=tmp_path / "docs",
        )
        context = AppContext(
            folders, AppSettings(data_folder=tmp_path / "data", intro_seen=intro_seen)
        )
        running = create(context, splash=splash)
        assert running.window is not None, "\n".join(running.warnings)
        started.append(running)
        window = running.window
        require_exposed(QTest.qWaitForWindowExposed(window))
        window.requestActivate()
        QTest.qWaitForWindowActive(window)
        return running, window

    yield run
    for running in reversed(started):
        running.close()


def until(test: Callable[[], bool], message: str) -> None:
    clock = QElapsedTimer()
    clock.start()
    while not test():
        if clock.hasExpired(5000):
            pytest.fail(f"timeout: {message}")
        QGuiApplication.processEvents()
        QTest.qWait(1)


def loader_active(window: Any) -> bool:
    from PySide6.QtCore import QObject

    loader = window.findChild(QObject, "splashLoader")
    assert loader is not None
    return bool(loader.property("active"))


def test_no_splash_unless_asked(start: Callable[..., tuple[Any, Any]]) -> None:
    _running, window = start(intro_seen=False, splash=False)
    assert window.property("splash") is False
    assert not loader_active(window)


def test_a_later_start_shows_the_mark_until_the_first_frame_then_goes(
    start: Callable[..., tuple[Any, Any]],
) -> None:
    running, window = start(intro_seen=True)
    assert window.property("splash") is True
    until(lambda: not loader_active(window), "the splash never went")
    assert window.property("drawn") is True
    assert running.bridges.settings.snapshot["introSeen"] is True


def test_the_first_start_plays_until_a_key_and_then_remembers_it(
    start: Callable[..., tuple[Any, Any]], tmp_path: Path
) -> None:
    running, window = start(intro_seen=False)
    until(lambda: window.property("drawn") is True, "the window drew nothing")
    assert loader_active(window)
    assert running.bridges.settings.snapshot["introSeen"] is False
    QTest.keyClick(window, Qt.Key.Key_Space)
    until(lambda: not loader_active(window), "the key did not end the opening")
    assert running.bridges.settings.snapshot["introSeen"] is True
    assert read_settings(AppSettings, tmp_path / "cfg")[0].intro_seen is True
