"""An output after a set or a run whose effect is not known: the steps it is sent, and what
is shown of it."""

import dataclasses
from types import SimpleNamespace

import pytest

from nanoapp_sdk.problem import Problem
from nanoapp_core.errors import Refused
from nanoapp_core.runner import Pick, Runner, RunSettings
from nanoapp_sdk import kinds
from nanoapp_sdk.wire import RemoteError
from nanoapp_sdk.spec import RoleSpec
from nanoapp_sdk.wire import RunBegin, Safe

from core_support import filemeter
from core_support import live as support
from core_support.lend import connected, instruments_rig, until
from core_support.lend_run import two_rig
from core_support.live import FULL, instrument, project
from core_support.live_kept import result
from core_support.runcontrol_rig import Request
from core_support.runner import WAIT

pytestmark = pytest.mark.usefixtures("short_waits")


class Sine(kinds.Kind):
    """As the lock-in's SINE OUT: only kept, and it cannot be 0."""

    methods = ("set_amplitude", "amplitude")
    setting = ("amplitude", "V", "set_amplitude")
    level = "amplitude"
    zero = 0.004
    at_end = ("keep",)


def still(live):
    until(lambda: not live.walks.walking("m:a"), "the walk")


def set_to(live, folder, volts):
    live.walks.set("m:a", str(volts))
    until(lambda: filemeter.last(folder)["a"] == volts, f"{volts} V")
    still(live)


def act(rig, then):
    """A person's action on m:a: a hand set to 2, Stop or Zero; returns its target."""
    live = rig.live
    if then == "set":
        live.walks.set("m:a", "2")
    elif then == "stop":
        live.walks.stop("m:a")
    else:
        live.zeroing.zero()
        until(lambda: rig.view().zero.state != "running", "zero")
    still(live)
    return 2.0 if then == "set" else 0.0


def judge(rig, folder, then, before, register, clamp=None):
    """`then`, judged on the voltage at the terminals of m:a: no step over `max_step`,
    none away from the target; the register ends there and the row says so."""

    def terminals(volts):
        return volts if clamp is None else min(volts, clamp)

    target = act(rig, then)
    sent = [v for c, v in filemeter.voltages(folder)[before:] if c == "a"]
    trace = [terminals(v) for v in [register, *sent]]
    assert all(abs(b - a) <= 0.5 + 1e-9 for a, b in zip(trace, trace[1:])), trace
    away = [abs(v - target) for v in trace]
    assert all(b <= a + 1e-9 for a, b in zip(away, away[1:])), trace
    assert filemeter.last(folder)["a"] == target, trace
    channels = rig.live.channels
    # only a zero takes the mark away; a set says where the channel is
    assert target != 0.0 or not channels.is_lost("m:a")
    assert clamp is not None or channels.out_of("m:a") == target


def refusal(rig, kind="SourceMeter"):
    """What a Start using m:a is refused for, or None."""
    rig.live.channels.bind_scope("y#run", {"gate": "m:a"}, [RoleSpec("gate", kind, ())])
    try:
        loan = rig.live.loans.lend(["m:a"], scope="y#run")
    except Refused as error:
        return error.problem.code
    loan.give_back(None)
    until(lambda: not rig.view().lent, "the loan to end")
    return None


THEN = ["set", "stop", "zero"]


@pytest.mark.parametrize("then", THEN)
@pytest.mark.parametrize(
    "before", ["applied", "not_applied", "short", "power_cycle", "unreadable"]
)
def test_a_persons_walk_starts_where_the_output_is(make_rig, tmp_path, before, then):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    live, folder = rig.live, tmp_path / "m"
    set_to(live, folder, 5.0)
    register, clamp = 5.0, None
    if before in ("applied", "not_applied", "short"):
        fail = "fail" if before == "not_applied" else "fail_after"
        filemeter.set_flags(folder, **{fail: ["set_voltage"]})
        live.walks.set("m:a", "5.5")
        until(lambda: live.channels.is_lost("m:a"), "the failure")
        still(live)
        register = 5.0 if before == "not_applied" else 5.5
    if before == "short":
        clamp = 0.0
        filemeter.set_flags(folder, clamp=clamp)
    elif before == "unreadable":
        filemeter.set_flags(folder, fail=["measure_voltage"])
    else:
        filemeter.set_flags(folder)
    if before == "power_cycle":  # the instrument's own 0 V, not a command of the app
        with open(folder / "voltages.jsonl", "a", encoding="utf-8") as file:
            file.write('{"channel": "a", "volts": 0.0}\n')
        register = 0.0
    judge(rig, folder, then, len(filemeter.voltages(folder)), register, clamp)
    if then == "zero":
        assert refusal(rig) is None


