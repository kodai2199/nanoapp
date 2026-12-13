"""`Run.canStart` is computed from what the window sees (M6 step 8 fix Y3).

False whenever a run goes (`busy`, `locked`), the queue is on, a way out is under way or the control
is unavailable; a start the queue made clears it too, with no `Run.start` and no bench signal.
"""

from __future__ import annotations


from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import make_entry

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

TITLE = "Transfer curve"


def test_a_start_the_queue_made_clears_can_start_at_once(queue_set: QueueSet) -> None:
    control = ready(queue_set)
    run = queue_set.rs.run
    assert run.canStart
    control.show(busy=True, state="running", title=TITLE, started=1.0, run="r1")
    until(lambda: run.view["busy"], what="the run going")
    assert run.canStart is False
    assert run.locked  # `locked` is true whenever `busy`
    control.show(busy=False, state="stopped", title=TITLE, started=1.0)
    until(lambda: not run.view["busy"], what="the run over")
    until(lambda: run.canStart, what="startable again")
    assert not run.locked


def test_can_start_is_false_while_the_queue_is_on(queue_set: QueueSet) -> None:
    ready(queue_set)
    run = queue_set.rs.run
    assert run.canStart
    queue_set.fake.show(entries=(make_entry(1),), on=True, position=1, total=1)
    until(lambda: queue_set.queue.on, what="the queue on")
    until(lambda: not run.canStart, what="not startable with the queue on")
    queue_set.fake.show(entries=(), on=False, position=None, total=None)
    until(lambda: not queue_set.queue.on, what="the queue off")
    until(lambda: run.canStart, what="startable with the queue off")


def test_can_start_is_false_while_a_way_out_is_asked(queue_set: QueueSet) -> None:
    ready(queue_set)
    run = queue_set.rs.run
    queue_set.fake.show(entries=(make_entry(1),), held=Problem("held-point"))
    until(lambda: queue_set.queue.waiting == 1, what="an entry waiting")
    assert run.canStart
    queue_set.rs.base.bench.leave()
    until(lambda: run.leaving == "asking", what="the question")
    assert run.canStart is False
    run.leaveStay()
    until(lambda: run.leaving == "", what="stayed")
    until(lambda: run.canStart, what="startable after staying")
