"""Leaving a project, or closing the app, during a run or with entries waiting (M6 step 8b, part 2).

Every way out of a project (leave, another project, another user, the window's close event) goes
through `Run.gate` first: nothing going and nothing waiting goes straight to the instruments; else
`Run.leaving` asks (Stay / Leave), and "Leave" clears the queue, asks the run to end and hands the
way out to the instruments once nothing is busy. Fakes record the order of calls.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from nanoapp_core.live.views import NotSafe
from nanoapp_sdk.problem import Problem
from nanoapp_core.runcontrol import LeftBehind
from PySide6.QtCore import QObject
from PySide6.QtGui import QCloseEvent

from nanoapp import app
from tests.bridges_support import make_project, settle, until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import WatchedQueue, make_entry
from tests.run_support import collect_codes, collect_refusals, collect_pairs
from tools.fakes.run import FakeControl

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
    live: Any  # the live instruments of project g (a later project has another)

    @property
    def fake(self) -> WatchedQueue:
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
        until(lambda: self.run.view["busy"], what="the run going")

    def ends(self) -> None:
        """The run ended (stopped)."""
        self.control.show(busy=False, state="stopped", title=TITLE, started=1.0)

    def waiting(self, count: int = 3) -> None:
        self.fake.show(
            entries=(  # a hold point between two runs is no run
                *(make_entry(i + 1) for i in range(count)[:1]),
                *(make_entry(99, kind="hold") for _ in range(count)[1:2]),
                *(make_entry(i + 1) for i in range(count)[1:]),
            ),
            on=count > 0,  # the core queue is off with nothing in it and nothing going
            position=1,
            total=count,
        )


@pytest.fixture
def leave(queue_set: QueueSet) -> Any:
    """A user in project `g` with a second user and project, the instruments, control and queue open."""
    control = ready(queue_set)
    base = queue_set.rs.base
    other = base.users.create("second")
    make_project(base, "h")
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
        lambda lv: lv.qs.rs.base.instruments.leave(),
        lambda lv: _shell(lv).project == "",
    ),
    Way(
        "project",
        lambda lv: _shell(lv).chooseProject("h"),
        lambda lv: _shell(lv).project == "h",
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
        "queueOn": scene in (ENTRIES, BOTH),  # `waiting()` switches the fake queue on
    }


def not_made(leave: Leave, way: Way) -> bool:
    settle()
    return not way.made(leave)


# Nothing going, nothing waiting: straight to the instruments.


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_nothing_going_goes_straight_to_the_instruments(leave: Leave, way: Way) -> None:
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
    assert not leave.qs.rs.base.instruments.closing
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
    assert not leave.qs.rs.base.instruments.closing
    leave.run.leaveConfirm()  # nothing is kept: refused
    assert leave.run.leaving == ""
    # asking again asks again
    way.ask(leave)
    assert leave.run.leaving == "asking"


@pytest.mark.parametrize("scene", [RUN, BOTH])
@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_confirm_with_a_run_that_ends_goes_on_through_the_instruments(
    leave: Leave, way: Way, scene: str
) -> None:
    arrange(leave, scene)
    way.ask(leave)
    leave.run.leaveConfirm()
    assert leave.run.leaving == "stopping"
    assert leave.run.leaveFacts == facts(scene)
    order = leave.order
    if scene == BOTH:
        assert order.index("queue held") < order.index("control stop")
    assert leave.fake.called("stop") == [()]
    assert not_made(leave, way)
    assert leave.live.called("zero") == []  # the instruments are asked only afterwards
    leave.ends()
    until(lambda: way.made(leave), what="the way out")
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}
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
    assert leave.run.leaving == ""  # nothing busy: handed to the instruments at once
    until(lambda: way.made(leave), what="the way out")
    order = leave.order
    assert order.index("queue held") < order.index("control stop")
    assert order.index("control begin_close") < order.index("live closing")
    assert "queue closed" in order  # what waited goes with it, not before


def test_the_windows_thread_never_waits_for_the_control(leave: Leave) -> None:
    """A control whose `close` would block: the confirm never calls it on the window's thread."""
    block = threading.Event()
    leave.control.close_gate = block
    leave.going()
    leave.waiting()
    _shell(leave).leaveProject()
    leave.run.leaveConfirm()  # would hang if it waited on `close`
    assert leave.run.leaving == "stopping"
    assert leave.control.called("close") == []
    main = threading.current_thread().name
    assert leave.control.threads["stop"] == main
    leave.ends()
    until(lambda: leave.control.called("close"), what="the close, on its own thread")
    assert leave.control.threads["close"] != main
    block.set()
    until(lambda: _shell(leave).project == "", what="the project left")


