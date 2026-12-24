"""The app reads the authors' plugins (M10 R5, R7, R9, R11, R15, R23): the real bridges, the
real reader, real uv offline and real processes. Every wait is for an event."""

import contextlib
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from core_support import analyses as record_support
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp_core import create, environments, reading
from nanoapp_core.names import SystemFolders

from nanoapp import bridges
from nanoapp.bridges import AppContext, Bridges
from tests.bridges_support import enter_project, until

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]
pytest_plugins = ("tests.bridges_support",)


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reading, "_outcomes", {})
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv("UV_PYTHON", sys.executable)


class App:
    def __init__(self, folders: SystemFolders, tmp: Path) -> None:
        self.plugins = folders.settings / "plugins"
        self.root = tmp / "authors"
        self.context = AppContext.load(folders)
        self.context.app_root = None
        self.context.author_root = self.root
        self.tmp = tmp
        self.made: Bridges | None = None

    def start(self) -> Bridges:
        self.made = bridges.register(self.context, self.tmp / "no-i18n")
        return self.made

    def open_project(self) -> None:
        made = self.made
        enter_project(
            SimpleNamespace(
                context=self.context,
                shell=made.shell,
                users=made.users,
                projects=made.projects,
            ),
            "g",
        )
        until(lambda: self.made.instruments.active, what="the instruments")

    def create(self, example: str, name: str) -> Path:
        self.plugins.mkdir(parents=True, exist_ok=True)
        return create.create(example, name, self.plugins).resolve()

    def offers(self) -> dict[str, dict]:
        return {o["plugin"]: o for o in self.made.experiments.offers}

    def offer(self, plugin: str, check: Callable[[dict], Any]) -> dict:
        until(
            lambda: plugin in self.offers() and check(self.offers()[plugin]),
            what=f"the offer of {plugin}: {self.offers().get(plugin)}",
        )
        return self.offers()[plugin]

    def state(self, home: Path, *states: str) -> None:
        until(
            lambda: self.made.authors.state(str(home)) in states,
            what=f"{home.name} {states}, is {self.made.authors.state(str(home))}",
        )

    def copies_left(self) -> list[str]:
        return [p.name for p in (self.root / "copies").iterdir() if p.is_dir()]

    def close(self) -> None:
        if self.made is not None:
            self.made.close()
            self.made = None


@pytest.fixture
def app(qapp: Any, folders: SystemFolders, tmp_path: Path) -> Iterator[App]:
    made = App(folders, tmp_path)
    yield made
    made.close()


def ready(offer: dict) -> bool:
    return bool(offer["parameters"]) and offer["problem"] == {}


def codes(offer: dict) -> list[str]:
    return [b["code"] for b in offer["blockers"]]


def names(offer: dict) -> list[str]:
    return [p["name"] for p in offer["parameters"]]


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def add_parameter(plugin: Path) -> None:
    source = plugin / "iv_curve.py"
    edit(source, "    points: int", "    added: float = Param(1.0),\n    points: int")


def test_save_reaches_the_offers(app: App) -> None:
    app.start()
    app.open_project()
    plugin = app.create("iv-curve", "Mine")
    before = names(app.offer("mine", ready))
    add_parameter(plugin)
    app.offer("mine", lambda o: names(o) != before and "added" in names(o))


def test_created_during_a_run_is_listed(app: App) -> None:
    # R7: the folder is there from the start, so a plugin made once the instruments are open
    # (a run going changes nothing in that) is looked at
    app.start()
    assert app.plugins.is_dir()
    app.open_project()
    until(lambda: not app.made.experiments.loading, what="the first list")
    app.create("iv-curve", "Later")
    app.made.authors.look()
    app.offer("later", ready)


