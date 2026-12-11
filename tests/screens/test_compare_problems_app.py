"""Why a comparison is refused, in the app's language: the core gives the code (a run still
being recorded) and the run, QML words it, and the note under the comparison is re-worded when the
language is switched while it is shown."""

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
    for n in range(2):
        quick_run(project / f"r{n}", started=stamp(n * 5), name=f"S{n + 1}")


def test_a_run_still_recording_is_worded_and_re_worded_on_a_language_switch(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    assert screen.shown.bridges.language.setLanguage("en")
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.key(Qt.Key.Key_C)
    screen.wait(lambda: bool(screen.find("compareView").property("visible")), "view")
    note = screen.find("compareNote")
    screen.shown.bridges.compare.refused.emit("compare", "still-recording", "Live")
    screen.wait(
        lambda: (
            note.property("text")
            == "Could not compare the runs: run Live is still being recorded; "
            "compare it once it has finished."
        ),
        "the English words",
    )
    assert screen.shown.bridges.language.setLanguage("it")
    screen.wait(
        lambda: "Live" in note.property("text") and "registr" in note.property("text"),
        "the Italian words",
    )


def test_the_note_is_on_its_own_line_and_never_cut(runs_screen: Make) -> None:
    screen = runs_screen(world)
    assert screen.shown.bridges.language.setLanguage("it")  # the longer words
    screen.shown.window.resize(960, 600)
    screen.wait(lambda: screen.shown.window.width() == 960, "the size")
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.key(Qt.Key.Key_C)
    screen.wait(lambda: bool(screen.find("compareView").property("visible")), "view")
    screen.shown.bridges.compare.refused.emit("compare", "still-recording", "Live")
    note = screen.find("compareNote")
    screen.wait(lambda: note.property("text") != "", "the note")
    screen.shown.settle()
    assert note.property("truncated") is False
