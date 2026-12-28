"""The side sheet of the next run (M8.2 part E, R6 B): "Add another run…" in the runs queue's list, on any page,
opens a drawer from the right that hosts the set-up of the experiment chosen in it and adds the run to the queue
without leaving the page. The set-up is a component given to it (`setup`)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import wiring
from PySide6.QtCore import QMetaObject, Qt, QUrl
from PySide6.QtQml import QQmlComponent, qmlEngine

from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import PageScreen, fields_of, open_page, open_run, queue_card
from tests.screens.test_experiment_page_queue import queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZES = [(1024, 768), (1280, 800), (2560, 1440)]


def sheet(page: PageScreen) -> Any:
    return page.screen.find("nextRunSheet")


def is_open(page: PageScreen) -> bool:
    return bool(sheet(page).property("opened"))


def go_to(page: PageScreen, section: str) -> None:
    page.screen.shown.bridges.shell.setSection(section)
    page.screen.wait(lambda: page.screen.section() == section, "the section")


def draw(page: PageScreen) -> None:
    for _ in range(3):
        page.screen.shown.window.grabWindow()
        page.screen.shown.settle()


def open_sheet(page: PageScreen) -> Any:
    queue_card(page)  # clicks the chip once drawn, waits for the list
    page.screen.click(page.screen.find("queueList").part("addButton"))
    until(lambda: is_open(page), what="the sheet")
    until(
        lambda: not page.screen.find("queueList").property("opened"),
        what="the list closed",
    )
    draw(page)
    return sheet(page)


def test_add_another_run_in_the_list_opens_the_side_sheet(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    assert sheet(page).part("body").shown()
    assert (
        str(sheet(page).part("titleLabel").property("text"))
        == "Next run · Transfer curve"
    )


def test_the_sheet_opens_over_any_page_and_leaves_the_page_as_it_was(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    go_to(page, "instruments")
    page.screen.shown.settle()
    open_sheet(page)
    assert page.screen.shown.bridges.shell.section == "instruments"
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not is_open(page), what="the sheet closed")
    assert page.screen.shown.bridges.shell.section == "instruments"


def test_the_list_opened_as_the_sheet_fades_keeps_the_focus(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    queue_list = page.screen.find("queueList")
    window = page.screen.shown.window
    page.screen.shown.key(Qt.Key.Key_Escape)
    assert sheet(page).property("visible"), "the sheet was still fading"
    QMetaObject.invokeMethod(queue_list.item(), "open")
    until(lambda: not sheet(page).property("visible"), what="the sheet gone")
    page.screen.shown.settle()
    assert queue_list.property("opened")

    def in_the_list() -> bool:
        content = queue_list.property("contentItem")
        item = window.activeFocusItem()
        while item is not None and item != content:
            item = item.parentItem()
        return item is not None

    assert in_the_list(), window.activeFocusItem().objectName()


def test_a_closed_sheet_does_not_leave_the_focus_on_something_hidden(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not sheet(page).property("visible"), what="the sheet gone")
    page.screen.shown.settle()
    item = page.screen.shown.window.activeFocusItem()
    assert item.isVisible(), item.objectName()


def field_labels(card: Any) -> list[str]:
    """The labels of the parameter fields a card shows, loose ones first, then each heading's."""
    return [str(f.part("label").property("text")) for f in fields_of(card) if f.shown()]


def test_the_sheet_hosts_the_set_up_of_the_experiment_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    # the page asks its own plan in the background and an answer that lands later replaces
    # whatever a test set: take the real one, the same for page and sheet
    until(lambda: page.run.plan, what="the page's own plan")
    draw(page)
    on_page = field_labels(page.handle("form.paramsCard"))
    count = page.says("form.previewCount")
    assert on_page and count != ""
    open_sheet(page)
    setup = sheet(page).part("host.item")
    assert str(setup.item().objectName()) == "experimentSetup"
    # the same headings, fields and preview as the page's
    assert field_labels(setup.part("paramsCard")) == on_page
    assert setup.part("detailsCard").shown()
    assert setup.part("previewBox").shown()
    until(
        lambda: str(setup.part("previewCount").property("text")) == count,
        what="the sheet's preview as the page's",
    )


