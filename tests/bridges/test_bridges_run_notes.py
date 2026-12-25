"""The notes of a run, wherever they are typed: the experiment's page (`Run.setNotes`, for the run
`notesRun` or the form) and Runs (`Runs.setNotes`). Each lands on the run it was typed for, or is
held and named by the question of a way out."""

import threading
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import tidy
from nanoapp_core.errors import Refused
from nanoapp_core.runcontrol import Request

from nanoapp.bridges.runs import notes as notes_module
from tests.bridges_support import settle, until
from tests.run_support import RunSet, collect_refusals, open_project, project_folder
from tests.runs_support import quick_run
from nanoapp_core.store import read_json

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"


class Page:
    """The experiment's page on fakes, its runs in real folders."""

    def __init__(self, rs: RunSet) -> None:
        self.rs, self.run, self.runs = rs, rs.run, rs.runs
        open_project(rs)
        rs.experiments.open(REF)
        until(lambda: rs.run.folderName, what="the first check")
        self.control = rs.controls.control

    def folder(self, name: str, notes: str = "") -> Path:
        return quick_run(project_folder(self.rs) / name, notes=notes)

    def show(self, folder: Path | None, notes: str = "", **more: Any) -> None:
        """The run in `folder` as the control tells it: going, unless `more` says otherwise."""
        name = folder.name if folder else "new"
        view = dict(state="running", busy=True, run=name, started=float(len(name)))
        request = Request(REF, {}, notes=notes)
        self.control.show(
            **{**view, "experiment": REF, "request": request, "folder": folder, **more}
        )
        settle()

    def start(self) -> None:
        """The person presses Start; the control has not answered with a folder yet."""
        self.run.start()
        until(lambda: self.control.called("start"), what="the start")
        until(lambda: self.run.view["state"] != "idle", what="starting")

    def type(self, text: str, where: str = "page", folder: Path | None = None) -> None:
        if where == "page":
            self.run.setNotes(str(folder) if folder else self.run.notesRun, text)
        else:
            self.runs.setNotes(str(folder), text)

    def written(self, folder: Path) -> str:
        until(lambda: not self.runs.launching(), what="the writes")
        return read_json(folder / "run.json")["notes"]

    @property
    def held(self) -> dict[str, str]:
        return {Path(at).name: h["text"] for at, h in self.runs.heldNotes.items()}


@pytest.fixture
def page(run_set: RunSet) -> Page:
    return Page(run_set)


@pytest.mark.parametrize("where", ["page", "runs"])
def test_a_going_runs_writer_takes_its_notes_wherever_they_are_typed(page, where):
    one = page.folder("one")
    page.start()
    page.show(one)
    assert page.run.notesRun == str(one)
    page.type("gate leaks", where, one)
    assert page.control.called("set_notes") == [(one, "gate leaks")]
    assert page.run.notes == "gate leaks" and page.held == {}
    page.show(one, "gate leaks", state="done", busy=False)
    assert page.run.notes == "gate leaks"
    page.run.setValue(
        "vds", "0.3"
    )  # the form's now: the next run starts from what it said
    assert (page.run.notesRun, page.run.notes) == ("", "gate leaks")
    page.type("the next one")
    assert page.run.notes == "the next one" and page.held == {}
    assert len(page.control.called("set_notes")) == 1


@pytest.mark.parametrize("where", ["page", "runs"])
def test_notes_its_closing_record_refuses_are_written_once_the_run_is_let_go(
    page, where
):
    one = page.folder("one")
    page.start()
    page.show(one)
    page.control.refuse["set_notes"] = Refused("record closed")
    said = collect_refusals(page.runs.refusedProblem)
    page.type("too late", where, one)
    assert page.held == {"one": "too late"} and page.run.notes == "too late"
    assert [s[:2] for s in said] == [("setNotes", "notes-wait")]
    page.show(one, state="done", busy=False)
    assert page.written(one) == "too late" and page.held == {}
    assert page.run.notes == "too late"


