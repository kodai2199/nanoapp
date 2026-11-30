"""Leaving a group, or closing the app, during a run or with entries waiting (M6 step 8b, part 2).

Every way out of a group (leave, another group, another user, the window's close event) goes
through `Run.gate` first: nothing going and nothing waiting goes straight to the bench; else
`Run.leaving` asks (Stay / Leave), and "Leave" clears the queue, asks the run to end and hands the
way out to the bench once nothing is busy. Fakes record the order of calls.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from PySide6.QtCore import QObject
from PySide6.QtGui import QCloseEvent

from nanoapp import app
from nanoapp_core.live import NotSafe
from nanoapp_core.runcontrol import LeftBehind
from tests.bridges_support import make_group, settle, until
from tests.queue_support import FakeQueue, QueueSet, make_entry, ready
from tests.run_support import FakeControl, collect_pairs

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

TITLE = "Transfer curve"


class Window(QObject):
    """What the close gate holds: counts the closes it was asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


@dataclass
class Leave:
    qs: QueueSet
    control: FakeControl
    window: Window
    gate: Any
    other: str
    live: Any  # the live bench of group g (a later group has another)

    @property
    def fake(self) -> FakeQueue:
        return self.qs.fake

    @property
    def run(self) -> Any:
        return self.qs.rs.run

    @property
    def order(self) -> list[str]:
        return self.qs.rs.controls.order

    def going(self) -> None:
        """A run is going."""
        self.control.show(
            busy=True, state="running", title=TITLE, started=1.0, run="r1"
        )
        until(lambda: self.run.busy, what="the run going")

    def ends(self) -> None:
        """The run ended (stopped)."""
        self.control.show(busy=False, state="aborted", title=TITLE, started=1.0)

    def waiting(self, count: int = 3) -> None:
        self.fake.show(
            entries=tuple(make_entry(i + 1) for i in range(count)),
            on=True,
            position=1,
            total=count,
        )


@pytest.fixture
def leave(queue_set: QueueSet) -> Any:
    """A user in group `g` with a second user and group, the bench, control and queue open."""
    control = ready(queue_set)
    base = queue_set.rs.base
    other = base.users.create("second")
    make_group(base, "h")
    window = Window()
    gate = app._close_gate(window, queue_set.rs.run.gate)
    yield Leave(queue_set, control, window, gate, other, queue_set.rs.live.live)
    window.deleteLater()


@dataclass
class Way:
    name: str
    ask: Callable[[Leave], Any]
    made: Callable[[Leave], bool]

    def __repr__(self) -> str:
        return self.name


def _close_event(leave: Leave) -> None:
    event = QCloseEvent()
    leave.gate.eventFilter(leave.window, event)


def _shell(leave: Leave) -> Any:
    return leave.qs.rs.base.shell


WAYS = [
    Way(
        "leave",
        lambda lv: lv.qs.rs.base.bench.leave(),
        lambda lv: _shell(lv).group == "",
    ),
    Way(
        "group",
        lambda lv: _shell(lv).chooseGroup("h"),
        lambda lv: _shell(lv).group == "h",
    ),
    Way(
        "user",
        lambda lv: _shell(lv).chooseUser(lv.other),
        lambda lv: _shell(lv).user == lv.other,
    ),
    Way("window", _close_event, lambda lv: lv.window.closed > 0),
]

NOTHING, RUN, ENTRIES, BOTH = "nothing", "run", "entries", "both"


def arrange(leave: Leave, scene: str) -> None:
    if scene in (RUN, BOTH):
        leave.going()
    if scene in (ENTRIES, BOTH):
        leave.waiting()


def facts(scene: str) -> dict[str, Any]:
    running = scene in (RUN, BOTH)
    return {
        "running": running,
        "title": TITLE if running else "",
        "waiting": 3 if scene in (ENTRIES, BOTH) else 0,
    }


def not_made(leave: Leave, way: Way) -> bool:
    settle()
    return not way.made(leave)


# Nothing going, nothing waiting: straight to the bench.


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_nothing_going_goes_straight_to_the_bench(leave: Leave, way: Way) -> None:
    way.ask(leave)
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
    until(lambda: way.made(leave), what="the way out")
    assert "queue cleared" not in leave.order
    assert leave.live.called("zero")  # M5's flow: zero, then close
    assert leave.live.closed.is_set()


# A run going, entries waiting, or both: the change is kept and asked about.


