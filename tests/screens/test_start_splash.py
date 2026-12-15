"""The logo window that shows before anything loads (R12): made first, handed over on Main's first frame."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QElapsedTimer, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from nanoapp import app as app_module
from nanoapp import fonts, startsplash
from nanoapp.app import create
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings, read_settings

Start = Callable[..., Any]


@pytest.fixture
def start(qapp: Any, tmp_path: Path) -> Iterator[Start]:
    started: list[Any] = []

    def run(*, intro_seen: bool = True, early: bool = True) -> Any:
        folders = SystemFolders(
            settings=tmp_path / "cfg",
            logs=tmp_path / "logs",
            documents=tmp_path / "docs",
        )
        context = AppContext(
            folders, AppSettings(data_folder=tmp_path / "data", intro_seen=intro_seen)
        )
        running = create(context, early=early)
        assert running.window is not None, "\n".join(running.warnings)
        started.append(running)
        return running

    yield run
    for running in reversed(started):
        running.close()


def until(test: Callable[[], bool], message: str) -> None:
    clock = QElapsedTimer()
    clock.start()
    while not test():
        if clock.hasExpired(8000):
            pytest.fail(f"timeout: {message}")
        QGuiApplication.processEvents()
        QTest.qWait(1)


def test_the_logo_window_is_made_before_the_fonts_the_bridges_and_main(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp import bridges

    order: list[str] = []
    made = startsplash.StartSplash.__init__

    def splash_made(self: Any, *args: Any) -> None:
        order.append("splash")
        made(self, *args)
        order.append("splash shown")

    registered = bridges.register
    loaded = fonts.load

    monkeypatch.setattr(startsplash.StartSplash, "__init__", splash_made)
    monkeypatch.setattr(
        bridges,
        "register",
        lambda *a, **k: (order.append("bridges"), registered(*a, **k))[1],
    )
    monkeypatch.setattr(fonts, "load", lambda: (order.append("fonts"), loaded())[1])
    start()
    assert order[:4] == ["splash", "splash shown", "fonts", "bridges"]


def test_main_has_no_logo_of_its_own_and_the_opening_is_not_replayed(
    start: Start, tmp_path: Path
) -> None:
    running = start(intro_seen=False)
    window, logo = running.window, running._start
    assert window.property("splash") is False
    loader = window.findChild(QObject, "splashLoader")
    assert loader is not None and loader.property("active") is False
    assert logo is not None and logo.view.isVisible()
    until(lambda: logo.view.rootObject().property("ready") is True, "Main drew nothing")
    # the opening is still playing: the logo window waits for it, then goes
    assert not logo.closed
    assert running.bridges.settings.introSeen is False
    QTest.keyClick(logo.view, Qt.Key.Key_Space)
    until(lambda: logo.closed, "the logo window never closed")
    assert running.bridges.settings.introSeen is True
    assert read_settings(AppSettings, tmp_path / "cfg")[0].intro_seen is True


def test_without_early_nothing_shows_before_main(start: Start) -> None:
    assert start(early=False)._start is None


@pytest.mark.parametrize("args", [["--version"], ["--shortcuts", "bogus"]])
def test_a_command_that_needs_no_window_shows_no_logo(
    args: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: Any, **__: Any) -> None:
        raise AssertionError("a window was made")

    monkeypatch.setattr(startsplash, "StartSplash", never)
    monkeypatch.setattr(app_module, "create", never)
    app_module.main(args)


@pytest.mark.parametrize("args, early", [([], True), (["--check"], False)])
def test_main_shows_the_logo_early_except_for_a_check(
    args: list[str], early: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def create_(**options: Any) -> Any:
        seen.update(options)
        raise SystemExit(0)

    monkeypatch.setattr(app_module, "create", create_)
    with pytest.raises(SystemExit):
        app_module.main(args)
    assert seen["early"] is early and not seen.get("splash")


def test_the_logo_keeps_moving_while_main_loads(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    pumped = startsplash.StartSplash.pump
    handed = startsplash.StartSplash.hand_over

    def pump(self: Any) -> None:
        pumped(self)
        seen["before"] = self.frames  # the last look before Main begins to load

    def hand_over(self: Any, window: Any, played: Any) -> None:
        seen["after"] = self.frames  # Main is built
        handed(self, window, played)

    monkeypatch.setattr(startsplash.StartSplash, "pump", pump)
    monkeypatch.setattr(startsplash.StartSplash, "hand_over", hand_over)
    start(intro_seen=True)
    assert seen["after"] - seen["before"] >= 5, seen
