"""Leaving a project during a real run, off-screen on the simulated source meter (M6 step 8b)."""

from __future__ import annotations

import json
from pathlib import Path

from tests.bridges_support import gone, until
from tests.run_support import collect_refusals, RunSet, collect_pairs
from tests.bridges.test_bridges_run_real import REF, fill, rig

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_leaving_during_a_run_stops_it_zeroes_and_leaves_no_worker(
    run_set: RunSet, worker_token: str
) -> None:
    instruments = rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run = run_set.run
    run_set.experiments.open(REF)
    until(lambda: run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="5", step="0.001")
    ended: list[str] = []
    results: list[
        dict
    ] = []  # the project's end clears the result: read it as the run ends
    run.ended.connect(ended.append)
    run.ended.connect(lambda _state: results.append(dict(run.view)))
    refused = collect_refusals(run.refusedProblem)
    instruments_refused = collect_refusals(instruments.refusedProblem)
    left = collect_pairs(instruments.left, 0)
    run.start()
    until(
        lambda: run.view["state"] == "running" and run.view["points"] > 0,
        timeout=60,
        what="points",
    )
    folder = Path(run.view["folder"])
    run_set.base.shell.leaveProject()
    assert run.leaving == "asking" and run.leaveFacts["running"] is True
    assert run.leaveFacts["waiting"] == 0 and run_set.base.shell.project != ""
    run.leaveConfirm()
    until(lambda: ended, timeout=60, what="the run's end")
    until(
        lambda: run_set.base.shell.project == "" and not instruments.active,
        timeout=60,
        what="the project left",
    )
    assert not refused and not instruments_refused, (refused, instruments_refused)
    assert ended == ["stopped"] and run.leaving == ""
    assert results[0]["state"] == "stopped" and results[0]["safe"] is True
    assert instruments.notSafe == [] and not instruments.stuck and left
    record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert record["state"] == "stopped"
    assert (
        record["source"]["instruments"]["safe"] is True
        and not record["source"]["instruments"]["not_safe"]
    )
    assert gone(pids)
    assert run_set.base.context.active_runs() == []
