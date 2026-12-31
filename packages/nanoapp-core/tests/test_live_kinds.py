"""The live instruments' walks, Zero and the not-zero blocker, by what a driver declares (D11):
a set that fails leaves the level unknown, a walk starts from the kind's own `level`, a
kind that only keeps is never walked to zero, a kind's own zero decides the blocker.
Real workers: file meters (`plugins/file-source-meter`) and `plugins/kindprobe`."""

from core_support.lend import until
from core_support.rolespec import Role, Roles
from types import SimpleNamespace

import pytest
from nanoapp_core import instrument_files, experiments
from nanoapp_core.problems import sentence
from nanoapp_core.instruments import Instruments
from nanoapp_sdk.spec import RoleSpec
from nanoapp_sdk.wire import Safe

from tests.harness.entries import experiment_entry

from core_support import filemeter
from core_support import live as support
from core_support.lend_run import two_rig
from core_support import roles
from nanoapp_core.live.records import _Kept
from core_support.lend import refusal


STEP_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


def sent(tmp_path):
    return [
        tuple(line) for line in support.read_lines(tmp_path / "probe" / "sets.jsonl")
    ]


def probe_rig(make_rig, tmp_path, roles, **kwargs):
    """The kind probe on a live instruments: its channels are the roles' (`ref`, `aux`, `odd`)."""
    probe = instrument_files.Instrument(
        "probe",
        "kindprobe",
        str(tmp_path / "probe"),
        {},
        {},
        check_every=0.0,
        connect_timeout=30.0,
        call_timeout=30.0,
    )
    built = make_rig(
        instruments=[probe],
        roles=Roles(roles),
        waits=support.Waits("real"),
        simulated=True,
        **kwargs,
    ).open()
    built.connected("probe")
    # the state says connected before the connect has ended: nothing is lent until then
    until(lambda: not built.live.walks.agents["probe"].ops, "the connect to end")
    return built


def zero_ended(view):
    return view.zero.state != "running"


# H3: a set that raises leaves the level unknown


def test_a_set_that_fails_after_the_instrument_applied_it_leaves_the_channel_not_safe(
    make_rig, tmp_path
):
    instruments_ = two_rig(make_rig, tmp_path)
    filemeter.set_flags(tmp_path / "m", fail_after=["set_voltage"])
    instruments_.live.walks.set("gate", "0.3")
    view = instruments_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    assert filemeter.last(tmp_path / "m")["a"] > 0.0  # the instrument did apply it
    (entry,) = view.zero.not_safe
    assert entry.role == "m:a" and entry.value is None
    assert "failed after applying" in sentence(entry.reason)
    assert view.zero.state == "failed"
    assert any(w.code == "not-safe" for w in view.waiting)
    assert (
        instruments_.role("gate").output is None
    )  # no longer believed at its old level


def test_a_channel_whose_set_failed_cannot_be_detached_until_zero_reaches_it(
    make_rig, tmp_path
):
    instruments_ = two_rig(make_rig, tmp_path)
    filemeter.set_flags(tmp_path / "m", fail_after=["set_voltage"])
    instruments_.live.walks.set("gate", "0.3")
    instruments_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    assert refusal(instruments_.live.connections.disconnect, "m") == "output-not-zero"
    assert (
        refusal(instruments_.live.connections.remove_instrument, "m")
        == "output-not-zero"
    )
    filemeter.set_flags(tmp_path / "m")
    instruments_.live.zeroing.zero()
    view = instruments_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    assert filemeter.last(tmp_path / "m")["a"] == 0.0
    assert instruments_.role("gate").output == 0.0
    instruments_.live.connections.disconnect("m")  # no longer refused


def test_a_walk_that_fails_before_any_set_does_not_mark_the_channel_lost(
    make_rig, tmp_path
):
    instruments_ = two_rig(make_rig, tmp_path)
    filemeter.set_flags(
        tmp_path / "m", fail=["measure_voltage"]
    )  # the start's read-back
    instruments_.live.walks.set("gate", "0.3")
    view = instruments_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    assert filemeter.voltages(tmp_path / "m") == []  # no set was sent
    assert not view.zero.not_safe