def test_not_read_yet_offers_nothing(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    app.create("iv-curve", "Mine")
    monkeypatch.setattr(reading.Reader, "start", lambda self: None)
    app.start()
    app.open_project()
    offer = app.offer("mine", lambda o: True)
    assert offer["problem"]["code"] == "plugin-reading" and not offer["canStart"]
    assert offer["parameters"] == []


def test_folder_dropped_in_by_hand_is_never_started_unread(app: App) -> None:
    app.start()
    app.open_project()
    plugin = app.create("iv-curve", "Dropped")
    seen: list[dict] = []
    app.made.experiments.offersChanged.connect(
        lambda: seen.extend(app.made.experiments.offers)
    )
    app.made.authors.look()
    offer = app.offer("dropped", ready)
    # whatever was listed before it was read had nothing to start
    assert all(o["canStart"] is False for o in seen if not o["parameters"])
    folder = Path(app.made.experiments.offer(offer["ref"]).folder)
    assert folder.is_relative_to(app.root.resolve())
    assert not (plugin / ".venv").exists()


def test_mistake_blocks_only_its_plugin(app: App) -> None:
    app.start()
    app.open_project()
    bad = app.create("iv-curve", "Bad")
    app.create("iv-curve", "Good")
    app.offer("bad", ready)
    app.offer("good", ready)
    edit(bad / "iv_curve.py", "def iv_curve(", "def iv_curve((")
    offer = app.offer("bad", lambda o: "plugin-mistake" in codes(o))
    assert not offer["canStart"] and offer["parameters"]  # the good copy stays
    assert "plugin-mistake" not in codes(app.offers()["good"])


def test_offline_then_again(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    lock, offline = environments.lock, [True]

    def locked(plugin: str, home: Path, **more: Any) -> None:
        if offline:
            raise environments.EnvironmentProblem(plugin, "failed", "no network")
        lock(plugin, home, **more)

    monkeypatch.setattr(environments, "lock", locked)
    app.start()
    app.open_project()
    plugin = app.create("iv-curve", "Mine")
    offer = app.offer("mine", lambda o: o["problem"].get("code") == "environment")
    # the file named is the author's
    assert Path(offer["file"]).parent == plugin
    offline.clear()
    app.made.experiments.prepare(offer["ref"])
    app.offer("mine", ready)


def test_analysis_keeps_its_copy(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    app.start()
    app.open_project()
    plugin = app.create("peak-current", "Peaks")
    app.state(plugin, "ready")
    analyses = app.made.analyses
    user = app.made.shell.current_user().folder
    run = record_support.make_run(
        user / "g",
        "one",
        [{"v": 0.0, "i": 1.0}, {"v": 1.0, "i": 2.0}],
        {"v": "V", "i": "A"},
        user=user.name,
        project_name="g",
    )
    ref = "peaks:peak_current:peak_current"
    form = analyses.formFor(ref, [str(run)])
    assert form["ref"] == ref, form
    heard: list[str] = []
    analyses.pluginsChanged.connect(lambda: heard.append("changed"))
    edit(plugin / "peak_current.py", "def peak_current(", "def peak_current((")
    app.state(plugin, "mistake")
    until(lambda: heard, what="the page told")
    assert (
        analyses.check(ref, [str(run)], {}, {"v": "v", "i": "i"})["problems"]["plugin"][
            "code"
        ]
        == "plugin-mistake"
    )
    edit(plugin / "peak_current.py", "def peak_current((", "def peak_current(")
    edit(plugin / "peak_current.py", "def peak_current(", "raise_here = 1\ndef gone(")
    app.state(plugin, "mistake")
    edit(plugin / "peak_current.py", "raise_here = 1\ndef gone(", "def peak_current(")
    app.state(plugin, "ready")
    ended: list[tuple] = []
    analyses.finished.connect(lambda *got: ended.append(got))
    analyses.start(ref, [str(run)], {}, {"v": "v", "i": "i"})
    assert analyses.uses_plugin("peaks") and not analyses.uses_plugin("other")
    until(lambda: ended, what="the analysis")
    assert ended[0][1] == "done", ended


def alive(pid: int) -> bool:
    with contextlib.suppress(OSError):
        os.kill(pid, 0)
        return True
    return False


@pytest.mark.skipif(sys.platform == "win32", reason="os.kill(pid, 0) ends it there")
def test_shutdown_leaves_no_copy_and_no_process(app: App, tmp_path: Path) -> None:
    app.start()
    plugin = app.create("iv-curve", "Mine")
    app.state(plugin, "ready")
    assert app.copies_left()
    pid = tmp_path / "pid"
    source = plugin / "iv_curve.py"
    source.write_text(
        "import os, pathlib, threading\n"
        f"pathlib.Path({str(pid)!r}).write_text(str(os.getpid()))\n"
        "threading.Event().wait()\n" + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    until(lambda: pid.exists() and pid.read_text(), what="the reading to hang")
    app.close()
    assert not alive(int(pid.read_text()))
    assert app.copies_left() == []
    assert not (plugin / ".venv").exists()


def test_a_root_that_cannot_be_used_is_said_and_the_app_still_closes(app: App) -> None:
    app.root.write_text("in the way", encoding="utf-8")
    app.create("iv-curve", "Mine")
    app.start()
    app.open_project()
    offer = app.offer("mine", lambda o: o["problem"] != {})
    assert offer["problem"]["code"] == "environment" and not offer["canStart"]
    app.close()


def test_closing_right_after_the_start_leaves_nothing(app: App) -> None:
    app.create("iv-curve", "Mine")
    app.start()
    app.close()
    assert app.copies_left() == []
