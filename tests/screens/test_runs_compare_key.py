"""Key C on the Runs screen (M8 step 7a): two or more runs selected open the Compare view on them, by
real QML and QTest events."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from tests.harness.runs import Make
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen_scope_and_moves import click_row

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)


def world(project: Path) -> None:
    for n in range(3):
        quick_run(project / f"r{n}", started=stamp(n * 5), name=f"S{n + 1}")


def test_c_with_one_run_selected_does_nothing(runs_screen: Make) -> None:
    screen = runs_screen(world)
    click_row(screen, 0)
    section, chosen, focus = (
        screen.section(),
        list(screen.runs.selection),
        screen.focus_id(),
    )
    screen.key(Qt.Key.Key_C)
    screen.shown.settle()
    assert screen.section() == section
    assert list(screen.runs.selection) == chosen
    assert screen.focus_id() == focus
    assert not screen.handle("compareView").property("visible")
    assert screen.handle("listPage").property("visible")