@pytest.mark.parametrize("scene", [RUN, ENTRIES, BOTH])
@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_run_or_entries_ask_first_and_nothing_is_done(
    leave: Leave, way: Way, scene: str
) -> None:
    arrange(leave, scene)
    leaving = collect_pairs(leave.run.leavingChanged, 0)
    way.ask(leave)
    assert leave.run.leaving == "asking"
    assert leave.run.leaveFacts == facts(scene)
    assert leaving == [()]
    assert not_made(leave, way)
    assert not leave.qs.rs.base.bench.closing
    assert "queue cleared" not in leave.order
    assert (
        leave.control.called("begin_close") == [] and leave.fake.called("clear") == []
    )
    assert leave.live.called("zero") == []


@pytest.mark.parametrize("scene", [RUN, ENTRIES, BOTH])
@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_stay_drops_the_change_and_changes_nothing(
    leave: Leave, way: Way, scene: str
) -> None:
    arrange(leave, scene)
    way.ask(leave)
    leave.run.leaveStay()
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
    assert not_made(leave, way)
    assert leave.control.called("begin_close") == []
    assert leave.fake.called("clear") == []
    assert not leave.qs.rs.base.bench.closing
    leave.run.leaveConfirm()  # nothing is kept: refused
    assert leave.run.leaving == ""
    # asking again asks again
    way.ask(leave)
    assert leave.run.leaving == "asking"


@pytest.mark.parametrize("scene", [RUN, BOTH])
@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_confirm_with_a_run_that_ends_goes_on_through_the_bench(
    leave: Leave, way: Way, scene: str
) -> None:
    arrange(leave, scene)
    way.ask(leave)
    leave.run.leaveConfirm()
    assert leave.run.leaving == "stopping"
    assert leave.run.leaveFacts == facts(scene)
    order = leave.order
    if scene == BOTH:
        assert order.index("queue cleared") < order.index("control stop")
    assert leave.fake.called("clear") == [()]
    assert not_made(leave, way)
    assert leave.live.called("zero") == []  # the bench is asked only afterwards
    leave.ends()
    until(lambda: way.made(leave), what="the way out")
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
    assert order.index("queue cleared") < order.index("control stop")
    assert order.index("control begin_close") < order.index("live closing")
    assert order.index("queue closed") < order.index("control closed")
    live = leave.live
    assert live.calls.index(("zero",)) < live.calls.index(("close",))


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_confirm_with_entries_only_has_nobody_to_wait_for(
    leave: Leave, way: Way
) -> None:
    arrange(leave, ENTRIES)
    way.ask(leave)
    leave.run.leaveConfirm()
    assert leave.run.leaving == ""  # nothing busy: handed to the bench at once
    until(lambda: way.made(leave), what="the way out")
    order = leave.order
    assert order.index("queue cleared") < order.index("control stop")
    assert order.index("control begin_close") < order.index("live closing")
    assert leave.fake.current.entries == ()


def test_the_windows_thread_never_waits_for_the_control(leave: Leave) -> None:
    """A control whose `close` would block: the confirm never calls it on the window's thread."""
    block = threading.Event()
    leave.control.close_gate = block
    leave.going()
    leave.waiting()
    _shell(leave).leaveGroup()
    leave.run.leaveConfirm()  # would hang if it waited on `close`
    assert leave.run.leaving == "stopping"
    assert leave.control.called("close") == []
    main = threading.current_thread().name
    assert leave.control.threads["stop"] == main
    leave.ends()
    until(lambda: leave.control.called("close"), what="the close, on its own thread")
    assert leave.control.threads["close"] != main
    block.set()
    until(lambda: _shell(leave).group == "", what="the group left")


def test_a_second_way_out_replaces_the_first(leave: Leave) -> None:
    leave.going()
    _shell(leave).leaveGroup()
    assert leave.run.leaving == "asking"
    _shell(leave).chooseGroup("h")
    assert leave.run.leaving == "asking"
    leave.run.leaveConfirm()
    leave.ends()
    until(lambda: _shell(leave).group == "h", what="the second way out")


def test_a_second_way_out_while_stopping_replaces_the_first(leave: Leave) -> None:
    leave.going()
    _shell(leave).leaveGroup()
    leave.run.leaveConfirm()
    _shell(leave).chooseUser(leave.other)
    assert leave.run.leaving == "stopping"
    leave.ends()
    until(lambda: _shell(leave).user == leave.other, what="the second way out")
    assert leave.live.called("close") == [()]


# Nothing starts or is added while leaving.


