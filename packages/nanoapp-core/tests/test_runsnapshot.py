"""The snapshot of a run: made from the model's slot, nothing copied from it.

Pure: no thread, no worker. The words of the states are the user's (`specs/words.html`)."""

from __future__ import annotations

import json
from pathlib import Path

from nanoapp_core import runstate as rs
from nanoapp_core.runcontrol import Request
from nanoapp_core.runsnapshot import RunSnapshot, snapshot
from nanoapp_core.runstate import Machine, transition
from nanoapp_sdk.problem import Problem


def apply(machine: Machine, *events):
    for event in events:
        machine, _ = transition(machine, event)
    return machine


def showing(*events):
    shown = rs.Shown(request=Request("sweep", {}), title="Sweep", plugin="curves")
    return apply(Machine(), rs.StartRequested(), rs.ControlBegan(shown), *events).slot


def result(**fields):
    base = dict(
        run="r1", state=rs.RunState.DONE, error=None, error_detail=None, safe=True,
        not_safe=(),
    )  # fmt: skip
    return rs.RunResult(**{**base, **fields})


def test_nothing_shown_is_idle():
    assert snapshot(Machine().slot, 5.0) == RunSnapshot()
    assert RunSnapshot().state == "idle"


def test_a_start_in_its_checks_is_starting_and_has_no_run():
    snap = snapshot(showing(), 5.0)
    assert (snap.state, snap.run, snap.experiment, snap.plugin) == (
        "starting", None, "sweep", "curves",
    )  # fmt: skip


def test_the_run_facts_come_from_the_model_as_the_events_told_them():
    slot = showing(
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.Observed("r1", "points", 3),
        rs.Observed("r1", "progress", (2, 9)),
        rs.Observed("r1", "folder", Path("/tmp/run")),
        rs.Observed("r1", "layout", {"columns": ["x"], "plots": []}),
    )
    snap = snapshot(slot, 5.0)
    assert (snap.state, snap.run, snap.points, snap.done, snap.total) == (
        "running", "r1", 3, 2, 9,
    )  # fmt: skip
    assert snap.folder == Path("/tmp/run") and snap.layout == {
        "columns": ["x"], "plots": [],
    }  # fmt: skip


def test_the_final_points_are_what_the_record_kept_and_the_state_is_the_outcome():
    slot = showing(
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.Observed("r1", "points", 3),
        rs.BodyEnded("r1", "stopped"),
        rs.MadeSafe("r1"),
        rs.Ended("r1", result(state=rs.RunState.STOPPED, points=7, folder=Path("/f"))),
    )
    snap = snapshot(slot, 5.0)
    assert (snap.state, snap.points, snap.safe, snap.folder) == (
        "stopped", 7, True, Path("/f"),
    )  # fmt: skip


def test_the_reason_is_the_problem_and_the_json_words_it_once():
    problem = Problem("instrument-in-run", {"instrument": "smu1"})
    slot = showing(
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.BodyEnded("r1", "failed", problem),
        rs.MadeSafe("r1", not_safe=("smu1 is not safe",)),
    )
    snap = snapshot(slot, 5.0)
    assert snap.state == "failed" and snap.error == problem
    said = json.loads(snap.to_json())
    assert said["state"] == "failed" and said["reason"] == problem.to_json()
    assert said["notSafe"] == ["smu1 is not safe"] and said["error"]
    assert "request" not in said


def test_the_controls_verdict_stands_over_a_result_it_could_not_learn():
    slot = showing(
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.BodyEnded("r1", "done"),
        rs.MadeSafe("r1"),
        rs.Annotated({"failed": "the result is lost"}),
    )
    snap = snapshot(slot, 5.0)
    assert (snap.state, snap.safe, snap.error, snap.not_safe) == (
        "failed", False, "the result is lost", ("the result is lost",),
    )  # fmt: skip


def test_a_start_that_lent_but_never_made_a_run_is_failed_with_its_words():
    snap = snapshot(showing(rs.Annotated({"failed": "no folder"})), 5.0)
    assert (snap.state, snap.safe, snap.error) == ("failed", False, "no folder")
