"""A choice of channel is saved only at Confirm (lead's second and third rulings of 2026-12-28): a pick
is shown and bound but never written, Confirm writes the experiment's whole table in one go, and a
state that cannot run says why with a way out."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from nanoapp_core import wiring
from nanoapp_core.store import lock_file, unlock
from nanoapp_core.wiring import Candidate
from PySide6.QtCore import QMetaObject, Qt

from tests.bridges_support import enter_project, until
from tests.harness.experiments import (
    PERSON,
    PROJECT,
    ExperimentsScreen,
    Make,
    enter,
)
from tests.harness.page import PageScreen, open_page, open_picked, open_run
from tests.harness.screen import Screen
from tests.screens.test_experiment_page import FORM, LISTED, OTHER
from tests.screens.test_experiment_page_next import open_copy
from tests.screens.test_experiment_page_real import (
    REF,
    make_context,
    ready_instruments,
)
from tests.screens.test_next_run_sheet import is_open, open_sheet, sheet

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SAVED = {"gate": "smu1:a", "drain": "smu1:b"}


def path_of(page: PageScreen) -> Path:
    bridges = page.screen.shown.bridges
    shell, context = bridges.shell, bridges.experimentconnections._context
    return context.data_folder.connections_path(shell.current_user(), shell.project)


def table(page: PageScreen, ref: str = FORM.ref) -> dict:
    return wiring.load_connections(path_of(page)).get(ref, {})


def gate(page: PageScreen) -> list[str]:
    return [p["channel"] for p in page.run.picks["gate"]]


def third(page: PageScreen) -> None:
    """One more channel the instruments offer: smu2:a, after the two of smu1."""
    page.screen.live.fits["SourceMeter"].append(Candidate("smu2:a"))
    page.screen.shown.bridges.instruments.instrumentsChanged.emit()
    page.screen.settle()


def pick_gate(page: PageScreen) -> None:
    """The next channel in the gate's box, by key, as a person does it."""
    row = page.handle("wiresCard.blocks").all()[0].part("pickRows").all()[0]
    page.screen.focus_on(row.part("channelBox.field"))
    page.screen.shown.key(Qt.Key.Key_Down)
    until(lambda: gate(page) == ["smu2:a"], what="the pick")
    page.screen.settle()


def message(page: PageScreen) -> str:
    """The page's line of what was refused, as it is on screen."""
    return page.visible("experimentMessage").property("text")


def confirm(page: PageScreen) -> None:
    page.screen.click(page.visible("form.confirmButton"))
    page.screen.settle()


def edit(page: PageScreen) -> None:
    page.screen.click(page.visible("form.connections.editButton"))
    page.screen.settle()


def again(page: PageScreen) -> PageScreen:
    """Leave the project, come back and open the experiment."""
    return back(page.screen, FORM.ref)


def back(screen: ExperimentsScreen, ref: str) -> PageScreen:
    """Out of the project and into it again, to the experiment once the list has it."""
    shell = screen.shown.bridges.shell
    shell.leaveProject()
    until(lambda: not shell.project, what="left")  # the instruments close first
    screen.settle()
    enter(screen.shown, PROJECT, PERSON)
    experiments = screen.shown.bridges.experiments
    until(
        lambda: (
            not experiments.loading and any(o["ref"] == ref for o in experiments.offers)
        ),
        what="the offers",
    )
    screen.settle()
    return open_page(screen, ref, confirm=False)


def fresh(make: Make) -> PageScreen:
    page = open_page(make(LISTED, real_open=True), FORM.ref, confirm=False)
    third(page)
    return page


def close_sheet(page: PageScreen) -> None:
    """Shut it and wait for the end of its closing: the run's form goes back then."""
    QMetaObject.invokeMethod(sheet(page).item(), "close")
    until(lambda: not sheet(page).property("visible"), what="closed")
    page.screen.settle()