@pytest.mark.parametrize("stage", ["asking", "stopping"])
def test_nothing_starts_or_is_added_while_leaving(leave: Leave, stage: str) -> None:
    leave.going()
    leave.waiting()
    run_refused = collect_pairs(leave.run.refused, 2)
    queue_refused = collect_pairs(leave.qs.queue.refused, 2)
    _shell(leave).leaveGroup()
    if stage == "stopping":
        leave.run.leaveConfirm()
    assert leave.run.leaving == stage
    assert leave.qs.queue.leaving()
    leave.run.start()
    leave.qs.queue.add()
    leave.qs.queue.addSeries("vds", "1, 2")
    leave.qs.queue.run()
    settle()
    assert ("start", "leaving") in run_refused
    assert ("add", "leaving") in queue_refused
    assert ("addSeries", "leaving") in queue_refused
    assert ("run", "leaving") in queue_refused
    assert leave.control.called("start") == []
    assert leave.fake.called("add") == [] and leave.fake.called("run") == []


def test_wrong_calls_are_refused_with_a_code(leave: Leave) -> None:
    refused = collect_pairs(leave.run.refused, 2)
    leave.run.leaveStay()
    leave.run.leaveConfirm()
    leave.run.leaveAnyway()
    assert refused == [
        ("leaveStay", "not-asking"),
        ("leaveConfirm", "not-asking"),
        ("leaveAnyway", "not-leaving"),
    ]
    leave.going()
    _shell(leave).leaveGroup()
    leave.run.leaveAnyway()  # still asking: nothing to force yet
    assert refused[-1] == ("leaveAnyway", "not-leaving")
    leave.run.leaveConfirm()
    leave.run.leaveStay()  # too late: the run is being stopped
    leave.run.leaveConfirm()
    assert refused[-2:] == [("leaveStay", "not-asking"), ("leaveConfirm", "not-asking")]
    assert leave.run.leaving == "stopping"


def test_another_group_while_asking_drops_the_question(leave: Leave) -> None:
    """The group moved by other means (the kept change is gone with it)."""
    leave.going()
    _shell(leave).leaveGroup()
    assert leave.run.leaving == "asking"
    leave.run._group_moved()
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
    leave.run.leaveConfirm()
    assert leave.control.called("begin_close") == []


# A run that will not end.


def clocked(leave: Leave) -> list[float]:
    now = [100.0]
    leave.run.clock = lambda: now[0]
    return now


def stopping(leave: Leave) -> list[float]:
    now = clocked(leave)
    leave.going()
    leave.waiting()
    _shell(leave).leaveGroup()
    leave.run.leaveConfirm()
    assert leave.run.leaving == "stopping" and not leave.run.leaveCanForce
    return now


def test_leave_anyway_is_offered_after_ten_seconds(leave: Leave) -> None:
    now = stopping(leave)
    refused = collect_pairs(leave.run.refused, 2)
    forced = collect_pairs(leave.run.leaveCanForceChanged, 0)
    assert leave.run._leave_timer.isActive()
    now[0] += 9.9
    leave.run._leave_tick()
    assert not leave.run.leaveCanForce
    leave.run.leaveAnyway()
    assert refused == [("leaveAnyway", "too-early")]
    assert leave.control.called("abandon") == []
    now[0] += 0.1
    leave.run._leave_tick()
    assert leave.run.leaveCanForce and forced == [()]
    assert not leave.run._leave_timer.isActive()


def test_leave_anyway_abandons_off_the_window_thread_and_goes_on(leave: Leave) -> None:
    now = stopping(leave)
    now[0] += 10
    leave.run._leave_tick()
    leave.run.leaveAnyway()
    until(lambda: _shell(leave).group == "", what="the group left")
    assert leave.control.threads["abandon"] != threading.current_thread().name
    assert leave.control.called("abandon") == [(app_reason(),)]
    assert leave.run.leaving == "" and not leave.run.leaveCanForce
    order = leave.order
    assert order.index("queue cleared") < order.index("control stop")
    assert order.index("control stop") < order.index("control abandoned")
    assert order.index("control abandoned") < order.index("live closing")
    assert leave.live.closed.is_set()


def app_reason() -> str:
    from nanoapp.bridges.run import ABANDON_REASON

    return ABANDON_REASON


WHAT_WAS_LEFT = {
    "title": TITLE,
    "workers": [4242],
    "instruments": ["smu1", "smu2"],
    "notSafe": ["The run of Transfer curve did not end and was abandoned."],
}


