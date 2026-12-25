"""What is added while a run goes switches the queue on to go on after it, unless something came
between the press and its landing (a series takes seconds to add): every state of the queue at the
press, with everything that can happen before the add lands."""

from dataclasses import replace

import pytest

from core_support.queue_rig import FakeControl, sweep
from nanoapp_core import queuestate as qs
from nanoapp_core.queuestate import QueueState, transition
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunResult, RunState
from nanoapp_sdk.problem import Problem


def after(queue: QueueState, *events) -> QueueState:
    for event in events:
        queue, _ = transition(queue, event)
    return queue


def ended(state=RunState.DONE, safe=True):
    return qs.QEnded(RunResult("r", state, None, None, safe, () if safe else ("on",)))


EMPTY = QueueState()
WAITING = after(EMPTY, qs.QAdd("old", "old"))
AT_PRESS = {
    "empty": EMPTY,
    "runs waiting": WAITING,
    "hold point on top": after(WAITING, qs.QHoldAfter(True)),
    "held": after(WAITING, qs.QRun(settle=False), ended(RunState.FAILED)),
    "held, its run removed": after(
        WAITING, qs.QRun(settle=False), ended(RunState.FAILED), qs.QRemove(1)
    ),
    "held, nothing waiting": replace(EMPTY, held=Problem("held-failed")),
    "closed": after(EMPTY, qs.QClose()),
}
BETWEEN = {
    "nothing": ((), True),
    "the run is done": ((ended(),), True),
    "the run fails": ((ended(RunState.FAILED),), False),
    "the run is stopped": ((ended(RunState.STOPPED),), False),
    "the run is not safe": ((ended(safe=False),), False),
    "the start fails": ((qs.QEnded(None),), False),
    "Stop with no run left": ((qs.QStop(),), False),
    "Stop, or another start": ((qs.QRenew(),), False),
    "Clear": ((qs.QClear(),), False),
    "the project closes": ((qs.QClose(),), False),
    "another add, older": ((qs.QAdd("other", "other"),), False),
}
ADDS = {
    "a run": lambda epoch: qs.QAdd("new", "new", follow=epoch),
    "a series": lambda epoch: qs.QAddMany(
        (("new", "1"), ("new", "2")), wait_between=True, follow=epoch
    ),
}


@pytest.mark.parametrize("add", ADDS)
@pytest.mark.parametrize("between", BETWEEN)
@pytest.mark.parametrize("press", AT_PRESS)
def test_an_add_goes_on_after_the_run_only_when_nothing_came_between(
    press, between, add
):
    queue = AT_PRESS[press]
    events, may = BETWEEN[between]
    landed = after(queue, *events, ADDS[add](queue.epoch))
    # older runs, or a hold, wait for a person; one of a run that is gone is no hold
    goes = may and press in (
        "empty",
        "held, its run removed",
        "held, nothing waiting",
    )
    assert landed.on == goes and landed.awake == goes
    assert "new" in [item.ref for item in landed.items]  # never lost
    if goes:  # and a bad end from here on holds it as any queue
        held = after(landed, ended(RunState.FAILED)).held
        assert held is not None and held.code == "held-failed"


def test_an_add_that_asks_for_nothing_leaves_the_queue_off():
    assert not after(EMPTY, qs.QAdd("new", "new")).on


@pytest.mark.parametrize("between", BETWEEN)
@pytest.mark.parametrize("held", [False, True])
def test_a_run_or_continue_pressed_before_it_does_nothing(held, between):
    """The job of a pressed button may wait behind an add."""
    queue = AT_PRESS["held" if held else "runs waiting"]
    events, may = BETWEEN[between]
    now = after(queue, *events, qs.QAdd("new", "new"))
    press = (
        qs.QProceed(seen=queue.hold, epoch=queue.epoch, settle=False)
        if held
        else qs.QRun(epoch=queue.epoch, settle=False)
    )
    assert after(now, press).on == (may or between == "another add, older")


@pytest.fixture
def going():
    """A run started by hand goes; the queue is empty."""
    control = FakeControl()
    control.blockers = (Problem("run-active", {"experiment": "x"}),)
    queue = RunQueue(control)
    yield control, queue
    queue.close()


@pytest.mark.parametrize("series", [False, True])
def test_the_first_run_added_starts_when_the_run_is_done(going, series):
    control, queue = going
    if series:
        queue.add_series(sweep(vds=0.1), "vds", "0.1; 0.2", follow=queue.epoch)
    else:
        queue.add(sweep(vds=0.1), follow=queue.epoch)
    assert queue.view().on and control.started == []
    control.blockers = ()
    control.end()
    assert [r.values["vds"] for r in control.started] == [0.1]


def test_it_starts_at_once_when_the_run_is_done_before_the_add_lands(going):
    control, queue = going
    asked = queue.epoch
    control.blockers = ()
    control.end()
    queue.add(sweep(vds=0.1), follow=asked)
    assert [r.values["vds"] for r in control.started] == [0.1]


def test_what_a_stop_left_waiting_is_not_started_by_a_later_add(going):
    control, queue = going
    asked = queue.epoch
    queue.renew()  # Stop, as the series is still being added
    queue.add_series(sweep(vds=0.1), "vds", "0.1; 0.2", follow=asked)
    queue.add(sweep(vds=0.3), follow=queue.epoch)
    control.blockers = ()
    control.end()
    view = queue.view()
    assert (view.on, view.waiting, view.held) == (False, 3, None)
    assert control.started == []


def test_a_start_that_fails_after_the_add_landed_holds_the_queue(going):
    control, queue = going
    queue.add(sweep(vds=0.1), follow=queue.epoch)
    queue.stop()  # what the window does when its start is refused
    control.blockers = ()
    control.end()
    assert queue.view().held == Problem("held-stopped") and control.started == []