@pytest.mark.parametrize("then", THEN)
def test_a_kept_channel_after_a_run_on_a_dead_bus(control, make_rig, tmp_path, then):
    bundle = control(two_rig(make_rig, tmp_path, limits=FULL))
    bundle.rig.live.channels.unbind_scope("")
    kept_at_half(bundle)
    folder = tmp_path / "m"
    filemeter.set_flags(folder, fail=["set_voltage", "measure_voltage"])
    pick = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    run(bundle, Request("keeps:keeps:keeps_gate", {"level": 1.0}, roles=pick))
    rig = bundle.rig
    assert rig.live.channels.is_lost("m:a")
    filemeter.set_flags(folder)
    rig.live.channels.bind_scope(
        "", {"gate": "m:a"}, [RoleSpec("gate", "SourceMeter", ())]
    )
    connected(rig, "m")
    register = filemeter.last(folder)["a"]
    assert register == 0.5
    judge(rig, folder, then, len(filemeter.voltages(folder)), register)


@pytest.mark.parametrize("known", [True, False])
def test_a_refused_first_touch_sends_nothing_and_loses_nothing(
    make_rig, tmp_path, known
):
    rig = two_rig(make_rig, tmp_path, limits={**FULL, "current_limit": 0.01})
    live, folder = rig.live, tmp_path / "m"
    if known:
        set_to(live, folder, 5.0)
    filemeter.set_flags(folder, fail=["set_current_limit"])
    before = filemeter.voltages(folder)
    live.walks.set("m:a", "2")
    still(live)
    until(lambda: rig.view().problems, "the refusal")
    assert filemeter.voltages(folder) == before
    assert not live.channels.is_lost("m:a")
    assert live.channels.out_of("m:a") == (5.0 if known else None)


@pytest.mark.parametrize(
    "kind, left, listed, refused",
    [
        ("SourceMeter", 0.0, None, None),
        ("SourceMeter", 0.1, None, "output-not-zero"),
        ("SourceMeter", None, "level-unknown", "output-not-zero"),
        ("SineOutput", 0.1, None, None),
        ("SineOutput", None, None, None),
        ("DCMeter", 0.0, None, None),
    ],
)
def test_what_a_run_leaves_is_what_is_believed(control, kind, left, listed, refused):
    bundle = control()
    rig = bundle.rig
    rig.live.channels.unbind_scope("")
    for _ in range(2):  # a queue: the second run finds what the first left
        rig.live.channels.bind_scope(
            "x#run", {"gate": "m:a"}, [RoleSpec("gate", kind, ())]
        )
        loan = rig.live.loans.lend(["m:a"], scope="x#run")
        loan.give_back(result({}, left={"gate": left}))
        until(lambda: not rig.view().lent, "the loan to end")
        not_safe = [entry.reason.code for entry in rig.view().zero.not_safe]
        assert not_safe == ([listed] if listed else [])
        assert refusal(rig, kind) == refused
        if refused:
            return


