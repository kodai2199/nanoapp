"""A kind that only keeps but has a floor (the SINE OUT, 4 mV): what was set on it by hand is
brought there by Zero and by a close, whether or not a page still holds the channel."""

from __future__ import annotations

import pytest

from core_support import live as support
from nanoapp_core.errors import Refused
from nanoapp_core.live.records import _Kept
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import RoleSpec
from test_live_kinds import probe_rig, sent

KEY = "probe:floor"


def amplitudes(tmp_path):
    return [v for c, _, v in sent(tmp_path) if c == "floor"]


def on_a_page(make_rig, tmp_path):
    rig = probe_rig(make_rig, tmp_path, {})
    rig.live.channels.bind_scope(
        "page", {"floored": KEY}, (RoleSpec("floored", "FloorSource"),)
    )
    rig.live.channels.set_channel_limit("probe", "floor", "max_step", "1")
    rig.live.channels.set_channel_limit("probe", "floor", "step_delay", "0")
    return rig


def leave_the_page(rig):
    rig.live.channels.unbind_scope("page")
    rig.live.channels.release_settled()


def set_by_hand(rig, tmp_path, text="0.5"):
    rig.live.walks.set(KEY, text)
    rig.wait_until(
        lambda v: (
            amplitudes(tmp_path)[-1:] == [float(text)]
            and not rig.live.walks.walking(KEY)
        ),
        what="the amplitude",
    )


@pytest.mark.parametrize("how", ["good", "failed set"])
@pytest.mark.parametrize("by", ["zero", "close"])
def test_zero_and_close_bring_a_hand_set_sine_to_its_floor_once_its_page_is_left(
    make_rig, tmp_path, how, by
):
    rig = on_a_page(make_rig, tmp_path)
    set_by_hand(rig, tmp_path)
    if how == "failed set":
        record = tmp_path / "probe" / "sets.jsonl"
        record.chmod(0o400)
        rig.live.walks.set(KEY, "1")
        rig.wait_until(
            lambda v: any(p.code == "set-failed" for p in v.problems), what="failed"
        )
        record.chmod(0o600)
    leave_the_page(rig)
    if by == "zero":
        rig.live.zeroing.zero()
        rig.wait_until(lambda v: v.zero.state != "running", what="zero")
        assert rig.view().zero.not_safe == ()
    else:
        assert rig.close() == ()
    assert amplitudes(tmp_path)[-1] == 0.004


@pytest.mark.parametrize("page", ["open", "left"])
def test_an_instrument_does_not_leave_with_a_hand_set_sine_above_its_floor(
    make_rig, tmp_path, page
):
    rig = on_a_page(make_rig, tmp_path)
    set_by_hand(rig, tmp_path)
    if page == "left":
        leave_the_page(rig)
    for leave in (
        lambda: rig.live.connections.disconnect("probe"),
        lambda: rig.live.connections.remove_instrument("probe"),
        lambda: rig.live.connections.set_address("probe", str(tmp_path / "other")),
    ):
        with pytest.raises(Refused) as refused:
            leave()
        assert refused.value.problem == Problem(
            "output-not-zero", {"role": KEY, "value": 0.5}
        )
    assert rig.live.uses("kindprobe")  # nor is its driver's plugin replaced
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state != "running", what="zero")
    rig.live.connections.disconnect("probe")


def test_a_sine_at_a_level_not_known_can_be_brought_down_by_zero(make_rig, tmp_path):
    rig = on_a_page(make_rig, tmp_path)
    set_by_hand(rig, tmp_path)
    record = tmp_path / "probe" / "sets.jsonl"
    record.chmod(0o400)
    rig.live.walks.set(KEY, "1")
    rig.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="failed"
    )
    record.chmod(0o600)
    leave_the_page(rig)
    view = rig.view()
    assert [n.role for n in view.zero.not_safe] == [KEY]
    assert [r.floored for r in view.roles if r.name == KEY] == [True]  # Zero offered
    with pytest.raises(Refused):
        rig.live.connections.disconnect("probe")
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("probe").state != "connected")
    assert [n.reason.code for n in rig.close()] == ["lost-unknown"]  # as any other


def test_a_sine_the_app_never_set_is_let_go_with_its_page(make_rig, tmp_path):
    rig = on_a_page(make_rig, tmp_path)
    leave_the_page(rig)
    assert KEY not in [r.name for r in rig.view().roles]
    assert rig.close() == ()
    assert amplitudes(tmp_path) == []


def test_a_hand_set_sine_is_said_when_its_instrument_is_lost(make_rig, tmp_path):
    rig = on_a_page(make_rig, tmp_path)
    set_by_hand(rig, tmp_path)
    leave_the_page(rig)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("probe").state != "connected")
    report = rig.close()
    assert [(n.role, n.value) for n in report] == [(KEY, 0.5)]


def test_a_lost_hand_set_sine_is_walked_once_its_instrument_is_back(make_rig, tmp_path):
    rig = on_a_page(make_rig, tmp_path)
    set_by_hand(rig, tmp_path)
    leave_the_page(rig)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("probe").state != "connected")
    rig.live.connections.connect("probe")
    rig.connected("probe")
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state != "running", what="zero")
    assert amplitudes(tmp_path)[-1] == 0.004
    assert rig.view().zero.not_safe == ()


def test_a_sine_a_run_kept_on_does_not_hold_its_instrument(make_rig, tmp_path):
    rig = on_a_page(make_rig, tmp_path)
    channels = rig.live.channels
    with channels._lock:
        channels.keep(_Kept(KEY, "probe", "floor", 0.5, "V", "r1", False))
        channels.set_out(KEY, 0.5)
    rig.live.connections.disconnect("probe")
