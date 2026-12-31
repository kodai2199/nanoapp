"""The Experiments and Run bridges on the real core: the simulated source meter, off-screen (M6 step 8a)."""

import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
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
    instruments = rs.base.instruments
    until(
        lambda: instruments.active and rs.base.instruments.hub.control is not None,
        what="the instruments",
    )
    until(lambda: rs.experiments.offers, what="the offers")
    if limits:
        instruments.addInstrument("smu1", "sim-source-meter", "SIM::1")
        until(lambda: instruments.todo["code"] == "connect", what="the next step")
        instruments.setChannelLabel(
            "smu1", "a", "gate"
        )  # the experiment finds its roles by label
        instruments.setChannelLabel("smu1", "b", "drain")
        rs.experiments.open(REF)  # opening it binds its roles, which connects the meter
        until(
            lambda: instruments.instruments[0]["state"] == "connected",
            what="the connection",
        )
        for channel in ("a", "b"):
            for limit, text in LIMITS.items():
                instruments.setChannelLimit("smu1", channel, limit, text)
        until(lambda: instruments.ready, what="ready")
        until(
            lambda: next(o for o in rs.experiments.offers if o["ref"] == REF)[
                "canStart"
            ],
            what="startable",
        )
    return instruments


def fill(rs: RunSet, **values: str) -> None:
    for name, value in values.items():
        rs.run.setValue(name, value)
    rs.run.confirmConnections()
    until(lambda: rs.run.canStart and rs.run.confirmed, what="the form checked")


def test_a_run_from_the_form_to_the_record_with_exports_following_the_settings(
    run_set: RunSet, worker_token: str
) -> None:
    instruments = rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.base.settings.exportPng = False
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    assert run_set.run.plots == []
    fill(run_set, start="0", stop="1", step="0.5")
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
    assert ended == ["done"]
    assert (
        run.view["state"] == "done"
        and run.view["points"] == 3
        and run.view["safe"] is True
    )
    exported = [e["kind"] for e in run.view["exported"]]
    assert exported == ["csv"], run.log  # png is off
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
    assert instruments.active
    run_set.base.shell.leaveProject()
    until(lambda: not instruments.active, what="left")
    assert gone(pids)


def test_a_start_after_the_project_was_renamed_elsewhere_makes_no_folder(
    run_set: RunSet, worker_token: str
) -> None:
    """Another window renamed it: the run would be saved where nobody looks."""
    rig(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="1", step="0.5")
    until(lambda: run_set.run.canStart, what="Start")
    shell = run_set.base.shell
    project = shell.current_user().folder / shell.project
    project.rename(project.with_name("Renamed elsewhere"))
    refusals = collect_refusals(run_set.run.refusedProblem)
    run_set.run.start()
    until(lambda: refusals and not run_set.run.view["busy"], what="the refusal")
    assert refusals[0][:2] == ("start", "save-folder")
    assert not project.exists()
    shell.leaveProject()
    until(lambda: not run_set.base.instruments.active, what="left")


def test_a_run_is_told_ended_only_with_its_exports_in_the_view(
    run_set: RunSet, worker_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The exports may be over just after the window read "exporting": the ending waits for them."""
    rig(run_set)
    run_set.base.settings.exportPng = False
    run = run_set.run
    fill(run_set, start="0", stop="1", step="0.5")
    told: list[list[str]] = []
    run.ended.connect(lambda _: told.append([e["kind"] for e in run.view["exported"]]))
    over = threading.Event()
    control = run_set.base.instruments.hub.control
    control.on_ended(lambda _: over.set())
    read = control.view

    def late() -> Any:
        view = read()
        if view.exporting:
            assert over.wait(30)  # the exports end between this reading and its showing
        return view

    monkeypatch.setattr(control, "view", late)
    run.start()
    until(lambda: told, timeout=60, what="the ending")
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.base.shell.leaveProject()
    until(lambda: gone(pids), what="the workers gone")
    assert told == [["csv"]]