def stuck_for_good(leave: Leave) -> None:
    def refuse(reason: str = "", *, force: bool = False) -> bool:
        leave.control._do("abandon", *((reason, "force") if force else (reason,)))
        if force:
            leave.control.closed = True
        return force  # only the second, forced one reclaims

    leave.control.abandon = refuse  # type: ignore[method-assign]
    leave.control.left = LeftBehind(
        (4242,), ("smu1", "smu2"), (WHAT_WAS_LEFT["notSafe"][0],)
    )


def test_an_abandon_that_fails_is_stuck_and_a_second_leave_anyway_goes_through(
    leave: Leave,
) -> None:
    stuck_for_good(leave)
    now = stopping(leave)
    now[0] += 10
    leave.run._leave_tick()
    refused = collect_pairs(leave.run.refused, 3)
    leave.run.leaveAnyway()
    until(lambda: leave.run.leaving == "stuck", what="stuck")
    assert leave.run.leaveReason == "abandon-failed"
    assert leave.run.leaveCanForce  # "Leave anyway" stays possible
    assert _shell(leave).group == "g" and not leave.live.called("close")
    leave.run.leaveAnyway()  # the second time: through the bench's own "Leave anyway"
    until(lambda: _shell(leave).group == "", what="the group left regardless")
    assert refused == [("leaveAnyway", "abandoned", WHAT_WAS_LEFT)]
    assert leave.run.leaving == "" and leave.run.leaveReason == ""
    assert leave.live.closed.is_set()
    # the second one forces it, off the window's thread, and the bench's close waits for nothing
    assert leave.control.called("abandon") == [(app_reason(),), (app_reason(), "force")]
    assert leave.control.threads["abandon"] != threading.current_thread().name
    assert leave.control.closed_with == [0.0]
    assert leave.control.called("begin_close") == [()]


def test_the_group_going_away_ends_the_question_for_good(leave: Leave) -> None:
    stuck_for_good(leave)
    now = stopping(leave)
    now[0] += 10
    leave.run._leave_tick()
    leave.run.leaveAnyway()
    until(lambda: leave.run.leaving == "stuck", what="stuck")
    leave.run._group_moved()
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
    assert leave.run.leaveReason == "" and not leave.run.leaveCanForce


# The group may stay: a cancel at M5's zero sheet leaves the control working (M6 step 8 fix X1).


def stuck_zero(leave: Leave) -> None:
    leave.live.zero_not_safe = (NotSafe("gate", "smu1:a", "lost", 2.0),)


def leave_and_cancel(leave: Leave, *, run: bool = True) -> None:
    """Leave the group (with a run going), confirm, the run ends, the zero sticks, cancel."""
    bench = leave.qs.rs.base.bench
    if run:
        leave.going()
    _shell(leave).leaveGroup()
    if run:
        assert leave.run.leaving == "asking"
        leave.run.leaveConfirm()
        assert leave.run.leaving == "stopping"
        leave.ends()
    until(lambda: bench.stuck, what="the zero stuck")
    bench.cancelLeave()
    until(lambda: not bench.stuck and not bench.closing, what="the sheet cancelled")
    assert _shell(leave).group == "g" and bench.active


def a_run_starts_and_ends(leave: Leave, name: str) -> None:
    refused = collect_pairs(leave.run.refused, 2)
    ended: list[str] = []
    leave.run.ended.connect(ended.append)
    starts = len(leave.control.called("start"))
    leave.run.start()
    until(lambda: len(leave.control.called("start")) == starts + 1, what="the start")
    leave.control.show(busy=True, state="running", title=TITLE, started=2.0, run=name)
    until(lambda: leave.run.state == "running", what="the run going")
    leave.control.show(busy=False, state="done", title=TITLE, started=2.0, run=name)
    until(lambda: ended, what="the run ended")
    assert ended == ["done"] and not leave.run.busy
    assert refused == []


def test_stop_and_leave_asks_the_run_to_stop_and_does_not_close_the_control(
    leave: Leave,
) -> None:
    leave.going()
    leave.waiting()
    _shell(leave).leaveGroup()
    leave.run.leaveConfirm()
    assert leave.control.called("stop") != []
    assert leave.control.called("begin_close") == [] and not leave.control.closed
    assert leave.fake.called("clear") == [()] and leave.fake.called("close") == []


