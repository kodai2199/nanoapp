"""The app's version and the folder of its shipped plugins (M7 S1: D4, D10)."""

import importlib
import importlib.metadata
import sys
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
    (package / "plugins" / "fet-sweeps").mkdir(parents=True)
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


def test_the_index_copy_is_the_repository_file_in_a_checkout():
    root = Path(_shipped.__file__).resolve().parents[2]
    assert _shipped.shipped_index() == root / "plugins-index.toml"


def test_an_installed_app_reads_the_index_copy_inside_its_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    package = tmp_path / "site-packages" / "nanoapp"
    _module_at(monkeypatch, package)
    assert _shipped.shipped_index() == package.resolve() / "plugins-index.toml"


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
    # an XDG path is a POSIX one, whichever system the test runs on
    monkeypatch.setenv("XDG_DATA_HOME", "/data/here")
    assert _shipped.envs_folder() == Path("/data/here") / "nanoapp" / "envs"


def _zip_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, Path]:
    """A zip folder with a shipped plugin whose prepared environment names a Python that is gone."""
    from nanoapp_core import environments

    root = tmp_path / "unzipped"
    (root / "python").mkdir(parents=True)
    (root / "install.toml").write_text('kind = "zip"\n', encoding="utf-8")
    shipped = root / "app" / "nanoapp" / "plugins"
    folder = shipped / "fet-sweeps"
    folder.mkdir(parents=True)
    (folder / "pyproject.toml").write_text(
        "[project]\nname = 'fet-sweeps'\n", encoding="utf-8"
    )
    monkeypatch.setattr("sys.prefix", str(root / "python"))
    monkeypatch.setattr(environments, "_outside", [])  # undone with the test
    environments.keep_outside(shipped, root / "envs")
    env = environments.env_path(folder)
    env.mkdir(parents=True)
    cfg = env / "pyvenv.cfg"
    cfg.write_text(f"home = {tmp_path / 'old' / 'python'}\n", encoding="utf-8")
    return shipped, root, cfg


def test_a_zip_install_points_the_prepared_environments_at_its_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):

    shipped, root, cfg = _zip_install(tmp_path, monkeypatch)
    _shipped.repair_zip_envs(shipped)
    home = root / "python" if sys.platform == "win32" else root / "python" / "bin"
    assert cfg.read_text(encoding="utf-8") == f"home = {home}\n"


def test_outside_a_zip_install_the_environments_are_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):

    shipped, root, cfg = _zip_install(tmp_path, monkeypatch)
    (root / "install.toml").unlink()
    before = cfg.read_text(encoding="utf-8")
    _shipped.repair_zip_envs(shipped)
    assert cfg.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("kind", ["zip", "appimage"])
def test_a_zip_or_an_appimage_keeps_its_prepared_environments_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
):
    root = tmp_path / "mount"
    (root / "app").mkdir(parents=True)
    (root / "install.toml").write_text(f'kind = "{kind}"\n', encoding="utf-8")
    monkeypatch.setattr("sys.prefix", str(root / "app"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert _shipped.zip_root() == root
    assert _shipped.envs_folder() == root / "envs"


def test_author_root_is_outside_the_install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    install = tmp_path / "zip"
    monkeypatch.setattr(_shipped, "zip_root", lambda: install)
    root = _shipped.author_root()
    assert not root.is_relative_to(install)
    assert not root.is_relative_to(Path(_shipped.__file__).parent)
    # tidying the authors' environments never reaches the shipped plugins' ones
    monkeypatch.setattr(_shipped, "zip_root", lambda: None)
    assert _shipped.envs_folder() != root / "envs"
    assert root.parent == _shipped.envs_folder().parent
