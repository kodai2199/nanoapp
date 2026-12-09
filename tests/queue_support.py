"""Fixtures and fakes for the Queue bridge (M6 step 8b).

`FakeQueue` stands in the core's `RunQueue` through `AppContext.queue_factory`: it records every
call (with the thread's name), keeps entries and the hold in a `QueueView` the test can set
(`show`, which also fires `on_change` as the core does, on the calling thread), and writes into the
`order` list the fake control and the fake bench write to. `queue_set` is the bridges on a fake
bench and control with a `FakeQueue`; `real_queue_set` is the same with the core's own `RunQueue`
over the fake control.
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import QueueEntry, QueueView

from nanoapp.bridges.queue import Queue
from tests.bridges_support import until
from tests.run_support import FakeControl, RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"


def make_entry(
    entry_id: int, vds: object = 0.1, ref: str = REF, **more: Any
) -> QueueEntry:
    """An entry as the core builds it: one parameter differs."""
    fields: dict[str, Any] = {
        "id": entry_id,
        "request": Request(ref, {"vds": vds}, f"run {entry_id}", "S", ""),
        "title": "Transfer curve",
        "differs": (("vds", vds, "V"),),
    }
    fields.update(more)
    return QueueEntry(**fields)


def make_hold(entry_id: int) -> QueueEntry:
    """A hold point core builds it: no request, no title, nothing that differs."""
    return QueueEntry(entry_id, None, "", (), "hold")


def make_queue_view(**changes: Any) -> QueueView:
    base: dict[str, Any] = {
        "entries": (),
        "on": False,
        "position": None,
        "total": None,
        "held": None,
        "hold_after": False,
    }
    base.update(changes)
    if "waiting" not in base:  # the runs among the entries, as core counts them
        base["waiting"] = sum(1 for e in base["entries"] if e.kind == "run")
    return QueueView(**base)


class FakeQueue:
    """A `RunQueue` that says what it was asked. Calls land in `calls` as `(name, *args)`."""

    def __init__(
        self, control: Any, on_change: Callable[[], None] | None = None
    ) -> None:
        self.control = control
        self.on_change = on_change
        self.calls: list[tuple[Any, ...]] = []
        self.threads: dict[str, str] = {}
        self.refuse: dict[str, Exception] = {}
        self.current = make_queue_view()
        self.series: tuple[tuple, tuple | None] = ((1.0, 2.0, 3.0), None)
        self.order: list[str] = []
        self.gate: threading.Event | None = None  # `add` and `run` wait for it when set
        self._ids = itertools.count(1)

    def _do(self, name: str, *args: Any) -> None:
        self.threads[name] = threading.current_thread().name
        self.calls.append((name, *args))
        if name in self.refuse:
            raise self.refuse[name]

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [call[1:] for call in self.calls if call[0] == name]

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _entries(self) -> list[QueueEntry]:
        return list(self.current.entries)

    def _index(self, entry_id: int) -> int | None:
        return next(
            (i for i, e in enumerate(self.current.entries) if e.id == entry_id), None
        )

    def _kept(self) -> dict[str, Any]:
        """The view's fields but `waiting`, which follows the entries."""
        return {k: v for k, v in self.current.__dict__.items() if k != "waiting"}

    def _put(self, entries: list[QueueEntry], **more: Any) -> None:
        self.current = make_queue_view(
            **{**self._kept(), **more, "entries": tuple(entries)}
        )

    def add(self, request: Request) -> QueueEntry:
        self._do("add", request)
        if self.gate is not None:
            assert self.gate.wait(30)
        value = request.values.get("vds")
        entry = make_entry(next(self._ids), value, request.experiment, request=request)
        self._put([*self._entries(), entry])
        self._changed()
        return entry

    def series_values(self, request: Request, parameter: str, text: str) -> tuple:
        self._do("series_values", request, parameter, text)
        return self.series

    def add_series(
        self,
        request: Request,
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
    ) -> tuple[QueueEntry, ...]:
        self._do("add_series", request, parameter, text, wait_between)
        entries = tuple(
            make_entry(next(self._ids), value, request.experiment)
            for value in self.series[0]
        )
        mixed: list[QueueEntry] = []
        for entry in entries:
            if wait_between and mixed:
                mixed.append(make_hold(next(self._ids)))
            mixed.append(entry)
        self._put([*self._entries(), *mixed])
        self._changed()
        return entries

    def add_hold(self, before: int) -> QueueEntry:
        self._do("add_hold", before)
        index = self._index(before)
        entries = self._entries()
        if index is None or entries[index].kind != "run":
            raise KeyError(before)
        if index and entries[index - 1].kind == "hold":
            return entries[index - 1]
        hold = make_hold(next(self._ids))
        entries.insert(index, hold)
        self._put(entries)
        self._changed()
        return hold

    def move(self, entry_id: int, by: int) -> None:
        self._do("move", entry_id, by)
        index = self._index(entry_id)
        if index is None:
            raise KeyError(entry_id)
        entries = self._entries()
        entries.insert(max(0, min(len(entries) - 1, index + by)), entries.pop(index))
        self._put(entries)
        self._changed()

    def remove(self, entry_id: int) -> None:
        self._do("remove", entry_id)
        index = self._index(entry_id)
        if index is None:
            raise KeyError(entry_id)
        entries = self._entries()
        del entries[index]
        self._put(entries)
        self._changed()

    def take(self, entry_id: int) -> Request:
        self._do("take", entry_id)
        index = self._index(entry_id)
        if index is None:
            raise KeyError(entry_id)
        entries = self._entries()
        entry = entries.pop(index)
        self._put(entries)
        self._changed()
        return entry.request

    def clear(self) -> None:
        self._do("clear")
        self.order.append("queue cleared")
        self._put([], held=None, on=False, position=None, total=None)
        self._changed()

    def run(self) -> None:
        self._do("run")
        if self.gate is not None:
            assert self.gate.wait(30)
        count = len(self.current.entries)
        self._put(self._entries(), on=True, held=None, position=1, total=count)
        self._changed()

    def stop(self) -> bool:
        self._do("stop")
        return False

    def hold_after(self, on: bool) -> None:
        self._do("hold_after", on)
        self._put(self._entries(), hold_after=on)
        self._changed()

    def proceed(self) -> None:
        self._do("proceed")
        self._put(self._entries(), held=None, on=True)
        self._changed()

    def view(self) -> QueueView:
        return self.current

    def close(self) -> None:
        self._do("close")
        self.order.append("queue closed")

    def show(self, **changes: Any) -> None:
        """Change the view and tell the bridge, as the core does (the calling thread)."""
        self.current = make_queue_view(**{**self._kept(), **changes})
        self._changed()


