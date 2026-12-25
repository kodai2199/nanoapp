# ruff: noqa: F811
"""The window review's findings (M8 fix 3): Esc and Stop, Compare closed and visible, a result from
another project, a refused offer, a run going, words in the window's language; by real QML and QTest events."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from nanoapp.bridges import analyses as analyses_module
from nanoapp.bridges.base import said
from nanoapp_core.problems import Problem
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import quick_run, stamp
from tests.screens.test_analyse_form import (  # noqa: F401, F811 (fixtures)
    FIT,
    Started,
    analysis_block,
    fill,
    form,
    lab,
    open_form,
    start_enabled,
    started,
    world,
)
from tests.screens.test_analyse_sheet import ask, install, sheet  # noqa: F401, F811 (fixtures)
from tests.screens.test_runs_screen_scope_and_moves import (
    SHIFT,
    choose,
    click_row,
    menu_entries,
    open_menu,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)


def two_chosen(screen: RunsScreen) -> None:
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    assert len(screen.runs.selection) == 2


def comparing(screen: RunsScreen) -> bool:
    return bool(screen.handle("compareView").property("visible"))


def test_esc_does_not_close_the_form_while_the_analysis_runs_and_stop_is_still_there(
    runs_screen: Make,
    lab: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()

    class Runner:
        def stop(self) -> bool:
            release.set()
            return True

    def work(runner, ref, folders, params, chosen, owner, per_sample, stopped):
        release.wait(10)
        return "", "stopped", ""

    monkeypatch.setattr(analyses_module, "_runner", lambda _folders: Runner())
    monkeypatch.setattr(analyses_module, "_work", work)
    screen = runs_screen(world)
    open_form(screen)
    fill(screen, "width", "1e-6")
    fill(screen, "length", "2e-6")
    screen.wait(lambda: start_enabled(screen), "Start enabled")
    screen.shown.click(screen.handle("analyseForm.startButton"))
    screen.wait(lambda: bool(screen.shown.bridges.analyses.running), "running")
    screen.key(Qt.Key.Key_Escape)
    screen.shown.settle()
    assert form(screen).property("opened")
    release.set()
    screen.wait(lambda: not screen.shown.bridges.analyses.running, "ended")
    screen.wait(lambda: not form(screen).property("opened"), "the form closed")


def test_an_analysis_that_ends_in_error_says_so_under_the_form(
    runs_screen: Make,
    lab: None,
    started: Started,
) -> None:
    screen = runs_screen(world)
    open_form(screen)
    screen.shown.bridges.analyses.finished.emit(
        "", "error", said(Problem("error", {"detail": "boom"}))
    )
    screen.wait(lambda: form(screen).property("error") != "", "the error")
    assert (
        form(screen).property("error") == "The analysis failed. The plugin says: “boom”"
    )


def test_a_refused_offer_says_why_instead_of_no_analysis(
    runs_screen: Make,
    lab: None,
) -> None:
    screen = runs_screen(world)
    shutil.rmtree(screen.rows()[0]["folder"])
    ask(screen)
    screen.wait(lambda: sheet(screen).property("error") != "", "the refusal")
    assert screen.handle("analyseSheet.errorLine").property("visible")
    assert not screen.handle("analyseSheet.emptyLine").property("visible")


def test_a_choice_the_form_refuses_leaves_the_sheet_open_with_the_reason(
    runs_screen: Make,
    lab: None,
) -> None:
    screen = runs_screen(world)
    ask(screen)
    screen.wait(lambda: sheet(screen).property("entries"), "the analyses")
    shutil.rmtree(screen.rows()[0]["folder"])  # gone after the list was drawn
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: sheet(screen).property("error") != "", "the reason")
    assert sheet(screen).property("opened")
    assert screen.handle("analyseSheet.errorLine").property("visible")


def test_leaving_the_comparison_lets_the_bridge_go_of_it(runs_screen: Make) -> None:
    screen = runs_screen(world)
    two_chosen(screen)
    screen.key(Qt.Key.Key_C)
    screen.wait(lambda: comparing(screen), "the comparison")
    compare = screen.shown.bridges.compare
    screen.wait(lambda: compare.count == 2, "two runs read")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not comparing(screen), "the list again")
    screen.wait(lambda: compare.count == 0, "the comparison let go")


def test_the_comparison_is_there_again_after_another_section(runs_screen: Make) -> None:
    screen = runs_screen(world)
    two_chosen(screen)
    screen.key(Qt.Key.Key_C)
    compare = screen.shown.bridges.compare
    screen.wait(lambda: compare.count == 2 and not compare.loading, "two runs read")
    screen.handle("").item().setProperty("visible", False)
    screen.wait(lambda: compare.count == 0, "let go while out of sight")
    screen.handle("").item().setProperty("visible", True)
    screen.wait(lambda: compare.count == 2 and compare.plots, "read again")


def test_a_comparison_left_open_does_not_follow_into_another_project(
    runs_screen: Make,
) -> None:
    def two_projects(project: Path) -> None:
        world(project)
        (project.parent / "Other").mkdir()

    screen = runs_screen(two_projects)
    two_chosen(screen)
    screen.key(Qt.Key.Key_C)
    compare, shell = screen.shown.bridges.compare, screen.shown.bridges.shell
    screen.wait(lambda: compare.count == 2 and not compare.loading, "two runs read")
    shell.leaveProject()
    screen.wait(lambda: not shell.project, "the projects")
    assert shell.chooseProject("Other")
    shell.setSection("runs")
    screen.settle_list()
    assert not comparing(screen) and compare.count == 0


def test_the_compare_button_and_the_menu_entry_need_two_runs_and_open_the_comparison(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    click_row(screen, 0)
    assert not screen.handle("compareButton").property("enabled")
    open_menu(screen)
    assert menu_entries(screen)["compare"].get("off") is True
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.handle("rowMenu").property("opened"), "menu closed")
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.wait(lambda: len(screen.runs.selection) == 2, "two chosen")
    assert screen.handle("compareButton").property("enabled")
    open_menu(screen)
    assert menu_entries(screen)["compare"].get("off") is not True
    choose(screen, "compare")
    screen.wait(lambda: comparing(screen), "the comparison by the menu")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not comparing(screen), "the list again")
    screen.shown.click(screen.handle("compareButton").item())
    screen.wait(lambda: comparing(screen), "the comparison by the button")


def test_a_result_saved_in_another_project_opens_and_closes_a_comparison_under_it(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    other = quick_run(
        screen.project.parent / "h" / "result", started=stamp(60), name="R1"
    )
    two_chosen(screen)
    screen.key(Qt.Key.Key_C)
    screen.wait(lambda: comparing(screen), "the comparison")
    screen.shown.bridges.analyses.finished.emit(str(other), "done", {})
    screen.wait(lambda: screen.is_opened(), "the result opened")
    assert screen.runs.opened["folder"] == str(other)
    assert not comparing(screen)


def test_tab_in_the_comparison_reaches_the_exports_and_the_plot(
    runs_screen: Make, lab: None
) -> None:
    screen = runs_screen(world)
    two_chosen(screen)
    screen.key(Qt.Key.Key_C)
    compare = screen.shown.bridges.compare
    screen.wait(lambda: compare.count == 2 and not compare.loading, "two runs read")
    screen.focus_on(screen.handle("compareView.exportPng").item())
    names = []
    while screen.focus_name() != "settingsRow" and len(names) < 20:
        screen.key(Qt.Key.Key_Tab)
        item = screen.shown.window.activeFocusItem()
        names.append(item.property("text") or screen.focus_name())
    assert names[:2] == ["Export CSV", "Logarithmic scale"]
    assert names[-1] == "settingsRow"
    last = names[-2]
    screen.key(Qt.Key.Key_Backtab)  # and back
    item = screen.shown.window.activeFocusItem()
    assert (item.property("text") or screen.focus_name()) == last
