"""The notes of a run, wherever they are typed: the experiment's page (`Run.setNotes`, for the run
`notesRun` or the form) and Runs (`Runs.setNotes`). Each lands on the run it was typed for, or is
held and named by the question of a way out."""

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import tidy
from nanoapp_core.errors import Refused
from nanoapp_core.runcontrol import Request

from nanoapp.bridges.runs import notes as notes_module
from tests.bridges_support import settle, until
from tools.fakes.run import make_offer
from tests.run_support import RunSet, collect_refusals, open_project, project_folder
from tests.runs_support import quick_run
from nanoapp_core.store import read_json

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF, OTHER = "plug:mod:exp", "plug:mod:other"


class Page:
    """The experiment's page on fakes, its runs in real folders."""

    def __init__(self, rs: RunSet) -> None:
        self.rs, self.run, self.runs = rs, rs.run, rs.runs
        two = [make_offer(), make_offer(entry="mod:other")]
        rs.controls.setup = lambda control: setattr(control, "offer_list", two)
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

    def settled(self) -> None:
        until(lambda: not self.runs.launching(), what="the writes")

    def written(self, folder: Path) -> str:
        self.settled()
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
    page.settled()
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
    page.settled()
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
    assert page.run.notesRun == "starting:1" and page.run.notes == "form"
    page.type("tip replaced")
    if then != "stays":
        page.rs.experiments.open(OTHER)
    page.show(one, "form")
    page.settled()
    assert page.control.called("set_notes")[-1] == (one, "tip replaced")
    assert page.written(before) == "form"
    page.rs.experiments.open(REF)
    settle()
    assert page.run.notes == "tip replaced"


def test_the_last_runs_view_still_told_is_not_that_of_the_run_starting(page):
    before, go = page.folder("before"), threading.Event()
    page.show(before, "old", state="done", busy=False)
    begin = page.control.start
    page.control.start = lambda request: (go.wait(20), begin(request))[1]
    page.run.start()
    page.show(before, "old", state="done", busy=False)
    assert (page.run.notesRun, page.run.notes) == ("starting:1", "old")
    go.set()
    until(lambda: page.control.called("start"), what="the start")


def test_a_box_not_left_when_the_run_gets_its_folder_is_still_that_runs(page):
    one = page.folder("one")
    page.start()
    whose = page.run.notesRun
    page.show(one)
    page.run.setNotes(whose, "x")
    page.settled()
    assert page.control.called("set_notes") == [(one, "x")] and page.run.notes == "x"


def test_notes_typed_during_a_start_that_is_refused_stay_the_forms(page):
    before = page.folder("before", notes="old")
    page.show(before, "old", state="done", busy=False)
    page.control.refuse["start"] = Refused("no")
    said = collect_refusals(page.run.refusedProblem)
    page.run.start()
    whose = page.run.notesRun
    page.run.setNotes(whose, "for the next")
    until(lambda: said, what="the refusal")
    page.run.setNotes(whose, "for the next one")  # the box, left only now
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


MOMENTS = ("starting", "going", "ended", "next starting", "next going", "next ended")


@pytest.mark.parametrize("ends", ["done", "failed"])
@pytest.mark.parametrize("by", ["page", "queue"])
@pytest.mark.parametrize(
    ("typed", "left"),
    [(t, at) for i, t in enumerate(MOMENTS[:3]) for at in MOMENTS[i:]],
)
def test_a_text_lands_on_the_run_it_was_typed_for(page, by, typed, left, ends):
    """Whenever the box is left. The next run comes from the queue; the draft in the form is
    neither's when the queue runs both."""
    one, two = page.folder("one", "first"), page.folder("other two", "second")
    taken: dict[Path, str] = {}

    def take(folder: Path, text: str) -> None:
        if folder != page.control.current.folder or not page.control.current.busy:
            raise Refused("not that run")
        taken[folder] = text

    page.control.set_notes = take
    page.type("first" if by == "page" else "draft")
    whose = ""
    for moment in MOMENTS:
        run, said = (two, "second") if "next" in moment else (one, "first")
        if moment == "starting" and by == "page":
            page.start()
        elif "starting" in moment:
            page.show(None, said, state="starting", run=None, started=None)
        elif "going" in moment:
            page.show(run, taken.get(run, said))
        else:
            page.show(run, taken.get(run, said), state=ends, busy=False)
        page.settled()
        if moment not in (typed, left):  # what the box says, all along
            changed = MOMENTS.index(moment) > MOMENTS.index(left) and run == one
            assert page.run.notes == ("typed" if changed else said)
        if moment == typed:
            whose = page.run.notesRun
            assert whose
        if moment == left:
            page.type("typed", folder=whose)
    page.settled()
    assert {r: taken.get(r) or page.written(r) for r in (one, two)} == {
        one: "typed",
        two: "second",
    }
    page.run.setValue("vds", "0.3")  # the form's own again
    mine = "first" if "next" in left else "typed"
    assert page.run.notes == (mine if by == "page" else "draft")


