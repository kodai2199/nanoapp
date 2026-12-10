"""The live bench's walks, Zero and the not-zero blocker, by what a driver declares (D11):
a set that fails leaves the level unknown, a walk starts from the kind's own `level`, a
kind that only holds is never walked to zero, a kind's own zero decides the blocker.
Real workers: file meters (`plugins/file-source-meter`) and `plugins/kindprobe`."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from nanoapp_core import bench, experiments
from nanoapp_core.errors import BenchRefused
from nanoapp_sdk.tooling.manifest import RoleSpec

from tests.entry_support import experiment_entry

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rig = _load("live_walks_kept_rig", HERE / "kept_rig.py")
make_rig, token = rig.make_rig, rig.token
until, filemeter, support = rig.until, rig.filemeter, rig.support

STEP_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


def refusal(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code


def sent(tmp_path):
    return [
        tuple(line) for line in support.read_lines(tmp_path / "probe" / "sets.jsonl")
    ]


def probe_rig(make_rig, tmp_path, roles, **kwargs):
    """The kind probe on a live bench: its channels are the roles' (`ref`, `aux`, `odd`)."""
    probe = bench.Instrument(
        "probe",
        "kindprobe",
        str(tmp_path / "probe"),
        {},
        {},
        check_every=0.0,
        connect_timeout=5.0,
        call_timeout=5.0,
    )
    built = make_rig(
        instruments=[probe],
        roles=bench.ProjectBench(roles),
        waits=support.Waits("real"),
        simulated=True,
        **kwargs,
    ).open()
    built.connected("probe")
    return built


def zero_ended(view):
    return view.zero.state != "running"


# H3: a set that raises leaves the level unknown


def test_a_set_that_fails_after_the_instrument_applied_it_leaves_the_channel_not_safe(
    make_rig, tmp_path
):
    bench_ = rig.two_rig(make_rig, tmp_path)
    filemeter.set_flags(tmp_path / "m", fail_after=["set_voltage"])
    bench_.live.set("gate", "0.3")
    view = bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    assert filemeter.last(tmp_path / "m")["a"] > 0.0  # the instrument did apply it
    (entry,) = view.zero.not_safe
    assert entry.role == "gate" and entry.value is None
    assert "failed after applying" in entry.reason
    assert view.zero.state == "failed"
    assert any(w.code == "not-safe" for w in view.waiting)
    assert bench_.role("gate").output is None  # no longer believed at its old level


def test_a_channel_whose_set_failed_cannot_be_detached_until_zero_reaches_it(
    make_rig, tmp_path
):
    bench_ = rig.two_rig(make_rig, tmp_path)
    filemeter.set_flags(tmp_path / "m", fail_after=["set_voltage"])
    bench_.live.set("gate", "0.3")
    bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    assert refusal(bench_.live.disconnect, "m") == "output-not-zero"
    assert refusal(bench_.live.remove_instrument, "m") == "output-not-zero"
    filemeter.set_flags(tmp_path / "m")
    bench_.live.zero()
    view = bench_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    assert filemeter.last(tmp_path / "m")["a"] == 0.0
    assert bench_.role("gate").output == 0.0
    bench_.live.disconnect("m")  # no longer refused


def test_a_walk_that_fails_before_any_set_does_not_mark_the_channel_lost(
    make_rig, tmp_path
):
    bench_ = rig.two_rig(make_rig, tmp_path)
    filemeter.set_flags(
        tmp_path / "m", fail=["measure_voltage"]
    )  # the start's read-back
    bench_.live.set("gate", "0.3")
    view = bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    assert filemeter.voltages(tmp_path / "m") == []  # no set was sent
    assert not view.zero.not_safe


def lose_gate(bench_, tmp_path):
    """A hand set whose reply fails after the meter applied it: gate level unknown."""
    filemeter.set_flags(tmp_path / "m", fail_after=["set_voltage"])
    bench_.live.set("gate", "0.3")
    bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the failure"
    )
    filemeter.set_flags(tmp_path / "m")


def test_stop_brings_a_channel_whose_level_is_not_known_back_to_zero(
    make_rig, tmp_path
):
    bench_ = rig.two_rig(make_rig, tmp_path)
    lose_gate(bench_, tmp_path)
    bench_.live.stop("gate")
    view = bench_.wait_until(
        lambda v: not v.zero.not_safe and bench_.role("gate").output == 0.0,
        what="the stop to bring it back",
    )
    assert view.zero.state == "idle"
    assert filemeter.last(tmp_path / "m")["a"] == 0.0


