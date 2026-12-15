"""The side sheet of the next run (M8.2 part E, R6 B): "Add another run…" in the runs queue's list, on any page,
opens a drawer from the right that hosts the set-up of the experiment chosen in it and adds the run to the queue
without leaving the page. The set-up is a component given to it (`setup`)."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtQml import QQmlComponent, qmlEngine

from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import PageScreen, open_run
from tests.screens.test_experiment_page_queue import queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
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
    page.screen.click(page.screen.items("queueChip")[0])
    until(
        lambda: bool(page.screen.find("queueList").property("opened")), what="the list"
    )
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
    go_to(page, "bench")
    page.screen.shown.settle()
    open_sheet(page)
    assert page.screen.shown.bridges.shell.section == "bench"
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not is_open(page), what="the sheet closed")
    assert page.screen.shown.bridges.shell.section == "bench"


def test_the_sheet_hosts_the_parameter_form_for_now(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_sheet(page)
    card = sheet(page).part("host")
    assert card.shown()
    assert str(card.item().property("item").objectName()) == "runParametersCard"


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
