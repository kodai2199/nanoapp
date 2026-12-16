"""The run (R7, R8) on the simulators: sequences, sources, readings, endings."""

import pytest
from nanoapp_sdk.runtime.control import Control

from rig import Meter, Rig, aux, column, expected, go, inner, lockin, outer, sine


def calls(rig, *names):
    return [c for c in rig.calls if c[0] in names]


def test_single_point():
    rig = Rig()
    roles = {
        "lockin": lockin(rig, name="li"),
        "sine": sine(rig, value=0.1),
        "aux": [aux(rig, 1, value=0.5)],
    }
    result = go(roles, {"harmonic": 2, "frequency": 137.0, "input": "A-B"})
    assert result.state == "done" and len(result.points) == 1
    point = result.points[0]
    x, y, r, phase = expected(137.0, 2, (0.5, 0, 0, 0), 0.1)
    assert point["frequency"] == 137.0 and point["detection_frequency"] == 274.0
    assert (point["sine"], point["sine_read"]) == (0.1, 0.1)
    assert (point["aux1"], point["aux1_read"]) == (0.5, 0.5)
    for name, value in zip(("X", "Y", "R", "phase"), (x, y, r, phase)):
        assert point[f"li_{name}"] == pytest.approx(value)
    assert result.progress == (1, 1)


def test_the_reference_is_set_before_the_first_source():
    rig = Rig()
    go(
        {"lockin": lockin(rig), "aux": [aux(rig, 1, value=0.2)]},
        {"harmonic": 3, "input": "A", "time_constant": 0.3, "slope": 18},
    )
    names = [c[0] for c in rig.calls]
    assert rig.calls[names.index("set_reference")] == ("set_reference", "ref", 3)
    assert ("set_input", "ref", "A") in rig.calls
    assert ("set_filter", "ref", 0.3, 18) in rig.calls
    assert names.index("set_filter") < names.index("set_frequency")
    assert names.index("set_frequency") < names.index("set_level")
    assert names.index("state") < names.index("set_reference")  # the state first


def test_no_lockin_leaves_the_reference_alone():
    rig = Rig()
    result = go({"aux": [aux(rig, 1, value=0.2)], "aux_in": [(rig, "in1", {})]})
    assert not calls(rig, "set_reference", "set_input", "set_filter", "set_frequency")
    assert "frequency" not in result.points[0]


SOURCES = {
    "sine": (lambda rig, meter, c: {"sine": sine(rig, **c)}, "sine", [0.1, 0.2, 0.3]),
    "aux": (lambda rig, meter, c: {"aux": [aux(rig, 2, **c)]}, "aux2", [0.0, 0.5, 1.0]),
    "keithley": (
        lambda rig, meter, c: {
            "keithley_sources": [(meter, "a", {"settle": 0.0, **c})]
        },
        "a",
        [0.0, 2.0, 4.0],
    ),
}


@pytest.mark.parametrize("kind", SOURCES)
def test_sweep_each_source_kind(kind):
    make, name, levels = SOURCES[kind]
    rig = Rig()
    roles = make(rig, Meter(), inner(levels[0], levels[-1], 3))
    roles["lockin"] = lockin(rig, name="li")
    result = go(roles, {"sequence": "sweep"})
    assert result.state == "done"
    assert column(result, name) == pytest.approx(levels)
    assert column(result, name + "_read") == pytest.approx(levels)
    assert result.progress == (3, 3)


def test_frequency_inner():
    rig = Rig()
    roles = {"lockin": lockin(rig, name="li"), "aux": [aux(rig, 1, value=1.0)]}
    params = {
        "sequence": "sweep",
        "frequency_use": "inner",
        "freq_start": 100.0,
        "freq_stop": 300.0,
        "freq_points": 3,
        "harmonic": 2,
    }
    result = go(roles, params)
    assert column(result, "frequency") == [100.0, 200.0, 300.0]
    assert column(result, "detection_frequency") == [200.0, 400.0, 600.0]
    assert column(result, "li_R") == pytest.approx(
        [expected(f, 2, (1.0, 0, 0, 0))[2] for f in (100.0, 200.0, 300.0)]
    )
    assert [c[2] for c in calls(rig, "set_frequency")] == [100.0, 200.0, 300.0]


