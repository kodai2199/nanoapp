"""The app owns the garbage collector while it runs: only the GUI thread collects.

A PySide wrapper is destroyed when the cyclic collector frees it; on a bench thread that can deadlock with
the GUI thread. So `create()` turns the automatic collector off and a timer collects on the GUI thread.
"""

import gc
import threading
import time
import weakref
from collections.abc import Iterator
from pathlib import Path

import pytest

import nanoapp.app as app_module
from nanoapp.app import Running, create
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings


@pytest.fixture(autouse=True)
def collector_as_found(qapp: object) -> Iterator[None]:
    """Whatever a test does, the process keeps the collector it had."""
    was = gc.isenabled()
    others = list(gc.callbacks)  # installed by other tools: not ours to remove
    gc.enable()
    yield
    gc.callbacks[:] = others
    gc.enable() if was else gc.disable()
    assert app_module._gc_users == 0, "an app was left running"


def make(tmp_path: Path, name: str = "a") -> Running:
    root = tmp_path / name
    folders = SystemFolders(root / "cfg", root / "logs", root / "docs")
    return create(AppContext(folders, AppSettings(data_folder=root / "data")))


def pump(done: object, what: str, timeout: float = 10.0) -> None:
    """Run the event loop until `done()`; fail after `timeout` seconds."""
    from PySide6.QtGui import QGuiApplication

    deadline = time.monotonic() + timeout
    while not done():  # type: ignore[operator]
        assert time.monotonic() < deadline, f"timeout: {what}"
        QGuiApplication.processEvents()
        time.sleep(0.001)


def test_the_automatic_collector_is_off_while_the_app_runs_and_back_after(
    tmp_path: Path,
) -> None:
    assert gc.isenabled()
    running = make(tmp_path)
    try:
        assert not gc.isenabled()
    finally:
        running.close()
    assert gc.isenabled()
    running.close()  # twice is safe and counts once
    assert gc.isenabled()
    assert app_module._gc_users == 0


def test_a_collector_that_was_off_before_stays_off(tmp_path: Path) -> None:
    gc.disable()
    running = make(tmp_path)
    assert not gc.isenabled()
    running.close()
    assert not gc.isenabled()


def test_two_apps_in_sequence_and_overlapping_leave_the_collector_as_found(
    tmp_path: Path,
) -> None:
    for name in ("one", "two"):
        running = make(tmp_path, name)
        assert not gc.isenabled()
        running.close()
        assert gc.isenabled()
    first, second = make(tmp_path, "three"), make(tmp_path, "four")
    assert app_module._gc_users == 2
    first.close()
    assert not gc.isenabled()  # the second still runs
    second.close()
    assert gc.isenabled()


def test_a_failed_start_gives_the_collector_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> Running:
        raise RuntimeError("no engine")

    monkeypatch.setattr(app_module, "_create", broken)
    with pytest.raises(RuntimeError):
        make(tmp_path)
    assert gc.isenabled()
    assert app_module._gc_users == 0


class Cell:
    """A cycle: freeing it is the collector's work."""

    def __init__(self, other: object = None) -> None:
        self.me = self
        self.other = other


def test_every_collection_happens_on_the_gui_thread_whatever_other_threads_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtCore import QObject

    monkeypatch.setattr(app_module, "GC_INTERVAL_MS", 5)
    running = make(tmp_path)
    gui = threading.get_ident()
    seen: list[int] = []
    gc.callbacks.append(lambda phase, info: seen.append(threading.get_ident()))
    held = [QObject() for _ in range(50)]  # made here, on the GUI thread

    counts: list[int] = []

    def churn() -> None:
        for round_ in range(300):
            # cycles that point at objects of the GUI thread, dropped here
            [Cell(held[i % len(held)]) for i in range(200)]
            [Cell(Cell(round_)) for _ in range(200)]
            counts.append(gc.get_count()[0])

    worker = threading.Thread(target=churn)
    try:
        worker.start()
        pump(lambda: not worker.is_alive(), "the churning thread to end")
        pump(lambda: len(seen) >= 3, "the timer to collect a few times")
    finally:
        worker.join()
        running.close()
    assert max(counts) > gc.get_threshold()[0], "the churn never reached the threshold"
    assert seen
    assert set(seen) == {gui}, "a collection ran on another thread"


