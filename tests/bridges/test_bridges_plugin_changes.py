"""A plugin is not changed while runs, the queue, a check or the instruments use it, and is not run while
it is changed (M7 review fixes: Plugins, Experiments, Run and Queue share the run hub)."""

from __future__ import annotations

import threading
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import sources
from nanoapp_core.errors import Refused
from nanoapp_core.sources import Source

from nanoapp.bridges import trash
from nanoapp.bridges.queue import Queue
from tests.bridges_support import until
from tools.fakes.instruments import blank_view
from tests.plugins_support import PluginsSet, fake_ensure, make_plugin
from tools.fakes.run import FORM_REF, make_entry, make_queue_view
from tests.run_support import open_project
from tests.bridges.test_bridges_plugins import _instrument
from tests.bridges.test_bridges_queue import refusals

pytest_plugins = (
    "tests.bridges_support",
    "tests.run_support",
    "tests.plugins_support",
)


def ready(ps: PluginsSet) -> tuple[Queue, list[Any]]:
    """The plugin `plug` listed, a project open on its experiment, a Queue bridge."""
    make_plugin(ps.shipped / "plug", "plug")
    ps.plugins.refresh()
    open_project(ps.rs)
    until(lambda: ps.rs.base.instruments.hub.queue is not None, what="the queue")
    ps.rs.experiments.open(FORM_REF)
    until(lambda: ps.rs.run.folderName, what="the first check")
    # the answer is shown a moment before the check's job is marked done: a slow system sees it
    until(
        lambda: ps.rs.base.instruments.hub.checking is None, what="the check job's end"
    )
    rs = ps.rs
    queue = Queue(
        rs.base.context, rs.base.shell, rs.base.instruments, rs.experiments, rs.run
    )
    return queue, refusals(queue)


