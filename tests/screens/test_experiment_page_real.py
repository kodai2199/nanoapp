"""One real run, by keys, on the page of an experiment (M6 step 9, part C): the simulated source
meter and the core's test plugin `scenarios`, off-screen, a real worker process each. The project is
opened and the instruments made ready through the bridges (the instruments screen's flow has its own test);
from the Experiments section on, only keys. Waits are on properties, never fixed sleeps."""

from __future__ import annotations

from dataclasses import replace
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PySide6.QtCore import Qt

from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from nanoapp_core.store import read_json
from tests.bridges_support import enter_project, gone, real_factory, until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.keys import Keys
from tests.plugins_support import make_plugin
from tests.bridges.test_bridges_run_real import LIMITS, REF, real_control

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]


def make_context(tmp_path: Path) -> AppContext:
    made = AppContext(
        SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs"),
        AppSettings(data_folder=tmp_path / "data"),
    )
    made.settings = replace(made.settings, simulated=True)
    made.live_factory = real_factory()
    made.control_factory = real_control
    return made


def ready_instruments(shown: ShownApp, ctx: AppContext) -> Any:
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
    instruments.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: instruments.todo["code"] == "connect", what="the next step")
    instruments.setChannelLabel(
        "smu1", "a", "gate"
    )  # the experiment finds its roles by label
    instruments.setChannelLabel("smu1", "b", "drain")
    until(
        lambda: any(o["ref"] == REF for o in bridges.experiments.offers),
        what="the experiment",
    )
    connections = bridges.experimentconnections
    connections.open(REF)  # binds its roles, which connects the meter
    until(
        lambda: instruments.instruments[0]["state"] == "connected",
        what="the connection",
    )
    for channel in ("a", "b"):
        for limit, text in LIMITS.items():
            instruments.setChannelLimit("smu1", channel, limit, text)
    connections.close()
    until(lambda: instruments.ready, what="ready", timeout=60)
    return instruments


