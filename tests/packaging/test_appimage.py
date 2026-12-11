"""The Linux AppImage (specs/tech_stack.html, "AppImage"): the Linux zip packed as an AppImage.

The first tests are quick and always run (Linux and macOS; Windows has no AppRun to start). The ones on a
real AppImage take minutes, so they run only where asked: `NANOAPP_APPIMAGE_FILE=<file>` uses an AppImage
built already (CI builds it in `packages-check`), `NANOAPP_APPIMAGE_TEST=1` builds one here, from
`NANOAPP_ZIP_FILE` when that names a Linux zip, else from a zip built from a copy of the repository.
They start the image twice, from two different read-only mount points, and run the self-test (a transfer
curve through plugin workers) from each.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
WINDOWS = sys.platform == "win32"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_zip = _load("build_zip")
build_installers = _load("build_installers")

posix_only = pytest.mark.skipif(WINDOWS, reason="AppRun is a POSIX shell script")


# -- quick ----------------------------------------------------------------------------------------------


def test_the_name_says_the_version_and_the_architecture():
    name = build_installers.appimage_name("NanoApp-1.2.3-linux-x86_64.zip")
    assert name == "NanoApp-1.2.3-x86_64.AppImage"


def test_a_zip_of_another_system_is_refused():
    with pytest.raises(ValueError):
        build_installers.appimage_name("NanoApp-1.2.3-windows-x86_64.zip")


_FAKE_LAUNCHER = """#!/bin/sh
here=$(cd "$(dirname "$0")" && pwd -P)
printf '%s\\n' "$here" "$@"
"""


def _fake_zip(tmp_path: Path) -> Path:
    """A zip with the Linux zip's top level: the launcher prints its folder and its arguments."""
    stage = tmp_path / "stage"
    (stage / "app" / "bin").mkdir(parents=True)
    (stage / "envs").mkdir()
    (stage / "python" / "bin").mkdir(parents=True)
    (stage / "app" / "bin" / "python").symlink_to("../../python/bin/python3")
    (stage / "install.toml").write_text('kind = "zip"\n', encoding="utf-8")
    launcher = stage / "nanoapp"
    launcher.write_text(_FAKE_LAUNCHER, encoding="utf-8", newline="\n")
    launcher.chmod(0o755)
    archive = tmp_path / "NanoApp-1.2.3-linux-x86_64.zip"
    build_zip.make_zip(stage, archive)
    return archive


@posix_only
def test_the_appdir_holds_the_zip_and_what_an_appimage_needs(tmp_path: Path):
    appdir = tmp_path / "NanoApp.AppDir"
    build_installers.build_appdir(_fake_zip(tmp_path), appdir)
    assert (appdir / "install.toml").read_text(
        encoding="utf-8"
    ) == 'kind = "appimage"\n'
    assert (appdir / "app" / "bin" / "python").is_symlink()
    assert os.readlink(appdir / "app" / "bin" / "python") == "../../python/bin/python3"
    assert (appdir / "nanoapp").stat().st_mode & stat.S_IXUSR
    assert (appdir / "AppRun").stat().st_mode & stat.S_IXUSR
    desktop = (appdir / "nanoapp.desktop").read_text(encoding="utf-8")
    assert "Icon=nanoapp" in desktop and "Exec=nanoapp" in desktop
    mark = (REPO / "src" / "nanoapp" / "brand" / "mark.svg").read_bytes()
    assert (appdir / "nanoapp.svg").read_bytes() == mark
    assert (appdir / ".DirIcon").read_bytes() == mark


