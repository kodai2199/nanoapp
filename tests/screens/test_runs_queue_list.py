"""The runs queue on every page (M8.2 part E, Q5): the chip of the title line, the one-line dock in the
sidebar and the list both open, with reorder, hold, series and remove as the queue card has them. Built on the
fake's queue states (`tools.fakes.run`), as `test_experiment_page_queue.py` is: the queue shows one view and
does nothing asked (its calls are recorded)."""

from __future__ import annotations

from dataclasses import replace

from typing import Any

import pytest
from PySide6.QtCore import QMetaObject, Qt

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import PageScreen, open_run
from tests.screens.test_experiment_page_queue import core_says, queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

ALT = Qt.KeyboardModifier.AltModifier
SIZES = [(1024, 768), (1280, 800), (2560, 1440)]


def chips(page: PageScreen) -> list[Any]:
    return page.screen.items("queueChip")


def chip_text(page: PageScreen) -> str:
    found = chips(page)
    assert len(found) == 1, f"{len(found)} chips"
    return str(found[0].property("text"))


def dock(page: PageScreen) -> Any:
    return page.screen.find("queueDock")


def list_of(page: PageScreen) -> Any:
    return page.screen.find("queueList")


def opened(page: PageScreen) -> bool:
    return bool(list_of(page).property("opened"))


def open_list(page: PageScreen) -> Any:
    draw(page)  # the chip sits where the layout put it only once drawn
    page.screen.click(chips(page)[0])
    until(lambda: opened(page), what="the list opened")
    page.screen.shown.settle()
    return list_of(page)


def list_rows(page: PageScreen) -> list[Any]:
    view = list_of(page).part("card.rows")
    return [
        view.at(i).part("row")
        for i in range(view.count())
        if view.at(i).part("row").shown()
    ]


def go_to(page: PageScreen, section: str) -> None:
    page.screen.shown.bridges.shell.setSection(section)
    page.screen.wait(lambda: page.screen.section() == section, "the section")


def draw(page: PageScreen) -> None:
    for _ in range(3):
        page.screen.shown.window.grabWindow()
        page.screen.shown.settle()


# --- the chip -----------------------------------------------------------------------------------


