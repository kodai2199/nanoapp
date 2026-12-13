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
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)


def world(project: Path) -> None:
    for n in range(2):
        quick_run(project / f"r{n}", started=stamp(n * 5), name=f"S{n + 1}")


def test_a_run_still_recording_is_worded_and_re_worded_on_a_language_switch(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    assert act(screen.shown.bridges.language, "setLanguage", code="en")["ok"]
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.key(Qt.Key.Key_C)
    screen.wait(lambda: screen.handle("compareView").shown(), "view")
    note = screen.handle("compareView.noteLine")
    screen.shown.bridges.compare.refusedProblem.emit(
        "compare", said(Problem("still-recording", {"run": "Live"}))
    )
    screen.wait(
        lambda: (
            note.property("text")
            == "Could not compare the runs: “Live” is still being recorded; "
            "it can be used once it has ended."
        ),
        "the English words",
    )
    assert act(screen.shown.bridges.language, "setLanguage", code="it")["ok"]
    screen.wait(
        lambda: "Live" in note.property("text") and "registr" in note.property("text"),
        "the Italian words",
    )


def test_the_note_is_on_its_own_line_and_never_cut(runs_screen: Make) -> None:
    screen = runs_screen(world)
    assert act(screen.shown.bridges.language, "setLanguage", code="it")[
        "ok"
    ]  # the longer words
    screen.shown.window.resize(960, 600)
    screen.wait(lambda: screen.shown.window.width() == 960, "the size")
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