def test_the_timer_frees_a_cycle_made_on_the_gui_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "GC_INTERVAL_MS", 5)
    running = make(tmp_path)
    try:
        cell = Cell()
        ref = weakref.ref(cell)
        del cell
        assert ref() is not None  # nothing frees it by itself
        pump(lambda: ref() is None, "the timer to free the cycle")
    finally:
        running.close()


def test_closing_collects_once_more_on_the_gui_thread(tmp_path: Path) -> None:
    running = make(tmp_path)  # the timer's interval is long: only close can free it
    cell = Cell()
    ref = weakref.ref(cell)
    del cell
    assert ref() is not None
    running.close()
    assert ref() is None


def test_close_deletes_the_engine_before_the_collector_comes_back(
    tmp_path: Path,
) -> None:
    import shiboken6

    running = make(tmp_path)
    engine = running.engine
    seen: list[bool] = []
    gc.callbacks.append(
        lambda phase, info: (
            seen.append(shiboken6.isValid(engine)) if phase == "start" else None
        )
    )
    running.close()
    assert not shiboken6.isValid(engine)  # deleted by close(), not left pending
    assert seen and not any(
        seen
    )  # every collection in close() came after the engine went
    assert gc.isenabled()


def test_a_close_that_raises_still_gives_the_collector_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    running = make(tmp_path)

    def broken() -> None:
        raise RuntimeError("the bench would not close")

    monkeypatch.setattr(running.bridges, "close", broken)
    assert not gc.isenabled()
    with pytest.raises(RuntimeError):
        running.close()
    assert gc.isenabled()
    assert app_module._gc_users == 0
    assert (
        running.window is None and running.engine is None
    )  # the rest went all the same
    running.close()  # asking again after the failure is safe
    assert gc.isenabled()


def test_close_frees_every_bridge_by_reference_counting_on_the_gui_thread(
    tmp_path: Path,
) -> None:
    """No cyclic collection is needed to free the bridges: they are gone before the first one close() runs."""
    running = make(tmp_path)
    names = ("shell", "users", "projects", "settings", "language", "finder", "bench")
    refs = {n: weakref.ref(getattr(running.bridges, n)) for n in names}
    died: dict[str, int] = {}
    for name in names:
        bridge = getattr(running.bridges, name)
        bridge.destroyed.connect(
            lambda *_, name=name: died.setdefault(name, threading.get_ident())
        )
    del bridge
    alive_at_first_collection: list[list[str]] = []
    gc.callbacks.append(
        lambda phase, info: (
            alive_at_first_collection.append(
                [n for n, r in refs.items() if r() is not None]
            )
            if phase == "start"
            else None
        )
    )
    running.close()
    assert alive_at_first_collection, "close() did not collect"
    assert alive_at_first_collection[0] == [], (
        f"kept for a cyclic collection: {alive_at_first_collection[0]}"
    )
    assert died == dict.fromkeys(names, threading.get_ident())


def test_a_thread_of_the_app_that_does_not_end_keeps_the_collector_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "THREAD_WAIT", 0.05)
    running = make(tmp_path)
    stop = threading.Event()
    stuck = threading.Thread(target=stop.wait, name="nanoapp-stuck", daemon=True)
    stuck.start()
    try:
        running.close()
        assert not gc.isenabled()
    finally:
        stop.set()
        stuck.join()
        gc.enable()
        app_module._threads_before.clear()


def test_the_final_close_of_a_process_that_is_ending_never_gives_the_collector_back(
    tmp_path: Path,
) -> None:
    running = make(tmp_path)
    running.close(resume_gc=False)
    assert not gc.isenabled()


