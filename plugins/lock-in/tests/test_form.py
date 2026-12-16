"""M9.1 G1: the lock-in experiment's form: roles, run settings, checks R6, plan and confirm R10."""

import pytest
from support import (
    aux,
    aux_in,
    confirm,
    keithley,
    lockin,
    meter,
    multimeter,
    plan,
    problems,
    sine,
    sweeping,
)

SWEEP = {"sequence": "sweep"}
MAP = {"sequence": "map"}


def test_every_role_and_heading_is_declared():
    spec = __import__("support").DECL.spec
    assert [(r.name, r.kind, r.shape) for r in spec.roles] == [
        ("lockin", "LockIn", "optional"),
        ("sine", "SineOutput", "optional"),
        ("aux", "DCSource", "list"),
        ("keithley_sources", "SourceMeter", "list"),
        ("keithley_meters", "DCMeter", "list"),
        ("aux_in", "Voltmeter", "list"),
        ("multimeters", "Multimeter", "list"),
    ]
    names = [p.name for p in spec.parameters]
    assert names[:2] == ["sequence", "wait"]
    assert {"frequency_use", "frequency", "harmonic", "input", "slope"} <= set(names)
    assert len(set(names)) == len(names)
    assert spec.check and spec.plan and spec.confirm and spec.layout


def test_the_lock_in_quantities_are_a_multi_select_with_all_four_ticked():
    lockin_role = __import__("support").DECL.spec.roles[0]
    quantities = next(s for s in lockin_role.settings if s.name == "quantities")
    assert quantities.type == "list[str]"
    assert list(quantities.default) == ["X", "Y", "R", "phase"]
    assert quantities.min == 1


# -- sequence and axes ---------------------------------------------------------------


def test_the_default_form_with_a_fixed_source_is_acceptable():
    assert problems(aux=[aux(1, use="fixed", value=0.5)]) == {}


def test_something_must_be_picked():
    assert "lockin" in problems()
    assert "least one source or one reading" in problems()["lockin"]


def test_single_point_has_no_axis():
    found = problems(aux=[sweeping()])
    assert list(found) == ["aux[0].use"]
    assert "single point" in found["aux[0].use"].lower()
    assert problems(sine=sine(use="outer", start=0.1, stop=0.2))["sine.use"]


def test_sweep_needs_one_inner():
    fixed = [aux(1, use="fixed")]
    found = problems(SWEEP, aux=fixed)
    assert found == {
        "sequence": "A 1D sweep needs one source on Inner axis: set one, or choose "
        "Single point."
    }
    assert problems(SWEEP, aux=[sweeping()]) == {}
    two = problems(SWEEP, aux=[sweeping(), aux(2, use="inner", start=0, stop=1)])
    assert list(two) == ["aux[1].use"]
    outer = problems(SWEEP, aux=[sweeping(), aux(2, use="outer", start=0, stop=1)])
    assert list(outer) == ["aux[1].use"] and "outer" in outer["aux[1].use"].lower()


def test_map_needs_inner_and_outer():
    one = problems(MAP, aux=[sweeping()])
    assert list(one) == ["sequence"] and "Outer" in one["sequence"]
    none = problems(MAP, aux=[aux(1, use="fixed")])
    assert list(none) == ["sequence"] and "Inner" in none["sequence"]
    both = {"aux": [sweeping()], "sine": sine(use="outer", start=0.1, stop=0.3)}
    assert problems(MAP, **both) == {}
    twice = problems(MAP, aux=[sweeping(), aux(2, use="outer", start=0, stop=1)],
                     sine=sine(use="outer", start=0.1, stop=0.3))  # fmt: skip
    assert list(twice) == ["aux[1].use"]  # the sine came first


def test_frequency_counts_as_source():
    swept = {"frequency_use": "inner", "sequence": "sweep"}
    assert problems(swept, lockin=lockin()) == {}
    outer = {"frequency_use": "outer", "sequence": "map"}
    assert problems(outer, lockin=lockin(), aux=[sweeping()]) == {}
    single = problems({"frequency_use": "inner"}, lockin=lockin())
    assert list(single) == ["frequency_use"]
    clash = problems(swept, lockin=lockin(), aux=[sweeping()])
    assert list(clash) == ["aux[0].use"]  # the frequency was there first


def test_sweeping_the_frequency_needs_the_lock_in():
    found = problems({"frequency_use": "inner", "sequence": "sweep"},
                     aux=[aux(1, use="fixed")])  # fmt: skip
    assert list(found) == ["frequency_use"] and "lock-in" in found["frequency_use"]
    assert problems({"frequency_use": "fixed"}, aux=[aux(1, use="fixed")]) == {}


