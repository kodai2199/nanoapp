"""`Runs.setNotes`, `trash`, `export` and `exportList` do their file work in jobs: the slot returns
at once and `done`/`refused` arrive later on the window's thread (M6 step 8 fix Y4)."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from nanoapp_core.store import read_json
from tests.bridges_support import settle, until
from tests.runs_support import make_record_run, signals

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


def test_a_slow_export_returns_at_once_and_is_done_later(rig, held) -> None:
    project, folder = opened(rig)
    refused, done = answers_later(
        project, held, "_write_export", lambda: project.runs.export("csv")
    )
    assert refused == [] and done[0][0] == "export" and Path(done[0][1]).is_file()


def test_a_slow_list_export_returns_at_once_and_is_done_later(rig, held) -> None:
    project = rig()
    project.real("r")
    project.reload()
    refused, done = answers_later(
        project, held, "_write_list", lambda: project.runs.exportList("csv")
    )
    assert refused == [] and done[0][0] == "exportList"


def test_slow_notes_return_at_once_and_are_done_later(rig, held) -> None:
    project, folder = opened(rig)
    refused, done = answers_later(
        project, held, "_write_notes", lambda: project.runs.setNotes("later")
    )
    assert refused == [] and done == [("setNotes", str(folder))]
    assert project.runs.opened["notes"] == "later"
    assert read_json(folder / "run.json")["notes"] == "later"
    assert project.runs.rows[0]["notes"] == "later"


def test_slow_trash_returns_at_once_and_is_done_later(
    rig, held, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, folder = opened(rig)
    monkeypatch.setattr(
        "nanoapp.bridges.trash.move_to_trash",
        lambda path: (True, ""),
    )
    refused, done = answers_later(
        project, held, "_move_to_trash", lambda: project.runs.trash(str(folder))
    )
    assert refused == [] and done == [("trash", str(folder))]
    assert project.runs.opened == {}


def test_a_failing_trash_or_notes_job_is_refused_later(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, folder = opened(rig)
    monkeypatch.setattr(
        "nanoapp.bridges.trash.move_to_trash",
        lambda path: (False, "no trash here"),
    )
    refused, done = signals(project.runs)
    project.runs.trash(str(folder))
    until(lambda: refused, what="the refusal")
    assert (
        refused == [("trash", "no-trash", {"reason": "no trash here"})]
        and folder.exists()
    )
    make_record_run(project.project / "x")  # (keeps the helper import honest)
    (folder / "run.json").unlink()
    refused.clear()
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
