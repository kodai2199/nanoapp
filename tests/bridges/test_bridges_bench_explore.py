"""The bench bridge, exploratory fixes: the estimates of a zero and a walk, a limit the file
holds and the core refuses, `discardLimit`, `done`, leaving while the outputs go to zero,
`back`, the close reasons and `address-in-use`."""

import threading
import time
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import LimitView, NotSafe, WalkView, ZeroView

from nanoapp.bridges.base import said
from nanoapp.bridges.bench.convert import convert
from tests.bridges_support import FakeFactory, Set, enter_project, settle, until
from tools.fakes.bench import FakeLive, blank_view
from tests.bridges.test_bridges_bench_actions import SLOTS, seen_problems
from tests.bridges.test_bridges_bench_view import instrument, role
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)

LOST = NotSafe("gate", "smu1 channel a", Problem("lost"), 2.0, "V")


def seen(signal: Any) -> list[tuple[Any, ...]]:
    found: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: found.append(args))
    return found


def started(
    bench_set: Set,
    fake_live: FakeFactory,
    roles: Any = None,
    instruments: Any = None,
    **attributes: Any,
) -> FakeLive:
    """A bench open on a view with one connected instrument and one idle role."""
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
    enter_project(bench_set)
    until(lambda: bench_set.bench.active, what="the bench open")
    return fake_live.live


def gate_role(bench_set: Set) -> dict[str, Any]:
    return next(r for r in bench_set.bench.roles if r["name"] == "gate")


def leaving(bench_set: Set, live: FakeLive) -> None:
    """The way out is asked and the outputs are on their way to zero."""
    bench_set.bench.leave()
    until(lambda: live.called("zero"), what="the zero to start")
    settle()
    assert bench_set.bench.closing and bench_set.bench.active


def zero_job_ended(bench_set: Set) -> None:
    """Wait, without delivering anything, until the bridge's zero task has ended: its result is
    then on its way and the bridge has not heard of it (the race of a zero ending at the
    moment a person decides)."""
    task = bench_set.bench._life.task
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
    assert convert(blank_view(zero=running), {}, {})["zeroRemaining"] == shown
    idle = convert(blank_view(zero=ZeroView("idle")), {}, {})
    assert idle["zeroRemaining"] == -1


@pytest.mark.parametrize(
    ("walk", "shown"),
    [
        (None, -1),
        (WalkView(2.0, "walking", 0.0), 0),
        (WalkView(2.0, "walking", 2.4), 3),
        (WalkView(2.0, "stopping", 3.0), 3),
    ],
)
def test_walk_remaining_is_a_role_field_with_the_same_convention(
    walk: WalkView | None, shown: int
) -> None:
    (one,) = convert(blank_view(roles=(role(walk=walk),)), {}, {})["roles"]
    assert one["walkRemaining"] == shown


def test_zero_remaining_notifies_only_when_it_changes(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate, zero_seconds=11.2)
    bench = bench_set.bench
    changes = seen(bench.zeroRemainingChanged)
    assert bench.zeroRemaining == -1 and not bench.zeroing
    bench.zero()
    assert bench.zeroing and bench.zeroRemaining == 12 and len(changes) == 1
    live.zero_seconds = 11.9  # still 12 whole seconds
    live.fire()
    settle()
    assert bench.zeroRemaining == 12 and len(changes) == 1
    live.zero_seconds = 10.0
    live.fire()
    until(lambda: bench.zeroRemaining == 10, what="the new estimate")
    assert len(changes) == 2
    gate.set()
    live.fire()
    until(lambda: not bench.zeroing, what="the zero to end")
    assert bench.zeroRemaining == -1 and len(changes) == 3


