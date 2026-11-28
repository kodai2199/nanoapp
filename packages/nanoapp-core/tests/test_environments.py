"""One uv environment per plugin folder: build it, locate it, say why it failed."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from nanoapp_core.environments import (
    EnvironmentProblem,
    ensure,
    is_current,
    python_path,
)

needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")

BUILD_SYSTEM = """
[build-system]
requires = ["uv_build>=0.9,<0.14"]
build-backend = "uv_build"
"""


def make_thing(root: Path, name: str, version: str) -> Path:
    """A tiny pure-Python package `<name>` whose VERSION constant is `version`."""
    folder = root / f"{name}-{version}"
    (folder / "src" / name).mkdir(parents=True)
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{version}"\n'
        f'requires-python = ">=3.11"\ndependencies = []\n{BUILD_SYSTEM}'
    )
    (folder / "src" / name / "__init__.py").write_text(f'VERSION = "{version}"\n')
    return folder


def make_plugin(root: Path, name: str, dep: Path, *, lock: bool = True) -> Path:
    """A plugin folder depending on the local package `dep`, locked unless told not to."""
    folder = root / name
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        f'requires-python = ">=3.11"\ndependencies = ["{dep.name.split("-")[0]}"]\n\n'
        f"[tool.uv]\npackage = false\n\n"
        f'[tool.uv.sources]\n{dep.name.split("-")[0]} = {{ path = "{dep.as_posix()}" }}\n'
    )
    if lock:
        subprocess.run(
            ["uv", "lock", "--offline"], cwd=folder, check=True, capture_output=True
        )
    return folder


def build(plugin: str, folder: Path, **kwargs) -> Path:
    return ensure(plugin, folder, python=sys.executable, offline=True, **kwargs)


def version_in(python: Path) -> str:
    out = subprocess.run(
        [str(python), "-c", "import thing; print(thing.VERSION)"],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


@needs_uv
def test_each_plugin_gets_its_own_environment(tmp_path):
    one = make_plugin(tmp_path, "plug-one", make_thing(tmp_path, "thing", "1.0.0"))
    two = make_plugin(tmp_path, "plug-two", make_thing(tmp_path, "thing", "2.0.0"))
    py_one = build("plug-one", one)
    py_two = build("plug-two", two)
    assert py_one == python_path(one)
    assert py_two == python_path(two)
    assert py_one.is_file() and py_two.is_file()
    assert version_in(py_one) == "1.0.0"
    assert version_in(py_two) == "2.0.0"


@needs_uv
def test_second_ensure_does_not_start_uv(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    assert not is_current(folder)
    first = build("plug", folder)
    assert is_current(folder)
    again = ensure("plug", folder, uv="/nonexistent/uv")
    assert again == first


@needs_uv
def test_changing_a_file_makes_the_environment_stale(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    build("plug", folder)
    assert is_current(folder)
    pyproject = folder / "pyproject.toml"
    pyproject.write_text(pyproject.read_text() + "\n# touched\n")
    assert not is_current(folder)
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv")
    assert caught.value.cause == "uv-missing"


@needs_uv
def test_changing_the_lock_makes_the_environment_stale(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    build("plug", folder)
    lock = folder / "uv.lock"
    lock.write_text(lock.read_text() + "\n# touched\n")
    assert not is_current(folder)


def test_is_current_is_false_without_an_environment(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    (tmp_path / "uv.lock").write_text("")
    assert not is_current(tmp_path)


def test_uv_missing(tmp_path):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n")
    (folder / "uv.lock").write_text("")
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv")
    assert caught.value.cause == "uv-missing"
    assert caught.value.plugin == "plug"
    message = str(caught.value)
    assert "plug" in message
    assert "uv was not found" in message
    assert "NanoApp needs" in message


def test_lock_missing_is_checked_before_uv_starts(tmp_path):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n")
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv")
    assert caught.value.cause == "lock-missing"
    assert "plug" in str(caught.value)
    assert "uv lock" in str(caught.value)


@needs_uv
def test_lock_outdated(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    other = make_thing(tmp_path, "other", "1.0.0")
    pyproject = folder / "pyproject.toml"
    text = pyproject.read_text()
    text = text.replace('dependencies = ["thing"]', 'dependencies = ["thing", "other"]')
    text += f'other = {{ path = "{other.as_posix()}" }}\n'
    pyproject.write_text(text)
    with pytest.raises(EnvironmentProblem) as caught:
        build("plug", folder)
    assert caught.value.cause == "lock-outdated"
    assert caught.value.plugin == "plug"
    assert "plug" in str(caught.value)
    assert "uv lock" in str(caught.value)
    assert not python_path(folder).exists() or not is_current(folder)


@needs_uv
def test_build_failed_carries_the_tail_of_uv_output(tmp_path):
    dep = make_thing(tmp_path, "thing", "1.0.0")
    folder = make_plugin(tmp_path, "plug", dep)
    shutil.rmtree(dep)
    with pytest.raises(EnvironmentProblem) as caught:
        build("plug", folder)
    assert caught.value.cause == "build-failed"
    message = str(caught.value)
    assert "plug" in message
    assert "error:" in message  # uv's own words
    assert "thing-1.0.0" in message
    assert not is_current(folder)


@needs_uv
def test_timeout_is_a_build_failure(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    with pytest.raises(EnvironmentProblem) as caught:
        build("plug", folder, timeout=0.0001)
    assert caught.value.cause == "build-failed"
    assert "plug" in str(caught.value)


def test_python_path_on_posix(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert python_path(tmp_path) == tmp_path / ".venv" / "bin" / "python"


def test_python_path_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert python_path(tmp_path) == tmp_path / ".venv" / "Scripts" / "python.exe"


def test_python_path_is_absolute_for_a_relative_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = python_path(Path("plug"))
    assert path.is_absolute()
    assert path.parent.parent.parent == (tmp_path / "plug").resolve()