def test_a_second_way_out_replaces_the_first(leave: Leave) -> None:
    leave.going()
    _shell(leave).leaveProject()
    assert leave.run.leaving == "asking"
    _shell(leave).chooseProject("h")
    assert leave.run.leaving == "asking"
    leave.run.leaveConfirm()
    leave.ends()
    until(lambda: _shell(leave).project == "h", what="the second way out")


@pytest.mark.parametrize("stage", ["asking", "stopping"])
def test_nothing_starts_or_is_added_while_leaving(leave: Leave, stage: str) -> None:
    leave.going()
    leave.waiting()
    run_refused = collect_codes(leave.run.refusedProblem)
    queue_refused = collect_codes(leave.qs.queue.refusedProblem)
    _shell(leave).leaveProject()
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
    refused = collect_codes(leave.run.refusedProblem)
    leave.run.leaveStay()
    leave.run.leaveConfirm()
    leave.run.leaveAnyway()
    assert refused == [
        ("leaveStay", "impossible-state"),
        ("leaveConfirm", "impossible-state"),
        ("leaveAnyway", "impossible-state"),
    ]
    leave.going()
    _shell(leave).leaveProject()
    leave.run.leaveAnyway()  # still asking: nothing to force yet
    assert refused[-1] == ("leaveAnyway", "impossible-state")
    leave.run.leaveConfirm()
    leave.run.leaveStay()  # too late: the run is being stopped
    leave.run.leaveConfirm()
    assert refused[-2:] == [
        ("leaveStay", "impossible-state"),
        ("leaveConfirm", "impossible-state"),
    ]
    assert leave.run.leaving == "stopping"


def clocked(leave: Leave) -> list[float]:
    now = [100.0]
    leave.run.clock = lambda: now[0]
    return now


def stopping(leave: Leave) -> list[float]:
    now = clocked(leave)
    leave.going()
    leave.waiting()
    _shell(leave).leaveProject()
    leave.run.leaveConfirm()
    assert leave.run.leaving == "stopping" and not leave.run.leaveCanForce
    return now


def test_leave_anyway_is_offered_after_ten_seconds(leave: Leave) -> None:
    now = stopping(leave)
    refused = collect_codes(leave.run.refusedProblem)
    forced = collect_pairs(leave.run.leaveCanForceChanged, 0)
    assert leave.run._leave.timer.isActive()
    now[0] += 9.9
    leave.run._leave.tick()
    assert not leave.run.leaveCanForce
    leave.run.leaveAnyway()
    assert refused == [("leaveAnyway", "too-early")]
    assert leave.control.called("abandon") == []
    now[0] += 0.1
    leave.run._leave.tick()
    assert leave.run.leaveCanForce and forced == [()]
    assert not leave.run._leave.timer.isActive()


def app_reason() -> str:
    from nanoapp.bridges.run.leave import ABANDON_REASON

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
    leave.run._leave.tick()
    refused = collect_refusals(leave.run.refusedProblem)
    leave.run.leaveAnyway()
    until(lambda: leave.run.leaving == "stuck", what="stuck")
    assert leave.run.leaveReason["code"] == "abandon-failed"
    assert leave.run.leaveCanForce  # "Leave anyway" stays possible
    assert _shell(leave).project == "g" and not leave.live.called("close")
    leave.run.leaveAnyway()  # the second time: through the instruments' own "Leave anyway"
    until(lambda: _shell(leave).project == "", what="the project left regardless")
    ((action, code, facts),) = refused
    assert (action, code, facts) == ("leaveAnyway", "abandoned", WHAT_WAS_LEFT)
    assert leave.run.leaving == "" and leave.run.leaveReason == {}
    assert leave.live.closed.is_set()
    # the second one forces it, off the window's thread, and the instruments' close waits for nothing
    assert leave.control.called("abandon") == [(app_reason(),), (app_reason(), "force")]
    assert leave.control.threads["abandon"] != threading.current_thread().name
    assert leave.control.closed_with == [0.0]
    assert leave.control.called("begin_close") == [()]


