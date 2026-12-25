from pathlib import Path

import pytest
from nanoapp_sdk import testing
from nanoapp_sdk.manifest import Manifest

from fet_sweeps import (
    GateListError,
    check_gate_voltages,
    output_curve,
    parse_gate_voltages,
)


def sim_roles():
    smu = testing.SimSourceMeter(noise=0)
    return smu, {"gate": (smu, "a"), "drain": (smu, "b")}


def test_three_gate_voltages_give_three_drain_sweeps_in_order():
    result = testing.start(
        output_curve,
        params={"gate_voltages": "0, 10, 20", "vds_step": 10.0, "vds_stop": 20},
    ).wait()
    assert result.state == "done"
    assert [(p["vg"], p["vds"]) for p in result.points] == [
        (vg, vds) for vg in (0.0, 10.0, 20.0) for vds in (0.0, 10.0, 20.0)
    ]
    assert set(result.points[0]) == {"vds", "vg", "ids", "ig"}


def test_the_gate_list_is_read_with_spaces_signs_and_decimals():
    assert parse_gate_voltages("-5, 0 , 2.5,  10") == [-5.0, 0.0, 2.5, 10.0]
    assert parse_gate_voltages("0,5,10") == [0.0, 5.0, 10.0]
    assert parse_gate_voltages("0.5,1.5") == [0.5, 1.5]
    assert parse_gate_voltages("0,5; 1,5") == [0.5, 1.5]


@pytest.mark.parametrize("text", ["0,5", "-0,5", "0,5, 1", "0,5, 1,5", "1,000,000"])
def test_a_comma_that_may_be_the_decimal_one_is_never_guessed(text):
    with pytest.raises(GateListError, match="two ways") as raised:
        parse_gate_voltages(text)
    assert "due modi" in raised.value.it


def test_the_two_readings_said_are_the_ones_of_the_text():
    with pytest.raises(GateListError) as raised:
        parse_gate_voltages("10,20")
    for said in (str(raised.value), raised.value.it):
        assert "10.20" in said and "10; 20" in said


@pytest.mark.parametrize("text", ["-10,-20", "0,-5", ".5,5", "1.5,2", "1,000,000"])
def test_what_the_refusal_says_to_write_for_one_voltage_is_a_number(text):
    with pytest.raises(GateListError) as raised:
        parse_gate_voltages(text)
    assert "write 0.5 for one voltage" in str(raised.value)


def test_a_bad_gate_list_is_refused_readably_before_any_instrument_is_touched():
    smu, roles = sim_roles()
    for text, words in [
        ("0, five, 10", "'five' is not a number"),
        ("0, , 10", "empty entry"),
        ("", "empty entry"),
        ("0, nan", "not a finite number"),
        (", ".join(["1"] * 51), "at most 50"),
    ]:
        result = testing.start(
            output_curve, params={"gate_voltages": text}, roles=roles
        ).wait()
        assert result.state == "failed" and result.started is False
        assert result.points == []
        assert [p["field"] for p in result.problems] == ["gate_voltages"]
        assert words in result.problems[0]["message"]["en"]
    assert smu.history == []


def test_the_refusal_is_given_in_italian_too():
    problem = check_gate_voltages(type("Form", (), {"gate_voltages": "0, x"})())
    assert problem["gate_voltages"]["it"].startswith("'x' non è un numero")


def test_the_italian_refusals_do_not_address_the_user():
    for text in ("0, x", "0, , 1", ", ".join("0" for _ in range(100))):
        form = type("Form", (), {"gate_voltages": text})()
        italian = check_gate_voltages(form)["gate_voltages"]["it"]
        assert "scrivi" not in italian and "hai" not in italian.split()


def test_every_gate_voltage_shows_saturation_on_the_simulated_transistor():
    smu, roles = sim_roles()
    result = testing.start(
        output_curve,
        params={"gate_voltages": "8, 12, 16", "vds_stop": 30, "vds_step": 1.0},
        roles=roles,
        limits={"current_limit": 0.1},  # the default, 1 uA, would clip the transistor
    ).wait()
    for vg in (8.0, 12.0, 16.0):
        ids = [p["ids"] for p in result.points if p["vg"] == vg]
        assert len(ids) == 31
        assert all(b >= a for a, b in zip(ids, ids[1:]))
        # Overdrive is below 30 V, so past it the current no longer changes with vds.
        assert ids[-1] == ids[-2] == ids[-10]
        assert ids[2] < ids[-1]


def test_the_gate_current_is_recorded():
    smu, roles = sim_roles()
    result = testing.start(
        output_curve,
        params={"gate_voltages": "10", "vds_stop": 1, "vds_step": 1},
        roles=roles,
    ).wait()
    assert [p["ig"] for p in result.points] == [smu.FET.gate_leak * 10] * 2


def test_the_form_and_the_columns_are_labelled_in_english_and_italian():
    # the Italian texts are in strings.toml; the manifest carries both languages
    shown = Manifest.read(Path(__file__).parent).spec("fet_sweeps:output_curve")
    assert shown.name == {"en": "Output curve", "it": "Curva di uscita"}
    labels = {p.name: p.label for p in shown.parameters}
    assert labels["gate_voltages"] == {"en": "Gate voltages", "it": "Tensioni di gate"}
    assert all(label["it"] for label in labels.values())
    spec = output_curve.__nanoapp__.spec
    assert spec.analyses == ("fet-analyses:output_resistance",)
    assert {c.name for c in spec.columns} == {"vds", "vg", "ids", "ig"}
    assert [(p["x"], p["y"], p["by"]) for p in spec.plots] == [
        ("vds", "ids", "vg"),
        ("vds", "ig", "vg"),
    ]