@pytest.mark.parametrize("then", ["stays", "another experiment"])
def test_notes_typed_while_the_run_starts_are_that_runs(page, then):
    before, one = page.folder("before"), page.folder("one")
    page.show(before, "old", state="done", busy=False)
    page.type("form")
    page.start()
    assert page.run.notesRun == ""  # not the last run's, which the view may still know
    page.type("tip replaced")
    if then != "stays":
        page.rs.experiments.open("other:mod:exp")
    page.show(one, "form")
    assert page.control.called("set_notes")[-1] == (one, "tip replaced")
    assert page.written(before) == "form"
    page.rs.experiments.open(REF)
    settle()
    assert page.run.notes == "tip replaced"


def test_a_box_not_left_when_the_run_gets_its_folder_is_still_that_runs(page):
    one = page.folder("one")
    page.start()
    page.show(one)
    page.run.setNotes("", "x")
    assert page.control.called("set_notes") == [(one, "x")] and page.run.notes == "x"


def test_notes_typed_during_a_start_that_is_refused_stay_the_forms(page):
    before = page.folder("before", notes="old")
    page.show(before, "old", state="done", busy=False)
    page.control.refuse["start"] = Refused("no")
    said = collect_refusals(page.run.refusedProblem)
    page.run.start()
    page.run.setNotes("", "for the next")
    until(lambda: said, what="the refusal")
    page.run.setNotes("", "for the next one")  # the box, left only now
    assert (page.run.notesRun, page.run.notes) == ("", "for the next one")
    assert page.written(before) == "old" and page.held == {}


def test_the_next_run_of_a_queue_neither_takes_nor_loses_notes(page):
    one, two = page.folder("one"), page.folder("other two")
    page.type("the form's draft")
    page.show(one, "chip A")
    assert (page.run.notesRun, page.run.notes) == (str(one), "chip A")
    page.show(two, "chip B")
    assert (page.run.notesRun, page.run.notes) == (str(two), "chip B")
    page.type("bubble", folder=one)  # typed for the first, the box left only now
    assert page.written(one) == "bubble"
    assert page.run.notes == "chip B"
    assert [at for at, _ in page.control.called("set_notes")] == [
        one
    ]  # refused: not its
    page.show(two, "chip B", state="done", busy=False)
    assert page.run.notes == "chip B"
    page.run.setValue("vds", "0.3")
    assert page.run.notes == "the form's draft"


