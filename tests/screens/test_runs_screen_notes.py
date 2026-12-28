"""The notes of an opened run and the Edit details sheet: what is typed is saved in its own run, and
only what is changed is written."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from nanoapp.bridges.runs import notes
from nanoapp_core.tidy import edit_run
from tests.harness.runs import Make, RunsScreen, record_of
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen import choose, open_row_menu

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


def test_esc_from_a_box_come_back_to_saves_what_was_refused(runs_screen: Make) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("b")
    card = screen.handle("view.details").item()
    said: list[str] = []
    card.notesCommitted.connect(lambda folder, text: said.append(text))
    card.setProperty("unsaved", True)
    screen.focus_on(screen.handle("view.details.notesField.field"))
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.is_opened(), "the list")
    assert said == ["of b"]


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
    real, refused = notes.set_notes, []

    def once(*args, **more):
        monkeypatch.setattr(notes, "set_notes", real)
        refused.append(args)
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(notes, "set_notes", once)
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


@pytest.mark.parametrize("text", ["of b", "wrong"], ids=["put back", "as they are"])
def test_the_sheet_saves_what_it_shows_over_refused_notes(
    runs_screen: Make, monkeypatch, text: str
) -> None:
    """By its own write: the one of the held notes goes on being refused."""
    screen = runs_screen(two_runs)
    screen.open_run("b")
    disk = Disk(monkeypatch)
    disk.full = True
    disk.go.set()
    write_notes(screen, "wrong")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.runs.heldNotes, "the refusal")
    sheet = screen.handle("editSheet")
    sheet.edit(str(screen.project / "b"), "B", "", "wrong", "of b")
    screen.wait(lambda: sheet.property("opened"), "the sheet")
    assert sheet.property("changed")  # as it is, too: Save writes them
    screen.handle("editSheet.notesField").setProperty("text", text)
    sheet.save()
    screen.wait(lambda: not sheet.property("opened"), "saved")
    screen.settle()
    assert screen.runs.heldNotes == {} and notes_of(screen, "b") == text


def test_an_export_shows_its_run_after_a_new_name(runs_screen: Make) -> None:
    screen = runs_screen(two_runs)
    screen.runs.export(str(screen.project / "a"), "csv")
    root = screen.one("runsScreen")
    screen.wait(lambda: root.property("messageFolder"), "exported")
    screen.runs.editDetails(str(screen.project / "a"), {"name": "device A"})
    screen.wait(lambda: not (screen.project / "a").exists(), "the new name")
    screen.settle()
    assert Path(root.property("messageFolder")).is_dir()


def test_a_box_cleared_while_its_text_is_being_saved_is_saved_empty(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    real, begun, go = notes.set_notes, threading.Event(), threading.Event()

    def slow(*args, **more):
        begun.set()
        assert go.wait(20)
        return real(*args, **more)

    monkeypatch.setattr(notes, "set_notes", slow)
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

    def full(*args, **more):
        refused.append(args)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(notes, "set_notes", full)
    write_notes(screen, "typed and refused")
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: refused and not screen.runs.launching(), "the refusal")
    edit_run(screen.project / "a", notes="theirs")
    screen.runs.reload()
    screen.wait(lambda: screen.runs.opened["notes"] == "theirs", "read again")
    assert box_text(screen) == "typed and refused"


def test_a_run_trashed_while_it_is_being_read_does_not_open(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    monkeypatch.setattr("nanoapp.bridges.trash.move_to_trash", lambda path: (True, ""))
    asked = []
    experiments = screen.shown.bridges.experiments
    monkeypatch.setitem(vars(experiments), "refresh", lambda: asked.append(True))
    real, read, go = screen.runs._reader, threading.Event(), threading.Event()

    def held(path):
        work = real(path)

        def later():
            found = work()
            read.set()
            assert go.wait(20)
            return found

        return later

    monkeypatch.setitem(vars(screen.runs), "_reader", held)
    folder = str(screen.project / "a")
    screen.runs.open(folder)
    screen.wait(read.is_set, "the record read")
    screen.runs.trashMany([folder])
    screen.wait(lambda: asked, "the last experiments asked again")
    go.set()
    screen.wait(lambda: not screen.runs.launching(), "all jobs")
    screen.settle()
    assert not screen.is_opened()


class Disk:
    """The notes' writes: held while `slow`, refused while `full`."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.begun, self.go, self.full = threading.Event(), threading.Event(), False
        real = notes.set_notes

        def write(*args, **more):
            self.begun.set()
            assert self.go.wait(20)
            if self.full:
                raise OSError(28, "No space left on device")
            return real(*args, **more)

        monkeypatch.setattr(notes, "set_notes", write)