@pytest.mark.parametrize("told", [False, True])
def test_zero_is_believed_only_when_safe_says_so(make_rig, tmp_path, monkeypatch, told):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    live = rig.live
    set_to(live, tmp_path / "m", 1.0)
    instruments = live.connections.instruments
    ask = instruments.ask

    def silent(name, message, **kwargs):
        reply = ask(name, message, **kwargs)
        if isinstance(message, Safe) and not told:
            del reply["left"]
        return reply

    monkeypatch.setattr(instruments, "ask", silent)
    act(rig, "zero")
    codes = {entry.role: entry.reason.code for entry in rig.view().zero.not_safe}
    assert codes.get("m:a") == (None if told else "level-unknown")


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
            "keeps:keeps:meter_pokes", {"volts": volts}, roles={"poked": Pick("m:a")}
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
def test_a_set_through_a_kind_with_its_own_make_safe(control, fails, kept):
    bundle = control()
    rig = bundle.rig
    rig.live.channels.unbind_scope("")
    if kept:
        kept_at_half(bundle)
    if fails:
        filemeter.set_flags(bundle.tmp_path / "m", fail_after=["set_voltage"])
    pokes(bundle, 0.1)
    _, volts = shown(bundle)
    assert volts != 0.0  # on: the first step from what it was at
    channels = rig.live.channels
    if fails:  # not known
        assert channels.is_lost("m:a") and channels.out_of("m:a") is None
    else:  # the set returned
        assert not channels.is_lost("m:a") and channels.out_of("m:a") == volts
    assert refusal(rig, "DCMeter") == "output-not-zero"
    filemeter.set_flags(bundle.tmp_path / "m")
    rig.live.zeroing.zero()
    until(lambda: rig.view().zero.state != "running", "zero")
    assert filemeter.last(bundle.tmp_path / "m")["a"] == 0.0
    assert not channels.is_lost("m:a")
    assert refusal(rig, "DCMeter") is None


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


def test_a_later_run_clears_no_mark_on_a_channel_it_was_not_lent(control):
    bundle = control()
    rig = bundle.rig
    page = [RoleSpec("temp", "TemperatureController", ())]
    rig.live.channels.bind_scope("page", {"temp": "m:a"}, page)
    lost_in_a_run(bundle, "TemperatureController")
    link = rig.live.walks.agents["m"].link

    gate = [RoleSpec("gate", "TemperatureController", ())]  # another channel of m
    rig.live.channels.bind_scope("y#run", {"gate": "m:b"}, gate)
    rig.live.loans.lend(["m:b"], scope="y#run").give_back(result({}))
    until(lambda: not rig.view().lent, "the loan to end")
    assert rig.live.walks.agents["m"].link == link  # it never connected again
    assert [e.role for e in rig.view().zero.not_safe] == ["m:a"]


def test_a_keep_on_an_instrument_the_run_lost_is_not_a_keep(control):
    bundle = control()
    rig, channels = bundle.rig, bundle.rig.live.channels
    channels.unbind_scope("")
    kept_at_half(bundle)
    assert [k.instrument for k in channels.kept()] == ["m"]
    lost_in_a_run(bundle, "SourceMeter")
    assert not channels.kept()
    assert [entry.role for entry in rig.view().zero.not_safe] == ["m:a"]


def test_a_level_known_under_one_kind_is_not_one_of_another(make_rig, tmp_path):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    live, folder = rig.live, tmp_path / "m"
    set_to(live, folder, 1.0)
    set_to(live, folder, 0.0)
    agent = live.walks.agents["m"]
    assert agent.last_set["m:a"] == 0.0
    live.channels.unbind_scope("")
    live.channels.bind_scope("", {"gate": "m:a"}, [RoleSpec("gate", "DCMeter", ())])
    agent.wake.set()
    until(
        lambda: agent.bindings.get("m:a", {}).get("kind") == "DCMeter", "the new kind"
    )
    assert "m:a" not in agent.last_set


def test_a_stop_longer_than_the_call_limit_reaches_zero_on_a_mute_instrument(
    make_rig, tmp_path
):
    """The walk down inside the look takes 2 s, twice the time a call may take."""
    limits = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 0.1}
    rig = make_rig(
        instruments=[instrument(tmp_path, "m", call_timeout=1.0)],
        roles=project(gate=("m:a", limits)),
    ).open()
    rig.connected("m")
    folder = tmp_path / "m"
    set_to(rig.live, folder, 10.0)
    before = len(filemeter.voltages(folder))
    mute = ["set_current_limit", "measure_voltage", "measure_current"]
    filemeter.set_flags(folder, fail=mute)
    rig.live.walks.stop("m:a")
    until(lambda: filemeter.last(folder)["a"] == 0.0, "zero")
    levels = [10.0] + [v for c, v in filemeter.voltages(folder)[before:] if c == "a"]
    assert all(0.0 <= a - b <= 0.5 + 1e-9 for a, b in zip(levels, levels[1:]))


