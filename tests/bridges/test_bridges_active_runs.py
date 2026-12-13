"""`active_runs()` names the run from its start through its ending, and `Runs` never rewrites it
(M6 step 8 fix Y2). Fakes for the hub's answer, then a real run on the simulated source meter."""

from __future__ import annotations

import threading
from pathlib import Path

from nanoapp_core.store import read_json
from tests.bridges_support import gone, until
from tests.run_support import RunSet, collect_pairs, collect_refusals, open_project
from tools.fakes.run import make_view
from tests.bridges.test_bridges_run_real import REF, fill, rig

pytest_plugins = ("tests.bridges_support", "tests.run_support")

FOLDER = Path("/data/u/g/r1")


def _going(control, **more) -> None:
    control.current = make_view(
        busy=True, state="running", run="r1", started=1.0, folder=FOLDER, **more
    )


def test_active_runs_names_the_folder_while_the_run_goes_and_nothing_after(
    run_set: RunSet,
) -> None:
    control = open_project(run_set)
    hub = run_set.base.bench.hub
    assert hub.active_runs() == []
    _going(control)
    assert hub.active_runs() == [FOLDER]
    control.current = make_view(state="done", started=1.0, folder=FOLDER, busy=False)
    assert hub.active_runs() == []


def test_a_run_whose_folder_is_not_known_yet_makes_every_folder_active(
    run_set: RunSet,
) -> None:
    control = open_project(run_set)
    hub = run_set.base.bench.hub
    control.current = make_view(busy=True, state="starting", started=1.0)
    found = hub.active_runs()
    assert found and Path("/any/where/r9") in found and Path("/other") in found


def test_the_run_stays_active_while_the_closing_waits_for_its_ending(
    run_set: RunSet,
) -> None:
    control = open_project(run_set)
    hub = run_set.base.bench.hub
    _going(control)
    gate = threading.Event()
    control.close_gate = gate
    step = hub.closing()  # the hub lets go of the control here, the run still ends
    assert hub.control is None
    job = threading.Thread(target=step)
    job.start()
    try:
        until(lambda: control.called("close"), what="the ending begun")
        assert hub.active_runs() == [FOLDER]
    finally:
        gate.set()
        job.join(10)
    assert not job.is_alive()
    assert hub.active_runs() == [FOLDER]  # closed, but the control still says busy
    control.current = make_view(state="done", started=1.0, folder=FOLDER, busy=False)
    assert hub.active_runs() == []  # what the core's control says once the run ended


def test_a_real_run_going_is_shown_read_only_by_runs_and_ends_done(
    run_set: RunSet, worker_token: str
) -> None:
    rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="5", step="0.001")
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    run_set.run.start()
    until(
        lambda: (
            run_set.run.view["state"] == "running"
            and run_set.run.view["points"] > 0
            and run_set.run.view["folder"]
        ),
        timeout=60,
        what="points",
    )
    folder = Path(run_set.run.view["folder"])
    assert run_set.base.context.active_runs() == [folder]
    runs = run_set.runs
    until(lambda: not runs.loading, what="the list")
    record = (folder / "run.json").read_bytes()
    refused = collect_refusals(runs.refusedProblem)
    done = collect_pairs(runs.done, 2)
    runs.open(str(folder))
    until(lambda: done, timeout=60, what="the run opened")
    assert runs.opened["folder"] == str(folder)
    assert (folder / "run.json").read_bytes() == record  # Runs rewrote nothing
    assert read_json(folder / "run.json")["state"] == "running"
    refused.clear()
    runs.setNotes("mine")
    runs.trash(str(folder))
    runs.export("csv")
    until(lambda: len(refused) >= 3, what="the refusals")
    assert [r[:2] for r in refused] == [
        ("setNotes", "in-run"),
        ("trash", "in-run"),
        ("export", "in-run"),
    ]
    assert not (folder / "exports" / "run.csv").exists()
    assert (folder / "run.json").read_bytes() == record
    run_set.run.stop()
    until(lambda: ended, timeout=60, what="the ending")
    assert ended == ["stopped"]
    assert read_json(folder / "run.json")["state"] == "stopped"
    assert run_set.base.context.active_runs() == []
    run_set.base.shell.leaveProject()
    until(lambda: not run_set.base.bench.active, what="left")
    assert gone(pids)
