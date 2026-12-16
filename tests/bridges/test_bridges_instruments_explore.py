"""The instruments bridge, exploratory fixes: the estimates of a zero and a walk, a limit the file
holds and the core refuses, `discardLimit`, `done`, leaving while the outputs go to zero,
`back`, the close reasons and `address-in-use`."""

import threading
import time
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import LimitView, NotSafe, ZeroView

from nanoapp.bridges.base import said
from nanoapp.bridges.instruments.convert import convert
from tests.bridges_support import FakeFactory, Set, enter_project, settle, until
from tools.fakes.instruments import FakeLive, blank_view
from tests.bridges.test_bridges_instruments_actions import SLOTS, seen, seen_problems
from tests.bridges.test_bridges_instruments_view import instrument, role
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)

LOST = NotSafe("gate", "smu1 channel a", Problem("lost"), 2.0, "V")


def started(
    instruments_set: Set,
    fake_live: FakeFactory,
    roles: Any = None,
    instruments: Any = None,
    **attributes: Any,
) -> FakeLive:
    """A set of instruments open on a view with one connected instrument and one idle role."""
    view = blank_view(
        instruments=(instrument(),) if instruments is None else instruments,
        roles=(role(walk=None),) if roles is None else roles,
        ready=True,
        next="",
        waiting=(),
    )

    def setup(live: FakeLive) -> None:
        live.current = view
        for name, value in attributes.items():
            setattr(live, name, value)

    fake_live.setup = setup
    enter_project(instruments_set)
    until(lambda: instruments_set.instruments.active, what="the instruments open")
    return fake_live.live


def leaving(instruments_set: Set, live: FakeLive) -> None:
    """The way out is asked and the outputs are on their way to zero."""
    instruments_set.instruments.leave()
    until(lambda: live.called("zero"), what="the zero to start")
    settle()
    assert instruments_set.instruments.closing and instruments_set.instruments.active


def zero_job_ended(instruments_set: Set) -> None:
    """Wait, without delivering anything, until the bridge's zero task has ended: its result is
    then on its way and the bridge has not heard of it (the race of a zero ending at the
    moment a person decides)."""
    task = instruments_set.instruments._life.task
    assert task is not None and task.kind == "zero"
    deadline = time.monotonic() + 20
    while not task.ended:
        assert time.monotonic() < deadline, "the zero job did not end"
        time.sleep(0.005)


# The estimates.


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(None, -1), (0.0, 0), (0.0001, 1), (1.0, 1), (1.01, 2), (11.2, 12), (60.0, 60)],
)
def test_zero_remaining_is_whole_seconds_rounded_up(
    seconds: float | None, shown: int
) -> None:
    running = ZeroView("running", remaining_seconds=seconds)
    assert convert(blank_view(zero=running), {})["zeroRemaining"] == shown
    idle = convert(blank_view(zero=ZeroView("idle")), {})
    assert idle["zeroRemaining"] == -1