@pytest.mark.parametrize("press", ["stop", "zero"])
def test_a_press_while_the_walk_looks_is_the_last_word(
    make_rig, tmp_path, monkeypatch, press
):
    rig = two_rig(make_rig, tmp_path, limits={**FULL, "max_step": 100.0})
    live, folder = rig.live, tmp_path / "m"
    set_to(live, folder, 1.0)
    before = len(filemeter.voltages(folder))
    call, pressed = live.walks.call, []

    def pressing(a, role, method, *args):
        value = call(a, role, method, *args)
        if method == "_look" and not pressed:
            pressed.append(press)
            live.walks.stop("m:a") if press == "stop" else live.zeroing.zero()
        return value

    monkeypatch.setattr(live.walks, "call", pressing)
    live.walks.set("m:a", "8")
    until(lambda: pressed and filemeter.last(folder)["a"] == 0.0, "zero")
    still(live)
    sent = [v for c, v in filemeter.voltages(folder)[before:] if c == "a"]
    assert set(sent) == {0.0}


@pytest.mark.parametrize("press", ["stop", "zero"])
def test_a_look_that_fails_after_the_press_is_not_a_problem(
    make_rig, tmp_path, monkeypatch, press
):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    live, folder = rig.live, tmp_path / "m"
    set_to(live, folder, 1.0)
    call, pressed = live.walks.call, []

    def pressing(a, role, method, *args):
        value = call(a, role, method, *args)
        if method == "_look" and not pressed:
            pressed.append(press)
            live.walks.stop("m:a") if press == "stop" else live.zeroing.zero()
            raise OSError("no reply")
        return value

    monkeypatch.setattr(live.walks, "call", pressing)
    live.walks.set("m:a", "2")
    until(lambda: pressed and filemeter.last(folder)["a"] == 0.0, "zero")
    still(live)
    until(lambda: rig.view().zero.state != "running", "the zero to end")
    assert not live.walks.agents["m"].walk_errors
    assert not rig.view().zero.not_safe


def test_a_run_refused_because_another_had_not_ended_is_begun_again(
    make_rig, tmp_path, monkeypatch
):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    live, folder = rig.live, tmp_path / "m"
    set_to(live, folder, 1.0)
    instruments = live.connections.instruments
    ask, refusals = instruments.ask, []

    def busy(name, message, *args, **kwargs):
        if isinstance(message, RunBegin) and name == "m" and len(refusals) < 2:
            refusals.append(name)
            raise RemoteError("Busy", "run 'x' has not ended; one run at a time")
        return ask(name, message, *args, **kwargs)

    monkeypatch.setattr(instruments, "ask", busy)
    live.channels.set_channel_limit("m", "a", "max_step", "0.25")  # begins it again
    until(lambda: len(refusals) == 2, "two refusals")
    until(lambda: live.walks.agents["m"].run_id is not None, "the run")
    assert live.walks.agents["m"].run_error is None
    set_to(live, folder, 0.5)


def test_a_set_on_its_way_counts_as_a_walk(make_rig, tmp_path, monkeypatch):
    rig = two_rig(make_rig, tmp_path, limits=FULL)
    walks = rig.live.walks
    agent, call, seen = walks.agents["m"], walks.call, []

    def dropping(a, role, method, *args):
        if method == "set_voltage":
            agent.walks.pop(role, None)  # a zero drops the walk, not the set
            seen.append(walks.walking(role))
        return call(a, role, method, *args)

    monkeypatch.setattr(walks, "call", dropping)
    walks.set("m:a", "0.5")
    until(lambda: seen, "the set")
    assert seen == [True]


