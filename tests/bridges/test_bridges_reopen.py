"""Reconnect and the simulated switch open the same project again: every output goes to 0 V first,
nothing forces the way past that, and waiting runs stop it before anything closes."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.live.views import NotSafe
from nanoapp_sdk.problem import Problem

from nanoapp.bridges.instruments import life as life_module
from nanoapp.bridges.shell import Reopen
from tests.bridges.test_bridges_instruments_actions import seen_problems
from tests.bridges.test_bridges_instruments_gate import opened
from tests.bridges.test_bridges_leaving import Leave, leave  # noqa: F401
from tests.bridges_support import FakeFactory, Set, enter_project, settle, until
from tools.fakes import instruments as fake

pytest_plugins = ("tests.queue_support",)

LOST = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)

# The two ways after which the same project opens again.
AGAIN: dict[str, tuple[str, Callable[[Set], Any]]] = {
    "reload": ("reload", lambda b: b.instruments.reload()),
    "simulated": (
        "setShowSimulated",
        lambda b: b.settings.setShowSimulated(True),
    ),
}


def zeroed(live: Any, times: int = 1) -> Callable[[], bool]:
    return lambda: len(live.called("zero")) >= times


def untouched(bridges: Set, factory: FakeFactory, live: Any) -> None:
    """The same instruments, still open, and the switch not saved."""
    assert live.called("close") == [] and len(factory.made) == 1
    assert bridges.instruments.active and not bridges.instruments.closing
    assert bridges.context.settings.simulated is False


def no_way_past(way: str, b: Set, factory: FakeFactory, slow: bool) -> None:
    live = opened(b, factory)
    gate = threading.Event()
    if slow:
        live.zero_gate = gate
    else:
        live.zero_not_safe = LOST
    assert b.instruments.canLeaveAnyway
    AGAIN[way][1](b)
    until(zeroed(live), what="the zero")
    if not slow:
        until(lambda: b.instruments.stuck, what="stuck")
    assert not b.instruments.canLeaveAnyway
    b.instruments.leaveAnyway()
    settle()
    assert live.called("close") == [] and len(factory.made) == 1
    assert b.context.settings.simulated is False
    assert b.instruments.stuck is not slow
    # still on the zero: a close would only be seen once its thread had run
    assert b.instruments._life.phase == ("zero" if slow else "")
    gate.set()


@pytest.mark.parametrize("slow", [False, True], ids=["stuck", "slow"])
def test_no_leave_anyway_on_reconnect(
    instruments_set: Set, fake_live: FakeFactory, slow: bool
) -> None:
    no_way_past("reload", instruments_set, fake_live, slow)


@pytest.mark.parametrize("slow", [False, True], ids=["stuck", "slow"])
def test_no_leave_anyway_on_the_simulated_switch(
    instruments_set: Set, fake_live: FakeFactory, slow: bool
) -> None:
    no_way_past("simulated", instruments_set, fake_live, slow)


def test_no_leave_anyway_on_a_switch_that_did_not_ask_the_gate(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    live.zero_not_safe = LOST
    settings = instruments_set.context.settings
    instruments_set.context.settings = replace(settings, simulated=True)
    instruments_set.settings.showSimulatedChanged.emit()
    until(lambda: instruments_.stuck, what="stuck")
    assert not instruments_.canLeaveAnyway
    instruments_.leaveAnyway()
    settle()
    assert live.called("close") == []


def test_leave_anyway_still_there_for_the_project(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    live.zero_not_safe = LOST
    instruments_.reload()
    until(lambda: instruments_.stuck, what="stuck")
    instruments_set.shell.leaveProject()  # another way out takes the reload's place
    until(zeroed(live, 2), what="the second zero")
    until(lambda: instruments_.stuck, what="stuck again")
    assert instruments_.canLeaveAnyway
    instruments_.leaveAnyway()
    until(lambda: instruments_set.shell.project == "", what="the way out")
    assert live.called("close") == [()]


@pytest.mark.parametrize("way", AGAIN)
def test_zero_failed_keeps_instruments_and_record(
    instruments_set: Set, fake_live: FakeFactory, way: str
) -> None:
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    live.zero_not_safe = LOST
    AGAIN[way][1](instruments_set)
    until(lambda: instruments_.stuck, what="stuck")
    untouched(instruments_set, fake_live, live)
    assert [e["role"] for e in instruments_.notSafe] == ["gate"]
    instruments_.leave()  # Try again
    until(zeroed(live, 2), what="the second zero")
    until(lambda: instruments_.stuck, what="stuck again")
    assert not instruments_.canLeaveAnyway
    untouched(instruments_set, fake_live, live)


@pytest.mark.parametrize("way", AGAIN)
def test_lost_instrument_connects_after_a_cancel(
    instruments_set: Set, fake_live: FakeFactory, way: str
) -> None:
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    live.zero_not_safe = LOST
    AGAIN[way][1](instruments_set)
    until(lambda: instruments_.stuck, what="stuck")
    instruments_.cancelLeave()
    assert instruments_.canLeaveAnyway and not instruments_.stuck
    instruments_.connectInstrument("smu1")
    until(lambda: live.called("connect"), what="the connect")
    untouched(instruments_set, fake_live, live)  # the opened copy, nothing read again


@pytest.mark.parametrize("way", AGAIN)
def test_runs_queued_before_the_way_out_is_taken_up_stop_it(
    instruments_set: Set,
    fake_live: FakeFactory,
    monkeypatch: pytest.MonkeyPatch,
    way: str,
) -> None:
    """Behind the run gate's question a run can still get into the queue."""
    live = opened(instruments_set, fake_live)
    shell, instruments_ = instruments_set.shell, instruments_set.instruments
    told = seen_problems(instruments_.refusedProblem)
    gate = shell.gate

    def late(change: Callable[[], None], hold: bool = False) -> bool:
        monkeypatch.setattr(instruments_.hub, "queue_has_work", lambda: True)
        return gate(change, hold)

    shell.gate = late
    AGAIN[way][1](instruments_set)
    settle()
    assert [(a, code) for a, code, _ in told] == [(AGAIN[way][0], "runs-waiting")]
    assert live.called("zero") == []
    untouched(instruments_set, fake_live, live)