def test_zero_remaining_notifies_only_when_it_changes(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(instruments_set, fake_live, zero_gate=gate, zero_seconds=11.2)
    instruments = instruments_set.instruments
    changes = seen(instruments.zeroRemainingChanged)
    assert instruments.zeroRemaining == -1 and not instruments.zeroing
    instruments.zero()
    assert instruments.zeroing and instruments.zeroRemaining == 12 and len(changes) == 1
    live.zero_seconds = 11.9  # still 12 whole seconds
    live.fire()
    settle()
    assert instruments.zeroRemaining == 12 and len(changes) == 1
    live.zero_seconds = 10.0
    live.fire()
    until(lambda: instruments.zeroRemaining == 10, what="the new estimate")
    assert len(changes) == 2
    gate.set()
    live.fire()
    until(lambda: not instruments.zeroing, what="the zero to end")
    assert instruments.zeroRemaining == -1 and len(changes) == 3


# The refresh timer.


def test_the_estimate_is_read_again_by_a_timer_that_runs_only_while_zeroing(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(instruments_set, fake_live, zero_gate=gate, zero_seconds=30.0)
    instruments = instruments_set.instruments
    assert not instruments._feed.timer.isActive()
    instruments.zero()
    assert instruments._feed.timer.isActive()
    live.zero_seconds = (
        3.0  # the core recomputes; no change is fired: the timer reads it
    )
    until(lambda: instruments.zeroRemaining == 3, what="the timer to read the view")
    gate.set()
    until(lambda: not instruments.zeroing, what="the timer to see the end")
    assert instruments.zeroRemaining == -1 and not instruments._feed.timer.isActive()


# A limit the file holds and the core refuses.

TOO_LARGE = LimitView("step_delay", "s", 90.0, "too-large")


# discardLimit.


# done(action).


@pytest.mark.parametrize(
    ("slot", "args", "method"),
    [(s, a, m) for s, a, m, _ in SLOTS],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_done_says_which_action_the_core_accepted_and_never_with_refused(
    instruments_set: Set, fake_live: FakeFactory, slot: str, args: tuple, method: str
) -> None:
    live = started(instruments_set, fake_live)
    instruments = instruments_set.instruments
    finished, told = seen(instruments.done), seen_problems(instruments.refusedProblem)
    getattr(instruments, slot)(*args)
    assert finished == [(slot,)] and told == []
    finished.clear()
    live.refuse[method] = Refused(Problem("busy", {"name": "gate"}))
    getattr(instruments, slot)(*args)
    assert finished == []
    if slot == "setChannelLimit":
        assert told == []  # shown in the field
    else:
        assert told == [(slot, "busy", {"name": "gate"})]


# Leaving while the outputs go to zero.


def test_leave_anyway_stops_waiting_closes_and_makes_the_change(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = started(instruments_set, fake_live, zero_gate=threading.Event())
    instruments = instruments_set.instruments
    left = seen(instruments.left)
    leaving(instruments_set, live)
    instruments.leaveAnyway()
    until(lambda: left, what="the leave")
    settle()
    assert live.called("close") == [()] and instruments_set.shell.project == ""
    assert not instruments.closing and not instruments.active and not instruments.stuck
    assert instruments.notSafe == [] and len(fake_live.made) == 1
    assert not instruments._life._close_timer.isActive()


@pytest.mark.parametrize("anyway", [False, True], ids=["cancels", "leaves-anyway"])
@pytest.mark.parametrize("fails", [False, True], ids=["zero-ends", "zero-fails"])
def test_a_zero_that_ends_while_the_person_decides_loses_to_the_decision(
    instruments_set: Set, fake_live: FakeFactory, fails: bool, anyway: bool
) -> None:
    gate = threading.Event()
    extra = {"zero_not_safe": (LOST,)} if fails else {}
    live = started(instruments_set, fake_live, zero_gate=gate, **extra)
    instruments = instruments_set.instruments
    left, stuck = seen(instruments.left), seen(instruments.leaveStuck)
    leaving(instruments_set, live)
    gate.set()
    zero_job_ended(
        instruments_set
    )  # the result is on its way, the bridge has not heard it
    if anyway:
        instruments.leaveAnyway()
        until(lambda: left, what="the leave")
    else:
        instruments.cancelLeave()
    settle()
    settle()
    assert stuck == [] and not instruments.stuck and not instruments.closing
    if anyway:
        assert live.called("close") == [()] and len(left) == 1
        assert instruments_set.shell.project == ""
    else:
        assert live.called("close") == [] and left == [] and instruments.active
        assert instruments_set.shell.project == "g" and len(fake_live.made) == 1
        assert [e["problem"]["code"] for e in instruments.notSafe] == (
            ["lost-at"] if fails else []
        )


def test_two_calls_do_one_thing(instruments_set: Set, fake_live: FakeFactory) -> None:
    gate = threading.Event()
    live = started(instruments_set, fake_live, zero_gate=gate)
    instruments = instruments_set.instruments
    left, closing = seen(instruments.left), seen(instruments.closingChanged)
    leaving(instruments_set, live)
    instruments.cancelLeave()
    instruments.cancelLeave()
    assert len(closing) == 2 and not instruments.closing
    instruments.leaveAnyway()  # after a cancel: no way out is on its way, nothing happens
    settle()
    assert (
        not instruments.closing and left == [] and instruments_set.shell.project == "g"
    )
    assert live.called("zero") == [()] and live.called("close") == []
    leaving(instruments_set, live)
    instruments.leaveAnyway()
    instruments.leaveAnyway()
    instruments.cancelLeave()  # too late: the instruments are closing
    until(lambda: left, what="the leave")
    settle()
    assert live.called("close") == [()] and len(left) == 1
    assert instruments_set.shell.project == ""


def test_cancel_leave_during_the_close_changes_nothing(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    close_gate = threading.Event()
    live = started(instruments_set, fake_live, close_gate=close_gate)
    instruments = instruments_set.instruments
    left = seen(instruments.left)
    instruments.leave()
    until(lambda: live.called("close"), what="the close to start")
    instruments.cancelLeave()
    assert instruments.closing
    close_gate.set()
    until(lambda: left, what="the leave")
    assert instruments_set.shell.project == "" and not instruments.active


# What is not safe.


def lost_view(state: str, **changes: Any) -> Any:
    return blank_view(
        instruments=(instrument(state=state),),
        roles=(role(walk=None),),
        zero=ZeroView("failed", (LOST,)),
        **changes,
    )


@pytest.mark.parametrize(
    ("state", "back"),
    [("connected", True), ("not reachable", False), ("connecting", False)],
)
def test_a_lost_channel_is_back_when_its_instrument_is_connected_again(
    state: str, back: bool
) -> None:
    (one,) = convert(lost_view(state), {})["notSafe"]
    assert (one["role"], one["channel"], one["value"], one["unit"], one["back"]) == (
        "gate",
        "smu1 channel a",
        "2.000",
        "V",
        back,
    )
    assert one["problem"] == said(
        Problem(
            "lost-at",
            {
                "instrument": "smu1 channel a",
                "role": "gate",
                "value": "2.000",
                "unit": "V",
            },
        ),
        role={"en": "gate", "it": "gate"},
    )


@pytest.mark.parametrize("reason", ["close-still-running", "close-failed"])
def test_a_close_reason_keeps_an_empty_role_and_says_the_reason(reason: str) -> None:
    view = blank_view(zero=ZeroView("failed", (NotSafe("", "", Problem(reason)),)))
    (one,) = convert(view, {})["notSafe"]
    assert (one["role"], one["channel"], one["problem"]["code"]) == ("", "", reason)
    assert one["back"] is False


def test_a_stuck_instruments_tells_when_the_instrument_comes_back(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = started(
        instruments_set,
        fake_live,
        instruments=(instrument(state="not reachable"),),
        zero_not_safe=(LOST,),
    )
    instruments = instruments_set.instruments
    stuck = seen(instruments.leaveStuck)
    instruments.leave()
    until(lambda: stuck, what="stuck")
    assert [e["back"] for e in instruments.notSafe] == [False]
    changes = seen(instruments.notSafeChanged)
    live.current = replace(live.current, instruments=(instrument(),))
    live.fire()
    until(lambda: instruments.notSafe[0]["back"], what="back")
    assert len(changes) == 1 and instruments.stuck
    live.fire()
    settle()
    assert len(changes) == 1  # said only once


@pytest.mark.parametrize("reason", ["close-still-running", "close-failed"])
def test_a_close_that_says_a_reason_is_told_once_with_it(
    instruments_set: Set, fake_live: FakeFactory, reason: str
) -> None:
    live = started(
        instruments_set, fake_live, not_safe=(NotSafe("", "", Problem(reason)),)
    )
    instruments = instruments_set.instruments
    told = seen_problems(instruments.refusedProblem)
    instruments.leave()
    until(lambda: told, what="the message")
    settle()
    assert told == [("leave", reason, {})]
    assert instruments_set.shell.project == "" and live.called("close") == [()]


@pytest.mark.parametrize("reason", ["close-still-running", "close-failed"])
def test_a_zero_that_leaves_a_close_reason_is_stuck_with_it(
    instruments_set: Set, fake_live: FakeFactory, reason: str
) -> None:
    started(
        instruments_set, fake_live, zero_not_safe=(NotSafe("", "", Problem(reason)),)
    )
    instruments = instruments_set.instruments
    stuck = seen(instruments.leaveStuck)
    instruments.leave()
    until(lambda: stuck, what="stuck")
    (one,) = instruments.notSafe
    assert (one["role"], one["problem"]["code"], one["back"]) == ("", reason, False)


# One address, one instrument.


@pytest.mark.parametrize(
    ("slot", "args", "method"),
    [
        ("addInstrument", ("smu2", "sim-source-meter", "SIM::1"), "add_instrument"),
        ("setAddress", ("smu2", "SIM::1"), "set_address"),
    ],
)
def test_an_address_in_use_is_refused_with_the_other_instruments_name(
    instruments_set: Set, fake_live: FakeFactory, slot: str, args: tuple, method: str
) -> None:
    live = started(instruments_set, fake_live)
    instruments = instruments_set.instruments
    told, finished = seen_problems(instruments.refusedProblem), seen(instruments.done)
    live.refuse[method] = Refused(Problem("address-in-use", {"instrument": "smu1"}))
    getattr(instruments, slot)(*args)
    assert told == [(slot, "address-in-use", {"instrument": "smu1"})] and finished == []
    assert live.called(method) == [args]


# What the header and the status line need.
