"""The live instruments' hand set, walk, stop and zero: steps stay within the limits, the step
delay holds whatever wakes the walk, outputs are never detached away from zero, a zero
never sticks, and a lost instrument is reported until zeroed. Real workers on file
meters and a fake clock; no real sleeping."""

from __future__ import annotations

import pytest
import threading
import time
from nanoapp_core.live.views import NotSafe
from nanoapp_core.problems import sentence
from core_support import live as support
from core_support.live import (
    saved_limits,
    FULL,
    instrument,
    project,
    instruments_on_m1,
    finished,
    volts,
    step_limits,
)
from core_support.lend import connected, refused
from core_support.live import WAIT
from nanoapp_core.instruments import State
from nanoapp_core.live.connections import Connections
from nanoapp_core.live.walk import Walks
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import RemoteError
from nanoapp_core.errors import Refused


def test_from_zero_to_two_volts_in_half_volt_steps_and_nothing_else(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "2")
    finished(rig)
    assert rig.voltages("m1") == [("a", 0.5), ("a", 1.0), ("a", 1.5), ("a", 2.0)], (
        rig.view().problems
    )
    assert rig.waits.steps == 3  # a delay between steps, none before or after
    assert rig.role("gate").readings[0].value == 2.0  # the reading followed


def test_a_voltage_beyond_the_maximum_never_reaches_the_instrument(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    assert refused(rig.live.walks.set, "gate", "10.5") == Problem(
        "beyond-limit", {"value": 10.0}
    )
    assert refused(rig.live.walks.set, "gate", "-11") == Problem(
        "beyond-limit", {"value": 10.0}
    )
    assert refused(rig.live.walks.set, "gate", "abc") == Problem(
        "invalid", {"reason": "not-a-number"}
    )
    assert refused(rig.live.walks.set, "gate", "nan") == Problem(
        "invalid", {"reason": "not-finite"}
    )
    assert refused(rig.live.walks.set, "gate", "") == Problem(
        "invalid", {"reason": "not-a-number"}
    )
    assert rig.voltages("m1") == []
    assert rig.role("gate").walk is None


def test_a_new_target_in_the_middle_replaces_the_old_one(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.walks.set("gate", "2")
    rig.waits.wait_for_steps(2)
    rig.live.walks.set("gate", "-1")
    assert (rig.role("gate").walk.target, rig.role("gate").walk.state) == (
        -1.0,
        "walking",
    )
    rig.waits.release()
    finished(rig)
    assert volts(rig) == [0.5, 1.0, 0.5, 0.0, -0.5, -1.0]


def test_stop_brings_the_channel_back_to_zero_in_steps(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.waits.hold(3)
    rig.live.walks.set("gate", "2")
    rig.waits.wait_for_steps(3)
    rig.live.walks.stop("gate")
    assert (rig.role("gate").walk.target, rig.role("gate").walk.state) == (
        0.0,
        "stopping",
    )
    rig.waits.release()
    finished(rig)
    assert volts(rig) == [0.5, 1.0, 1.5, 1.0, 0.5, 0.0]


def test_without_limits_it_is_refused_and_acceptance_allows_one_jump(
    make_rig, tmp_path
):
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=project(gate="m1:a"), warning_seconds=10.0
    )
    role = rig.role("gate")
    assert not role.can_set and role.cannot_set_why == "no-limits"
    assert refused(rig.live.walks.set, "gate", "2") == Problem(
        "no-limits", {"role": "m1:a"}
    )
    assert rig.voltages("m1") == []
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    assert rig.role("gate").can_set
    rig.live.walks.set("gate", "2")
    finished(rig)
    assert rig.voltages("m1") == [("a", 2.0)]  # one jump
    assert rig.waits.steps == 0


def test_an_accepted_role_with_only_a_maximum_still_cannot_go_beyond_it(
    make_rig, tmp_path
):
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=project(gate=("m1:a", {"max_voltage": 1.0}))
    )
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    assert refused(rig.live.walks.set, "gate", "2") == Problem(
        "beyond-limit", {"value": 1.0}
    )
    assert rig.voltages("m1") == []


def test_a_channel_no_experiment_binds_is_set_by_its_own_name_under_its_limits(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.bind("gate", None)  # the limits stay on the instrument's channel
    assert "m1:a" not in [r.channel for r in rig.view().roles]
    assert refused(rig.live.walks.set, "m1:a", "10.5") == Problem(
        "beyond-limit", {"value": 10.0}
    )
    assert refused(rig.live.walks.set, "m1:zz", "1").code == "no-setting"
    assert [r.channel for r in rig.view().roles] == ["m1:b"]  # a refusal holds nothing
    rig.live.walks.set("m1:a", "2")
    finished(rig, "m1:a")
    assert volts(rig) == [0.5, 1.0, 1.5, 2.0]
    assert rig.role("m1:a").output == 2.0  # held while away from zero
    rig.live.walks.stop("m1:a")
    finished(rig, "m1:a")
    assert volts(rig)[-1] == 0.0
    rig.wait_until(
        lambda v: all(r.channel != "m1:a" for r in v.roles), what="the channel let go"
    )


def test_set_says_why_it_cannot(make_rig, tmp_path):
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=project(gate=("m1:a", FULL), inst="m1")
    )
    # a role bound to nothing is not on the instruments at all
    assert refused(rig.live.walks.set, "drain", "1").code == "not-found"
    assert refused(rig.live.walks.set, "inst", "1").code == "no-setting"
    assert refused(rig.live.walks.set, "nothing", "1").code == "not-found"
    assert rig.role("inst").setting is None
    rig.live.connections.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    assert refused(rig.live.walks.set, "gate", "1") == Problem(
        "not-connected", {"instrument": "m1"}
    )
    assert rig.role("gate").cannot_set_why == "not-connected"


def test_set_and_stop_are_refused_while_zeroing(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    done = rig.waits.steps
    rig.waits.hold(done + 1)
    rig.live.zeroing.zero()
    assert rig.view().zero.state == "running"
    rig.waits.wait_for_steps(done + 1)
    assert refused(rig.live.walks.set, "gate", "1") == Problem("busy", {"name": "m1:a"})
    assert refused(rig.live.walks.stop, "gate") == Problem("busy", {"name": "m1:a"})
    role = rig.role("gate")
    assert not role.can_set and role.cannot_set_why == "busy"
    view = rig.view()
    assert Problem("zeroing") in view.waiting and not view.ready
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero to end")
    assert volts(rig)[-1] == 0.0 and rig.view().zero.not_safe == ()
    rig.live.walks.set("gate", "0.5")  # allowed again
    finished(rig)


def test_zero_with_everything_at_zero_and_with_nothing_connected_is_quiet(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL)),
    ).open()
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle" and v.zero.not_safe == ())
    rig.connected("m1")
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle")
    assert rig.view().zero.not_safe == ()


