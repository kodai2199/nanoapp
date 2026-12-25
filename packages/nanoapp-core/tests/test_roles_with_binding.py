"""A role's kind and label come with whoever binds it (R18): the open instruments need
to have read no experiment."""

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.runner import Pick
from nanoapp_core.runstate import RunState
from nanoapp_sdk.spec import RoleSpec

from core_support import filemeter
from core_support import live as support
from core_support.lend import until
from core_support.runcontrol_rig import Request
from test_live_actions import hold_disconnect

GATE = RoleSpec("gate", "SourceMeter", ("set_voltage",), label="Gate")
HEAT = RoleSpec("gate", "TemperatureController", ())


def bare(make_rig, tmp_path, **kwargs):
    """One meter, connected, and no role bound."""
    rig = make_rig(
        instruments=[support.instrument(tmp_path, "m")],
        roles=support.project(),
        waits=support.Waits("real"),
        **kwargs,
    ).open()
    rig.connected("m")
    return rig


def held(rig, channel):
    found = [r for r in rig.view().roles if r.name == channel]
    return found[0] if found else None


def test_experiment_unknown_at_open_is_bound_and_started(make_rig, tmp_path, control):
    unknown = [p for p in support.all_plugins() if p.name != "scenarios"]
    b = control(bare(make_rig, tmp_path, plugins_=unknown))
    picks = {"gate": Pick("m:a"), "drain": Pick("m:b")}
    request = Request(
        "scenarios:scenarios:sweep", {"stop": 1, "step": 0.5}, roles=picks
    )
    limits = {"max_voltage": "10", "max_step": "0.5", "step_delay": "0"}
    for channel in ("m:a", "m:b"):
        for name, text in limits.items():
            b.rig.live.channels.set_channel_limit("m", channel[-1], name, text)
    assert b.rc.check(request)[1:] == ({}, ())  # no page is open
    b.rc.start(request)
    result = b.rc.wait(support.WAIT)
    assert result.state is RunState.DONE and result.safe
    assert filemeter.voltages(tmp_path / "m")


def test_same_role_name_two_kinds(make_rig, tmp_path):
    rig = bare(make_rig, tmp_path)
    rig.live.channels.bind_scope("one", {"gate": "m:a"}, [GATE])
    rig.live.channels.bind_scope("two", {"gate": "m:b"}, [HEAT])
    assert held(rig, "m:a").kind == "SourceMeter" and held(rig, "m:a").label == "Gate"
    assert held(rig, "m:b").kind == "TemperatureController"
    assert rig.view().problems == ()


def test_kind_change_on_the_same_channel(make_rig, tmp_path):
    rig = bare(make_rig, tmp_path)
    channels = rig.live.channels
    channels.bind_scope("page", {"gate": "m:a"}, [GATE])
    channels.bind_scope("page", {"gate": "m:a"}, [HEAT])
    assert held(rig, "m:a").kind == "TemperatureController"
    trial = rig.live.peek("other#run", {"gate": "m:a"}, [GATE])
    assert [r.kind for r in trial.roles] == ["SourceMeter"]
    assert held(rig, "m:a").kind == "TemperatureController"


def test_a_role_without_a_declaration_is_refused_and_nothing_changes(
    make_rig, tmp_path
):
    channels = bare(make_rig, tmp_path).live.channels
    channels.bind_scope("page", {"gate": "m:a"}, [GATE])
    before = dict(channels.scopes), list(channels.roles)
    with pytest.raises(Refused) as caught:
        channels.bind_scope("page", {"gate": "m:b", "odd": "m:a"}, [GATE])
    assert caught.value.problem.code == "not-found"
    assert (channels.scopes, channels.roles) == before


def test_a_bind_that_raises_half_way_keeps_what_there_was(
    make_rig, tmp_path, monkeypatch
):
    channels = bare(make_rig, tmp_path).live.channels
    channels.bind_scope("page", {"gate": "m:a"}, [GATE])
    before = dict(channels.scopes), list(channels.roles)

    def broken(name):
        raise RuntimeError(name)

    monkeypatch.setattr(channels, "_kind_declared", broken)
    with pytest.raises(RuntimeError):
        channels.bind_scope("page", {"gate": "m:b"}, [GATE])
    assert (channels.scopes, channels.roles) == before


def limited_gate(make_rig, tmp_path, step_delay="0"):
    rig = bare(make_rig, tmp_path)
    rig.live.channels.bind_scope("page", {"gate": "m:a"}, [GATE])
    limits = {"max_voltage": "10", "max_step": "1", "step_delay": step_delay}
    for name, text in limits.items():
        rig.live.channels.set_limit("m:a", name, text)
    until(lambda: held(rig, "m:a").can_set, "the run of the instruments")
    return rig


def test_a_rebind_in_the_middle_of_a_walk_leaves_it_its_kind(make_rig, tmp_path):
    rig = limited_gate(make_rig, tmp_path, step_delay="0.0123")
    channels = rig.live.channels
    rig.waits.hold(rig.waits.steps + 2)
    rig.live.walks.set("m:a", "3")
    rig.waits.wait_for_steps(rig.waits.hold_at)
    channels.bind_scope("page", {"gate": "m:a"}, [HEAT])
    assert held(rig, "m:a").kind == "SourceMeter"
    rig.waits.release()
    rig.wait_until(lambda v: not held(rig, "m:a").walk, what="the walk")
    assert filemeter.last(tmp_path / "m")["a"] == 3.0
    assert held(rig, "m:a").kind == "SourceMeter"


def test_a_rebind_while_the_instrument_is_parting_does_not_bring_it_back(
    make_rig, tmp_path, monkeypatch
):
    rig = limited_gate(make_rig, tmp_path)
    entered, let_go = hold_disconnect(rig, monkeypatch)
    rig.live.connections.disconnect("m")
    assert entered.wait(support.WAIT)
    rig.live.channels.bind_scope("page", {"gate": "m:a"}, [HEAT])
    let_go.set()
    agent = rig.live.walks.agents["m"]
    rig.wait_until(lambda v: not agent.ops and not agent.parting, what="parted")
    assert not agent.want
    assert rig.instrument_view("m").state == "not connected"


def test_channel_away_from_zero_keeps_its_kind(make_rig, tmp_path):
    rig = limited_gate(make_rig, tmp_path)
    channels = rig.live.channels
    rig.live.walks.set("m:a", "1")
    rig.wait_until(
        lambda v: held(rig, "m:a").output == 1.0 and not held(rig, "m:a").walk
    )
    channels.bind_scope("page", {"gate": "m:a"}, [HEAT])
    assert held(rig, "m:a").kind == "SourceMeter"
    channels.unbind_scope("page")
    assert held(rig, "m:a").kind == "SourceMeter"  # held, though nothing binds it
    channels.bind_scope("page", {"gate": "m:a"}, [HEAT])
    rig.live.walks.stop("m:a")  # the zero is the source meter's
    until(lambda: filemeter.last(tmp_path / "m")["a"] == 0.0, "the zero")
    until(
        lambda: held(rig, "m:a").kind == "TemperatureController",
        "the new kind once at rest",
    )
