"""Ready, what is next, what is waited for, and the 10-second rule."""

import dataclasses
import threading

import pytest
from nanoapp_core import environments

from core_support import live as support
from core_support.live import FULL, instrument, project
from core_support.lend import refused
from nanoapp_core.errors import Refused
from nanoapp_sdk.problem import Problem


BOTH = {"gate": ("m1:a", FULL), "drain": ("m1:b", FULL)}


BROKEN = Problem("manifest", {"detail": "broken manifest"})


def codes(view):
    return [r for r in view.waiting]


def test_no_instrument(make_rig):
    view = make_rig().open().view()
    assert view.next == "add-instrument" and not view.ready
    assert codes(view) == [Problem("no-instrument"), Problem("no-channel")]
    assert any(d.driver == "file-source-meter" for d in view.drivers)


def test_instruments_but_no_channel_chosen(make_rig, tmp_path):
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project()).open()
    view = rig.view()
    assert view.next == "choose-channels" and not view.ready
    assert codes(view) == [Problem("no-channel")]


def test_connecting_then_ready(make_rig, tmp_path, monkeypatch):
    real = environments.ensure
    gate = threading.Event()
    seen = threading.Event()

    def slow(*args, **kwargs):
        seen.set()
        assert gate.wait(support.WAIT)
        return real(*args, **kwargs)

    monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: False)
    monkeypatch.setattr(environments, "ensure", slow)
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(**BOTH)
    ).open()
    view = rig.wait_until(lambda v: v.instruments[0].state == "preparing")
    assert seen.wait(support.WAIT)
    assert view.next == "" and not view.ready
    assert Problem("connecting", {"instrument": "m1"}) in codes(view)
    gate.set()
    view = rig.connected("m1")
    assert view.ready and view.next == "" and view.waiting == ()


def test_an_instrument_that_cannot_be_reached_asks_for_connect(make_rig, tmp_path):
    (tmp_path / "m1").mkdir()
    support.filemeter.set_flags(tmp_path / "m1", fail_connect_from=1)
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(**BOTH)
    ).open()
    view = rig.wait_until(lambda v: v.instruments[0].state == "not reachable")
    assert view.next == "connect" and not view.ready
    assert codes(view) == [Problem("not-connected", {"instrument": "m1"})]


def test_a_worker_that_dies_is_not_responding_and_connect_brings_it_back(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(**BOTH)
    ).open()
    assert rig.connected("m1").ready
    (pid,) = rig.live.pids()
    support.kill(pid)
    view = rig.wait_until(lambda v: v.instruments[0].state == "not responding")
    assert view.next == "connect" and not view.ready
    assert view.instruments[0].reason
    rig.live.connections.connect("m1")
    rig.wait_until(lambda v: v.ready, what="the instruments to be ready again")


def test_no_limits_waits_and_names_the_role(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a", drain=("m1:b", FULL)),
    ).open()
    view = rig.connected("m1")
    assert not view.ready and view.next == ""
    assert codes(view) == [Problem("no-limits", {"role": "m1:a"})]
    rig.live.channels.set_limit("gate", "max_voltage", "5")
    assert codes(rig.view()) == [Problem("limits-incomplete", {"role": "m1:a"})]
    rig.live.channels.set_limit("gate", "max_step", "1")
    rig.live.channels.set_limit("gate", "step_delay", "0")
    assert rig.view().ready and rig.view().waiting == ()


def test_an_instrument_this_pc_lacks_leaves_nothing_bound(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(gate="smu9:a")
    ).open()
    view = rig.view()
    assert view.next == "choose-channels" and not view.ready
    assert codes(view) == [
        Problem("no-channel"),
        Problem("missing", {"role": "smu9:a", "instrument": "smu9"}),
    ]
    assert view.waiting[1].facts["instrument"] == "smu9"


def test_a_plugin_with_a_problem_shows_on_its_instrument_and_blocks_nothing_else(
    make_rig, tmp_path
):
    plugins = [
        dataclasses.replace(p, problem=BROKEN, entries=())
        if p.name == "file-source-meter"
        else p
        for p in support.all_plugins()
    ]
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(**BOTH),
        plugins_=plugins,
    ).open()
    view = rig.wait_until(lambda v: v.instruments[0].state == "not reachable")
    problem = view.instruments[0].problem
    assert (
        problem.code == "plugin-unusable" and problem.facts["cause"] == BROKEN.to_json()
    )
    assert view.instruments[0].driver_name == "file-source-meter"
    assert view.next == "connect"


# the 10-second rule


