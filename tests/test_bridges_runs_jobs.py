"""The Runs bridge's jobs: a project left, the app closed, the notifier, the collector (M6 step 7a).

Same rules as the Bench bridge's: a job holds plain data and a weak notifier, never the bridge or a
QObject; the end of a job is delivered on the window's thread; nothing waits for a job but `shutdown()`.
"""

import gc
import threading
import weakref
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject

import nanoapp.app as app_module
from nanoapp.app import create
from nanoapp.bridges import AppContext
from nanoapp.bridges import runs as runs_module
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings

from tests.bridges_support import until
from tests.runs_support import paths, quick_run, signals
from tests.test_bridges_bench_notifier import reaches_qobject
from tests.test_app_gc import pump

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


@pytest.fixture
def collector_as_found(qapp: object) -> Iterator[None]:
    was = gc.isenabled()
    others = list(gc.callbacks)
    gc.enable()
    yield
    gc.callbacks[:] = others
    gc.enable() if was else gc.disable()
    assert app_module._gc_users == 0, "an app was left running"


# a run being opened when the project changes


def test_a_run_being_opened_when_the_project_is_left_is_dropped(rig, held) -> None:
    project = rig()
    folder = project.real("r")
    project.reload()
    gate = held("_read_opened")
    refused, done = signals(project.runs)
    project.runs.open(str(folder))
    until(gate.started.is_set, what="the slow job")
    assert project.bridges.shell.chooseProject(make_other(project))
    gate.let_go()
    until(lambda: not project.runs._jobs, what="the job's end delivered")
    assert (
        project.runs.opened == {}
        and project.runs.plots == []
        and project.runs.log == []
    )
    assert refused == [] and done == []


def make_other(project) -> str:
    from tests.bridges_support import make_project

    return make_project(project.bridges, "h")


def test_closing_the_run_while_it_is_being_read_drops_the_result(rig, held) -> None:
    project = rig()
    folder = project.real("r")
    project.reload()
    gate = held("_read_opened")
    project.runs.open(str(folder))
    until(gate.started.is_set, what="the slow job")
    project.runs.close()
    gate.let_go()
    until(lambda: not project.runs._jobs, what="the job's end delivered")
    assert project.runs.opened == {}


def test_a_newer_open_wins_over_an_older_one(rig, held) -> None:
    project = rig()
    first, second = project.real("a", name="A"), project.real("b", name="B")
    project.reload()
    gate = held("_read_opened")
    project.runs.open(str(first))
    until(gate.started.is_set, what="the first job")
    gate.let_go()
    until(lambda: not project.runs._jobs, what="the first")
    project.runs.close()
    project.runs.open(str(second))
    until(lambda: project.runs.opened.get("name") == "B", what="the second")


# closing the app while a job runs


def test_shutdown_waits_for_a_job_and_never_delivers_its_result(rig, held) -> None:
    project = rig()
    project.run("a")
    gate = held("_read_list")
    project.runs.reload()
    until(gate.started.is_set, what="the job")
    timer = threading.Timer(0.2, gate.let_go)
    timer.start()
    try:
        project.runs.shutdown()  # waits until the timer lets the job go
    finally:
        timer.join()
    assert not project.runs._jobs
    assert project.runs.rows == []  # the result is left unread
    project.runs.release()