def test_a_channel_that_cannot_be_made_safe_is_reported_and_the_others_still_go_zero(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    rig.live.walks.set("gate", "1")
    rig.live.walks.set("drain", "1")
    finished(rig)
    finished(rig, "drain")
    support.filemeter.set_flags(tmp_path / "m2", fail=["set_voltage"])
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state == "failed", what="the zero to fail")
    assert [(n.role, n.channel) for n in view.zero.not_safe] == [("m2:a", "m2:a")]
    assert "told to fail" in sentence(view.zero.not_safe[0].reason)
    assert volts(rig)[-1] == 0.0  # the other one went to zero
    assert support.filemeter.last(tmp_path / "m2")["a"] == 1.0
    support.filemeter.set_flags(tmp_path / "m2")
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state == "idle", what="the second zero")
    assert view.zero.not_safe == ()
    assert support.filemeter.last(tmp_path / "m2")["a"] == 0.0


def test_a_lost_instrument_with_an_output_away_from_zero_is_reported_until_zeroed(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    (pid,) = rig.live.pids()
    support.kill(pid)
    view = rig.wait_until(
        lambda v: v.zero.not_safe != (), what="the lost channel to be reported"
    )
    assert view.zero.not_safe == (NotSafe("m1:a", "m1:a", Problem("lost"), 1.0),)
    assert view.zero.state == "failed" and not view.ready
    assert Problem("not-safe", {"role": "m1:a"}) in [r for r in view.waiting]
    assert rig.role("gate").output == 1.0
    rig.live.zeroing.zero()  # nothing can be done while it is lost: still reported, nothing stuck
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert view.zero.not_safe[0].role == "m1:a"
    rig.live.connections.connect("m1")
    rig.connected("m1")
    assert rig.view().zero.not_safe[0].reason == Problem(
        "lost"
    )  # connected is not enough
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    assert view.zero.not_safe == () and view.ready
    assert rig.role("gate").output == 0.0
    assert volts(rig)[-1] == 0.0


def unknown(role):
    reason = Problem("lost-unknown", {"instrument": "m1", "role": role})
    return NotSafe(role, role, reason, None)


@pytest.mark.parametrize("how", ["zero", "close"])
def test_a_gone_instrument_that_answered_is_named_with_its_level_unknown(
    make_rig, tmp_path, how
):
    rig = instruments_on_m1(make_rig, tmp_path)  # nothing set: what is on is not known
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not responding")
    if how == "close":
        found = rig.close()
    else:
        rig.live.zeroing.zero()
        view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero")
        assert view.zero.state == "failed"
        found = view.zero.not_safe
    assert sorted(found, key=lambda n: n.role) == [unknown("m1:a"), unknown("m1:b")]


def test_a_gone_instrument_does_not_name_a_channel_known_at_zero(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    for level in ("1", "0"):
        rig.live.walks.set("gate", level)
        finished(rig)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not responding")
    assert rig.close() == (unknown("m1:b"),)


def gone(rig):
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not responding")


def zeroed(rig):
    """The channels a Zero names."""
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero")
    return sorted(entry.role for entry in view.zero.not_safe)


def test_a_gone_instrument_is_named_until_it_answers(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    gone(rig)
    rig.live.connections.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    assert zeroed(rig) == ["m1:a", "m1:b"]
    rig.live.connections.connect("m1")
    rig.connected("m1")
    rig.live.connections.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    assert zeroed(rig) == []


def test_an_instrument_is_gone_before_its_status_is_told(
    make_rig, tmp_path, monkeypatch
):
    real, held = Connections.on_status, []

    def late(self, status):
        silent = status.state in (State.NOT_RESPONDING, State.NOT_REACHABLE)
        held.append(status) if silent else real(self, status)

    monkeypatch.setattr(Connections, "on_status", late)
    rig = instruments_on_m1(make_rig, tmp_path)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: held, what="the status")
    assert zeroed(rig) == ["m1:a", "m1:b"]


def test_a_new_address_that_never_answered_is_not_named(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    (tmp_path / "m2").mkdir()
    support.filemeter.set_flags(tmp_path / "m2", fail_connect_from=1)
    rig.live.connections.set_address("m1", str(tmp_path / "m2"))
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state in ("not reachable", "not responding")
    )
    assert zeroed(rig) == []


def test_an_instrument_that_never_answered_is_not_named(make_rig, tmp_path):
    (tmp_path / "m1").mkdir()
    support.filemeter.set_flags(tmp_path / "m1", fail_connect_from=1)
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
    ).open()
    rig.wait_until(
        lambda v: (
            rig.instrument_view("m1").state not in ("connecting", "preparing")
            and rig.instrument_view("m1").state != "not connected"
        )
    )
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero")
    assert view.zero.not_safe == ()
    assert rig.close() == ()


SLOW = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 1.0}


