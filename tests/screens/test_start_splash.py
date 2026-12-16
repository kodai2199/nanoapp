"""The start (R12): the one main window opens at once with the logo, the screens are made in it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QElapsedTimer, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from nanoapp import app as app_module
from nanoapp import fonts
from nanoapp.app import create
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings, read_settings

Start = Callable[..., Any]
SCREENS = ("overview", "instruments", "experiments", "runsScreen", "experimentPage")


@pytest.fixture
def start(qapp: Any, tmp_path: Path) -> Iterator[Start]:
    started: list[Any] = []

    def run(*, intro_seen: bool = True, early: bool = True, **options: Any) -> Any:
        folders = SystemFolders(
            settings=tmp_path / "cfg",
            logs=tmp_path / "logs",
            documents=tmp_path / "docs",
        )
        context = AppContext(
            folders, AppSettings(data_folder=tmp_path / "data", intro_seen=intro_seen)
        )
        running = create(context, early=early, **options)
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


def built(running: Any) -> bool:
    return bool(running.window.property("screensBuilt"))


def test_the_window_opens_with_the_logo_before_the_fonts_and_the_bridges(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp import bridges

    seen: dict[str, Any] = {}
    registered = bridges.register
    loaded = fonts.load

    def fonts_load() -> Any:
        seen["windows at fonts"] = len(QGuiApplication.allWindows())
        return loaded()

    def register(*args: Any, **options: Any) -> Any:
        windows = QGuiApplication.allWindows()
        seen["windows at bridges"] = len(windows)
        loader = windows[0].findChild(QObject, "splashLoader")
        seen["splash"] = loader is not None and loader.property("item") is not None
        seen["live"] = windows[0].property("live")
        seen["shown"] = windows[0].isVisible()
        return registered(*args, **options)

    monkeypatch.setattr(fonts, "load", fonts_load)
    monkeypatch.setattr(bridges, "register", register)
    running = start(intro_seen=False)
    assert seen == {
        "windows at fonts": 1,
        "windows at bridges": 1,
        "splash": True,
        "live": False,  # the window touches no bridge yet
        "shown": True,
    }
    until(lambda: built(running), "the screens were never all made")
    assert len(QGuiApplication.allWindows()) == 1  # one window, the whole start


def test_the_logo_moves_while_the_window_is_made_and_the_opening_is_not_replayed(
    start: Start, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from nanoapp import bridges

    frames: list[int] = []
    registered = bridges.register

    def register(*args: Any, **options: Any) -> Any:
        QGuiApplication.allWindows()[0].frameSwapped.connect(lambda: frames.append(1))
        return registered(*args, **options)

    monkeypatch.setattr(bridges, "register", register)
    running = start(intro_seen=False)
    window = running.window
    clock: list[float] = []
    until(
        lambda: (
            clock.append(window.findChild(QObject, "splash").property("t"))
            or window.property("drawn") is True
        ),
        "the window drew nothing",
    )
    assert clock == sorted(clock) and clock[-1] > clock[0]  # moving on, never back
    until(lambda: built(running), "the screens were never all made")
    assert len(frames) >= 5
    assert len(window.findChildren(QObject, "splash")) == 1  # one logo, not a second
    assert running.bridges.settings.introSeen is False
    QTest.keyClick(window, Qt.Key.Key_Space)  # the opening is cut short
    loader = window.findChild(QObject, "splashLoader")
    until(lambda: loader.property("active") is False, "the logo never went")
    assert running.bridges.settings.introSeen is True
    assert read_settings(AppSettings, tmp_path / "cfg")[0].intro_seen is True


def test_the_other_screens_are_made_after_the_first_frame_one_by_one(
    start: Start,
) -> None:
    running = start()
    window, shell = running.window, running.window.property("shell")
    assert shell is not None and window.property("drawn") is False
    assert not built(running) and not any(
        shell.property(f"{n}On")
        for n in ("overview", "instruments", "runs", "experiments", "page")
    )
    order: list[str] = []
    window.drawnChanged.connect(lambda: order.append("drawn"))
    for name in ("overview", "instruments", "runs", "experiments", "page"):
        getattr(shell, f"{name}OnChanged").connect(lambda n=name: order.append(n))
    until(lambda: built(running), "the screens were never all made")
    assert order[0] == "drawn" and sorted(order[1:]) == sorted(
        ["overview", "instruments", "runs", "experiments", "page"]
    )
    assert all(shell.property(name) is not None for name in SCREENS)


def test_a_screen_shown_before_its_turn_is_made_at_once(start: Start) -> None:
    running = start()
    window, shell, bridges = (
        running.window,
        running.window.property("shell"),
        running.bridges,
    )
    assert shell.property("overview") is None and shell.property("instruments") is None
    assert bridges.shell.chooseUser(bridges.users.create("u"))
    assert bridges.shell.chooseProject(bridges.projects.create("p"))
    assert shell.property("overview") is not None  # the project's first screen
    assert shell.property("instruments") is None and window.property("drawn") is False
    until(lambda: built(running), "the screens were never all made")


def test_a_window_made_whole_has_every_screen_at_once(start: Start) -> None:
    running = start(early=False)
    assert running.window.property("live") is True and built(running)


@pytest.mark.parametrize(
    "args", [["--version"], ["--shortcuts", "bogus"], ["--self-test"]]
)
def test_a_command_that_needs_no_window_opens_none(
    args: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(*_: Any, **__: Any) -> None:
        raise AssertionError("a window was made")

    monkeypatch.setattr(app_module, "create", never)
    app_module.main(args)
    assert QGuiApplication.allWindows() == []


@pytest.mark.parametrize("args, early", [([], True), (["--check"], False)])
def test_main_opens_the_window_early_except_for_a_check(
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