def leave(screen: RunsScreen, way: str) -> None:
    if way == "esc":
        screen.key(Qt.Key.Key_Escape)
    elif way == "section":
        screen.key(Qt.Key.Key_2, CTRL)
    elif way == "another run":
        screen.runs.openLinked(str(screen.project / "b"))
    else:
        screen.shown.window.leaveProject(False)


WAYS = ["esc", "section", "another run", "project"]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("full", [False, True])
def test_a_note_ends_on_its_run_or_comes_back_in_its_box(
    runs_screen: Make, monkeypatch, way: str, full: bool
) -> None:
    """However its page is left, with the write slow and maybe refused in the end."""
    screen = runs_screen(two_runs)
    screen.open_run("a")
    disk = Disk(monkeypatch)
    write_notes(screen, "vg swept")
    leave(screen, way)
    screen.wait(disk.begun.is_set, "the write")
    shell = screen.shown.bridges.shell
    if way == "esc":
        screen.wait(lambda: not screen.is_opened(), "the page left at once")
    elif way == "another run":
        screen.wait(lambda: screen.runs.opened.get("name") == "B", "b")
        assert box_text(screen) == "of b"
    elif way == "project":
        screen.wait(lambda: not shell.project, "the project left")
    disk.full = full
    disk.go.set()
    screen.wait(lambda: not screen.runs.launching(), "the write over")
    assert notes_of(screen, "b") == "of b"
    if not full:
        assert notes_of(screen, "a") == "vg swept" and screen.runs.heldNotes == {}
        return
    assert notes_of(screen, "a") == ""
    said = screen.one("statusLine").property("notice")
    assert said == "The notes of a are not saved yet"
    if way == "project":
        shell.chooseProject("g")
        screen.wait(lambda: shell.project == "g", "the project again")
    shell.setSection("runs")
    screen.settle_list()
    screen.runs.open(str(screen.project / "a"))
    screen.wait(lambda: screen.runs.opened.get("name") == "A", "a again")
    screen.settle()
    assert box_text(screen) == "vg swept"


def test_a_refused_note_is_saved_when_its_box_is_left_again(
    runs_screen: Make, monkeypatch
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    disk = Disk(monkeypatch)
    disk.full = True
    disk.go.set()
    write_notes(screen, "vg swept")
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: screen.present("notesUnsaved"), "the words under the box")
    disk.full = False
    screen.focus_on(screen.handle("view.details.notesField.field"))
    screen.key(Qt.Key.Key_Tab, None)
    screen.wait(lambda: notes_of(screen, "a") == "vg swept", "saved")
    screen.wait(lambda: not screen.present("notesUnsaved"), "the words gone")