# The project may stay: a cancel at M5's zero sheet leaves the control working (M6 step 8 fix X1).


def stuck_zero(leave: Leave) -> None:
    leave.live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0),)


def leave_and_cancel(leave: Leave, *, run: bool = True) -> None:
    """Leave the project (with a run going), confirm, the run ends, the zero sticks, cancel."""
    instruments = leave.qs.rs.base.instruments
    if run:
        leave.going()
    _shell(leave).leaveProject()
    if run:
        assert leave.run.leaving == "asking"
        leave.run.leaveConfirm()
        assert leave.run.leaving == "stopping"
        leave.ends()
    until(lambda: instruments.stuck, what="the zero stuck")
    instruments.cancelLeave()
    until(
        lambda: not instruments.stuck and not instruments.closing,
        what="the sheet cancelled",
    )
    assert _shell(leave).project == "g" and instruments.active


def a_run_starts_and_ends(leave: Leave, name: str) -> None:
    refused = collect_codes(leave.run.refusedProblem)
    ended: list[str] = []
    leave.run.ended.connect(ended.append)
    starts = len(leave.control.called("start"))
    leave.run.start()
    until(lambda: len(leave.control.called("start")) == starts + 1, what="the start")
    leave.control.show(busy=True, state="running", title=TITLE, started=2.0, run=name)
    until(lambda: leave.run.view["state"] == "running", what="the run going")
    leave.control.show(busy=False, state="done", title=TITLE, started=2.0, run=name)
    until(lambda: ended, what="the run ended")
    assert ended == ["done"] and not leave.run.view["busy"]
    assert refused == []


