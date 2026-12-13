"""The Experiments and Run bridges on the real core: the simulated source meter, off-screen (M6 step 8a)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

from core_support import live as core_live
from nanoapp_core.runcontrol import RunControl
from nanoapp_core.runner import RunSettings

from tests.bridges_support import enter_project, gone, real_factory, until
from tests.run_support import collect_refusals, RunSet

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "scenarios:scenarios:tagged"
LIMITS = {"max_voltage": "10", "max_step": "0.5", "step_delay": "0.01"}


def real_control(live: Any, folders: Any, **kwargs: Any) -> RunControl:
    """The core's control on the test plugins, with an offline environment."""
    return RunControl(
        live,
        [core_live.REPO / "plugins", core_live.PLUGINS],
        settings=RunSettings(env=core_live.ENV),
        **kwargs,
    )


def rig(rs: RunSet, limits: bool = True) -> Any:
    """Open a project on the simulated source meter with roles gate/drain bound (limits set)."""
    context = rs.base.context
    context.settings = replace(context.settings, simulated=True)
    context.live_factory = real_factory()
    context.control_factory = real_control
    enter_project(rs.base)
    bench = rs.base.bench
    until(
        lambda: bench.active and rs.base.bench.hub.control is not None, what="the bench"
    )
    until(lambda: rs.experiments.offers, what="the offers")
    if limits:
        bench.addInstrument("smu1", "sim-source-meter", "SIM::1")
        until(lambda: bench.todo["code"] == "choose-channel", what="the next step")
        bench.bind("gate", "smu1:a")
        bench.bind("drain", "smu1:b")
        until(
            lambda: bench.instruments[0]["state"] == "connected", what="the connection"
        )
        for name in ("gate", "drain"):
            for limit, text in LIMITS.items():
                bench.setLimit(name, limit, text)
        until(lambda: bench.ready, what="ready")
        until(
            lambda: next(o for o in rs.experiments.offers if o["ref"] == REF)[
                "canStart"
            ],
            what="startable",
        )
    return bench


def fill(rs: RunSet, **values: str) -> None:
    for name, value in values.items():
        rs.run.setValue(name, value)
    until(lambda: rs.run.canStart, what="the form checked")


def test_a_start_the_bench_cannot_take_is_refused_with_its_blocker(
    run_set: RunSet, worker_token: str
) -> None:
    rig(run_set, limits=False)
    (offer,) = [o for o in run_set.experiments.offers if o["ref"] == REF]
    assert not offer["canStart"] and offer["blocker"]["code"] == "missing-role"
    run_set.experiments.open(REF)
    until(
        lambda: run_set.run.blocker.get("code") == "missing-role",
        what="the form's blocker",
    )
    assert not run_set.run.canStart
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.start()
    until(lambda: seen, what="the refusal")
    assert seen[0][:2] == ("start", "missing-role") and isinstance(seen[0][2], dict)
    assert not run_set.run.view["busy"] and not run_set.run.locked
    run_set.base.shell.leaveProject()  # the form's worker goes with the control
    until(lambda: not run_set.base.bench.active, what="left")


def test_a_run_from_the_form_to_the_record_with_exports_following_the_settings(
    run_set: RunSet, worker_token: str
) -> None:
    bench = rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.base.settings.exportPng = False
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    assert run_set.run.plots == []
    fill(run_set, start="0", stop="1", step="0.5")
    states: list[str] = []
    run_set.run.viewChanged.connect(lambda: states.append(run_set.run.view["state"]))
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    run_set.run.setName("real")
    until(lambda: "real" in run_set.run.folderName, what="the name")
    refusals = collect_refusals(run_set.run.refusedProblem)
    run_set.run.start()
    until(
        lambda: ended or refusals,
        timeout=60,
        what=f"the ending ({run_set.run.view['state']})",
    )
    assert not refusals, refusals
    until(
        lambda: ended,
        timeout=60,
        what=f"the ending ({run_set.run.view})",
    )

    run = run_set.run
    # a three-point run may be over before the GUI thread looks: "running" can be missed, but the
    # states seen keep the run's order and end in "done"
    order = ["starting", "running", "making safe", "done"]
    assert ended == ["done"] and states[-1] == "done"
    assert all(s in order for s in states)
    assert [order.index(s) for s in states] == sorted(order.index(s) for s in states)
    assert (
        run.view["state"] == "done"
        and run.view["points"] == 3
        and run.view["safe"] is True
    )
    assert [e["kind"] for e in run.view["exported"]] == ["csv"]  # png is off
    assert (
        run.view["points"] == 3
        and run.view["simulated"]
        and run.usedRoles == ["gate", "drain"]
    )
    assert run.plots and run.plots[0]["feed"].count == 3
    folder = Path(run.view["folder"])
    assert (folder / "run.json").exists() and (folder / "exports").is_dir()
    assert not run.locked and not run.view["busy"]
    until(
        lambda: any(folder.name in str(r) for r in run_set.runs.rows),
        what="Runs lists it",
    )
    until(lambda: run_set.experiments.lastUsed == REF, what="last used")
    assert bench.active
    run_set.base.shell.leaveProject()
    until(lambda: not bench.active, what="left")
    assert gone(pids)


def test_pause_resume_and_stop_on_a_long_run(
    run_set: RunSet, worker_token: str
) -> None:
    rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="5", step="0.001")
    refused = collect_refusals(run_set.run.refusedProblem)
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    run_set.run.start()
    until(
        lambda: (
            run_set.run.view["state"] == "running" and run_set.run.view["points"] > 0
        ),
        timeout=60,
        what="points",
    )
    assert (
        run_set.run.view["busy"]
        and run_set.run.locked
        and run_set.base.context.active_runs()
    )
    run_set.run.pause()
    until(lambda: run_set.run.view["state"] == "paused", what="paused")
    held = run_set.run.view["points"]
    run_set.run.resume()
    until(
        lambda: (
            run_set.run.view["state"] == "running" and run_set.run.view["points"] > held
        ),
        what="resumed",
    )
    run_set.run.start()  # a second start while one goes: the core says run-active
    until(lambda: refused, what="the refusal")
    assert refused[0][:2] == ("start", "run-active") and isinstance(refused[0][2], dict)
    run_set.run.stop()
    until(lambda: ended, timeout=60, what="the ending")
    assert (
        ended == ["stopped"]
        and run_set.run.view["state"] == "stopped"
        and run_set.run.view["safe"] is True
    )
    assert not run_set.run.view["busy"] and run_set.base.context.active_runs() == []
    run_set.base.shell.leaveProject()
    until(lambda: not run_set.base.bench.active, what="left")
    assert gone(pids)