def test_a_swept_source_needs_start_and_stop_to_differ():
    same = aux(1, use="inner", start=0.5, stop=0.5, points=5)
    assert list(problems(SWEEP, aux=[same])) == ["aux[0].stop"]
    freq = {"frequency_use": "inner", "freq_start": 50.0, "freq_stop": 50.0}
    assert list(problems({**freq, **SWEEP}, lockin=lockin())) == ["freq_stop"]


def test_levels_stay_inside_the_kinds_range():
    assert "sine.value" in problems(sine=sine(use="fixed", value=0.001))
    assert "sine.value" in problems(sine=sine(use="fixed", value=5.5))
    assert "aux[0].value" in problems(aux=[aux(1, use="fixed", value=10.6)])
    assert problems(aux=[aux(1, use="fixed", value=-10.5)]) == {}
    assert problems(sine=sine(use="fixed", value=0.004)) == {}


def test_detection_frequency_limit():
    found = problems({"harmonic": 3, "frequency": 40000.0}, lockin=lockin())
    assert list(found) == ["harmonic"] and "102000" in found["harmonic"]
    assert problems({"harmonic": 2, "frequency": 40000.0}, lockin=lockin()) == {}
    end = {"frequency_use": "inner", "freq_stop": 60000.0, "harmonic": 2, **SWEEP}
    assert list(problems(end, lockin=lockin())) == ["harmonic"]  # the top end counts
    assert problems({"harmonic": 9, "frequency": 40000.0}, sine=sine(use="fixed")) == {}


# -- roles ------------------------------------------------------------------------------


def test_same_sr830():
    ok = problems(
        lockin=lockin("sr:ref"), sine=sine(use="fixed"), aux=[aux(1, use="fixed")]
    )
    assert ok == {}
    other = problems(lockin=lockin("sr:ref"), aux=[aux(1, "other", use="fixed")])
    assert list(other) == ["aux[0]"] and "same SR830" in other["aux[0]"]
    two = problems(aux=[aux(1, use="fixed"), aux(2, "other", use="fixed")])
    assert list(two) == ["aux[1]"]


def test_channel_twice_refused():
    twice = problems(
        keithley_sources=[keithley("k:a", use="fixed")], keithley_meters=[meter("k:a")]
    )
    assert (
        list(twice) == ["keithley_meters[0]"] and "k:a" in twice["keithley_meters[0]"]
    )
    dup = problems(aux=[aux(1, use="fixed"), aux(1, use="fixed")])
    assert list(dup) == ["aux[1]"]


def test_conversion_only_on_voltage():
    ammeter = meter(mode="ammeter", conversion="sr570")
    found = problems(keithley_meters=[ammeter])
    assert (
        list(found) == ["keithley_meters[0].conversion"]
        and "current" in found["keithley_meters[0].conversion"]
    )
    assert problems(keithley_meters=[meter(mode="voltmeter", conversion="sr570")]) == {}
    assert problems(keithley_meters=[meter(mode="as_is", conversion="voltage")]) == {}
    current = {"input": "I 1M"}
    refused = problems(current, lockin=lockin(conversion="voltage"))
    assert list(refused) == ["lockin.conversion"]
    assert problems(current, lockin=lockin()) == {}
    assert problems({"input": "A-B"}, lockin=lockin(conversion="sr570")) == {}


def test_no_offset_on_ac():
    ac = multimeter(mode="ac", conversion="voltage", voltage_zero=0.2)
    assert list(problems(multimeters=[ac])) == ["multimeters[0].voltage_zero"]
    assert problems(multimeters=[multimeter(mode="ac", conversion="voltage")]) == {}
    dc = multimeter(mode="dc", conversion="voltage", voltage_zero=0.2)
    assert problems(multimeters=[dc]) == {}
    spec = __import__("support").DECL.spec
    lockin_settings = [s.name for s in spec.roles[0].settings]
    assert "voltage_zero" not in lockin_settings  # not offered on the lock-in


def test_conversion_values():
    low = multimeter(conversion="sr570", sensitivity=1e-13)
    assert "multimeters[0].sensitivity" in problems(multimeters=[low])
    zero = multimeter(conversion="voltage", multiplier=0.0)
    assert "multimeters[0].multiplier" in problems(multimeters=[zero])
    good = multimeter(conversion="sr570", sensitivity=1e-6, polarity=-1)
    assert problems(multimeters=[good]) == {}
    assert "aux_in[0].polarity" in problems(
        aux_in=[aux_in(conversion="sr570", polarity=2)]
    )