def test_a_limit_cannot_be_removed_or_lowered_on_a_channel_whose_level_is_not_known(
    make_rig, tmp_path
):
    bench_ = rig.two_rig(make_rig, tmp_path)
    lose_gate(bench_, tmp_path)
    assert refusal(bench_.live.set_limit, "gate", "max_voltage", None) == (
        "output-not-zero"
    )
    assert refusal(bench_.live.set_limit, "gate", "max_voltage", "0.1") == (
        "below-output"
    )
    assert bench_.role("gate").limits_state == "set"


# M1: a walk's start is read with the kind's level


ODD = {
    "odd": bench.ProjectRole(
        "probe:odd", {"max_v": 5.0, "max_step": 0.5, "step_delay": 0.0}
    )
}


def test_a_set_on_a_kind_whose_level_is_named_unlike_its_setting_walks_in_steps(
    make_rig, tmp_path
):
    bench_ = probe_rig(make_rig, tmp_path, ODD)
    bench_.live.set("odd", "2.0")
    bench_.wait_until(lambda v: bench_.role("odd").output == 2.0, what="the walk")
    assert [s[2] for s in sent(tmp_path)] == [1.5, 2.0]  # from the 1.0 it read
    assert not bench_.view().problems


def test_zero_on_a_kind_whose_level_is_named_unlike_its_setting_walks_in_steps(
    make_rig, tmp_path
):
    bench_ = probe_rig(make_rig, tmp_path, ODD)
    bench_.live.zero()
    view = bench_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    # the run's `safe` then sends zero once more
    assert [s[2] for s in sent(tmp_path)][:2] == [0.5, 0.0]
    assert bench_.role("odd").output == 0.0


# M3: a kind that cannot be zeroed is never walked to zero

HOLD = {
    "osc": bench.ProjectRole("probe:ref", {"max_frequency": 1000.0}),
    "dc": bench.ProjectRole("probe:aux", STEP_LIMITS),
}


def test_zero_leaves_a_keep_only_kind_where_it_is_and_still_zeroes_the_others(
    make_rig, tmp_path
):
    bench_ = probe_rig(make_rig, tmp_path, HOLD)
    bench_.live.set("osc", "500")
    bench_.wait_until(lambda v: bench_.role("osc").output == 500.0, what="osc set")
    bench_.live.set("dc", "1.0")
    bench_.wait_until(lambda v: bench_.role("dc").output == 1.0, what="dc set")
    for _ in range(2):
        bench_.live.zero()
        view = bench_.wait_until(zero_ended, what="the zero to end")
        assert view.zero.state == "idle" and not view.zero.not_safe
        assert bench_.role("dc").output == 0.0
        assert bench_.role("osc").output == 500.0
    assert ("ref", "set_frequency", 0.0) not in sent(tmp_path)
    assert ("aux", "set_level", 0.0) in sent(tmp_path)


def test_closing_leaves_a_keep_only_kind_where_it_is_and_reports_nothing(
    make_rig, tmp_path
):
    bench_ = probe_rig(make_rig, tmp_path, HOLD)
    bench_.live.set("osc", "500")
    bench_.wait_until(lambda v: bench_.role("osc").output == 500.0, what="osc set")
    bench_.live.set("dc", "1.0")
    bench_.wait_until(lambda v: bench_.role("dc").output == 1.0, what="dc set")
    assert bench_.live.close() == ()
    assert ("ref", "set_frequency", 0.0) not in sent(tmp_path)
    assert sent(tmp_path)[-1] == ("aux", "set_level", 0.0)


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
        roles=(SimpleNamespace(**fields),),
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
    return {"odd": bench.ProjectRole("probe:odd", limits)}


JUNK = ["9.91e37", "9.9e37", "true", '"1.5"', "NaN", "Infinity", '"abc"']


@pytest.mark.parametrize("text", JUNK)
def test_a_hand_set_from_an_unusable_level_sends_nothing_and_leaves_it_not_safe(
    make_rig, tmp_path, text
):
    bench_ = probe_rig(
        make_rig, tmp_path, odd_role(max_v=5.0, max_step=0.5, step_delay=0.0)
    )
    read_back(tmp_path, text)
    bench_.live.set("odd", "2.0")
    view = bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the refusal"
    )
    assert sent(tmp_path) == []
    (entry,) = view.zero.not_safe
    assert entry.role == "odd" and entry.value is None
    assert bench_.role("odd").output is None