def focus_card(keys: Keys, name: str) -> None:
    """Arrow over the grid from its first card to the one `name` is on: down by rows, then right."""
    offers = keys.bridges.experiments.shown
    target = next(i for i, o in enumerate(offers) if o["name"] == name)

    def index() -> Any:
        keys.shown.settle()  # the key has been handled
        return keys.reading("shell.experiments.grid", "currentIndex")

    def laid_out() -> bool:
        # the arrows go by where the cards are: until the grid has laid them out they all sit on one row,
        # and Down leaves the grid (late on a loaded machine)
        cards = keys.handle("shell.experiments.grid.cards")
        columns = int(keys.reading("shell.experiments.grid", "columns") or 0)
        if columns < 1 or cards.count() <= columns:
            return False
        return cards.at(columns).item().y() > cards.at(0).item().y()

    keys.wait(laid_out, "the cards laid out in rows")
    assert index() == 0
    keys.key(Qt.Key.Key_Down)  # a row down is as many cards as a row holds
    columns = index()
    keys.key(Qt.Key.Key_Up)
    assert columns >= 1 and index() == 0, "the cards are in rows"
    for _ in range(target // columns):
        keys.key(Qt.Key.Key_Down)
    for _ in range(target % columns):
        keys.key(Qt.Key.Key_Right)
    assert index() == target and name in keys.said("shell.experiments.mainButton")


def test_a_real_run_by_keys_from_the_list_to_a_stop(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    keys = Keys(shown)
    instruments = ready_instruments(shown, ctx)
    pids = set(instruments._life.live.pids())
    run = keys.run

    # the list: key 2, the experiment's card, Enter
    keys.key(Qt.Key.Key_2)
    keys.wait(
        lambda: shown.bridges.shell.section == "experiments", "the Experiments section"
    )
    keys.wait(lambda: keys.focus_in("shell.experiments.grid"), "the focus on the list")
    focus_card(keys, "Tagged")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.page_shown(), "the page")
    keys.wait(lambda: run.canStart, "the form checked")
    keys.confirm_connections()
    keys.wait(lambda: keys.reading("form.startButton", "enabled"), "Start allowed")

    # a short run (the defaults: 0 to 2 V in 0.5 V steps, five points)
    keys.ctrl(Qt.Key.Key_Return)
    keys.wait(
        lambda: run.view["state"] == "done" and keys.said("header.stateTag") == "Done",
        "Done",
    )
    keys.wait(lambda: keys.points() == 5, "the plot's points")
    assert (
        run.view["points"] == 5
        and keys.said("plotCard.runResult.verdictLabel") == "Done"
    )
    detail = keys.said("plotCard.runResult.detailLabel")
    # The line's "· " lead shows only when the detail fits beside the verdict, and
    # the longer "Exporting…" tail (automatic export still running) can push it
    # under: read the words, not the layout.
    assert (
        detail.removeprefix("· ").startswith("5 points")
        and "· outputs at zero" in detail
    )
    assert not run.view["busy"] and not run.locked
    first = run.view["folder"]

    # Start again, unchanged: once the form is checked again, Tab to the button, Enter
    keys.wait(lambda: keys.reading("header.startButton", "enabled"), "Start again on")
    keys.tab_to("header.startButton")
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: run.view["folder"] != first and run.view["state"] == "done",
        "the second run is done",
    )
    keys.wait(lambda: keys.points() == 5 and not run.view["busy"], "its points")
    keys.wait(
        lambda: (
            keys.said("header.stateTag") == "Done"
            and keys.reading("header.startButton", "enabled")
        ),
        "Done again",
    )

    # a plugin folder added now waits: this page, with its notes, stays while it is open
    hub = instruments.hub
    control, name = hub.control, "extra"
    make_plugin(tmp_path / name, name)
    shown.bridges.plugins.addFolder(str(tmp_path / name))
    keys.wait(lambda: not shown.bridges.plugins.busy, "the folder added")
    shown.settle()
    assert hub.control is control and run.view["state"] == "done"
    last = Path(run.view["folder"])
    keys.tab_to("details.notesField.field")
    shown.type("gate leaked")
    keys.ctrl(Qt.Key.Key_1)  # from the box itself, to a screen that asks no instrument
    keys.wait(lambda: hub.control not in (control, None), "the plugins read on leaving")
    keys.wait(
        lambda: read_json(last / "run.json")["notes"] == "gate leaked", "its notes"
    )
    keys.key(Qt.Key.Key_2)
    keys.wait(lambda: keys.page_shown() and run.canStart, "the page again")

    # a long one: -10 V to 10 V in 1 mV steps, typed from the first field. It must outlast
    # the keys to the Pause button on a slow machine, which the run does not wait for.
    keys.tab_to_input()
    for text in ("-10", "10", "0.001"):
        keys.type_over(text)
        keys.key(Qt.Key.Key_Tab)
    keys.wait(lambda: run.canStart, "the new values checked")
    keys.ctrl(Qt.Key.Key_Return)
    keys.wait(
        lambda: run.view["state"] == "running" and run.view["points"] > 0, "points"
    )
    assert keys.reading("header.stopButton", "visible")

    # Space pauses and resumes: off a text field
    keys.tab_to("header.pauseButton")
    keys.key(Qt.Key.Key_Space)
    keys.wait(lambda: run.view["state"] == "paused", "paused")
    assert keys.said("header.stateTag") == "Paused"
    held = run.view["points"]
    keys.key(Qt.Key.Key_Space)
    keys.wait(
        lambda: run.view["state"] == "running" and run.view["points"] > held, "resumed"
    )

    # Ctrl+. stops it
    keys.ctrl(Qt.Key.Key_Period)
    keys.wait(
        lambda: run.view["state"] == "stopped" and not run.view["busy"], "Stopped"
    )
    keys.wait(lambda: keys.said("header.stateTag") == "Stopped", "Stopped on the page")
    detail = keys.said("plotCard.runResult.detailLabel")
    assert (
        keys.said("plotCard.runResult.verdictLabel") == "Stopped"
        and "points" in detail
        and "· outputs at zero" in detail
    )
    assert keys.points() > 0

    pids |= set(instruments._life.live.pids())
    shown.bridges.shell.leaveProject()
    until(lambda: not instruments.active, what="left")
    assert gone(sorted(pids)), f"workers left: {sorted(pids)}"
    assert shown.warnings == []
