"""The notes of an opened run and the Edit details sheet: what is typed is saved in its own run, and
only what is changed is written."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from nanoapp_core.tidy import edit_run
from tests.harness.runs import Make, RunsScreen, record_of
from tests.runs_support import quick_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)

CTRL = Qt.KeyboardModifier.ControlModifier
LONG = "a long name " * 10


def two_runs(project: Path) -> None:
    quick_run(project / "a", started=stamp(0), name="A")
    quick_run(project / "b", started=stamp(5), name="B", notes="of b")


def write_notes(screen: RunsScreen, text: str) -> None:
    """Open run's Notes focused, all of it typed anew; nothing leaves the field."""
    screen.settle()  # the page opened takes the focus first
    screen.focus_on(screen.handle("view.details.notesField.field"))
    assert screen.focus_name() == "runNotesInput"
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type(text)


def box_text(screen: RunsScreen) -> str:
    return screen.handle("view.details.notesField.field").property("text")


def notes_of(screen: RunsScreen, folder: str) -> str:
    return record_of(screen.project / folder).get("notes", "")


def test_notes_typed_on_one_run_never_reach_the_next(runs_screen: Make) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    write_notes(screen, "gate leaks")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: notes_of(screen, "a") == "gate leaks", "a's notes saved")
    screen.wait(lambda: not screen.is_opened(), "the list")
    screen.open_run("b")
    assert box_text(screen) == "of b"
    screen.focus_on(screen.handle("view.details.notesField.field"))
    screen.key(Qt.Key.Key_Tab, None)
    screen.settle_list()
    assert notes_of(screen, "b") == "of b"


def test_notes_changed_elsewhere_reach_a_box_typed_in_before(runs_screen: Make) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    write_notes(screen, "mine")
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: screen.runs.opened.get("notes") == "mine", "saved")
    edit_run(screen.project / "a", notes="theirs")
    screen.runs.reload()
    screen.wait(lambda: box_text(screen) == "theirs", "the new notes in the box")
    write_notes(screen, "half typed")
    edit_run(screen.project / "a", notes="theirs again")
    screen.runs.reload()
    screen.wait(lambda: screen.runs.opened["notes"] == "theirs again", "read again")
    assert box_text(screen) == "half typed"  # what is being typed is not taken away


def test_the_sheet_holds_the_notes_just_typed_and_a_new_name_keeps_them(
    runs_screen: Make,
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    write_notes(screen, "gate leaks")
    screen.key(Qt.Key.Key_F2)
    screen.wait(lambda: screen.handle("editSheet").property("opened"), "the sheet")
    shown = screen.handle("editSheet.notesField.field").property("text")
    assert shown == "gate leaks"
    screen.wait(lambda: notes_of(screen, "a") == "gate leaks", "saved")
    screen.settle_list()
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("device A")
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.runs.opened.get("name") == "device A", "the new name")
    record = record_of(Path(screen.runs.opened["folder"]))
    assert (record["name"], record["notes"]) == ("device A", "gate leaks")


def test_the_sheet_writes_only_what_was_changed_in_it(runs_screen: Make) -> None:
    """The list is older than the disk, and the name is longer than the field takes."""

    def prepare(project: Path) -> None:
        quick_run(project / "a", name=LONG, sample="chip 1", notes="old")

    screen = runs_screen(prepare)
    edit_run(screen.project / "a", notes="written elsewhere")
    screen.key(Qt.Key.Key_F2)
    screen.wait(lambda: screen.handle("editSheet").property("opened"), "the sheet")
    assert not screen.handle("editSheet").property("changed")
    screen.key(Qt.Key.Key_Tab, None)
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("chip 2")
    screen.key(Qt.Key.Key_Return)
    screen.wait(
        lambda: record_of(screen.project / "a").get("sample") == "chip 2", "the sample"
    )
    record = record_of(screen.project / "a")
    assert (record["name"], record["notes"]) == (LONG, "written elsewhere")
