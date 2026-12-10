"""One uv environment per plugin folder: build it, locate it, say why it failed."""

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import environments
from nanoapp_core.environments import (
    EnvironmentProblem,
    ensure,
    is_current,
    is_ready,
    python_path,
)

WAIT = 10.0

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


def make_plugin(root: Path, name: str, dep: Path, *, lock: bool = True) -> Path:
    """A plugin folder depending on the local package `dep`, locked unless told not to."""
    folder = root / name
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        f'requires-python = ">=3.11"\ndependencies = ["{dep.name.split("-")[0]}"]\n\n'
        f"[tool.uv]\npackage = false\n\n"
        f'[tool.uv.sources]\n{dep.name.split("-")[0]} = {{ path = "{dep.as_posix()}" }}\n',
        encoding="utf-8",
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
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8") + "\n# touched\n", encoding="utf-8"
    )
    assert not is_current(folder)
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv")
    assert caught.value.cause == "uv-missing"


@needs_uv
def test_changing_the_lock_makes_the_environment_stale(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    build("plug", folder)
    lock = folder / "uv.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8") + "\n# touched\n", encoding="utf-8"
    )
    assert not is_current(folder)


def test_is_current_is_false_without_an_environment(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text("", encoding="utf-8")
    assert not is_current(tmp_path)


def test_uv_missing(tmp_path):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (folder / "uv.lock").write_text("", encoding="utf-8")
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv")
    assert caught.value.cause == "uv-missing"
    assert caught.value.plugin == "plug"
    message = str(caught.value)
    assert "plug" in message
    assert "uv was not found" in message
    assert "NanoApp needs" in message
    assert "Install uv" in message  # and what to do about it


def test_lock_missing_is_checked_before_uv_starts(tmp_path):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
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
    text = pyproject.read_text(encoding="utf-8")
    text = text.replace('dependencies = ["thing"]', 'dependencies = ["thing", "other"]')
    text += f'other = {{ path = "{other.as_posix()}" }}\n'
    pyproject.write_text(text, encoding="utf-8")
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


def test_is_ready_is_false_without_an_environment(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text("", encoding="utf-8")
    assert not is_ready("plug", tmp_path)


@needs_uv
def test_is_ready_is_true_exactly_when_ensure_has_nothing_to_do(tmp_path):
    folder = make_plugin(tmp_path, "plug", make_thing(tmp_path, "thing", "1.0.0"))
    assert not is_ready("plug", folder)
    build("plug", folder)
    assert is_ready("plug", folder)
    # With a ready environment ensure builds nothing, so a missing uv does not matter.
    assert ensure("plug", folder, uv="/nonexistent/uv") == python_path(folder)
    lock = folder / "uv.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8") + "\n# touched\n", encoding="utf-8"
    )
    assert not is_ready("plug", folder)


# stopping a build, and sharing one


FAKE_UV = """#!/bin/sh
echo $$ > "$0.pid"
exec sleep 60
"""

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs a shell script")


def lone_plugin(tmp_path):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (folder / "uv.lock").write_text("", encoding="utf-8")
    return folder


@posix_only
def test_stop_ends_a_running_uv_and_raises_cancelled(tmp_path):
    uv = tmp_path / "fake-uv"
    uv.write_text(FAKE_UV, encoding="utf-8")
    uv.chmod(0o755)
    folder = lone_plugin(tmp_path)
    stop = threading.Event()
    pid_file = Path(f"{uv}.pid")

    def stop_once_started():
        while not pid_file.exists():
            time.sleep(0.01)
        stop.set()

    threading.Thread(target=stop_once_started, daemon=True).start()
    started = time.monotonic()
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv=str(uv), stop=stop)
    assert time.monotonic() - started < 5
    assert caught.value.cause == "cancelled" and "plug" in str(caught.value)
    pid = int(pid_file.read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)  # uv is gone, not left running
    assert not is_ready("plug", folder)


def test_a_stop_set_beforehand_runs_nothing(tmp_path):
    folder = lone_plugin(tmp_path)
    stop = threading.Event()
    stop.set()
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv", stop=stop)
    assert caught.value.cause == "cancelled"  # not "uv-missing": uv was not started