def test_walk_remaining_notifies_the_roles_only_when_it_changes(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    walking = role(walk=WalkView(2.0, "walking", 4.0))
    live = started(bench_set, fake_live, roles=(walking,))
    bench = bench_set.bench
    assert gate_role(bench_set)["walkRemaining"] == 4
    changes = seen(bench.rolesChanged)
    live.fire()
    settle()
    assert changes == []
    live.current = replace(
        live.current, roles=(role(walk=WalkView(2.0, "walking", 3.2)),)
    )
    live.fire()
    until(lambda: gate_role(bench_set)["walkRemaining"] == 4, what="3.2 s")
    live.current = replace(live.current, roles=(role(walk=None),))
    live.fire()
    until(lambda: gate_role(bench_set)["walkRemaining"] == -1, what="no walk")


# The refresh timer.


def test_the_estimate_is_read_again_by_a_timer_that_runs_only_while_zeroing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate, zero_seconds=30.0)
    bench = bench_set.bench
    assert not bench._feed.timer.isActive()
    bench.zero()
    assert bench._feed.timer.isActive()
    live.zero_seconds = (
        3.0  # the core recomputes; no change is fired: the timer reads it
    )
    until(lambda: bench.zeroRemaining == 3, what="the timer to read the view")
    gate.set()
    until(lambda: not bench.zeroing, what="the timer to see the end")
    assert bench.zeroRemaining == -1 and not bench._feed.timer.isActive()


