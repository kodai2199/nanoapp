"""Each way the queue holds, for real: core's `RunQueue` and `RunControl` on the simulated
source meter and the test plugins, through the bridges, off-screen (M6 step 10 Y1).

One test per hold: `stopped`, `point`, `refused`, `failed`. After each: the outputs at zero, no
worker left, and the records on disk say what happened. `not-safe` cannot happen on the simulated
meter (its driver always reconnects); it runs on the core's file source meter instead (below)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.bridges_support import (
    core_support,
    enter_project,
    gone,
    real_factory,
    until,
)
from tests.queue_support import QueueSet
from tests.bridges.test_bridges_run_real import LIMITS, REF, fill, real_control, rig

pytest_plugins = (
    "tests.bridges_support",
    "tests.run_support",
    "tests.queue_support",
)

DIVIDES = "scenarios:scenarios:divides"
NEEDS_STAGE = "scenarios:scenarios:needs_stage"
LONG = {"start": "0", "stop": "5", "step": "0.001"}
SHORT = {"start": "0", "stop": "1", "step": "0.5"}


def line_up(qs: QueueSet, ref: str, **fields: str) -> None:
    """Open `ref` in the form, fill it and add it to the end of the queue."""
    rs = qs.rs
    rs.experiments.open(ref)
    until(lambda: rs.run.experiment.get("ref") == ref, what="the form")
    if fields:
        fill(rs, **fields)
    waiting = qs.queue.waiting
    qs.queue.add()
    until(lambda: qs.queue.waiting == waiting + 1, what="the entry waiting")


def records(run: Any) -> list[dict[str, Any]]:
    """Every record on disk beside the last run's, oldest first."""
    folders = sorted(Path(run.folder).parent.glob("*/run.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in folders]


def at_zero(bench: Any) -> None:
    """Wait until the bench reads both outputs at 0 V (it reads every 50 ms)."""

    def zero(name: str) -> bool:
        (role,) = [r for r in bench.roles if r["name"] == name]
        (volts,) = [r for r in role["readings"] if r["name"] == "voltage"]
        return volts["value"] == "0.000"

    until(lambda: zero("gate") and zero("drain"), what="the outputs at zero")


def finish(qs: QueueSet, pids: list[int]) -> None:
    """Leave the project (a waiting entry is asked about first) and check no worker is left."""
    rs = qs.rs
    bench = rs.base.bench
    rs.base.shell.leaveProject()
    if rs.run.leaving == "asking":
        rs.run.leaveConfirm()
    until(lambda: not bench.active, timeout=60, what="the project left")
    assert gone(pids), f"workers left: {pids}"
    assert rs.base.context.active_runs() == []


def test_stopped_holds_the_next_run_back_and_continue_runs_it(
    real_queue_set: QueueSet, worker_token: str
) -> None:
    qs = real_queue_set
    rs, queue, run = qs.rs, qs.queue, qs.rs.run
    bench = rig(rs)
    pids = list(rs.base.context.live_factory.live.pids())
    line_up(qs, REF, **LONG)
    line_up(qs, REF, **SHORT)
    ended: list[str] = []
    run.ended.connect(ended.append)
    queue.run()
    until(lambda: run.state == "running" and run.points > 0, timeout=60, what="points")
    assert queue.on and queue.waiting == 1
    run.stop()
    until(lambda: queue.held == {"code": "stopped"}, timeout=60, what="the hold")
    until(lambda: not run.busy, what="the run over")
    assert ended == ["aborted"] and run.result["safe"] is True
    assert not queue.on and queue.waiting == 1 and not run.busy
    at_zero(bench)
    (first,) = records(run)  # the second run never started
    assert first["state"] == "aborted" and first["source"]["bench"]["safe"] is True
    assert first["source"]["bench"]["not_safe"] == []

    queue.proceed()
    until(lambda: ended == ["aborted", "done"], timeout=60, what="the second run")
    until(lambda: not queue.on and not queue.held, what="the queue over")
    assert queue.waiting == 0 and run.points == 3
    states = [(r["state"], r["source"]["bench"]["safe"]) for r in records(run)]
    assert states == [("aborted", True), ("done", True)]
    at_zero(bench)
    finish(qs, pids)


def test_a_hold_point_holds_the_real_queue_and_continue_goes_on(
    real_queue_set: QueueSet, worker_token: str
) -> None:
    qs = real_queue_set
    rs, queue, run = qs.rs, qs.queue, qs.rs.run
    bench = rig(rs)
    pids = list(rs.base.context.live_factory.live.pids())
    line_up(qs, REF, **SHORT)
    line_up(qs, REF, **SHORT)
    ended: list[str] = []
    run.ended.connect(ended.append)
    second = queue.entries[1]["id"]
    queue.addHold(second)
    until(lambda: len(queue.entries) == 3, what="the hold point")
    assert queue.waiting == 2  # a hold point is no run
    assert [e["kind"] for e in queue.entries] == ["run", "hold", "run"]
    queue.run()
    until(lambda: queue.held == {"code": "point"}, timeout=60, what="the hold")
    until(lambda: not run.busy, what="the run over")
    assert ended == ["done"] and not queue.on and queue.waiting == 1
    at_zero(bench)
    (first,) = records(run)  # the second run waits
    assert (first["state"], first["source"]["bench"]["safe"]) == ("done", True)
    queue.proceed()
    until(lambda: ended == ["done", "done"], timeout=60, what="the second run")
    until(lambda: not queue.on and not queue.held, what="the queue over")
    assert queue.waiting == 0
    assert [(r["state"], r["source"]["bench"]["safe"]) for r in records(run)] == [
        ("done", True)
    ] * 2
    at_zero(bench)
    finish(qs, pids)


def test_refused_holds_an_entry_the_bench_cannot_take_with_its_blocker(
    real_queue_set: QueueSet, worker_token: str
) -> None:
    qs = real_queue_set
    rs, queue, run = qs.rs, qs.queue, qs.rs.run
    bench = rig(rs)
    pids = list(rs.base.context.live_factory.live.pids())
    line_up(qs, REF, **SHORT)
    line_up(qs, NEEDS_STAGE)  # lines up: the core only refuses it at its turn
    ended: list[str] = []
    run.ended.connect(ended.append)
    queue.run()
    until(lambda: queue.held.get("code") == "refused", timeout=60, what="the hold")
    until(lambda: not run.busy, what="the run over")
    held = queue.held
    assert [b["code"] for b in held["blockers"]] == ["missing-role"]
    assert "stage" in held["blockers"][0]["detail"] and held["problems"] == {}
    assert ended == ["done"] and not queue.on and queue.waiting == 1
    at_zero(bench)
    assert [(r["state"], r["source"]["bench"]["safe"]) for r in records(run)] == [
        ("done", True)
    ]

    # Continue looks at the bench again: still refused, and nothing is dropped
    queue.proceed()
    # Continue is a job (`busy` at once): the hold still shown is the old one until the job
    # has looked at the bench again, and an entry removed while the core has it out is not found.
    until(lambda: not queue.busy, what="Continue answered")
    until(lambda: not queue.on and queue.held.get("code") == "refused", what="again")
    assert queue.waiting == 1 and ended == ["done"]
    (entry,) = queue.entries
    queue.remove(entry["id"])
    until(lambda: queue.waiting == 0, what="the entry removed")
    assert len(records(run)) == 1
    finish(qs, pids)


def test_failed_holds_after_a_run_that_raised_and_keeps_its_points(
    real_queue_set: QueueSet, worker_token: str
) -> None:
    qs = real_queue_set
    rs, queue, run = qs.rs, qs.queue, qs.rs.run
    bench = rig(rs)
    pids = list(rs.base.context.live_factory.live.pids())
    line_up(qs, DIVIDES)
    line_up(qs, REF, **SHORT)
    ended: list[str] = []
    run.ended.connect(ended.append)
    queue.run()
    until(lambda: queue.held.get("code") == "failed", timeout=60, what="the hold")
    until(lambda: not run.busy, what="the run over")
    assert "ZeroDivisionError" in queue.held["sentence"]
    assert ended == ["failed"] and not queue.on and queue.waiting == 1
    assert run.result["safe"] is True and run.points == 1  # the first point is kept
    at_zero(bench)
    (record,) = records(run)  # the second run never started
    assert (
        record["state"],
        record["source"]["bench"]["safe"],
        record["source"]["bench"]["not_safe"],
    ) == (
        "failed",
        True,
        [],
    )
    assert "ZeroDivisionError" in json.dumps(record)
    finish(qs, pids)


def rig_file_meter(qs: QueueSet, directory: Path) -> Any:
    """Like `rig`, on the core's file source meter `m` (its folder is its address, its flags
    can make it fail): the simulated meter reconnects after any loss, so it is never lost for good."""
    rs = qs.rs
    context = rs.base.context
    context.live_factory = real_factory()
    context.control_factory = real_control
    directory.mkdir()
    enter_project(rs.base)
    bench = rs.base.bench
    until(lambda: bench.active and bench.hub.control is not None, what="the bench")
    until(lambda: rs.experiments.offers, what="the offers")
    bench.addInstrument("m", "file-source-meter", str(directory))
    until(lambda: bench.todo["code"] == "choose-channel", what="the next step")
    bench.bind("gate", "m:a")
    bench.bind("drain", "m:b")
    until(lambda: bench.instruments[0]["state"] == "connected", what="the connection")
    for name in ("gate", "drain"):
        for limit, text in LIMITS.items():
            bench.setLimit(name, limit, text)
    until(lambda: bench.ready, what="ready")
    until(
        lambda: next(o for o in rs.experiments.offers if o["ref"] == REF)["canStart"],
        what="startable",
    )
    return bench


def test_not_safe_holds_when_the_meter_cannot_be_zeroed_and_says_so(
    real_queue_set: QueueSet, worker_token: str, tmp_path: Path
) -> None:
    qs = real_queue_set
    rs, queue, run = qs.rs, qs.queue, qs.rs.run
    directory = tmp_path / "m"
    bench = rig_file_meter(qs, directory)
    pids = list(rs.base.context.live_factory.live.pids())
    line_up(qs, REF, **LONG)
    line_up(qs, REF, **SHORT)
    ended: list[str] = []
    run.ended.connect(ended.append)
    queue.run()
    until(lambda: run.state == "running" and run.points > 0, timeout=60, what="points")
    meter = core_support().filemeter
    meter.set_flags(directory, fail=["set_voltage"])  # nothing can be set now, zero too
    until(lambda: queue.held.get("code") == "not-safe", timeout=60, what="the hold")
    until(lambda: not run.busy, what="the run over")
    assert ended == ["failed"] and not queue.on and queue.waiting == 1
    assert run.result["safe"] is False and len(queue.held["notSafe"]) >= 1
    (record,) = records(run)  # the second run never started
    assert (record["state"], record["source"]["bench"]["safe"]) == ("failed", False)
    assert record["source"]["bench"]["not_safe"] == list(queue.held["notSafe"])
    until(lambda: bench.notSafe, what="the bench tells it")
    meter.set_flags(directory)  # the meter works again: put it right for the exit
    finish(qs, pids)