def test_frequency_outer():
    rig = Rig()
    roles = {
        "lockin": lockin(rig, name="li"),
        "aux": [aux(rig, 1, **inner(0.0, 1.0, 2))],
    }
    params = {
        "sequence": "map",
        "frequency_use": "outer",
        "freq_start": 100.0,
        "freq_stop": 300.0,
        "freq_points": 3,
    }
    result = go(roles, params)
    assert column(result, "frequency") == [100.0, 100.0, 200.0, 200.0, 300.0, 300.0]
    assert column(result, "aux1") == [0.0, 1.0, 1.0, 0.0, 0.0, 1.0]  # serpentine
    assert [c[2] for c in calls(rig, "set_frequency")] == [100.0, 200.0, 300.0]


def test_serpentine_order():
    rig = Rig()
    roles = {
        "lockin": lockin(rig, name="li"),
        "aux": [aux(rig, 1, **inner(0.0, 1.0, 3)), aux(rig, 2, **outer(2.0, 3.0, 2))],
    }
    result = go(roles, {"sequence": "map"})
    assert result.state == "done" and result.progress == (6, 6)
    assert column(result, "aux1") == [0.0, 0.5, 1.0, 1.0, 0.5, 0.0]
    assert column(result, "aux2") == [2.0] * 3 + [3.0] * 3
    # the outer source is set once per row, the inner one every point
    run = calls(rig, "set_level")
    assert [c[2] for c in run if c[1] == "aux2"] == [2.0, 3.0, 0.0]  # 0 V at the end
    assert [c[2] for c in run if c[1] == "aux1"] == [
        0.0,
        0.5,
        1.0,
        1.0,
        0.5,
        0.0,
        0.0,
    ]  # fmt: skip  (the last 0.0: the end's)


def test_settling_and_wait_order(monkeypatch):
    rig = Rig()

    def sleep(self, seconds):
        if seconds > 0:
            rig.calls.append(("wait", seconds))

    monkeypatch.setattr(Control, "sleep", sleep)
    roles = {
        "lockin": lockin(rig, name="li"),
        "aux": [
            aux(rig, 1, settle=0.25, **inner(0.0, 1.0, 2)),
            aux(rig, 2, settle=0.5, **outer(0.0, 1.0, 2)),
        ],
        "aux_in": [(rig, "in1", {})],
    }
    go(roles, {"sequence": "map", "wait": 0.75})
    steps = [
        (c[0], c[1])
        for c in rig.calls
        if c[0] in ("set_level", "wait", "read_xy", "read_voltage")
    ]
    one = [
        ("set_level", "aux2"), ("wait", 0.5),  # the row: the outer source, its settling
        ("set_level", "aux1"), ("wait", 0.25),  # the point: the inner source, its settling
        ("wait", 0.75),  # then the wait before the readings
        ("read_xy", "ref"), ("read_voltage", "in1"),  # then every reading
    ]  # fmt: skip
    assert steps[: len(one)] == one
    assert steps.count(("wait", 0.5)) == 2  # once per row, not per point
    assert steps.count(("wait", 0.75)) == 4


def test_state_logged_start_and_end():
    rig = Rig()
    roles = {"lockin": lockin(rig), "aux": [aux(rig, 3, value=0.5)]}
    result = go(roles)
    start = [line for line in result.log if line.startswith("Start:")]
    end = [line for line in result.log if line.startswith("End:")]
    assert len(start) == 1 and len(end) == 1
    assert "aux3" in start[0] and "sine" in start[0]  # the whole SR830, picked or not
    assert "aux3 = 0.5" in end[0]
    assert result.log.index(start[0]) < result.log.index(end[0])


def test_overload_logged():
    rig = Rig()
    rig.overloaded = ("input", "filter")
    roles = {"lockin": lockin(rig), "aux": [aux(rig, 1, **inner(0.0, 1.0, 2))]}
    result = go(roles, {"sequence": "sweep"})
    assert result.state == "done" and len(result.points) == 2  # the run goes on
    lines = [line for line in result.log if "overload" in line.lower()]
    assert len(lines) == 2  # one line per point
    assert "point 1" in lines[0] and "input" in lines[0] and "filter" in lines[0]
    assert "point 2" in lines[1]


def test_stop_keeps_points_and_ends_picks():
    rig = Rig()
    roles = {
        "lockin": lockin(rig),
        "sine": sine(rig, value=0.2),
        "aux": [aux(rig, 1, **inner(0.5, 2.5, 5))],
    }
    result = go(roles, {"sequence": "sweep", "frequency": 500.0}, stop_after=2)
    assert result.state == "stopped" and len(result.points) == 2
    assert rig.level("aux1") == 0.0  # AUX OUT goes to 0 V
    assert rig.amplitude("sine") == 0.2  # SINE OUT and the frequency stay
    assert rig.frequency("ref") == 500.0


