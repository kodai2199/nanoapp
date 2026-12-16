"""Why a comparison is refused, in the app's language: the core gives the code (a run still
being recorded) and the run, QML words it, and the note under the comparison is re-worded when the
language is switched while it is shown."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from nanoapp.bridges.base import said
from nanoapp_core.problems import Problem

from tests.harness.runs import Make
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen_scope_and_moves import SHIFT, click_row

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)


def world(project: Path) -> None:
    for n in range(2):
        quick_run(project / f"r{n}", started=stamp(n * 5), name=f"S{n + 1}")


def test_the_note_is_on_its_own_line_and_never_cut(runs_screen: Make) -> None:
    screen = runs_screen(world)
    assert screen.shown.bridges.language.setLanguage("it")  # the longer words
    screen.shown.window.resize(1024, 768)
    screen.wait(lambda: screen.shown.window.width() == 1024, "the size")
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.key(Qt.Key.Key_C)
    screen.wait(lambda: screen.handle("compareView").shown(), "view")
    screen.shown.bridges.compare.refusedProblem.emit(
        "compare", said(Problem("still-recording", {"run": "Live"}))
    )
    note = screen.handle("compareView.noteLine")
    screen.wait(lambda: note.property("text") != "", "the note")
    screen.shown.settle()
    assert note.property("truncated") is False
