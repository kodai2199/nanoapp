"""`Runs.setNotes`, `trash`, `export` and `exportList` do their file work in jobs: the slot returns
at once and `done`/`refused` arrive later on the window's thread (M6 step 8 fix Y4)."""

from __future__ import annotations

import threading

import pytest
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


def test_a_project_left_meanwhile_drops_the_answer_of_a_held_job(rig, held) -> None:
    project, folder = opened(rig)
    refused, done = signals(project.runs)
    one = held("_write_notes")
    project.runs.setNotes("late")
    assert one.started.wait(10)
    project.bridges.shell.leaveProject()
    one.let_go()
    settle(8)
    assert done == [] and refused == []