def test_the_pages_box_says_what_is_held_and_leaving_it_again_writes(page, monkeypatch):
    one = page.folder("one")
    page.start()
    page.show(one, state="done", busy=False)
    real = notes_module.set_notes

    def full(*args: Any, **more: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(notes_module, "set_notes", full)
    page.type("gate leaks", "runs", one)
    until(lambda: page.runs.heldNotes[str(one)]["refused"], what="the refusal")
    assert page.run.notes == "gate leaks"
    monkeypatch.setattr(notes_module, "set_notes", real)
    page.type("gate leaks")
    assert page.written(one) == "gate leaks" and page.held == {}


def hold_all(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: Any, **more: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(notes_module, "set_notes", full)


def test_held_notes_follow_and_go_with_the_folders_above_them(page, monkeypatch):
    keeper = page.runs.keeper
    hold_all(page, monkeypatch)
    user = project_folder(page.rs).parent
    page.type("deep", "runs", user / "g" / "sub" / "one")
    page.type("near", "runs", user / "gate" / "two")
    until(lambda: not page.runs.launching(), what="the refusals")
    keeper.project_renamed(user / "g", user / "new")
    assert list(page.runs.heldNotes) == [
        str(user / "new" / "sub" / "one"),
        str(user / "gate" / "two"),
    ]
    page.runs.folder_trashed(str(user / "new"))
    assert page.held == {"two": "near"}


def test_held_notes_follow_the_runs_a_failed_move_had_moved(page, monkeypatch):
    one, two = page.folder("one"), page.folder("two")
    page.runs.reload()
    until(lambda: len(page.runs.rows) == 2, what="the list")
    hold_all(page, monkeypatch)
    page.type("near", "runs", one)
    until(lambda: not page.runs.launching(), what="the refusal")
    rename = tidy._rename

    def stuck(run: Path, new: Path, said: str) -> None:
        if run == two:
            raise tidy.Refused("os", said, run)
        rename(run, new, said)

    monkeypatch.setattr(tidy, "_rename", stuck)
    page.runs.moveToNew([str(one), str(two)], "elsewhere")
    assert list(page.runs.heldNotes) == [str(one.parent.with_name("elsewhere") / "one")]


def test_a_refusal_of_what_was_typed_during_a_write_is_said(page, monkeypatch):
    one = page.folder("one")
    real, said = notes_module.set_notes, collect_refusals(page.runs.refusedProblem)

    def fills_up(folder: Path, text: str, **more: Any) -> None:
        if text == "second":
            raise OSError(28, "No space left on device")
        real(folder, text, **more)

    monkeypatch.setattr(notes_module, "set_notes", fills_up)
    page.type("first", "runs", one)
    page.type("second", "runs", one)
    until(lambda: said, what="the refusal")
    assert said[0][:2] == ("setNotes", "notes-held") and page.held == {"one": "second"}
    assert page.written(one) == "first"


# The ways out that quit.


class Quit:
    """A way out that quits, as the window's close and the update ask it."""

    def __init__(self, page: Page) -> None:
        self.page, self.made = page, 0

    def change(self) -> None:
        self.made += 1

    def ask(self) -> None:
        if not self.page.run.gate(self.change, True):
            self.change()

    @property
    def names(self) -> list[str]:
        return self.page.run.leaveFacts.get("notes", [])


def test_a_way_out_asks_before_it_goes_on_and_a_cancel_keeps_the_notes(
    page, monkeypatch
):
    one, out = page.folder("one"), Quit(page)
    page.runs.reload()
    hold_all(page, monkeypatch)
    page.type("lost?", "runs", one)
    out.ask()
    until(lambda: page.run.leaving == "asking", what="the question")
    assert out.names == ["one"] and out.made == 0
    page.run.leaveConfirm()
    assert page.held == {
        "one": "lost?"
    }  # agreed to, not thrown away: the zero may fail
    page.rs.base.instruments.hub.renew()  # Cancel at the zero sheet
    out.ask()
    until(lambda: page.run.leaving == "asking", what="the question again")
    assert out.names == ["one"]


def test_the_question_of_a_going_run_names_and_gives_up_only_the_others(
    page, monkeypatch
):
    one, two, out = page.folder("one"), page.folder("two!"), Quit(page)
    hold_all(page, monkeypatch)
    page.type("refused", "runs", one)
    page.show(two)
    page.control.refuse["set_notes"] = Refused("record closed")
    page.type("of the run", folder=two)
    out.ask()
    until(lambda: page.run.leaving == "asking", what="the question")
    assert out.names == ["one"]
    page.run.leaveConfirm()
    page.show(two, state="stopped", busy=False)
    until(lambda: out.names == ["two!"], what="the question about its own")
    assert page.held == {"one": "refused", "two!": "of the run"} and out.made == 0


def test_notes_of_a_run_another_app_records_are_asked_about(page, monkeypatch):
    one, out = page.folder("one"), Quit(page)
    monkeypatch.setattr(notes_module, "is_going", lambda folder, active: True)
    page.type("theirs", "runs", one)
    out.ask()
    assert out.names == ["one"] and out.made == 0


def test_a_write_that_hangs_holds_a_way_out_only_for_a_while(page, monkeypatch):
    one, out, go = page.folder("one"), Quit(page), threading.Event()
    monkeypatch.setattr(notes_module, "SETTLE_MS", 50)
    monkeypatch.setattr(notes_module, "set_notes", lambda *_, **__: go.wait(20))
    page.type("slow", "runs", one)
    out.ask()
    assert page.run.leaving == ""  # it waits first
    until(lambda: page.run.leaving == "asking", what="the question")
    assert out.names == ["one"] and out.made == 0
    go.set()
    until(lambda: not page.runs.launching(), what="the write")


def test_the_question_goes_once_the_notes_are_written(page, monkeypatch):
    one, out = page.folder("one"), Quit(page)
    real = notes_module.set_notes
    hold_all(page, monkeypatch)
    page.type("late", "runs", one)
    out.ask()
    until(lambda: page.run.leaving == "asking", what="the question")
    monkeypatch.setattr(notes_module, "set_notes", real)
    page.runs.reload()
    until(lambda: page.run.leaving != "asking", what="nothing to ask any more")
    assert page.written(one) == "late"
