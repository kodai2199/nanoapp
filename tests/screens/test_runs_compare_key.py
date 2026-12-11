"""Key C on the Runs screen (M8 step 7a): two or more runs selected open the Compare view on them, by
real QML and QTest events."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from tests.runs_screen_support import Make
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen_scope_and_moves import SHIFT, click_row

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.runs_screen_support",
    "tests.runs_support",
)


def world(project: Path) -> None:
    for n in range(3):
        quick_run(project / f"r{n}", started=stamp(n * 5), name=f"S{n + 1}")


def test_c_opens_the_comparison_of_the_selected_runs_and_esc_leaves_it(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    chosen = list(screen.runs.selection)
    assert len(chosen) == 2
    screen.key(Qt.Key.Key_C)
    screen.wait(
        lambda: bool(screen.find("compareView").property("visible")), "the comparison"
    )
    assert [
        str(i) for i in screen.find("compareView").property("runIds").toVariant()
    ] == chosen
    assert not screen.find("runsList").property("visible")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(
        lambda: not screen.find("compareView").property("visible"), "the list again"
    )
    assert screen.find("runsList").property("visible")
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")


def test_c_with_one_run_selected_does_nothing(runs_screen: Make) -> None:
    screen = runs_screen(world)
    click_row(screen, 0)
    screen.key(Qt.Key.Key_C)
    screen.shown.settle()
    assert not screen.find("compareView").property("visible")
    assert screen.find("runsList").property("visible")
