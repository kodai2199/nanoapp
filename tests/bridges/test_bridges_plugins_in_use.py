"""A plugin is read once, so a run in hand holds the code it started with: Forget, Remove and the
update of a Git plugin are refused while a run of the plugin starts, goes or waits, an analysis of
it runs or the instruments need it, and asked again right before the clone moves."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import copies, sources
from nanoapp_core.live.views import NotSafe
from nanoapp_core.problems import Problem
from nanoapp_core.names import SystemFolders
from nanoapp_core.sources import Source

from nanoapp import bridges
from nanoapp.bridges import AppContext, trash
from tests.bridges.test_bridges_instruments_actions import seen_problems
from tests.bridges_support import until
from tests.plugins_support import (
    PluginsSet,
    Remote,
    git,
    make_plugin,
    needs_git,
    use,
)
from tests.run_support import open_project
from tools.fakes.instruments import blank_view, instrument
from tools.fakes.run import FORM_REF

pytest_plugins = ("tests.plugins_support",)

DOORS = ("forget", "remove", "update")


@pytest.fixture
def trashed(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    moved: list[Path] = []
    monkeypatch.setattr(
        trash, "move_to_trash", lambda path: (moved.append(path), (True, ""))[1]
    )
    return moved


def listed(ps: PluginsSet, tmp_path: Path) -> dict[str, tuple[Callable, Path]]:
    """`mine` (from a folder) and `gitted` (a clone), listed, with a project open."""
    mine = make_plugin(tmp_path / "mine", "mine")
    clone = make_plugin(ps.settings / "plugins" / "gitted", "gitted")
    sources._write(
        ps.settings,
        [
            Source("folder", mine),
            Source("git", clone, "https://example.org/g.git", ""),
        ],
    )
    ps.plugins.refresh()
    open_project(ps.rs)
    hub = ps.rs.base.instruments.hub
    until(lambda: hub.queue is not None, what="the queue")
    until(lambda: not ps.rs.base.instruments.opening, what="the instruments")
    return {
        "forget": (ps.plugins.forget, mine),
        "remove": (ps.plugins.remove, clone),
        "update": (ps.plugins.update, clone),
    }


def run_goes(ps: PluginsSet, name: str, _: pytest.MonkeyPatch) -> None:
    use(ps.rs, f"{name}:mod:exp")


def run_waits(ps: PluginsSet, name: str, _: pytest.MonkeyPatch) -> None:
    use(ps.rs, f"{name}:mod:exp", queued=True)


def analysis_runs(ps: PluginsSet, name: str, _: pytest.MonkeyPatch) -> None:
    ps.plugins.analysing = lambda asked: asked == name


def channel_left_up(ps: PluginsSet, name: str, _: pytest.MonkeyPatch) -> None:
    live = ps.rs.base.instruments._life.live
    live.current = blank_view(
        instruments=(instrument(driver=f"{name}:Meter", state="disconnected"),)
    )
    live.held = {live.current.instruments[0].name}


STATES = {
    "a run": run_goes,
    "a queued run": run_waits,
    "an analysis": analysis_runs,
    "a channel left up": channel_left_up,
}


def untouched(ps: PluginsSet, trashed: list[Path]) -> None:
    assert ps.done == [] and trashed == [] and ps.plugins.busy is False
    assert len(sources.read(ps.settings)) == 2


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("door", DOORS)
def test_a_plugin_in_use_is_neither_dropped_nor_updated(
    plugins_set: PluginsSet,
    tmp_path: Path,
    trashed: list[Path],
    monkeypatch: pytest.MonkeyPatch,
    door: str,
    state: str,
) -> None:
    ps = plugins_set
    slot, folder = listed(ps, tmp_path)[door]
    STATES[state](ps, folder.name, monkeypatch)
    slot(str(folder))
    assert ps.seen == [("in-use", {})]
    untouched(ps, trashed)


@pytest.mark.parametrize("state", ["opening", "closing", "lining up"])
@pytest.mark.parametrize("door", DOORS)
def test_no_plugin_is_dropped_while_it_is_not_known_who_uses_it(
    plugins_set: PluginsSet,
    tmp_path: Path,
    trashed: list[Path],
    door: str,
    state: str,
) -> None:
    ps = plugins_set
    slot, folder = listed(ps, tmp_path)[door]
    if state in ("opening", "closing"):
        setattr(ps.rs.base.instruments, state, True)
    else:
        ps.rs.base.instruments.hub.lining_up = True
    slot(str(folder))
    assert ps.seen == [("plugins-busy", {})]
    untouched(ps, trashed)


def test_a_run_still_in_its_checks_holds_its_plugin(
    plugins_set: PluginsSet,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The control is not `busy` until it has lent the instruments."""
    ps = plugins_set
    listed(ps, tmp_path)
    ps.rs.experiments.open(FORM_REF)
    until(lambda: ps.rs.run.folderName, what="the first check")
    hub = ps.rs.base.instruments.hub
    until(lambda: hub.checking is None, what="the check's end")
    gate, entered = threading.Event(), threading.Event()

    def held(request: Any) -> str:
        entered.set()
        gate.wait(10)
        return "r1"

    monkeypatch.setattr(ps.rs.controls.control, "start", held)
    ps.rs.run.start()
    name = FORM_REF.partition(":")[0]
    try:
        until(entered.is_set, what="the start")
        assert hub.uses_plugin(name) and not hub.uses_plugin("other")
    finally:
        gate.set()
    until(lambda: not hub.uses_plugin(name), what="the start's end")


