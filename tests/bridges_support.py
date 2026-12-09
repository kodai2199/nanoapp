"""Fixtures and helpers shared by the bridge tests (M4 spec, step 5).

Every test works on a temporary data folder; the root `conftest.py` has already pointed home
and the system folders at a temporary folder. The trash is always a fake: one that moves the
folder into a temporary folder, one that refuses. The real one is never called.
"""

from __future__ import annotations

import shutil
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from nanoapp.bridges import trash
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.finder import Finder
from nanoapp.bridges.projects import Projects
from nanoapp.bridges.language import Language
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users
from nanoapp_core.live import (
    BenchView,
    Reason,
    SearchView,
    ZeroView,
)
from nanoapp_core.names import SystemFolders
from nanoapp_core.record import RECORD_FORMAT, write_json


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
    write_json(
        folder / "run.json",
        {
            "format": RECORD_FORMAT,
            "source": {"bench": {}},
            "started": started,
            "state": "done",
        },
    )
    return folder


def make_project(bridges: Set, path: str) -> str:
    """Make a project (and those above it) for the chosen user through the core, as a fixture."""
    data_folder = bridges.context.data_folder
    user = data_folder.user(bridges.shell.user)
    made = data_folder.project_folder(user, path)
    bridges.projects.refresh()
    return made.relative_to(user.folder).as_posix()


def collect(bridge: Any) -> list[tuple[str, str]]:
    """The ``(code, detail)`` pairs the bridge refuses with from now on."""
    seen: list[tuple[str, str]] = []
    bridge.failed.connect(lambda code, detail: seen.append((code, detail)))
    bridge.refused.connect(lambda _action, code, detail: seen.append((code, detail)))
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
            one.language.setLanguage("en")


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


# The live bench, faked: what the Bench bridge is driven with when no worker should start.

ACTIONS = (
    "add_instrument",
    "rename_instrument",
    "set_address",
    "remove_instrument",
    "connect",
    "disconnect",
    "search",
    "cancel_search",
    "bind",
    "add_channel",
    "remove_channel",
    "move_channel",
    "set_limit",
    "warn",
    "accept",
    "cancel_warning",
    "set",
    "stop",
)


def blank_view(**changes: Any) -> BenchView:
    """The view of a bench with nothing in it; `changes` are fields to replace."""
    base = BenchView(
        instruments=(),
        roles=(),
        ready=False,
        next="add-instrument",
        waiting=(Reason("no-instrument"),),
        search=SearchView(False),
        drivers=(),
        zero=ZeroView("idle"),
        problems=(),
    )
    return replace(base, **changes)


