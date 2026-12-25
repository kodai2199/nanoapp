"""`Runs.setNotes`, `trash`, `export` and `exportList` do their file work in jobs: the slot returns
at once and `done`/`refused` arrive later on the window's thread (M6 step 8 fix Y4)."""

from __future__ import annotations

import threading

import pytest
from nanoapp_core.table import open_run
from nanoapp_core.tidy import edit_run
from tests.bridges_support import settle, until
from tests.runs_support import signals

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def opened(rig):
    project = rig()
    folder = project.real("r")
    project.reload()
    assert project.open(folder) == []
    return project, folder


def answers_later(project, held, name: str, call) -> tuple[list, list]:
    """Call the slot with the job held; it returned, the window's thread is free, nothing was
    answered; then the job goes on and the answer arrives on the window's thread."""
    refused, done = signals(project.runs)
    threads: list[threading.Thread] = []
    project.runs.done.connect(lambda *a: threads.append(threading.current_thread()))
    project.runs.refusedProblem.connect(
        lambda *a: threads.append(threading.current_thread())
    )
    one = held(name)
    call()
    assert one.started.wait(10)  # in the job, off this thread
    settle()  # the window's thread is free and has nothing yet
    assert refused == [] and done == []
    one.let_go()
    until(lambda: refused or done, what="the answer")
    assert threads == [threading.main_thread()]
    return refused, done


@pytest.mark.parametrize(
    ("job", "action"),
    [
        ("_write_export", "export"),
        ("_write_list", "exportList"),
        ("_write_notes", "setNotes"),
        ("_move_to_trash", "trash"),
    ],
)
def test_a_slow_job_returns_at_once_and_is_done_later(
    rig, held, monkeypatch: pytest.MonkeyPatch, job: str, action: str
) -> None:
    project, folder = opened(rig)
    monkeypatch.setattr("nanoapp.bridges.trash.move_to_trash", lambda path: (True, ""))
    calls = {
        "export": lambda: project.runs.export("csv"),
        "exportList": lambda: project.runs.exportList("csv"),
        "setNotes": lambda: project.runs.setNotes("later"),
        "trash": lambda: project.runs.trash(str(folder)),
    }
    refused, done = answers_later(project, held, job, calls[action])
    assert refused == [] and done[0][0] == action


def test_a_failing_notes_job_is_refused_later(rig) -> None:
    project, folder = opened(rig)
    (folder / "run.json").unlink()
    refused, _ = signals(project.runs)
    project.runs.setNotes("x")
    until(lambda: refused, what="the refusal")
    assert refused[0][:2] == ("setNotes", "unreadable")


@pytest.mark.parametrize("fails", [False, True])
def test_the_end_of_a_write_is_told_after_the_project_was_left(
    rig, held, fails: bool
) -> None:
    """Notes that could not be saved must not be lost in silence."""
    project, folder = opened(rig)
    refused, done = signals(project.runs)
    one = held("_write_notes")
    project.runs.setNotes("late")
    assert one.started.wait(10)
    project.bridges.shell.leaveProject()
    if fails:
        (folder / "run.json").unlink()
    one.let_go()
    until(lambda: refused or done, what="the answer")
    assert [r[:2] for r in refused] == ([("setNotes", "unreadable")] if fails else [])
    assert done == ([] if fails else [("setNotes", str(folder))])
    assert project.runs.opened == {}


def test_the_opened_run_is_read_again_when_its_record_changed(rig) -> None:
    """Notes written on the experiment's page or in another window: shown, and nothing is said."""
    project = rig()
    folder = project.real("r", notes="old")
    project.reload()
    assert project.open(folder) == []
    seen: list[dict] = []
    project.runs.openedChanged.connect(lambda: seen.append(project.runs.opened))
    refused, done = signals(project.runs)
    plots = project.runs.plots
    project.reload()
    until(lambda: not project.runs.launching(), what="the same record read")
    assert seen == []  # the same record: nothing to show
    edit_run(folder, sample="chip 9", notes="theirs")
    project.reload()
    until(lambda: project.runs.opened["notes"] == "theirs", what="the new notes")
    assert project.runs.opened["sample"] == "chip 9"
    assert len(seen) == 1 and project.runs.plots == plots
    assert refused == [] and done == []