def test_reading_names():
    twice = problems(aux_in=[aux_in(1, name="v"), aux_in(2, name="v")])
    assert list(twice) == ["aux_in[1].name"]
    reserved = problems(aux_in=[aux_in(1, name="elapsed")])
    assert list(reserved) == ["aux_in[0].name"]
    freq = problems(aux_in=[aux_in(1, name="frequency")], lockin=lockin())
    assert list(freq) == ["aux_in[0].name"]
    source = problems(aux=[aux(1, use="fixed")], aux_in=[aux_in(1, name="aux1")])
    assert list(source) == ["aux_in[0].name"]
    lock_x = problems(lockin=lockin(name="v"), aux_in=[aux_in(1, name="v_X")])
    assert list(lock_x) == ["aux_in[0].name"]  # the lock-in's own column
    assert problems(lockin=lockin(name="a"), aux_in=[aux_in(1, name="b")]) == {}
    unnamed = problems(aux_in=[aux_in(1), aux_in(2)])  # the channel's own name
    assert unnamed == {}


def test_a_keithley_source_names_its_two_readings():
    both = keithley("k:a", use="fixed", v_name="v", i_name="v")
    assert list(problems(keithley_sources=[both])) == ["keithley_sources[0].i_name"]
    quiet = keithley("k:a", use="fixed", read_v=False, read_i=False)
    assert problems(keithley_sources=[quiet]) == {}


# -- plan ---------------------------------------------------------------------------------


def test_plan_levels_and_time():
    fixed = plan(
        sine=sine(use="fixed", value=0.1), aux=[aux(1, use="fixed", value=0.5)]
    )
    assert fixed["levels"] == {"sine": [0.1], "aux[0]": [0.5]}
    assert fixed["points"] == 1 and fixed["seconds"] == pytest.approx(0.1 + 0.1 + 1.0)
    swept = plan(SWEEP, aux=[sweeping(settle=0.1)])
    assert swept["levels"]["aux[0]"] == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])
    assert swept["points"] == 5 and swept["seconds"] == pytest.approx(5 * (0.1 + 1.0))
    wide = {"aux": [aux(1, use="inner", start=0, stop=1, points=3, settle=0.1)],
            "sine": sine(use="outer", start=0.1, stop=0.3, points=2, settle=0.5)}  # fmt: skip
    mapped = plan(MAP, **wide)
    assert mapped["levels"]["aux[0]"] == pytest.approx(
        [0, 0.5, 1, 1, 0.5, 0]
    )  # serpentine
    assert mapped["levels"]["sine"] == pytest.approx([0.1, 0.3])
    assert mapped["points"] == 6
    assert mapped["seconds"] == pytest.approx(2 * 0.5 + 6 * (0.1 + 1.0))


def test_plan_has_the_frequency_under_its_parameter():
    swept = {"frequency_use": "inner", "freq_start": 10.0, "freq_stop": 1000.0,
             "freq_points": 3, "freq_settle": 2.0, "wait": 0.5, **SWEEP}  # fmt: skip
    got = plan(swept, lockin=lockin())
    assert got["levels"] == {"frequency": pytest.approx([10.0, 505.0, 1000.0])}
    assert got["points"] == 3 and got["seconds"] == pytest.approx(3 * (2.0 + 0.5))
    fixed = plan({"frequency": 500.0}, lockin=lockin())
    assert fixed["levels"] == {"frequency": [500.0]}
    assert plan({"frequency": 500.0}, aux=[aux(1, use="fixed")])["levels"].keys() == {
        "aux[0]"
    }


# -- confirm ---------------------------------------------------------------------------------


def test_confirm_lines():
    lines = confirm(
        MAP,
        lockin=lockin(name="x"),
        sine=sine(use="outer", start=0.1, stop=0.3, points=2, ratio=0.01),
        aux=[sweeping()],
        keithley_meters=[meter(mode="as_is", conversion="sr570", sensitivity=1e-6)],
        multimeters=[multimeter(mode="ac", bandwidth=20.0)],
    )
    text = "\n".join(lines)
    assert "Serpentine map" in lines[0] and "10 points" in lines[0]
    assert "Sample voltage = source voltage × 0.01" in text
    assert "Reference: 137 Hz, harmonic 1, input A-B, time constant 0.1 s" in text
    assert "12 dB/oct" in text
    assert "aux1" in text and ("left on" in text or "to 0 V" in text)
    assert "AC voltage, bandwidth 20 Hz" in text
    assert "SR570" in text and "raw and the converted" in text
    assert "Readings:" in text and "x (X, Y, R, phase)" in text


def test_confirm_single_point_and_a_frequency_sweep():
    lines = confirm(aux=[aux(1, use="fixed", value=0.5)])
    assert lines[0] == "Single point"
    assert "not used" in "\n".join(lines)  # no lock-in: no reference
    swept = confirm({"frequency_use": "inner", **SWEEP}, lockin=lockin())
    assert "10 to 1000 Hz in 21 points" in "\n".join(swept)
    assert any("1D sweep" in line and "21 points" in line for line in swept)
    multi = confirm(multimeters=[multimeter(mode="dc", nplc=10.0)])
    assert any("DC voltage, NPLC 10" in line for line in multi)