def at_zero(rig, role="gate"):
    return rig.wait_until(
        lambda v: rig.role(role).walk is None and rig.role(role).output == 0.0,
        what=f"{role} at zero",
    )


def spacings(calls, role):
    times = set_times(calls, role)
    return [b - a for a, b in zip(times, times[1:])]


# the time between two steps (decision A)


def test_a_flood_of_set_stop_and_wakes_never_shortens_the_step_delay(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(
        make_rig,
        tmp_path,
        roles=project(gate=("m1:a", SLOW), drain=("m1:b", FULL)),
    )
    calls = spy(rig, monkeypatch)
    for i in range(120):
        rig.live.walks.set("gate", "5" if i % 3 else "-5")
        if i % 7 == 0:
            rig.live.walks.stop("gate")
        try:
            rig.live.channels.set_limit("drain", "max_voltage", str(5 + i % 5))
        except Refused:
            pass  # drain is walking: refused, as it should be
        rig.live.walks.set("drain", "1")
        time.sleep(0.002)
    # How far the flood's own walks got depends on when the worker thread runs (on a slow system
    # each is replaced before its first step): a last walk of 10 or more steps, from wherever the
    # output stands, makes sure enough steps were sent for the delay between them to mean something.
    rig.live.walks.set("gate", "5")
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the walk to end")
    assert len(set_times(calls, "m1:a")) > 5
    assert all(gap >= 1.0 - 1e-9 for gap in spacings(calls, "m1:a")), spacings(
        calls, "gate"
    )
    assert all(gap >= 0.0123 - 1e-9 for gap in spacings(calls, "m1:b"))


def test_the_delay_holds_for_stop_zero_and_close_walks_too(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(make_rig, tmp_path, roles=project(gate=("m1:a", SLOW)))
    calls = spy(rig, monkeypatch)
    rig.live.walks.set("gate", "2")
    finished(rig)
    rig.live.walks.stop("gate")
    rig.live.walks.set("gate", "1")
    rig.live.walks.stop("gate")
    finished(rig)
    rig.live.walks.set("gate", "2")
    finished(rig)
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle")
    rig.live.walks.set("gate", "1.5")
    finished(rig)
    assert rig.close() == ()
    gaps = spacings(calls, "m1:a")
    assert len(gaps) >= 12 and all(gap >= 1.0 - 1e-9 for gap in gaps), gaps
    assert volts(rig)[-1] == 0.0


# limits and channels under a walk (decision B)


def test_limits_channels_and_the_rule_are_refused_while_a_role_walks(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.walks.set("gate", "5")
    rig.waits.wait_for_steps(2)
    assert refused(rig.live.channels.set_limit, "gate", "max_step", None) == Problem(
        "busy", {"name": "m1:a"}
    )
    assert refused(rig.live.channels.set_limit, "gate", "max_voltage", "1") == Problem(
        "busy", {"name": "m1:a"}
    )
    assert refused(rig.live.channels.warn, "gate") == Problem("busy", {"name": "m1:a"})
    assert refused(rig.live.channels.accept, "gate") == Problem(
        "busy", {"name": "m1:a"}
    )
    assert refused(rig.live.channels.cancel_warning, "gate") == Problem(
        "busy", {"name": "m1:a"}
    )
    whole = rig.live.channels.set_channel_limit  # no channel has its own max_edge
    assert refused(whole, "m1", None, "max_edge", "1") == Problem(
        "busy", {"name": "m1:a"}
    )
    rig.live.channels.set_limit("drain", "max_voltage", "4")  # another role: allowed
    rig.waits.release()
    finished(rig)
    assert volts(rig) == [0.5 * i for i in range(1, 11)]  # every step 0.5, none missed
    assert rig.role("gate").limits[1].value == 0.5


def test_the_instruments_maximum_under_a_live_output_is_refused(make_rig, tmp_path):
    limits = {k: v for k, v in FULL.items() if k != "max_voltage"}
    roles = project(gate=("m1:a", limits), drain=("m1:b", limits))
    rig = instruments_on_m1(make_rig, tmp_path, roles=roles)
    lower = rig.live.channels.set_channel_limit
    connected(rig, "m1")  # a loan waits for the connect to end
    loan = rig.live.loans.lend(["gate"])
    assert refused(lower, "m1", None, "max_voltage", "9").code == "in-run"
    loan.give_back(None)
    rig.live.walks.set("gate", "6")
    finished(rig)
    assert refused(lower, "m1", None, "max_voltage", "5") == Problem(
        "below-output", {"value": 6.0, "channel": "a"}
    )
    assert "max_voltage" not in saved_limits(rig, "gate")
    lower("m1", None, "max_voltage", "6")  # equal is fine


def test_a_maximum_under_the_present_voltage_and_a_clear_are_refused(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "6")
    finished(rig)
    assert refused(rig.live.channels.set_limit, "gate", "max_voltage", "5") == Problem(
        "below-output", {"value": 6.0}
    )
    assert refused(rig.live.channels.set_limit, "gate", "max_voltage", "5,9").code == (
        "below-output"
    )
    assert refused(rig.live.channels.set_limit, "gate", "max_step", None) == Problem(
        "output-not-zero", {"role": "m1:a", "value": 6.0}
    )
    assert refused(rig.live.channels.set_limit, "gate", "step_delay", "") == Problem(
        "output-not-zero", {"role": "m1:a", "value": 6.0}
    )
    saved = saved_limits(rig, "gate")
    assert saved == FULL
    rig.live.channels.set_limit("gate", "max_voltage", "6")  # equal is fine
    rig.live.channels.set_limit("gate", "max_voltage", "8")
    rig.live.channels.set_limit("gate", "max_step", "0.25")  # changed, not cleared
    rig.live.walks.stop("gate")
    at_zero(rig)
    rig.live.channels.set_limit("gate", "max_voltage", "1")
    rig.live.channels.set_limit("gate", "max_step", None)  # at zero: allowed


# nothing detaches a channel that is not at zero (decision C)


def test_nothing_detaches_an_output_that_is_not_at_zero(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    rig.live.walks.set("gate", "2")
    finished(rig)
    assert rig.role("gate").output == 2.0 and rig.role("drain").output is None
    before = rig.instruments_path.read_bytes()
    pids = sorted(rig.live.pids())
    want = Problem("output-not-zero", {"role": "m1:a", "value": 2.0})
    assert refused(rig.live.connections.disconnect, "m1") == want
    assert refused(rig.live.connections.disconnect) == want
    assert refused(rig.live.connections.remove_instrument, "m1") == want
    assert (
        refused(rig.live.connections.set_address, "m1", str(tmp_path / "elsewhere"))
        == want
    )
    assert refused(rig.live.channels.set_limit, "gate", "step_delay", None) == want
    assert refused(rig.live.loans.pause_live) == want
    assert rig.instruments_path.read_bytes() == before
    assert sorted(rig.live.pids()) == pids and rig.role("gate").output == 2.0
    assert support.filemeter.last(tmp_path / "m1")["a"] == 2.0
    rig.live.connections.disconnect("m2")  # the other one is not touched by the rule
    rig.wait_until(lambda v: rig.instrument_view("m2").state == "not connected")
    rig.live.connections.rename_instrument(
        "m1", "smu1"
    )  # a rename keeps the connection
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle" and rig.role("gate").output == 0.0)
    rig.live.connections.disconnect("smu1")
    rig.wait_until(lambda v: rig.instrument_view("smu1").state == "not connected")
    assert support.filemeter.last(tmp_path / "m1")["a"] == 0.0


def test_an_acceptance_does_not_survive_a_remove_and_an_add_of_the_name(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    assert rig.role("gate").accepted
    rig.live.connections.remove_instrument("m1")
    rig.live.connections.add_instrument(
        "m1", "file-source-meter", str(tmp_path / "other")
    )
    assert rig.role("gate").channel == "m1:a" and not rig.role("gate").accepted
    rig.now = 20.0
    rig.live.channels.warn("gate")
    rig.now = 30.0
    rig.live.channels.accept("gate")
    rig.live.connections.set_address("m1", str(tmp_path / "again"))
    assert not rig.role("gate").accepted


def test_warn_after_accept_changes_nothing(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    rig.live.channels.warn("gate")
    assert rig.role("gate").accepted and rig.role("gate").warning_remaining is None


# stop is "this channel to zero" (decision E)


def test_stop_without_a_walk_brings_a_channel_away_from_zero_back(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "2")
    finished(rig)
    rig.live.walks.stop("gate")
    at_zero(rig)
    assert volts(rig) == [0.5, 1.0, 1.5, 2.0, 1.5, 1.0, 0.5, 0.0]
    assert support.filemeter.last(tmp_path / "m1")["b"] == 0.0
    rig.live.walks.stop("gate")  # at zero: nothing
    rig.live.walks.stop("drain")  # never set: nothing
    time.sleep(0.1)
    assert len(volts(rig)) == 8 and volts(rig, channel="b") == []


# a zero never stays "running" (decision D)


def test_a_zero_ends_when_the_instrument_is_lost_in_the_middle(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path, roles=project(gate=("m1:a", FULL)))
    rig.live.walks.set("gate", "3")
    finished(rig)
    rig.waits.hold(rig.waits.steps + 2)
    rig.live.zeroing.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 2)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not responding")
    rig.waits.release()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert view.zero.state == "failed"
    assert view.zero.not_safe[0].role == "m1:a" and view.zero.not_safe[0].value > 0
    assert refused(rig.live.walks.set, "gate", "1").code == "not-connected"


def test_zero_and_actions_are_refused_while_zeroing_and_set_cannot_slip_in(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "2")
    finished(rig)
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zeroing.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    assert refused(rig.live.walks.set, "gate", "5") == Problem("busy", {"name": "m1:a"})
    assert refused(rig.live.channels.set_limit, "gate", "max_step", "1") == Problem(
        "zeroing"
    )
    assert refused(rig.live.channels.warn, "gate").code in ("zeroing", "limits-set")
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle")
    assert volts(rig)[-1] == 0.0 and max(volts(rig)) == 2.0


# a thread that meets an unexpected error (decision G)


def test_an_unexpected_error_in_an_instrument_thread_is_shown_and_can_be_tried_again(
    make_rig, tmp_path, monkeypatch, capfd
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
    )
    real = Walks._rebind
    calls = []

    def boom(self, *args):
        calls.append(1)
        if len(calls) == 1:
            raise TypeError("boom")
        return real(self, *args)

    monkeypatch.setattr(Walks, "_rebind", boom)
    rig.open()
    view = rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "not responding",
        what="the instrument to be marked",
    )
    assert "boom" in sentence(rig.instrument_view("m1").reason)
    assert (
        Problem(
            "thread-failed",
            {
                "instrument": "m1",
                "detail": Problem(
                    "unexpected", {"type": "TypeError", "detail": "boom"}
                ),
            },
        )
        in view.problems
    )
    assert not view.ready and view.next == "connect"
    assert "TypeError: boom" in capfd.readouterr().err  # logged
    (agent,) = rig.live.walks.agents.values()
    assert agent.thread.alive
    rig.live.zeroing.zero()  # does not hang on the broken instrument
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert [n.reason.code for n in view.zero.not_safe] == ["lost-unknown"]
    rig.live.connections.connect("m1")
    rig.connected("m1")
    rig.live.zeroing.zero()  # it was gone with its level not known: named until a zero
    view = rig.wait_until(lambda v: v.ready, what="the second try")
    assert view.problems == () and rig.instrument_view("m1").state == "connected"


# readings (findings 14 and 15)


def test_the_other_channels_keep_reading_while_one_walks(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.wait_until(lambda v: rig.role("drain").readings[0].value is not None)
    rig.waits.hold(2)
    rig.live.walks.set("gate", "5")
    rig.waits.wait_for_steps(2)
    with open(tmp_path / "m1" / "voltages.jsonl", "a", encoding="utf-8") as file:
        file.write('{"channel": "b", "volts": 3.0}\n')
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("drain").readings[0].value == 3.0)
    finished(rig)


# close (decision G)


def spy(rig, monkeypatch, raises=None):
    """Every request the instruments make: (fake clock, method, arguments). `raises(method,
    arguments)` gives the text of an error to raise instead of making the request."""
    calls = []
    instruments = rig.live.instruments
    real = instruments.request

    def request(name, method, /, **kwargs):
        calls.append((rig.now, method, kwargs))
        text = raises(method, kwargs) if raises is not None else None
        if text:
            raise RuntimeError(text)
        return real(name, method, **kwargs)

    monkeypatch.setattr(instruments, "request", request)
    return calls


def sets(calls, role):
    """The voltages the instruments' walks sent to this role, in order."""
    return [
        k["args"][0]
        for _, m, k in calls
        if m == "call" and k.get("method") == "set_voltage" and k["name"] == role
    ]


def set_times(calls, role=None):
    return [
        t
        for t, m, k in calls
        if m == "call"
        and k.get("method") == "set_voltage"
        and role in (None, k["name"])
    ]


# the limits on a hand set


# walks


def test_a_walk_goes_on_from_the_last_voltage_it_set_and_does_not_measure_again(
    make_rig, tmp_path
):
    rig = instruments_on_m1(make_rig, tmp_path, project(gate=("m1:a", step_limits())))
    rig.live.walks.set("gate", "1")
    finished(rig)
    # the only way to tell a walk asked the instrument: now the instrument cannot answer
    support.filemeter.set_flags(tmp_path / "m1", fail=["measure_voltage"])
    rig.live.walks.set("gate", "2")
    finished(rig)
    support.filemeter.set_flags(tmp_path / "m1")
    assert volts(rig) == [0.5, 1.0, 1.5, 2.0], rig.view().problems


def test_the_final_safe_of_a_zero_waits_for_the_step_delay(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", step_limits(delay=4.0)))
    )
    rig.live.walks.set("gate", "1")
    finished(rig)
    calls = spy(rig, monkeypatch)
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    (safe_at,) = [t for t, m, _ in calls if m == "safe"]
    assert sets(calls, "m1:a") == [0.5, 0.0]
    # the safe may send a set of its own: not before the delay of the last step has passed
    assert safe_at - max(set_times(calls)) >= 4.0 - 1e-9


# what a user typed is never saved


# nothing is taken from a channel that walks


def test_disconnect_remove_and_a_new_address_are_refused_busy_during_a_walk(
    make_rig, tmp_path
):
    rig = instruments_on_m1(
        make_rig,
        tmp_path,
        project(gate=("m1:a", step_limits(delay=4.0)), drain=("m1:b", FULL)),
    )
    rig.live.walks.set("gate", "0.5")
    finished(rig)
    rig.live.walks.set(
        "gate", "0"
    )  # the output is back at zero; its delay is still due
    finished(rig)
    assert rig.role("gate").output == 0.0
    done = rig.waits.steps
    rig.waits.hold(done + 1)
    try:
        rig.live.walks.set("gate", "1")  # waits out the delay before its first step
        rig.waits.wait_for_steps(done + 1)
        assert rig.role("gate").walk is not None and rig.role("gate").output == 0.0
        assert refused(rig.live.connections.disconnect, "m1") == Problem(
            "busy", {"name": "m1:a"}
        )
        assert refused(rig.live.connections.remove_instrument, "m1") == Problem(
            "busy", {"name": "m1:a"}
        )
        assert refused(
            rig.live.connections.set_address, "m1", str(tmp_path / "elsewhere")
        ) == Problem("busy", {"name": "m1:a"})
        assert rig.instrument_view("m1").state == "connected"
    finally:
        rig.waits.release()
    finished(rig)


# a zero


def test_a_zero_walks_every_bound_channel_of_one_instrument(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.walks.set("gate", "1")
    rig.live.walks.set("drain", "2")
    finished(rig)
    finished(rig, "drain")
    calls = spy(rig, monkeypatch)
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    # the instruments itself walks each channel, in steps; not only the driver's safe state
    assert sets(calls, "m1:a") == [0.5, 0.0]
    assert sets(calls, "m1:b") == [1.5, 1.0, 0.5, 0.0]
    assert rig.role("gate").output == 0.0 and rig.role("drain").output == 0.0


def failing_zero(make_rig, tmp_path, monkeypatch):
    """Gate and drain at 1 V; in the zero, the step of gate from 0.5 to 0 V raises."""
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.walks.set("gate", "1")
    rig.live.walks.set("drain", "1")
    finished(rig)
    finished(rig, "drain")

    def raises(method, arguments):
        if (
            method == "call"
            and arguments.get("method") == "set_voltage"
            and arguments["name"] == "m1:a"
            and arguments["args"][0] == 0.0
        ):
            return "step boom"

    spy(rig, monkeypatch, raises)
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    return rig


def test_a_walk_step_that_fails_in_a_zero_is_reported_not_safe(
    make_rig, tmp_path, monkeypatch
):
    rig = failing_zero(make_rig, tmp_path, monkeypatch)
    view = rig.view()
    assert view.zero.state == "failed" and not view.ready
    assert [(n.role, n.channel, n.reason) for n in view.zero.not_safe] == [
        (
            "m1:a",
            "m1:a",
            Problem("unexpected", {"type": "RuntimeError", "detail": "step boom"}),
        )
    ]
    assert Problem("not-safe", {"role": "m1:a"}) in [r for r in view.waiting]
    (entry,) = view.zero.not_safe
    assert entry.value is None  # a failed step may have been applied
    assert rig.role("gate").output is None and rig.role("drain").output == 0.0
    # the bus answers again: the close's zero sends 0 to the lost channel
    instruments = rig.live.instruments
    answering = type(instruments).request.__get__(instruments)
    monkeypatch.setattr(instruments, "request", answering)
    assert rig.close() == ()


def test_a_safe_request_that_raises_marks_every_bound_role_not_safe(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.walks.set("gate", "1")
    finished(rig)
    spy(rig, monkeypatch, lambda m, k: "safe boom" if m == "safe" else None)
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    boom = Problem("unexpected", {"type": "RuntimeError", "detail": "safe boom"})
    assert view.zero.state == "failed" and not view.ready
    assert sorted((n.role, n.reason) for n in view.zero.not_safe) == [
        ("m1:a", boom),
        ("m1:b", boom),
    ]
    assert sorted(n.role for n in rig.close()) == ["m1:a", "m1:b"]


def test_a_zero_where_no_run_could_be_begun_is_a_failure_not_a_success(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.connections.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    spy(rig, monkeypatch, lambda m, k: "begin boom" if m == "run.begin" else None)
    rig.live.connections.connect("m1")
    rig.connected("m1")
    rig.wait_until(lambda v: v.problems != (), what="the run refused")
    rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    reason = Problem("no-run-begun")
    assert view.zero.state == "failed" and not view.ready
    assert sorted((n.role, n.reason) for n in view.zero.not_safe) == [
        ("m1:a", reason),
        ("m1:b", reason),
    ]
    assert sorted(n.role for n in rig.close()) == ["m1:a", "m1:b"]


def test_a_zero_of_an_instrument_lost_behind_a_busy_connection_ends_at_once(
    make_rig, tmp_path
):
    """The instrument's thread had seen it connected and was about to begin the run
    when it was lost, and a connection operation still holds the instrument: the
    thread's call must fail at once (not queue behind the operation), so the zero
    that waits for the thread ends and close does not wait its whole timeout."""
    at_seam, go, busy, free = (threading.Event() for _ in range(4))

    def seam(kind, name):
        if kind == "before":
            at_seam.set()
            assert go.wait(WAIT)

    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL), drain=("m1:b", FULL)),
    )
    rig.live.walks.seam = seam
    rig.open()
    holder = None
    try:
        assert at_seam.wait(WAIT)
        rig.connected("m1")
        rig.live.connections.disconnect("m1")
        rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
        slot = rig.live.connections.instruments._slot("m1")

        def hold():
            with slot.op:  # a connect that is slow to finish
                busy.set()
                free.wait(WAIT)

        holder = threading.Thread(target=hold, daemon=True)
        holder.start()
        assert busy.wait(WAIT)
        go.set()
        rig.live.zeroing.zero()
        view = rig.wait_until(
            lambda v: v.zero.state != "running", timeout=5.0, what="the zero to end"
        )
        assert view.zero.state == "idle"
        free.set()  # the workers of the instrument can end now
        assert rig.close(timeout=5.0) == ()
    finally:
        go.set()
        free.set()
        if holder is not None:
            holder.join(WAIT)


@pytest.mark.parametrize("busy", [False, True])
def test_a_stop_dropped_by_a_refused_re_bind_is_said(
    make_rig, tmp_path, monkeypatch, busy
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.walks.set("gate", "3")
    finished(rig)
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.walks.stop("gate")
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    instruments, begins = rig.live.instruments, []
    real = instruments.request

    def request(name, method, /, **kwargs):
        if method == "run.begin":
            begins.append(1)
            if busy and len(begins) == 1:
                raise RemoteError("Busy", "one moment")  # tried again, and taken
            if not busy:
                raise RuntimeError("begin boom")
        return real(name, method, **kwargs)

    monkeypatch.setattr(instruments, "request", request)
    rig.live.channels.set_limit("drain", "max_voltage", "4")  # a new run is needed
    rig.waits.release()
    rig.wait_until(
        lambda v: (
            rig.role("gate").walk is None
            and any(p.facts.get("role") == "m1:a" for p in v.problems)
        ),
        what="the dropped Stop to be said",
    )
    (said,) = [p for p in rig.view().problems if p.facts.get("role") == "m1:a"]
    assert said.facts["detail"].code == "no-run-begun"
    assert rig.role("gate").output > 0.0