@posix_only
@pytest.mark.parametrize("with_appdir", [True, False])
def test_apprun_starts_the_launcher_of_its_own_folder(
    tmp_path: Path, with_appdir: bool
):
    appdir = tmp_path / "mount point"
    build_installers.build_appdir(_fake_zip(tmp_path), appdir)
    elsewhere = tmp_path / "bin"
    elsewhere.mkdir()
    (elsewhere / "nanoapp").symlink_to(appdir / "AppRun")
    env = {k: v for k, v in os.environ.items() if k not in ("APPDIR", "APPIMAGE")}
    if with_appdir:
        env["APPDIR"] = str(appdir)
    done = subprocess.run(
        [str(elsewhere / "nanoapp"), "--version", "two words"],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=True,
    )
    assert done.stdout.splitlines() == [str(appdir.resolve()), "--version", "two words"]


class _Reply:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def read(self) -> bytes:
        return self.data


def test_the_tools_are_pinned_and_checked(tmp_path: Path):
    tools = build_installers.APPIMAGE_TOOLS
    assert set(tools) == {"appimagetool", "runtime"}
    for url, sha256 in tools.values():
        assert (
            url.startswith("https://github.com/AppImage/") and "continuous" not in url
        )
        assert len(sha256) == 64
    with pytest.raises(SystemExit, match="sha256"):
        build_installers.fetch_appimage_tools(tmp_path, fetch=lambda url: b"not it")
    assert not list(tmp_path.iterdir())  # a file that fails its check is not kept


def test_tools_already_there_and_whole_are_not_fetched_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import hashlib

    fake = {
        name: (
            f"https://github.com/AppImage/{name}",
            hashlib.sha256(name.encode()).hexdigest(),
        )
        for name in ("appimagetool", "runtime")
    }
    monkeypatch.setattr(build_installers, "APPIMAGE_TOOLS", fake)
    asked: list[str] = []

    def fetch(url: str) -> bytes:
        asked.append(url)
        return url.rsplit("/", 1)[1].encode()

    tool, runtime = build_installers.fetch_appimage_tools(tmp_path, fetch=fetch)
    assert tool.read_bytes() == b"appimagetool" and runtime.read_bytes() == b"runtime"
    assert (
        WINDOWS or tool.stat().st_mode & stat.S_IXUSR
    )  # Windows has no executable bit
    build_installers.fetch_appimage_tools(tmp_path, fetch=fetch)
    assert len(asked) == 2


# -- the real AppImage -------------------------------------------------------------------------------------


needs_appimage = pytest.mark.skipif(
    not sys.platform.startswith("linux")
    or not (
        os.environ.get("NANOAPP_APPIMAGE_FILE")
        or os.environ.get("NANOAPP_APPIMAGE_TEST") == "1"
    ),
    reason="builds or needs a whole AppImage: set NANOAPP_APPIMAGE_FILE or NANOAPP_APPIMAGE_TEST=1 (Linux)",
)


def _copy_repo(work: Path) -> Path:
    copy = work / "repo"
    ignore = shutil.ignore_patterns(
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "site",
    )
    shutil.copytree(REPO, copy, ignore=ignore)
    return copy


@pytest.fixture(scope="module")
def image(tmp_path_factory: pytest.TempPathFactory) -> Path:
    given = os.environ.get("NANOAPP_APPIMAGE_FILE")
    if given:
        return Path(given).resolve()
    work = tmp_path_factory.mktemp("appimage")
    archive = os.environ.get("NANOAPP_ZIP_FILE")
    if archive and "-linux-" in Path(archive).name:
        zipped = Path(archive)
    else:
        zipped, _ = build_zip.build(
            work / "zip", root=_copy_repo(work), uv=shutil.which("uv") or "uv"
        )
    tool, runtime = build_installers.fetch_appimage_tools(work / "tools")
    return build_installers.build_appimage(
        zipped, work / "out", appimagetool=tool, runtime=runtime
    )


def _fuse() -> bool:
    return Path("/dev/fuse").exists() and bool(
        shutil.which("fusermount3") or shutil.which("fusermount")
    )