def test_shutdown_does_not_wait_for_ever_for_a_job_that_does_not_end(
    rig, held, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(runs_module, "JOIN_WAIT", 0.05)
    project = rig()
    project.run("a")
    gate = held("_read_list")
    project.runs.reload()
    until(gate.started.is_set, what="the job")
    project.runs.shutdown()
    assert "did not end" in caplog.text
    project.runs.release()
    gate.let_go()  # the stray job ends into a released bridge
    until(
        lambda: not any(t.name == "nanoapp-runs-list" for t in threading.enumerate()),
        what="the thread",
    )
    assert project.runs.rows == []


def test_a_bridge_shut_down_starts_no_more_jobs(rig) -> None:
    project = rig()
    project.settle()
    project.runs.shutdown()
    project.runs.reload()
    assert not project.runs._jobs and not project.runs.loading
    project.runs.release()


# the notifier


def test_a_job_holds_no_qobject_and_its_end_is_told_on_the_window_thread(
    rig, held
) -> None:
    project = rig()
    project.run("a")
    project.settle()
    gate = held("_read_list")
    told: list[int] = []
    real = project.runs._relay._on_job

    def on_job(job) -> None:
        told.append(threading.get_ident())
        real(job)

    project.runs._relay._on_job = on_job
    project.runs.reload()
    until(gate.started.is_set, what="the job")
    # A reload is two jobs: the list and the latest runs (the Overview's card).
    jobs = list(project.runs._jobs)
    assert jobs
    for job in jobs:
        assert not reaches_qobject(job.on_done) and not reaches_qobject(job.work)
    gate.let_go()
    until(lambda: not project.runs._jobs, what="the jobs' end")
    assert told and set(told) == {threading.get_ident()}
    assert paths(project.runs.rows) == ["a"]


def test_the_last_reference_to_a_notifier_dropped_on_a_thread_destroys_no_qobject(
    rig,
) -> None:
    import shiboken6

    project = rig()
    relay = weakref.ref(project.runs._relay)
    holder = [project.runs._notifier]
    project.runs._notifier = runs_module._Notifier(project.runs._relay)
    dropped: list[int] = []

    def release() -> None:
        holder.clear()
        dropped.append(threading.get_ident())

    worker = threading.Thread(target=release)
    worker.start()
    worker.join()
    assert dropped and dropped[0] != threading.get_ident()
    assert (
        relay() is not None
        and shiboken6.isValid(relay())
        and shiboken6.isValid(project.runs)
    )


def test_a_notifier_whose_bridge_is_gone_does_nothing(qapp: object) -> None:
    notifier = runs_module._Notifier(QObject())  # type: ignore[arg-type]
    gc.collect()  # the stand-in relay is gone now
    notifier.finished(object())  # type: ignore[arg-type]


class Capture:
    """Stands for what a job's work would capture."""


def test_a_job_that_has_ended_holds_neither_its_work_nor_its_callback() -> None:
    ended = threading.Event()
    capture = Capture()
    ref = weakref.ref(capture)

    def work_of(held: Capture):
        return lambda: held

    job = runs_module._Job("list", 0, 0, work_of(capture))
    job.on_done = lambda job: ended.set()
    del capture
    job.thread.start()
    assert ended.wait(10)
    job.thread.join(10)
    job.outcome = None
    assert ref() is None, "the ended job still holds what it captured"
    assert not getattr(job.on_done, "__closure__", None)


def test_a_job_that_raises_ends_with_the_error_kept(qapp: object) -> None:
    ended = threading.Event()

    def broken() -> None:
        raise OSError("gone")

    job = runs_module._Job("list", 0, 0, broken)
    job.on_done = lambda job: ended.set()
    job.thread.start()
    assert ended.wait(10)
    assert isinstance(job.error, OSError)


# the collector


def make(tmp_path: Path):
    root = tmp_path / "a"
    folders = SystemFolders(root / "cfg", root / "logs", root / "docs")
    context = AppContext(folders, AppSettings(data_folder=root / "data"))
    return create(context), context


def test_closing_with_a_list_being_read_frees_the_bridge_by_counting_on_the_gui_thread(
    tmp_path: Path, collector_as_found: None
) -> None:
    running, context = make(tmp_path)
    bridges = running.bridges
    user = context.data_folder.create_user("u")
    quick_run(context.data_folder.project_folder(user, "g") / "r")
    bridges.users.refresh()
    assert bridges.shell.chooseUser("u")
    assert bridges.shell.chooseProject("g")
    assert bridges.runs.loading or bridges.runs.total in (0, 1)
    ref = weakref.ref(bridges.runs)
    died: list[int] = []
    bridges.runs.destroyed.connect(lambda *_: died.append(threading.get_ident()))
    del bridges
    first: list[bool] = []
    gc.callbacks.append(
        lambda phase, info: (
            first.append(ref() is not None) if phase == "start" else None
        )
    )
    running.close()
    assert first and first[0] is False, "kept for a cyclic collection"
    assert died == [threading.get_ident()]
    assert not [t for t in threading.enumerate() if t.name.startswith("nanoapp-runs")]


def test_the_timer_collecting_while_a_list_is_read_never_runs_off_the_gui_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collector_as_found: None
) -> None:
    monkeypatch.setattr(app_module, "GC_INTERVAL_MS", 5)
    running, context = make(tmp_path)
    try:
        bridges = running.bridges
        data_folder = context.data_folder
        user = data_folder.create_user("u")
        for index in range(30):
            quick_run(data_folder.project_folder(user, "g") / f"r{index}")
        bridges.users.refresh()
        seen: list[int] = []
        gc.callbacks.append(lambda phase, info: seen.append(threading.get_ident()))
        assert bridges.shell.chooseUser("u") and bridges.shell.chooseProject("g")
        pump(lambda: not bridges.runs.loading and bridges.runs.total == 30, "the list")
        pump(lambda: len(seen) >= 3, "the timer collecting")
    finally:
        running.close()
    assert set(seen) == {threading.get_ident()}
