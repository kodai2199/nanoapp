"""A plugin is not changed while runs, the queue, a check or the bench use it, and is not run while
it is changed (M7 review fixes: Plugins, Experiments, Run and Queue share the run hub)."""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import environments, sources
from nanoapp_core.sources import Source

from nanoapp.bridges import trash
from nanoapp.bridges.queue import Queue
from tests.bridges_support import until
from tools.fakes.bench import blank_view
from tests.plugins_support import PluginsSet, fake_ensure, make_plugin, use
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
    until(lambda: ps.rs.base.bench.hub.queue is not None, what="the queue")
    ps.rs.experiments.open(FORM_REF)
    until(lambda: ps.rs.run.folderName, what="the first check")
    # the answer is shown a moment before the check's job is marked done: a slow system sees it
    until(lambda: ps.rs.base.bench.hub.checking is None, what="the check job's end")
    rs = ps.rs
    queue = Queue(rs.base.context, rs.base.shell, rs.base.bench, rs.experiments, rs.run)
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
        assert json.loads(seen[-1][2]) == ["plug"]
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
        hub = ps.rs.base.bench.hub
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
        hub = ps.rs.base.bench.hub
        asked = refusals(ps.rs.experiments)
        ps.rs.experiments.prepare(FORM_REF)
        assert hub.building("plug")
        path = ps.item("plug")["path"]
        for slot in (ps.plugins.prepare, ps.plugins.update, ps.plugins.remove):
            slot(path)
            assert ps.seen[-1] == ("busy", "plug")
        assert not ps.plugins.busy
        gate.set()
        until(lambda: not hub.building("plug"), what="the build to end")
        # the build's end starts a check of the experiment, which uses the plugin a moment
        until(lambda: not hub.uses_plugin("plug"), what="the check after the build")
        ps.plugins.prepare(path)  # Experiments is done: Plugins may
        ps.settle()
        assert ps.seen[-1] == ("busy", "plug") and ps.done[-1][0] == "prepare"
    finally:
        gate.set()
        queue.shutdown()
    assert asked == []