def lose_gate(instruments_, tmp_path):
    """A hand set whose reply fails after the meter applied it: gate level unknown."""
    filemeter.set_flags(tmp_path / "m", fail_after=["set_voltage"])
    instruments_.live.walks.set("gate", "0.3")
    instruments_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    filemeter.set_flags(tmp_path / "m")


def test_stop_brings_a_channel_whose_level_is_not_known_back_to_zero(
    make_rig, tmp_path
):
    instruments_ = two_rig(make_rig, tmp_path)
    lose_gate(instruments_, tmp_path)
    instruments_.live.walks.stop("gate")
    view = instruments_.wait_until(
        lambda v: not v.zero.not_safe and instruments_.role("gate").output == 0.0,
        what="the stop to bring it back",
    )
    assert view.zero.state == "idle"
    assert filemeter.last(tmp_path / "m")["a"] == 0.0


def test_a_limit_cannot_be_removed_or_lowered_on_a_channel_whose_level_is_not_known(
    make_rig, tmp_path
):
    instruments_ = two_rig(make_rig, tmp_path)
    lose_gate(instruments_, tmp_path)
    assert refusal(
        instruments_.live.channels.set_limit, "gate", "max_voltage", None
    ) == ("output-not-zero")
    assert refusal(
        instruments_.live.channels.set_limit, "gate", "max_voltage", "0.1"
    ) == ("below-output")
    assert instruments_.role("gate").limits_state == "set"


# M1: a walk's start is read with the kind's level


ODD = {"odd": Role("probe:odd", {"max_v": 5.0, "max_step": 0.5, "step_delay": 0.0})}


def test_a_set_on_a_kind_whose_level_is_named_unlike_its_setting_walks_in_steps(
    make_rig, tmp_path
):
    instruments_ = probe_rig(make_rig, tmp_path, ODD)
    instruments_.live.walks.set("odd", "2.0")
    instruments_.wait_until(
        lambda v: instruments_.role("odd").output == 2.0, what="the walk"
    )
    assert [s[2] for s in sent(tmp_path)] == [1.5, 2.0]  # from the 1.0 it read
    assert not instruments_.view().problems


def test_zero_on_a_kind_whose_level_is_named_unlike_its_setting_walks_in_steps(
    make_rig, tmp_path
):
    instruments_ = probe_rig(make_rig, tmp_path, ODD)
    instruments_.live.zeroing.zero()
    view = instruments_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    # the run's `safe` then sends zero once more
    assert [s[2] for s in sent(tmp_path)][:2] == [0.5, 0.0]
    assert instruments_.role("odd").output == 0.0


# M3: a kind that cannot be zeroed is never walked to zero

KEEP_ONLY = {
    "osc": Role("probe:ref", {"max_frequency": 1000.0}),
    "dc": Role("probe:aux", STEP_LIMITS),
}


def test_zero_leaves_a_keep_only_kind_where_it_is_and_still_zeroes_the_others(
    make_rig, tmp_path
):
    instruments_ = probe_rig(make_rig, tmp_path, KEEP_ONLY)
    instruments_.live.walks.set("osc", "500")
    instruments_.wait_until(
        lambda v: instruments_.role("osc").output == 500.0, what="osc set"
    )
    instruments_.live.walks.set("dc", "1.0")
    instruments_.wait_until(
        lambda v: instruments_.role("dc").output == 1.0, what="dc set"
    )
    for _ in range(2):
        instruments_.live.zeroing.zero()
        view = instruments_.wait_until(zero_ended, what="the zero to end")
        assert view.zero.state == "idle" and not view.zero.not_safe
        assert instruments_.role("dc").output == 0.0
        assert instruments_.role("osc").output == 500.0
    assert ("ref", "set_frequency", 0.0) not in sent(tmp_path)
    assert ("aux", "set_level", 0.0) in sent(tmp_path)


