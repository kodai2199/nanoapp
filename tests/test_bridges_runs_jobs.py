"""The Runs bridge's jobs: a group left, the app closed, the notifier, the collector (M6 step 7a).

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


# a run being opened when the group changes


def test_a_run_being_opened_when_the_group_is_left_is_dropped(rig, held) -> None:
    group = rig()
    folder = group.real("r")
    group.reload()
    gate = held("_read_opened")
    refused, done = signals(group.runs)
    group.runs.open(str(folder))
    until(gate.started.is_set, what="the slow job")
    assert group.bridges.shell.chooseGroup(make_other(group))
    gate.let_go()
    until(lambda: not group.runs._jobs, what="the job's end delivered")
    assert group.runs.opened == {} and group.runs.plots == [] and group.runs.log == []
    assert refused == [] and done == []


def make_other(group) -> str:
    from tests.bridges_support import make_group

    return make_group(group.bridges, "h")


def test_closing_the_run_while_it_is_being_read_drops_the_result(rig, held) -> None:
    group = rig()
    folder = group.real("r")
    group.reload()
    gate = held("_read_opened")
    group.runs.open(str(folder))
    until(gate.started.is_set, what="the slow job")
    group.runs.close()
    gate.let_go()
    until(lambda: not group.runs._jobs, what="the job's end delivered")
    assert group.runs.opened == {}


def test_a_newer_open_wins_over_an_older_one(rig, held) -> None:
    group = rig()
    first, second = group.real("a", name="A"), group.real("b", name="B")
    group.reload()
    gate = held("_read_opened")
    group.runs.open(str(first))
    until(gate.started.is_set, what="the first job")
    gate.let_go()
    until(lambda: not group.runs._jobs, what="the first")
    group.runs.close()
    group.runs.open(str(second))
    until(lambda: group.runs.opened.get("name") == "B", what="the second")


# closing the app while a job runs


def test_shutdown_waits_for_a_job_and_never_delivers_its_result(rig, held) -> None:
    group = rig()
    group.run("a")
    gate = held("_read_list")
    group.runs.reload()
    until(gate.started.is_set, what="the job")
    timer = threading.Timer(0.2, gate.let_go)
    timer.start()
    try:
        group.runs.shutdown()  # waits until the timer lets the job go
    finally:
        timer.join()
    assert not group.runs._jobs
    assert group.runs.rows == []  # the result is left unread
    group.runs.release()


def test_shutdown_does_not_wait_for_ever_for_a_job_that_does_not_end(
    rig, held, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(runs_module, "JOIN_WAIT", 0.05)
    group = rig()
    group.run("a")
    gate = held("_read_list")
    group.runs.reload()
    until(gate.started.is_set, what="the job")
    group.runs.shutdown()
    assert "did not end" in caplog.text
    group.runs.release()
    gate.let_go()  # the stray job ends into a released bridge
    until(
        lambda: not any(t.name == "nanoapp-runs-list" for t in threading.enumerate()),
        what="the thread",
    )
    assert group.runs.rows == []


def test_a_bridge_shut_down_starts_no_more_jobs(rig) -> None:
    group = rig()
    group.settle()
    group.runs.shutdown()
    group.runs.reload()
    assert not group.runs._jobs and not group.runs.loading
    group.runs.release()


# the notifier


def test_a_job_holds_no_qobject_and_its_end_is_told_on_the_window_thread(
    rig, held
) -> None:
    group = rig()
    group.run("a")
    group.settle()
    gate = held("_read_list")
    told: list[int] = []
    real = group.runs._relay._on_job

    def on_job(job) -> None:
        told.append(threading.get_ident())
        real(job)

    group.runs._relay._on_job = on_job
    group.runs.reload()
    until(gate.started.is_set, what="the job")
    (job,) = group.runs._jobs
    assert not reaches_qobject(job.on_done) and not reaches_qobject(job.work)
    gate.let_go()
    until(lambda: told, what="the job's end")
    assert told == [threading.get_ident()]
    assert paths(group.runs.rows) == ["a"]


def test_the_last_reference_to_a_notifier_dropped_on_a_thread_destroys_no_qobject(
    rig,
) -> None:
    import shiboken6

    group = rig()
    relay = weakref.ref(group.runs._relay)
    holder = [group.runs._notifier]
    group.runs._notifier = runs_module._Notifier(group.runs._relay)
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
        and shiboken6.isValid(group.runs)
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
    user = context.workspace.create_user("u")
    quick_run(context.workspace.project_folder(user, "g") / "r")
    bridges.users.refresh()
    assert bridges.shell.chooseUser("u")
    assert bridges.shell.chooseGroup("g")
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
        workspace = context.workspace
        user = workspace.create_user("u")
        for index in range(30):
            quick_run(workspace.project_folder(user, "g") / f"r{index}")
        bridges.users.refresh()
        seen: list[int] = []
        gc.callbacks.append(lambda phase, info: seen.append(threading.get_ident()))
        assert bridges.shell.chooseUser("u") and bridges.shell.chooseGroup("g")
        pump(lambda: not bridges.runs.loading and bridges.runs.total == 30, "the list")
        pump(lambda: len(seen) >= 3, "the timer collecting")
    finally:
        running.close()
    assert set(seen) == {threading.get_ident()}
