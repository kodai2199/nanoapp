"""A run still being added is as good as waiting: nothing reopens the instruments under it."""

from __future__ import annotations

import threading

import pytest

from tests.bridges_support import settle, until
from tests.queue_support import QueueSet, ready
from tests.run_support import collect_codes

pytest_plugins = ("tests.queue_support",)


@pytest.mark.parametrize("way", ["reload", "simulated"])
def test_an_add_in_flight_refuses_what_would_drop_it(
    real_queue_set: QueueSet, way: str
) -> None:
    control = ready(real_queue_set)
    queue, base = real_queue_set.queue, real_queue_set.rs.base
    refused = collect_codes(base.instruments.refusedProblem)
    gate = threading.Event()
    check = control.check

    def slow(request):
        if threading.current_thread() is not threading.main_thread():
            assert gate.wait(30)
        return check(request)

    control.check = slow
    queue.add()
    assert queue.busy and queue._hub.has_work()
    before = base.settings.showSimulated
    if way == "reload":
        base.instruments.reload()
    else:
        base.settings.setShowSimulated(not before)
    settle()
    action = "reload" if way == "reload" else "setShowSimulated"
    assert refused == [(action, "queue-waiting")]
    assert base.settings.showSimulated == before
    gate.set()
    until(lambda: queue.waiting == 1 and not queue.busy, what="the run lined up")


def test_the_hub_is_told_idle_when_an_add_is_refused(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue = real_queue_set.queue
    idle = []
    real = queue._hub.idle
    queue._hub.idle = lambda: (idle.append(queue._hub.lining_up), real())

    def refuse(request):
        raise RuntimeError("no")

    control.check = refuse
    queue.add()
    until(lambda: not queue.busy, what="the job")
    assert idle and idle[-1] is False
