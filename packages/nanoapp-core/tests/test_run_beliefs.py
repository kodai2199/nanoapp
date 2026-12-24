"""What the app believes follows from what is known: after a run that did not itself
zero an output, while a set is in flight, and when a zero is cut short."""

import threading
from types import SimpleNamespace

import pytest
from nanoapp_core import experiments, instrument_files
from nanoapp_core.runcontrol import RunRefused
from nanoapp_core.runner import Pick
from nanoapp_sdk.spec import RoleSpec
from nanoapp_sdk.wire import Safe

from core_support import filemeter
from core_support import live as support
from core_support.lend import connected, instruments_rig, refusal, until
from core_support.live import FULL, instrument, project
from core_support.live_kept import result
from core_support.lend_run import two_rig
from core_support.roles import TEST_PLUGINS
from core_support.runcontrol_rig import Request
from core_support.runner import exp

pytestmark = pytest.mark.usefixtures("short_waits")

SWEEP = exp("sweep")
CHANNELS = {"gate": "m:a", "drain": "n:a"}


def decls(kind):
    return [RoleSpec(name, kind, ()) for name in CHANNELS]


def over(rig):
    until(lambda: not rig.view().lent, "the loan to end")


def zeroed(rig):
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero")


def kept_gate(bundle):
    """m:a left at 0.5 V by a run, no page open."""
    bundle.rig.live.channels.unbind_scope("")
    keep = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    bundle.rc.start(Request("keeps:keeps:keeps_gate", {"level": 0.5}, roles=keep))
    assert bundle.rc.wait(support.WAIT).safe
    over(bundle.rig)


def lend_as(rig, kind, names=("m:a",)):
    channels = rig.live.channels
    roles = {"gate": names[0]} | ({"drain": names[1]} if len(names) > 1 else {})
    channels.bind_scope("x#run", roles, decls(kind))
    return rig.live.loans.lend(list(names), scope="x#run")


def still_kept(rig):
    assert [(k.instrument, k.channel, k.value) for k in rig.live.channels.kept()] == [
        ("m", "a", 0.5)
    ]
    (row,) = [r for r in rig.view().roles if r.name == "m:a"]
    assert row.output == 0.5 and row.kept == (0.5, "V")


@pytest.mark.parametrize("kind", ["Voltmeter", "Raw"])
def test_a_run_that_cannot_zero_leaves_the_keep(control, kind):
    bundle = control()
    rig = bundle.rig
    kept_gate(bundle)
    lend_as(rig, kind).give_back(result({}, left={}))
    over(rig)
    still_kept(rig)
    zeroed(rig)
    assert filemeter.last(bundle.tmp_path / "m")["a"] == 0.0
    assert rig.live.channels.kept() == []


def test_a_keep_survives_a_run_not_safe_on_another_instrument(control):
    bundle = control()
    rig = bundle.rig
    kept_gate(bundle)
    outcome = result({}, safe=False, left={})
    object.__setattr__(outcome, "not_safe", ("n: did not answer",))
    channels = rig.live.channels
    roles = {"gate": "m:a", "drain": "n:a"}
    used = [RoleSpec("gate", "Voltmeter", ()), RoleSpec("drain", "SourceMeter", ())]
    channels.bind_scope("x#run", roles, used)
    rig.live.loans.lend(["m:a", "n:a"], scope="x#run").give_back(outcome)
    over(rig)
    still_kept(rig)
    assert rig.live.channels.is_lost("n:a")


def test_a_safe_that_walked_the_channel_ends_the_keep(control):
    bundle = control()
    rig = bundle.rig
    kept_gate(bundle)
    lend_as(rig, "SourceMeter").give_back(result({}, left={"gate": 0.0}))
    over(rig)
    assert rig.live.channels.kept() == []


def sim_rig(make_rig, tmp_path):
    """A simulated source meter, whose driver plays the DC meter too."""
    sim = instrument_files.Instrument(
        "sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0
    )
    rig = make_rig(
        instruments=[sim, instrument(tmp_path, "m")],
        roles=project(gate=("sim:a", FULL)),
        simulated=True,
        waits=support.Waits("real"),
    ).open()
    connected(rig, "sim")
    rig.live.channels.unbind_scope("")
    return rig


def test_a_meter_whose_safe_puts_nothing_back_leaves_the_keep(make_rig, tmp_path):
    rig = sim_rig(make_rig, tmp_path)
    channels = rig.live.channels
    channels.bind_scope("x#run", {"gate": "sim:a"}, decls("SourceMeter"))
    loan = rig.live.loans.lend(["sim:a"], scope="x#run")
    loan.give_back(result({"gate": {"value": 0.5, "unit": "V"}}))
    over(rig)
    channels.bind_scope("x#run", {"gate": "sim:a"}, decls("DCMeter"))
    rig.live.loans.lend(["sim:a"], scope="x#run").give_back(result({}, left={}))
    over(rig)
    assert [(k.channel, k.value) for k in channels.kept()] == [("a", 0.5)]