@pytest.mark.parametrize("full", [False, True])
def test_the_window_closes_only_once_the_note_is_saved_or_given_up(
    runs_screen: Make, monkeypatch, full: bool
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    disk, window, run = (
        Disk(monkeypatch),
        screen.shown.window,
        screen.shown.bridges.run,
    )
    write_notes(screen, "vg swept")  # still in the box
    assert window.close() is False
    screen.wait(disk.begun.is_set, "the write")
    disk.full = full
    disk.go.set()
    if full:
        screen.wait(lambda: run.leaving == "asking", "the question")
        assert run.leaveFacts["notes"] == ["a"]
        assert "a" in screen.one("leavingNotes").property("text")
        assert screen.one("leavingConfirm").property("text") == "Quit anyway"
        run.leaveStay()
        assert window.isVisible() and box_text(screen) == "vg swept"
        assert window.close() is False
        screen.wait(lambda: run.leaving == "asking", "the question again")
        run.leaveConfirm()
    screen.wait(lambda: not window.isVisible(), "the window closed")
    assert notes_of(screen, "a") == ("" if full else "vg swept")


@pytest.mark.parametrize("full", [False, True])
def test_a_rows_export_opens_and_closes_nothing(
    runs_screen: Make, monkeypatch, full: bool
) -> None:
    from nanoapp.bridges.runs import bridge

    begun, go, asked = threading.Event(), threading.Event(), []

    def slow(folder, kind):
        asked.append((folder.name, kind))
        begun.set()
        assert go.wait(20)
        if full:
            raise OSError(28, "No space left on device")
        return [str(folder / "exports" / f"points.{kind}")]

    monkeypatch.setattr(bridge, "_write_export", slow)
    screen = runs_screen(two_runs)
    screen.settle_list()
    screen.key(Qt.Key.Key_Down)  # from b to a
    open_row_menu(screen)
    choose(screen, "rowMenu", "csv")
    screen.wait(begun.is_set, "the export")
    assert not screen.is_opened()
    screen.open_run("b")
    write_notes(screen, "typed meanwhile")
    go.set()
    screen.wait(lambda: not screen.runs.launching(), "the export over")
    screen.settle()
    assert screen.runs.opened.get("name") == "B" and asked == [("a", "csv")]
    assert box_text(screen) == "typed meanwhile"
    if not full:
        folder = screen.one("runsScreen").property("messageFolder")
        assert folder == str(screen.project / "a")


@pytest.mark.parametrize("way", ["trash", "move", "part of a trash"])
def test_the_counts_and_the_last_experiments_follow_the_runs_that_went(
    runs_screen: Make, monkeypatch, way: str
) -> None:
    screen = runs_screen(two_runs)
    bridges = screen.shown.bridges

    def count() -> int:
        return {p["name"]: p["runs"] for p in bridges.projects.projects}["g"]

    screen.wait(lambda: bridges.experiments.latest and count() == 2, "both runs")

    def bin_it(path: Path):
        if way != "trash" and path.name == "b":
            return False, "no trash here"
        path.rename(screen.project.parent.parent / path.name)
        return True, ""

    monkeypatch.setattr("nanoapp.bridges.trash.move_to_trash", bin_it)
    both = [str(screen.project / name) for name in "ab"]
    if way == "move":
        screen.runs.moveToNew(both, "elsewhere")
    else:
        screen.runs.trashMany(both)
    left = 1 if way == "part of a trash" else 0
    screen.wait(lambda: count() == left, "the count")
    screen.wait(lambda: len(bridges.experiments.latest) == left, "the last used")


def test_a_run_opened_from_elsewhere_ends_the_comparison(runs_screen: Make) -> None:
    screen = runs_screen(two_runs)
    screen.settle_list()
    screen.key(Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    screen.wait(lambda: len(screen.runs.selection) == 2, "two chosen")
    screen.key(Qt.Key.Key_C)
    page = screen.one("runsScreen")
    screen.wait(lambda: page.property("comparing"), "the comparison")
    screen.runs.openLinked(str(screen.project / "a"))
    screen.wait(screen.is_opened, "the run")
    screen.settle()
    assert not page.property("comparing")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.is_opened(), "the list")
    assert not page.property("comparing")


@pytest.mark.parametrize("starts", [True, False])
def test_an_update_asks_about_the_note_being_typed_and_again_if_it_fails(
    runs_screen: Make, monkeypatch, tmp_path: Path, starts: bool
) -> None:
    screen = runs_screen(two_runs)
    screen.open_run("a")
    health, run = screen.shown.bridges.health, screen.shown.bridges.run
    window, tried = screen.shown.window, []

    def start(script: Path) -> None:
        tried.append(script)
        if not starts:
            raise OSError(12, "Cannot allocate memory")

    health.starter, health.quitter = start, window.close
    health._script = tmp_path / "update.sh"
    disk = Disk(monkeypatch)
    disk.full = True
    disk.go.set()
    write_notes(screen, "vg swept")  # still in the box
    health.askToLeave()
    screen.wait(lambda: run.leaving == "asking", "the question")
    assert run.leaveFacts["notes"] == ["a"] and tried == []
    run.leaveConfirm()
    screen.wait(lambda: tried, "the update started")
    if starts:
        screen.wait(lambda: not window.isVisible(), "the window closed")
        return
    screen.settle()
    assert window.close() is False
    screen.wait(lambda: run.leaving == "asking", "the question again")
    assert run.leaveFacts["notes"] == ["a"]


@pytest.mark.parametrize("what", ["projects", "users"])
def test_held_notes_go_with_the_project_or_user_in_the_trash(
    runs_screen: Make, monkeypatch, what: str
) -> None:
    screen = runs_screen(two_runs)
    disk = Disk(monkeypatch)
    disk.full = True
    disk.go.set()
    screen.runs.setNotes(str(screen.project / "a"), "vg swept")
    screen.wait(
        lambda: any(n["refused"] for n in screen.runs.heldNotes.values()), "refused"
    )
    gone = screen.project if what == "projects" else screen.project.parent
    getattr(screen.shown.bridges, what).trashed.emit(str(gone))
    assert screen.runs.heldNotes == {}
