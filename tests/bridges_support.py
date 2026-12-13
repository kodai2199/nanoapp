"""Fixtures and helpers shared by the bridge tests (M4 spec, step 5).

Every test works on a temporary data folder; the root `conftest.py` has already pointed home
and the system folders at a temporary folder. The trash is always a fake: one that moves the
folder into a temporary folder, one that refuses. The real one is never called.
"""

from __future__ import annotations

import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from core_support import live as core_live
from nanoapp_core.names import SystemFolders
from nanoapp_core.record import RECORD_FORMAT
from nanoapp_core.store import Store

from nanoapp.bridges import trash
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.finder import Finder
from nanoapp.bridges.language import Language
from nanoapp.bridges.projects import Projects
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users
from tools.fakes.bench import FakeLive


@dataclass
class Set:
    context: AppContext
    shell: Shell
    users: Users
    projects: Projects
    settings: Settings
    language: Language
    finder: Finder
    bench: Bench | None = None


def make_run(folder: Path, started: str = "2026-05-01T10:00:00+02:00") -> Path:
    """A run folder: just a ``run.json`` with a start time, as the core reads it."""
    folder.mkdir(parents=True, exist_ok=True)
    Store(folder / "run.json", None).write(
        {
            "format": RECORD_FORMAT,
            "source": {"bench": {}},
            "started": started,
            "state": "done",
        }
    )
    return folder


def make_project(bridges: Set, path: str) -> str:
    """Make a project (and those above it) for the chosen user through the core, as a fixture."""
    data_folder = bridges.context.data_folder
    user = data_folder.user(bridges.shell.user)
    made = data_folder.project_folder(user, path)
    bridges.projects.refresh()
    return made.relative_to(user.folder).as_posix()


def act(bridge: Any, name: str, /, **args: Any) -> dict[str, Any]:
    """Do action ``name`` of a `Domain` as QML does; the event it told."""
    return bridge.act(name, args)


def make_user(bridges: Set, name: str) -> str:
    """Make a user through the bridge as QML does; its folder, ``""`` when refused."""
    event = act(bridges.users, "create", name=name)
    return event["detail"]["folder"] if event["ok"] else ""


def create_project(bridges: Set, name: str) -> str:
    """Make a project through the bridge as QML does; its path, ``""`` when refused."""
    event = act(bridges.projects, "create", name=name)
    return event["detail"]["path"] if event["ok"] else ""


def rename_project(bridges: Set, path: str, new_name: str) -> str:
    """Rename a project through the bridge as QML does; its new path, ``""`` when refused."""
    event = act(bridges.projects, "rename", path=path, newName=new_name)
    return event["detail"]["to"] if event["ok"] else ""


def runs_in(bridge: Any, **where: str) -> int:
    """The runs ``Users`` or ``Projects`` counts for the one place ``where`` names; 0 when refused."""
    event = act(bridge, "runCount", **where)
    return event["detail"]["runs"] if event["ok"] else 0


def watch(bridge: Any, field: str) -> list[Any]:
    """The values ``field`` of the bridge's snapshot takes from now on, each when it changes."""
    seen: list[Any] = []
    last = [bridge.snapshot[field]]

    def changed() -> None:
        if bridge.snapshot[field] != last[0]:
            last[0] = bridge.snapshot[field]
            seen.append(last[0])

    bridge.snapshotChanged.connect(changed)
    return seen


def collect(bridge: Any) -> list[tuple[str, dict[str, Any]]]:
    """The ``(code, facts)`` pairs of the problems the bridge refuses with from now on."""
    seen: list[tuple[str, dict[str, Any]]] = []
    if hasattr(bridge, "events"):
        bridge.events.connect(
            lambda event: (
                event["ok"]
                or seen.append((event["problem"]["code"], event["problem"]["facts"]))
            )
        )
        return seen
    bridge.refusedProblem.connect(
        lambda _action, problem: seen.append((problem["code"], problem["facts"]))
    )
    return seen


@pytest.fixture
def folders(tmp_path: Path) -> SystemFolders:
    return SystemFolders(
        settings=tmp_path / "cfg", logs=tmp_path / "logs", documents=tmp_path / "docs"
    )


@pytest.fixture
def context(folders: SystemFolders) -> AppContext:
    return AppContext.load(folders)


@pytest.fixture
def make_set(qapp: Any, tmp_path: Path, folders: SystemFolders) -> Callable[..., Set]:
    """Build the six bridges on a context; the language's translator is removed at the end."""
    made: list[Set] = []

    def build(
        context: AppContext | None = None,
        i18n: Path | None = None,
        bench: bool = False,
    ) -> Set:
        context = context or AppContext.load(folders)
        shell = Shell(context)
        users = Users(context, shell)
        projects = Projects(context, shell)
        settings = Settings(context, shell, users)
        language = Language(context, shell, i18n or tmp_path / "no-i18n")
        finder = Finder(context, shell, users, projects)
        live = Bench(context, shell, settings) if bench else None
        made.append(
            Set(context, shell, users, projects, settings, language, finder, live)
        )
        return made[-1]

    yield build
    for one in made:  # a set handed to an app's close() is deleted there already
        if one.bench is not None and shiboken6.isValid(one.bench):
            one.bench.shutdown()
        if shiboken6.isValid(one.language):
            act(one.language, "setLanguage", code="en")


@pytest.fixture
def bridges(make_set: Callable[..., Set]) -> Set:
    return make_set()


