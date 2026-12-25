"""The lock-in measurement's page (M9.1 G1): real core, real worker, the simulated lock-in.
The page opens with every role of the experiment and every heading of its form."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt

from tests.bridges_support import enter_project, gone, until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.keys import Keys
from tests.screens.test_experiment_page_real import focus_card, make_context

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]
REF = "lock-in:lock_in.form:LockinMeasurement"
ROLES = [
    "lockin",
    "sine",
    "aux",
    "keithley_sources",
    "keithley_meters",
    "aux_in",
    "multimeters",
]
HEADINGS = ["Sequence", "Detection", "Reference"]


def test_every_role_and_heading_shown(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    bridges = shown.bridges
    enter_project(
        SimpleNamespace(
            context=ctx,
            shell=bridges.shell,
            users=bridges.users,
            projects=bridges.projects,
        )  # type: ignore[arg-type]
    )
    instruments = bridges.instruments
    until(
        lambda: instruments.active and instruments.hub.control is not None,
        what="the instruments",
    )
    instruments.addInstrument("lockin1", "sim-lock-in", "SIM830::1")
    until(
        lambda: any(o["ref"] == REF for o in bridges.experiments.offers),
        what="the experiment",
    )
    keys = Keys(shown)
    keys.key(Qt.Key.Key_2)
    keys.wait(lambda: bridges.shell.section == "experiments", "the Experiments section")
    keys.wait(lambda: keys.focus_in("shell.experiments.grid"), "the focus on list")
    focus_card(keys, "Lock-in measurement")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.page_shown(), "the page")
    keys.shown.settle()
    roles = keys.handle("wiresCard.blocks")
    assert [h.property("roleName") for h in roles.all()] == ROLES
    found = [g.part("heading") for g in keys.handle("paramsCard.headingViews").all()]
    assert [str(h.property("text")) for h in found if h.shown()] == HEADINGS
    # the lists that may stay empty do: a lock-in alone is enough
    assert [len(keys.run.picks[role]) for role in ROLES] == [1, 1, 0, 0, 0, 0, 0]
    keys.wait(
        lambda: keys.reading("form.confirmButton", "enabled"), "Confirm connections"
    )
    form = keys.handle("form")
    form.item().metaObject().invokeMethod(form.item(), "confirm")
    keys.wait(lambda: form.property("wiresReady"), "the connections kept")
    until(lambda: instruments.hub.control._forms.pids(), what="the form's worker")
    pids = set(instruments._life.live.pids()) | set(
        instruments.hub.control._forms.pids()
    )
    bridges.shell.leaveProject()  # the form's worker goes with the project
    until(lambda: not instruments.active, what="left")
    assert pids and gone(sorted(pids)), f"workers left: {sorted(pids)}"