def test_the_preview_is_drawn_from_the_plan_with_its_points_and_time(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    # the page asks its own plan in the background: let that answer land before setting one
    until(lambda: page.run.plan, what="the page's own plan")
    page.run._set(
        plan={
            "levels": {"gate": [-1.0, 0.0, 1.0, 0.0, -1.0]},
            "points": 5,
            "seconds": 70.0,
        }
    )
    draw(page)
    assert page.visible("form.previewBox").property("visible")
    assert page.says("form.previewCount") == "5 points · about 01:10"
    line = page.handle("form.previewBox").named_below("previewLine")
    assert str(line.property("text")) == "gate −1 → 1 → −1 V"
    page.run._set(plan={"levels": {"gate": [0.0, 1.0]}, "points": 2, "seconds": None})
    draw(page)
    assert page.says("form.previewCount") == "2 points"
    page.run._set(plan={})
    draw(page)
    assert page.present("form.previewBox") == []


@pytest.mark.parametrize(
    ("levels", "said"),
    [
        (
            [0.0, 0.5, 1.0, 0.5] * 6 + [0.0],
            "gate 0 → 1 → 0 (×6) V",
        ),  # a sweep back, row after row
        (
            [0.0, 0.5, 1.0] * 5,
            "gate 0 → 1 (×5) V",
        ),  # one way, back to the start each time
        ([2.0] + [0.0, 1.0] * 5 + [-1.0], "gate 2 → 0 → 1 (×5) → −1 V"),
        (
            [0.0, 1.0] * 4 + [0.0],
            "gate 0 → 1 → 0 → 1 → 0 → 1 → 0 → 1 → 0 V",
        ),  # four times: said in full
        (
            [float(v) for v in range(-20, 21) for _ in range(3)],
            "gate −20 → 20 in steps of 1 V",
        ),  # a staircase, held at each level
        (
            [float(v) for v in [*range(-3, 4), *range(2, -4, -1)] for _ in range(3)],
            "gate −3 → 3 → −3 in steps of 1 V",
        ),
        (
            [float(v) for v in (0, 0, 1, 1, 2, 2, 3, 3)],
            "gate 0 → 1 → 2 → 3 V",
        ),  # four levels: said each
    ],
)
def test_a_pattern_said_five_times_or_more_is_said_once_with_its_count(
    experiments_screen: Make, levels: list[float], said: str
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    until(lambda: page.run.plan, what="the page's own plan")
    page.run._set(
        plan={"levels": {"gate": levels}, "points": len(levels), "seconds": None}
    )
    draw(page)
    line = page.handle("form.previewBox").named_below("previewLine")
    assert str(line.property("text")) == said


def test_a_run_added_in_the_sheet_takes_the_values_edited_there(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    setup = sheet(page).part("host.item")
    field = fields_of(setup.part("paramsCard"))[0].part("made.field")
    page.screen.focus_on(field)
    page.screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.type("0.7")
    page.screen.shown.settle()
    page.screen.click(sheet(page).part("addButton"))
    until(lambda: queue_calls(page, "add"), what="the add")
    assert float(queue_calls(page, "add")[0][1].values["vds"]) == 0.7
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not is_open(page), what="the sheet closed")


def test_a_run_added_in_the_sheet_while_one_goes_leaves_the_running_form_as_it_was(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    assert page.run.locked
    before = dict(page.run.values)
    open_sheet(page)
    assert page.run._edit.held  # the running form is open for the copy
    setup = sheet(page).part("host.item")
    field = fields_of(setup.part("paramsCard"))[0].part("made.field")
    page.screen.focus_on(field)
    page.screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.type("0.7")
    page.screen.shown.settle()
    page.screen.click(sheet(page).part("addButton"))
    until(lambda: queue_calls(page, "add"), what="the add")
    assert float(queue_calls(page, "add")[0][1].values["vds"]) == 0.7
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not is_open(page), what="the sheet closed")
    until(lambda: not page.run._edit.held, what="the form shut again")
    assert dict(page.run.values) == before


def test_the_setup_it_hosts_is_a_component_it_is_given(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    source = b'import QtQuick\nRectangle { objectName: "givenSetup"; implicitHeight: 40; color: "red" }'
    component = QQmlComponent(qmlEngine(sheet(page).item()))
    component.setData(source, QUrl("given.qml"))
    assert component.status() == QQmlComponent.Status.Ready, component.errorString()
    sheet(page).item().setProperty("setup", component)
    open_sheet(page)
    assert (
        str(sheet(page).part("host").item().property("item").objectName())
        == "givenSetup"
    )


def test_add_to_runs_queue_adds_and_closes_the_sheet(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    add = sheet(page).part("addButton")
    assert add.property("text") == "Add to runs queue"
    page.screen.click(add)
    until(lambda: queue_calls(page, "add"), what="the add")
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not is_open(page), what="the sheet closed")


def test_a_refusal_is_said_in_the_sheet_and_it_stays_open(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    page.screen.shown.bridges.queue.refusedProblem.emit(
        "add", said(Problem("no-experiment", {}))
    )
    page.screen.shown.settle()
    line = sheet(page).part("errorLine")
    assert line.shown() and str(line.property("text")).startswith(
        "Could not add to the queue"
    )
    assert is_open(page)


def test_the_experiment_is_chosen_in_the_sheet_without_leaving_the_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "lockin-form")
    go_to(page, "runs")
    page.screen.shown.bridges.navigator.open("nextRun", {})
    until(lambda: is_open(page), what="the sheet")
    draw(page)
    box = sheet(page).part("experimentBox")
    choices = box.property("model").toVariant()
    assert len(choices) == 2
    other = next(c for c in choices if c["value"] != page.run.experiment["ref"])
    box.item().activated.emit(other["value"])
    until(lambda: page.run.experiment["ref"] == other["value"], what="the experiment")
    assert page.screen.shown.bridges.shell.section == "runs"
    assert other["text"] in str(sheet(page).part("titleLabel").property("text"))


@pytest.mark.parametrize("size", SIZES)
def test_the_sheet_takes_the_right_half_and_covers_the_page_on_a_narrow_window(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "queue-idle", size=size)
    open_sheet(page)
    popup = sheet(page)
    width, height = size
    assert popup.property("height") == height
    assert popup.property("x") + popup.property("width") == width
    if width < 1100:
        assert popup.property("width") == width
    else:
        assert popup.property("width") == min(width // 2, 880)
    add = popup.part("addButton").item().mapToItem(None, 0, 0)
    assert add.y() + popup.part("addButton").item().height() <= height
    assert popup.part("body").shown()


def test_a_path_that_turns_back_too_often_to_draw_is_drawn_as_a_band(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    until(lambda: page.run.plan, what="the page's own plan")
    rows, columns = 61, 11
    gate = [float(-20 + row) for row in range(rows) for _ in range(columns)]
    drain = [column * 0.1 for _ in range(rows) for column in range(columns)]
    page.run._set(
        plan={
            "levels": {"gate": gate, "drain": drain},
            "points": len(gate),
            "seconds": None,
        }
    )
    draw(page)
    drawing = page.handle("form.previewDrawing").item()
    bands = [
        shape.property("band")
        for shape in drawing.childItems()
        if shape.property("band") is not None
    ]
    assert drawing.property("width") < 100 * drawing.property(
        "bandBelow"
    )  # 100 turns back do not fit the full-width box
    assert sorted(bands) == [
        False,
        True,
    ]  # the gate's staircase is a line, the drain a band
    page.run._set(
        plan={"levels": {"gate": [0.0, 1.0, 0.0] * 2}, "points": 6, "seconds": None}
    )
    draw(page)
    drawing = page.handle("form.previewDrawing").item()  # it may be a new one
    assert [
        s.property("band")
        for s in drawing.childItems()
        if s.property("band") is not None
    ] == [False]


def test_the_sheet_adds_only_the_channels_a_person_confirmed(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    request = page.run.present_request()
    swapped = {"gate": request.roles["drain"], "drain": request.roles["gate"]}
    assert page.run.fill_form(replace(request, roles=swapped)) is None
    open_sheet(page)
    assert not sheet(page).part("addButton").property("enabled")
    said_ = sheet(page).part("errorLine").property("text")
    assert said_ == "Confirm the connections first"


def test_the_sheet_says_a_channel_the_instruments_lack(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    request = page.run.present_request()
    gone = replace(request.roles["gate"], channel="smu9:a")
    asked = replace(request, roles={**request.roles, "gate": gone})
    assert page.run.fill_form(asked) is None
    until(lambda: page.run.problems, what="the check")
    open_sheet(page)
    said_ = sheet(page).part("errorLine").property("text")
    assert said_ == "smu9 · a is not on the instruments"


def test_the_sheet_waits_while_edit_is_open_on_the_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    page.screen.click(page.visible("form.connections.editButton"))
    page.screen.settle()
    open_sheet(page)
    assert not sheet(page).part("addButton").property("enabled")


def test_the_sheet_does_not_add_with_a_channel_that_left_the_instruments(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    # the person's picks now: they stay when the instruments lose a channel
    assert page.run.fill_form(page.run.present_request()) is None
    gone = page.run.picks["gate"][0]["channel"]
    fits = page.screen.live.fits["SourceMeter"]
    fits[:] = [c for c in fits if c.channel != gone]
    page.screen.shown.bridges.instruments.instrumentsChanged.emit()
    until(lambda: page.run.problems, what="the check")
    open_sheet(page)
    assert page.run.picks["gate"][0]["channel"] == gone
    # the channel picked is the saved one, and still not confirmed
    assert page.run.confirmed is False
    assert not sheet(page).part("addButton").property("enabled")


def test_the_sheet_does_not_add_a_list_that_lost_a_channel(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="lockin-form", real_open=True, saved_lists=True)
    page = open_page(screen, screen.seams.scene.opened)
    request = page.run.present_request()
    gone = replace(request.roles["sources"][0], channel="smu9:a")
    sources = (*request.roles["sources"], gone)
    asked = replace(request, roles={**request.roles, "sources": sources})
    assert page.run.fill_form(asked) is None
    until(lambda: page.run.problems, what="the check")
    QMetaObject.invokeMethod(sheet(page).item(), "open")
    until(lambda: is_open(page), what="the sheet")
    assert not sheet(page).part("addButton").property("enabled")


def test_the_sheet_shows_the_connections_and_its_add_waits_for_their_confirm(
    experiments_screen: Make,
) -> None:
    """Break 1 of the attack: the sheet queued channels nobody had confirmed, and named none."""
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    card = sheet(page).part("connections")
    assert (
        card.part("summaryLabel").property("text")
        == "gate → smu1 a (back gate) · drain → smu1 b (drain)"
    )
    page.screen.click(card.part("editButton"))
    page.screen.settle()
    add = sheet(page).part("addButton")
    assert sheet(page).part("confirmButton").shown()
    assert not add.property("enabled")
    # the gate is behind the button: asked by its key, the queue says why
    QMetaObject.invokeMethod(sheet(page).item(), "add")
    page.screen.settle()
    assert queue_calls(page, "add") == []
    said_ = str(sheet(page).part("errorLine").property("text"))
    assert said_ == "Could not add to the queue: Confirm the connections first"
    page.screen.click(sheet(page).part("confirmButton"))
    page.screen.settle()
    assert str(sheet(page).part("errorLine").property("text")) == ""
    assert add.property("enabled")
    page.screen.click(add)
    until(lambda: queue_calls(page, "add"), what="the add")


def test_a_save_refused_in_the_sheet_is_said_there(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    page.screen.click(sheet(page).part("connections").part("editButton"))
    page.screen.settle()
    gate, drain = (page.run.picks[r][0]["channel"] for r in ("gate", "drain"))
    page.run.setPickChannel("gate", 0, drain)
    page.run.setPickChannel("drain", 0, gate)

    def read_only(path: Path, experiment: str, roles: dict) -> None:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(wiring, "save", read_only)
    page.screen.click(sheet(page).part("confirmButton"))
    page.screen.settle()
    assert "Permission denied" in str(sheet(page).part("errorLine").property("text"))
    assert not sheet(page).part("addButton").property("enabled")


def test_the_connections_are_confirmed_by_keyboard_in_a_small_window(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle", size=min(SIZES))
    page.screen.click(page.visible("form.connections.editButton"))
    page.screen.settle()
    open_sheet(page)
    confirm = sheet(page).part("confirmButton")
    for _ in range(60):
        if confirm.property("activeFocus"):
            break
        page.screen.shown.key(Qt.Key.Key_Tab)
        page.screen.settle()
    assert confirm.property("activeFocus")
    bottom = confirm.item().mapToItem(None, 0, confirm.item().height()).y()
    assert 0 < bottom <= min(SIZES)[1]
    page.screen.shown.key(Qt.Key.Key_Space)
    page.screen.settle()
    assert sheet(page).part("addButton").property("enabled")


def test_with_nothing_wired_the_sheet_offers_no_confirm_and_no_add(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    page.screen.live.fits["SourceMeter"][:] = []
    page.screen.shown.bridges.instruments.instrumentsChanged.emit()
    until(lambda: not page.run.confirmed, what="the check")
    open_sheet(page)
    assert sheet(page).part("connections").shown()
    assert not sheet(page).part("confirmButton").property("enabled")
    assert not sheet(page).part("addButton").property("enabled")
    assert sheet(page).part("errorLine").property("text")


def test_the_next_run_of_the_going_experiment_is_confirmed_in_the_sheet(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    open_sheet(page)
    page.screen.click(sheet(page).part("connections").part("editButton"))
    page.screen.settle()
    assert not sheet(page).part("addButton").property("enabled")
    page.screen.click(sheet(page).part("confirmButton"))
    page.screen.settle()
    assert str(sheet(page).part("errorLine").property("text")) == ""
    page.screen.click(sheet(page).part("addButton"))
    until(lambda: queue_calls(page, "add"), what="the add")


def test_long_channel_names_stay_inside_the_sheet_in_a_small_window(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle", size=min(SIZES))
    fits = page.screen.live.fits["SourceMeter"]
    long = "the back gate of the second device, through the breakout box" * 2
    fits[:] = [replace(c, wired_to=long) for c in fits]
    page.screen.shown.bridges.instruments.instrumentsChanged.emit()
    page.screen.settle()
    page.screen.click(page.visible("form.connections.editButton"))
    page.screen.settle()
    open_sheet(page)
    card = sheet(page).part("connections").item()
    right = card.mapToItem(None, card.width(), 0).x()
    assert right <= min(SIZES)[0]
    rows = [
        row
        for block in sheet(page).part("wires").part("blocks").all()
        for row in block.part("pickRows").all()
    ]
    assert len(rows) == 2
    for row in rows:
        for name in ("channelBox", "limitsLine"):
            item = row.part(name).item()
            assert item.mapToItem(None, item.width(), 0).x() <= right, name
    confirm = sheet(page).part("confirmButton")
    assert confirm.shown() and confirm.property("enabled")