def hold_first_set(rig):
    """The first set that is not 0 V waits, applied by the driver and not yet answered."""
    held, release = threading.Event(), threading.Event()
    real = rig.live.walks.call

    def call(a, role, method, *args):
        value = real(a, role, method, *args)
        if method == "set_voltage" and args[0] and not held.is_set():
            held.set()
            assert release.wait(support.WAIT)
        return value

    rig.live.walks.call = call
    return held, release


@pytest.mark.parametrize("page", [False, True])
def test_a_set_in_flight_is_an_output_that_may_be_on(make_rig, tmp_path, page):
    rig = instruments_rig(make_rig, tmp_path)
    live = rig.live
    channels = live.channels
    if page:  # the first of two pages, of different kinds, closes meanwhile
        channels.bind_scope("P", {"gate": "m:a"}, decls("SourceMeter"))
        channels.bind_scope("Q", {"gate": "m:a"}, decls("TemperatureController"))
    channels.unbind_scope("")
    rig.view()
    held, release = hold_first_set(rig)
    live.walks.set("m:a", "0.5")
    assert held.wait(support.WAIT)
    live.zeroing.zero()
    if page:
        channels.unbind_scope("P")
    assert "m:a" in {r.name for r in rig.view().roles}
    assert refusal(live.connections.disconnect, "m") is not None
    release.set()
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero")
    assert filemeter.last(tmp_path / "m")["a"] == 0.0
    assert not rig.view().zero.not_safe


def test_an_error_while_a_zero_is_cut_short_still_ends_it(make_rig, tmp_path):
    rig = instruments_rig(make_rig, tmp_path)
    live = rig.live

    real, raised = live.channels.off, threading.Event()
    finish, inside = live.zeroing.finish_early, threading.local()

    def finish_early(a):
        inside.it = True
        try:
            finish(a)
        finally:
            inside.it = False

    def off(role, value):  # a bug met while the zero is being cut short, once
        if getattr(inside, "it", False) and not raised.is_set():
            raised.set()
            raise RuntimeError("a bug")
        return real(role, value)

    live.zeroing.finish_early = finish_early
    with live.walks.agents["m"].lock:
        live.zeroing.zero()
        live.channels.off = off
        live.connections.instruments.disconnect("m")
    until(lambda: not live.zeroing.running, "the zero to end")
    assert raised.is_set()
    assert rig.view().zero.not_safe  # not a clean ending


def test_an_experiment_with_no_role_starts_and_ends(control):
    bundle = control()
    rig = bundle.rig
    request = Request("keeps:keeps:no_roles", {})
    assert bundle.rc.check(request)[1:] == ({}, ())
    bundle.rc.start(request)
    ended = bundle.rc.wait(support.WAIT)
    assert ended.state.name == "DONE" and ended.safe, ended
    over(rig)
    assert not rig.view().paused and not rig.live.channels.scopes.get("x#run")


def test_an_experiment_with_no_role_is_refused_while_a_channel_is_kept(control):
    bundle = control()
    kept_gate(bundle)
    request = Request("keeps:keeps:no_roles", {})
    assert [b.code for b in bundle.rc.check(request)[2]] == ["kept"]
    with pytest.raises(RunRefused):
        bundle.rc.start(request)


def test_check_and_start_agree_on_one_channel_under_two_kinds(
    control, make_rig, tmp_path
):
    bundle = control(two_rig(make_rig, tmp_path, limits={}))
    rig = bundle.rig
    channels = rig.live.channels
    channels.unbind_scope("")
    channels.bind_scope("other", CHANNELS, decls("TemperatureController"))
    channels.bind_scope(SWEEP, CHANNELS, decls("SourceMeter"))
    for key in CHANNELS.values():
        channels.warn(key)
        rig.now += 60
        channels.accept(key)
    request = Request(SWEEP, {"stop": "1", "step": "0.5"})
    blockers = bundle.rc.check(request)[2]
    assert "no-limits" in [b.code for b in blockers]
    with pytest.raises(RunRefused) as refused:
        bundle.rc.start(request)
    assert refused.value.blockers == blockers
    assert channels.is_accepted("m:a")  # a check and a refused start change nothing


def test_one_bad_offer_does_not_hide_the_others():
    def trial(scope, roles):
        if scope == exp("sweep"):
            raise KeyError("a bug")
        return None

    every = experiments.offers([TEST_PLUGINS], None, prepared=lambda _: True)
    found = experiments.offers(
        [TEST_PLUGINS], _view(), trial=trial, prepared=lambda _: True
    )
    assert [o.ref for o in found] == [o.ref for o in every]
    (bad,) = [o for o in found if o.ref == exp("sweep")]
    assert [b.code for b in bad.blockers] == ["unexpected"]


