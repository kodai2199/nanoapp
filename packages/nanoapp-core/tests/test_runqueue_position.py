"""The queue's "Run n of m": a run begun with Start is not one of its runs (position 0 while it
waits for that run to end), and the position is told before the run it names begins."""

from types import SimpleNamespace

import pytest

from nanoapp_core.runstate import RunState

from core_support.queue_rig import FakeControl, sweep
from nanoapp_sdk.problem import Problem


class Watching(FakeControl):
    """Says what the queue had told when each `start` came, and whether a run (not the queue's) goes."""

    def __init__(self):
        super().__init__()
        self.told = []
        self.at_start = []
        self.busy = False

    def view(self):
        return SimpleNamespace(request=self.last, busy=self.busy)

    def start(self, request):
        self.at_start.append(list(self.told))
        return super().start(request)


@pytest.fixture
def fake():
    return Watching()


def test_a_run_begun_with_start_is_not_counted_while_the_queue_waits_for_it(fake, made):
    q = made(on_change=lambda: fake.told.append(q.view().position))
    fake.busy = True
    q.add(sweep(vds=0.1))
    q.run()
    view = q.view()
    assert (view.on, view.position, view.total, view.waiting) == (True, 0, 1, 1)
    assert 1 not in fake.told and fake.started == []
    fake.busy = False
    fake.end()
    view = q.view()
    assert (view.position, view.total) == (1, 1)


def test_the_position_is_told_before_each_run_begins(fake, made):
    q = made(on_change=lambda: fake.told.append(q.view().position))
    q.add(sweep(vds=0.1))
    q.add(sweep(vds=0.2))
    q.run()
    fake.end()
    assert [told[-1] for told in fake.at_start] == [1, 2]


def test_stopping_the_last_run_does_not_hold_an_empty_queue(fake, made):
    q = made()
    q.add(sweep(vds=0.1))
    q.add(sweep(vds=0.2))
    q.run()
    fake.end(RunState.STOPPED)
    view = q.view()
    assert (
        view.held == Problem("held-stopped") and view.waiting == 1 and view.on is False
    )
    q.proceed()
    fake.end(RunState.STOPPED)
    view = q.view()
    assert (view.on, view.held, view.position, view.total) == (False, None, None, None)


def test_a_stop_in_the_gap_after_the_last_run_does_not_hold_an_empty_queue(fake, made):
    q = made()
    q.add(sweep(vds=0.1))
    q.run()
    assert q.view().waiting == 0 and q.view().on
    assert q.stop() is True  # taken: the Stop is not an error, and holds nothing
    view = q.view()
    assert view.held is None and view.waiting == 0
