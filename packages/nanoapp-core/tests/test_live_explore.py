"""What the exploratory test asked of the core: a bound on `step_delay`, how long a walk or a
zero will still take, and one address for one instrument."""

import importlib.util
import sys
from pathlib import Path

import pytest
from nanoapp_core import bench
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
READ = support.READ


def refused(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code, caught.value.detail


def files(rig):
    return tuple(
        p.read_bytes() if p.exists() else None
        for p in (rig.instruments_path, rig.bench_path)
    )


def slow(delay=4.0):
    return {"max_voltage": 10.0, "max_step": 0.5, "step_delay": delay}


def bench_on_m1(make_rig, tmp_path, delay=4.0, **kwargs):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", slow(delay)), drain=("m1:b", slow(delay))),
        **kwargs,
    ).open()
    rig.connected("m1")
    return rig


def move_clock(rig, seconds):
    with rig.clock_lock:
        rig.now += seconds


# A.1: step_delay has an upper bound of 60 seconds


@pytest.mark.parametrize("text", ["60", "60.0", "0", "59,9"])
def test_a_delay_up_to_the_bound_is_accepted(make_rig, tmp_path, text):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set_limit("gate", "step_delay", text)
    saved = bench.load_project(rig.bench_path).roles["gate"].limits["step_delay"]
    assert saved == float(text.replace(",", "."))


@pytest.mark.parametrize("text", ["60.5", "61", "1e3", "100000"])
def test_a_delay_over_the_bound_is_refused_with_the_bound_and_nothing_is_saved(
    make_rig, tmp_path, text
):
    rig = bench_on_m1(make_rig, tmp_path)
    before = files(rig)
    code, detail = refused(rig.live.set_limit, "gate", "step_delay", text)
    assert (code, detail) == ("invalid", ("too-large", 60.0))
    assert files(rig) == before


def test_no_other_limit_has_an_upper_bound(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set_limit("gate", "max_voltage", "5000")
    rig.live.set_limit("gate", "max_step", "5000")
    limits = bench.load_project(rig.bench_path).roles["gate"].limits
    assert limits["max_voltage"] == 5000.0 and limits["max_step"] == 5000.0


def too_slow(tmp_path, make_rig, **kwargs):
    """A project file that already holds a step delay of 100 s on `gate`."""
    return make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", slow(100.0)), drain=("m1:b", slow(1.0))),
        **kwargs,
    )


def test_a_file_with_a_larger_delay_loads_and_shows_the_limit_with_an_error(
    make_rig, tmp_path
):
    rig = too_slow(tmp_path, make_rig).open()
    gate = rig.role("gate")
    shown = {limit.name: limit for limit in gate.limits}
    assert shown["step_delay"].value == 100.0
    assert shown["step_delay"].error == "too-large"
    assert shown["max_voltage"].error is None and shown["max_step"].error is None
    assert rig.role("drain").limits_state == "set"
    assert all(limit.error is None for limit in rig.role("drain").limits)


def test_a_larger_delay_counts_as_limits_incomplete_and_the_bench_is_not_ready(
    make_rig, tmp_path
):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    gate = rig.role("gate")
    assert gate.limits_state == "incomplete" and not gate.accepted
    reasons = [(r.code, r.detail) for r in rig.view().waiting]
    assert ("limits-incomplete", "gate") in reasons
    assert not rig.view().ready


def test_a_larger_delay_cannot_be_accepted_away_and_the_role_cannot_be_set(
    make_rig, tmp_path
):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    assert refused(rig.live.warn, "gate")[0] == "invalid"
    assert refused(rig.live.accept, "gate")[0] in ("not-warned", "invalid")
    assert refused(rig.live.set, "gate", "1") == ("no-limits", "gate")
    assert rig.role("gate").can_set is False
    assert rig.voltages("m1") == []


def test_a_larger_delay_is_never_sent_to_a_driver(make_rig, tmp_path):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    rig.wait_until(
        lambda v: rig.role("drain").readings[0].value is not None,
        what="the drain channel is followed",
    )
    bindings = rig.live._channels.bindings("m1")  # what the driver is told
    assert set(bindings) == {"drain"}
    assert rig.role("gate").readings[0].value is None  # no run for it, no readings


def test_correcting_the_delay_frees_the_role(make_rig, tmp_path):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    rig.live.set_limit("gate", "step_delay", "2")
    gate = rig.role("gate")
    assert gate.limits_state == "set"
    assert all(limit.error is None for limit in gate.limits)
    rig.wait_until(lambda v: rig.role("gate").can_set, what="gate can be set")


def test_another_limit_can_be_edited_while_the_delay_is_too_large(make_rig, tmp_path):
    rig = too_slow(tmp_path, make_rig).open()
    rig.live.set_limit("gate", "max_voltage", "4")
    saved = bench.load_project(rig.bench_path).roles["gate"].limits
    assert saved["max_voltage"] == 4.0 and saved["step_delay"] == 100.0
    assert rig.role("gate").limits_state == "incomplete"


