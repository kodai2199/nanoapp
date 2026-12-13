"""A run that ended never reads "interrupted" in the Runs lists, whatever the order of what the
app hears: the core says the run is over (no longer active) before the list has read its
record again, and the exports go on after (the reviewer's sampler saw "interrupted" for 1 to
1.5 s at every run's end)."""

from __future__ import annotations


from tests.bridges_support import until
from pathlib import Path

from nanoapp_core.runcontrol import Request
from tests.run_support import RunSet, open_project
from tools.fakes.run import FakeControl

REF = "plug:mod:exp"
REQUEST = Request(REF, {"vds": "0.1"}, "my run", "S", "")


def show(control: FakeControl, **changes: object) -> None:
    base: dict[str, object] = {
        "run": "r1",
        "experiment": REF,
        "title": "Transfer curve",
        "request": REQUEST,
        "started": 100.0,
        "folder": Path("/data/u/g/r1"),
    }
    base.update(changes)
    control.show(**base)


pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.runs_support")


def outcomes(runs) -> list[str]:
    return [row["outcome"] for row in runs.rows]


def test_a_listed_run_that_stops_being_active_is_not_interrupted_until_it_is_read_again(
    rig,
) -> None:
    project = rig()
    folder = project.real("going", state="running", points=3, ended=None)
    project.active.add(folder)
    project.reload()
    until(lambda: project.runs.runCount == 1, what="the latest")
    assert outcomes(project.runs) == ["running"]
    assert [row["outcome"] for row in project.runs.latest] == ["running"]
    project.active.clear()  # the core says the run is over: its record is not read again yet
    project.runs._rebuild_rows()  # whatever rebuilds the rows from what was read
    assert outcomes(project.runs) == ["running"]
    assert [row["outcome"] for row in project.runs.latest] == ["running"]


def test_a_run_never_read_as_going_that_is_not_active_is_interrupted(rig) -> None:
    project = rig()
    project.real("old", state="running", points=3, ended=None)
    project.reload()
    assert outcomes(project.runs) == ["interrupted"]


def test_the_list_is_read_again_when_the_run_is_over_not_only_when_its_exports_are(
    run_set: RunSet,
) -> None:
    """The run's record is whole once the core lets the run go (`busy` false); the exports
    that follow are written in the run's `exports` folder and change no row."""
    control: FakeControl = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the first check")
    reads: list[str] = []
    run_set.runs.reload = lambda: reads.append("reload")  # type: ignore[method-assign]
    show(control, state="running", busy=True)
    until(lambda: run_set.run.state == "running", what="running")
    assert reads == []
    show(control, state="done", busy=False, exporting=True)
    until(lambda: run_set.run.result.get("exporting") is True, what="the exports going")
    assert reads == ["reload"]
    show(control, state="done", busy=False)
    until(lambda: run_set.run.result.get("exporting") is False, what="written")
    assert reads == ["reload", "reload"]
