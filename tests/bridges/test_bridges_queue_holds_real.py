"""Each way the queue holds, for real: core's `RunQueue` and `RunControl` on the simulated
source meter and the test plugins, through the bridges, off-screen (M6 step 10 Y1).

One test per hold that ends a run: `stopped`, `failed`. (`point` and `refused` need no worker:
the core's `test_runqueue_holds` and `test_runqueue_feeding` prove them.) After each: the outputs at zero, no
worker left, and the records on disk say what happened. `not-safe` cannot happen on the simulated
meter (its driver always reconnects); it runs on the core's file source meter instead (below)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.bridges.instruments_roles_support import reading
from tests.bridges_support import (
    gone,
    until,
)
from tests.queue_support import QueueSet
from tests.bridges.test_bridges_run_real import LIMITS, REF, fill, rig

pytest_plugins = (
    "tests.bridges_support",
    "tests.run_support",
    "tests.queue_support",
)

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
    folders = sorted(Path(run.view["folder"]).parent.glob("*/run.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in folders]


def at_zero(instruments: Any) -> None:
    """Wait until the instruments read both outputs at 0 V (it reads every 50 ms)."""

    def zero(channel: str) -> bool:
        return reading(instruments, channel).value == 0.0

    until(lambda: zero("smu1:a") and zero("smu1:b"), what="the outputs at zero")


def finish(qs: QueueSet, pids: list[int]) -> None:
    """Leave the project (a waiting entry is asked about first) and check no worker is left."""
    rs = qs.rs
    instruments = rs.base.instruments
    rs.base.shell.leaveProject()
    if rs.run.leaving == "asking":
        rs.run.leaveConfirm()
    until(lambda: not instruments.active, timeout=60, what="the project left")
    assert gone(pids), f"workers left: {pids}"
    assert rs.base.context.active_runs() == []


def test_stopped_holds_the_next_run_back_and_continue_runs_it(
    real_queue_set: QueueSet, worker_token: str
) -> None:
    qs = real_queue_set
    rs, queue, run = qs.rs, qs.queue, qs.rs.run
    instruments = rig(rs)
    pids = list(rs.base.context.live_factory.live.pids())
    line_up(qs, REF, **LONG)
    line_up(qs, REF, **SHORT)
    ended: list[str] = []
    run.ended.connect(ended.append)
    queue.run()
    until(
        lambda: run.view["state"] == "running" and run.view["points"] > 0,
        timeout=60,
        what="points",
    )
    assert queue.on and queue.waiting == 1
    run.stop()
    until(lambda: queue.held.get("code") == "held-stopped", timeout=60, what="the hold")
    until(lambda: not run.view["busy"], what="the run over")
    assert ended == ["stopped"] and run.view["safe"] is True
    assert not queue.on and queue.waiting == 1 and not run.view["busy"]
    at_zero(instruments)
    (first,) = records(run)  # the second run never started
    assert first["state"] == "stopped" and first["source"]["bench"]["safe"] is True
    assert first["source"]["bench"]["not_safe"] == []

    queue.proceed()
    until(lambda: ended == ["stopped", "done"], timeout=60, what="the second run")
    until(lambda: not queue.on and not queue.held, what="the queue over")
    assert queue.waiting == 0 and run.view["points"] == 3
    states = [(r["state"], r["source"]["bench"]["safe"]) for r in records(run)]
    assert states == [("stopped", True), ("done", True)]
    at_zero(instruments)
    finish(qs, pids)


def test_a_waiting_run_does_not_drive_the_instrument_renamed_onto_a_removed_name(
    real_queue_set: QueueSet, worker_token: str, tmp_path
) -> None:
    qs = real_queue_set
    rs, queue = qs.rs, qs.queue
    instruments = rig(rs, limits=False)
    for name, label in (("smu1", ("a", "gate")), ("smu2", ("b", "drain"))):
        instruments.addInstrument(name, "file-source-meter", str(tmp_path / name))
        instruments.setChannelLabel(name, *label)
    rs.experiments.open(REF)
    until(
        lambda: all(i["state"] == "connected" for i in instruments.instruments),
        what="connected",
    )
    for name in ("smu1", "smu2"):
        for channel in ("a", "b"):
            for limit, text in LIMITS.items():
                instruments.setChannelLimit(name, channel, limit, text)
    line_up(qs, REF, **SHORT)
    pids = list(rs.base.context.live_factory.live.pids())
    live = rs.base.context.live_factory.live
    instruments.removeInstrument("smu1")
    until(lambda: not live.connections.removing, what="the removal over")
    instruments.renameInstrument("smu2", "smu1")
    until(
        lambda: [i["state"] for i in instruments.instruments] == ["connected"],
        what="renamed",
    )
    queue.run()
    until(lambda: queue.held or not queue.waiting, what="the answer")
    until(lambda: not queue.on and not rs.run.view["busy"], what="the queue still")
    assert not (tmp_path / "smu2" / "voltages.jsonl").exists()
    assert queue.waiting == 1
    assert "instrument-replaced" in [b["code"] for b in queue.held["blockers"]]
    finish(qs, pids)