def test_with_no_queue_neither_the_chip_nor_the_dock_shows(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form")
    assert chips(page) == []
    assert not dock(page).property("visible")


def test_a_running_queue_shows_its_place_and_what_waits_in_the_chip(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    assert chip_text(page) == "Runs queue · 2 of 5 · 3 waiting"


def test_a_queue_that_has_not_begun_says_only_how_many_wait(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    assert chip_text(page) == "Runs queue · 3 waiting"


@pytest.mark.parametrize("section", ["instruments", "experiments", "runs"])
def test_the_chip_and_the_dock_are_on_every_page(
    experiments_screen: Make, section: str
) -> None:
    page = open_run(experiments_screen, "queue")
    go_to(page, section)
    page.screen.shown.settle()
    assert chip_text(page) == "Runs queue · 2 of 5 · 3 waiting"
    assert dock(page).property("visible")
    assert dock(page).property("title") == "Runs queue · 2 of 5"


def test_the_chip_and_the_dock_follow_the_queue_live(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    core_says(page, on=True, position=1, total=4)
    until(lambda: chip_text(page) == "Runs queue · 1 of 4 · 3 waiting", what="the chip")
    assert dock(page).property("title") == "Runs queue · 1 of 4"
    core_says(page, entries=(), on=False, position=None, total=None)
    until(lambda: chips(page) == [], what="the chip gone")
    assert not dock(page).property("visible")


def test_the_dock_is_one_line_and_inside_the_sidebar(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue")
    draw(page)
    side = page.screen.find("sidebar").item()
    line = dock(page).item()
    mapped = line.mapToItem(side, 0, 0)
    assert mapped.x() >= 0 and mapped.x() + line.width() <= side.width()
    assert line.height() <= 40


# --- the list -----------------------------------------------------------------------------------


def test_a_click_on_the_chip_opens_the_list_and_esc_closes_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    draw(page)
    assert [str(r.property("experiment")) for r in list_rows(page)] == [
        "Transfer curve"
    ] * 3
    assert str(list_of(page).part("card.countTag").property("text")) == "3 waiting"
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not opened(page), what="the list closed")


def test_the_list_gives_the_focus_back_to_where_it_was(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    window = page.screen.shown.window
    draw(page)
    chips(page)[0].forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: opened(page), what="the list opened")
    page.screen.shown.settle()
    # the focus taken elsewhere while it is open (a press outside on a control): Qt gives nothing back then
    elsewhere = page.screen.find("settingsRow")
    elsewhere.item().forceActiveFocus(Qt.FocusReason.MouseFocusReason)
    assert window.activeFocusItem() == elsewhere.item()
    QMetaObject.invokeMethod(list_of(page).item(), "close")
    until(lambda: not list_of(page).property("visible"), what="the list gone")
    page.screen.shown.settle()
    assert window.activeFocusItem() == chips(page)[0]


def test_the_dock_opens_the_same_list(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    page.screen.click(dock(page))
    until(lambda: opened(page), what="the list opened")
    draw(page)
    assert len(list_rows(page)) == 3
    assert len(page.screen.items("queueList")) <= 1


def test_the_list_hangs_under_the_chip_and_stays_in_the_window(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    draw(page)
    popup = list_of(page)
    chip = chips(page)[0].item()
    corner = chip.mapToItem(None, chip.width(), chip.height())
    window = page.screen.shown.window
    assert popup.property("y") >= corner.y()
    assert popup.property("x") + popup.property("width") <= window.width()
    assert popup.property("y") + popup.property("height") <= window.height()


def test_the_list_follows_the_queue_while_it_is_open(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    core_says(page, entries=page.screen.seams.scene.queue.entries[:2])
    until(lambda: len(list_rows(page)) == 2, what="two rows")
    assert str(list_of(page).part("card.countTag").property("text")) == "2 waiting"


def test_the_list_closes_when_nothing_is_left_to_list(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    core_says(page, entries=())
    until(lambda: not opened(page), what="the list closed")


def test_alt_arrows_in_the_list_move_a_run(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    draw(page)
    list_rows(page)[1].item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.key(Qt.Key.Key_Down, ALT)
    until(lambda: queue_calls(page, "move"), what="a move")
    assert queue_calls(page, "move") == [("move", 2, 1)]


def test_delete_in_the_list_removes_a_run(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    draw(page)
    list_rows(page)[1].item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.key(Qt.Key.Key_Delete)
    until(lambda: queue_calls(page, "remove"), what="a remove")
    assert queue_calls(page, "remove") == [("remove", 2)]


def test_h_in_the_list_puts_a_hold_above_a_run(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue")
    open_list(page)
    draw(page)
    list_rows(page)[1].item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.key(Qt.Key.Key_H)
    until(lambda: queue_calls(page, "add_hold"), what="a hold")
    assert queue_calls(page, "add_hold") == [("add_hold", 2)]


def test_s_in_the_list_asks_for_a_series_over_that_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    draw(page)
    list_rows(page)[0].item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.key(Qt.Key.Key_S)
    until(
        lambda: bool(list_of(page).part("seriesDialog").property("opened")),
        what="the dialog",
    )
    assert list_of(page).part("seriesDialog").property("ids").toVariant() == [1]


def test_hold_after_this_run_shows_while_a_run_goes_and_asks_for_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    open_list(page)
    draw(page)
    switch = list_of(page).part("holdAfter")
    assert switch.shown() and switch.property("label") == "Hold after this run"
    page.screen.click(switch)
    until(lambda: queue_calls(page, "hold_after"), what="the hold")
    assert queue_calls(page, "hold_after") == [("hold_after", True)]


def test_hold_after_this_run_is_not_offered_while_nothing_runs(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    open_list(page)
    assert not list_of(page).part("holdAfter").shown()


def test_hold_after_this_run_is_not_offered_when_no_run_waits(
    experiments_screen: Make,
) -> None:
    """There would be no hold, and a run added later would start by itself."""
    page = open_run(experiments_screen, "queue")
    queue = page.screen.shown.bridges.instruments.hub.queue
    empty = replace(queue.scene.queue, entries=(), waiting=0)
    queue.scene = replace(queue.scene, queue=empty)
    queue.on_change()
    until(lambda: page.screen.shown.bridges.queue.waiting == 0, what="none waiting")
    open_list(page)
    assert not list_of(page).part("holdAfter").shown()


@pytest.mark.parametrize("size", SIZES)
def test_the_list_fits_every_size(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "queue-holds", size=size)
    open_list(page)
    draw(page)
    popup = list_of(page)
    window = page.screen.shown.window
    assert popup.property("x") >= 0 and popup.property("y") >= 0
    assert popup.property("x") + popup.property("width") <= window.width()
    assert popup.property("y") + popup.property("height") <= window.height()
    # nothing stretched absurdly: the list keeps its width on a large window
    assert popup.property("width") <= 600
    add = list_of(page).part("addButton")
    assert add.shown()
    box = add.item().mapToItem(None, 0, 0)
    assert box.y() + add.item().height() <= window.height()
