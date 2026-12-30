"""The two Notes boxes in the window: the page's is the run's while it goes and until its form is edited, the
"Next run" sheet's is always the next run's. Whatever happens to the run meanwhile, each keeps its text."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QPointF, Qt
from PySide6.QtTest import QTest

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.items import walk
from tests.harness.page import PageScreen, go, open_run, unfold
from tests.screens.test_experiment_page_next import open_copy
from tests.screens.test_experiment_page_queue import queue_calls
from tests.screens.test_next_run_sheet import is_open, open_sheet, sheet

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def box(page: PageScreen, name: str, in_sheet: bool) -> Any:
    window = page.screen.shown.window.contentItem()
    root = sheet(page).item().property("contentItem") if in_sheet else window
    inside = {id(i) for i in walk(sheet(page).item().property("contentItem"), name)}
    return next(
        i
        for i in walk(root, name)
        if i.objectName() == name
        and i.isVisible()
        and (in_sheet or id(i) not in inside)
    )


def type_in(page: PageScreen, name: str, text: str, in_sheet: bool = True) -> None:
    box(page, name, in_sheet).forceActiveFocus()
    page.screen.shown.settle()
    page.screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.type(text)
    page.screen.shown.settle()


def says(page: PageScreen, name: str, in_sheet: bool = True) -> str:
    return str(box(page, name, in_sheet).property("text"))


def written(page: PageScreen) -> list[str]:
    calls = page.screen.seams.controls[-1].calls
    return [call[-1] for call in calls if call[0] == "set_notes"]


@pytest.mark.parametrize("ends", ["before", "after", "never"])
def test_what_is_typed_in_the_sheet_is_the_next_runs_whenever_the_run_ends(
    experiments_screen: Make, ends: str
) -> None:
    page = open_run(experiments_screen, "queue")
    was, run = page.run.notes, page.run.notesRun
    open_sheet(page)
    if ends == "before":
        go(page, "done")
    type_in(page, "runSampleInput", "chip B")
    type_in(page, "runNotesInput", "fresh tip")
    if ends == "after":
        go(page, "done")
    page.screen.shown.settle()
    assert (says(page, "runSampleInput"), says(page, "runNotesInput")) == (
        "chip B",
        "fresh tip",
    )
    page.screen.click(sheet(page).part("addButton"))
    until(lambda: queue_calls(page, "add"), what="the add")
    request = queue_calls(page, "add")[0][1]
    assert (request.sample, request.notes) == ("chip B", "fresh tip")
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not is_open(page), what="the sheet closed")
    assert (page.run.notesRun, page.run.notes) == (run, was)
    assert written(page) == []


def test_a_sheet_opened_after_a_run_never_writes_in_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    go(page, "done")
    said = page.run.notes
    open_sheet(page)
    type_in(page, "runNotesInput", "fresh tip")
    assert page.run.notes in (said, "fresh tip")
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not is_open(page), what="the sheet closed")
    assert written(page) == []
    assert (page.run.notesRun, page.run.notes) == ("", "fresh tip")  # the form's now


def test_an_add_in_the_sheet_leaves_the_copy_under_it_open(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    open_copy(page)
    open_sheet(page)
    page.screen.click(sheet(page).part("addButton"))
    until(lambda: queue_calls(page, "add"), what="the add")
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not is_open(page), what="the sheet closed")
    assert page.run.nextOpen


def test_the_runs_own_box_stays_its_own_beside_the_copy_for_the_next_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    unfold(page)
    open_copy(page)
    type_in(page, "runNotesInput", "seen while it ran", in_sheet=False)
    go(page, "done")
    page.screen.shown.key(Qt.Key.Key_Tab)  # the box left only now
    until(lambda: written(page), what="the notes written")
    assert written(page)[-1] == "seen while it ran"
    assert page.run.notes == "seen while it ran"


def test_a_sentence_ends_in_the_run_it_is_about_though_the_queue_moves_on(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    unfold(page)
    first = page.run.notesRun
    type_in(page, "runNotesInput", "lifted at ", in_sheet=False)
    control = page.screen.seams.controls[-1]
    view = control.scene.view
    request = replace(view.request, notes="plan B")
    folder = view.folder.with_name("second")
    later = replace(view, run="second", folder=folder, request=request)
    control.scene = replace(control.scene, view=later)
    control.on_change()
    until(lambda: page.run.notesRun == str(folder), what="the next run")
    saved = ("set_notes", view.folder, "lifted at ")
    until(lambda: saved in control.calls, what="what was typed safe already")
    page.screen.shown.type("12 V")
    assert says(page, "runNotesInput", in_sheet=False) == "lifted at 12 V"
    said: list[tuple[str, str]] = []
    card = page.handle("form.detailsCard").item()
    card.notesCommitted.connect(lambda folder, text: said.append((folder, text)))
    page.screen.shown.key(Qt.Key.Key_Tab)
    page.screen.shown.settle()
    assert said == [(first, "lifted at 12 V")]
    assert says(page, "runNotesInput", in_sheet=False) == "plan B"


@pytest.mark.parametrize("name", ["runNotesInput", "runSampleInput", "a choice"])
def test_a_space_typed_as_the_queue_starts_a_run_stops_nothing(
    experiments_screen: Make, name: str
) -> None:
    """Between two runs the page sees none, then one: the set-up folds, and not under the notes
    being typed; any other field locks, and the focus is not on Stop."""
    page = open_run(experiments_screen, "queue")
    unfold(page)
    control = page.screen.seams.controls[-1]
    first = control.scene.view
    if name == "runNotesInput":
        type_in(page, name, "lifted at ", in_sheet=False)
    go(page, "done")
    if name == "runSampleInput":
        type_in(page, name, "my", in_sheet=False)
    elif name == "a choice":
        stack = [page.handle("form.wires").item()]
        for item in stack:
            stack += item.childItems()
        choice = next(
            i
            for i in stack
            if "ComboBox" in i.metaObject().className() and i.isVisible()
        )
        choice.forceActiveFocus()
        page.settle()
    folder = first.folder.with_name("second")
    later = replace(first, run="second", folder=folder)
    control.scene = replace(control.scene, view=later)
    control.on_change()
    until(lambda: page.run.view["run"] == "second", what="the next run")
    page.settle()
    page.screen.shown.type(" so far")
    page.settle()
    assert "stop" not in [call[0] for call in control.calls]
    assert "pause" not in [call[0] for call in control.calls]
    if name == "runNotesInput":
        assert says(page, name, in_sheet=False) == "lifted at  so far"


@pytest.mark.parametrize("move", ["Tab", "click"])
def test_space_pauses_again_once_the_person_moves_on(
    experiments_screen: Make, move: str
) -> None:
    """The focus the app took off a field takes no space until the person moves or clicks."""
    page = open_run(experiments_screen, "queue")
    unfold(page)
    control = page.screen.seams.controls[-1]
    first = control.scene.view
    go(page, "done")
    type_in(page, "runSampleInput", "my", in_sheet=False)
    control.scene = replace(control.scene, view=replace(first, run="second"))
    control.on_change()
    until(lambda: page.run.view["run"] == "second", what="the next run")
    page.settle()
    shown = page.screen.shown
    shown.key(Qt.Key.Key_Space)
    assert "pause" not in [call[0] for call in control.calls]
    if move == "Tab":
        shown.key(Qt.Key.Key_Tab)
    else:  # the page's own margin: the focus stays
        root = page.handle("form.wires").item()
        while root.objectName() != "experimentPage":
            root = root.parentItem()
        at = root.mapToScene(QPointF(2, root.height() / 2)).toPoint()
        QTest.mouseClick(shown.window, Qt.MouseButton.LeftButton, pos=at)
    shown.key(Qt.Key.Key_Space)
    until(lambda: "pause" in [call[0] for call in control.calls], what="the pause")


@pytest.mark.parametrize("next_run", [False, True])
def test_a_key_for_show_starts_and_stops_nothing_as_a_run_ends_or_another_starts(
    experiments_screen: Make, next_run: bool
) -> None:
    page = open_run(experiments_screen, "queue" if next_run else "running")
    control = page.screen.seams.controls[-1]
    first = control.scene.view
    page.handle("form.setup.toggle").item().forceActiveFocus()
    page.settle()
    go(page, "done")
    if next_run:
        # the window finds a home for the focus of a button that went
        QMetaObject.invokeMethod(page.screen.shown.window, "focusMain")
        page.settle()
        assert page.screen.shown.window.activeFocusItem().objectName() == "exportButton"
        control.scene = replace(
            control.scene,
            view=replace(first, run="second", folder=first.folder.with_name("second")),
        )
        control.on_change()
        until(lambda: page.run.view["run"] == "second", what="the next run")
        page.settle()
        at = page.screen.shown.window.activeFocusItem()
        assert at is not None and at.objectName() == "sectionToggle"
    page.screen.shown.type(" ")
    page.settle()
    assert not {"start", "stop"} & {call[0] for call in control.calls}


def test_the_notes_being_typed_stay_in_sight_as_the_queue_starts_a_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue", size=(1280, 720))
    control = page.screen.seams.controls[-1]
    first = control.scene.view
    go(page, "done")
    type_in(page, "runNotesInput", "lifted", in_sheet=False)
    control.scene = replace(control.scene, view=replace(first, run="second"))
    control.on_change()
    until(lambda: page.run.view["run"] == "second", what="the next run")
    page.settle()
    notes = box(page, "runNotesInput", False)
    view = page.handle("body").item()
    top = notes.mapToItem(view, notes.boundingRect().topLeft()).y()
    assert 0 <= top < view.height()


def test_a_start_pressed_in_the_notes_leaves_them(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "form")
    type_in(page, "runNotesInput", "abc", in_sheet=False)
    page.screen.shown.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    go(page, "running")
    assert page.handle("form.setup").property("open") is False
    at = page.screen.shown.window.activeFocusItem()
    assert at is not None and at.objectName() == "stopButton"


def test_esc_out_of_a_box_come_back_to_saves_its_text_again(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    unfold(page)
    card = page.handle("form.detailsCard").item()
    said: list[str] = []
    card.notesCommitted.connect(lambda folder, text: said.append(text))
    card.setProperty("unsaved", True)
    box(page, "runNotesInput", False).forceActiveFocus()
    page.screen.shown.settle()
    page.screen.shown.key(Qt.Key.Key_Escape)
    page.screen.shown.settle()
    assert len(said) == 1


def test_a_window_that_closes_does_not_save_a_refused_text_again(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    card = page.handle("form.detailsCard").item()
    said: list[str] = []
    card.notesCommitted.connect(lambda folder, text: said.append(text))
    unfold(page)
    card.setProperty("unsaved", True)
    card.metaObject().invokeMethod(card, "commit", Q_ARG("QVariant", False))
    assert said == []
    text = str(box(page, "runNotesInput", False).property("text"))
    box(page, "runNotesInput", False).forceActiveFocus()
    page.screen.shown.settle()
    page.screen.shown.key(Qt.Key.Key_Tab)
    page.screen.shown.settle()
    assert said == [text]  # the person came back to it, and left


def test_the_sheet_shows_the_next_runs_notes_beside_the_runs_own(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    own = page.run.notes
    page.run.setNext(True)
    page.run.setNotes(f"next:{page.run.runRef}", "use the new tip")
    open_sheet(page)
    assert says(page, "runNotesInput") == "use the new tip"
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not is_open(page), what="the sheet closed")
    assert page.run.nextNotes == "use the new tip"  # the page's copy is still open
    assert page.run.notes == own
