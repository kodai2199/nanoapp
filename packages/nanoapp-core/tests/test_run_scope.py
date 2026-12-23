"""A run holds its channels in a scope of its own, "<ref>#run": they stay in view, with
the run's kind, until what it left on them is recorded, whatever the page does."""

import os
import threading

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.runcontrol import RunRefused
from nanoapp_core.runner import Pick
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import RoleSpec

from core_support import filemeter
from core_support import live as support
from core_support.lend import until
from core_support.runcontrol_rig import Request, long_run
from core_support.runner import exp, linux_only

pytestmark = pytest.mark.usefixtures("short_waits")

SWEEP = exp("sweep")
CHANNELS = {"gate": "m:a", "drain": "n:a"}
DECLS = [RoleSpec(name, "SourceMeter", ("set_voltage",)) for name in CHANNELS]


def page(rig, scope=SWEEP):
    """The channels bound by the experiment's page alone."""
    rig.live.channels.bind_scope(scope, CHANNELS, DECLS)
    rig.live.channels.unbind_scope("")


def after_lend(bundle, action):
    """`action` runs the moment the loan is granted, before the experiment starts."""
    lend = bundle.spy.lend

    def then(roles, **kwargs):
        loan = lend(roles, **kwargs)
        action()
        return loan

    bundle.spy.lend = then


def channels_shown(rig):
    return {r.name for r in rig.view().roles}


def close_pages(rig):
    """No page holds anything: only the run's own scope is left to."""
    rig.live.channels.unbind_scope(SWEEP)
    rig.live.channels.unbind_scope("")
    rig.view()


def zero_all_reaches(rig, tmp_path):
    """Every meter channel away from zero is listed, and zeroing walks it to zero."""
    listed = channels_shown(rig)
    for name in ("m", "n"):
        for channel, volts in filemeter.last(tmp_path / name).items():
            assert not volts or f"{name}:{channel}" in listed, (name, channel, listed)
        filemeter.set_flags(tmp_path / name)
    rig.live.zeroing.start()
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero")
    for name in ("m", "n"):
        assert not any(filemeter.last(tmp_path / name).values()), rig.view().zero


def test_page_closed_during_a_run_not_safe_is_recorded(control):
    bundle = control()
    rig = bundle.rig
    page(rig)

    def close_page():
        rig.live.channels.unbind_scope(SWEEP)
        rig.view()  # the window looks: what is at rest and unbound is let go

    after_lend(bundle, close_page)
    bundle.rc.start(long_run())
    bundle.voltage("n")  # the drain is at 0.1 V: from now on it cannot be set
    filemeter.set_flags(bundle.tmp_path / "n", fail=["set_voltage"])
    result = bundle.rc.wait(support.WAIT)
    assert not result.safe
    until(lambda: not rig.view().lent, "the loan to end")
    assert "n:a" in channels_shown(rig), rig.view()
    assert rig.live.channels.is_lost("n:a")
    assert filemeter.last(bundle.tmp_path / "n")["a"] == 0.1
    zero_all_reaches(rig, bundle.tmp_path)


HEAT = [RoleSpec(name, "TemperatureController", ()) for name in CHANNELS]


def kinds_shown(rig):
    return {r.name: r.kind for r in rig.view().roles}


def run_scopes(rig):
    return [s for s in rig.live.channels.scopes if s.endswith("#run")]


def test_page_rebound_during_a_run(control):
    bundle = control()
    rig = bundle.rig
    page(rig)
    bundle.rc.start(long_run())
    bundle.voltage("m")
    rig.live.channels.bind_scope(SWEEP, {"gate": "m:b", "drain": "n:b"}, DECLS)
    assert {"m:a", "n:a"} <= channels_shown(rig)
    bundle.rc.stop()
    assert bundle.rc.wait(support.WAIT).safe
    until(lambda: not rig.view().lent, "the loan to end")
    assert run_scopes(rig) == []
    assert channels_shown(rig) == {"m:b", "n:b"}  # at rest: the page's alone now


