"""A bridge the app let go: its actions do nothing, and a job that outlives its join still ends;
the notes typed reach the disk when the app quits without the window's own close."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import nanoapp.bridges.base as base
import pytest
from nanoapp_core.table import open_run
from nanoapp.app import _delete_bridges
from nanoapp.bridges.compare import Compare
from tests.bridges_support import settle
from tests.harness.compare import compare_run
from tests.run_support import RunSet, open_project

pytest_plugins = (
    "tests.bridges_support",
    "tests.run_support",
    "tests.runs_support",
    "tests.plugins_support",
)


class Late:
    """The jobs launched from now wait, not yet begun, until `end()`; their errors are kept."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.gate = threading.Event()
        self.errors: list[BaseException] = []
        self.threads: list[threading.Thread] = []
        real = base._run_launch

        def late(relay: Any, job: Any) -> None:
            self.threads.append(threading.current_thread())
            self.gate.wait(30)
            real(relay, job)
            if job.error is not None:
                self.errors.append(job.error)

        monkeypatch.setattr(base, "_run_launch", late)
        monkeypatch.setattr(base, "JOIN_WAIT", 0.05)

    def end(self) -> None:
        assert self.threads
        self.gate.set()
        for thread in self.threads:
            thread.join(10)
        settle()


def test_a_deleted_bridge_does_no_action(rig, capfd, caplog) -> None:
    project = rig()
    runs = project.runs
    runs.shutdown()
    _delete_bridges([runs])
    capfd.readouterr()
    caplog.clear()
    assert runs.exportList("csv") is None
    assert capfd.readouterr().err == "" and caplog.records == []


def test_the_experiments_read_that_outlives_the_join_ends_well(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_project(run_set)
    late = Late(monkeypatch)
    experiments = run_set.experiments
    experiments.reload()
    experiments.shutdown()
    run_set.base.instruments.shutdown()
    _delete_bridges([experiments, run_set.base.instruments])
    late.end()
    assert late.errors == []


def test_the_compare_read_that_outlives_the_join_ends_well(
    rig: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    folders = [str(compare_run(project.project / name, name)) for name in ("a", "b")]
    compare = Compare(project.bridges.context, project.bridges.shell)
    late = Late(monkeypatch)
    compare.open(folders)
    compare.shutdown()
    _delete_bridges([compare])
    late.end()
    assert late.errors == []


def test_a_plugin_job_that_outlives_the_join_may_drop_nothing(plugins_set) -> None:
    plugins = plugins_set.plugins
    plugins.shutdown()
    _delete_bridges([plugins])
    assert plugins._needed("any") == "plugins-busy"


def noted(rig: Callable[..., Any]) -> tuple[Any, Any]:
    project = rig()
    folder = project.run("a")
    project.reload()
    return project.runs, folder


@pytest.mark.parametrize("after", [False, True], ids=["before", "as the window goes"])
def test_the_newest_notes_reach_the_disk_with_a_write_out(rig, held, after) -> None:
    runs, folder = noted(rig)
    gate = held("set_notes")
    runs.setNotes(str(folder), "first words")
    assert gate.started.wait(10)
    if not after:  # held behind the write that is out
        runs.setNotes(str(folder), "typed last", "first words")
    threading.Timer(0.3, gate.let_go).start()  # a slow disk, within the limit
    runs.shutdown()
    if after:  # the box with the focus says it as the window goes
        runs.setNotes(str(folder), "typed last", "first words")
    assert open_run(folder).record["notes"] == "typed last"


def test_notes_said_as_the_window_goes_are_waited_for(rig, held) -> None:
    runs, folder = noted(rig)
    runs.shutdown()
    gate = held("set_notes")
    threading.Timer(0.3, gate.let_go).start()
    runs.setNotes(str(folder), "typed last")
    assert open_run(folder).record["notes"] == "typed last"


@pytest.mark.parametrize("out", [False, True], ids=["said late", "a write out"])
def test_notes_a_disk_does_not_take_in_time_are_logged_with_their_run(
    rig, held, out, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    runs, folder = noted(rig)
    monkeypatch.setattr(base, "JOIN_WAIT", 0.05)
    gate = held("set_notes")
    if out:
        runs.setNotes(str(folder), "first words")
        assert gate.started.wait(10)
    runs.shutdown()
    if not out:
        runs.setNotes(str(folder), "typed last")
    lost = [r.getMessage() for r in caplog.records if "not saved" in r.getMessage()]
    assert len(lost) == 1 and str(folder) in lost[0]