def test_zero_walks_a_keep_only_kind_that_cannot_be_zero_to_its_floor(
    make_rig, tmp_path
):
    """The SINE OUT only keeps, but 0 is not a level it can have: Zero takes it to its smallest."""
    floored = {"floored": Role("probe:floor", {"max_step": 0.25, "step_delay": 0.0})}
    instruments_ = probe_rig(make_rig, tmp_path, floored)
    instruments_.live.walks.set("floored", "0.5")
    instruments_.wait_until(
        lambda v: instruments_.role("floored").output == 0.5, what="floored set"
    )
    instruments_.live.zeroing.zero()
    view = instruments_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    assert instruments_.role("floored").output == 0.004
    assert sent(tmp_path)[-1] == ("floor", "set_amp", 0.004)


def test_closing_leaves_a_keep_only_kind_where_it_is_and_reports_nothing(
    make_rig, tmp_path
):
    instruments_ = probe_rig(make_rig, tmp_path, KEEP_ONLY)
    instruments_.live.walks.set("osc", "500")
    instruments_.wait_until(
        lambda v: instruments_.role("osc").output == 500.0, what="osc set"
    )
    instruments_.live.walks.set("dc", "1.0")
    instruments_.wait_until(
        lambda v: instruments_.role("dc").output == 1.0, what="dc set"
    )
    assert instruments_.live.close() == ()
    assert ("ref", "set_frequency", 0.0) not in sent(tmp_path)
    assert sent(tmp_path)[-1] == ("aux", "set_level", 0.0)


def test_a_gone_keep_only_channel_is_not_named(make_rig, tmp_path):
    rig = probe_rig(make_rig, tmp_path, KEEP_ONLY)
    support.kill(rig.live.pids()[0])
    rig.wait_until(
        lambda v: any(i.state == "not responding" for i in v.instruments), what="gone"
    )
    named = [entry.role for entry in rig.live.close()]
    assert named and rig.live.channels.target("osc").text not in named
    assert "osc" not in named


# M2: the blocker uses the kind's own zero


def blocker_codes(**role):
    """The codes `experiments.blockers` gives one SourceMeter role with these fields."""
    fields = dict(
        name="gate",
        role="gate",
        index=None,
        channel="a:1",
        missing=None,
        kind="SourceMeter",
        kind_methods=None,
        choices=(),
        accepted=True,
        limits_state="ok",
        kept=None,
        keep_only=False,
        output=None,
        zero=0.0,
        walk=None,
    )
    fields.update(role)
    entry = experiment_entry(roles=[RoleSpec("gate", "SourceMeter", ())])
    view = SimpleNamespace(
        roles=(SimpleNamespace(uses=(("", "gate", None),), **fields),),
        instruments=(SimpleNamespace(name="a", state="connected"),),
        zero=SimpleNamespace(not_safe=(), state="idle"),
        paused=False,
        lent=False,
    )
    return {b.code for b in experiments.blockers(entry, view)}


def test_a_channel_at_its_kinds_own_zero_does_not_block_and_away_from_it_does():
    assert "output-not-zero" not in blocker_codes(zero=1.0, output=1.0)
    assert "output-not-zero" in blocker_codes(zero=1.0, output=0.0)
    assert "output-not-zero" in blocker_codes(zero=0.0, output=0.5)
    assert "output-not-zero" not in blocker_codes(zero=0.0, output=0.0)


def test_a_keep_only_kind_never_blocks_for_its_output():
    assert "output-not-zero" not in blocker_codes(keep_only=True, output=500.0)


# a walk's start read back is checked as the SDK's own walks check it


def read_back(tmp_path, text):
    (tmp_path / "probe").mkdir(exist_ok=True)
    (tmp_path / "probe" / "read_back.json").write_text(text, encoding="utf-8")


def odd_role(**limits):
    return {"odd": Role("probe:odd", limits)}


JUNK = ["9.91e37", "9.9e37", "true", '"1.5"', "NaN", "Infinity", '"abc"']


