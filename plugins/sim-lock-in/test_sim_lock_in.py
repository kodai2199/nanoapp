import math
from pathlib import Path

import pytest
from nanoapp_sdk import LimitError, Param, experiment, testing
from nanoapp_sdk.manifest import read_table

from sim_lock_in import (
    DCSource,
    FrequencySource,
    LockIn,
    Multimeter,
    SimLockIn,
    SineOutput,
    Voltmeter,
)

HERE = Path(__file__).parent
FAST = {"max_step": 1.0, "step_delay": 0}
TIME_CONSTANTS = [float(f"{m}e{e}") for e in range(-5, 5) for m in (1, 3)]


@experiment(
    name="Tiny",
    columns={"level": "V", "x": "V", "y": "V", "r": "V", "phase": "deg"},
)
def tiny(
    run,
    src: DCSource,
    lock: LockIn,
    harmonic: int = Param(1, min=1),
):
    lock.set_reference(harmonic)
    lock.set_filter(0.1, 12)
    for level in run.sweep(0.0, 1.0, 0.5):
        src.set_level(level)
        x, y = lock.read_xy()
        run.emit(
            level=level,
            x=x,
            y=y,
            r=math.hypot(x, y),
            phase=math.degrees(math.atan2(y, x)),
        )


@experiment(name="Pitch", columns={"hz": "Hz"})
def pitch(run, lock: LockIn):
    lock.set_frequency(5000.0)
    run.emit(hz=lock.frequency())


@experiment(name="Meter", columns={"v": "V"})
def meter(run, src: DCSource, volts: Voltmeter):
    src.set_level(0.5)
    run.emit(v=volts.read_voltage())


def lock_in(seed=1, **kwargs):
    sim = SimLockIn(**kwargs)
    sim.connect(f"SIM830::{seed}")
    return sim


def expected(level, frequency=1000.0, harmonic=1):
    ratio = frequency / 10_000.0
    r = 1e-3 * level / math.sqrt(1 + ratio**2) / harmonic
    phase = -math.degrees(math.atan(ratio))
    return {
        "x": r * math.cos(math.radians(phase)),
        "y": r * math.sin(math.radians(phase)),
        "r": r,
        "phase": phase,
    }


def roles(sim, source="aux1"):
    return {"src": (sim, source), "lock": (sim, "ref")}


def declared():
    return read_table(HERE)["declared"][0]


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_manifest_declares_the_kinds_and_the_channels():
    block = declared()
    assert [k["name"] for k in block["kinds"]] == [
        "LockIn",
        "FrequencySource",
        "SineOutput",
        "DCSource",
        "Voltmeter",
        "Multimeter",
    ]
    channels = {c["name"]: c["kinds"] for c in block["channels"]}
    assert list(channels) == [
        "ref", "sine", "aux1", "aux2", "aux3", "aux4",
        "in1", "in2", "in3", "in4", "in",
    ]  # fmt: skip
    assert channels["ref"] == ["LockIn", "FrequencySource"]
    assert channels["sine"] == ["SineOutput"]
    assert channels["aux3"] == ["DCSource"] and channels["in4"] == ["Voltmeter"]
    assert channels["in"] == ["Multimeter"]
    assert block["simulated"] is True and block["discover"] is True


def test_kinds_match_the_sr830():
    ours = {k["name"]: k for k in declared()["kinds"]}
    for plugin, names in (("sr830", None), ("hp34401a", ["Multimeter"])):
        theirs = read_table(HERE.parent / plugin)["declared"][0]["kinds"]
        for kind in theirs:
            if names is None or kind["name"] in names:
                assert ours[kind["name"]] == kind, kind["name"]
    assert "read_x" not in ours["LockIn"]["methods"]


def test_the_reads_follow_the_model_and_the_walk_obeys_max_step():
    sim = lock_in(noise=0)
    result = testing.start(
        tiny, roles=roles(sim), limits={**FAST, "max_step": 0.25}
    ).wait()
    assert result.state == "done", result.error
    assert [p["level"] for p in result.points] == [0.0, 0.5, 1.0]
    for point in result.points:
        for key, value in expected(point["level"]).items():
            if key != "phase" or point["level"]:  # no signal, no phase
                assert point[key] == pytest.approx(value, abs=1e-12)
    assert sim.level("aux1") == 0.0  # zero walked back, default at_end


def test_the_walk_goes_in_steps_of_max_step():
    sim = lock_in(noise=0)
    seen = []
    original = sim.set_level
    sim.set_level = lambda channel, volts: (
        seen.append(volts),
        original(channel, volts),
    )
    testing.start(
        tiny, roles=roles(sim), limits={"max_step": 0.25, "step_delay": 0}
    ).wait()
    assert len(seen) > 5
    assert max(abs(b - a) for a, b in zip(seen, seen[1:])) <= 0.25 + 1e-9