# A.2: how long a walk or a zero will still take, at most


def test_a_walk_says_how_long_it_will_still_take(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    assert rig.role("gate").walk is None
    rig.waits.hold(1)
    rig.live.set("gate", "2")  # four steps of 0.5 V, 4 s apart
    rig.waits.wait_for_steps(1)
    walk = rig.role("gate").walk
    assert walk.state == "walking" and walk.target == 2.0
    assert walk.remaining_seconds == 12.0  # 4 s to the next step, then two more delays
    assert rig.role("drain").walk is None
    move_clock(rig, 3.0)
    assert rig.role("gate").walk.remaining_seconds == 9.0
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the walk ends")


def test_a_walk_with_a_zero_delay_has_nothing_left_to_wait_for(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path, delay=0.0)
    rig.live.set("gate", "2")
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the walk ends")


def test_a_zero_says_how_long_it_will_still_take(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    assert rig.view().zero.remaining_seconds is None
    rig.live.set("gate", "2")
    rig.wait_until(
        lambda v: rig.role("gate").walk is None and rig.role("gate").output == 2.0,
        what="the walk ends",
    )
    assert rig.view().zero.remaining_seconds is None
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    view = rig.view()
    assert view.zero.state == "running"
    # the delay since the walk's last step is not over: the first step of the zero waits
    # 4 s, and four steps (2.0 down to 0.0) follow, the zero waiting out the last delay
    assert view.zero.remaining_seconds == 20.0
    walk = rig.role("gate").walk
    assert walk.state == "stopping" and walk.remaining_seconds == 16.0
    move_clock(rig, 4.0)
    assert rig.view().zero.remaining_seconds == 16.0
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero ends")
    assert rig.view().zero.remaining_seconds is None
    assert rig.role("gate").output == 0.0


def test_a_zero_over_several_channels_says_the_longest(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path, delay=1.0)
    rig.live.set("gate", "1")  # two steps
    rig.live.set("drain", "2")  # four steps
    rig.wait_until(
        lambda v: rig.role("gate").output == 1.0 and rig.role("drain").output == 2.0,
        what="both walks end",
    )
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    left = rig.view().zero.remaining_seconds
    assert left is not None and 1.0 < left <= 5.0
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero ends")


# B: one address, one instrument


def two_meters(make_rig, tmp_path):
    return make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(),
    ).open()


@pytest.mark.parametrize("suffix", ["", "  ", "\t"])
def test_add_instrument_refuses_an_address_another_one_has(make_rig, tmp_path, suffix):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    taken = str(tmp_path / "m1") + suffix
    assert refused(
        rig.live.add_instrument, "new", "file-source-meter", f" {taken}"
    ) == (
        "address-in-use",
        "m1",
    )
    assert files(rig) == before
    assert [i.name for i in rig.view().instruments] == ["m1", "m2"]


def test_add_instrument_allows_the_same_address_under_another_driver(
    make_rig, tmp_path
):
    rig = make_rig(simulated=True).open()
    rig.live.add_instrument("sim1", "sim-source-meter", "SIM::1")
    assert refused(rig.live.add_instrument, "sim2", "sim-source-meter", "SIM::1") == (
        "address-in-use",
        "sim1",
    )
    rig.live.add_instrument("m1", "file-source-meter", "SIM::1")  # another driver
    assert rig.instrument_view("m1").address == "SIM::1"


def test_a_hidden_simulated_instrument_holds_its_address_too(make_rig, tmp_path):
    sim = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), sim],
        roles=project(),
        simulated=False,
    ).open()
    assert [i.name for i in rig.view().instruments] == ["m1"]
    # the simulated driver is refused first while they are off, and nothing leaks
    assert refused(rig.live.add_instrument, "x", "sim-source-meter", "SIM::1")[0] == (
        "unknown-driver"
    )
    # and the check itself looks at the whole file, shown or not
    rig.live.add_instrument("x", "file-source-meter", "SIM::1")
    assert rig.instrument_view("x").address == "SIM::1"


def test_set_address_refuses_an_address_another_one_has(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    assert refused(rig.live.set_address, "m2", f"  {tmp_path / 'm1'} ") == (
        "address-in-use",
        "m1",
    )
    assert files(rig) == before
    assert rig.instrument_view("m2").address == str(tmp_path / "m2")


def test_set_address_to_its_own_address_is_still_nothing(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    rig.live.set_address("m1", str(tmp_path / "m1"))
    assert files(rig) == before


def test_set_address_to_a_free_address_still_works(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    rig.live.set_address("m2", str(tmp_path / "elsewhere"))
    assert rig.instrument_view("m2").address == str(tmp_path / "elsewhere")
    # and the address m2 left is free again
    rig.live.add_instrument("m3", "file-source-meter", str(tmp_path / "m2"))
    assert rig.instrument_view("m3").address == str(tmp_path / "m2")
