"""The built wheel carries what an installed app needs: the shipped plugins, the licence and the entries (M7 S1).

The wheel is built from a copy of the repository in `tmp_path`, so the checkout gets no staged files. One
build for the whole file, and the file runs once on one worker, not in every shard.
"""

import importlib.util
import shutil
import subprocess
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

import pytest

pytestmark = pytest.mark.xdist_group("packaging")

REPO = Path(__file__).resolve().parent.parent.parent
SHIPPED = [
    "fet-analyses",
    "fet-sweeps",
    "hp34401a",
    "keithley",
    "lock-in",
    "pulses",
    "sim-cryostat",
    "sim-lock-in",
    "sim-source-meter",
    "sr830",
]
# What a plugin needs next to its sources to run, and what must stay behind.
NEEDED = ["pyproject.toml", "uv.lock", "LICENSE"]
LEFT_OUT = (".venv", "__pycache__", ".pytest_cache", "tests")


def _script():
    spec = importlib.util.spec_from_file_location(
        "ship_plugins", REPO / "scripts" / "ship_plugins.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> zipfile.ZipFile:
    work = tmp_path_factory.mktemp("packaging")
    copy = work / "repo"
    copy.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(REPO / name, copy / name)
    ignore = shutil.ignore_patterns("__pycache__", "guide", "plugins", "packages")
    shutil.copytree(REPO / "src", copy / "src", ignore=ignore)
    _script().stage(copy / "src" / "nanoapp" / "plugins", REPO / "plugins")
    out = work / "dist"
    done = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(out)],
        cwd=copy,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    (path,) = out.glob("nanoapp-*.whl")
    with zipfile.ZipFile(path) as archive:
        yield archive


def _plugin_files(wheel: zipfile.ZipFile, name: str) -> list[str]:
    prefix = f"nanoapp/plugins/{name}/"
    return [
        n[len(prefix) :]
        for n in wheel.namelist()
        if n.startswith(prefix) and not n.endswith("/")
    ]


def _metadata(wheel: zipfile.ZipFile):
    (name,) = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
    return Parser().parsestr(wheel.read(name).decode("utf-8"))


@pytest.mark.parametrize("name", SHIPPED)
def test_the_wheel_holds_each_shipped_plugin_ready_to_run(
    wheel: zipfile.ZipFile, name: str
):
    files = _plugin_files(wheel, name)
    for needed in NEEDED:
        assert needed in files
    assert any(f.endswith(".py") and not f.startswith("test_") for f in files)
    manifest = tomllib.loads(
        wheel.read(f"nanoapp/plugins/{name}/pyproject.toml").decode("utf-8")
    )
    assert manifest["tool"]["nanoapp"]["entries"]


def test_the_wheel_holds_no_environment_cache_or_test_of_a_plugin(
    wheel: zipfile.ZipFile,
):
    for name in wheel.namelist():
        if name.startswith("nanoapp/plugins/"):
            parts = name.split("/")
            assert not set(parts) & set(LEFT_OUT), name
            assert not parts[-1].startswith("test_"), name
            assert not parts[-1].endswith(".pyc"), name


def test_the_wheel_holds_only_the_shipped_plugins(wheel: zipfile.ZipFile):
    folders = {
        n.split("/")[2]
        for n in wheel.namelist()
        if n.startswith("nanoapp/plugins/") and n.count("/") > 2
    }
    assert folders == set(SHIPPED)


def test_the_wheel_carries_the_plugin_index_the_app_falls_back_to(
    wheel: zipfile.ZipFile,
):
    # bytes: a Windows checkout has CRLF lines, and the wheel carries the file as checked out
    shipped = wheel.read("nanoapp/plugins-index.toml")
    assert shipped == (REPO / "plugins-index.toml").read_bytes()


def test_the_licence_is_in_the_dist_info_and_the_metadata(wheel: zipfile.ZipFile):
    licences = [
        n for n in wheel.namelist() if n.endswith(".dist-info/licenses/LICENSE")
    ]
    assert len(licences) == 1
    assert wheel.read(licences[0]) == (REPO / "LICENSE").read_bytes()
    metadata = _metadata(wheel)
    assert metadata["License-Expression"] == "GPL-3.0-or-later"
    assert metadata["License-File"] == "LICENSE"


def test_the_metadata_asks_for_the_essentials_of_pyside6_only(
    wheel: zipfile.ZipFile,
):
    requires = [
        r.split(";")[0].split(">")[0].strip()
        for r in _metadata(wheel).get_all("Requires-Dist")
    ]
    assert "pyside6-essentials" in requires
    assert "pyside6-addons" not in requires  # Qt Graphs went (plan D3)
    assert "pyside6" not in requires


def test_the_wheel_has_the_console_and_the_gui_entry(wheel: zipfile.ZipFile):
    (name,) = [n for n in wheel.namelist() if n.endswith(".dist-info/entry_points.txt")]
    text = wheel.read(name).decode("utf-8")
    assert "[console_scripts]" in text
    assert "nanoapp = nanoapp.app:main" in text
    assert "[gui_scripts]" in text
    assert "nanoapp-gui = nanoapp.app:main" in text


def test_the_wheel_holds_the_sdk_where_the_plugins_lock_files_point(
    wheel: zipfile.ZipFile,
):
    names = set(wheel.namelist())
    # Each plugin's lock file takes the SDK from `../../packages/nanoapp-sdk`.
    for name in SHIPPED:
        assert "../../packages/nanoapp-sdk" in wheel.read(
            f"nanoapp/plugins/{name}/uv.lock"
        ).decode("utf-8")
    sdk = "nanoapp/packages/nanoapp-sdk/"
    for needed in ("pyproject.toml", "LICENSE", "src/nanoapp_sdk/__init__.py"):
        assert sdk + needed in names
    for name in names:
        if name.startswith(sdk):
            parts = name.split("/")
            assert not set(parts) & set(LEFT_OUT), name
            assert not parts[-1].endswith(".pyc"), name