def test_a_run_opened_while_going_is_whole_once_it_has_ended(rig) -> None:
    project = rig()
    folder = project.real("r", state="running", ended=None)
    project.active.add(folder)
    project.reload()
    assert project.open(folder) == []
    assert project.runs.opened["outcome"] == "running"
    open_run(folder)  # ended meanwhile
    project.active.clear()
    project.reload()
    until(lambda: project.runs.opened["outcome"] == "interrupted", what="the end")
    assert project.runs.opened["points"] == 5


def test_the_last_notes_asked_are_the_last_written(rig, monkeypatch) -> None:
    """The first write is slow (a network share, a scanner) and others are asked meanwhile."""
    from nanoapp.bridges.runs import bridge

    project, folder = opened(rig)
    real, begun, go = bridge._write_notes, threading.Event(), threading.Event()
    written = []

    def slow(folder, text, active):
        written.append(text)
        if not begun.is_set():
            begun.set()
            assert go.wait(10)
        return real(folder, text, active)

    monkeypatch.setattr(bridge, "_write_notes", slow)
    _, done = signals(project.runs)
    project.runs.setNotes("vg swept")
    assert begun.wait(10)
    project.runs.setNotes("vg swept from")
    project.runs.setNotes("vg swept from -2 V")
    go.set()
    until(lambda: done and not project.runs.launching(), what="the writes")
    assert written == ["vg swept"] + ["vg swept from -2 V"] * 2
    assert open_run(folder).record["notes"] == "vg swept from -2 V"
    assert project.runs.opened["notes"] == "vg swept from -2 V"


def test_a_run_left_with_its_notes_refused_stays_open_until_left_again(
    rig, monkeypatch
) -> None:
    from nanoapp.bridges.runs import bridge

    project, folder = opened(rig)

    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(bridge, "_write_notes", full)
    refused, _ = signals(project.runs)
    for times in (1, 2):
        project.runs.setNotes("probe 3 was lifted")
        project.runs.close()
        assert bool(project.runs.opened) is (times == 1)
        until(lambda: len(refused) == times, what="the refusal")
        assert bool(project.runs.opened) is (times == 1)


def test_a_run_without_its_data_file_says_so(rig) -> None:
    project = rig()
    a = project.real("a")
    project.reload()
    (a / "points.parquet").unlink()
    refused, _ = signals(project.runs)
    project.runs.open(str(a))
    until(lambda: refused, what="the refusal")
    assert refused[0][1] == "points-missing"


def test_an_opened_run_is_edited_where_it_was_moved_to(rig) -> None:
    """The list shows the open project; the run on show is in another one now."""
    project, folder = opened(rig)
    project.runs.moveToNew([str(folder)], "elsewhere")
    refused, _ = signals(project.runs)
    project.runs.editDetails(project.runs.opened["folder"], {"sample": "chip 9"})
    assert refused == [] and project.runs.opened["sample"] == "chip 9"
    assert (
        open_run(folder.parent.parent / "elsewhere" / "r").record["sample"] == "chip 9"
    )


def test_notes_refused_at_once_keep_the_run_open_until_it_is_left_again(rig) -> None:
    """A run still going takes no notes: the refusal is told, the text must not go with the page."""
    project = rig()
    folder = project.real("r")
    project.reload()
    project.open(folder)
    project.runs._active = lambda: {folder}
    refused, _ = signals(project.runs)
    for times in (1, 2):
        project.runs.setNotes("gate leaks")
        project.runs.close()
        assert refused[-1][:2] == ("setNotes", "in-run") and len(refused) == times
        assert bool(project.runs.opened) is (times == 1)