def fake_ensure(monkeypatch, behave):
    calls = []

    def ensure_(plugin, folder, *, stop, **options):
        calls.append((plugin, stop))
        return behave(plugin, stop)

    monkeypatch.setattr(environments, "ensure", ensure_)
    return calls


def test_builds_share_one_build_and_the_last_to_leave_stops_it(tmp_path, monkeypatch):
    ended = threading.Event()

    def behave(plugin, stop):
        stop.wait(WAIT)
        ended.set()
        raise EnvironmentProblem(plugin, "cancelled", "stopped")

    calls = fake_ensure(monkeypatch, behave)
    builds = environments.Builds()
    wakes = [threading.Event(), threading.Event()]
    results = []

    def wait(wake):
        try:
            results.append(builds.wait("plug", tmp_path, wake))
        except EnvironmentProblem as exc:
            results.append(exc)

    threads = [threading.Thread(target=wait, args=(w,), daemon=True) for w in wakes]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + WAIT
    while len(builds._running.get("plug", environments._Build()).waiters) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.005)
    wakes[0].set()  # one leaves: the build goes on
    threads[0].join(WAIT)
    assert results[0].cause == "cancelled"
    assert not calls[0][1].is_set()
    wakes[1].set()  # the last leaves: the build is stopped
    threads[1].join(WAIT)
    assert ended.wait(WAIT) and calls[0][1].is_set()
    assert len(calls) == 1


def test_builds_give_every_waiter_the_result_or_the_failure(tmp_path, monkeypatch):
    gate = threading.Event()

    def behave(plugin, stop):
        gate.wait(WAIT)
        raise EnvironmentProblem(plugin, "build-failed", "it broke")

    calls = fake_ensure(monkeypatch, behave)
    builds = environments.Builds()
    results = []

    def wait():
        try:
            builds.wait("plug", tmp_path, threading.Event())
        except EnvironmentProblem as exc:
            results.append(exc)

    threads = [threading.Thread(target=wait, daemon=True) for _ in range(3)]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + WAIT
    while len(builds._running.get("plug", environments._Build()).waiters) < 3:
        assert time.monotonic() < deadline
        time.sleep(0.005)
    gate.set()
    for thread in threads:
        thread.join(WAIT)
    assert [r.cause for r in results] == ["build-failed"] * 3
    assert len(calls) == 1


def test_two_builds_of_one_environment_never_overlap(tmp_path, monkeypatch):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (folder / "uv.lock").write_text("", encoding="utf-8")
    inside, most, calls = [0], [0], []
    guard = threading.Lock()

    def fake_uv(command, cwd, env, timeout, stop, plugin):
        with guard:
            inside[0] += 1
            most[0] = max(most[0], inside[0])
            calls.append(plugin)
        time.sleep(0.2)
        (cwd / ".venv").mkdir(exist_ok=True)
        with guard:
            inside[0] -= 1
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(environments, "_run", fake_uv)
    monkeypatch.setattr(environments, "_interpreter", lambda target: target / "python")
    monkeypatch.setattr(environments, "is_current", lambda folder: False)
    threads = [
        threading.Thread(target=ensure, args=("plug", folder), kwargs={"uv": "uv"})
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    assert calls == ["plug", "plug"]
    assert most[0] == 1


def test_a_build_waiting_for_another_still_obeys_stop(tmp_path, monkeypatch):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (folder / "uv.lock").write_text("", encoding="utf-8")
    release, started = threading.Event(), threading.Event()

    def fake_uv(command, cwd, env, timeout, stop, plugin):
        started.set()
        release.wait(WAIT)
        (cwd / ".venv").mkdir(exist_ok=True)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(environments, "_run", fake_uv)
    monkeypatch.setattr(environments, "_interpreter", lambda target: target / "python")
    monkeypatch.setattr(environments, "is_current", lambda folder: False)
    first = threading.Thread(target=ensure, args=("plug", folder), kwargs={"uv": "uv"})
    first.start()
    assert started.wait(WAIT)
    stop, caught = threading.Event(), []

    def second() -> None:
        try:
            ensure("plug", folder, uv="uv", stop=stop)
        except EnvironmentProblem as problem:
            caught.append(problem.cause)

    waiting = threading.Thread(target=second)
    waiting.start()
    stop.set()
    waiting.join(WAIT)
    assert caught == ["cancelled"]
    release.set()
    first.join(WAIT)
