"""The set-up card and the plan of a run that goes are the run's own, from its first moment, whatever
the form holds and whatever ran before it. Real core and worker, a plugin with a plan."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from core_support import live as core_live
from nanoapp_core import environments
from nanoapp_core.runcontrol import RunControl
from nanoapp_core.runner import RunSettings
from PySide6.QtCore import SIGNAL, QDeadlineTimer, QMetaObject, QObject

from nanoapp.bridges.run.plan import DEBOUNCE_MS
from tests.bridges_support import enter_project, until, worker_token  # noqa: F401
from tests.screens.test_connections_saved_at_confirm import Page
from tests.screens.test_experiment_page_real import LIMITS, make_context

pytest_plugins = ("tests.bridges_support",)

REF = "adv:adv:planned"
SDK = Path(__file__).resolve().parents[2] / "packages" / "nanoapp-sdk"
CODE = """
import time

from nanoapp_sdk import Experiment, Param, Role, experiment, kinds


@experiment(name="Planned", columns={"n": "1"})
class planned(Experiment):
    gate: kinds.SourceMeter = Role()
    drain: kinds.SourceMeter = Role()
    level: float = Param(0.1, unit="V", min=0, max=5)

    def plan(self):
        return {
            "levels": {"drain": [self.level]},
            "seconds": 3.0,
            "points": int(self.level * 1000),
        }

    def measure(self, run):
        self.drain.set_voltage(self.level)
        for n in range(int(self.level * 1000)):
            self.gate.set_voltage(self.level + (n % 2) / 100)
            run.emit(n=n)
            time.sleep(0.02)
"""


def plugins(tmp_path: Path) -> Path:
    folder = tmp_path / "mine" / "adv"
    folder.mkdir(parents=True)
    (folder / "adv.py").write_text(CODE, "utf-8")
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "adv"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["nanoapp-sdk"]\n\n[tool.uv]\npackage = false\n\n'
        f"[tool.uv.sources]\nnanoapp-sdk = {{ path = {json.dumps(str(SDK))}, editable = true }}\n\n"
        '[tool.nanoapp]\nentries = ["adv:planned"]\n',
        "utf-8",
    )
    env = dict(os.environ, UV_OFFLINE="1")
    sync = [sys.executable, "-B", "-m", "nanoapp_sdk", "sync"]
    subprocess.run(sync, cwd=folder, env=env, check=True)
    subprocess.run(["uv", "lock", "--offline"], cwd=folder, env=env, check=True)
    environments.ensure("adv", folder, offline=True, python=sys.executable)
    return folder.parent


@pytest.fixture
def app(start_app, tmp_path: Path, worker_token: str):  # noqa: F811
    """The page of the planned experiment, its two instruments ready, to queue runs from."""
    mine = plugins(tmp_path)
    ctx = make_context(tmp_path)
    ctx.control_factory = lambda live, folders, **kw: RunControl(
        live,
        [core_live.REPO / "plugins", core_live.PLUGINS, mine],
        settings=RunSettings(env=core_live.ENV),
        **kw,
    )
    shown = start_app(context=ctx)
    b = shown.bridges
    enter_project(
        SimpleNamespace(context=ctx, shell=b.shell, users=b.users, projects=b.projects)
    )
    ins, run = b.instruments, b.run
    until(lambda: ins.active and ins.hub.control is not None, what="instruments")
    for name in ("smu1", "smu2"):
        ins.addInstrument(name, "file-source-meter", str(tmp_path / name))
        until(lambda: any(i["name"] == name for i in ins.instruments), what="added")
        ins.connectInstrument(name)
        until(
            lambda: (
                next(i for i in ins.instruments if i["name"] == name)["state"]
                == "connected"
            ),
            what="connected",
            timeout=60,
        )
        for channel in ("a", "b"):
            for limit, text in LIMITS.items():
                ins.setChannelLimit(name, channel, limit, text)
        shown.settle()
    until(lambda: any(o["ref"] == REF for o in b.experiments.offers), what="offer")
    b.shell.setSection("experiments")
    b.experiments.open(REF)
    until(lambda: run.experiment.get("ref") == REF, what="form")
    page = Page(shown)
    yield SimpleNamespace(shown=shown, run=run, queue=b.queue, page=page)
    if run.view["busy"]:
        run.stop()
    until(lambda: not run.view["busy"] and not b.queue.on, what="end", timeout=60)
    b.shell.leaveProject()
    until(lambda: not ins.active, what="left")


def add(a: SimpleNamespace, box: str, level: str, name: str) -> None:
    """Queue a run of `level` on the instrument `box`."""
    run, queue = a.run, a.queue
    run.editConnections()
    run.setPickChannel("gate", 0, f"{box}:a")
    run.setPickChannel("drain", 0, f"{box}:b")
    run.confirmConnections()
    until(lambda: run.confirmed, what="confirmed")
    run.setValue("level", level)
    run.setName(name)
    run.setSample(f"chip of {name}")
    until(lambda: run.canStart and not run.owed(), what="Start", timeout=60)
    waiting = queue.waiting
    queue.add()
    until(
        lambda: queue.waiting == waiting + 1 and not queue.busy,
        what="queued",
        timeout=60,
    )


def test_the_opened_set_up_card_of_a_going_run_shows_what_it_was_started_with(
    app,
) -> None:
    a = app
    add(a, "smu1", "0.9", "queued")
    a.run.setValue("level", "0.2")  # the form goes on
    a.run.setName("form")
    a.run.setSample("chip of form")
    until(lambda: a.run.plan.get("points") == 200, what="its plan", timeout=60)
    a.queue.run()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    until(lambda: a.run.runPlan, what="the run's plan", timeout=60)
    QMetaObject.invokeMethod(a.page.visible("form.setup.toggle").item(), "clicked")
    a.shown.settle()
    assert float(a.page.handle("form.paramsCard").property("values")["level"]) == 0.9
    details = a.page.handle("form.detailsCard")
    told = (details.property("name"), details.property("sample"))
    assert told == ("queued", "chip of queued")
    count = a.page.visible("form.previewCount").property("text")
    lines = " ".join(str(i.property("text")) for i in a.page.items("previewLine"))
    assert "900" in count, count
    assert "0.9" in lines and "0.2" not in lines, lines


def test_a_pick_changes_no_field_of_the_set_up_card(app) -> None:
    """A pick is not a value: the fields are bound to what they show, not rebuilt on any change."""
    a = app
    card = a.page.handle("form.paramsCard").item()
    told: list[str] = []
    for name in ("values", "files", "hidden"):
        signal = SIGNAL(f"{name}Changed()")
        QObject.connect(card, signal, lambda name=name: told.append(name))
    a.run.editConnections()
    a.run.setPickChannel("gate", 0, "smu2:a")
    a.shown.settle()
    assert told == []


def test_a_queued_run_never_shows_the_plan_of_the_run_before(app) -> None:
    a = app
    add(a, "smu1", "0.1", "first")
    add(a, "smu2", "0.2", "second")
    seen: list[tuple[float, float]] = []  # the run told and the plan told beside it

    def told() -> None:
        values = a.run.runForm["values"]
        levels = a.run.runPlan.get("levels", {}).get("drain", [])
        if values and levels:
            seen.append((float(values["level"]), levels[0]))

    a.run.runFormChanged.connect(told)
    a.run.runPlanChanged.connect(told)
    a.queue.run()
    until(lambda: (0.2, 0.2) in seen, what="the second run's plan", timeout=60)
    assert (0.1, 0.1) in seen
    assert [pair for pair in seen if pair[0] != pair[1]] == []


def test_the_notes_of_a_going_run_ask_for_no_plan_of_it(app) -> None:
    a = app
    add(a, "smu1", "0.9", "noted")
    a.queue.run()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    until(lambda: a.run.runPlan, what="the run's plan", timeout=60)
    launch, asked = a.run._run_plan._launch, []
    a.run._run_plan._launch = lambda *args: asked.append(args[0]) or launch(*args)
    for text in ("one", "two", "three"):
        a.run.setNotes(a.run.notesRun, text, a.run.notes)
        until(lambda: a.run.view["notes"] == text, what="the notes")
        settled = QDeadlineTimer(2 * DEBOUNCE_MS)
        until(settled.hasExpired, what="the wait after a change")
    assert asked == []
    assert a.run.runPlan["points"] == 900


def says_its_roles(a: SimpleNamespace, box: str) -> None:
    """The going card, shut and open, names the run's roles with their labels and limits."""
    summary = a.page.visible("form.connections.summaryLabel").property("text")
    assert summary == f"gate → {box} a · drain → {box} b", summary
    QMetaObject.invokeMethod(
        a.page.visible("form.connections.toggle").item(), "clicked"
    )
    a.shown.settle()
    boxes = [str(i.property("displayText")) for i in a.page.items("pickChannel")]
    assert sorted(boxes) == [f"{box} · a", f"{box} · b"], boxes
    rows = a.page.items("pickRow")
    lines = [row.part("problemLine") for row in rows]
    assert [str(line.property("text")) for line in lines] == ["", ""]
    limits = [str(i.property("text")) for i in a.page.items("pickLimits")]
    assert len(limits) == 2 and all("10" in text for text in limits), limits