@pytest.mark.parametrize("way", AGAIN)
def test_runs_queued_during_the_zero_stop_it(
    instruments_set: Set,
    fake_live: FakeFactory,
    monkeypatch: pytest.MonkeyPatch,
    way: str,
) -> None:
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    told = seen_problems(instruments_.refusedProblem)
    live.zero_gate = gate = threading.Event()
    AGAIN[way][1](instruments_set)
    until(zeroed(live), what="the zero")
    monkeypatch.setattr(instruments_.hub, "queue_has_work", lambda: True)
    gate.set()
    until(lambda: told, what="the refusal")
    settle()
    assert [(a, code) for a, code, _ in told] == [(AGAIN[way][0], "runs-waiting")]
    assert instruments_.canLeaveAnyway and not instruments_.stuck
    untouched(instruments_set, fake_live, live)


def test_a_reload_with_an_output_kept_asks_then_zeroes(
    leave: Leave,  # noqa: F811
) -> None:
    base = leave.qs.rs.base
    base.shell.gate = leave.run.gate
    base.instruments.kept_now = lambda: [{"instrument": "smu1", "channel": "a"}]
    base.instruments.reload()
    assert leave.run.leaving == "asking" and leave.live.called("zero") == []
    base.instruments.kept_now = list
    leave.run.leaveConfirm()
    until(lambda: len(leave.qs.rs.live.made) == 2, what="the instruments reopened")
    assert leave.live.called("zero") and leave.live.called("close") == [()]