@pytest.mark.parametrize("then", ["stop", "set", "zero"])
def test_every_door_to_zero_works_under_a_limit_lowered_below_the_output(
    make_rig, tmp_path, then
):
    limits = {k: v for k, v in FULL.items() if k != "max_voltage"}
    rig = two_rig(make_rig, tmp_path, limits=limits)
    live, folder = rig.live, tmp_path / "m"
    set_to(live, folder, 5.0)
    # as a file written elsewhere: the app itself refuses a maximum below the output
    live.channels._connections.set_limit("m", None, "max_voltage", 2.0)
    before = len(filemeter.voltages(folder))
    live.walks.set("m:a", "1")  # read back beyond its bound: refused, nothing sent
    until(lambda: live.channels.is_lost("m:a"), "the refusal")
    still(live)
    assert len(filemeter.voltages(folder)) == before
    why = live.channels._lost_why["m:a"]
    assert why == Problem(
        "beyond-bound", {"value": 5.0, "max": 2.0, "way": "zero", "unit": "V"}
    )
    if then == "set":
        live.walks.set("m:a", "0")
    elif then == "stop":
        live.walks.stop("m:a")
    else:
        live.zeroing.zero()
        until(lambda: rig.view().zero.state != "running", "zero")
    still(live)
    sent = [v for c, v in filemeter.voltages(folder)[before:] if c == "a"]
    assert sent == sorted(sent, reverse=True) and sent[0] >= 4.5 and sent[-1] == 0.0
    assert live.channels.out_of("m:a") == 0.0 and not live.channels.is_lost("m:a")
    assert rig.view().zero.state == "idle"


def test_a_meter_the_started_again_driver_did_not_move_is_not_known_until_zero(
    make_rig, tmp_path, lend
):
    roles = support.project(gate=("m:b", FULL), poked=("m:a", FULL))
    rig = instruments_rig(make_rig, tmp_path, roles=roles)
    live, folder, events = rig.live, tmp_path / "m", []
    # the app knew the channel as a source meter; the run holds it as a DC meter
    source = [RoleSpec("poked", "SourceMeter", ())]
    live.channels.bind_scope("", {"poked": "m:a"}, source)
    meter = [RoleSpec("poked", "DCMeter", ())]
    live.channels.bind_scope("x#run", {"poked": "m:a"}, meter)
    loan = lend(rig, ["m:a"], expect=None, scope="x#run")
    runner = Runner(
        [support.PLUGINS],
        loan.instrument_set,
        on_event=lambda event: event.run and loan.expect(event.run),
        instruments=loan.instruments,
        settings=RunSettings(env=support.ENV),
    )
    expect = runner._on_event
    runner._on_event = lambda event: (events.append(event), expect(event))
    filemeter.set_flags(folder, exit=["end_meter"], only_on_connect=1)
    runner.start("keeps:keeps:meter_pokes", {"volts": 0.5})
    result = runner.wait(WAIT)
    assert filemeter.connects(folder) == 2 and filemeter.last(folder)["a"] == 0.5
    assert not result.safe
    assert [p.code for p in result.not_safe] == ["level-unknown"]
    said = [e.data.get("key") for e in events if e.kind == "log"]
    assert "not-safe" in said and "safe" not in said and "outputs-zeroed" not in said
    logged = [e.data["args"] for e in events if e.data.get("key") == "not-safe"]
    assert [args["name"] for args in logged] == ["m:a"]
    runner.close()
    loan.give_back(result)
    until(lambda: not rig.view().lent, "the loan to end")
    assert [entry.role for entry in rig.view().zero.not_safe] == ["m:a"]
    assert refusal(rig, "DCMeter") == "output-not-zero"
    live.zeroing.zero()
    until(lambda: not rig.view().zero.not_safe, "the zero")
    assert live.walks.agents["m"].bindings["m:a"]["kind"] == "DCMeter"
    assert filemeter.last(folder)["a"] == 0.0
    assert refusal(rig, "DCMeter") is None


@pytest.mark.parametrize(
    "kind, unseen",
    [(kinds.SourceMeter, True), (kinds.TemperatureController, False), (Sine, False)],
)
def test_only_an_output_a_zero_can_walk_is_unseen(kind, unseen):
    spec = kind.spec()  # a kind that only keeps is never walked, floor or no floor
    run = SimpleNamespace(
        id="r",
        roles={"out": ("m", "a")},
        kind_decls={"out": (spec, spec.at_end[0])},
        left_channels={},
    )
    runner = SimpleNamespace(_emit=lambda *args, **kwargs: None)
    found = Runner._unseen(runner, run, "m", [])
    assert [p.facts["where"] for p in found] == (["m:a"] if unseen else [])
