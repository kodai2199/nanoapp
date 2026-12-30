"""The lock-in measurement's page (M9.1 G1): real core, real worker, the simulated lock-in.
The page opens with every role of the experiment and every heading of its form."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

from nanoapp_core import wiring
from PySide6.QtCore import QMetaObject, Qt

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
    # nothing is guessed: the two roles that need a channel are picked, and a lock-in alone
    # is enough, the lists that may stay empty do
    assert [len(keys.run.picks[role]) for role in ROLES] == [0] * 7
    for block in roles.all()[:2]:
        role = block.property("role")
        role = role if isinstance(role, dict) else role.toVariant()
        keys.run.setPickChannel(role["name"], 0, role["offered"][0]["channel"])
    assert [len(keys.run.picks[role]) for role in ROLES] == [1, 1, 0, 0, 0, 0, 0]
    keys.wait(
        lambda: keys.reading("form.confirmButton", "enabled"), "Confirm connections"
    )
    QMetaObject.invokeMethod(keys.handle("form.confirmButton").item(), "clicked")
    keys.wait(lambda: keys.run.confirmed, "the connections kept")
    until(lambda: instruments.hub.control._forms.pids(), what="the form's worker")
    pids = set(instruments._life.live.pids()) | set(
        instruments.hub.control._forms.pids()
    )
    bridges.shell.leaveProject()  # the form's worker goes with the project
    until(lambda: not instruments.active, what="left")
    assert pids and gone(sorted(pids)), f"workers left: {sorted(pids)}"


def test_the_list_says_a_saved_channel_the_instruments_lack_also_after_its_page(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    """The real core: it reads a bound experiment from the instruments, not from the saved
    choice."""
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
    path = ctx.data_folder.connections_path(
        bridges.shell.current_user(), bridges.shell.project
    )
    wiring.save(path, REF, {"aux": ["lockin1:aux1", "smu9:a"]})
    instruments.addInstrument("lockin1", "sim-lock-in", "SIM830::1")

    def says() -> str:
        found = [o for o in bridges.experiments.offers if o["ref"] == REF]
        return found[0]["blocker"].get("code", "") if found else "not listed"

    until(lambda: says() == "not-on-instruments", what="the list saying it")
    bridges.experiments.open(REF)
    until(lambda: bridges.experimentconnections.experiment == REF, what="the page")
    shown.settle()
    bridges.experiments.reload()  # read again with the page's roles bound
    until(lambda: not bridges.experiments.launching("reload"), what="the read")
    assert says() == "not-on-instruments"
    # what Confirm does with the channel that is gone taken out
    bridges.experimentconnections.save({"aux": ["lockin1:aux1"]})
    bridges.experiments.reload()
    until(lambda: says() != "not-on-instruments", what="the list clear of it")
    bridges.shell.leaveProject()
    until(lambda: not instruments.active, what="left")
