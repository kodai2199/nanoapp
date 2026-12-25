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
