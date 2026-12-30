"""The amber copy of a running form (M8.2 part D): "＋ Queue another run" opens a copy of the set-up
under the folded rows, says "was ..." beside what it changed and adds the run to the queue; what it
changed goes back to the run's values, added or cancelled. "Open in Runs" leaves for the run's page."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.runs_support import make_record_run
from tests.harness.page import PageScreen, fields_of, go, open_run, reveal, unfold
from tests.screens.test_experiment_page_queue import queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def click(page: PageScreen, path: str) -> None:
    reveal(page, page.visible(path))
    page.screen.shown.settle()
    page.screen.click(page.visible(path))


def open_copy(page: PageScreen) -> Any:
    unfold(page)
    until(
        lambda: page.visible("form.queueAnotherButton").property("enabled"),
        what="the button on",
    )
    page.screen.focus_on(page.visible("form.queueAnotherButton"))
    page.screen.shown.key(Qt.Key.Key_Return)  # Space is the run's: it pauses
    until(lambda: page.run.nextOpen, what="the copy open")
    page.screen.shown.settle()
    return page.handle("form.nextRun")


def edit_first(page: PageScreen, copy: Any, text: str) -> Any:
    first = fields_of(copy.part("paramsCard"))[0]
    page.screen.focus_on(first.part("made.field"))
    page.screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.type(text)
    page.screen.shown.settle()
    return first


def test_the_copy_is_closed_while_the_run_goes_and_the_button_opens_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    assert not page.run.nextOpen and not page.present("form.nextRun")
    unfold(page)
    assert (
        page.visible("form.queueAnotherButton").property("text")
        == "＋ Queue another run"
    )
    copy = open_copy(page)
    assert copy.property("visible")
    assert not page.present("form.queueAnotherButton")


def test_the_copy_says_was_beside_a_changed_value_and_adds_a_run_with_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    before = dict(page.run.values)
    copy = open_copy(page)
    first = fields_of(copy.part("paramsCard"))[0]
    assert not first.part("wasLine").shown()  # nothing changed yet
    first = edit_first(page, copy, "0.7")
    assert first.part("wasLine").shown()
    assert str(before["vds"]) in str(first.part("wasLine").property("text"))
    assert float(page.run.values["vds"]) == 0.7
    click(page, "form.nextRun.addButton")
    until(lambda: queue_calls(page, "add"), what="the add")
    assert float(queue_calls(page, "add")[0][1].values["vds"]) == 0.7
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not page.run.nextOpen, what="the copy shut")
    assert dict(page.run.values) == before  # the run's own values went back


def test_cancel_puts_the_values_back_and_shuts_the_copy(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    before = dict(page.run.values)
    copy = open_copy(page)
    edit_first(page, copy, "0.9")
    assert dict(page.run.values) != before
    click(page, "form.nextRun.cancelButton")
    until(lambda: not page.run.nextOpen, what="the copy shut")
    assert dict(page.run.values) == before
    assert not queue_calls(page, "add")


def test_open_in_runs_leaves_for_the_runs_section(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "done")
    page.screen.click(page.visible("header.openInRunsButton"))
    page.screen.shown.wait_until(
        lambda: page.screen.section() == "runs", "the Runs section"
    )


def test_a_run_trashed_in_runs_leaves_no_button_for_its_folder(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    folder = page.run.view["folder"]
    names = ("side.exportButton", "side.showButton", "header.openInRunsButton")
    assert all(page.present(name) for name in names) and folder
    page.screen.shown.bridges.runs.trashed.emit(folder)
    page.screen.settle()
    assert not any(page.handle(name).shown() for name in names)
    assert page.handle("header.startButton").shown(), "it can start again"


def test_open_in_runs_opens_a_run_moved_to_another_project(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    bridges = page.screen.shown.bridges
    folder = make_record_run(
        bridges.shell.current_user().folder / "other project" / "moved"
    )
    control = page.screen.seams.controls[-1]
    view = replace(control.scene.view, folder=folder)
    control.scene = replace(control.scene, view=view)
    control.on_change()
    until(lambda: page.run.view["folder"] == str(folder), what="where it is now")
    page.screen.click(page.visible("header.openInRunsButton"))
    until(lambda: bridges.runs.opened.get("folder") == str(folder), what="it opened")


def test_the_copy_stays_until_the_queue_has_the_run(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An experiment that asks first, or a refusal, leaves it as it is typed."""
    page = open_run(experiments_screen, "queue")
    copy = open_copy(page)
    edit_first(page, copy, "0.7")
    asked: list[str] = []
    bridge = page.screen.shown.bridges.queue
    monkeypatch.setitem(
        vars(bridge), "_submit", lambda action, *more: asked.append(action)
    )
    click(page, "form.nextRun.addButton")
    until(lambda: asked == ["add"], what="the add asked")
    page.screen.shown.settle()
    assert page.run.nextOpen and float(page.run.values["vds"]) == 0.7
    page.screen.shown.bridges.queue.done.emit("add", None)
    until(lambda: not page.run.nextOpen, what="the copy shut")


@pytest.mark.parametrize("how", ["the run ends", "another page"])
def test_what_is_typed_in_the_copy_is_never_put_back_by_itself(
    experiments_screen: Make, how: str
) -> None:
    page = open_run(experiments_screen, "queue")
    copy = open_copy(page)
    edit_first(page, copy, "0.7")
    if how == "the run ends":
        go(page, "done")
        assert not page.run.nextOpen
    else:
        ref = page.run.experiment["ref"]
        experiments = page.screen.shown.bridges.experiments
        other = next(o["ref"] for o in experiments.offers if o["ref"] != ref)
        experiments.open(other)
        page.screen.shown.settle()
        experiments.open(ref)
        page.screen.shown.settle()
        assert page.run.nextOpen
    assert float(page.run.values["vds"]) == 0.7
