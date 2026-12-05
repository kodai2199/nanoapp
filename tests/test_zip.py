"""The self-contained zip (M7 step 8a, R12): the Qt trim, the relocation, and the zip itself.

The first tests are quick and always run. The ones on the real zip take minutes (a Python, the wheels, Qt and
the plugin environments are fetched and built), so they run only where asked: `NANOAPP_ZIP_TEST=1`. They
build the zip of this system from a copy of the repository, unzip it, MOVE the folder, cut the network and
start the app from there. `NANOAPP_ZIP_KEEP=<folder>` leaves the unzipped, moved folder in `<folder>/app-zip`
for CI's next steps (the screen walk run against the zip's own environment). `NANOAPP_ZIP_FILE=<zip>` uses a
zip built already (CI builds it once and uploads it) instead of building one.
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

REPO = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
SHIPPED = ["iv-curve", "sim-lock-in", "sim-source-meter", "transfer-curve"]
needs_zip = pytest.mark.skipif(
    os.environ.get("NANOAPP_ZIP_TEST") != "1",
    reason="builds the whole zip (minutes): set NANOAPP_ZIP_TEST=1",
)


def _load():
    spec = importlib.util.spec_from_file_location(
        "build_zip", REPO / "scripts" / "build_zip.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_zip"] = module
    spec.loader.exec_module(module)
    return module


build_zip = _load()


# -- the trim ---------------------------------------------------------------------------------------


def _touch(path: Path, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def _fake_pyside(root: Path) -> Path:
    pyside = root / "PySide6"
    for name in (
        "QtCore.abi3.so",
        "QtCore.pyi",
        "QtQuick.abi3.so",
        "QtQuickControls2.abi3.so",
        "QtSvg.abi3.so",
        "QtWidgets.abi3.so",
        "QtPdf.abi3.so",
        "QtPdf.pyi",
        "Qt3DCore.abi3.so",
        "QtWebEngineCore.abi3.so",
        "QtMultimedia.pyi",
        "Qt/lib/libQt6Core.so.6",
        "Qt/lib/libQt6Quick.so.6",
        "Qt/lib/libQt6QuickShapes.so.6",
        "Qt/lib/libQt6Quick3DRuntimeRender.so.6",
        "Qt/lib/libQt6Pdf.so.6.11.1",
        "Qt/lib/libQt6PdfQuick.so.6",
        "Qt/lib/libQt6Graphs.so.6",
        "Qt/lib/libQt6Designer.so.6",
        "Qt/lib/libQt6Positioning.so.6",
        "Qt/lib/libQt6QuickDialogs2.so.6",
        "Qt/lib/Qt6Pdf.framework/Qt6Pdf",
        "Qt/libexec/designer",
        "Qt/libexec/lupdate",
        "Qt/libexec/rcc",
        "Qt/plugins/platforms/libqxcb.so",
        "Qt/plugins/multimedia/libffmpeg.so",
        "Qt/plugins/position/libqtposition.so",
        "Qt/plugins/imageformats/libqsvg.so",
        "Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so",
        "Qt/qml/QtQuick/Controls/Basic/Button.qml",
        "Qt/qml/QtQuick/Shapes/qmldir",
        "Qt/qml/QtQuick/VirtualKeyboard/qmldir",
        "Qt/qml/QtQuick/Pdf/qmldir",
        "Qt/qml/QtQml/StateMachine/qmldir",
        "Qt/qml/QtQml/Models/qmldir",
        "Qt/qml/Qt3D/Core/qmldir",
        "Qt/qml/QtQuick3D/qmldir",
        "Qt/qml/QtMultimedia/qmldir",
        "Qt/qml/QtGraphs/qmldir",
        "Qt/modules/Pdf.json",
        "Qt/modules/Core.json",
        "Qt/metatypes/qt6pdf_metatypes.json",
        "Qt/metatypes/qt6core_metatypes.json",
        "Qt/translations/qtbase_en.qm",
        "Qt/translations/qtbase_it.qm",
        "Qt/translations/qtbase_de.qm",
        "Qt/translations/qt_fr.qm",
        "Qt/translations/qtdeclarative_pt_BR.qm",
        "Qt/translations/qt_help_ru.qm",
    ):
        _touch(pyside / name)
    return pyside


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_the_trim_removes_the_denied_parts_and_keeps_the_rest(tmp_path: Path):
    pyside = _fake_pyside(tmp_path)
    removed = build_zip.trim_qt(pyside)
    left = _tree(pyside)
    assert removed
    for gone in (
        "QtPdf.abi3.so",
        "QtPdf.pyi",
        "Qt3DCore.abi3.so",
        "QtWebEngineCore.abi3.so",
        "QtMultimedia.pyi",
        "Qt/lib/libQt6Quick3DRuntimeRender.so.6",
        "Qt/lib/libQt6Pdf.so.6.11.1",
        "Qt/lib/libQt6PdfQuick.so.6",
        "Qt/lib/libQt6Graphs.so.6",
        "Qt/lib/libQt6Designer.so.6",
        "Qt/lib/libQt6Positioning.so.6",
        "Qt/lib/Qt6Pdf.framework/Qt6Pdf",
        "Qt/libexec/designer",
        "Qt/libexec/lupdate",
        "Qt/plugins/multimedia/libffmpeg.so",
        "Qt/plugins/position/libqtposition.so",
        "Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so",
        "Qt/qml/QtQuick/VirtualKeyboard/qmldir",
        "Qt/qml/QtQuick/Pdf/qmldir",
        "Qt/qml/QtQml/StateMachine/qmldir",
        "Qt/qml/Qt3D/Core/qmldir",
        "Qt/qml/QtQuick3D/qmldir",
        "Qt/qml/QtMultimedia/qmldir",
        "Qt/qml/QtGraphs/qmldir",
        "Qt/modules/Pdf.json",
        "Qt/metatypes/qt6pdf_metatypes.json",
        "Qt/translations/qtbase_de.qm",
        "Qt/translations/qt_fr.qm",
        "Qt/translations/qtdeclarative_pt_BR.qm",
        "Qt/translations/qt_help_ru.qm",
    ):
        assert gone not in left, gone
    for kept in (
        "QtCore.abi3.so",
        "QtCore.pyi",
        "QtQuick.abi3.so",
        "QtQuickControls2.abi3.so",
        "QtSvg.abi3.so",
        "QtWidgets.abi3.so",
        "Qt/lib/libQt6Core.so.6",
        "Qt/lib/libQt6Quick.so.6",
        "Qt/lib/libQt6QuickShapes.so.6",
        "Qt/lib/libQt6QuickDialogs2.so.6",
        "Qt/libexec/rcc",
        "Qt/plugins/platforms/libqxcb.so",
        "Qt/plugins/imageformats/libqsvg.so",
        "Qt/qml/QtQuick/Controls/Basic/Button.qml",
        "Qt/qml/QtQuick/Shapes/qmldir",
        "Qt/qml/QtQml/Models/qmldir",
        "Qt/modules/Core.json",
        "Qt/metatypes/qt6core_metatypes.json",
        "Qt/translations/qtbase_en.qm",
        "Qt/translations/qtbase_it.qm",
    ):
        assert kept in left, kept


def test_the_trim_never_touches_what_the_app_imports():
    modules = build_zip.imported_qt_modules(REPO)
    assert {"Quick", "Core", "Gui", "QuickControls2", "Svg"} <= modules
    build_zip.check_imports(modules)
    assert not any(build_zip.denied(m) for m in modules)


def test_the_script_stops_when_the_app_imports_a_trimmed_module():
    with pytest.raises(SystemExit, match="Pdf"):
        build_zip.check_imports({"Quick", "Pdf"})


# -- the relocation -----------------------------------------------------------------------------------


@pytest.mark.skipif(WINDOWS, reason="symlinks and `home` as on Linux and macOS")
def test_relocate_makes_a_venv_survive_a_move(tmp_path: Path):
    root = tmp_path / "zip"
    python = root / "python" / "bin"
    python.mkdir(parents=True)
    (python / "python3").write_text("#!/bin/sh\n")
    for venv in (root / "app", root / "envs" / "p-0123456789ab"):
        (venv / "bin").mkdir(parents=True)
        (venv / "bin" / "python").symlink_to(python / "python3")
        (venv / "pyvenv.cfg").write_text(f"home = {python}\nrelocatable = true\n")
        site = venv / "lib" / "python3.14" / "site-packages"
        site.mkdir(parents=True)
        (site / "_sdk.pth").write_text(
            f"{root / 'app' / 'sdk' / 'src'}\nimport os\n/elsewhere\n"
        )
    build_zip.relocate(root)
    moved = tmp_path / "moved"
    root.rename(moved)
    for venv in (moved / "app", moved / "envs" / "p-0123456789ab"):
        assert (venv / "bin" / "python").resolve() == (
            moved / "python" / "bin" / "python3"
        ).resolve()
        assert "home" not in (venv / "pyvenv.cfg").read_text()
        assert "relocatable = true" in (venv / "pyvenv.cfg").read_text()
        (pth,) = venv.glob("**/*.pth")
        lines = pth.read_text().splitlines()
        assert (pth.parent / lines[0]).resolve() == (
            moved / "app" / "sdk" / "src"
        ).resolve()
        assert lines[1:] == ["import os", "/elsewhere"]


def test_stale_paths_finds_a_file_that_names_the_build_folder(tmp_path: Path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "pyvenv.cfg").write_text("x\n")
    _touch(tmp_path / "app" / "bin" / "tool").write_text(
        f"#!{tmp_path}/app/bin/python\n"
    )
    (tmp_path / "app" / "direct_url.json").write_text(str(tmp_path))
    assert [p.name for p in build_zip.stale_paths(tmp_path)] == ["tool"]


# -- the zip file ---------------------------------------------------------------------------------------


@pytest.mark.skipif(WINDOWS, reason="symlinks")
def test_a_zip_keeps_links_and_the_executable_bit(tmp_path: Path):
    stage = tmp_path / "stage"
    (stage / "bin").mkdir(parents=True)
    run = _touch(stage / "bin" / "run")
    run.chmod(0o755)
    (stage / "bin" / "alias").symlink_to("run")
    (stage / "empty").mkdir()
    _touch(stage / "data.txt")
    build_zip.make_zip(stage, tmp_path / "a.zip")
    build_zip.extract(tmp_path / "a.zip", tmp_path / "out")
    out = tmp_path / "out"
    assert (out / "bin" / "alias").is_symlink() and os.readlink(
        out / "bin" / "alias"
    ) == "run"
    assert (out / "bin" / "run").stat().st_mode & stat.S_IXUSR
    assert not (out / "data.txt").stat().st_mode & stat.S_IXUSR
    assert (out / "empty").is_dir()


def test_the_name_says_the_version_the_system_and_the_architecture():
    name = build_zip.zip_name("0.7.0")
    assert name.startswith("NanoApp-0.7.0-") and name.endswith(".zip")
    assert name.split("-")[2] in ("windows", "macos", "linux")


# -- the real zip -----------------------------------------------------------------------------------------


def _offline(
    command: list[str], env: dict[str, str]
) -> tuple[list[str], dict[str, str]]:
    """The command with the network cut: no network namespace where `unshare` makes one, else every
    way out (uv's offline mode, proxies to a closed port) shut."""
    if sys.platform.startswith("linux") and shutil.which("unshare"):
        probe = subprocess.run(
            ["unshare", "-rn", "true"], capture_output=True, check=False
        )
        if probe.returncode == 0:
            return ["unshare", "-rn", *command], env
    dead = "http://127.0.0.1:9"
    env = {
        **env,
        "UV_OFFLINE": "1",
        "HTTP_PROXY": dead,
        "HTTPS_PROXY": dead,
        "ALL_PROXY": dead,
        "http_proxy": dead,
        "https_proxy": dead,
        "all_proxy": dead,
        "NO_PROXY": "",
        "no_proxy": "",
    }
    return command, env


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
def zipped(tmp_path_factory: pytest.TempPathFactory):
    """The zip built from a copy of the repository; (zip file, sizes)."""
    given = os.environ.get("NANOAPP_ZIP_FILE")
    if given:
        return Path(given), None
    work = tmp_path_factory.mktemp("zip")
    target, sizes = build_zip.build(
        work / "out", root=_copy_repo(work), uv=shutil.which("uv") or "uv"
    )
    return target, sizes


@pytest.fixture(scope="module")
def moved(zipped, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The zip unzipped, then moved into a folder with a space in its name."""
    target, _ = zipped
    work = tmp_path_factory.mktemp("unzip")
    build_zip.extract(target, work / "unzipped")
    elsewhere = work / "somewhere else"
    elsewhere.mkdir()
    folder = elsewhere / "NanoApp moved"
    shutil.move(str(work / "unzipped"), folder)
    keep = os.environ.get("NANOAPP_ZIP_KEEP")
    if keep:
        shutil.copytree(
            folder, Path(keep) / "app-zip", symlinks=True, dirs_exist_ok=True
        )
    return folder


def _env() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH")
    }
    env.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", PYTHONUTF8="1")
    return env


def _launcher(folder: Path) -> Path:
    name = (
        "NanoApp.exe"
        if WINDOWS
        else ("NanoApp.command" if sys.platform == "darwin" else "nanoapp")
    )
    return folder / name


def _app_python(folder: Path) -> Path:
    return build_zip.venv_python(folder / "app")


def _snapshot(folder: Path) -> dict[str, int]:
    return {
        p.relative_to(folder).as_posix(): p.lstat().st_size
        for p in folder.rglob("*")
        if p.is_file() or p.is_symlink()
    }


_PROBE = """
import json, sys
from pathlib import Path
from nanoapp._shipped import envs_folder, shipped_plugins, zip_root
from nanoapp_core.environments import is_current, keep_outside, python_path
shipped = shipped_plugins()
keep_outside(shipped, envs_folder())
plugins = sorted(p for p in shipped.iterdir() if (p / "pyproject.toml").is_file())
print(json.dumps({
    "shipped": str(shipped),
    "envs": str(envs_folder()),
    "root": str(zip_root()),
    "plugins": {p.name: [is_current(p), str(python_path(p))] for p in plugins},
}))
"""

_RUN = """
import sys
from nanoapp._shipped import envs_folder, shipped_plugins
from nanoapp_core.cli import main
from nanoapp_core.environments import keep_outside
shipped = shipped_plugins()
keep_outside(shipped, envs_folder())
sys.exit(main(["run", "transfer-curve", "--plugins", str(shipped), "--bench", sys.argv[1], "--set", "step=5"]))
"""


@needs_zip
def test_the_zip_has_its_parts_and_says_it_is_a_zip(zipped, moved: Path):
    target, sizes = zipped
    assert target.name.startswith("NanoApp-") and target.suffix == ".zip"
    assert (moved / "install.toml").read_text(
        encoding="utf-8"
    ).strip() == 'kind = "zip"'
    assert (moved / ("uv.exe" if WINDOWS else "uv")).is_file()
    assert (moved / "python").is_dir() and _app_python(moved).exists()
    assert _launcher(moved).is_file()
    if sizes is not None:  # built here, not given
        assert sizes["after"] < sizes["before"]
        print(
            f"sizes: unzipped {build_zip.megabytes(sizes['before'])} -> {build_zip.megabytes(sizes['after'])} "
            f"trimmed, final {build_zip.megabytes(sizes['unzipped'])}, zip {build_zip.megabytes(sizes['zipped'])}"
        )


@needs_zip
def test_the_trim_took_the_denied_modules_out_of_the_zip(moved: Path):
    (pyside,) = list((moved / "app").glob("**/site-packages/PySide6"))
    names = [p.name for p in pyside.rglob("*")]
    for denied in (
        "QtPdf",
        "Qt3D",
        "QtWebEngine",
        "QtMultimedia",
        "QtDesigner",
        "QtCharts",
    ):
        assert not [
            n for n in names if n.startswith(denied) or f"Qt6{denied[2:]}" in n
        ], denied
    assert (pyside / "QtQuick.abi3.so").exists() or list(pyside.glob("QtQuick.*"))


@needs_zip
def test_it_starts_offline_after_a_move_and_writes_nothing_into_its_folder(
    moved: Path, tmp_path: Path
):
    before = _snapshot(moved)
    text = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (moved / "app").glob("**/site-packages/nanoapp/app.py")
    )
    flag = "--self-test" if "--self-test" in text else "--check"
    command, env = _offline([str(_launcher(moved)), flag], _env())
    done = subprocess.run(
        command, env=env, capture_output=True, text=True, timeout=300, check=False
    )
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-1500:]
    assert _snapshot(moved) == before


@needs_zip
def test_the_shipped_plugins_use_the_prepared_environments(moved: Path, tmp_path: Path):
    import json

    before = _snapshot(moved)
    command, env = _offline([str(_app_python(moved)), "-c", _PROBE], _env())
    done = subprocess.run(
        command, env=env, capture_output=True, text=True, timeout=300, check=False
    )
    assert done.returncode == 0, done.stderr[-1500:]
    info = json.loads(done.stdout.strip().splitlines()[-1])
    root = moved.resolve()
    assert Path(info["root"]).resolve() == root
    assert Path(info["envs"]).resolve() == root / "envs"
    assert Path(info["shipped"]).resolve().is_relative_to(root / "app")
    assert sorted(info["plugins"]) == SHIPPED
    for name, (current, interpreter) in info["plugins"].items():
        assert current, name
        assert Path(os.path.abspath(interpreter)).is_relative_to(moved / "envs"), name
        # the environment still imports after the move, from inside the moved folder
        probe = [
            interpreter,
            "-c",
            "import nanoapp_sdk, sys; print(nanoapp_sdk.__file__); print(sys.prefix)",
        ]
        command, env2 = _offline(probe, _env())
        ran = subprocess.run(
            command, env=env2, capture_output=True, text=True, timeout=120, check=False
        )
        assert ran.returncode == 0, ran.stderr[-1500:]
        for line in ran.stdout.split("\n")[:2]:
            assert Path(line).resolve().is_relative_to(root), line
    assert (
        _snapshot(moved) == before
    )  # nothing new built under envs/, nothing written anywhere in it


@needs_zip
def test_a_transfer_curve_runs_on_the_simulated_source_meter_from_the_moved_zip(
    moved: Path, tmp_path: Path
):
    before = _snapshot(moved)
    command, env = _offline(
        [str(_app_python(moved)), "-c", _RUN, str(REPO / "bench.example.toml")], _env()
    )
    done = subprocess.run(
        command, env=env, capture_output=True, text=True, timeout=300, check=False
    )
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-1500:]
    assert "done: 9 points" in done.stderr
    assert _snapshot(moved) == before
    data = Path(env.get("XDG_DATA_HOME", "")) / "nanoapp" / "envs"
    assert not data.exists()


@needs_zip
def test_a_zip_makes_no_shortcuts(moved: Path):
    command, env = _offline([str(_launcher(moved)), "--shortcuts"], _env())
    done = subprocess.run(
        command, env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode != 0
    assert "zip" in done.stderr + done.stdout