def test_a_going_card_reads_nothing_of_the_pages_connections(app) -> None:
    a = app
    add(a, "smu1", "0.9", "queued")
    a.queue.run()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    a.shown.settle()
    connections = a.shown.bridges.experimentconnections
    connections.roles = [  # the same channels, with nothing of their limits
        {**role, "candidates": [{**c, "limits": {}} for c in role["candidates"]]}
        for role in connections.roles
    ]
    a.shown.settle()
    says_its_roles(a, "smu1")


def test_a_run_whose_experiment_left_is_named_with_its_own_roles(app) -> None:
    a = app
    add(a, "smu1", "0.9", "queued")
    a.queue.run()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    until(lambda: a.run.runPlan, what="the run's plan", timeout=60)
    experiments = a.shown.bridges.experiments
    other = next(
        o["ref"]
        for o in experiments.offers
        if o["ref"] != REF and not {"gate", "drain"} & {r["name"] for r in o["roles"]}
    )
    offer = experiments.offer
    experiments.offer = lambda ref: None if ref == REF else offer(ref)
    experiments.open(other)
    until(lambda: a.run.experiment.get("ref") == other, what="the other page")
    a.shown.settle()
    assert a.run.runShown
    says_its_roles(a, "smu1")
    until(lambda: a.run.view["points"] > 3, what="points", timeout=60)
    a.run.pause()
    until(lambda: a.run.view["state"] == "paused", what="paused", timeout=60)

    def read() -> list[str]:
        return [str(i.property("text")).split()[0] for i in a.page.items("liveReading")]

    until(lambda: read() == ["gate", "drain"], what="the readings", timeout=60)
    a.shown.settle()
    paused = a.page.visible("header.pausedLine").property("text")
    assert "gate at" in paused and "drain at" in paused, paused
    assert a.run.runPlan == {}
    experiments.offer = offer