def test_an_error_ends_the_picks_too():
    rig = Rig()
    rig.input_changes_at = 3
    roles = {"lockin": lockin(rig), "aux": [aux(rig, 1, **inner(0.5, 2.5, 5))]}
    result = go(roles, {"sequence": "sweep", "input": "A-B"})
    assert result.state == "failed" and len(result.points) == 2
    message = result.error.message
    assert "input changed during the run" in message
    assert "expected A−B" in message and "found A" in message
    assert any(line.startswith("End:") for line in result.log)
    assert rig.level("aux1") == 0.0


def test_the_run_is_refused_when_the_sr830_chose_another_input():
    rig = Rig()
    rig.set_input = lambda channel, name: "A"  # the SR830 took another input
    result = go({"lockin": lockin(rig)}, {"input": "I 1M"})
    assert result.state == "failed" and not result.points
    assert "chose A instead of I (1 MΩ)" in result.error.message


def test_quantities_unticked_are_not_columns():
    rig = Rig()
    roles = {"lockin": lockin(rig, name="li", quantities=["R", "phase"])}
    point = go(roles).points[0]
    assert {"li_R", "li_phase"} <= set(point) and "li_X" not in point


def test_a_current_input_reads_amperes():
    rig = Rig()
    roles = {"aux": [aux(rig, 1, value=1.0)], "lockin": lockin(rig, name="li")}
    volts = go(roles, {"input": "A"}).points[0]
    amps = go(roles, {"input": "I 1M"}).points[0]
    assert amps["li_R"] == pytest.approx(volts["li_R"] / 1e6)


def test_sample_voltage_from_the_ratio():
    rig = Rig()
    roles = {"sine": sine(rig, value=0.5, ratio=0.01), "aux": [aux(rig, 1, value=1.0)]}
    point = go(roles).points[0]
    assert point["sine_sample"] == pytest.approx(0.005)
    assert "aux1_sample" not in point


def test_aux_in_and_a_dc_multimeter():
    rig = Rig()
    roles = {
        "aux": [aux(rig, 1, value=1.0)],
        "aux_in": [(rig, "in1", {"name": "bias"})],
        "multimeters": [(rig, "in", {"name": "dc", "mode": "dc", "nplc": 10.0})],
    }
    point = go(roles).points[0]
    assert point["bias"] == pytest.approx(0.98 + 0.001)
    assert point["dc"] == pytest.approx(0.98 + 0.001)
    configured = calls(rig, "configure_voltage")  # once per run
    assert [c[:4] for c in configured] == [("configure_voltage", "in", "dc", 10.0)]


def test_an_ac_multimeter():
    rig = Rig()
    roles = {
        "sine": sine(rig, value=0.3),
        "multimeters": [(rig, "in", {"name": "ac", "mode": "ac", "bandwidth": 200.0})],
    }
    assert go(roles).points[0]["ac"] == pytest.approx(0.3)  # SINE OUT, rms
    (configured,) = calls(rig, "configure_voltage")
    assert (
        configured[:3] == ("configure_voltage", "in", "ac") and configured[4] == 200.0
    )


def test_keithley_sources_and_meters():
    meter = Meter()
    roles = {
        "keithley_sources": [
            (meter, "a", {"settle": 0.0, "value": 1.5, "v_name": "vg", "i_name": "ig"})
        ],
        "keithley_meters": [
            (meter, "b", {"mode": "voltmeter", "v_name": "vm"}),
        ],
    }
    result = go(roles)
    point = result.points[0]
    assert point["a"] == point["a_read"] == point["vg"] == 1.5
    meter.set_voltage("a", 1.5)
    assert point["ig"] == pytest.approx(meter.measure_current("a"))
    assert point["vm"] == 0.0
    assert ("start_meter", "b", "voltmeter", 10.0) in meter.calls


@pytest.mark.parametrize("mode", ["ammeter", "as_is"])
def test_keithley_meter_modes(mode):
    meter = Meter()
    meter.set_voltage("b", 0.25)  # found live: as it is leaves it, the ammeter walks it
    roles = {
        "keithley_meters": [
            (meter, "b", {"mode": mode, "i_name": "im", "v_name": "vm"})
        ]
    }
    point = go(roles).points[0]
    assert "im" in point
    assert ("vm" in point) == (mode == "as_is")
    assert (point.get("vm") == 0.25) if mode == "as_is" else meter.voltages["b"] == 0.0
