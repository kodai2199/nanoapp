"""Fixtures for the Queue bridge (M6 step 8b).

`queue_set` is the bridges on a fake instruments and control with the core's `RunQueue`, watched
(`WatchedQueue`, `tools/fakes/run.py`, made through `AppContext.queue_factory`); `real_queue_set`
is the same with the queue the app makes by itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest


from nanoapp.bridges.queue import Queue
from tests.bridges_support import until
from tests.run_support import RunSet, open_project, wired
from tools.fakes.run import FORM_REF, FakeControl, WatchedQueue

pytest_plugins = ("tests.bridges_support", "tests.run_support")


class Queues:
    """`AppContext.queue_factory`: makes `WatchedQueue`s and keeps them."""

    def __init__(self, order: list[str]) -> None:
        self.made: list[WatchedQueue] = []
        self.order = order
        self.setup: Callable[[WatchedQueue], None] | None = None

    def __call__(
        self, control: Any, on_change: Callable[[], None] | None = None
    ) -> WatchedQueue:
        queue = WatchedQueue(control, on_change)
        queue.order = self.order
        self.order.append("queue made")
        if self.setup is not None:
            self.setup(queue)
        self.made.append(queue)
        return queue

    @property
    def queue(self) -> WatchedQueue:
        return self.made[-1]

    def shut(self) -> None:
        for queue in self.made:  # past `refuse`: no actor thread is left
            queue._actor.close(5)


@dataclass
class QueueSet:
    """The run bridges and the Queue bridge of a project on a fake instruments and control."""

    rs: RunSet
    queues: Queues
    queue: Queue

    def __getattr__(self, name: str) -> Any:
        return getattr(self.rs, name)

    @property
    def fake(self) -> WatchedQueue:
        return self.queues.queue


def _bridges(run_set: RunSet, queues: Queues) -> Any:
    base = run_set.base
    queue = Queue(
        base.context, base.shell, base.instruments, run_set.experiments, run_set.run
    )
    yield QueueSet(run_set, queues, queue)
    queue.shutdown()
    queues.shut()


@pytest.fixture
def queue_set(run_set: RunSet) -> Any:
    """Bridges on a fake instruments and control; `context.queue_factory` makes `WatchedQueue`s."""
    queues = Queues(run_set.controls.order)
    run_set.base.context.queue_factory = queues
    yield from _bridges(run_set, queues)


@pytest.fixture
def real_queue_set(run_set: RunSet) -> Any:
    """The same with the queue the app makes by itself."""
    yield from _bridges(run_set, Queues(run_set.controls.order))


def ready(qs: QueueSet, experiment: str | None = FORM_REF) -> FakeControl:
    """Enter a project, wait for the instruments, control and queue, open `experiment` in the form."""
    control = open_project(qs.rs)
    until(lambda: qs.queue._hub.queue is not None, what="the queue")
    if experiment is not None:
        qs.rs.experiments.open(experiment)
        until(lambda: qs.rs.run.folderName, what="the first check")
        wired(qs.rs)
    return control