def test_a_pick_in_a_box_writes_nothing_and_keeps_start_off(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    pick_gate(page)
    assert not path_of(page).exists()
    assert not page.run.confirmed
    assert not page.visible("form.startButton").property("enabled")
    assert not page.visible("form.addToQueueButton").property("enabled")
    assert page.screen.live.called("bind_scope")[-1][1]["gate"] == "smu2:a"
    confirm(page)
    assert table(page) == {"gate": "smu2:a", "drain": "smu1:b"}
    assert page.visible("form.startButton").property("enabled")


def test_a_pick_not_confirmed_is_gone_with_the_project(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    confirm(page)
    edit(page)
    pick_gate(page)
    page = again(page)
    assert gate(page) == ["smu1:a"] and page.run.confirmed
    assert table(page) == SAVED


def test_a_pick_not_confirmed_is_gone_when_the_app_is_reopened(
    start_app, tmp_path: Path
) -> None:
    """Attack break 1: after a restart the pick read as confirmed, and ran."""
    first = start_app(context=make_context(tmp_path))
    ready_instruments(first, first.bridges.run._context)
    user = first.bridges.shell.user
    project = first.bridges.shell.project
    # a third channel for the gate's box to move to
    first.bridges.instruments.addInstrument("smu2", "sim-source-meter", "SIM::2")
    page = opened(first)
    page.run.confirmConnections()
    saved = chosen(page)
    page.run.editConnections()
    row = page.screen.handle("wiresCard.blocks").all()[0].part("pickRows").all()[0]
    page.screen.focus_on(row.part("channelBox.field"))
    first.key(Qt.Key.Key_Down)
    until(lambda: chosen(page) != saved, what="the pick")
    assert not page.run.confirmed
    first.running.close()
    second = start_app(context=make_context(tmp_path), pick_user=False)
    assert second.bridges.shell.chooseUser(user)
    assert second.bridges.shell.chooseProject(project)
    until(lambda: second.bridges.instruments.active, what="the instruments")
    page = opened(second)
    until(lambda: page.run.confirmed, what="the saved choice")
    request = page.run.run_request()
    assert {n: p.channel for n, p in request.roles.items()} == saved
    second.bridges.shell.leaveProject()
    until(lambda: not second.bridges.instruments.active, what="left")


def opened(shown) -> SimpleNamespace:
    """The real experiment's page once it has its picks."""
    bridges = shown.bridges
    until(
        lambda: any(o["ref"] == REF for o in bridges.experiments.offers), what="offer"
    )
    bridges.shell.setSection("experiments")
    bridges.experiments.open(REF)
    run = bridges.run
    until(lambda: run.folderName and all(run.picks.values()), what="the picks")
    screen = Page(shown)
    until(lambda: screen.handle("wiresCard.blocks").all(), what="the wires")
    shown.settle()
    return SimpleNamespace(run=run, screen=screen)


def chosen(page) -> dict[str, str]:
    return {name: picks[0]["channel"] for name, picks in page.run.picks.items()}


def test_a_pick_stays_and_unconfirmed_when_the_instruments_change(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    pick_gate(page)
    page.screen.live.fits["SourceMeter"].append(Candidate("smu3:a"))
    page.screen.shown.bridges.instruments.instrumentsChanged.emit()
    page.screen.settle()
    assert gate(page) == ["smu2:a"] and not page.run.confirmed
    assert not path_of(page).exists()


def test_a_refused_write_leaves_the_file_and_the_connections_unconfirmed(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = fresh(experiments_screen)
    real = wiring._write_text
    before = dict(page.screen.shown.bridges.shell.current_user().settings.last_channels)

    def full(path: Path, text: str) -> None:
        if "drain" in text:
            raise OSError(28, "No space left on device", str(path))
        real(path, text)

    monkeypatch.setattr(wiring, "_write_text", full)
    confirm(page)
    assert "No space left" in message(page)
    assert not path_of(page).exists() and not page.run.confirmed
    user = page.screen.shown.bridges.shell.current_user()
    assert dict(user.settings.last_channels) == before  # remembered only once written
    page = again(page)
    assert not page.run.confirmed and page.present("form.confirmButton")


def test_a_last_use_that_cannot_be_written_is_not_said_as_a_failed_confirm(
    experiments_screen: Make,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    page = fresh(experiments_screen)

    def refused(*_: object) -> None:
        raise PermissionError(13, "Permission denied", "settings.json")

    data = page.screen.shown.bridges.run._context.data_folder
    monkeypatch.setattr(data, "save_settings", refused)
    confirm(page)
    assert page.run.confirmed and path_of(page).exists()
    assert not page.present("experimentMessage")
    assert "Permission denied" in caplog.text


def test_a_confirm_leaves_the_other_experiments_table_and_an_unreadable_file_is_kept(
    experiments_screen: Make,
) -> None:
    page = open_page(experiments_screen(LISTED, real_open=True), FORM.ref)
    open_picked(page.screen, OTHER.ref, "probe", "smu1:a")
    assert table(page) == SAVED and table(page, OTHER.ref) == {"probe": "smu1:a"}
    page = open_page(page.screen, FORM.ref, confirm=False)
    broken = path_of(page).read_text() + "not toml\n"
    path_of(page).write_text(broken)
    edit(page)
    # by key: the card is still unfolding, and a click would miss the button on its way
    page.screen.focus_on(page.visible("form.confirmButton"))
    page.screen.shown.key(Qt.Key.Key_Space)
    page.screen.settle()
    assert path_of(page).read_text() == broken and not page.run.confirmed
    assert "connections.toml" in message(page) and "remove it" in message(page)


def test_an_optional_role_confirmed_as_none_stays_none(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="lockin-form", real_open=True)
    page = open_page(screen, screen.seams.scene.opened, confirm=False)
    assert page.run.picks["meter"]
    page.run.setPickChannel("meter", 0, "")
    confirm(page)
    assert table(page, screen.seams.scene.opened)["meter"] == ""
    page = back(screen, screen.seams.scene.opened)
    assert page.run.picks["meter"] == [] and page.run.confirmed


def test_the_sheet_closed_unconfirmed_during_a_run_leaves_the_runs_channels(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    third(page)
    open_sheet(page)
    page.run.setPickChannel("gate", 0, "smu2:a")
    close_sheet(page)
    assert gate(page) == ["smu1:a"]
    assert page.screen.live.called("bind_scope")[-1][1]["gate"] == "smu1:a"


def test_the_unconfirmed_copy_for_the_next_run_leads_to_the_sheet(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    third(page)
    open_copy(page)
    page.run.editConnections()
    page.screen.settle()
    button = page.visible("form.nextRun.confirmInSheetButton")
    page.screen.focus_on(button)  # as a person does: it scrolls into view
    page.screen.shown.key(Qt.Key.Key_Return)  # Space pauses the run
    until(lambda: is_open(page), what="the sheet")
    page.screen.settle()
    page.run.setPickChannel("gate", 0, "smu2:a")
    page.screen.settle()
    page.screen.click(sheet(page).part("confirmButton"))
    page.screen.settle()
    close_sheet(page)
    # what was confirmed in the sheet is what the page's copy adds
    assert gate(page) == ["smu2:a"] and page.run.confirmed
    assert page.visible("form.nextRun.addButton").property("enabled")


class Page(Screen):
    root_name = "experimentPage"


def test_with_no_instruments_the_page_and_the_sheet_say_the_role_needs_a_channel(
    start_app, tmp_path: Path
) -> None:
    """The real core (gate-review finding 1): the check's `not-picked` hid the way out."""
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    bridges = shown.bridges
    base = {name: getattr(bridges, name) for name in ("shell", "users", "projects")}
    enter_project(SimpleNamespace(context=ctx, **base))  # type: ignore[arg-type]
    until(lambda: bridges.experiments.offers, what="offers")
    bridges.shell.setSection("experiments")
    bridges.experiments.open("scenarios:scenarios:tagged")
    page = Page(shown)
    until(lambda: bridges.run.blocker.get("code") == "missing-role", what="blocker")
    shown.settle()
    card = page.visible("form.connections.reasonButton")
    assert card.property("text") == "Go to the instruments"
    QMetaObject.invokeMethod(page.find("nextRunSheet").item(), "open")
    until(lambda: page.find("nextRunSheet").property("opened"), what="the sheet")
    shown.settle()
    said_ = page.find("nextRunSheet").part("errorLine").property("text")
    assert "needs" in said_ and "Confirm" not in said_
    button = page.find("nextRunSheet").part("connections").part("reasonButton")
    assert button.property("text") == "Go to the instruments"
    QMetaObject.invokeMethod(button.item(), "clicked")
    until(lambda: bridges.shell.section == "instruments", what="the instruments")
    until(lambda: not page.find("nextRunSheet").property("opened"), what="closed")
    bridges.shell.leaveProject()
    until(lambda: not bridges.instruments.active, what="left")


def test_confirm_while_another_app_saves_says_so_whole_in_both_languages(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    said: list[dict] = []
    page.run.refusedProblem.connect(lambda _action, problem: said.append(problem))
    path = path_of(page)
    held = lock_file(path.with_name(path.name + ".lock"))
    assert held is not None
    try:
        confirm(page)
    finally:
        unlock(held)
    (problem,) = said
    assert problem["code"] == "saving-elsewhere"
    assert problem["words"] == {
        "en": "Nothing was changed: another window is saving. Try again.",
        "it": "Non è stato modificato nulla: un’altra finestra sta salvando. Riprovare.",
    }
    assert not page.run.confirmed and not path.exists()