def test_close_frees_the_runs_experiments_and_run_bridges_by_reference_counting(
    tmp_path: Path,
) -> None:
    """The bridges of the run screens hold timers, feeds and a log model: none waits for a collection."""
    running = make(tmp_path)
    names = ("runs", "experiments", "run")
    refs = {n: weakref.ref(getattr(running.bridges, n)) for n in names}
    died: dict[str, int] = {}
    for name in names:
        bridge = getattr(running.bridges, name)
        bridge.destroyed.connect(
            lambda *_, name=name: died.setdefault(name, threading.get_ident())
        )
    del bridge
    alive_at_first_collection: list[list[str]] = []
    gc.callbacks.append(
        lambda phase, info: (
            alive_at_first_collection.append(
                [n for n, r in refs.items() if r() is not None]
            )
            if phase == "start"
            else None
        )
    )
    running.close()
    assert alive_at_first_collection, "close() did not collect"
    assert alive_at_first_collection[0] == [], (
        f"kept for a cyclic collection: {alive_at_first_collection[0]}"
    )
    assert died == dict.fromkeys(names, threading.get_ident())


def test_close_with_the_run_bridge_after_a_project_was_opened_leaves_no_thread(
    tmp_path: Path,
) -> None:
    running = make(tmp_path)
    before = {t.name for t in threading.enumerate()}
    running.bridges.experiments.reload()
    running.close()
    assert {
        t.name for t in threading.enumerate() if t.name.startswith("nanoapp-run-")
    } <= before


def test_close_frees_the_queue_bridge_by_reference_counting(tmp_path: Path) -> None:
    """The queue bridge holds a feed and a job list: none waits for a collection."""
    running = make(tmp_path)
    ref = weakref.ref(running.bridges.queue)
    died: list[int] = []
    running.bridges.queue.destroyed.connect(
        lambda *_: died.append(threading.get_ident())
    )
    alive_at_first_collection: list[bool] = []
    gc.callbacks.append(
        lambda phase, info: (
            alive_at_first_collection.append(ref() is not None)
            if phase == "start"
            else None
        )
    )
    running.close()
    assert alive_at_first_collection, "close() did not collect"
    assert alive_at_first_collection[0] is False, "kept for a cyclic collection"
    assert died == [threading.get_ident()]


def test_a_queue_job_in_a_closing_app_leaves_no_thread(tmp_path: Path) -> None:
    running = make(tmp_path)
    before = {t.name for t in threading.enumerate()}
    queue = running.bridges.queue
    queue.add()  # no project: refused, no job
    queue.run()
    running.close()
    assert {
        t.name for t in threading.enumerate() if t.name.startswith("nanoapp-run-")
    } <= before


def _bridges_alive(bridges: object) -> list[str]:
    """The names of the bridges whose Qt object still exists."""
    import dataclasses

    import shiboken6

    return [
        f.name
        for f in dataclasses.fields(bridges)  # type: ignore[arg-type]
        if (b := getattr(bridges, f.name)) is not None and shiboken6.isValid(b)
    ]


def test_close_deletes_every_bridge_even_when_something_still_refers_to_it(
    tmp_path: Path,
) -> None:
    """A name that outlives close() must not keep a bridge's Qt object, its timers and plot feeds alive
    past the engine: freed later, whenever the last name went, they aborted the process."""
    running = make(tmp_path)
    kept = running.bridges
    running.close()
    assert _bridges_alive(kept) == []
    del kept
    gc.collect()  # what is left of the wrappers goes without a crash


def test_a_logged_unreadable_run_does_not_keep_the_bridges_past_close(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The way CI met it: a run whose record is unusable is logged with its error, the error's traceback
    holds the frames that built the bridges, and a handler that keeps records (pytest's, until the test
    ends) kept every bridge alive; pytest's teardown then freed them and the worker crashed."""
    run = tmp_path / "a" / "data" / "Anna" / "p" / "run-1"
    run.mkdir(parents=True)
    (run / "run.json").write_text('{"format": 999}', encoding="utf-8")
    running = make(tmp_path)
    kept = weakref.ref(running.bridges)
    assert any(
        "skipped" in r.getMessage() and isinstance(r.args[-1], BaseException)  # type: ignore[index]
        for r in caplog.records
    ), "the record was not logged with its error: the test sets nothing up"
    running.close()
    bridges = kept()
    assert bridges is not None, "nothing kept the bridges: the test sets nothing up"
    assert _bridges_alive(bridges) == []