@pytest.fixture
def trashed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Path]:
    """Replace the trash by one that moves the folder into ``tmp_path/trash``."""
    moved: list[Path] = []

    def fake(path: Path) -> tuple[bool, str]:
        target = tmp_path / "trash" / f"{len(moved)}-{path.name}"
        target.parent.mkdir(exist_ok=True)
        shutil.move(str(path), str(target))
        moved.append(target)
        return True, ""

    monkeypatch.setattr(trash, "move_to_trash", fake)
    return moved


@pytest.fixture
def refusing_trash(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Replace the trash by one that refuses; the list holds the paths it was asked for."""
    asked: list[Path] = []

    def refuse(path: Path) -> tuple[bool, str]:
        asked.append(path)
        return False, "no trash here"

    monkeypatch.setattr(trash, "move_to_trash", refuse)
    return asked


@pytest.fixture
def folder_opened(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    from nanoapp.bridges import settings

    asked: list[Path] = []
    monkeypatch.setattr(
        settings, "open_folder", lambda folder: asked.append(Path(folder))
    )
    return asked


# The live bench, faked, is `FakeLive` in `tools/fakes/bench.py`; its factory is here.


class FakeFactory:
    """`AppContext.live_factory`: makes `FakeLive`s and keeps them; `setup` runs on each."""

    def __init__(self) -> None:
        self.made: list[FakeLive] = []
        self.setup: Callable[[FakeLive], None] | None = None

    def __call__(self, **kwargs: Any) -> FakeLive:
        live = FakeLive(**kwargs)
        if self.setup is not None:
            self.setup(live)
        self.made.append(live)
        return live

    @property
    def live(self) -> FakeLive:
        return self.made[-1]


def until(
    predicate: Callable[[], Any], timeout: float = 60.0, what: str = "it"
) -> None:
    """Run the Qt event loop until `predicate()` is true (events, no fixed sleep)."""
    from PySide6.QtCore import QCoreApplication, QEventLoop

    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        QCoreApplication.processEvents(
            QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 20
        )


def settle(rounds: int = 3) -> None:
    """Deliver what is queued now (queued signals from other threads)."""
    from PySide6.QtCore import QCoreApplication

    for _ in range(rounds):
        QCoreApplication.processEvents()


@pytest.fixture
def fake_live() -> FakeFactory:
    return FakeFactory()


@pytest.fixture
def bench_set(
    make_set: Callable[..., Set], context: AppContext, fake_live: FakeFactory
) -> Set:
    """The bridges on a context whose live bench is `fake_live` and that finds no plugin."""
    context.live_factory = fake_live
    context.app_root = None
    return make_set(context, bench=True)


def enter_project(bridges: Set, name: str = "g") -> str:
    """Work as a (new) user in project `name`; the Bench bridge starts opening."""
    if not bridges.shell.user:
        known = bridges.context.data_folder.users()
        folder = known[0].folder.name if known else make_user(bridges, "u")
        assert bridges.shell.chooseUser(folder)
    path = make_project(bridges, name)
    assert bridges.shell.chooseProject(path)
    return path


@pytest.fixture
def worker_token(monkeypatch: pytest.MonkeyPatch) -> str:
    """Marks every process a test starts; none may be left when it ends (where /proc is)."""
    value = f"NANOAPP_BRIDGE_TEST_{uuid.uuid4().hex}"
    monkeypatch.setenv(value, "1")
    yield value
    deadline = time.monotonic() + 15
    while True:
        left = core_live.processes_with(value)
        if not left or time.monotonic() > deadline:
            break
        time.sleep(0.1)
    assert not left, f"processes left running: {left}"


def max_gap(until_done: Callable[[], Any], timeout: float = 30.0) -> float:
    """Run the GUI event loop until `until_done()`; the longest time (seconds) between two
    ticks of a zero-interval timer on that loop, the loop's own responsiveness."""
    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

    stamps: list[float] = []
    timer = QTimer()
    timer.setInterval(0)
    timer.timeout.connect(lambda: stamps.append(time.monotonic()))
    stamps.append(time.monotonic())
    timer.start()
    deadline = time.monotonic() + timeout
    try:
        while not until_done():
            assert time.monotonic() < deadline, "timed out under max_gap"
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 5)
    finally:
        timer.stop()
    stamps.append(time.monotonic())
    return max(b - a for a, b in zip(stamps, stamps[1:]))


class RealFactory:
    """A live_factory making the core's `LiveBench` with the test plugins, an offline
    environment and `fixed` options (read_every, wait, clock ...); keeps what it made."""

    def __init__(self, **fixed: Any) -> None:
        self.fixed = fixed
        self.made: list[Any] = []
        self.make = None

    def __call__(self, **kwargs: Any) -> Any:
        from nanoapp_core.live import LiveBench

        options = {
            **kwargs,
            "plugins": core_live.all_plugins(),
            "env": core_live.ENV,
            "read_every": 0.05,
            **self.fixed,
        }
        made = (self.make or LiveBench)(**options)
        self.made.append(made)
        return made

    @property
    def live(self) -> Any:
        return self.made[-1]


def real_factory(**fixed: Any) -> RealFactory:
    return RealFactory(**fixed)


def gone(pids: list[int], timeout: float = 30.0) -> bool:
    """Whether every process in `pids` has ended (waits for it a little)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(core_live.alive(pid) for pid in pids):
            return True
        time.sleep(0.05)
    return not any(core_live.alive(pid) for pid in pids)