@pytest.mark.parametrize("draft", ["", "for later"])
def test_a_start_records_what_the_box_says(page, draft):
    """After a run of the queue the box says that run's notes, not the form's older ones."""
    one, two = page.folder("one"), page.folder("two!")
    page.type(draft)
    page.show(one, "chip B")
    page.show(one, "chip B", state="done", busy=False)
    assert page.run.notes == "chip B"
    page.start()
    [(request, *_)] = page.control.called("start")
    assert request.notes == "chip B" == page.run.notes
    page.show(two, "chip B")
    page.settled()
    assert page.run.notes == "chip B" and page.control.called("set_notes") == []


def test_a_start_that_never_began_gives_its_text_to_its_own_form(page):
    page.control.refuse["start"] = Refused("no")
    said = collect_refusals(page.run.refusedProblem)
    page.run.start()
    page.type("for the next")
    page.rs.experiments.open(OTHER)
    until(lambda: said, what="the refusal")
    settle()
    assert page.run.notes == ""
    page.rs.experiments.open(REF)
    settle()
    assert page.run.notes == "for the next"
    page.show(
        page.folder("one"), "of the queue"
    )  # a later run of the queue: not its text
    page.settled()
    assert page.run.notes == "of the queue"
    assert page.control.called("set_notes") == []


def test_the_next_runs_form_has_its_own_notes(page):
    one = page.folder("one")
    page.start()
    page.show(one, "A")
    page.run.setNext(True)
    assert page.run.notesRun == ""
    page.type("queued entry")
    assert page.run.notes == "queued entry"
    page.show(one, "A", state="done", busy=False)  # it ends with the sheet open
    assert page.run.notes == "queued entry"
    page.run.setNext(False)
    assert (page.run.notesRun, page.run.notes) == (str(one), "A")
    page.settled()
    assert page.control.called("set_notes") == [] and page.written(one) == ""


def test_editing_another_form_leaves_the_last_runs_box_alone(page):
    one = page.folder("one", "first")
    page.start()
    page.show(one, "first")
    page.show(one, "first", state="done", busy=False)
    page.rs.experiments.open(OTHER)
    settle()
    page.run.setName("something else")
    page.rs.experiments.open(REF)
    settle()
    assert (page.run.notesRun, page.run.notes) == (str(one), "first")


def test_notes_somebody_else_changed_are_not_written_over(page, monkeypatch):
    """Here "mine" waits while another app records; there the same run gets other notes."""
    one, waits = page.folder("one", "old"), [True]
    monkeypatch.setattr(
        notes_module, "is_going", lambda folder, active: waits[0], raising=True
    )
    said = collect_refusals(page.runs.refusedProblem)
    page.type("mine", "runs", one)
    page.settled()
    assert said.pop()[:2] == ("setNotes", "notes-wait")
    record = read_json(one / "run.json")
    (one / "run.json").write_text(json.dumps({**record, "notes": "discard"}))
    waits[0] = False
    page.runs.reload()
    assert page.written(one) == "discard" and page.held == {"one": "mine"}
    assert said[0][1] == "notes-held" and "changed" in said[0][2]["reason"]["en"]
    page.runs.reload()  # told once, tried again with nothing said
    assert page.written(one) == "discard" and len(said) == 1
    page.type("mine", "runs", one)  # the box left again: the person's choice
    assert page.written(one) == "mine" and page.held == {}


def test_what_we_wrote_ourselves_is_no_change_by_somebody_else(page, monkeypatch):
    one, real, go = page.folder("one", "old"), notes_module.set_notes, threading.Event()

    def slow(folder: Path, text: str, **more: Any) -> None:
        assert go.wait(20)
        real(folder, text, **more)

    monkeypatch.setattr(notes_module, "set_notes", slow)
    page.type("first", "runs", one)
    page.type("second", "runs", one)
    go.set()
    assert page.written(one) == "second" and page.held == {}