@pytest.mark.parametrize("text", JUNK)
def test_a_hand_set_from_an_unusable_level_sends_nothing_and_leaves_it_not_safe(
    make_rig, tmp_path, text
):
    instruments_ = probe_rig(
        make_rig, tmp_path, odd_role(max_v=5.0, max_step=0.5, step_delay=0.0)
    )
    read_back(tmp_path, text)
    instruments_.live.walks.set("odd", "2.0")
    view = instruments_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the refusal"
    )
    assert sent(tmp_path) == []
    (entry,) = view.zero.not_safe
    assert entry.role == "probe:odd" and entry.value is None
    assert instruments_.role("odd").output is None


def test_one_zero_brings_a_channel_beyond_its_bound_to_zero_in_steps_and_flags_nothing(
    make_rig, tmp_path
):
    instruments_ = probe_rig(
        make_rig,
        tmp_path,
        odd_role(max_v=0.3, max_step=0.25, step_delay=0.0),  # the driver is at 1.0 V
    )
    instruments_.live.zeroing.zero()
    view = instruments_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    values = [s[2] for s in sent(tmp_path)]
    assert values and values[-1] == 0.0
    start = 1.0
    for value in values:  # the driver's own safe walk, never a jump
        assert abs(value - start) <= 0.25 + 1e-9
        start = value
    assert instruments_.role("odd").output == 0.0
    assert not view.problems


@pytest.mark.parametrize("text", ["9.91e37", "NaN"])
def test_a_zero_from_an_unusable_level_walks_nothing_and_stays_not_safe(
    make_rig, tmp_path, text
):
    instruments_ = probe_rig(
        make_rig, tmp_path, odd_role(max_v=5.0, max_step=0.5, step_delay=0.0)
    )
    read_back(tmp_path, text)
    instruments_.live.zeroing.zero()
    view = instruments_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "failed"
    assert [n.role for n in view.zero.not_safe] == ["probe:odd"]
    # no step of a walk: at most the driver's own last-resort zero, sent once
    assert {s[2] for s in sent(tmp_path)} <= {0.0} and len(sent(tmp_path)) <= 1


def test_a_zero_whose_read_back_after_safe_is_not_zero_ends_failed_and_not_safe(
    make_rig, tmp_path
):
    instruments_ = probe_rig(
        make_rig,
        tmp_path,
        odd_role(max_v=0.3, max_step=0.25, step_delay=0.0),  # the driver is at 1.0 V
    )
    read_back(tmp_path, "1.0")  # the getter keeps saying 1.0 whatever is sent
    instruments_.live.zeroing.zero()
    view = instruments_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "failed"
    assert [n.role for n in view.zero.not_safe] == ["probe:odd"]
    assert instruments_.role("odd").output is None


@pytest.mark.parametrize(
    "limits, target",
    [
        # driver level 1.0 V beyond the bound of 0.5 V; and a walk of 10 million steps
        (dict(max_v=0.5, max_step=0.5, step_delay=0.0), "0.2"),
        (dict(max_v=5.0, max_step=1e-7, step_delay=0.0), "2.0"),
    ],
    ids=["beyond-the-bound", "too-many-steps"],
)
def test_a_set_that_cannot_be_walked_in_steps_is_refused_not_made_a_jump(
    make_rig, tmp_path, limits, target
):
    instruments_ = probe_rig(make_rig, tmp_path, odd_role(**limits))
    instruments_.live.walks.set("odd", target)
    view = instruments_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the refusal"
    )
    assert sent(tmp_path) == []
    assert [n.role for n in view.zero.not_safe] == ["probe:odd"]