def test_cancel_at_the_zero_sheet_after_stop_and_leave_keeps_the_project_usable(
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
    queue_refused = collect_codes(leave.qs.queue.refusedProblem)
    leave.qs.queue.add()
    leave.qs.queue.run()
    until(lambda: leave.fake.called("run"), what="the queue run")
    assert queue_refused == []


# The question follows what goes and what waits while it is open (M6 step 8 fix X5).


def test_the_question_follows_what_goes_and_what_waits(leave: Leave) -> None:
    leave.going()
    leave.waiting()
    _shell(leave).leaveProject()
    assert leave.run.leaving == "asking" and leave.run.leaveFacts == facts(BOTH)
    leave.ends()
    nothing_running = {"running": False, "title": "", "waiting": 3, "queueOn": True}
    until(lambda: leave.run.leaveFacts == nothing_running, what="the run's end")
    assert leave.run.leaving == "asking"
    leave.waiting(1)
    until(lambda: leave.run.leaveFacts["waiting"] == 1, what="the queue's change")
    assert leave.run.leaving == "asking" and _shell(leave).project == "g"
    leave.waiting(0)  # nothing is lost any more: the way out goes on by itself
    until(lambda: _shell(leave).project == "", what="the way out")
    assert leave.run.leaving == "" and leave.run.leaveFacts == {}


def test_the_run_its_step_waits_for_is_counted_among_the_waiting(leave: Leave) -> None:
    leave.waiting(1)
    queue = leave.run._hub.queue
    queue.show(
        on=True, settling=Problem("settling", {"target": 80, "temperature": None})
    )
    _shell(leave).leaveProject()
    assert leave.run.leaveFacts["waiting"] == 2


# After a first "Leave anyway" the control is closed for good: a cancel at the zero sheet keeps
# the project, so the hub makes another control and queue on the same live instruments (M6 step 8 fix X6).


def test_cancel_at_the_zero_sheet_after_leave_anyway_gives_a_fresh_control_and_queue(
    leave: Leave,
) -> None:
    controls, queues = leave.qs.rs.controls, leave.qs.queues
    instruments = leave.qs.rs.base.instruments
    stuck_zero(leave)
    now = stopping(leave)
    now[0] += 10
    leave.run._leave.tick()
    leave.run.leaveAnyway()
    until(lambda: instruments.stuck, what="the zero stuck")
    old, old_queue = leave.control, leave.fake
    assert old.closed and instruments.hub.control is old
    unavailable = collect_pairs(leave.run.unavailableChanged, 0)
    instruments.cancelLeave()
    until(lambda: len(controls.made) == 2, what="the new control")
    new = controls.control
    assert new is not old and new.live is old.live and not new.closed
    assert (
        instruments.hub.control is new
        and instruments.hub.queue is queues.queue is not old_queue
    )
    order = controls.order
    second = [i for i, name in enumerate(order) if name == "control made"][1]
    assert order.index("queue closed") < second  # the old queue, first
    assert order.index("control abandoned") < second
    assert order.index("queue made", second) > second
    assert leave.run.unavailable == "" and unavailable == []
    assert (
        _shell(leave).project == "g" and instruments.active and leave.run.leaving == ""
    )
    # Start and the queue work again, on the new ones, without leaving the project.
    until(lambda: new.called("offers"), what="the offers")
    until(lambda: leave.run.folderName, what="the form checked")
    refused = collect_codes(leave.run.refusedProblem)
    leave.run.start()
    until(lambda: len(new.called("start")) == 1, what="the start")
    new.show(busy=True, state="running", title=TITLE, started=2.0, run="r2")
    until(lambda: leave.run.view["state"] == "running", what="the run going")
    new.show(busy=False, state="done", title=TITLE, started=2.0, run="r2")
    until(lambda: not leave.run.view["busy"], what="the run ended")
    assert old.called("start") == [] and refused == []


# The queue is on but between two runs (M6 step 10, S3): the question is asked, and once
# the instruments are leaving nothing starts.


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_queue_that_is_on_between_two_runs_asks_before_leaving(
    leave: Leave, way: Way
) -> None:
    leave.fake.show(entries=(), on=True, position=1, total=2)  # popped, not yet busy
    assert not leave.run.view["busy"]
    way.ask(leave)
    assert leave.run.leaving == "asking"
    assert leave.run.leaveFacts == {
        "running": False,
        "title": "",
        "waiting": 0,
        "queueOn": True,
    }
    assert not_made(leave, way) and leave.live.called("zero") == []
    leave.run.leaveConfirm()
    assert leave.fake.called("stop") == [()]
    until(lambda: way.made(leave), what="the way out")


def test_nothing_starts_once_the_instruments_are_closing(leave: Leave) -> None:
    gate = threading.Event()
    leave.live.zero_gate = gate  # the zero waits: the instruments are closing meanwhile
    run_refused = collect_codes(leave.run.refusedProblem)
    queue_refused = collect_codes(leave.qs.queue.refusedProblem)
    _shell(
        leave
    ).leaveProject()  # nothing going, nothing waiting: straight to the instruments
    until(lambda: leave.qs.rs.base.instruments.closing, what="the instruments closing")
    assert leave.run.leaving == "" and not leave.run.canStart
    leave.run.start()
    leave.qs.queue.add()
    leave.qs.queue.run()
    settle()
    assert ("start", "leaving") in run_refused
    assert ("add", "leaving") in queue_refused and ("run", "leaving") in queue_refused
    assert leave.control.called("start") == []
    assert leave.fake.called("add") == [] and leave.fake.called("run") == []
    gate.set()
    until(lambda: _shell(leave).project == "", what="the way out")


@pytest.fixture
def real_leave(real_queue_set: QueueSet) -> Any:
    """`leave`, with the core's own `RunQueue` over the fake control."""
    control = ready(real_queue_set)
    window = Window()
    gate = app._close_gate(window, real_queue_set.rs.run.gate)
    yield Leave(
        real_queue_set,
        control,
        window,
        gate,
        "",
        real_queue_set.rs.live.live,
    )
    window.deleteLater()


def test_leaving_while_the_queue_checks_its_next_entry_starts_nothing(
    real_leave: Leave,
) -> None:
    """The entry is popped and being checked, `busy` still false: the question is asked,
    the confirm drops the entry, and no zero begins before the check has returned."""
    control, queue, live = real_leave.control, real_leave.qs.queue, real_leave.live
    for name in ("a", "b"):
        real_leave.run.setName(name)
        queue.add()
    until(lambda: queue.waiting == 2, what="two entries")
    checking, release = threading.Event(), threading.Event()
    original = control.check

    def slow(request: object) -> object:
        if threading.current_thread() is not threading.main_thread():
            checking.set()
            assert release.wait(30)
        return original(request)

    control.check = slow  # type: ignore[method-assign]
    queue.run()
    # popped, `start` not yet asked; the events keep running: the run may wait its turn
    # behind the adds, and starts when their jobs end on the GUI thread
    until(checking.is_set, what="the entry being checked")
    assert not real_leave.run.view["busy"]
    _shell(real_leave).leaveProject()
    assert real_leave.run.leaving == "asking"
    assert real_leave.run.leaveFacts["queueOn"] is True
    real_leave.run.leaveConfirm()
    assert live.called("zero") == []  # the start in hand has not returned
    release.set()
    until(lambda: _shell(real_leave).project == "", what="the way out")
    assert control.called("start") == []


# Instruments.reload is a way out too (M6 step 10, S5): refused while a run goes or the queue is on.


@pytest.mark.parametrize("scene", [RUN, ENTRIES, "gap"])
def test_reload_is_refused_in_run_while_a_run_goes_or_the_queue_is_on(
    leave: Leave, scene: str
) -> None:
    instruments = leave.qs.rs.base.instruments
    refused = collect_codes(instruments.refusedProblem)
    if scene == "gap":
        leave.fake.show(entries=(), on=True, position=1, total=2)
    else:
        arrange(leave, scene)
    instruments.reload()
    settle()
    assert ("reload", "in-run") in refused
    assert leave.live.called("zero") == [] and not instruments.closing
    assert len(leave.qs.rs.live.made) == 1  # nothing was reopened
    assert leave.run.leaving == ""  # and no question took the place of the person's own


@pytest.mark.parametrize("on", [False, True])
def test_nothing_reopens_the_instruments_while_runs_wait(
    leave: Leave, on: bool
) -> None:
    base = leave.qs.rs.base
    instruments = base.instruments
    refused = collect_codes(instruments.refusedProblem)
    leave.waiting()
    leave.fake.show(entries=leave.fake.view().entries, on=on)
    before = base.settings.showSimulated
    instruments.reload()
    base.settings.setShowSimulated(not before)
    settle()
    reload = "in-run" if on else "runs-waiting"
    assert refused == [("reload", reload), ("setShowSimulated", "runs-waiting")]
    assert base.settings.showSimulated == before
    assert leave.live.called("zero") == [] and not instruments.closing
    assert len(leave.qs.rs.live.made) == 1
    assert leave.run.leaving == ""


def _reopen(leave: Leave, way: str) -> None:
    base = leave.qs.rs.base
    if way == "reload":
        base.instruments.reload()
    else:
        base.settings.setShowSimulated(not base.settings.showSimulated)
    settle()


# The switch of the simulated instruments opens the project again as Refresh does: it is refused
# whenever Refresh is, so no sheet of a refresh can stop, stick on or abandon a run.
@pytest.mark.parametrize("way", ["reload", "simulated"])
@pytest.mark.parametrize("scene", ["run", "gap", "starting"])
def test_no_refresh_and_no_switch_asks_about_a_run(
    leave: Leave, way: str, scene: str
) -> None:
    base = leave.qs.rs.base
    refused = collect_codes(base.instruments.refusedProblem)
    if scene == "run":
        leave.going()
    elif scene == "gap":
        leave.fake.show(entries=(), on=True, position=1, total=2)
    else:  # its checks go: the control is not busy yet
        leave.run._hub.starting = object()
    before = base.settings.showSimulated
    _reopen(leave, way)
    action = "reload" if way == "reload" else "setShowSimulated"
    assert refused == [(action, "in-run")]
    assert leave.run.leaving == "" and base.settings.showSimulated == before
    assert leave.live.called("zero") == [] and leave.control.called("stop") == []
    assert len(leave.qs.rs.live.made) == 1


@pytest.mark.parametrize("way", ["reload", "simulated"])
def test_a_refresh_takes_no_leave_s_place_while_it_stops(
    leave: Leave, way: str
) -> None:
    stopping(leave)
    _reopen(leave, way)
    assert leave.run.leaving == "stopping"
    leave.ends()
    until(lambda: _shell(leave).project == "", what="the leave, not a refresh")


@pytest.mark.parametrize("way", ["reload", "simulated"])
def test_a_refresh_asked_about_a_kept_output_keeps_its_words(
    leave: Leave, way: str
) -> None:
    kept_output(leave)
    _reopen(leave, way)
    assert leave.run.leaving == "asking" and leave.run.leaveFacts["refresh"] is True
    leave.fake.show(entries=(), on=False)
    leave.run._hub.set_changing("plug", True)
    settle()
    assert leave.run.leaveFacts["refresh"] is True
    # no run starts under the question, so its answer never stops one
    refused = collect_codes(leave.run.refusedProblem)
    assert leave.qs.queue.leaving()
    leave.run.start()
    until(lambda: refused, what="the start refused")
    assert refused == [("start", "leaving")] and leave.control.called("start") == []
    leave.run.leaveConfirm()
    assert leave.run.leaving == "" and leave.control.called("abandon") == []


def kept_output(leave: Leave) -> None:
    instruments = leave.qs.rs.base.instruments
    row = {"role": "gate", "instrument": "smu1", "channel": "a"}
    instruments.kept_now = lambda: [{**row, "value": "1", "unit": "V", "run": "r"}]


def test_quit_anyway_closes_and_a_job_that_ends_first_lets_it_through(
    leave: Leave,
) -> None:
    hub = leave.run._hub
    hub.set_changing("plug", True)
    _close_event(leave)
    leave.run.leaveConfirm()
    until(lambda: leave.window.closed > 0, what="the window closed")
    assert leave.run.leaving == ""
    _close_event(leave)  # asking again, the job then ends: the way out goes on
    leave.window.closed = 0
    assert leave.run.leaving == "asking"
    hub.set_changing("plug", False)
    until(lambda: leave.window.closed > 0, what="the window closed")


def test_leave_anyway_abandons_off_the_window_thread_and_goes_on(leave: Leave) -> None:
    now = stopping(leave)
    now[0] += 10
    leave.run._leave.tick()
    leave.run.leaveAnyway()
    until(lambda: _shell(leave).project == "", what="the project left")
    assert leave.control.threads["abandon"] != threading.current_thread().name
    assert leave.control.called("abandon") == [(app_reason(),)]
    assert leave.run.leaving == "" and not leave.run.leaveCanForce
    order = leave.order
    assert order.index("queue held") < order.index("control stop")
    assert order.index("control stop") < order.index("control abandoned")
    assert order.index("control abandoned") < order.index("live closing")
    assert leave.live.closed.is_set()


def test_reload_is_refused_while_a_start_makes_its_checks(leave: Leave) -> None:
    instruments = leave.qs.rs.base.instruments
    refused = collect_codes(instruments.refusedProblem)
    leave.control.start_gate = threading.Event()
    leave.run.start()
    instruments.reload()
    settle()
    leave.control.start_gate.set()
    until(lambda: not leave.run._hub.starting, what="the start answered")
    assert ("reload", "in-run") in refused
    assert leave.live.called("zero") == [] and len(leave.qs.rs.live.made) == 1
    assert leave.run.leaving == ""


def test_cancel_at_the_zero_sheet_keeps_the_waiting_runs(leave: Leave) -> None:
    stuck_zero(leave)
    leave.waiting()
    leave_and_cancel(leave)
    assert leave.fake.view().waiting == 3 and not leave.fake.view().on
    assert leave.fake.called("clear") == []


def test_closing_the_window_while_zeroing_does_not_ask_for_the_runs_again(
    leave: Leave,
) -> None:
    stuck_zero(leave)
    leave.waiting()
    _shell(leave).leaveProject()
    leave.run.leaveConfirm()
    instruments = leave.qs.rs.base.instruments
    until(lambda: instruments.stuck, what="the zero stuck")
    _close_event(leave)
    assert leave.run.leaving == ""
    until(lambda: instruments.stuck, what="the zero tried again")
    instruments.leaveAnyway()
    until(lambda: leave.window.closed, what="the window closed")


def test_a_cancel_keeps_the_cores_own_queue_and_starts_nothing(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue, run = real_queue_set.queue, real_queue_set.rs.run
    base = real_queue_set.rs.base
    control.show(busy=True, state="running", title=TITLE, started=1.0, run="r1")
    until(lambda: run.view["busy"], what="the run going")
    for count in (1, 2):
        run.setName(f"waiting {count}")
        queue.add()
        until(lambda: queue.waiting == count, what="the entry")
    queue.run()
    real_queue_set.rs.live.live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("lost"), 2.0),
    )
    base.shell.leaveProject()
    run.leaveConfirm()
    control.show(busy=False, state="done", title=TITLE, started=1.0)
    until(lambda: base.instruments.stuck, what="the zero stuck")
    base.instruments.cancelLeave()
    until(lambda: not base.instruments.closing, what="the sheet cancelled")
    settle()
    assert queue.waiting == 2 and control.called("start") == []