def _env(home: Path) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "VIRTUAL_ENV",
            "UV_PROJECT_ENVIRONMENT",
            "PYTHONPATH",
            "APPDIR",
            "APPIMAGE",
            "UV",
        )
    }
    home.mkdir(parents=True, exist_ok=True)
    env.update(
        HOME=str(home),
        XDG_DATA_HOME=str(home / "data"),
        XDG_CONFIG_HOME=str(home / "config"),
        XDG_CACHE_HOME=str(home / "cache"),
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
        PYTHONUTF8="1",
    )
    if not _fuse():
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    return env


def _run(
    command: list[str], env: dict[str, str], cwd: Path
) -> subprocess.CompletedProcess[str]:
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
        timeout=900,
        stdin=subprocess.DEVNULL,
    )
    assert done.returncode == 0, (
        f"{command[1:]} ended with {done.returncode}:\n{done.stdout}\n{done.stderr}"
    )
    return done


@needs_appimage
def test_the_appimage_answers_its_version(image: Path, tmp_path: Path):
    image.chmod(image.stat().st_mode | 0o111)
    done = _run([str(image), "--version"], _env(tmp_path / "home"), tmp_path)
    assert done.stdout.startswith("NanoApp ")


def _extracted(image: Path, where: Path) -> Path:
    where.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k != "APPIMAGE_EXTRACT_AND_RUN"}
    subprocess.run(
        [str(image), "--appimage-extract"],
        cwd=where,
        env=env,
        check=True,
        capture_output=True,
    )
    return where / "squashfs-root"


def _read_only(folder: Path) -> None:
    for path in [folder, *folder.rglob("*")]:
        if not path.is_symlink():
            path.chmod(path.stat().st_mode & ~0o222)


def _writable(folder: Path) -> None:
    for path in [folder, *folder.rglob("*")]:
        if not path.is_symlink():
            path.chmod(path.stat().st_mode | 0o200)


@needs_appimage
def test_two_read_only_mount_points_each_start_a_plugin_worker(
    image: Path, tmp_path: Path
):
    """The same image, mounted twice at once (each mount a new path), runs the self-test from each."""
    image.chmod(image.stat().st_mode | 0o111)
    env = _env(tmp_path / "home")
    mounts: list[Path] = []
    keepers: list[subprocess.Popen[str]] = []
    try:
        if _fuse():
            for _ in range(2):
                keeper = subprocess.Popen(
                    [str(image), "--appimage-mount"],
                    stdout=subprocess.PIPE,
                    text=True,
                    env=env,
                )
                keepers.append(keeper)
                assert keeper.stdout is not None
                mounts.append(Path(keeper.stdout.readline().strip()))
        else:
            for name in ("first", "second place"):
                root = _extracted(image, tmp_path / name)
                _read_only(root)
                mounts.append(root)
        assert len(set(mounts)) == 2
        for mount in mounts:
            assert (mount / "install.toml").read_text(
                encoding="utf-8"
            ) == 'kind = "appimage"\n'
            done = _run([str(mount / "AppRun"), "--self-test"], env, tmp_path)
            assert "run finished:" in done.stdout, done.stdout
        # the image's own prepared environments ran the workers: none was built outside it
        assert not (tmp_path / "home" / "data" / "nanoapp" / "envs").exists()
    finally:
        for keeper in keepers:
            keeper.terminate()
            keeper.wait(timeout=30)
        for mount in mounts:
            if mount.name == "squashfs-root":
                _writable(mount)


@needs_appimage
def test_a_run_writes_nothing_into_the_image(image: Path, tmp_path: Path):
    """Extracted and left writable, a self-test changes no file of the tree: no bytecode, no stamp."""
    image.chmod(image.stat().st_mode | 0o111)
    root = _extracted(image, tmp_path / "x")

    def snapshot() -> dict[str, int]:
        return {
            p.relative_to(root).as_posix(): p.lstat().st_size for p in root.rglob("*")
        }

    before = snapshot()
    _run([str(root / "AppRun"), "--self-test"], _env(tmp_path / "home"), tmp_path)
    after = snapshot()
    assert sorted(set(after) - set(before)) == []
    assert {k for k in before if before[k] != after.get(k)} == set()