def test_a_note_of_a_run_that_ends_during_its_write_is_written_then(page, monkeypatch):
    one, active, going = page.folder("one"), [], threading.Event()
    active.append(notes_module.resolved(one))
    monkeypatch.setattr(page.runs.keeper, "_active", lambda: list(active))

    def closing(folder: Path, text: str) -> None:
        assert going.wait(20)
        raise Refused("record closed")

    page.control.set_notes = closing
    page.type("late", "runs", one)
    active.clear()  # it ended; the list was read before the refusal came
    going.set()
    assert page.written(one) == "late" and page.held == {}


def test_a_hanging_disk_does_not_hold_the_window(page):
    one, go = page.folder("one"), threading.Event()
    page.start()
    page.show(one)
    page.control.set_notes = lambda folder, text: go.wait(20)
    before = time.monotonic()
    page.type("slow")
    assert time.monotonic() - before < 5 and page.held == {"one": "slow"}
    go.set()
    page.settled()
    assert page.held == {}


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
    until(lambda: page.run.leaving == "asking", what="the question")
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


@pytest.mark.parametrize("abandoned", [False, True])
def test_stay_at_the_second_question_keeps_everything(page, monkeypatch, abandoned):
    """Texts agreed to at the first question are asked about again, and the control works."""
    one, two, out = page.folder("one"), page.folder("two!"), Quit(page)
    hold_all(page, monkeypatch)
    page.type("refused", "runs", one)
    page.show(two)
    page.control.refuse["set_notes"] = Refused("record closed")
    page.type("of the run", folder=str(two))
    out.ask()
    until(lambda: page.run.leaving == "asking", what="the question")
    page.run.leaveConfirm()
    if abandoned:
        page.run.clock = lambda: time.monotonic() + 3600
        until(lambda: page.run.leaveCanForce, what="Leave anyway")
        page.run.leaveAnyway()
    else:
        page.show(two, state="stopped", busy=False)
    until(lambda: out.names == ["two!"], what="the question about its own")
    hub = page.rs.base.instruments.hub
    renewed: list[bool] = []
    renew = hub.renew
    monkeypatch.setattr(hub, "renew", lambda: (renewed.append(True), renew()))
    page.run.leaveStay()
    assert renewed == [True]
    page.settled()
    out.ask()
    until(lambda: page.run.leaving == "asking", what="the question again")
    assert set(out.names) == {"one", "two!"} and out.made == 0


def test_a_second_leave_anyway_names_the_runs_own_notes(page, monkeypatch):
    one, out = page.folder("one"), Quit(page)
    hold_all(page, monkeypatch)
    page.show(one)
    page.control.refuse["set_notes"] = Refused("record closed")
    abandon = page.control.abandon
    page.control.abandon = lambda reason="", *, force=False: (
        force and abandon(reason, force=True)
    )
    page.type("of the run")
    out.ask()
    page.run.leaveConfirm()
    page.run.clock = lambda: time.monotonic() + 3600
    until(lambda: page.run.leaveCanForce, what="Leave anyway")
    page.run.leaveAnyway()
    until(lambda: page.run.leaving == "stuck", what="stuck")
    page.run.leaveAnyway()
    until(lambda: page.run.leaving == "asking", what="the question")
    assert out.names == ["one"] and out.made == 0
    page.run.leaveConfirm()
    until(lambda: out.made == 1, what="the way out")


def test_a_run_that_ends_while_it_is_abandoned_waits_for_the_answer(page):
    """The control is closed for good by then: the way out goes on once, with that known."""
    one, out, go = page.folder("one"), Quit(page), threading.Event()
    page.show(one)
    page.control.abandon = lambda reason="", *, force=False: go.wait(20)
    out.ask()
    page.run.leaveConfirm()
    page.run.clock = lambda: time.monotonic() + 3600
    until(lambda: page.run.leaveCanForce, what="Leave anyway")
    page.run.leaveAnyway()
    page.show(one, state="stopped", busy=False)
    assert page.run.leaving == "stopping" and out.made == 0
    go.set()
    until(lambda: out.made == 1, what="the way out")