@pytest.mark.parametrize("door", ["forget", "remove"])
def test_a_dropped_plugin_is_forgotten_and_a_refused_one_kept(
    plugins_set: PluginsSet,
    tmp_path: Path,
    trashed: list[Path],
    monkeypatch: pytest.MonkeyPatch,
    door: str,
) -> None:
    ps = plugins_set
    slot, folder = listed(ps, tmp_path)[door]
    kept = copies.Shown(None, Problem("plugin-reading", {"plugin": folder.name}))
    copies.show(folder, kept)
    try:
        run_goes(ps, folder.name, monkeypatch)
        slot(str(folder))
        assert copies.shown(folder) is kept
        run_goes(ps, "other", monkeypatch)  # another plugin's run holds nothing here
        slot(str(folder))
        ps.settle()
        assert ps.done == [(door, str(folder))]
        assert copies.shown(folder) is None
    finally:
        copies.forget(folder)


def test_remove_asks_again_right_before_the_folder_moves(
    plugins_set: PluginsSet,
    tmp_path: Path,
    trashed: list[Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ps = plugins_set
    slot, folder = listed(ps, tmp_path)["remove"]
    asked = iter([False, True])  # free at the press, used when the job asks
    hub = ps.rs.base.instruments.hub
    monkeypatch.setattr(hub, "instruments_uses_plugin", lambda name: next(asked))
    slot(str(folder))
    ps.settle()
    assert ps.seen == [("in-use", {})]
    assert trashed == [] and folder.is_dir()


@pytest.mark.parametrize("close", ["clean", "forced"])
def test_forget_after_the_project_was_left(
    plugins_set: PluginsSet, tmp_path: Path, close: str
) -> None:
    """A channel that is only ever kept (a lock-in reference) stays in the closed set's books:
    after a clean close it holds nothing, after a forced one with a lost channel it does."""
    ps = plugins_set
    slot, folder = listed(ps, tmp_path)["forget"]
    channel_left_up(ps, folder.name, None)
    instruments_ = ps.rs.base.instruments
    live = instruments_._life.live
    if close == "forced":
        live.zero_not_safe = live.not_safe = (
            NotSafe("gate", "smu1:a", Problem("lost")),
        )
    ps.rs.base.shell.leaveProject()
    if close == "forced":
        until(lambda: instruments_.stuck, what="stuck")
        instruments_.leaveAnyway()
    until(lambda: ps.rs.base.shell.project == "", what="the way out")
    slot(str(folder))
    if close == "forced":
        assert ps.seen == [("in-use", {})]
    else:
        assert ps.seen == [] and ps.done == [("forget", str(folder))]


@pytest.mark.parametrize("unread", ["control", "queue", "instruments"])
def test_a_plugin_is_in_use_when_that_cannot_be_read(
    plugins_set: PluginsSet,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unread: str,
) -> None:
    ps = plugins_set
    listed(ps, tmp_path)
    instruments_ = ps.rs.base.instruments
    hub = instruments_.hub
    assert not hub.uses_plugin("other")

    def broken() -> Any:
        raise RuntimeError("no answer")

    source = {
        "control": hub.control,
        "queue": hub.queue,
        "instruments": instruments_._life.live,
    }[unread]
    monkeypatch.setattr(source, "view", broken)
    assert hub.uses_plugin("other")


@pytest.mark.parametrize("slot", ["connectInstrument", "connectAll"])
def test_no_connect_while_the_drivers_plugin_is_changed(
    plugins_set: PluginsSet, tmp_path: Path, slot: str
) -> None:
    ps = plugins_set
    listed(ps, tmp_path)
    instruments_ = ps.rs.base.instruments
    live = instruments_._life.live
    live.current = blank_view(
        instruments=(instrument(driver="mine:Meter", state="not connected"),)
    )
    live.fire("instruments")
    until(lambda: instruments_.instruments, what="the instrument")
    told = seen_problems(instruments_.refusedProblem)
    args = ["smu1"] if slot == "connectInstrument" else []
    instruments_.hub.set_changing("mine", True)
    getattr(instruments_, slot)(*args)
    assert [(a, code) for a, code, _ in told] == [(slot, "plugin-changing")]
    assert live.called("connect") == []
    instruments_.hub.set_changing("mine", False)
    getattr(instruments_, slot)(*args)
    until(lambda: live.called("connect"), what="the connect")


def test_an_open_says_which_plugins_are_being_changed(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    ps.rs.base.instruments.hub.set_changing("mine", True)
    listed(ps, tmp_path)
    assert ps.rs.base.instruments._life.live.kwargs["changing"] == {"mine"}


@needs_git
def test_an_update_asks_again_after_the_fetch_before_the_checkout(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    remote = Remote(tmp_path)
    clone = ps.settings / "plugins" / "remote-plugin"
    clone.parent.mkdir(parents=True, exist_ok=True)
    git(tmp_path, "clone", "-q", remote.url, str(clone))
    git(clone, "checkout", "-q", "--detach", "v1.0")
    sources._write(ps.settings, [Source("git", clone, remote.url, "")])
    remote.release("v2.0", "2.0.0")
    ps.plugins.refresh()
    before = git(clone, "rev-parse", "HEAD")
    edited = clone / "pyproject.toml"
    edited.write_bytes(edited.read_bytes() + b"# in use\n")
    asked = iter([False, False, True])  # the press, before the fetch, after it
    ps.plugins.analysing = lambda name: next(asked)
    ps.plugins.update(str(clone))
    ps.settle()
    assert ps.seen == [("in-use", {})]
    assert git(clone, "rev-parse", "HEAD") == before
    assert edited.read_bytes().endswith(b"# in use\n")  # nothing was checked out
    assert git(clone, "rev-parse", "v2.0") != before  # it was fetched


def test_the_apps_bridges_ask_the_analyses(
    qapp: Any, folders: SystemFolders, tmp_path: Path
) -> None:
    context = AppContext.load(folders)
    context.app_root = context.author_root = None
    made = bridges.register(context, tmp_path / "no-i18n")
    try:
        assert made.plugins.analysing == made.analyses.uses_plugin
    finally:
        made.close()