@pytest.mark.parametrize("close", ["not-safe", "raises", "late"])
@pytest.mark.parametrize("way", AGAIN)
def test_a_close_that_fails_after_a_clean_zero_reopens_and_names_the_channels(
    instruments_set: Set,
    fake_live: FakeFactory,
    monkeypatch: pytest.MonkeyPatch,
    way: str,
    close: str,
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(
        live,
        "current",
        fake.blank_view(instruments=(fake.instrument(), fake.instrument(name="smu2"))),
    )
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    told = seen_problems(instruments_.refusedProblem)
    if close == "not-safe":
        live.not_safe = (NotSafe("gate", "smu1:a", Problem("lost")),)
    elif close == "raises":
        live.close_error = RuntimeError("the driver died")
    else:
        live.close_gate = gate
        monkeypatch.setattr(life_module, "CLOSE_WAIT", 1.0)
    AGAIN[way][1](instruments_set)
    until(lambda: len(fake_live.made) == 2, what="the instruments reopened")
    until(lambda: told, what="the message")
    every = ["smu1:a", "smu1:b", "smu2:a", "smu2:b"]
    named = ["gate smu1:a"] if close == "not-safe" else every
    assert told == [("leave", "close-unconfirmed", {"channels": named})]
    gate.set()


def test_driver_of_a_lost_instrument_is_in_use(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    hub = instruments_set.instruments.hub
    live.current = fake.blank_view(
        instruments=(fake.instrument(state="not connected"),)
    )
    assert not hub.instruments_uses_plugin("sim-source-meter")
    live.held = {"smu1"}  # a channel lost, away from zero or left on
    assert hub.instruments_uses_plugin("sim-source-meter")
    assert not hub.instruments_uses_plugin("other")

    def broken(plugin: str) -> bool:
        raise RuntimeError("no answer")

    live.uses = broken  # not knowing, it says yes
    assert hub.instruments_uses_plugin("other")


def test_runs_put_back_during_the_question_are_refused_not_dropped(
    leave: Leave,  # noqa: F811
) -> None:
    base = leave.qs.rs.base
    base.shell.gate = leave.run.gate
    base.instruments.kept_now = lambda: [{"instrument": "smu1", "channel": "a"}]
    told = seen_problems(base.instruments.refusedProblem)
    base.instruments.reload()
    assert leave.run.leaving == "asking"
    leave.waiting()  # Undo: an entry is back in the queue
    leave.run.leaveConfirm()
    settle()
    assert [(a, c) for a, c, _ in told] == [("reload", "runs-waiting")]
    assert "queue cleared" not in leave.order and "control stop" not in leave.order
    assert leave.live.called("zero") == [] and leave.run.leaving == ""


def test_a_refused_reopen_makes_a_new_control_for_an_abandoned_one(
    leave: Leave,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instruments_ = leave.qs.rs.base.instruments
    hub = leave.run._hub
    before = hub.control
    hub.abandoned(before)  # a run that would not end was left behind
    monkeypatch.setattr(hub, "queue_has_work", lambda: True)
    assert instruments_.request(Reopen("reload"))
    assert hub.control is not before


def test_stay_after_a_leave_asked_as_the_open_ended_keeps_the_instruments_active(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    """The open's thread is over and its result not yet landed: leaving then stays possible,
    and Stay goes back to instruments that the screen knows are open."""
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "zero_gate", gate)
    enter_project(instruments_set)
    instruments_ = instruments_set.instruments
    task = instruments_._life.task
    deadline = time.monotonic() + 10
    while not task.ended:  # no events: they would land the result
        assert time.monotonic() < deadline
        time.sleep(0.005)
    instruments_set.shell.leaveProject()
    until(lambda: instruments_.closing, what="the zero")
    instruments_.cancelLeave()
    settle()
    gate.set()
    assert instruments_._life.live is not None
    assert instruments_.active and not instruments_.closing


def test_a_late_zero_is_said_in_words_not_as_a_value(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = opened(instruments_set, fake_live)
    gate = threading.Event()
    live.zero_gate = gate
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    instruments_ = instruments_set.instruments
    instruments_set.shell.leaveProject()
    until(lambda: instruments_.stuck, what="the late zero")
    gate.set()
    (entry,) = instruments_.notSafe
    assert entry["problem"]["words"] == {
        "en": "The outputs could not be brought to zero: did not finish in time",
        "it": "Non è stato possibile portare le uscite a zero: non ha finito in tempo",
    }