def test_a_run_is_refused_while_settings_changes_its_plugin(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    gate = threading.Event()
    fake_ensure(monkeypatch, gate=gate)
    queue, queued = ready(ps)
    try:
        seen = refusals(ps.rs.run)
        ps.plugins.prepare(ps.item("plug")["path"])
        assert ps.plugins.busy
        ps.rs.run.start()
        assert seen[-1][:2] == ("start", "plugin-changing")
        assert seen[-1][2] == {"plugin": "plug"}
        assert ps.rs.control_calls("start") == []
        queue.add()
        assert queued[-1][:2] == ("add", "plugin-changing")
        gate.set()
        ps.settle()
        ps.rs.run.start()
        until(lambda: ps.rs.control_calls("start"), what="the start")
    finally:
        gate.set()
        queue.shutdown()


def test_a_queue_with_an_entry_of_the_changing_plugin_does_not_start(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    gate = threading.Event()
    fake_ensure(monkeypatch, gate=gate)
    queue, queued = ready(ps)
    try:
        hub = ps.rs.base.instruments.hub
        hub.set_changing("plug", True)  # as a Plugins job does
        hub.queue.current = make_queue_view(entries=(make_entry(1),))
        queue.run()
        queue.proceed()
        assert [r[:2] for r in queued] == [
            ("run", "plugin-changing"),
            ("proceed", "plugin-changing"),
        ]
        assert hub.queue.called("run") == []
        hub.set_changing("plug", False)
        queue.run()
        until(lambda: hub.queue.called("run"), what="the run")
    finally:
        gate.set()
        queue.shutdown()


def test_plugins_and_experiments_refuse_each_other_for_one_plugin(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    gate = threading.Event()
    fake_ensure(monkeypatch, gate=gate)
    queue, _ = ready(ps)
    try:
        hub = ps.rs.base.instruments.hub
        asked = refusals(ps.rs.experiments)
        ps.rs.experiments.prepare(FORM_REF)
        assert hub.building("plug")
        path = ps.item("plug")["path"]
        for slot in (ps.plugins.prepare, ps.plugins.update, ps.plugins.remove):
            slot(path)
            assert ps.seen[-1] == ("plugins-busy", {})
        assert not ps.plugins.busy
        gate.set()
        until(lambda: not hub.building("plug"), what="the build to end")
        # the build's end starts a check of the experiment, which uses the plugin a moment
        until(lambda: not hub.uses_plugin("plug"), what="the check after the build")
        ps.plugins.prepare(path)  # Experiments is done: Plugins may
        ps.settle()
        assert ps.seen[-1] == ("plugins-busy", {}) and ps.done[-1][0] == "prepare"
    finally:
        gate.set()
        queue.shutdown()
    assert asked == []


def test_a_folder_added_during_a_check_is_read_when_the_check_ends(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    """The check's end is the hub going idle too: with nothing else to come (no run, no queue),
    the reread that waited on it would otherwise never be made."""
    ps = plugins_set
    queue, _ = ready(ps)
    gate = threading.Event()
    try:
        hub = ps.rs.base.instruments.hub
        first = ps.rs.controls.control
        real = first.form

        def held(request: Any) -> Any:
            assert gate.wait(30)
            return real(request)

        first.form = held
        ps.rs.run._check.recheck()
        until(lambda: hub.checking is not None, what="the check flag")
        make_plugin(tmp_path / "extra", "extra")
        ps.plugins.addFolder(str(tmp_path / "extra"))
        assert ps.rs.controls.control is first  # not replaced: a check is out
        gate.set()
        until(lambda: ps.rs.controls.control is not first, what="the control replaced")
        assert str(tmp_path / "extra") in [str(f) for f in hub._folders]
    finally:
        gate.set()
        queue.shutdown()


@pytest.mark.parametrize("refused", [False, True])
def test_a_folder_added_during_a_start_waits_for_the_run(
    plugins_set: PluginsSet, tmp_path: Path, refused: bool
) -> None:
    """The run would begin on a control that no bridge asks any more."""
    ps = plugins_set
    queue, _ = ready(ps)
    gate = threading.Event()
    try:
        first = ps.rs.controls.control
        real, begun = first.start, threading.Event()

        def held(request: Any) -> Any:
            begun.set()
            assert gate.wait(30)
            if refused:
                raise Refused("no")
            real(request)
            first.show(state="running", busy=True, run="r1")

        first.start = held
        ps.rs.run.start()
        until(begun.is_set, what="the start")
        make_plugin(tmp_path / "extra", "extra")
        ps.plugins.addFolder(str(tmp_path / "extra"))
        assert ps.rs.controls.control is first
        gate.set()
        if refused:
            until(lambda: ps.rs.controls.control is not first, what="the new control")
        else:
            until(lambda: ps.rs.run.view["state"] == "running", what="the run")
            assert ps.rs.controls.control is first
    finally:
        gate.set()
        queue.shutdown()


def test_a_folder_added_waits_until_the_page_of_an_ended_run_is_left(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    """Notes may be being typed there: a new control would not know whose they are."""
    ps = plugins_set
    queue, _ = ready(ps)
    try:
        hub, first = ps.rs.base.instruments.hub, ps.rs.controls.control
        shown = [True]
        hub.on_result = lambda: shown[0]
        make_plugin(tmp_path / "extra", "extra")
        ps.plugins.addFolder(str(tmp_path / "extra"))
        hub.idle()
        ps.settle()
        assert ps.rs.controls.control is first
        shown[0] = False
        hub.idle()
        until(lambda: ps.rs.controls.control is not first, what="the control replaced")
        assert str(tmp_path / "extra") in [str(f) for f in hub._folders]
    finally:
        queue.shutdown()


def test_a_plugin_whose_driver_the_instruments_runs_is_in_use(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    queue, _ = ready(ps)
    try:
        live = ps.rs.live.live
        running = _instrument("smu1", "plug:sim:Meter")
        live.current = blank_view(instruments=(running,))
        path, hub = ps.item("plug")["path"], ps.rs.base.instruments.hub
        for slot, args in (
            (ps.plugins.update, ()),
            (ps.plugins.prepare, ()),
            (ps.plugins.remove, ()),
            (ps.plugins.forget, ()),
            (ps.plugins.hide, (True,)),
        ):
            until(lambda: hub.checking is None, what="the form check to end")
            slot(path, *args)
            assert ps.seen[-1] == ("in-use", {})
        live.current = blank_view(
            instruments=(replace(running, state="not connected"),)
        )
        until(lambda: hub.checking is None, what="the form check to end")
        ps.plugins.hide(path, True)
        assert ps.done[-1][0] == "hide"
    finally:
        queue.shutdown()


def _clone(ps: PluginsSet, name: str = "delta") -> Path:
    folder = make_plugin(ps.settings / "plugins" / name, name)
    sources._write(
        ps.settings, [Source("git", folder, "https://example.org/d.git", "")]
    )
    ps.plugins.refresh()
    return folder


def test_remove_asks_again_whether_the_plugin_is_in_use_when_the_job_runs(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    folder = _clone(ps)
    moved: list[Path] = []
    monkeypatch.setattr(
        trash, "move_to_trash", lambda path: (moved.append(path), (True, ""))[1]
    )
    hub = ps.rs.base.instruments.hub
    asked = iter(
        [False, True]
    )  # free when the slot asks, used by the time the job asks
    monkeypatch.setattr(hub, "uses_plugin", lambda name: next(asked))
    ps.plugins.remove(str(folder))
    ps.settle()
    assert ps.seen[-1] == ("in-use", {})
    assert moved == [] and folder.is_dir()


def test_the_leftovers_of_a_cut_short_add_are_removed_when_the_bridge_starts(
    plugins_set: PluginsSet,
) -> None:
    from nanoapp.bridges.plugins import Plugins

    ps = plugins_set
    half = ps.settings / "plugins" / ".incoming" / "tmpabc" / ".clone" / ".git"
    half.mkdir(parents=True)
    (half / "pack").write_text("x")
    (half / "pack").chmod(0o444)
    (half.parents[1] / "beside").write_text("x")
    stray = ps.settings / "plugins" / ".incoming" / ".DS_Store"
    stray.write_text("x")
    os.utime(stray, times=(0, 0))
    kept = make_plugin(ps.settings / "plugins" / "kept", "kept")
    young = ps.settings / "plugins" / ".incoming" / "tmpnew"
    young.mkdir()  # another app may be making it
    os.utime(half.parents[1], times=(0, 0))
    rs = ps.rs
    Plugins(rs.base.context, rs.base.instruments, rs.experiments).release()
    left = (ps.settings / "plugins" / ".incoming").iterdir()
    assert sorted(left) == [stray, young]
    assert kept.is_dir()  # only .incoming is touched


def test_a_linked_incoming_folder_is_not_followed(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import plugins
    from nanoapp.bridges.plugins import clear_incoming

    monkeypatch.setattr(plugins, "INCOMING_KEPT", -1.0)  # everything there is old
    ps = plugins_set
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "file").write_text("x")
    (ps.settings / "plugins").mkdir(parents=True, exist_ok=True)
    (ps.settings / "plugins" / ".incoming").symlink_to(
        outside, target_is_directory=True
    )
    clear_incoming(ps.settings)
    assert (outside / "file").is_file()
    (ps.settings / "plugins" / ".incoming").unlink()
    inside = ps.settings / "plugins" / ".incoming" / "tmpabc"
    inside.parent.mkdir()
    inside.symlink_to(outside, target_is_directory=True)
    outside.chmod(0o755)
    mode = outside.stat().st_mode  # Windows knows only read-only
    clear_incoming(ps.settings)
    assert (outside / "file").is_file() and outside.stat().st_mode == mode
