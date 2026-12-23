"""An output after a set or a run whose effect is not known: the steps it is sent, and what
is shown of it."""

import dataclasses

import pytest
from nanoapp_core.runner import Pick
from nanoapp_sdk.spec import RoleSpec

from core_support import filemeter
from core_support import live as support
from core_support.lend import connected, until
from core_support.lend_run import two_rig
from core_support.live import FULL
from core_support.live_kept import result
from core_support.runcontrol_rig import Request

pytestmark = pytest.mark.usefixtures("short_waits")


@pytest.mark.parametrize("then", ["zero", "set"])
def test_after_a_failed_hand_set_no_step_is_larger_than_max_step(
    make_rig, tmp_path, then
):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    live, folder = rig.live, tmp_path / "m"
    filemeter.set_flags(folder, clamp=2.0)  # in compliance: reads low

    def still():
        until(lambda: not live.walks.walking("m:a"), "the walk")

    live.walks.set("m:a", "6")
    until(lambda: filemeter.last(folder)["a"] == 6.0, "6 V")
    still()
    filemeter.set_flags(folder, clamp=2.0, fail_after=["set_voltage"])
    live.walks.set("m:a", "6.5")
    until(lambda: live.channels.is_lost("m:a"), "the failure")
    still()
    filemeter.set_flags(folder, clamp=2.0)
    before = len(filemeter.voltages(folder))
    if then == "zero":
        live.zeroing.zero()
        until(lambda: rig.view().zero.state != "running", "zero")
        assert filemeter.last(folder)["a"] == 0.0
        assert not live.channels.is_lost("m:a")
    else:
        live.walks.set("m:a", "1")
        until(lambda: filemeter.last(folder)["a"] == 1.0, "1 V")
    trace = [6.5] + [v for c, v in filemeter.voltages(folder)[before:] if c == "a"]
    assert max(abs(b - a) for a, b in zip(trace, trace[1:])) <= 0.5 + 1e-9, trace


def run(bundle, request):
    bundle.rc.start(request)
    outcome = bundle.rc.wait(support.WAIT)
    until(lambda: not bundle.rig.view().lent, "the loan to end")
    return outcome


def kept_at_half(bundle):
    run(
        bundle,
        Request(
            "keeps:keeps:keeps_gate",
            {"level": 0.5},
            roles={"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")},
        ),
    )


def pokes(bundle, volts):
    run(
        bundle,
        Request(
            "keeps:keeps:meter_pokes", {"volts": volts}, roles={"meter": Pick("m:a")}
        ),
    )


def shown(bundle):
    """(what the app says m:a is at, what it is at): None says "not known"."""
    rig, channels = bundle.rig, bundle.rig.live.channels
    volts = filemeter.last(bundle.tmp_path / "m")["a"]
    if channels.is_lost("m:a"):
        return None, volts
    kept = [k.value for k in channels.kept() if k.instrument == "m"]
    rows = {r.name: r.output for r in rig.view().roles}
    return (kept[0] if kept else rows.get("m:a", 0.0)), volts


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("kept", [False, True])
def test_a_set_through_a_kind_with_its_own_make_safe_is_not_known(control, fails, kept):
    bundle = control()
    bundle.rig.live.channels.unbind_scope("")
    if kept:
        kept_at_half(bundle)
    if fails:
        filemeter.set_flags(bundle.tmp_path / "m", fail_after=["set_voltage"])
    pokes(bundle, 0.1)
    said, volts = shown(bundle)
    assert said is None and volts != 0.0  # on: the first step from what it was at
    filemeter.set_flags(bundle.tmp_path / "m")
    bundle.rig.live.zeroing.zero()
    until(lambda: bundle.rig.view().zero.state != "running", "zero")
    assert filemeter.last(bundle.tmp_path / "m")["a"] == 0.0
    assert not bundle.rig.live.channels.is_lost("m:a")


def test_a_run_that_tries_no_set_changes_nothing_known(control):
    bundle = control()
    bundle.rig.live.channels.unbind_scope("")
    kept_at_half(bundle)
    pokes(bundle, 0.0)
    assert shown(bundle) == (0.5, 0.5)


def lost_in_a_run(bundle, kind):
    rig = bundle.rig
    rig.live.channels.unbind_scope("")
    rig.live.channels.bind_scope("x#run", {"gate": "m:a"}, [RoleSpec("gate", kind, ())])
    loan = rig.live.loans.lend(["m:a"], scope="x#run")
    loan.give_back(
        dataclasses.replace(result({}, safe=False), not_safe=("m: did not answer",))
    )
    until(lambda: not rig.view().lent, "the loan to end")


def test_a_kind_with_no_setting_is_never_not_safe(control):
    bundle = control()
    lost_in_a_run(bundle, "Voltmeter")
    assert not bundle.rig.view().zero.not_safe


def test_a_keep_only_channel_lost_in_a_run_is_cleared_by_connecting_again(control):
    bundle = control()
    rig = bundle.rig
    lost_in_a_run(bundle, "TemperatureController")
    assert bundle.rig.view().zero.not_safe  # lost, while the instrument may be gone
    rig.live.connections.disconnect("m")
    until(lambda: rig.live.walks.agents["m"].ops == 0, "disconnected")
    rig.live.connections.connect("m")
    connected(rig, "m")
    until(lambda: not rig.view().zero.not_safe, "the mark to end")