def test_a_hand_set_from_a_level_beyond_the_bound_is_refused(make_rig, tmp_path):
    bench_ = probe_rig(
        make_rig,
        tmp_path,
        odd_role(max_v=0.5, max_step=0.5, step_delay=0.0),  # the driver is at 1.0 V
    )
    bench_.live.set("odd", "0.2")
    view = bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the refusal"
    )
    assert sent(tmp_path) == []
    assert [n.role for n in view.zero.not_safe] == ["odd"]


def test_one_zero_brings_a_channel_beyond_its_bound_to_zero_in_steps_and_flags_nothing(
    make_rig, tmp_path
):
    bench_ = probe_rig(
        make_rig,
        tmp_path,
        odd_role(max_v=0.3, max_step=0.25, step_delay=0.0),  # the driver is at 1.0 V
    )
    bench_.live.zero()
    view = bench_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "idle" and not view.zero.not_safe
    values = [s[2] for s in sent(tmp_path)]
    assert values and values[-1] == 0.0
    start = 1.0
    for value in values:  # the driver's own safe walk, never a jump
        assert abs(value - start) <= 0.25 + 1e-9
        start = value
    assert bench_.role("odd").output == 0.0
    assert not view.problems


@pytest.mark.parametrize("text", ["9.91e37", "NaN"])
def test_a_zero_from_an_unusable_level_walks_nothing_and_stays_not_safe(
    make_rig, tmp_path, text
):
    bench_ = probe_rig(
        make_rig, tmp_path, odd_role(max_v=5.0, max_step=0.5, step_delay=0.0)
    )
    read_back(tmp_path, text)
    bench_.live.zero()
    view = bench_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "failed"
    assert [n.role for n in view.zero.not_safe] == ["odd"]
    # no step of a walk: at most the driver's own last-resort zero, sent once
    assert {s[2] for s in sent(tmp_path)} <= {0.0} and len(sent(tmp_path)) <= 1


def test_a_walk_of_too_many_steps_is_refused_not_shortened_into_a_jump(
    make_rig, tmp_path
):
    bench_ = probe_rig(
        make_rig, tmp_path, odd_role(max_v=5.0, max_step=1e-5, step_delay=0.0)
    )
    bench_.live.set("odd", "2.0")  # from 1.0 V: 100000 steps
    view = bench_.wait_until(
        lambda v: any(p.code == "set-failed" for p in v.problems), what="the refusal"
    )
    assert sent(tmp_path) == []
    assert [n.role for n in view.zero.not_safe] == ["odd"]


@pytest.mark.parametrize("junk", [9.91e37, float("nan"), float("inf"), True, "1.5"])
@pytest.mark.parametrize("max_step", [0.5, None])
def test_the_core_itself_plans_no_walk_from_an_unusable_level(junk, max_step):
    """The worker checks a level as well, but the core must not plan from junk."""
    from nanoapp_core.live import LiveBench
    from nanoapp_core.live.bench import _Walk
    from nanoapp_sdk.errors import LimitError
    from nanoapp_sdk.tooling.manifest import KindSpec

    kind = KindSpec(
        "SM",
        methods=("set_v", "get_v"),
        limits=("max_v",),
        readings=(("v", "V", "get_v"),),
        setting=("voltage", "V", "set_v"),
        level="get_v",
        bound="max_v",
    )
    calls, lost = [], []
    fake = SimpleNamespace(
        _call=lambda a, r, m, *args: calls.append((m, *args)) or junk,
        _lose_unknown=lambda a, r, e: lost.append(r),
    )
    agent = SimpleNamespace(last_set={}, due={})
    walk = _Walk(2.0, "walking", {"max_step": max_step} if max_step else {})
    with pytest.raises(LimitError):
        LiveBench._step(fake, agent, "odd", walk, kind)
    assert calls == [("get_v",)] and lost == ["odd"]  # read, never set


def test_a_zero_whose_read_back_after_safe_is_not_zero_ends_failed_and_not_safe(
    make_rig, tmp_path
):
    bench_ = probe_rig(
        make_rig,
        tmp_path,
        odd_role(max_v=0.3, max_step=0.25, step_delay=0.0),  # the driver is at 1.0 V
    )
    read_back(tmp_path, "1.0")  # the getter keeps saying 1.0 whatever is sent
    bench_.live.zero()
    view = bench_.wait_until(zero_ended, what="the zero to end")
    assert view.zero.state == "failed"
    assert [n.role for n in view.zero.not_safe] == ["odd"]
    assert bench_.role("odd").output is None
