"""What the threads of the core and of the jobs hold never owns the bridge: a PySide wrapper is destroyed
on the thread that drops its last reference, and a QObject must go on the GUI thread."""

import gc
import threading
import weakref
from collections.abc import Callable

from PySide6.QtCore import QObject

from nanoapp.bridges import bench as bench_module
from tests.bridges_support import FakeFactory, Set, enter_project, until

pytest_plugins = ("tests.bridges_support",)


def reaches_qobject(callback: object) -> bool:
    """Whether `callback` holds, through its closure cells or what they hold, a QObject."""
    seen: set[int] = set()
    todo: list[object] = [callback]
    while todo:
        item = todo.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, QObject):
            return True
        if isinstance(item, type) or isinstance(item, (str, bytes, int, float)):
            continue
        if isinstance(item, weakref.ReferenceType):
            continue  # a weak reference does not own
        if callable(item) and getattr(item, "__closure__", None):
            todo.extend(cell.cell_contents for cell in item.__closure__)
        if hasattr(item, "__self__"):
            todo.append(item.__self__)
        todo.extend(vars(item).values() if hasattr(item, "__dict__") else ())
    return False


def test_the_core_callback_holds_no_qobject(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    enter_project(bench_set, "g")
    until(lambda: bench_set.bench.active, what="the bench")
    callback = fake_live.live.kwargs["on_change"]
    assert not reaches_qobject(callback)
    assert reaches_qobject(bench_set.bench._relay)  # the check does see a QObject


def test_the_last_reference_to_the_callback_dropped_on_a_thread_destroys_no_qobject(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    enter_project(bench_set, "g")
    until(lambda: bench_set.bench.active, what="the bench")
    relay = weakref.ref(bench_set.bench._relay)
    holder = [fake_live.live.kwargs["on_change"]]
    fake_live.live.kwargs["on_change"] = None
    dropped: list[int] = []

    def release() -> None:
        holder.clear()  # the worker thread's reference goes here
        dropped.append(threading.get_ident())

    worker = threading.Thread(target=release)
    worker.start()
    worker.join()
    assert dropped and dropped[0] != threading.get_ident()
    assert relay() is not None  # nothing of the bridge went with it
    import shiboken6

    assert shiboken6.isValid(relay())
    assert shiboken6.isValid(bench_set.bench)


def test_a_notifier_whose_bridge_is_gone_does_nothing(qapp: object) -> None:
    notifier = bench_module._Notifier(QObject())  # type: ignore[arg-type]
    gc.collect()  # the stand-in for the relay is gone now
    notifier.core_changed(1)
    notifier.job_finished(object())


class Capture:
    """Stands for the bridge a job's work would capture."""


def test_a_job_that_has_ended_holds_neither_its_work_nor_its_callback() -> None:
    def work_of(capture: Capture) -> Callable[[object], Capture]:
        return lambda job: capture

    ended = threading.Event()
    capture = Capture()
    ref = weakref.ref(capture)
    job = bench_module._Job("open", None, work_of(capture))
    job.on_done = lambda job: ended.set()
    del capture
    job.thread.start()
    assert ended.wait(10)
    job.thread.join(10)
    job.outcome = None  # the result is the GUI thread's to take
    assert ref() is None, "the ended job still holds what its work captured"
    assert not getattr(job.on_done, "__closure__", None)


def test_a_flood_of_core_changes_waits_as_one_delivery(qapp: object) -> None:
    """The core says "changed" up to twenty times a second, and a refresh can take longer
    than that: the changes must not pile up behind the GUI thread (each one a refresh,
    the event loop busy with old news), but wait as one, with the newest generation."""
    from PySide6.QtCore import QCoreApplication

    seen: list[int] = []
    parent = QObject()
    relay = bench_module._Relay(seen.append, lambda job: None, parent)
    notifier = bench_module._Notifier(relay)

    def flood() -> None:
        for gen in range(1, 101):
            notifier.core_changed(gen)

    worker = threading.Thread(target=flood)
    worker.start()
    worker.join()
    QCoreApplication.processEvents()
    assert seen == [100]
    notifier.core_changed(101)  # one that comes after the delivery is delivered too
    QCoreApplication.processEvents()
    assert seen == [100, 101]
