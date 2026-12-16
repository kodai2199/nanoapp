"""Fixtures for the Queue bridge (M6 step 8b).

`FakeQueue` (`tools/fakes/run.py`) stands in for the core's `RunQueue` through
`AppContext.queue_factory`; `FakeQueues` makes them and writes into the `order` list the fake
control and the fake instruments write to. `queue_set` is the bridges on a fake instruments and control with
a `FakeQueue`; `real_queue_set` is the same with the core's own `RunQueue` over the fake control.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from nanoapp.bridges.queue import Queue
from tests.bridges_support import until
from tests.run_support import RunSet, open_project
from tools.fakes.run import FORM_REF, FakeControl, FakeQueue

pytest_plugins = ("tests.bridges_support", "tests.run_support")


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
    """The run bridges and the Queue bridge of a project on a fake instruments and control."""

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
    """Bridges on a fake instruments and control; `context.queue_factory` makes `FakeQueue`s."""
    queues = FakeQueues(run_set.controls.order)
    run_set.base.context.queue_factory = queues
    instruments = run_set.base.instruments
    queue = Queue(
        run_set.base.context,
        run_set.base.shell,
        instruments,
        run_set.experiments,
        run_set.run,
    )
    made = QueueSet(run_set, queues, queue)
    yield made
    queue.shutdown()


@pytest.fixture
def real_queue_set(run_set: RunSet) -> Any:
    """The same with the core's own `RunQueue` over the fake control."""
    instruments = run_set.base.instruments
    queue = Queue(
        run_set.base.context,
        run_set.base.shell,
        instruments,
        run_set.experiments,
        run_set.run,
    )
    made = QueueSet(run_set, FakeQueues(run_set.controls.order), queue)
    yield made
    queue.shutdown()


def ready(qs: QueueSet, experiment: str | None = FORM_REF) -> FakeControl:
    """Enter a project, wait for the instruments, control and queue, open `experiment` in the form."""
    control = open_project(qs.rs)
    until(lambda: qs.queue._hub.queue is not None, what="the queue")
    if experiment is not None:
        qs.rs.experiments.open(experiment)
        until(lambda: qs.rs.run.folderName, what="the first check")
    return control
