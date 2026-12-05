"""The app's version and the folder of its shipped plugins (M7 S1: D4, D10)."""

import importlib
import importlib.metadata
from pathlib import Path

import pytest

import nanoapp
from nanoapp import _shipped


def test_the_version_is_the_installed_distributions():
    assert nanoapp.__version__ == importlib.metadata.version("nanoapp")


def test_the_version_is_zero_when_the_app_is_not_installed(
    monkeypatch: pytest.MonkeyPatch,
):
    def missing(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    try:
        assert importlib.reload(nanoapp).__version__ == "0.0.0"
    finally:
        monkeypatch.undo()
        importlib.reload(nanoapp)


def _module_at(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(_shipped, "__file__", str(folder / "_shipped.py"))


def test_a_checkout_has_no_shipped_plugins():
    assert (Path(_shipped.__file__).resolve().parents[2] / "plugins").is_dir()
    assert _shipped.shipped_plugins() is None


def test_an_installed_app_gives_the_plugins_folder_inside_its_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    package = tmp_path / "site-packages" / "nanoapp"
    (package / "plugins" / "iv-curve").mkdir(parents=True)
    _module_at(monkeypatch, package)
    assert _shipped.shipped_plugins() == package.resolve() / "plugins"


def test_an_installed_app_without_the_folder_has_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _module_at(monkeypatch, tmp_path / "site-packages" / "nanoapp")
    assert _shipped.shipped_plugins() is None


def test_a_staged_folder_in_a_checkout_is_not_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    package = tmp_path / "src" / "nanoapp"
    (package / "plugins").mkdir(parents=True)
    (tmp_path / "plugins").mkdir()
    _module_at(monkeypatch, package)
    assert _shipped.shipped_plugins() is None
