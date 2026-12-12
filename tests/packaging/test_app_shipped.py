"""An installed app keeps its shipped plugins' environments out of its install, and reads them (M7 S1)."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from nanoapp_core import environments

from nanoapp import app
from nanoapp.bridges import _hub, experiments
from nanoapp.bridges.bench import jobs as bench

from tests.bridges_support import enter_project, until

pytest_plugins = ("tests.bridges_support", "tests.run_support")


@pytest.fixture(autouse=True)
def _no_registrations():
    environments.reset_outside()
    yield
    environments.reset_outside()


def _create(monkeypatch: pytest.MonkeyPatch, shipped: Path | None, envs: Path) -> None:
    monkeypatch.setattr(app, "shipped_plugins", lambda: shipped)
    monkeypatch.setattr(app, "envs_folder", lambda: envs)
    monkeypatch.setattr(app, "_create", lambda *args, **kwargs: SimpleNamespace())
    running = app.create(None)
    running._collector.stop()


def test_an_installed_app_registers_the_shipped_folder_for_outside_environments(
    qapp: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    shipped = tmp_path / "site" / "nanoapp" / "plugins"
    (shipped / "output-curve").mkdir(parents=True)
    envs = tmp_path / "data" / "envs"
    _create(monkeypatch, shipped, envs)
    assert environments.env_path(shipped / "output-curve").parent == envs.resolve()
    assert not envs.exists()  # registered, not created


def test_a_checkout_registers_nothing(
    qapp: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    plugin = tmp_path / "plugins" / "output-curve"
    plugin.mkdir(parents=True)
    _create(monkeypatch, None, tmp_path / "envs")
    assert environments.env_path(plugin) == plugin.resolve() / ".venv"


def test_the_experiments_look_in_the_shipped_folder(
    run_set: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    shipped = tmp_path / "site" / "nanoapp" / "plugins"
    shipped.mkdir(parents=True)
    run_set.base.context.app_root = None
    assert str(shipped) not in run_set.experiments.pluginFolders
    monkeypatch.setattr(experiments, "shipped_plugins", lambda: shipped)
    assert str(shipped) in run_set.experiments.pluginFolders


def test_the_bench_and_the_run_hub_look_in_the_shipped_folder(
    run_set: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    shipped = tmp_path / "site" / "nanoapp" / "plugins"
    shipped.mkdir(parents=True)
    run_set.base.context.app_root = None
    seen: dict[str, list[Path]] = {}

    def spy(module: Any, name: str) -> None:
        real = module.plugin_folders

        def looking(*args: Any, **kwargs: Any) -> list[Path]:
            seen[name] = real(*args, **kwargs)
            return seen[name]

        monkeypatch.setattr(module, "plugin_folders", looking)
        monkeypatch.setattr(module, "shipped_plugins", lambda: shipped)

    spy(bench, "bench")
    spy(_hub, "hub")
    enter_project(run_set.base)
    until(lambda: len(seen) == 2, what="the bench and the hub looking for plugins")
    assert shipped in seen["bench"]
    assert shipped in seen["hub"]
