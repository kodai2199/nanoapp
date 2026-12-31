"""Zero and close take in an instrument that is still connecting: they wait for it and
bring its outputs to zero as soon as it connects."""

from __future__ import annotations

import json
import threading

import pytest

from core_support.live import (
    FULL,
    WAIT,
    instrument,
    project,
    volts,
)
from nanoapp_core import instrument_files
from nanoapp_core.instruments import Instruments
from nanoapp_core.live.views import NotSafe
from nanoapp_sdk.problem import Problem


class Gate:
    """Holds the connect of `m2` until `open`."""

    def __init__(self, monkeypatch):
        self.asked = threading.Event()
        self.open = threading.Event()
        real = Instruments.connect

        def connect(instruments, name, **more):
            if name == "m2":
                self.asked.set()
                assert self.open.wait(WAIT)
                more.pop("wanted", None)  # the real one was asked before the gate
            return real(instruments, name, **more)

        monkeypatch.setattr(Instruments, "connect", connect)


def two_meters(make_rig, tmp_path, flags=None, **m2):
    """`m1` connected; `m2`, whose output `a` was left at 2 V, as `m2`'s keys say."""
    for name in ("m1", "m2"):
        (tmp_path / name).mkdir()
    left_on = json.dumps({"channel": "a", "volts": 2.0}) + "\n"
    (tmp_path / "m2" / "voltages.jsonl").write_text(left_on)
    if flags:
        (tmp_path / "m2" / "flags.json").write_text(json.dumps(flags))
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2", **m2)],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1")
    return rig


def zero_over(rig):
    return rig.wait_until(lambda v: v.zero.state != "running", what="zero to end")


@pytest.mark.parametrize("presses", [1, 2])
def test_zero_waits_for_a_connecting_instrument_and_zeroes_it(
    make_rig, tmp_path, monkeypatch, presses
):
    gate = Gate(monkeypatch)
    rig = two_meters(make_rig, tmp_path)
    assert gate.asked.wait(WAIT)
    for _ in range(presses):
        rig.live.zeroing.zero()
    view = rig.wait_until(lambda v: v.zero.waiting == ("m2",), what="the wait")
    assert view.zero.state == "running"
    gate.open.set()
    view = zero_over(rig)
    assert volts(rig, "m2")[-1] == 0.0
    assert view.zero.not_safe == ()
    assert view.zero.waiting == ()


@pytest.mark.parametrize(
    "flags, keys",
    [({"fail": ["connect"]}, {}), ({"hang": ["connect"]}, {"connect_timeout": 2.0})],
    ids=["fails", "hangs"],
)
def test_zero_ends_with_nothing_said_when_the_connect_does_not_succeed(
    make_rig, tmp_path, flags, keys
):
    rig = two_meters(make_rig, tmp_path, flags, **keys)
    rig.live.zeroing.zero()
    view = zero_over(rig)
    assert view.zero.not_safe == ()
    assert volts(rig, "m2") == [2.0]  # never reached


@pytest.mark.parametrize("zero_first", [False, True])
def test_close_waits_for_a_connecting_instrument_and_zeroes_it(
    make_rig, tmp_path, monkeypatch, zero_first
):
    gate = Gate(monkeypatch)
    rig = two_meters(make_rig, tmp_path)
    assert gate.asked.wait(WAIT)
    if zero_first:
        rig.live.zeroing.zero()
    closed = []
    closing = threading.Thread(target=lambda: closed.append(rig.close()))
    closing.start()
    rig.wait_until(lambda v: v.zero.waiting == ("m2",), what="the wait")
    assert not closed
    gate.open.set()
    closing.join(WAIT)
    assert closed == [()]
    assert volts(rig, "m2")[-1] == 0.0


def test_a_close_that_does_not_wait_names_what_it_left(make_rig, tmp_path, monkeypatch):
    gate = Gate(monkeypatch)
    rig = two_meters(make_rig, tmp_path)
    assert gate.asked.wait(WAIT)
    rig.live.zeroing.zero()
    # the connect is let go only after the close has answered for it
    real = rig.live.walks.end_agents

    def end_agents(*args):
        gate.open.set()
        real(*args)

    monkeypatch.setattr(rig.live.walks, "end_agents", end_agents)
    report = rig.live.close(wait_connects=False)
    rig.closed = report
    assert report == (NotSafe("m2:a", "m2:a", Problem("zero-late"), None, "V"),)


@pytest.mark.parametrize(
    "role", [{}, {"osc": "probe:ref"}], ids=["no role", "keep only"]
)
def test_zero_and_close_neither_wait_for_nor_name_what_no_zero_acts_on(
    make_rig, tmp_path, monkeypatch, role
):
    """The reference oscillator has no zero: connected, a zero and a close never touch it."""
    (tmp_path / "m1").mkdir()
    asked, go, gone = threading.Event(), threading.Event(), threading.Event()
    real = Instruments.connect

    def connect(instruments, name, **more):
        if name == "probe":
            asked.set()
            released = go.wait(WAIT)
            gone.set()
            assert released
            more.pop("wanted", None)
        return real(instruments, name, **more)

    monkeypatch.setattr(Instruments, "connect", connect)
    probe = instrument_files.Instrument(
        "probe", "kindprobe", str(tmp_path / "probe"), {}, {}, check_every=0.0
    )
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), probe],
        roles=project(gate=("m1:a", FULL), **role),
        simulated=True,
    ).open()
    rig.connected("m1")
    assert asked.wait(WAIT)
    rig.live.zeroing.zero()
    assert zero_over(rig).zero.not_safe == ()
    assert not gone.is_set()  # it did not wait for the connect to end
    end_agents = rig.live.walks.end_agents

    def let_go(*args):
        go.set()
        end_agents(*args)

    monkeypatch.setattr(rig.live.walks, "end_agents", let_go)
    rig.closed = rig.live.close(wait_connects=False)
    assert rig.closed == ()


@pytest.mark.parametrize("how", ["left", "out of time"])
def test_a_close_names_only_what_a_zero_acts_on_of_a_connecting_instrument(
    make_rig, tmp_path, monkeypatch, how
):
    asked, go = threading.Event(), threading.Event()
    real = Instruments.connect

    def connect(instruments, name, **more):
        asked.set()
        assert go.wait(WAIT)
        more.pop("wanted", None)
        return real(instruments, name, **more)

    monkeypatch.setattr(Instruments, "connect", connect)
    probe = instrument_files.Instrument(
        "probe", "kindprobe", str(tmp_path / "probe"), {}, {}, check_every=0.0
    )
    rig = make_rig(
        instruments=[probe],
        roles=project(osc="probe:ref", dc="probe:aux"),
        simulated=True,
    ).open()
    assert asked.wait(WAIT)
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.waiting == ("probe",), what="the wait")
    end_agents = rig.live.walks.end_agents

    def let_go(*args):
        go.set()
        end_agents(*args)

    monkeypatch.setattr(rig.live.walks, "end_agents", let_go)
    if how == "left":
        rig.closed = rig.live.close(wait_connects=False)
    else:
        rig.closed = rig.live.close(timeout=0.5)
    assert [n.role for n in rig.closed] == ["probe:aux"]