def test_the_estimate_is_read_again_by_a_timer_that_runs_only_while_walking(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = started(
        bench_set, fake_live, roles=(role(walk=WalkView(2.0, "walking", 9.0)),)
    )
    bench = bench_set.bench
    assert bench._feed.timer.isActive()
    live.current = replace(
        live.current, roles=(role(walk=WalkView(2.0, "walking", 2.0)),)
    )
    until(lambda: gate_role(bench_set)["walkRemaining"] == 2, what="the timer")
    live.current = replace(live.current, roles=(role(walk=None),))
    until(lambda: not bench._feed.timer.isActive(), what="the timer to stop")
    assert gate_role(bench_set)["walkRemaining"] == -1


# A limit the file holds and the core refuses.

TOO_LARGE = LimitView("step_delay", "s", 90.0, "too-large")


def test_a_limit_from_the_file_carries_its_error_apart_from_an_edit() -> None:
    bad = role(limits=(TOO_LARGE, LimitView("max_step", "V", 0.5)), walk=None)
    (one,) = convert(blank_view(roles=(bad,)), {}, {})["roles"]
    held, fine = one["limits"]
    assert (held["text"], held["error"]["code"], held["fromFile"]) == (
        "90",
        "invalid",
        True,
    )
    assert (fine["error"], fine["fromFile"]) == ({}, False)
    typed = {("gate", "step_delay"): ("abc", Problem("invalid", {"reason": "other"}))}
    (one,) = convert(blank_view(roles=(bad,)), typed, {})["roles"]
    held = one["limits"][0]
    assert (held["text"], held["error"]["code"], held["fromFile"]) == (
        "abc",
        "invalid",
        False,
    )
    assert held["good"] == "90"


def test_the_problem_of_a_file_limit_has_the_reason_and_the_bound(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    started(bench_set, fake_live, roles=(role(limits=(TOO_LARGE,), walk=None),))
    bench = bench_set.bench
    limits = gate_role(bench_set)["limits"]
    assert limits[0]["error"]["facts"] == {"reason": "too-large", "max": 60.0}
    assert limits[0]["error"]["words"]["en"] == "At most 60 s."


def test_a_refused_edit_of_it_shows_in_place_and_discarding_shows_the_file_again(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = started(bench_set, fake_live, roles=(role(limits=(TOO_LARGE,), walk=None),))
    bench = bench_set.bench
    live.refuse["set_limit"] = Refused(
        Problem("invalid", {"reason": "too-large", "max": 60.0})
    )
    refused = seen_problems(bench.refusedProblem)
    bench.setLimit("gate", "step_delay", "120")
    held = gate_role(bench_set)["limits"][0]
    assert (held["text"], held["error"]["code"], held["fromFile"]) == (
        "120",
        "invalid",
        False,
    )
    assert held["error"]["facts"] == {"reason": "too-large", "max": 60.0}
    assert refused == []  # a field shows it in place
    bench.discardLimit("gate", "step_delay")
    held = gate_role(bench_set)["limits"][0]
    assert (held["text"], held["fromFile"]) == ("90", True)


# discardLimit.


def test_discarding_a_limit_forgets_its_edit_and_asks_the_core_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = started(bench_set, fake_live)
    bench = bench_set.bench
    told, finished = seen_problems(bench.refusedProblem), seen(bench.done)
    live.refuse["set_limit"] = Refused(Problem("invalid", {"reason": "negative"}))
    bench.setLimit("gate", "max_voltage", "-1")
    bench.setLimit("gate", "max_step", "abc")
    calls, changes = list(live.calls), seen(bench.rolesChanged)
    bench.discardLimit("gate", "max_voltage")
    voltage, step = gate_role(bench_set)["limits"]
    assert (voltage["text"], voltage["error"]) == ("25", {})  # the saved value again
    assert (step["text"], step["error"]["code"]) == (
        "abc",
        "invalid",
    )  # another limit stays
    assert step["error"]["facts"] == {"reason": "negative"}
    assert live.calls == calls and changes  # nothing asked; the field is told
    assert finished == [] and told == []
    bench.discardLimit("gate", "max_voltage")  # nothing to forget: harmless
    bench.discardLimit("nobody", "nothing")
    assert live.calls == calls


# done(action).

DONE_ONLY = [
    ("setLimit", ("gate", "max_voltage", "25"), "set_limit"),
    ("setValue", ("gate", "2"), "set"),
]


@pytest.mark.parametrize(
    ("slot", "args", "method"),
    [(s, a, m) for s, a, m, _ in SLOTS] + DONE_ONLY,
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_done_says_which_action_the_core_accepted_and_never_with_refused(
    bench_set: Set, fake_live: FakeFactory, slot: str, args: tuple, method: str
) -> None:
    live = started(bench_set, fake_live)
    bench = bench_set.bench
    finished, told = seen(bench.done), seen_problems(bench.refusedProblem)
    getattr(bench, slot)(*args)
    assert finished == [(slot,)] and told == []
    finished.clear()
    live.refuse[method] = Refused(Problem("busy", {"name": "gate"}))
    getattr(bench, slot)(*args)
    assert finished == []
    if slot in ("setLimit", "setValue"):
        assert told == []  # shown in the field
    else:
        assert told == [(slot, "busy", {"name": "gate"})]


def test_done_is_not_said_for_a_slot_that_asks_the_core_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    started(bench_set, fake_live)
    bench = bench_set.bench
    finished = seen(bench.done)
    bench.discardSet("gate")
    bench.discardLimit("gate", "max_step")
    assert finished == []


# Leaving while the outputs go to zero.


def test_cancel_leave_goes_back_to_the_bench_and_the_zero_goes_on(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate, zero_seconds=8.0)
    bench = bench_set.bench
    left, closing = seen(bench.left), seen(bench.closingChanged)
    leaving(bench_set, live)
    live.fire()  # the core says the zero started
    until(lambda: bench.zeroRemaining == 8, what="the estimate")
    assert bench._feed.timer.isActive()
    bench.cancelLeave()
    assert not bench.closing and bench.active and not bench.stuck
    assert not bench._life._close_timer.isActive()
    assert bench.zeroing and bench.zeroRemaining == 8  # the zero goes on in the core
    assert len(closing) == 2 and left == [] and bench_set.shell.project == "g"
    gate.set()
    live.fire()
    until(lambda: not bench.zeroing, what="the zero to end")
    settle()
    # The change is dropped: the end of the zero does not leave, nor close.
    assert (
        live.called("close") == [] and bench_set.shell.project == "g" and bench.active
    )
    assert len(fake_live.made) == 1 and left == []
    # A later way out starts again, and works.
    bench.leave()
    until(lambda: left, what="the later leave")
    assert live.called("close") == [()] and bench_set.shell.project == ""


def test_leave_anyway_stops_waiting_closes_and_makes_the_change(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = started(bench_set, fake_live, zero_gate=threading.Event())
    bench = bench_set.bench
    left = seen(bench.left)
    leaving(bench_set, live)
    bench.leaveAnyway()
    until(lambda: left, what="the leave")
    settle()
    assert live.called("close") == [()] and bench_set.shell.project == ""
    assert not bench.closing and not bench.active and not bench.stuck
    assert bench.notSafe == [] and len(fake_live.made) == 1
    assert not bench._life._close_timer.isActive()


def test_leave_anyway_while_the_close_is_slow_goes_on_when_it_ends(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    close_gate = threading.Event()
    live = started(
        bench_set, fake_live, zero_gate=threading.Event(), close_gate=close_gate
    )
    bench = bench_set.bench
    left = seen(bench.left)
    leaving(bench_set, live)
    bench.leaveAnyway()
    until(lambda: live.called("close"), what="the close to start")
    assert bench.closing and left == []
    close_gate.set()
    until(lambda: left, what="the leave")
    assert live.called("close") == [()]


def test_a_zero_that_ends_while_the_person_cancels_loses_to_the_cancel(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate)
    bench = bench_set.bench
    left = seen(bench.left)
    leaving(bench_set, live)
    gate.set()
    zero_job_ended(bench_set)  # its result is on its way
    bench.cancelLeave()
    assert not bench.closing and bench.active
    settle()
    settle()
    assert live.called("close") == [] and left == [] and bench_set.shell.project == "g"
    assert not bench.closing and not bench.stuck and len(fake_live.made) == 1


def test_a_zero_that_ends_while_the_person_leaves_anyway_closes_once(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate)
    bench = bench_set.bench
    left = seen(bench.left)
    leaving(bench_set, live)
    gate.set()
    zero_job_ended(bench_set)
    bench.leaveAnyway()
    until(lambda: left, what="the leave")
    settle()
    assert live.called("close") == [()] and bench_set.shell.project == ""
    assert len(left) == 1 and not bench.closing


def test_a_zero_that_fails_while_the_person_leaves_anyway_is_not_stuck(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate, zero_not_safe=(LOST,))
    bench = bench_set.bench
    left, stuck = seen(bench.left), seen(bench.leaveStuck)
    leaving(bench_set, live)
    gate.set()
    zero_job_ended(bench_set)
    bench.leaveAnyway()
    until(lambda: left, what="the leave")
    settle()
    assert live.called("close") == [()] and stuck == [] and not bench.stuck


def test_a_zero_that_fails_while_the_person_cancels_stays_on_the_bench(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate, zero_not_safe=(LOST,))
    bench = bench_set.bench
    stuck = seen(bench.leaveStuck)
    leaving(bench_set, live)
    gate.set()
    zero_job_ended(bench_set)
    bench.cancelLeave()
    settle()
    settle()
    assert stuck == [] and not bench.stuck and not bench.closing and bench.active
    assert [e["problem"]["code"] for e in bench.notSafe] == ["lost-at"]
    assert live.called("close") == []


def test_two_calls_do_one_thing(bench_set: Set, fake_live: FakeFactory) -> None:
    gate = threading.Event()
    live = started(bench_set, fake_live, zero_gate=gate)
    bench = bench_set.bench
    left, closing = seen(bench.left), seen(bench.closingChanged)
    leaving(bench_set, live)
    bench.cancelLeave()
    bench.cancelLeave()
    assert len(closing) == 2 and not bench.closing
    bench.leaveAnyway()  # after a cancel: no way out is on its way, nothing happens
    settle()
    assert not bench.closing and left == [] and bench_set.shell.project == "g"
    assert live.called("zero") == [()] and live.called("close") == []
    leaving(bench_set, live)
    bench.leaveAnyway()
    bench.leaveAnyway()
    bench.cancelLeave()  # too late: the bench is closing
    until(lambda: left, what="the leave")
    settle()
    assert live.called("close") == [()] and len(left) == 1
    assert bench_set.shell.project == ""


def test_cancel_leave_during_the_close_changes_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    close_gate = threading.Event()
    live = started(bench_set, fake_live, close_gate=close_gate)
    bench = bench_set.bench
    left = seen(bench.left)
    bench.leave()
    until(lambda: live.called("close"), what="the close to start")
    bench.cancelLeave()
    assert bench.closing
    close_gate.set()
    until(lambda: left, what="the leave")
    assert bench_set.shell.project == "" and not bench.active


def test_cancel_and_leave_anyway_with_nothing_to_leave_do_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = started(bench_set, fake_live)
    bench = bench_set.bench
    bench.cancelLeave()
    bench.leaveAnyway()
    settle()
    assert bench.active and not bench.closing and bench_set.shell.project == "g"
    assert live.called("zero") == [] and live.called("close") == []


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
    (one,) = convert(lost_view(state), {}, {})["notSafe"]
    assert one == {
        "role": "gate",
        "channel": "smu1 channel a",
        "problem": said(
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
        ),
        "value": "2.000",
        "unit": "V",
        "back": back,
    }


def test_back_is_false_for_a_role_the_view_does_not_know() -> None:
    view = replace(lost_view("connected"), roles=())
    assert convert(view, {}, {})["notSafe"][0]["back"] is False


@pytest.mark.parametrize("reason", ["close-still-running", "close-failed"])
def test_a_close_reason_keeps_an_empty_role_and_says_the_reason(reason: str) -> None:
    view = blank_view(zero=ZeroView("failed", (NotSafe("", "", Problem(reason)),)))
    (one,) = convert(view, {}, {})["notSafe"]
    assert (one["role"], one["channel"], one["problem"]["code"]) == ("", "", reason)
    assert one["back"] is False


def test_a_stuck_bench_tells_when_the_instrument_comes_back(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = started(
        bench_set,
        fake_live,
        instruments=(instrument(state="not reachable"),),
        zero_not_safe=(LOST,),
    )
    bench = bench_set.bench
    stuck = seen(bench.leaveStuck)
    bench.leave()
    until(lambda: stuck, what="stuck")
    assert [e["back"] for e in bench.notSafe] == [False]
    changes = seen(bench.notSafeChanged)
    live.current = replace(live.current, instruments=(instrument(),))
    live.fire()
    until(lambda: bench.notSafe[0]["back"], what="back")
    assert len(changes) == 1 and bench.stuck
    live.fire()
    settle()
    assert len(changes) == 1  # said only once


@pytest.mark.parametrize("reason", ["close-still-running", "close-failed"])
def test_a_close_that_says_a_reason_is_told_once_with_it(
    bench_set: Set, fake_live: FakeFactory, reason: str
) -> None:
    live = started(bench_set, fake_live, not_safe=(NotSafe("", "", Problem(reason)),))
    bench = bench_set.bench
    told = seen_problems(bench.refusedProblem)
    bench.leave()
    until(lambda: told, what="the message")
    settle()
    assert told == [("leave", reason, {})]
    assert bench_set.shell.project == "" and live.called("close") == [()]


@pytest.mark.parametrize("reason", ["close-still-running", "close-failed"])
def test_a_zero_that_leaves_a_close_reason_is_stuck_with_it(
    bench_set: Set, fake_live: FakeFactory, reason: str
) -> None:
    started(bench_set, fake_live, zero_not_safe=(NotSafe("", "", Problem(reason)),))
    bench = bench_set.bench
    stuck = seen(bench.leaveStuck)
    bench.leave()
    until(lambda: stuck, what="stuck")
    (one,) = bench.notSafe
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
    bench_set: Set, fake_live: FakeFactory, slot: str, args: tuple, method: str
) -> None:
    live = started(bench_set, fake_live)
    bench = bench_set.bench
    told, finished = seen_problems(bench.refusedProblem), seen(bench.done)
    live.refuse[method] = Refused(Problem("address-in-use", {"instrument": "smu1"}))
    getattr(bench, slot)(*args)
    assert told == [(slot, "address-in-use", {"instrument": "smu1"})] and finished == []
    assert live.called(method) == [args]


# What the header and the status line need.


def test_the_roles_carry_what_says_a_channel_is_away_from_zero() -> None:
    cases = [(2.0, True, "2.000"), (0.0, False, "0.000"), (-0.5, True, "-0.500")]
    for output, away, value in cases:
        (one,) = convert(blank_view(roles=(role(output=output, walk=None),)), {}, {})[
            "roles"
        ]
        assert one["away"] is away and one["output"] == {"value": value, "unit": "V"}
        assert one["name"] == "gate"
    (one,) = convert(blank_view(roles=(role(output=None, walk=None),)), {}, {})["roles"]
    assert one["away"] is False
    shown = convert(blank_view(instruments=(instrument(),)), {}, {})
    assert set(shown["statusItems"][0]) == {"name", "status", "state", "simulated"}