def test_lent_channel_keeps_the_run_kind_readings_and_zero(control):
    bundle = control()
    rig = bundle.rig
    # another page holds the gate's channel as something else, and was first
    rig.live.channels.unbind_scope("")
    rig.live.channels.bind_scope("other", CHANNELS, HEAT)
    page(rig)
    assert kinds_shown(rig)["m:a"] == "TemperatureController"
    bundle.rc.start(long_run())
    bundle.voltage("m")
    rig.wait_until(
        lambda v: any(r.name == "m:a" and r.output for r in v.roles),
        what="the run's setting to reach its channel",
    )
    assert kinds_shown(rig)["m:a"] == "SourceMeter"
    rig.live.channels.unbind_scope(SWEEP)
    assert kinds_shown(rig)["m:a"] == "SourceMeter"
    bundle.rc.stop()
    assert bundle.rc.wait(support.WAIT).safe
    until(lambda: not rig.view().lent, "the loan to end")
    assert filemeter.last(bundle.tmp_path / "m")["a"] == 0.0
    assert run_scopes(rig) == []


def test_a_loan_that_touched_nothing_leaves_a_kept_channel_its_kind(control):
    bundle = control()
    rig = bundle.rig
    keep = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    bundle.rc.start(Request("keeps:keeps:keeps_gate", {"level": 0.5}, roles=keep))
    assert bundle.rc.wait(support.WAIT).safe
    until(lambda: not rig.view().lent, "the loan to end")
    channels = rig.live.channels
    channels.unbind_scope("")
    channels.bind_scope("x#run", {"gate": "m:a"}, HEAT)
    loan = rig.live.loans.lend(["m:a"], scope="x#run")
    assert kinds_shown(rig)["m:a"] == "TemperatureController"
    channels.release_scope("x#run")  # lent: it is not let go
    assert run_scopes(rig) == ["x#run"]
    with pytest.raises(Refused):
        channels.bind_scope("x#run", {}, ())
    loan.give_back(None)
    assert run_scopes(rig) == []
    assert kinds_shown(rig)["m:a"] == "SourceMeter"
    assert [k.channel for k in channels.kept()] == ["a"]


def done(bundle, monkeypatch):
    bundle.rc.start(Request(SWEEP, {"stop": "1", "step": "0.5"}))
    bundle.rc.wait(support.WAIT)


def stopped(bundle, monkeypatch):
    bundle.rc.start(long_run())
    bundle.voltage("m")
    bundle.rc.stop()
    bundle.rc.wait(support.WAIT)


def failed(bundle, monkeypatch):
    filemeter.set_flags(bundle.tmp_path / "m", fail=["set_voltage"])
    bundle.rc.start(long_run())
    bundle.rc.wait(support.WAIT)


def driver_killed(bundle, monkeypatch):
    bundle.rc.start(long_run())
    bundle.voltage("m")
    support.kill(bundle.rig.live.pids()[0])
    bundle.rc.wait(support.WAIT)


def experiment_killed(bundle, monkeypatch):
    bundle.rc.start(long_run())
    bundle.voltage("m")
    drivers = bundle.rig.live.pids()
    for pid in support.processes_with(bundle.token) or []:
        if pid not in drivers and pid != os.getpid():
            support.kill(pid)
    bundle.rc.wait(support.WAIT)


def refused_lend(bundle, monkeypatch):
    bundle.spy.refuse = Refused(Problem("timeout", {"seconds": 1}))
    with pytest.raises(RunRefused):
        bundle.rc.start(long_run())


def raised_before_the_run(bundle, monkeypatch):
    def broken(request):
        raise OSError("no disk")

    monkeypatch.setattr(bundle.rc, "_save", broken)
    with pytest.raises(OSError):
        bundle.rc.start(long_run())


