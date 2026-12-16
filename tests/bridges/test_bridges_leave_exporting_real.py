"""Leaving the project while a run's exports are still being written, on the real core and the
simulated source meter, off-screen (M6 step 10 Y2). The writer is slowed at the core's seam
(`export.after_run`, as in core `test_runcontrol_stop_and_ending.py` section 4)."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import runcontrol, table

from tests.bridges_support import gone, until
from tests.run_support import RunSet
from tests.bridges.test_bridges_run_real import REF, fill, rig

pytest_plugins = ("tests.bridges_support", "tests.run_support")

GRACE = (
    0.4  # the core's wait for the exports once the loan is back, shortened for the test
)
WINDOW = 1.0  # what the window's own thread may spend in `leaveProject`


def test_leaving_while_the_exports_are_written_does_not_wait_for_them_and_loses_none(
    run_set: RunSet, worker_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, begun = threading.Event(), threading.Event()
    real = runcontrol.export.after_run

    def slow(folder: Path, kinds: list[str]) -> object:
        begun.set()
        assert gate.wait(60), "the test never let the writer go"
        return real(folder, kinds)

    monkeypatch.setattr(runcontrol.export, "after_run", slow)
    monkeypatch.setattr(runcontrol, "_OVER_GRACE", GRACE)
    instruments = rig(run_set)
    shell, run = run_set.base.shell, run_set.run
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.base.settings.exportPng = False
    run_set.experiments.open(REF)
    until(lambda: run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="1", step="0.5")
    run.start()
    until(
        lambda: begun.is_set() and run.view["state"] == "done" and not run.view["busy"],
        timeout=60,
        what="the run over, its exports begun",
    )
    assert run.view["exporting"] is True and run.view["exported"] == []
    folder = Path(run.view["folder"])

    began = time.monotonic()
    shell.leaveProject()
    assert time.monotonic() - began < WINDOW  # the window's thread did not wait
    until(lambda: not instruments.active, timeout=30, what="the project left")
    assert time.monotonic() - began < 20 and shell.project == ""
    assert (
        not gate.is_set()
    )  # it left with the writer still held: it did not wait for it
    assert gone(pids), f"workers left: {pids}"
    assert run_set.base.context.active_runs() == []

    # the record is whole already; the exports finish in the background and are not dropped
    record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert record["state"] == "done" and record["source"]["instruments"]["safe"] is True
    assert (
        record["source"]["instruments"]["not_safe"] == []
        and not (folder / "points.jsonl").exists()
    )
    assert not list((folder / "exports").glob("*.csv"))
    gate.set()
    until(
        lambda: list((folder / "exports").glob("*.csv")), timeout=30, what="the export"
    )
    (written,) = (folder / "exports").glob("*.csv")
    assert written.stat().st_size > 0
    assert len(table.open_run(folder).table().to_pylist()) == 3
    assert run_set.base.context.active_runs() == []
