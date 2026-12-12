import math

import pytest
from nanoapp_sdk import Param, experiment, testing
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.errors import ParameterError
from sim_lock_in import DCSource, FrequencySource, LockIn, SimLockIn, Voltmeter


@experiment(
    name="Tiny",
    columns={"level": "V", "x": "V", "y": "V", "r": "V", "phase": "deg"},
)
def tiny(
    run,
    src: DCSource,
    lock: LockIn,
    frequency: float = Param(1000.0, unit="Hz"),
    harmonic: int = Param(1, min=1),
):
    lock.set_reference(frequency, harmonic)
    lock.set_time_constant(0.1)
    for level in run.sweep(0.0, 1.0, 0.5):
        src.set_level(level)
        run.emit(
            level=level,
            x=lock.read_x(),
            y=lock.read_y(),
            r=lock.read_r(),
            phase=lock.read_phase(),
        )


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


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_manifest_declares_the_kinds_and_the_channels():
    declared = manifest._read(".")["declared"][0]
    assert [k["name"] for k in declared["kinds"]] == [
        "LockIn",
        "FrequencySource",
        "DCSource",
        "Voltmeter",
    ]
    channels = {c["name"]: c["kinds"] for c in declared["channels"]}
    assert channels["ref"] == ["LockIn", "FrequencySource"]
    assert channels["aux3"] == ["DCSource"] and channels["in4"] == ["Voltmeter"]
    assert declared["simulated"] is True and declared["discover"] is True


def test_the_reads_follow_the_model_and_the_walk_obeys_max_step():
    sim = lock_in(noise=0)
    result = testing.start(
        tiny,
        roles={"src": (sim, "aux1"), "lock": (sim, "ref")},
        limits={"max_step": 0.25},
    ).wait()
    assert result.state == "done", result.error
    assert [p["level"] for p in result.points] == [0.0, 0.5, 1.0]
    for point in result.points:
        want = expected(point["level"])
        for key, value in want.items():
            assert point[key] == pytest.approx(value, abs=1e-12)
    assert sim.level("aux1") == 0.0  # zero walked back, as the default ending


def test_the_walk_goes_in_steps_of_max_step():
    sim = lock_in(noise=0)
    seen = []
    original = sim.set_level
    sim.set_level = lambda channel, volts: (
        seen.append(volts),
        original(channel, volts),
    )
    testing.start(
        tiny,
        roles={"src": (sim, "aux1"), "lock": (sim, "ref")},
        limits={"max_step": 0.25},
    ).wait()
    assert len(seen) > 5
    assert max(abs(b - a) for a, b in zip(seen, seen[1:])) <= 0.25 + 1e-9


def test_frequency_and_harmonic_enter_the_model():
    sim = lock_in(noise=0)
    result = testing.start(
        tiny,
        params={"frequency": 10_000.0, "harmonic": 2},
        roles={"src": (sim, "aux1"), "lock": (sim, "ref")},
    ).wait()
    last = result.points[-1]
    for key, value in expected(1.0, 10_000.0, 2).items():
        assert last[key] == pytest.approx(value, abs=1e-12)
    assert last["phase"] == pytest.approx(-45.0)


def test_the_same_seed_gives_the_same_numbers_and_another_does_not():
    def numbers(seed):
        sim = lock_in(seed)
        result = testing.start(
            tiny, roles={"src": (sim, "aux2"), "lock": (sim, "ref")}
        ).wait()
        return [p["r"] for p in result.points]

    assert numbers(2) == numbers(2)
    assert numbers(2) != numbers(3)


def test_an_input_reads_its_output_with_a_gain_and_an_offset():
    sim = lock_in(noise=0)
    result = testing.start(
        meter, roles={"src": (sim, "aux2"), "volts": (sim, "in2")}
    ).wait()
    assert result.points[0]["v"] == pytest.approx(0.98 * 0.5 + 1e-3)


def test_each_channel_plays_only_its_own_kinds():
    sim = lock_in()
    with pytest.raises(ParameterError, match="in1"):
        testing.start(meter, roles={"src": (sim, "in1"), "volts": (sim, "in2")}).wait()
    with pytest.raises(ParameterError, match="aux2"):
        testing.start(
            meter, roles={"src": (sim, "aux1"), "volts": (sim, "aux2")}
        ).wait()


def test_a_dc_source_kept_is_reported_and_left_where_it_is():
    sim = lock_in(noise=0)
    result = testing.start(
        meter,
        roles={"src": (sim, "aux1"), "volts": (sim, "in1")},
        at_end={"src": "keep"},
    ).wait()
    assert result.kept == {"src": {"value": 0.5, "unit": "V"}}
    assert sim.level("aux1") == 0.5


def test_a_lock_in_is_only_ever_kept():
    sim = lock_in(noise=0)
    roles = {"src": (sim, "aux1"), "lock": (sim, "ref")}
    result = testing.start(tiny, roles=roles).wait()
    assert "lock" not in result.kept and "src" not in result.kept
    with pytest.raises(ParameterError, match="lock"):
        testing.start(tiny, roles=roles, at_end={"lock": "zero"}).wait()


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
        lambda: sim.set_reference("ref", 1000.0, 0),
        lambda: sim.set_amplitude("ref", 10.0),
        lambda: sim.set_time_constant("ref", -1.0),
    ):
        with pytest.raises(ValueError):
            call()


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
    before = (sim.frequency("ref"), sim._harmonic)
    for args in ((5000.0, 0), (5000.0, True), (5000.0, 20000), (200_000.0, 2)):
        with pytest.raises(ValueError):
            sim.set_reference("ref", *args)
        assert (sim.frequency("ref"), sim._harmonic) == before
    sim.set_reference("ref", 5000.0, 3)
    assert (sim.frequency("ref"), sim._harmonic) == (5000.0, 3)


def test_a_bool_is_not_a_level_or_a_frequency():
    sim = lock_in()
    for call in (
        lambda: sim.set_level("aux1", True),
        lambda: sim.set_frequency("ref", True),
        lambda: sim.set_reference("ref", True, 1),
    ):
        with pytest.raises(ValueError):
            call()
    assert sim.level("aux1") == 0.0 and sim.frequency("ref") == 1000.0


def test_every_reading_limit_and_setting_has_a_label_in_two_languages():
    for kind in (LockIn, FrequencySource, DCSource, Voltmeter):
        data = kind.describe()
        names = [r[0] for r in data["readings"]] + data.get("limits", [])
        if data.get("setting"):
            names.append(data["setting"][0])
        assert set(data["field_labels"]) == set(names), kind.__name__
        for text in data["field_labels"].values():
            assert set(text) == {"en", "it"}, kind.__name__
