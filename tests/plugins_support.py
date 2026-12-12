"""Fixtures and helpers for the Plugins bridge tests (M7 step 6a).

`plugins_set` is the Plugins bridge on the fake bench and fake control (`run_set`), with the shipped
folder, the settings folder and the system's trash all inside `tmp_path`. A plugin here is a copy of
the core's test plugin `pulses` under another name; its environment is never built: `environments`
is faked where a test needs it to be.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import environments
from nanoapp_core.runcontrol import Request

from nanoapp.bridges import _hub, experiments
from nanoapp.bridges.bench import jobs as bench
from nanoapp.bridges import plugins as plugins_module
from nanoapp.bridges.plugins import Plugins
from tests.queue_support import FakeQueue, FakeQueues, make_entry, make_queue_view
from tests.run_support import RunSet
from tests.bridges_support import collect, until

pytest_plugins = ("tests.bridges_support", "tests.run_support")

PULSES = (
    Path(__file__).resolve().parent.parent
    / "packages"
    / "nanoapp-core"
    / "tests"
    / "plugins"
    / "pulses"
)
needs_git = pytest.mark.skipif(
    shutil.which("git") is None, reason="git is not installed"
)


def make_plugin(folder: Path, name: str = "pulses", version: str | None = None) -> Path:
    """A plugin folder: the core's `pulses` under `name` (and `version`)."""
    shutil.copytree(
        PULSES, folder, ignore=shutil.ignore_patterns(".venv", "__pycache__")
    )
    path = folder / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    text = re.sub(r'(?m)^name = "pulses"', f'name = "{name}"', text, count=1)
    if version is not None:
        text = re.sub(
            r'(?m)^version = "[^"]*"', f'version = "{version}"', text, count=1
        )
    path.write_text(text, encoding="utf-8")
    return folder


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *args,
        ],
        cwd=folder,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    return done.stdout.strip()


class Remote:
    """A local bare repository, fed from a working folder (a plugin of `name`)."""

    def __init__(self, root: Path, name: str = "remote-plugin", tag: str = "v1.0"):
        self.work = make_plugin(root / f"{name}-work", name, "1.0.0")
        self.bare = root / f"{name}.git"
        git(self.work, "init", "-q", "-b", "main")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "first")
        if tag:
            git(self.work, "tag", tag)
        git(root, "clone", "-q", "--bare", str(self.work), str(self.bare))
        git(self.work, "remote", "add", "origin", str(self.bare))

    @property
    def url(self) -> str:
        return str(self.bare)

    def release(self, tag: str, version: str) -> None:
        """Commit a new version on main, tag it and push both."""
        path = self.work / "pyproject.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(
            re.sub(r'(?m)^version = "[^"]*"', f'version = "{version}"', text, count=1),
            encoding="utf-8",
        )
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", tag)
        git(self.work, "tag", tag)
        git(self.work, "push", "-q", "origin", "main", "--tags")


@dataclass
class PluginsSet:
    rs: RunSet
    plugins: Plugins
    shipped: Path
    seen: list[tuple[str, str]]  # `refused` (code, detail), in order
    done: list[tuple[str, str]]  # `done` (action, detail), in order

    def __getattr__(self, name: str) -> Any:
        return getattr(self.rs, name)

    @property
    def settings(self) -> Path:
        return self.rs.base.context.folders.settings

    def item(self, name: str) -> dict[str, Any]:
        (found,) = [i for i in self.plugins.items if i["name"] == name]
        return found

    def names(self) -> list[str]:
        return [i["name"] for i in self.plugins.items]

    def settle(self) -> None:
        """Wait until no job runs and the result of the last one was handled."""
        until(lambda: not self.plugins.busy, what="the job to end")


@pytest.fixture
def plugins_set(
    run_set: RunSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Any:
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    for module in (plugins_module, _hub, experiments, bench):
        monkeypatch.setattr(module, "shipped_plugins", lambda: shipped)
    run_set.base.context.queue_factory = FakeQueues(run_set.controls.order)
    bridge = Plugins(run_set.base.context, run_set.base.bench, run_set.experiments)
    made = PluginsSet(run_set, bridge, shipped, collect(bridge), [])
    bridge.done.connect(lambda action, detail: made.done.append((action, detail)))
    yield made
    bridge.shutdown()
    bridge.release()


def fake_ensure(
    monkeypatch: pytest.MonkeyPatch,
    *,
    error: Exception | None = None,
    gate: threading.Event | None = None,
) -> list[tuple[str, Path, str]]:
    """Replace `environments.ensure`; the list holds `(plugin, folder, thread's name)`. With a
    `gate` it waits for it (or for `stop`); with an `error` it raises it. `is_ready` follows."""
    built: list[tuple[str, Path, str]] = []

    def ensure(plugin: str, folder: Path, *, stop: Any = None, **more: Any) -> Path:
        built.append((plugin, Path(folder), threading.current_thread().name))
        if gate is not None:
            while not gate.wait(0.02):
                if stop is not None and stop.is_set():
                    raise environments.EnvironmentProblem(
                        plugin, "cancelled", "cancelled"
                    )
        if error is not None:
            raise error
        return Path(folder) / ".venv" / "bin" / "python"

    monkeypatch.setattr(environments, "ensure", ensure)
    monkeypatch.setattr(
        environments,
        "is_ready",
        lambda plugin, folder: (
            error is None and any(Path(folder) == one for _, one, _ in built)
        ),
    )
    return built


def use(rs: RunSet, experiment: str, *, queued: bool = False) -> None:
    """A run goes on `experiment` (or, with `queued`, an entry waits for it)."""
    if queued:
        queue = rs.base.bench.hub.queue
        assert isinstance(queue, FakeQueue)
        queue.current = make_queue_view(entries=(make_entry(1, ref=experiment),))
    else:
        request = Request(experiment, {"vds": 0.1}, "run", "S", "")
        rs.controls.control.show(
            busy=True, state="running", request=request, run="r1", started=1.0
        )


# --- the core's analyses test helpers (plugins made of manifest blocks, stored runs), loaded by path ---

CORE_TESTS = (
    Path(__file__).resolve().parent.parent / "packages" / "nanoapp-core" / "tests"
)


def _load() -> Any:
    name = "analyses_support"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, CORE_TESTS / "analyses_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


support = _load()
