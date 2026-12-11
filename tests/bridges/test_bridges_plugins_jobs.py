"""The Plugins bridge: what runs off the GUI thread, Git and the environments (M7 step 6a;
spec R4 to R6). The one Git remote is a bare repository on disk: no network."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import environments, sources
from nanoapp_core.sources import Source

from nanoapp.bridges import plugins as plugins_module
from tests.bridges_support import until
from tests.plugins_support import (
    PluginsSet,
    Remote,
    fake_ensure,
    git,
    make_plugin,
    needs_git,
)

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")


def spy(monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> list[str]:
    """Call the real `module.name` and note the thread's name each time."""
    real = getattr(module, name)
    threads: list[str] = []

    def spied(*args: Any, **more: Any) -> Any:
        threads.append(threading.current_thread().name)
        return real(*args, **more)

    monkeypatch.setattr(module, name, spied)
    return threads


def gated(monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> threading.Event:
    """Make `module.name` wait for the event it returns, then call the real one."""
    real, gate = getattr(module, name), threading.Event()

    def held(*args: Any, **more: Any) -> Any:
        assert gate.wait(30)
        return real(*args, **more)

    monkeypatch.setattr(module, name, held)
    return gate


def leftovers(settings: Path) -> list[str]:
    root = settings / "plugins"
    if not root.exists():
        return []
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def no_job_threads() -> bool:
    return not [
        t
        for t in threading.enumerate()
        if t.name.startswith("nanoapp-run-") and t.is_alive()
    ]


# --- add from Git --------------------------------------------------------------------------


@needs_git
def test_a_git_plugin_is_cloned_off_the_window_thread_and_listed(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    threads = spy(monkeypatch, sources, "add_git")
    gate = gated(monkeypatch, sources, "add_git")
    busy: list[bool] = []
    ps.plugins.busyChanged.connect(lambda: busy.append(ps.plugins.busy))
    ps.plugins.addGit(remote.url, "")
    assert ps.plugins.busy is True and ps.names() == []  # answered at once
    gate.set()
    ps.settle()
    assert busy == [True, False]
    assert threads and threads[0] != threading.current_thread().name
    assert ps.seen == [] and ps.done == [
        ("addGit", str(ps.settings / "plugins" / "remote-plugin"))
    ]
    found = ps.item("remote-plugin")
    assert (found["sourceKind"], found["url"], found["ref"]) == ("git", remote.url, "")
    assert found["version"] == "1.0.0" and found["path"] == str(
        ps.settings / "plugins" / "remote-plugin"
    )
    assert sources.read(ps.settings)[0].kind == "git"


@needs_git
def test_a_tag_or_a_branch_is_cloned_as_asked(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    remote.release("v1.1", "1.1.0")
    ps.plugins.addGit(remote.url, "v1.0")
    ps.settle()
    assert ps.item("remote-plugin")["version"] == "1.0.0"
    assert ps.item("remote-plugin")["ref"] == "v1.0"


@needs_git
def test_a_clone_that_fails_leaves_nothing_and_says_why(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "no-such-tag")
    ps.settle()
    assert [code for code, _ in ps.seen] == ["git-failed"]
    assert ps.plugins.message["code"] == "git-failed" and ps.plugins.message["detail"]
    assert ps.plugins.message["action"] == "addGit"
    assert ps.names() == [] and ps.done == []
    assert leftovers(ps.settings) == [] and sources.read(ps.settings) == []
    ps.plugins.addGit(str(tmp_path / "not-a-repository"), "")
    ps.settle()
    assert ps.seen[-1][0] == "git-failed" and leftovers(ps.settings) == []


@needs_git
def test_a_repository_without_a_manifest_or_a_taken_name_is_refused(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    bare = tmp_path / "plain"
    bare.mkdir()
    (bare / "README").write_text("no plugin here", encoding="utf-8")
    git(bare, "init", "-q", "-b", "main")
    git(bare, "add", "-A")
    git(bare, "commit", "-q", "-m", "one")
    ps.plugins.addGit(str(bare), "")
    ps.settle()
    assert ps.seen[-1][0] == "no-manifest" and leftovers(ps.settings) == []
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    assert ps.seen[-1][0] == "exists" and ps.names() == ["remote-plugin"]
    assert len(sources.read(ps.settings)) == 1


def test_git_that_is_not_installed_is_named(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    ps.plugins.git = str(tmp_path / "no-such-git")
    ps.plugins.addGit("https://example.org/x.git", "")
    ps.settle()
    assert ps.seen == [("git-missing", ps.seen[0][1])] and ps.seen[0][1]
    assert ps.plugins.busy is False and leftovers(ps.settings) == []


def test_an_empty_address_is_invalid_and_starts_nothing(
    plugins_set: PluginsSet,
) -> None:
    plugins_set.plugins.addGit("  ", "")
    assert plugins_set.seen == [("invalid", "")] and plugins_set.plugins.busy is False


def test_one_job_at_a_time_and_the_second_is_refused_as_busy(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    mine = make_plugin(tmp_path / "mine", "mine")
    gate = gated(monkeypatch, sources, "add_git")
    ps.plugins.addGit("https://example.org/x.git", "")
    for call in (
        lambda: ps.plugins.addGit("https://example.org/y.git", ""),
        ps.plugins.checkUpdates,
        lambda: ps.plugins.addFolder(str(mine)),
    ):
        call()
        assert ps.seen[-1][0] == "busy"
    assert len(ps.seen) == 3 and sources.read(ps.settings) == []
    gate.set()
    ps.settle()
    ps.plugins.addFolder(str(mine))  # free again
    assert ps.names() == ["mine"]


# --- update --------------------------------------------------------------------------------


@needs_git
def test_an_update_goes_to_the_newest_tag_and_builds_the_environment_again(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    path = ps.item("remote-plugin")["path"]
    built = fake_ensure(monkeypatch)
    remote.release("v1.1", "1.1.0")
    threads = spy(monkeypatch, sources, "update")
    ps.plugins.update(path)
    assert ps.plugins.busy and ps.item("remote-plugin")["env"] == "preparing"
    ps.settle()
    assert threads and threads[0] != threading.current_thread().name
    assert ps.done[-1] == ("update", path) and ps.seen == []
    assert ps.item("remote-plugin")["version"] == "1.1.0"
    assert ps.item("remote-plugin")["env"] == "ready"
    assert [(name, folder) for name, folder, _ in built] == [
        ("remote-plugin", Path(path))
    ]
    assert built[0][2] != threading.current_thread().name


@needs_git
def test_an_update_that_fails_leaves_the_plugin_as_it_was(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    path = ps.item("remote-plugin")["path"]
    head = git(Path(path), "rev-parse", "HEAD")
    remote.bare.rename(tmp_path / "gone.git")  # the remote is not there any more
    ps.plugins.update(path)
    ps.settle()
    assert ps.seen[-1][0] == "git-failed"
    assert git(Path(path), "rev-parse", "HEAD") == head
    assert ps.item("remote-plugin")["version"] == "1.0.0" and ps.plugins.busy is False


@needs_git
def test_an_update_whose_environment_fails_says_so_and_is_not_done(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    path = ps.item("remote-plugin")["path"]
    problem = environments.EnvironmentProblem(
        "remote-plugin", "lock-outdated", "The lock file is out of date."
    )  # the core's English stays out of what the app is told
    fake_ensure(monkeypatch, error=problem)
    remote.release("v1.1", "1.1.0")
    ps.plugins.update(path)
    ps.settle()
    assert ("update", path) not in ps.done  # no "Updated." banner over the failure
    assert ps.item("remote-plugin")["version"] == "1.1.0"
    assert ps.seen == [("lock-outdated", "")]
    assert ps.plugins.message["action"] == "prepare"
    assert ps.item("remote-plugin")["env"] == "failed"
    assert ps.item("remote-plugin")["envCause"] == "lock-outdated"
    assert ps.item("remote-plugin")["envDetail"] == ""


def test_update_is_for_git_plugins_and_never_for_the_apps_own(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    mine = make_plugin(tmp_path / "mine", "mine")
    record = Source("folder", mine)
    sources._write(ps.settings, [record])
    ps.plugins.refresh()
    ps.plugins.update(ps.item("alpha")["path"])
    ps.settle()
    assert ps.seen[-1][0] == "shipped"
    ps.plugins.update(ps.item("mine")["path"])
    ps.settle()
    assert ps.seen[-1][0] == "not-git"
    ps.plugins.update(str(tmp_path / "nowhere"))
    ps.settle()
    assert ps.seen[-1][0] == "not-found"
    assert ps.plugins.busy is False and ps.done == []


# --- newer tags ----------------------------------------------------------------------------


@needs_git
def test_check_updates_names_the_newer_tag_and_nothing_runs_by_itself(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    asked: list[list[str]] = []
    real = plugins_module.git_command

    def counted(program: str, args: list[str], *rest: Any) -> str:
        asked.append(args)
        return real(program, args, *rest)

    monkeypatch.setattr(plugins_module, "git_command", counted)
    remote.release("v1.2", "1.2.0")
    remote.release("v1.10", "1.10.0")
    ps.plugins.refresh()
    assert asked == [] and ps.item("remote-plugin")["updateTo"] == ""
    threads = spy(monkeypatch, plugins_module, "_newer_tags")
    ps.plugins.checkUpdates()
    assert ps.plugins.busy is True
    ps.settle()
    assert threads and threads[0] != threading.current_thread().name
    assert ps.item("remote-plugin")["updateTo"] == "v1.10"
    assert ps.seen == [] and ps.done[-1][0] == "checkUpdates"
    assert ["ls-remote", "--tags", "--refs", "--"] == asked[0][:4]
    # an update clears it
    fake_ensure(monkeypatch)
    ps.plugins.update(ps.item("remote-plugin")["path"])
    ps.settle()
    assert ps.item("remote-plugin")["updateTo"] == ""
    assert ps.item("remote-plugin")["version"] == "1.10.0"
    ps.plugins.checkUpdates()
    ps.settle()
    assert ps.item("remote-plugin")["updateTo"] == ""  # nothing newer


@needs_git
def test_a_plugin_pinned_to_a_ref_is_never_offered_an_update(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "v1.0")
    ps.settle()
    remote.release("v2.0", "2.0.0")
    ps.plugins.checkUpdates()
    ps.settle()
    assert ps.item("remote-plugin")["updateTo"] == "" and ps.seen == []


def test_a_remote_that_cannot_be_asked_is_said_and_the_others_still_count(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    one = make_plugin(ps.settings / "plugins" / "one", "one")
    two = make_plugin(ps.settings / "plugins" / "two", "two")
    sources._write(
        ps.settings,
        [Source("git", one, "https://a.example/one.git"), Source("git", two, "b")],
    )
    ps.plugins.refresh()

    def fake(program: str, args: list[str], cwd: Path, timeout: float) -> str:
        assert timeout == 120.0
        if args[0] == "describe":
            return "v1.0\n"
        if cwd == one:
            raise sources.SourceError("git-failed", "git ls-remote failed: offline")
        return "aaa\trefs/tags/v1.0\nbbb\trefs/tags/v1.3\n"

    monkeypatch.setattr(plugins_module, "git_command", fake)
    ps.plugins.checkUpdates()
    ps.settle()
    assert ps.item("two")["updateTo"] == "v1.3" and ps.item("one")["updateTo"] == ""
    assert ps.seen == [("git-failed", "git ls-remote failed: offline")]
    assert ps.plugins.message["action"] == "checkUpdates"


def test_git_missing_is_said_by_check_updates(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    one = make_plugin(ps.settings / "plugins" / "one", "one")
    sources._write(ps.settings, [Source("git", one, "https://a.example/one.git")])
    ps.plugins.refresh()
    ps.plugins.git = str(tmp_path / "no-such-git")
    ps.plugins.checkUpdates()
    ps.settle()
    assert [code for code, _ in ps.seen] == ["git-missing"]


# --- prepare -------------------------------------------------------------------------------


def test_prepare_builds_the_environment_off_the_window_thread(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    path = ps.item("alpha")["path"]
    gate = threading.Event()
    built = fake_ensure(monkeypatch, gate=gate)
    ps.plugins.prepare(path)
    assert ps.plugins.busy is True and ps.item("alpha")["env"] == "preparing"
    until(lambda: built, what="the build to start")
    assert built[0][2] != threading.current_thread().name
    gate.set()
    ps.settle()
    assert ps.item("alpha")["env"] == "ready" and ps.seen == []
    assert ps.done == [("prepare", path)]
    assert [(n, f) for n, f, _ in built] == [("alpha", Path(path))]


def test_a_build_that_fails_says_why_and_can_be_tried_again(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    path = ps.item("alpha")["path"]
    problem = environments.EnvironmentProblem(
        "alpha",
        "build-failed",
        "Building the environment of plugin alpha failed.\nerror: x",
        "error: x",
    )
    fake_ensure(monkeypatch, error=problem)
    ps.plugins.prepare(path)
    ps.settle()
    assert ps.seen == [("build-failed", "error: x")]  # uv's words, not ours
    assert ps.item("alpha")["env"] == "failed"
    assert ps.item("alpha")["envCause"] == "build-failed"
    assert ps.item("alpha")["envDetail"] == "error: x"
    fake_ensure(monkeypatch)  # the lock was written
    ps.plugins.prepare(path)
    assert ps.item("alpha")["envDetail"] == ""  # the old reason goes at once
    ps.settle()
    assert ps.item("alpha")["env"] == "ready" and ps.plugins.message == {}


def test_a_plugin_that_cannot_be_read_or_is_not_listed_is_not_prepared(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    broken = make_plugin(ps.shipped / "broken", "broken")
    (broken / "pyproject.toml").write_text(
        "[tool.nanoapp]\nentries = 3\n", encoding="utf-8"
    )
    ps.plugins.refresh()
    built = fake_ensure(monkeypatch)
    ps.plugins.prepare(ps.item("broken")["path"])
    assert ps.seen[-1][0] == "unreadable" and ps.seen[-1][1]
    ps.plugins.prepare(str(tmp_path / "nowhere"))
    assert ps.seen[-1][0] == "not-found"
    assert built == [] and ps.plugins.busy is False


# --- the end -------------------------------------------------------------------------------


def test_shutdown_stops_a_build_and_leaves_no_thread(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    gate = threading.Event()  # never set: only `stop` ends the build
    built = fake_ensure(monkeypatch, gate=gate)
    ps.plugins.prepare(ps.item("alpha")["path"])
    until(lambda: built, what="the build to start")
    ps.plugins.shutdown()
    ps.plugins.release()
    assert no_job_threads()
    ps.plugins.addFolder("/nowhere")  # nothing is done once the app is quitting
    assert ps.seen[-1][0] == "busy"


@needs_git
def test_release_leaves_no_thread_after_a_clone(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    ps.plugins.addGit(remote.url, "")
    ps.settle()
    ps.plugins.shutdown()
    ps.plugins.release()
    assert no_job_threads() and ps.plugins.items == []


def test_a_job_that_ends_after_shutdown_changes_nothing(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    gate = threading.Event()
    built = fake_ensure(monkeypatch, gate=gate)
    ps.plugins.prepare(ps.item("alpha")["path"])
    until(lambda: built, what="the build to start")
    ps.plugins.shutdown()
    until(lambda: no_job_threads(), what="the job to end")
    from tests.bridges_support import settle

    settle()
    assert ps.done == [] and ps.seen == []