def test_a_kept_reference_stays_kept_when_the_channel_is_bound_as_a_lock_in(
    make_rig,
):
    built = make_rig(
        instruments=[roles.lockin()],
        roles=Roles({"ref": Role("lockin1:ref", {})}),
        waits=support.Waits("real"),
        simulated=True,
    ).open()
    built.connected("lockin1")
    live = built.live
    channels = live.channels
    channels.bind_scope(
        "a", {"f": "lockin1:ref"}, [RoleSpec("f", "FrequencySource", ())]
    )
    with channels._lock:
        channels.keep(_Kept("lockin1:ref", "lockin1", "ref", 100.0, "Hz", "r1", False))
        channels.set_out("lockin1:ref", 100.0)
    channels.unbind_scope("a")
    channels.bind_scope("b", {"f": "lockin1:ref"}, [RoleSpec("f", "LockIn", ())])
    assert channels.role_info("lockin1:ref").kind == "LockIn"
    assert channels.kept_for("lockin1:ref").value == 100.0
    assert channels.out_of("lockin1:ref") == 100.0


def test_a_sine_output_whose_set_failed_is_still_brought_to_its_lowest(
    make_rig, tmp_path, monkeypatch
):
    """Kept at a run's end, and yet a zero walks it (to its floor): it is lost, like any output."""
    rig = probe_rig(make_rig, tmp_path, {})
    channels, walks, key = rig.live.channels, rig.live.walks, "probe:floor"
    spec = RoleSpec("floored", "FloorSource")
    channels.bind_scope("page", {"floored": key}, (spec,))
    channels.set_channel_limit("probe", "floor", "max_step", "1")
    channels.set_channel_limit("probe", "floor", "step_delay", "0")
    walks.set(key, "0.5")
    rig.wait_until(lambda v: channels.out_of(key) == 0.5, what="up")
    call = walks.call

    def refuse(a, role, method, *args):
        if method != "_look" and args == (1.0,):
            raise OSError("no reply")
        return call(a, role, method, *args)

    monkeypatch.setattr(walks, "call", refuse)
    walks.set(key, "1.0")
    rig.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    channels.unbind_scope("page")  # another experiment is opened
    channels.release_settled()
    assert rig.live.close(timeout=10.0) == ()
    assert [v for c, _, v in sent(tmp_path) if c == "floor"][-1] == 0.004


def test_a_reclaimed_keep_only_channel_does_not_stay_not_safe(make_rig, tmp_path):
    """No zero acts on it: kept at a level not known, as after a reconnect."""
    rig = probe_rig(
        make_rig,
        tmp_path,
        {
            "osc": support.Role("probe:ref", {}),
            "dc": support.Role("probe:aux", {"max_step": 1.0, "step_delay": 0.0}),
        },
    )
    rig.wait_until(lambda v: rig.role("dc").readings[0].value is not None)
    rig.live.loans.lend(["osc", "dc"]).expect("r1")
    rig.live.loans.reclaim("abandoned")
    assert [n.role for n in rig.view().zero.not_safe] == ["probe:aux"]
    assert rig.role("osc").kept == (None, "Hz")
    rig.live.zeroing.zero()
    assert rig.wait_until(zero_ended, what="zero").zero.not_safe == ()


def test_a_run_ended_not_safe_leaves_no_keep_only_channel_not_safe(make_rig, tmp_path):
    rig = probe_rig(make_rig, tmp_path, {"osc": support.Role("probe:ref", {})})
    loan = rig.live.loans.lend(["osc"])
    loan.give_back(None, not_safe_unknown=["probe"])
    assert rig.view().zero.not_safe == ()
    assert rig.role("osc").kept == (None, "Hz")


def test_a_safe_that_fails_names_no_channel_no_zero_acts_on(
    make_rig, tmp_path, monkeypatch
):
    rig = probe_rig(
        make_rig,
        tmp_path,
        {
            "osc": support.Role("probe:ref", {}),
            "dc": support.Role("probe:aux", {"max_step": 1.0, "step_delay": 0.0}),
        },
    )
    rig.wait_until(lambda v: rig.role("dc").readings[0].value is not None)
    real = Instruments.ask

    def ask(instruments, name, message, **more):
        if isinstance(message, Safe):
            raise RuntimeError("no answer")
        return real(instruments, name, message, **more)

    monkeypatch.setattr(Instruments, "ask", ask)
    rig.live.zeroing.zero()
    view = rig.wait_until(zero_ended, what="zero")
    assert [n.role for n in view.zero.not_safe] == ["probe:aux"]