def test_cancel_at_the_zero_sheet_after_stop_and_leave_keeps_the_group_usable(
    leave: Leave,
) -> None:
    stuck_zero(leave)
    leave.waiting()
    leave_and_cancel(leave)
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
    assert not leave.control.closed and leave.control.called("begin_close") == []
    assert leave.fake.called("close") == [] and not leave.live.called("close")
    a_run_starts_and_ends(leave, "r2")
    # the queue works at once on the same control too
    queue_refused = collect_pairs(leave.qs.queue.refused, 2)
    leave.qs.queue.add()
    leave.qs.queue.run()
    until(lambda: leave.fake.called("run"), what="the queue run")
    assert queue_refused == []


def test_cancelling_first_and_leaving_again_works_in_either_order(
    leave: Leave,
) -> None:
    """Cancel with nothing going, a run, then stop-and-leave and cancel again."""
    stuck_zero(leave)
    leave_and_cancel(leave, run=False)
    assert not leave.control.closed
    a_run_starts_and_ends(leave, "r2")
    leave_and_cancel(leave)  # a run going: asked, confirmed, stopped, cancelled
    assert not leave.control.closed
    a_run_starts_and_ends(leave, "r3")


def test_only_the_benchs_own_close_closes_the_control(leave: Leave) -> None:
    leave.going()
    _shell(leave).leaveGroup()
    leave.run.leaveConfirm()
    leave.ends()
    until(lambda: _shell(leave).group == "", what="the group left")
    assert leave.control.closed and leave.control.called("begin_close") == [()]


# The question follows what goes and what waits while it is open (M6 step 8 fix X5).


def test_the_question_follows_what_goes_and_what_waits(leave: Leave) -> None:
    leave.going()
    leave.waiting()
    _shell(leave).leaveGroup()
    assert leave.run.leaving == "asking" and leave.run.leaveFacts == facts(BOTH)
    leave.ends()
    nothing_running = {"running": False, "title": "", "waiting": 3}
    until(lambda: leave.run.leaveFacts == nothing_running, what="the run's end")
    assert leave.run.leaving == "asking"
    leave.waiting(1)
    until(lambda: leave.run.leaveFacts["waiting"] == 1, what="the queue's change")
    assert leave.run.leaving == "asking" and _shell(leave).group == "g"
    leave.waiting(0)  # nothing is lost any more: the way out goes on by itself
    until(lambda: _shell(leave).group == "", what="the way out")
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}


# After a first "Leave anyway" the control is closed for good: a cancel at the zero sheet keeps
# the group, so the hub makes another control and queue on the same live bench (M6 step 8 fix X6).


def test_cancel_at_the_zero_sheet_after_leave_anyway_gives_a_fresh_control_and_queue(
    leave: Leave,
) -> None:
    controls, queues = leave.qs.rs.controls, leave.qs.queues
    bench = leave.qs.rs.base.bench
    stuck_zero(leave)
    now = stopping(leave)
    now[0] += 10
    leave.run._leave_tick()
    leave.run.leaveAnyway()
    until(lambda: bench.stuck, what="the zero stuck")
    old, old_queue = leave.control, leave.fake
    assert old.closed and bench.hub.control is old
    unavailable = collect_pairs(leave.run.unavailableChanged, 0)
    bench.cancelLeave()
    until(lambda: len(controls.made) == 2, what="the new control")
    new = controls.control
    assert new is not old and new.live is old.live and not new.closed
    assert bench.hub.control is new and bench.hub.queue is queues.queue is not old_queue
    order = controls.order
    second = [i for i, name in enumerate(order) if name == "control made"][1]
    assert order.index("queue closed") < second  # the old queue, first
    assert order.index("control abandoned") < second
    assert order.index("queue made", second) > second
    assert leave.run.unavailable == "" and unavailable == []
    assert _shell(leave).group == "g" and bench.active and leave.run.leaving == ""
    # Start and the queue work again, on the new ones, without leaving the group.
    until(lambda: new.called("offers"), what="the offers")
    until(lambda: leave.run.folderName, what="the form checked")
    refused = collect_pairs(leave.run.refused, 2)
    leave.run.start()
    until(lambda: len(new.called("start")) == 1, what="the start")
    new.show(busy=True, state="running", title=TITLE, started=2.0, run="r2")
    until(lambda: leave.run.state == "running", what="the run going")
    new.show(busy=False, state="done", title=TITLE, started=2.0, run="r2")
    until(lambda: not leave.run.busy, what="the run ended")
    seen = []
    leave.qs.queue.done.connect(lambda action, detail: seen.append(action))
    leave.qs.queue.add()
    until(lambda: seen == ["add"], what="the entry added")
    assert queues.queue.called("add") != [] and old_queue.called("add") == []
    assert old.called("start") == [] and refused == [] and leave.run.unavailable == ""