def two_roles(make_rig, tmp_path, **kwargs):
    return make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a", drain=("m1:b", FULL)),
        **kwargs,
    ).open()


def test_the_warning_counts_down_on_the_injected_clock(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    assert rig.role("gate").warning_remaining is None
    rig.live.channels.warn("gate")
    assert rig.role("gate").warning_remaining == 10.0
    rig.now = 4.0
    assert rig.role("gate").warning_remaining == 6.0
    rig.now = 99.0
    assert rig.role("gate").warning_remaining == 0.0
    rig.live.channels.cancel_warning("gate")
    assert rig.role("gate").warning_remaining is None


def test_accept_is_refused_before_ten_seconds_and_allowed_at_ten(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    rig.connected("m1")
    rig.now = 100.0
    rig.live.channels.warn("gate")
    assert refused(rig.live.channels.accept, "gate") == Problem(
        "too-early", {"seconds": 10.0}
    )
    rig.now = 109.99
    early = refused(rig.live.channels.accept, "gate")
    assert early.code == "too-early"
    assert early.facts["seconds"] == pytest.approx(0.01)
    assert not rig.role("gate").accepted
    rig.now = 110.0
    rig.live.channels.accept("gate")
    assert rig.role("gate").accepted and rig.role("gate").warning_remaining is None
    assert rig.view().ready


def test_accept_without_a_warning_is_refused_and_warn_needs_missing_limits(
    make_rig, tmp_path
):
    rig = two_roles(make_rig, tmp_path)
    assert refused(rig.live.channels.accept, "gate") == Problem(
        "not-warned", {"role": "m1:a"}
    )
    assert refused(rig.live.channels.warn, "drain") == Problem(
        "limits-set", {"role": "m1:b"}
    )
    assert refused(rig.live.channels.warn, "nothing").code == "not-found"
    assert refused(rig.live.channels.accept, "nothing").code == "not-found"
    rig.live.channels.warn("gate")
    rig.live.channels.cancel_warning("gate")
    rig.now = 50.0
    assert refused(rig.live.channels.accept, "gate").code == "not-warned"


def accepted_rig(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    assert rig.role("gate").accepted
    return rig


def test_acceptance_ends_when_the_role_changes_channel(make_rig, tmp_path):
    rig = accepted_rig(make_rig, tmp_path)
    rig.bind("gate", "m1:a")  # the same channel: nothing changed
    assert rig.role("gate").accepted
    rig.bind("drain", None)
    rig.bind("gate", "m1:b")
    assert not rig.role("gate").accepted


def test_acceptance_ends_when_every_limit_becomes_set(make_rig, tmp_path):
    rig = accepted_rig(make_rig, tmp_path)
    rig.live.channels.set_limit("gate", "max_voltage", "5")
    assert rig.role("gate").accepted  # still incomplete: the user said so
    rig.live.channels.set_limit("gate", "max_step", "1")
    rig.live.channels.set_limit("gate", "step_delay", "0")
    assert rig.role("gate").limits_state == "set" and not rig.role("gate").accepted
    rig.live.channels.set_limit("gate", "step_delay", None)
    assert rig.role("gate").limits_state == "incomplete"
    assert not rig.role("gate").accepted  # clearing does not bring it back


def test_acceptance_ends_on_close_and_never_reaches_a_file(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    before = rig.instruments_path.read_bytes()
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    assert rig.instruments_path.read_bytes() == before
    rig.close()
    assert not rig.role("gate").accepted
    assert rig.instruments_path.read_bytes() == before
    again = make_rig().open()  # a restart on the same files starts without it
    assert not again.role("gate").accepted
    assert again.role("gate").limits_state == "none"


def test_edge_and_voltage_refused_instrument_wide(make_rig, tmp_path):
    """The instrument-wide limits keep max_edge at or below max_voltage, either way round."""
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project()).open()
    connections = rig.live.connections
    connections.set_limit("m1", None, "max_voltage", 60.0)
    with pytest.raises(Refused) as above:
        connections.set_limit("m1", None, "max_edge", 70.0)
    assert above.value.problem.facts["reason"] == "above-voltage"
    assert above.value.problem.facts["max"] == 60.0
    connections.set_limit("m1", None, "max_edge", 50.0)
    with pytest.raises(Refused) as below:
        connections.set_limit("m1", None, "max_voltage", 40.0)
    assert below.value.problem.facts["reason"] == "below-edge"
    assert rig.live.connections.file["m1"].limits == {
        "max_voltage": 60.0,
        "max_edge": 50.0,
    }
