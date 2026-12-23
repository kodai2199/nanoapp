"""Disconnects that cross a connect, an address change or a close."""

import threading

import pytest
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import RunBegin

from core_support import live as support
from core_support.lend import refused
from core_support.live import FULL, project
from test_live_actions import hold_disconnect, two_meters

GATE = ("m1:a", FULL)


def late_disconnect(rig, monkeypatch):
    """Hold the disconnect a connect makes of itself, asked off while it was on its way:
    (set once it is asked, set it to let it go)."""
    c, agent = rig.live.connections, rig.live.walks.agents["m1"]
    c.disconnect("m1")
    rig.wait_until(lambda v: agent.ops == 0, what="off")
    instruments = c.instruments
    real_connect, real_disconnect = instruments.connect, instruments.disconnect
    connected, finish = threading.Event(), threading.Event()
    held, let_go = threading.Event(), threading.Event()
    calls = []

    def connect(name, **kwargs):
        real_connect(name, **kwargs)
        if not connected.is_set():
            connected.set()
            assert finish.wait(support.WAIT)

    def disconnect(name):
        calls.append(name)
        if len(calls) == 2:  # the first connect's own
            held.set()
            assert let_go.wait(support.WAIT)
        real_disconnect(name)

    monkeypatch.setattr(instruments, "connect", connect)
    monkeypatch.setattr(instruments, "disconnect", disconnect)
    c.connect("m1")
    assert connected.wait(support.WAIT)
    c.disconnect("m1")
    rig.wait_until(lambda v: agent.parting == 0, what="the disconnect done")
    finish.set()
    assert held.wait(support.WAIT)
    return held, let_go


def test_no_output_is_raised_under_the_disconnect_a_connect_makes(
    make_rig, tmp_path, monkeypatch
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=GATE))
    rig.connected("m1")
    agent = rig.live.walks.agents["m1"]
    _, let_go = late_disconnect(rig, monkeypatch)
    rig.live.connections.connect("m1")  # wanted again, the disconnect still comes
    rig.connected("m1")
    assert refused(rig.live.walks.set, "gate", "1") == Problem(
        "not-connected", {"instrument": "m1"}
    )
    let_go.set()
    rig.wait_until(lambda v: agent.ops == 0, what="all done")
    rig.connected("m1")
    rig.wait_until(lambda v: agent.run_id is not None, what="a new run")
    rig.live.walks.set("gate", "1")


@pytest.mark.parametrize("first", ["address", "disconnect"])
def test_an_address_change_and_a_disconnect_end_disconnected(
    make_rig, tmp_path, monkeypatch, first
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=GATE))
    rig.connected("m1")
    c, agent = rig.live.connections, rig.live.walks.agents["m1"]
    real = c.instruments.replace
    entered, let_go = threading.Event(), threading.Event()

    def replace(*args):
        entered.set()
        assert let_go.wait(support.WAIT)
        real(*args)

    monkeypatch.setattr(c.instruments, "replace", replace)
    off, go = hold_disconnect(rig, monkeypatch)
    other = str(tmp_path / "other")
    if first == "address":
        c.set_address("m1", other)
        assert entered.wait(support.WAIT)
        c.disconnect("m1")
        assert off.wait(support.WAIT)
    else:
        c.disconnect("m1")
        assert off.wait(support.WAIT)
        c.set_address("m1", other)
        assert entered.wait(support.WAIT)
    let_go.set()
    go.set()
    rig.wait_until(lambda v: agent.ops == 0, what="all done")
    assert not agent.want
    assert rig.instrument_view("m1").state == "not connected"


@pytest.mark.parametrize("which", ["the user's", "a connect's own"])
def test_close_with_a_disconnect_on_its_way(make_rig, tmp_path, monkeypatch, which):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=GATE))
    rig.connected("m1")
    if which == "the user's":
        entered, let_go = hold_disconnect(rig, monkeypatch)
        rig.live.connections.disconnect("m1")
        assert entered.wait(support.WAIT)
    else:
        _, let_go = late_disconnect(rig, monkeypatch)
        rig.live.connections.connect("m1")
    done = threading.Event()
    closing = threading.Thread(target=lambda: (rig.close(), done.set()), daemon=True)
    closing.start()
    let_go.set()
    assert done.wait(support.WAIT)
    assert rig.live.pids() == []


def test_a_run_refused_by_a_link_going_down_is_asked_again_once_reconnected(
    make_rig, tmp_path, monkeypatch
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=GATE))
    rig.connected("m1")
    c, agent = rig.live.connections, rig.live.walks.agents["m1"]
    rig.wait_until(lambda v: agent.run_id is not None, what="the run")
    c.disconnect("m1")
    rig.wait_until(lambda v: agent.ops == 0, what="off")
    real = c.instruments.ask

    def refuse_once(name, call):
        if isinstance(call, RunBegin):
            monkeypatch.setattr(c.instruments, "ask", real)
            raise RuntimeError("the link went down")
        return real(name, call)

    monkeypatch.setattr(c.instruments, "ask", refuse_once)
    c.connect("m1")
    rig.wait_until(lambda v: agent.failed is not None, what="refused")
    c.disconnect("m1")
    rig.wait_until(lambda v: agent.ops == 0, what="off again")
    c.connect("m1")
    rig.wait_until(lambda v: agent.run_id is not None, what="a run")


def test_a_refused_run_is_asked_again_after_an_address_change(
    make_rig, tmp_path, monkeypatch
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=GATE))
    rig.connected("m1")
    c, agent = rig.live.connections, rig.live.walks.agents["m1"]
    rig.wait_until(lambda v: agent.run_id is not None, what="the run")
    c.disconnect("m1")
    rig.wait_until(lambda v: agent.ops == 0, what="off")
    real = c.instruments.ask

    def refuse_once(name, call):
        if isinstance(call, RunBegin):
            monkeypatch.setattr(c.instruments, "ask", real)
            raise RuntimeError("wrong box")
        return real(name, call)

    monkeypatch.setattr(c.instruments, "ask", refuse_once)
    c.connect("m1")
    rig.wait_until(lambda v: agent.failed is not None, what="refused")
    c.set_address("m1", str(tmp_path / "other"))
    rig.wait_until(lambda v: agent.run_id is not None, what="a run")
    rig.wait_until(lambda v: not v.problems, what="the refusal gone")