def test_experiments_refuses_a_plugin_settings_is_changing(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    gate = threading.Event()
    built = fake_ensure(monkeypatch, gate=gate)
    queue, _ = ready(ps)
    try:
        asked = refusals(ps.rs.experiments)
        ps.plugins.prepare(ps.item("plug")["path"])
        until(lambda: built, what="the build")
        ps.rs.experiments.prepare(FORM_REF)
        assert asked == [("prepare", "plugin-changing", "plug")]
        assert not ps.rs.base.bench.hub.building("plug")
    finally:
        gate.set()
        ps.settle()
        queue.shutdown()


def test_the_changing_mark_goes_when_the_job_ends(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    fake_ensure(
        monkeypatch, error=environments.EnvironmentProblem("plug", "build-failed", "no")
    )
    queue, _ = ready(ps)
    try:
        hub = ps.rs.base.bench.hub
        ps.plugins.prepare(ps.item("plug")["path"])
        ps.settle()
        assert not hub.changing("plug")
    finally:
        queue.shutdown()


# --- a starting queue entry and a check in flight count (item 2) -------------------------


def test_a_starting_queue_entry_and_a_form_check_count_as_use_and_work(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    queue, _ = ready(ps)
    try:
        hub = ps.rs.base.bench.hub
        assert not hub.has_work() and not hub.uses_plugin("plug")
        hub.queue.starting = True
        assert hub.has_work() and hub.uses_plugin("anything")
        hub.queue.starting = False
        assert not hub.has_work()
        hub.checking = ps.rs.run.present_request()
        assert hub.has_work() and hub.uses_plugin("plug")
        assert not hub.uses_plugin("other")
        hub.checking = None
        assert not hub.has_work()
    finally:
        queue.shutdown()


def test_the_run_bridge_flags_a_check_in_flight(plugins_set: PluginsSet) -> None:
    ps = plugins_set
    queue, _ = ready(ps)
    try:
        hub = ps.rs.base.bench.hub
        gate = threading.Event()
        control = ps.rs.controls.control
        real = control.form

        def held(request: Any) -> Any:
            assert gate.wait(30)
            return real(request)

        control.form = held
        ps.rs.run._check.recheck()
        until(lambda: hub.checking is not None, what="the check flag")
        ps.plugins.hide(ps.item("plug")["path"], True)
        assert ps.seen[-1] == ("in-use", "plug")
        gate.set()
        until(lambda: hub.checking is None, what="the check to end")
    finally:
        queue.shutdown()


# --- item 3: a reread that had to wait is made when the hub goes idle -------------------------


def test_a_folder_added_during_a_run_is_read_when_the_run_ends(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    queue, _ = ready(ps)
    try:
        hub = ps.rs.base.bench.hub
        use(ps.rs, "plug:mod:exp")
        first = ps.rs.controls.control
        make_plugin(tmp_path / "extra", "extra")
        ps.plugins.addFolder(str(tmp_path / "extra"))
        assert ps.rs.controls.control is first  # not replaced: a run goes
        ps.rs.controls.control.show(busy=False, state="done", request=None)
        until(lambda: ps.rs.controls.control is not first, what="the control replaced")
        assert str(tmp_path / "extra") in [str(f) for f in hub._folders]
    finally:
        queue.shutdown()


def test_a_folder_added_during_a_check_is_read_when_the_check_ends(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    """The check's end is the hub going idle too: with nothing else to come (no run, no queue),
    the reread that waited on it would otherwise never be made."""
    ps = plugins_set
    queue, _ = ready(ps)
    gate = threading.Event()
    try:
        hub = ps.rs.base.bench.hub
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


# --- item 11: the bench's own instruments ----------------------------------------------------


def test_a_plugin_whose_driver_the_bench_runs_is_in_use(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    queue, _ = ready(ps)
    try:
        live = ps.rs.live.live
        running = _instrument("smu1", "plug:sim:Meter")
        live.current = blank_view(instruments=(running,))
        path, hub = ps.item("plug")["path"], ps.rs.base.bench.hub
        for slot, args in (
            (ps.plugins.update, ()),
            (ps.plugins.prepare, ()),
            (ps.plugins.remove, ()),
            (ps.plugins.forget, ()),
            (ps.plugins.hide, (True,)),
        ):
            until(lambda: hub.checking is None, what="the form check to end")
            slot(path, *args)
            assert ps.seen[-1] == ("in-use", "bench:plug")
        live.current = blank_view(
            instruments=(replace(running, state="not connected"),)
        )
        until(lambda: hub.checking is None, what="the form check to end")
        ps.plugins.hide(path, True)
        assert ps.done[-1][0] == "hide"
    finally:
        queue.shutdown()


# --- item 8: remove is a job; the use is asked again right before the folder moves -----------


def _clone(ps: PluginsSet, name: str = "delta") -> Path:
    folder = make_plugin(ps.settings / "plugins" / name, name)
    sources._write(
        ps.settings, [Source("git", folder, "https://example.org/d.git", "")]
    )
    ps.plugins.refresh()
    return folder


def test_remove_moves_files_off_the_window_thread(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    folder = _clone(ps)
    threads: list[str] = []

    def fake(path: Path) -> tuple[bool, str]:
        threads.append(threading.current_thread().name)
        return True, ""

    monkeypatch.setattr(trash, "move_to_trash", fake)
    busy: list[bool] = []
    ps.plugins.busyChanged.connect(lambda: busy.append(ps.plugins.busy))
    ps.plugins.remove(str(folder))
    assert ps.plugins.busy  # the slot returned, the job is out
    ps.settle()
    assert threads and threads[0].startswith("nanoapp-run-")
    assert threads[0] != threading.current_thread().name
    assert busy == [True, False]
    assert ps.done == [("remove", str(folder))]


def test_remove_asks_again_whether_the_plugin_is_in_use_when_the_job_runs(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    folder = _clone(ps)
    moved: list[Path] = []
    monkeypatch.setattr(
        trash, "move_to_trash", lambda path: (moved.append(path), (True, ""))[1]
    )
    hub = ps.rs.base.bench.hub
    asked = iter(
        [False, True]
    )  # free when the slot asks, used by the time the job asks
    monkeypatch.setattr(hub, "uses_plugin", lambda name: next(asked))
    ps.plugins.remove(str(folder))
    ps.settle()
    assert ps.seen[-1] == ("in-use", "delta")
    assert moved == [] and folder.is_dir()


# --- item 9: an add cut short leaves nothing behind --------------------------------------------


def test_the_leftovers_of_a_cut_short_add_are_removed_when_the_bridge_starts(
    plugins_set: PluginsSet,
) -> None:
    from nanoapp.bridges.plugins import Plugins

    ps = plugins_set
    half = ps.settings / "plugins" / ".incoming" / "tmpabc" / "clone" / ".git"
    half.mkdir(parents=True)
    (half / "pack").write_text("x")
    (half / "pack").chmod(0o444)
    kept = make_plugin(ps.settings / "plugins" / "kept", "kept")
    rs = ps.rs
    Plugins(rs.base.context, rs.base.bench, rs.experiments).release()
    assert not (ps.settings / "plugins" / ".incoming").exists()
    assert kept.is_dir()  # only .incoming is touched


def test_a_linked_incoming_folder_is_not_followed(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    from nanoapp.bridges.plugins import clear_incoming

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