def _view():
    from types import SimpleNamespace

    return SimpleNamespace(
        roles=(),
        lent=False,
        paused=False,
        zero=SimpleNamespace(not_safe=(), state="idle"),
    )


def test_a_limit_of_another_kind_does_not_break_the_instrument(make_rig, tmp_path):
    rig = sim_rig(make_rig, tmp_path)
    channels = rig.live.channels
    channels.set_channel_limit("sim", "a", "max_edge", "1")  # the source meter's
    for limit in ("max_voltage", "max_step", "step_delay", "current_limit"):
        channels.set_channel_limit("sim", "a", limit, "1")
    channels.bind_scope("P", {"gate": "sim:a"}, decls("DCMeter"))
    agent = rig.live.walks.agents["sim"]
    until(
        lambda: agent.run_id or rig.view().problems, "the instruments run, or why not"
    )
    assert not rig.view().problems
    loan = rig.live.loans.lend(["sim:a"], scope="P")
    assert "max_edge" not in loan.instrument_set.instruments["sim"].limits_for("a")
    loan.give_back(None)


@pytest.mark.parametrize("said", [False, True], ids=["no-reply", "says-so"])
def test_a_channel_stays_listed_until_safe_is_answered(make_rig, tmp_path, said):
    rig = instruments_rig(make_rig, tmp_path)
    live = rig.live
    channels = live.channels
    ask = live.connections.instruments.ask
    held, release = threading.Event(), threading.Event()

    def failing(name, message, **kwargs):
        if not isinstance(message, Safe):
            return ask(name, message, **kwargs)
        held.set()
        assert release.wait(support.WAIT)
        if said:  # the ordinary case: the driver answers that it failed
            return {"results": {"m:a": "stuck", "m:b": "stuck"}}
        raise RuntimeError("no reply")

    live.connections.instruments.ask = failing
    live.zeroing.zero()
    assert held.wait(support.WAIT)
    channels.unbind_scope("")  # the page closes: at 0 V as far as the walk knows
    assert {"m:a", "m:b"} <= {r.name for r in rig.view().roles}
    release.set()
    until(lambda: not live.zeroing.running, "the zero to end")
    del live.connections.instruments.ask
    # `safe` may have moved it either way: not known, and held until a zero reads it
    assert {e.role for e in rig.view().zero.not_safe} == {"m:a", "m:b"}
    assert channels.is_lost("m:a") and channels.out_of("m:a") is None
    zeroed(rig)
    assert not rig.view().zero.not_safe


def test_an_acceptance_ends_with_the_kind_it_was_given_for(make_rig, tmp_path):
    rig = instruments_rig(make_rig, tmp_path)
    channels = rig.live.channels
    channels.unbind_scope("")
    channels.bind_scope("x", {"gate": "m:a"}, decls("TemperatureController"))
    channels.warn("m:a")
    channels._warned["m:a"] = float("-inf")  # the ten seconds are over
    channels.accept("m:a")
    channels.unbind_scope("x")
    channels.bind_scope("y", {"gate": "m:a"}, decls("SourceMeter"))
    assert not channels.is_accepted("m:a")


def test_a_walk_under_another_kind_reads_the_level_anew(make_rig, tmp_path):
    rig = instruments_rig(make_rig, tmp_path, roles=project(gate=("m:a", FULL)))
    live, folder = rig.live, tmp_path / "m"
    live.walks.set("gate", "0")
    until(lambda: not live.walks.walking("m:a"), "the walk")
    live.channels.unbind_scope("")
    live.channels.bind_scope("x", {"gate": "m:a"}, decls("DCMeter"))
    with open(folder / "voltages.jsonl", "a", encoding="utf-8") as file:
        file.write('{"channel": "a", "volts": 2.0}\n')  # set at the front panel
    zeroed(rig)
    assert filemeter.last(folder)["a"] == 0.0


def test_a_zero_whose_own_end_fails_still_ends(make_rig, tmp_path):
    rig = instruments_rig(make_rig, tmp_path)
    live = rig.live
    done, raised = live.zeroing._zero_done, threading.Event()

    def once(name, report):
        if not raised.is_set():
            raised.set()
            raise RuntimeError("a bug")
        done(name, report)

    live.zeroing._zero_done = once
    live.zeroing.zero()
    until(lambda: not live.zeroing.running, "the zero to end")
    assert raised.is_set()


def test_a_runs_scope_takes_nothing_from_the_scope_of_every_experiment():
    role = SimpleNamespace(uses=(("", "gate", None),))
    view = SimpleNamespace(roles=(role,))
    assert experiments.scoped_roles(view, "x")
    assert not experiments.scoped_roles(view, "x#run")