class FakeQueues:
    """`AppContext.queue_factory`: makes `FakeQueue`s and keeps them."""

    def __init__(self, order: list[str]) -> None:
        self.made: list[FakeQueue] = []
        self.order = order
        self.setup: Callable[[FakeQueue], None] | None = None

    def __call__(
        self, control: Any, on_change: Callable[[], None] | None = None
    ) -> FakeQueue:
        queue = FakeQueue(control, on_change)
        queue.order = self.order
        self.order.append("queue made")
        if self.setup is not None:
            self.setup(queue)
        self.made.append(queue)
        return queue

    @property
    def queue(self) -> FakeQueue:
        return self.made[-1]


@dataclass
class QueueSet:
    """The run bridges and the Queue bridge of a project on a fake bench and control."""

    rs: RunSet
    queues: FakeQueues
    queue: Queue

    def __getattr__(self, name: str) -> Any:
        return getattr(self.rs, name)

    @property
    def fake(self) -> FakeQueue:
        return self.queues.queue


@pytest.fixture
def queue_set(run_set: RunSet) -> Any:
    """Bridges on a fake bench and control; `context.queue_factory` makes `FakeQueue`s."""
    queues = FakeQueues(run_set.controls.order)
    run_set.base.context.queue_factory = queues
    bench = run_set.base.bench
    queue = Queue(
        run_set.base.context,
        run_set.base.shell,
        bench,
        run_set.experiments,
        run_set.run,
    )
    made = QueueSet(run_set, queues, queue)
    yield made
    queue.shutdown()


@pytest.fixture
def real_queue_set(run_set: RunSet) -> Any:
    """The same with the core's own `RunQueue` over the fake control."""
    bench = run_set.base.bench
    queue = Queue(
        run_set.base.context,
        run_set.base.shell,
        bench,
        run_set.experiments,
        run_set.run,
    )
    made = QueueSet(run_set, FakeQueues(run_set.controls.order), queue)
    yield made
    queue.shutdown()


def ready(qs: QueueSet, experiment: str | None = REF) -> FakeControl:
    """Enter a project, wait for the bench, control and queue, open `experiment` in the form."""
    control = open_project(qs.rs)
    until(lambda: qs.queue._hub.queue is not None, what="the queue")
    if experiment is not None:
        qs.rs.experiments.open(experiment)
        until(lambda: qs.rs.run.folderName, what="the first check")
    return control
