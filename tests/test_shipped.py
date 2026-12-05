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


# Where the shipped plugins' environments go (D4): the user's local app data, per system.
HOME = Path("/h")


@pytest.mark.parametrize(
    ("environ", "platform", "expected"),
    [
        (
            {"LOCALAPPDATA": "C:/L"},
            "win32",
            Path("C:/L/NanoApp/envs"),
        ),
        ({}, "win32", HOME / "AppData" / "Local" / "NanoApp" / "envs"),
        (
            {},
            "darwin",
            HOME / "Library" / "Application Support" / "NanoApp" / "envs",
        ),
        ({"XDG_DATA_HOME": "/x/data"}, "linux", Path("/x/data/nanoapp/envs")),
        ({}, "linux", HOME / ".local" / "share" / "nanoapp" / "envs"),
        # a relative XDG_DATA_HOME is ignored, as the XDG rules say
        (
            {"XDG_DATA_HOME": "data"},
            "linux",
            HOME / ".local" / "share" / "nanoapp" / "envs",
        ),
    ],
)
def test_the_environments_folder_follows_each_systems_convention(
    environ: dict[str, str], platform: str, expected: Path
):
    assert _shipped.envs_folder(environ, platform, HOME) == expected


def test_the_environments_folder_creates_nothing(tmp_path: Path):
    folder = _shipped.envs_folder({}, "linux", tmp_path)
    assert not folder.exists()
    assert not list(tmp_path.iterdir())


def test_the_environments_folder_reads_the_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert _shipped.envs_folder() == tmp_path / "nanoapp" / "envs"