def test_frequency_and_harmonic_enter_the_model():
    sim = lock_in(noise=0)
    sim.set_frequency("ref", 10_000.0)
    result = testing.start(
        tiny,
        params={"harmonic": 2},
        roles=roles(sim),
        limits=FAST,
    ).wait()
    last = result.points[-1]
    for key, value in expected(1.0, 10_000.0, 2).items():
        assert last[key] == pytest.approx(value, abs=1e-12)
    assert last["phase"] == pytest.approx(-45.0)


def test_the_sine_output_drives_the_signal_above_its_floor():
    sim = lock_in(noise=0)
    assert sim.read_xy("ref") == [0.0, 0.0]
    sim.set_amplitude("sine", 0.104)
    r = math.hypot(*sim.read_xy("ref"))
    assert r == pytest.approx(1e-3 * 0.1 / math.sqrt(1.01))


def test_the_same_seed_gives_the_same_numbers_and_another_does_not():
    def numbers(seed):
        sim = lock_in(seed)
        result = testing.start(tiny, roles=roles(sim, "aux2"), limits=FAST).wait()
        return [p["r"] for p in result.points]

    assert numbers(2) == numbers(2)
    assert numbers(2) != numbers(3)


def test_a_current_input_reads_amperes():
    sim = lock_in(noise=0)
    sim.set_level("aux1", 1.0)
    volts = sim.read_xy("ref")
    assert sim.input("ref") == "A"
    sim.set_input("ref", "A-B")
    assert sim.read_xy("ref") == volts
    sim.set_input("ref", "I 1M")
    assert sim.input("ref") == "I 1M"
    assert sim.read_xy("ref") == pytest.approx([v / 1e6 for v in volts])
    sim.set_input("ref", "I 100M")
    assert sim.read_xy("ref") == pytest.approx([v / 1e8 for v in volts])


def test_an_unknown_input_is_refused_and_changes_nothing():
    sim = lock_in()
    with pytest.raises(LimitError, match="I 100M"):
        sim.set_input("ref", "B")
    assert sim.input("ref") == "A"


def test_the_filter_takes_the_srs_time_constants_and_slopes():
    sim = lock_in()
    for seconds in TIME_CONSTANTS:
        sim.set_filter("ref", seconds, 24)
    sim.set_filter("ref", 0.3, 6)
    state = sim.state("ref")
    assert (state["time_constant"], state["slope"]) == (0.3, 6)
    for seconds, slope in ((0.02, 12), (0.0, 12), (0.1, 7), (True, 12)):
        with pytest.raises(LimitError):
            sim.set_filter("ref", seconds, slope)
    assert (sim.state("ref")["time_constant"], sim.state("ref")["slope"]) == (0.3, 6)


def test_the_state_reports_the_front_panel():
    sim = lock_in()
    sim.set_level("aux2", 0.5)
    sim.set_reference("ref", 3)
    assert sim.state("ref") == {
        "frequency": 1000.0,
        "harmonic": 3,
        "input": "A",
        "time_constant": 0.1,
        "slope": 12,
        "sine": 0.004,
        "aux1": 0.0,
        "aux2": 0.5,
        "aux3": 0.0,
        "aux4": 0.0,
    }


def test_overloads_name_the_parts_that_are_over():
    sim = lock_in()
    assert sim.overloads("ref") == []
    sim.overloaded = ("input", "output")
    assert sim.overloads("ref") == ["input", "output"]


def test_an_input_reads_its_output_with_a_gain_and_an_offset():
    sim = lock_in(noise=0)
    result = testing.start(
        meter, roles={"src": (sim, "aux2"), "volts": (sim, "in2")}, limits=FAST
    ).wait()
    assert result.points[0]["v"] == pytest.approx(0.98 * 0.5 + 1e-3)


def test_each_channel_plays_only_its_own_kinds():
    sim = lock_in()
    with pytest.raises(Exception, match="in1"):
        testing.start(meter, roles={"src": (sim, "in1"), "volts": (sim, "in2")}).wait()
    with pytest.raises(Exception, match="aux2"):
        testing.start(
            meter, roles={"src": (sim, "aux1"), "volts": (sim, "aux2")}
        ).wait()


def test_a_dc_source_kept_is_reported_and_left_where_it_is():
    sim = lock_in(noise=0)
    result = testing.start(
        meter,
        roles={"src": (sim, "aux1"), "volts": (sim, "in1")},
        at_end={"src": "keep"},
        limits=FAST,
    ).wait()
    assert result.kept == {"src": {"value": 0.5, "unit": "V"}}
    assert sim.level("aux1") == 0.5


def test_a_lock_in_is_only_ever_kept():
    sim = lock_in(noise=0)
    result = testing.start(tiny, roles=roles(sim), limits=FAST).wait()
    assert result.kept == {"lock": {"value": 1000.0, "unit": "Hz"}}  # its frequency
    with pytest.raises(Exception, match="lock"):
        testing.start(tiny, roles=roles(sim), at_end={"lock": "zero"}).wait()