def lend_timed_out(bundle, monkeypatch):
    """The real lend gives up: an instrument's run is still beginning."""
    rig, lend = bundle.rig, bundle.spy.lend
    held, release = threading.Event(), threading.Event()

    def seam(kind, name):
        if kind == "begun":
            held.set()
            assert release.wait(support.WAIT)

    def slow(roles, **kwargs):
        assert held.wait(support.WAIT)
        return lend(roles, timeout=0.2, **kwargs)

    rig.live.walks.seam, bundle.spy.lend = seam, slow
    close_pages(rig)
    picks = {"gate": Pick("m:b"), "drain": Pick("n:b")}  # channels no run begun has
    try:
        with pytest.raises(RunRefused):
            bundle.rc.start(Request(SWEEP, {}, roles=picks))
    finally:
        rig.live.walks.seam = None
        release.set()


def left_anyway(bundle, monkeypatch):
    bundle.rc.start(long_run())
    bundle.voltage("m")
    assert bundle.rc.abandon()


def abandoned(bundle, monkeypatch):
    bundle.rc.start(long_run())
    bundle.voltage("m")
    assert bundle.rc.abandon(force=True)


def closed(bundle, monkeypatch):
    bundle.rc.start(long_run())
    bundle.voltage("m")
    assert bundle.rc.close(support.WAIT)


def kept_output(bundle, monkeypatch):
    keep = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    bundle.rc.start(Request("keeps:keeps:keeps_gate", {"level": 0.5}, roles=keep))
    bundle.rc.wait(support.WAIT)


@pytest.mark.parametrize(
    "ending",
    [
        done,
        stopped,
        failed,
        pytest.param(driver_killed, marks=linux_only),
        pytest.param(experiment_killed, marks=linux_only),
        refused_lend,
        lend_timed_out,
        raised_before_the_run,
        left_anyway,
        abandoned,
        closed,
        kept_output,
    ],
    ids=lambda f: f.__name__,
)
def test_run_scope_let_go_on_every_ending(control, token, monkeypatch, ending):
    bundle = control()
    bundle.token = token
    rig = bundle.rig
    page(rig)
    if ending is not lend_timed_out:
        after_lend(bundle, lambda: close_pages(rig))  # the run's scope alone holds
    ending(bundle, monkeypatch)
    until(lambda: not rig.view().lent, "the loan to end")
    until(lambda: run_scopes(rig) == [], "the run's scope to be let go")
    rig.live.channels.release_scope(f"{SWEEP}#run")  # again: harmless
    close_pages(rig)
    zero_all_reaches(rig, bundle.tmp_path)


def test_refused_lend_leaves_no_scope(control):
    bundle = control()
    rig = bundle.rig
    rig.live.channels.unbind_scope("")  # no page: the picks alone bind
    rig.view()
    picks = {"gate": Pick("m:a"), "drain": Pick("n:a")}
    bundle.spy.refuse = Refused(Problem("timeout", {"seconds": 1}))
    with pytest.raises(RunRefused):
        bundle.rc.start(Request(SWEEP, {}, roles=picks))
    assert rig.live.channels.scopes == {}
    assert channels_shown(rig) <= {"m:a", "n:a"}  # nothing held but by the limits
    assert rig.view().roles == ()


def test_a_third_kind_on_the_pages_does_not_reach_the_runs_channels(control):
    bundle = control()
    rig = bundle.rig
    rig.live.channels.unbind_scope("")
    rig.live.channels.bind_scope("other", CHANNELS, HEAT)
    raw = [RoleSpec(name, "Raw", ()) for name in CHANNELS]
    rig.live.channels.bind_scope(SWEEP, CHANNELS, raw)

    def check():
        assert kinds_shown(rig)["m:a"] == kinds_shown(rig)["n:a"] == "SourceMeter"

    picks = {"gate": Pick("m:a"), "drain": Pick("n:a")}
    after_lend(bundle, check)
    bundle.rc._live.peek(f"{SWEEP}#run", CHANNELS, DECLS)
    bundle.rc.start(Request(SWEEP, {"stop": "1", "step": "0.5"}, roles=picks))
    assert bundle.rc.wait(support.WAIT).safe
    until(lambda: not rig.view().lent, "the loan to end")
    assert kinds_shown(rig)["m:a"] == "TemperatureController"  # the first page's again
    assert run_scopes(rig) == []