class FakeLive:
    """A live bench that records its calls, shows the view a test sets and can refuse.

    `open_gate`, `zero_gate` and `close_gate` (events) make `open`, a zero and `close` wait;
    `zero_seconds` is the estimate its running zero shows; `refuse` maps an action name to the
    exception it raises; `fire` calls `on_change` as the core does. Like the core: `zero()` starts a zero that ends as `zero_not_safe` was when it
    began (the view says "running" until `zero_gate` is set, then "idle" or "failed"), and
    `close()` gives the answer of its first call (`close_error` raised, else `not_safe`) every time.
    """

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.calls: list[tuple[Any, ...]] = []
        self.current = blank_view()
        self.dynamic: Callable[[], BenchView] | None = None
        self.refuse: dict[str, Exception] = {}
        self.kept_channels: list[
            Any
        ] = []  # what `kept()` answers (core's `KeptChannel`s)
        self.not_safe: tuple[Any, ...] = ()  # what the (first) close returns
        self.zero_not_safe: tuple[Any, ...] = ()  # what the next zero ends with
        self.zero_gate: threading.Event | None = None
        self.zero_seconds: float | None = (
            None  # what a running zero says it still takes
        )
        self._zero: tuple[tuple[Any, ...], threading.Event | None] | None = None
        self._answer: Any = None
        self.open_gate: threading.Event | None = None
        self.close_gate: threading.Event | None = None
        self.open_error: Exception | None = None
        self.close_error: Exception | None = None
        self.worker_pids: list[int] = []
        self.opened = threading.Event()
        self.closed = threading.Event()
        self.closing = threading.Event()
        self.threads: dict[str, str] = {}

    def open(self) -> None:
        self.threads["open"] = threading.current_thread().name
        self.calls.append(("open",))
        self.opened.set()
        if self.open_gate is not None:
            assert self.open_gate.wait(30)
        if self.open_error is not None:
            raise self.open_error

    def close(self, timeout: float = 60.0) -> tuple[Any, ...]:
        self.threads["close"] = threading.current_thread().name
        self.calls.append(("close",))
        self.closing.set()
        if self.close_gate is not None:
            assert self.close_gate.wait(30)
        if self._answer is None:
            self._answer = self.close_error or tuple(self.not_safe)
        if isinstance(self._answer, Exception):
            raise self._answer
        self.closed.set()
        return self._answer

    def zero(self) -> None:
        self.threads["zero"] = threading.current_thread().name
        self.calls.append(("zero",))
        if "zero" in self.refuse:
            raise self.refuse["zero"]
        if self._zero is None or self._zero[1] is None or self._zero[1].is_set():
            self._zero = (tuple(self.zero_not_safe), self.zero_gate)

    def kept(self) -> list[Any]:
        return list(self.kept_channels)

    def pids(self) -> list[int]:
        return list(self.worker_pids)

    def view(self) -> BenchView:
        view = self.dynamic() if self.dynamic is not None else self.current
        if self._zero is None or view.zero != ZeroView("idle"):
            return view  # a test that sets the view's zero itself has the last word
        report, gate = self._zero
        if gate is not None and not gate.is_set():
            return replace(
                view, zero=ZeroView("running", remaining_seconds=self.zero_seconds)
            )
        return replace(view, zero=ZeroView("failed" if report else "idle", report))

    def fire(self, *parts: str) -> None:
        """Say a change happened, from the calling thread (a test calls it from its own)."""
        self.kwargs["on_change"](frozenset(parts or ("roles",)))

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [call[1:] for call in self.calls if call[0] == name]


def _action(name: str) -> Callable[..., None]:
    def method(self: FakeLive, *args: Any) -> None:
        self.threads[name] = threading.current_thread().name
        self.calls.append((name, *args))
        if name in self.refuse:
            raise self.refuse[name]

    method.__name__ = name
    return method


for _name in ACTIONS:
    setattr(FakeLive, _name, _action(_name))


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
    predicate: Callable[[], Any], timeout: float = 20.0, what: str = "it"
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
        folder = known[0].folder.name if known else bridges.users.create("u")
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
    support = core_support()
    deadline = time.monotonic() + 15
    while True:
        left = support.processes_with(value)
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


def core_support() -> Any:
    """The core's test helpers for the live bench (file source meters, plugins, ENV), by path."""
    import importlib.util

    name = "live_support"
    if name not in sys.modules:
        path = (
            Path(__file__).resolve().parent.parent
            / "packages"
            / "nanoapp-core"
            / "tests"
            / "live_support.py"
        )
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


class RealFactory:
    """A live_factory making the core's `LiveBench` with the test plugins, an offline
    environment and `fixed` options (read_every, wait, clock ...); keeps what it made."""

    def __init__(self, **fixed: Any) -> None:
        self.fixed = fixed
        self.made: list[Any] = []
        self.make = None

    def __call__(self, **kwargs: Any) -> Any:
        from nanoapp_core.live import LiveBench

        support = core_support()
        options = {
            **kwargs,
            "plugins": support.all_plugins(),
            "env": support.ENV,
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


def gone(pids: list[int], timeout: float = 15.0) -> bool:
    """Whether every process in `pids` has ended (waits for it a little)."""
    support = core_support()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(support.alive(pid) for pid in pids):
            return True
        time.sleep(0.05)
    return not any(support.alive(pid) for pid in pids)
