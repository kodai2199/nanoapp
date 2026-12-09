"""Ready, what is next, what is waited for, and the 10-second rule."""

import dataclasses
import importlib.util
import sys
import threading
from pathlib import Path

import pytest
from nanoapp_core import environments
from nanoapp_core.errors import BenchRefused

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project
FULL = support.FULL

BOTH = {"gate": ("m1:a", FULL), "drain": ("m1:b", FULL)}


def codes(view):
    return [(r.code, r.detail) for r in view.waiting]


def refused(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code, caught.value.detail


def test_no_driver_plugin_at_all(make_rig):
    rig = make_rig(plugins_=[]).open()
    view = rig.view()
    assert view.drivers == () and view.roles == () and view.instruments == ()
    assert view.next == "add-instrument" and not view.ready


def test_no_instrument(make_rig):
    view = make_rig().open().view()
    assert view.next == "add-instrument" and not view.ready
    assert codes(view) == [("no-instrument", ""), ("no-channel", "")]
    assert any(d.driver == "file-source-meter" for d in view.drivers)


def test_instruments_but_no_channel_chosen(make_rig, tmp_path):
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project()).open()
    view = rig.view()
    assert view.next == "choose-channels" and not view.ready
    assert codes(view) == [("no-channel", "")]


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
    assert ("connecting", "m1") in codes(view)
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
    assert codes(view) == [("not-connected", "m1")]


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
    rig.live.connect("m1")
    rig.wait_until(lambda v: v.ready, what="the bench to be ready again")


def test_no_limits_waits_and_names_the_role(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a", drain=("m1:b", FULL)),
    ).open()
    view = rig.connected("m1")
    assert not view.ready and view.next == ""
    assert codes(view) == [("no-limits", "gate")]
    rig.live.set_limit("gate", "max_voltage", "5")
    assert codes(rig.view()) == [("limits-incomplete", "gate")]
    rig.live.set_limit("gate", "max_step", "1")
    rig.live.set_limit("gate", "step_delay", "0")
    assert rig.view().ready and rig.view().waiting == ()


def test_a_role_that_needs_no_limits_does_not_wait_for_them(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(inst="m1")
    ).open()
    assert rig.connected("m1").ready


def test_an_instrument_this_pc_lacks_leaves_nothing_bound(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(gate="smu9:a")
    ).open()
    view = rig.view()
    assert view.next == "choose-channels" and not view.ready
    assert codes(view) == [("no-channel", ""), ("missing", "gate")]
    assert view.waiting[1].instrument == "smu9"


def test_a_plugin_with_a_problem_shows_on_its_instrument_and_blocks_nothing_else(
    make_rig, tmp_path
):
    plugins = [
        dataclasses.replace(p, problem="broken manifest", entries=())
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
    assert "broken manifest" in view.instruments[0].problem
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
    rig.live.warn("gate")
    assert rig.role("gate").warning_remaining == 10.0
    rig.now = 4.0
    assert rig.role("gate").warning_remaining == 6.0
    rig.now = 99.0
    assert rig.role("gate").warning_remaining == 0.0
    rig.live.cancel_warning("gate")
    assert rig.role("gate").warning_remaining is None


def test_accept_is_refused_before_ten_seconds_and_allowed_at_ten(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    rig.connected("m1")
    rig.now = 100.0
    rig.live.warn("gate")
    assert refused(rig.live.accept, "gate") == ("too-early", 10.0)
    rig.now = 109.99
    code, left = refused(rig.live.accept, "gate")
    assert code == "too-early" and left == pytest.approx(0.01)
    assert not rig.role("gate").accepted
    rig.now = 110.0
    rig.live.accept("gate")
    assert rig.role("gate").accepted and rig.role("gate").warning_remaining is None
    assert rig.view().ready


def test_accept_without_a_warning_is_refused_and_warn_needs_missing_limits(
    make_rig, tmp_path
):
    rig = two_roles(make_rig, tmp_path)
    assert refused(rig.live.accept, "gate") == ("not-warned", "gate")
    assert refused(rig.live.warn, "drain") == ("limits-set", "drain")
    assert refused(rig.live.warn, "nothing")[0] == "not-found"
    assert refused(rig.live.accept, "nothing")[0] == "not-found"
    rig.live.warn("gate")
    rig.live.cancel_warning("gate")
    rig.now = 50.0
    assert refused(rig.live.accept, "gate")[0] == "not-warned"


def accepted_rig(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    assert rig.role("gate").accepted
    return rig


def test_acceptance_ends_when_the_role_changes_channel(make_rig, tmp_path):
    rig = accepted_rig(make_rig, tmp_path)
    rig.live.bind("gate", "m1:a")  # the same channel: nothing changed
    assert rig.role("gate").accepted
    rig.live.bind("drain", None)
    rig.live.bind("gate", "m1:b")
    assert not rig.role("gate").accepted


def test_acceptance_ends_when_every_limit_becomes_set(make_rig, tmp_path):
    rig = accepted_rig(make_rig, tmp_path)
    rig.live.set_limit("gate", "max_voltage", "5")
    assert rig.role("gate").accepted  # still incomplete: the user said so
    rig.live.set_limit("gate", "max_step", "1")
    rig.live.set_limit("gate", "step_delay", "0")
    assert rig.role("gate").limits_state == "set" and not rig.role("gate").accepted
    rig.live.set_limit("gate", "step_delay", None)
    assert rig.role("gate").limits_state == "incomplete"
    assert not rig.role("gate").accepted  # clearing does not bring it back


def test_acceptance_ends_on_close_and_never_reaches_a_file(make_rig, tmp_path):
    rig = two_roles(make_rig, tmp_path)
    before = (rig.instruments_path.read_bytes(), rig.bench_path.read_bytes())
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    assert (rig.instruments_path.read_bytes(), rig.bench_path.read_bytes()) == before
    rig.close()
    assert not rig.role("gate").accepted
    assert (rig.instruments_path.read_bytes(), rig.bench_path.read_bytes()) == before
    again = make_rig().open()  # a restart on the same files starts without it
    assert not again.role("gate").accepted
    assert again.role("gate").limits_state == "none"
