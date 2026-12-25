"""The notes of an opened run and the Edit details sheet: what is typed is saved in its own run, and
only what is changed is written."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt

from nanoapp.bridges.runs import bridge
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
    screen.settle_list()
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


def test_a_note_whose_write_was_refused_is_saved_by_the_sheet(
    runs_screen: Make, monkeypatch
) -> None:
    """The sheet shows it: what it shows is what it saves, with a new name or without."""
    screen = runs_screen(two_runs)
    screen.open_run("a")
    real, refused = bridge._write_notes, []

    def once(*args):
        monkeypatch.setattr(bridge, "_write_notes", real)
        refused.append(args)
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(bridge, "_write_notes", once)
    write_notes(screen, "probe 3 was lifted")
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: refused and not screen.runs.launching(), "the refusal")
    screen.wait(lambda: screen.runs.opened["notes"] == "", "nothing saved")
    screen.runs.moveToNew([screen.runs.opened["folder"]], "elsewhere")  # a new folder
    screen.wait(lambda: "elsewhere" in screen.runs.opened["folder"], "moved")
    assert box_text(screen) == "probe 3 was lifted"
    screen.key(Qt.Key.Key_F2)
    screen.wait(lambda: screen.handle("editSheet").property("opened"), "the sheet")
    screen.settle_list()
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("device A")
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.runs.opened.get("name") == "device A", "the new name")
    record = record_of(Path(screen.runs.opened["folder"]))
    assert record["notes"] == "probe 3 was lifted" == box_text(screen)


def test_a_box_cleared_while_its_text_is_being_saved_is_saved_empty(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    real, begun, go = bridge._write_notes, threading.Event(), threading.Event()

    def slow(*args):
        begun.set()
        assert go.wait(20)
        return real(*args)

    monkeypatch.setattr(bridge, "_write_notes", slow)
    write_notes(screen, "x")
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(begun.is_set, "the first write")
    screen.focus_on(screen.handle("view.details.notesField.field"))
    screen.key(Qt.Key.Key_A, CTRL)
    screen.key(Qt.Key.Key_Backspace)
    screen.key(Qt.Key.Key_Tab, None)
    go.set()
    screen.wait(lambda: not screen.runs.launching(), "both writes")
    assert (box_text(screen), notes_of(screen, "a")) == ("", "")


def test_a_long_name_loses_only_the_letter_taken_and_a_space_is_no_change(
    runs_screen: Make,
) -> None:
    def prepare(project: Path) -> None:
        quick_run(project / "a", name=LONG.strip(), sample="chip 1")

    screen = runs_screen(prepare)
    screen.key(Qt.Key.Key_F2)
    sheet = screen.handle("editSheet")
    screen.wait(lambda: sheet.property("opened"), "the sheet")
    screen.settle_list()
    screen.key(Qt.Key.Key_End)
    screen.key(Qt.Key.Key_Backspace)
    assert screen.handle("editSheet.nameField").property("text") == LONG.strip()[:-1]
    sheet.edit(str(screen.project / "a"), "A", "", "", "")
    screen.settle_list()
    screen.key(Qt.Key.Key_End)
    screen.key(Qt.Key.Key_Space)
    assert not sheet.property("changed")


def test_a_link_followed_from_the_notes_box_saves_them_first(runs_screen: Make) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    write_notes(screen, "seen in b")
    screen.handle("view").openLinked(str(screen.project / "b"))
    screen.wait(lambda: screen.runs.opened.get("name") == "B", "the other run")
    screen.wait(lambda: notes_of(screen, "a") == "seen in b", "a's notes")
    assert box_text(screen) == "of b"


def test_a_refused_note_stays_when_the_notes_on_the_disk_change(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    refused = []

    def full(*args):
        refused.append(args)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(bridge, "_write_notes", full)
    write_notes(screen, "typed and refused")
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: refused and not screen.runs.launching(), "the refusal")
    edit_run(screen.project / "a", notes="theirs")
    screen.runs.reload()
    screen.wait(lambda: screen.runs.opened["notes"] == "theirs", "read again")
    assert box_text(screen) == "typed and refused"


def test_what_is_typed_after_esc_while_the_notes_are_saved_is_saved_too(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    real, begun, go = bridge._write_notes, threading.Event(), threading.Event()

    def slow(*args):
        begun.set()
        assert go.wait(20)
        return real(*args)

    monkeypatch.setattr(bridge, "_write_notes", slow)
    write_notes(screen, "vg swept")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(begun.is_set, "the write")
    assert screen.is_opened()
    screen.key(Qt.Key.Key_End)
    screen.shown.type(", probe 3 lifted")
    go.set()
    screen.wait(lambda: not screen.is_opened(), "the run left")
    assert notes_of(screen, "a") == "vg swept, probe 3 lifted"


def test_a_later_save_does_not_close_a_run_whose_notes_were_refused_on_leaving(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    going = {screen.project / "a"}
    monkeypatch.setattr(screen.runs, "_active", lambda: going)
    write_notes(screen, "typed while it goes")
    screen.key(Qt.Key.Key_Escape)
    screen.settle()
    assert screen.is_opened() and box_text(screen) == "typed while it goes"
    going.clear()  # the run ends
    screen.focus_on(screen.handle("view.details.notesField.field"))
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: notes_of(screen, "a") == "typed while it goes", "saved")
    screen.settle_list()
    assert screen.is_opened()


def test_a_run_trashed_while_it_is_being_read_does_not_open(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    monkeypatch.setattr("nanoapp.bridges.trash.move_to_trash", lambda path: (True, ""))
    asked = []
    experiments = screen.shown.bridges.experiments
    monkeypatch.setattr(experiments, "refresh", lambda: asked.append(True))
    real, read, go = screen.runs._reader, threading.Event(), threading.Event()

    def held(path):
        work = real(path)

        def later():
            found = work()
            read.set()
            assert go.wait(20)
            return found

        return later

    monkeypatch.setattr(screen.runs, "_reader", held)
    folder = str(screen.project / "a")
    screen.runs.open(folder)
    screen.wait(read.is_set, "the record read")
    screen.runs.trashMany([folder])
    screen.wait(lambda: asked, "the last experiments asked again")
    go.set()
    screen.wait(lambda: not screen.runs.launching(), "all jobs")
    screen.settle()
    assert not screen.is_opened()