def test_a_limit_stops_a_level_before_the_driver():
    sim = lock_in()
    result = testing.start(
        meter,
        roles={"src": (sim, "aux1"), "volts": (sim, "in1")},
        limits={"max_level": 0.1},
    ).wait()
    assert result.state == "failed" and "max_level" in result.error.message
    assert sim.level("aux1") == 0.0


def test_the_driver_refuses_what_the_instrument_could_not_take():
    sim = lock_in()
    for call in (
        lambda: sim.set_level("aux1", 11.0),
        lambda: sim.set_frequency("ref", 200_000.0),
        lambda: sim.set_reference("ref", 0),
        lambda: sim.set_amplitude("sine", 10.0),
        lambda: sim.set_amplitude("sine", 0.003),
    ):
        with pytest.raises(LimitError):
            call()


def test_the_sine_floor_is_four_millivolts():
    sim = lock_in()
    assert SineOutput.zero == 0.004 and sim.amplitude("sine") == 0.004
    sim.set_amplitude("sine", 0.004)
    sim.set_amplitude("sine", 5.0)
    assert sim.amplitude("sine") == 5.0


def test_connect_answers_four_addresses_and_refuses_the_rest():
    for n in range(1, 5):
        SimLockIn().connect(f"SIM830::{n}")
    with pytest.raises(ConnectionError, match="SIM830::5"):
        SimLockIn().connect("SIM830::5")
    with pytest.raises(ConnectionError):
        SimLockIn().connect(None)


def test_discover_offers_two_simulated_lock_ins_without_a_connection():
    assert [a for a, _ in SimLockIn().discover()] == ["SIM830::1", "SIM830::2"]


def test_a_refused_reference_changes_nothing():
    sim = lock_in()
    before = (sim.frequency("ref"), sim.state("ref")["harmonic"])
    for call in (
        lambda: sim.set_reference("ref", 0),
        lambda: sim.set_reference("ref", True),
        lambda: sim.set_reference("ref", 20000),
        lambda: sim.set_frequency("ref", 200_000.0),
    ):
        with pytest.raises(LimitError):
            call()
    assert (sim.frequency("ref"), sim.state("ref")["harmonic"]) == before
    sim.set_reference("ref", 3)
    assert sim.state("ref")["harmonic"] == 3


def test_harmonic_times_frequency_stays_in_the_detection_range():
    sim = lock_in()
    sim.set_frequency("ref", 50_000.0)
    with pytest.raises(LimitError, match="102000"):
        sim.set_reference("ref", 3)
    sim.set_reference("ref", 2)
    with pytest.raises(LimitError, match="102000"):
        sim.set_frequency("ref", 60_000.0)
    assert sim.frequency("ref") == 50_000.0


def test_a_bool_is_not_a_level_or_a_frequency():
    sim = lock_in()
    for call in (
        lambda: sim.set_level("aux1", True),
        lambda: sim.set_frequency("ref", True),
        lambda: sim.set_amplitude("sine", True),
    ):
        with pytest.raises(LimitError):
            call()
    assert sim.level("aux1") == 0.0 and sim.frequency("ref") == 1000.0


def test_every_reading_limit_and_setting_has_a_label_in_two_languages():
    for kind in (
        LockIn, FrequencySource, SineOutput, DCSource, Voltmeter, Multimeter,
    ):  # fmt: skip
        data = kind.describe()
        names = [r[0] for r in data.get("readings", [])] + data.get("limits", [])
        if data.get("setting"):
            names.append(data["setting"][0])
        assert set(data.get("field_labels", ())) == set(names), kind.__name__
        for text in data.get("field_labels", {}).values():
            assert set(text) == {"en", "it"}, kind.__name__


def test_sim_multimeter():
    sim = lock_in(noise=0)
    assert sim.read_voltage("in") == pytest.approx(0.98 * 0 + 1e-3)  # DC, AUX 1 at 0
    sim.set_level("aux1", 0.5)
    sim.configure_voltage("in", "dc", 10, 20)
    assert sim.read_voltage("in") == pytest.approx(0.98 * 0.5 + 1e-3)
    sim.set_amplitude("sine", 0.3)
    sim.configure_voltage("in", "ac", 1, 20)
    assert sim.read_voltage("in") == pytest.approx(0.3)
    for args in (("dc", 3, 20), ("ac", 1, 5), ("dcac", 1, 20)):
        with pytest.raises(ValueError):
            sim.configure_voltage("in", *args)
    assert sim.read_voltage("in") == pytest.approx(0.3)  # a refusal changes nothing


def test_the_lock_in_role_sets_the_frequency_under_its_limit():
    sim = lock_in(noise=0)
    result = testing.start(
        pitch, roles={"lock": (sim, "ref")}, limits={"max_frequency": 10000.0}
    ).wait()
    assert result.points == [{"hz": 5000.0}] and sim.frequency("ref") == 5000.0
    result = testing.start(
        pitch, roles={"lock": (sim, "ref")}, limits={"max_frequency": 1000.0}
    ).wait()
    assert result.state == "failed" and "max_frequency" in result.error.message
