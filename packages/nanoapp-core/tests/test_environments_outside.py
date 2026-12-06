"""Environments kept outside a plugin's folder, and where the app finds uv."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from nanoapp_core import environments
from nanoapp_core.environments import (
    ensure,
    env_path,
    find_uv,
    is_current,
    is_ready,
    keep_outside,
    python_path,
    repair_home,
    reset_outside,
)


HEX = re.compile(r"plug-[0-9a-f]{12}")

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
        f'requires-python = ">=3.11"\ndependencies = []\n{BUILD_SYSTEM}',
        encoding="utf-8",
    )
    (folder / "src" / name / "__init__.py").write_text(
        f'VERSION = "{version}"\n', encoding="utf-8"
    )
    return folder


def make_plugin(root: Path, name: str, dep: Path) -> Path:
    """A locked plugin folder depending on the local package `dep`."""
    folder = root / name
    folder.mkdir()
    thing = dep.name.split("-")[0]
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        f'requires-python = ">=3.11"\ndependencies = ["{thing}"]\n\n'
        f"[tool.uv]\npackage = false\n\n"
        f'[tool.uv.sources]\n{thing} = {{ path = "{dep.as_posix()}" }}\n',
        encoding="utf-8",
    )
    subprocess.run(
        ["uv", "lock", "--offline"], cwd=folder, check=True, capture_output=True
    )
    return folder


def build(plugin: str, folder: Path) -> Path:
    return ensure(plugin, folder, python=sys.executable, offline=True)


def version_in(python: Path) -> str:
    out = subprocess.run(
        [str(python), "-c", "import thing; print(thing.VERSION)"],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


@pytest.fixture(autouse=True)
def no_registrations():
    reset_outside()
    yield
    reset_outside()


def plugin_under(root: Path, dep_version: str = "1.0.0", name: str = "plug") -> Path:
    root.mkdir(exist_ok=True)
    return make_plugin(root, name, make_thing(root.parent, "thing", dep_version))


# --- where the environment is -----------------------------------------------------------


def test_a_plugin_outside_every_root_keeps_its_dot_venv(tmp_path: Path) -> None:
    keep_outside(tmp_path / "app", tmp_path / "envs")
    assert (
        env_path(tmp_path / "mine" / "plug")
        == (tmp_path / "mine" / "plug").resolve() / ".venv"
    )


def test_nothing_is_registered_to_begin_with(tmp_path: Path) -> None:
    folder = plugin_under(tmp_path / "app")
    assert env_path(folder) == folder.resolve() / ".venv"


def test_a_plugin_under_a_root_gets_its_environment_in_envs_named_by_its_stamp(
    tmp_path: Path,
) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    where = env_path(folder)
    assert where.parent == (tmp_path / "envs").resolve()
    assert HEX.fullmatch(where.name)
    assert env_path(folder) == where  # the same files, the same place
    (folder / "pyproject.toml").write_text(
        (folder / "pyproject.toml").read_text(encoding="utf-8") + "\n# touched\n",
        encoding="utf-8",
    )
    assert env_path(folder) != where  # other files, other environment


def test_the_interpreter_and_the_stamp_follow_the_environment(tmp_path: Path) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    where = env_path(folder)
    assert python_path(folder).parent.parent.parent == where.parent
    assert python_path(folder).is_relative_to(where)
    assert not is_current(folder) and not is_ready("plug", folder)
    where.mkdir(parents=True)
    interpreter = python_path(folder)
    interpreter.parent.mkdir(parents=True, exist_ok=True)
    interpreter.write_text("", encoding="utf-8")
    assert not is_current(folder)
    (where / environments._STAMP).write_text(
        environments._fingerprint(folder), encoding="utf-8"
    )
    assert is_current(folder) and is_ready("plug", folder)
    assert not (folder / ".venv").exists()


def test_a_later_registration_for_the_same_root_replaces_the_first(
    tmp_path: Path,
) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "one")
    keep_outside(tmp_path / "app", tmp_path / "two")
    assert env_path(folder).parent == (tmp_path / "two").resolve()
    reset_outside()
    assert env_path(folder) == folder.resolve() / ".venv"


# --- building it ------------------------------------------------------------------------


@needs_uv
def test_ensure_builds_outside_a_folder_that_cannot_be_written(tmp_path: Path) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    before = sorted(path.name for path in folder.iterdir())
    if sys.platform != "win32":
        if os.geteuid() == 0:
            pytest.skip("root can write anywhere")
        folder.chmod(0o555)
    try:
        python = build("plug", folder)
    finally:
        folder.chmod(0o755)
    assert python == python_path(folder)
    assert python.is_file() and python.is_relative_to((tmp_path / "envs").resolve())
    assert version_in(python) == "1.0.0"
    assert (
        sorted(path.name for path in folder.iterdir()) == before
    )  # nothing written there
    assert is_current(folder)


@needs_uv
def test_ensure_overrides_a_uv_project_environment_from_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(tmp_path / "elsewhere"))
    python = build("plug", folder)
    assert python.is_relative_to((tmp_path / "envs").resolve())
    assert not (tmp_path / "elsewhere").exists()


@needs_uv
def test_a_new_build_removes_the_older_ones_of_that_plugin_only(tmp_path: Path) -> None:
    folder = plugin_under(tmp_path / "app")
    other = plugin_under(tmp_path / "app", "2.0.0", "plug-two")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    envs = (tmp_path / "envs").resolve()
    first = env_path(folder)
    build("plug", folder)
    build("plug-two", other)
    assert first.is_dir()
    (folder / "pyproject.toml").write_text(
        (folder / "pyproject.toml").read_text(encoding="utf-8") + "\n# touched\n",
        encoding="utf-8",
    )
    # the lock holds: only the stamp changes
    build("plug", folder)
    second = env_path(folder)
    assert second != first and second.is_dir()
    assert not first.exists()
    assert env_path(other).is_dir()
    assert sorted(path.name for path in envs.iterdir()) == sorted(
        [second.name, env_path(other).name]
    )


@needs_uv
def test_a_failed_build_keeps_the_older_environment(tmp_path: Path) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    build("plug", folder)
    first = env_path(folder)
    (folder / "uv.lock").write_text("garbage = [", encoding="utf-8")
    with pytest.raises(environments.EnvironmentProblem):
        build("plug", folder)
    assert first.is_dir()


def test_a_plugin_whose_name_starts_with_another_keeps_its_environment(
    tmp_path: Path,
) -> None:
    envs = tmp_path / "envs"
    mine = envs / ("plug-" + "a" * 12)
    theirs = envs / ("plug-two-" + "b" * 12)
    stale = envs / ("plug-" + "c" * 12)
    for folder in (mine, theirs, stale):
        folder.mkdir(parents=True)
        (folder / "file").write_text("x", encoding="utf-8")
    environments._remove_older(mine)
    assert mine.is_dir() and theirs.is_dir() and not stale.exists()


def test_ensure_without_uv_for_a_plugin_outside_is_still_uv_missing(
    tmp_path: Path,
) -> None:
    folder = plugin_under(tmp_path / "app")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    with pytest.raises(environments.EnvironmentProblem) as error:
        ensure("plug", folder, uv=str(tmp_path / "no-uv"))
    assert error.value.cause == "uv-missing"


# --- uv ---------------------------------------------------------------------------------


def fake_uv(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    name = "uv.exe" if sys.platform == "win32" else "uv"
    path = folder / name
    path.write_text("", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_uv_beside_the_interpreter_comes_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "env" / ("Scripts" if sys.platform == "win32" else "bin")
    uv = fake_uv(bin_dir)
    monkeypatch.setattr(sys, "executable", str(bin_dir / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "env"))
    monkeypatch.setenv("UV", str(tmp_path / "from-env"))
    assert find_uv() == str(uv)


def test_uv_in_the_prefix_is_found_when_the_executable_is_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "env" / ("Scripts" if sys.platform == "win32" else "bin")
    uv = fake_uv(bin_dir)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "elsewhere" / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "env"))
    assert find_uv() == str(uv)


def test_uv_at_the_root_of_a_zip_is_found_above_the_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uv = fake_uv(tmp_path)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python" / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "python"))
    monkeypatch.setenv("UV", str(tmp_path / "from-env"))
    assert find_uv() == str(uv)


def test_uv_beside_the_interpreter_beats_one_above_the_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_uv(tmp_path)
    bin_dir = tmp_path / "env" / ("Scripts" if sys.platform == "win32" else "bin")
    uv = fake_uv(bin_dir)
    monkeypatch.setattr(sys, "executable", str(bin_dir / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "env"))
    assert find_uv() == str(uv)


def _venv(folder: Path, home: str, ending: str = "\n") -> Path:
    folder.mkdir(parents=True)
    cfg = folder / "pyvenv.cfg"
    cfg.write_text(
        f"home = {home}{ending}implementation = CPython{ending}version_info = 3.14.0{ending}",
        encoding="utf-8",
        newline="",
    )
    return cfg


def test_repair_home_rewrites_a_home_that_is_gone(tmp_path: Path) -> None:
    new = tmp_path / "python"
    new.mkdir()
    cfg = _venv(tmp_path / "env", str(tmp_path / "moved-away" / "python"))
    assert repair_home(tmp_path / "env", new) is True
    assert cfg.read_text(encoding="utf-8").splitlines() == [
        f"home = {new}",
        "implementation = CPython",
        "version_info = 3.14.0",
    ]


def test_repair_home_leaves_a_home_that_exists(tmp_path: Path) -> None:
    here = tmp_path / "here"
    here.mkdir()
    cfg = _venv(tmp_path / "env", str(here))
    before = cfg.read_text(encoding="utf-8")
    assert repair_home(tmp_path / "env", tmp_path / "python") is False
    assert cfg.read_text(encoding="utf-8") == before


def test_repair_home_keeps_the_line_endings(tmp_path: Path) -> None:
    cfg = _venv(tmp_path / "env", str(tmp_path / "gone"), ending="\r\n")
    assert repair_home(tmp_path / "env", tmp_path / "python") is True
    assert (
        cfg.read_bytes()
        == (
            f"home = {tmp_path / 'python'}\r\nimplementation = CPython\r\n"
            "version_info = 3.14.0\r\n"
        ).encode()
    )


def test_repair_home_does_nothing_without_a_home_line_or_a_file(tmp_path: Path) -> None:
    (tmp_path / "env").mkdir()
    assert repair_home(tmp_path / "env", tmp_path / "python") is False
    (tmp_path / "env" / "pyvenv.cfg").write_text(
        "version_info = 3.14\n", encoding="utf-8"
    )
    assert repair_home(tmp_path / "env", tmp_path / "python") is False
    assert (tmp_path / "env" / "pyvenv.cfg").read_text(
        encoding="utf-8"
    ) == "version_info = 3.14\n"


def test_without_one_beside_it_the_uv_variable_then_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "a" / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "b"))
    monkeypatch.setenv("UV", "/some/where/uv")
    assert find_uv() == "/some/where/uv"
    monkeypatch.setenv("UV", "")
    assert find_uv() == "uv"
    monkeypatch.delenv("UV")
    assert find_uv() == "uv"


def test_ensure_takes_uv_from_find_uv_unless_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = plugin_under(tmp_path / "app")
    monkeypatch.setattr(environments, "find_uv", lambda: str(tmp_path / "found-uv"))
    with pytest.raises(environments.EnvironmentProblem) as error:
        ensure("plug", folder)
    assert error.value.cause == "uv-missing"


# review fixes (M7) -------------------------------------------------------


def _fake_uv(tmp_path: Path) -> tuple[Path, Path]:
    """A uv that makes an environment of the shape `ensure` expects and counts its calls."""
    calls = tmp_path / "uv-calls"
    uv = tmp_path / "fake-uv"
    uv.write_text(
        "#!/bin/sh\n"
        f'echo x >> "{calls}"\n'
        'mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"\n'
        'touch "$UV_PROJECT_ENVIRONMENT/bin/python"\n',
        encoding="utf-8",
    )
    uv.chmod(0o755)
    return uv, calls


def _count(calls: Path) -> int:
    return len(calls.read_text(encoding="utf-8").split()) if calls.exists() else 0


@pytest.mark.skipif(sys.platform == "win32", reason="the fake uv is a shell script")
def test_an_older_environment_that_could_not_be_deleted_is_not_current_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "app" / "plug"
    folder.mkdir(parents=True)
    (folder / "uv.lock").write_text("lock\n", encoding="utf-8")
    original = '[project]\nname = "plug"\n'
    (folder / "pyproject.toml").write_text(original, encoding="utf-8")
    keep_outside(tmp_path / "app", tmp_path / "envs")
    uv, calls = _fake_uv(tmp_path)
    first = ensure("plug", folder, uv=str(uv))
    assert _count(calls) == 1 and is_current(folder)
    (folder / "pyproject.toml").write_text(original + "# two\n", encoding="utf-8")
    monkeypatch.setattr(environments.shutil, "rmtree", lambda *a, **k: None)
    ensure("plug", folder, uv=str(uv))  # the delete of the first one fails (silently)
    assert _count(calls) == 2
    assert first.parent.parent.is_dir()
    (folder / "pyproject.toml").write_text(original, encoding="utf-8")
    assert not is_current(folder)  # the old environment's stamp went first
    ensure("plug", folder, uv=str(uv))
    assert _count(calls) == 3
    assert is_current(folder)


def test_a_stamp_that_cannot_be_removed_does_not_stop_the_clean_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = tmp_path / "plug-aaaaaaaaaaaa"
    old = tmp_path / "plug-bbbbbbbbbbbb"
    for folder in (mine, old):
        folder.mkdir()
        (folder / "nanoapp-stamp").write_text("x", encoding="utf-8")
    real = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if self.name == "nanoapp-stamp":
            raise PermissionError("locked")
        real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    environments._remove_older(mine)
    assert mine.is_dir() and not old.exists()


def test_repair_home_goes_through_a_temp_file_and_a_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    new = tmp_path / "python"
    new.mkdir()
    cfg = _venv(tmp_path / "env", str(tmp_path / "gone"))
    seen: list[tuple[str, str]] = []
    real = os.replace

    def spy(src, dst):
        seen.append((Path(src).name, Path(dst).name))
        assert f"home = {new}" in Path(src).read_text(encoding="utf-8")
        real(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    assert repair_home(tmp_path / "env", new) is True
    assert [dst for _, dst in seen] == ["pyvenv.cfg"] and seen[0][0] != "pyvenv.cfg"
    assert f"home = {new}" in cfg.read_text(encoding="utf-8")
    assert sorted(p.name for p in cfg.parent.iterdir()) == ["pyvenv.cfg"]


def test_repair_home_says_false_when_the_file_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    new = tmp_path / "python"
    new.mkdir()
    cfg = _venv(tmp_path / "env", str(tmp_path / "gone"))
    before = cfg.read_text(encoding="utf-8")

    def refuse(src, dst):
        raise PermissionError("read-only")

    monkeypatch.setattr(os, "replace", refuse)
    assert repair_home(tmp_path / "env", new) is False
    assert cfg.read_text(encoding="utf-8") == before
    assert sorted(p.name for p in cfg.parent.iterdir()) == ["pyvenv.cfg"]


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a folder that refuses writes",
)
def test_repair_home_says_false_in_a_read_only_folder(tmp_path: Path) -> None:
    new = tmp_path / "python"
    new.mkdir()
    cfg = _venv(tmp_path / "env", str(tmp_path / "gone"))
    cfg.parent.chmod(0o555)
    try:
        assert repair_home(tmp_path / "env", new) is False
    finally:
        cfg.parent.chmod(0o755)
