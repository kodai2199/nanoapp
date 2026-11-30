"""F2: Param as plain data, and the one set of rules that accepts or refuses a value."""

import math

import pytest

from nanoapp_sdk import DeclarationError, Param, ParameterError
from nanoapp_sdk.params import check_value, check_values


def test_a_param_becomes_plain_data_with_only_the_keys_given():
    spec = Param(0.1, unit="V", min=-1, max=1).describe("vds", float)
    assert spec == {
        "name": "vds",
        "type": "float",
        "unit": "V",
        "default": 0.1,
        "min": -1.0,
        "max": 1.0,
    }
    assert list(spec) == ["name", "type", "unit", "default", "min", "max"]
    assert Param(3).describe("n", int) == {"name": "n", "type": "int", "default": 3}


def test_a_float_param_stores_whole_numbers_as_floats():
    spec = Param(-20, unit="V", choices=[-20, 20]).describe("vg", float)
    assert spec["default"] == -20.0 and type(spec["default"]) is float
    assert [type(c) for c in spec["choices"]] == [float, float]


def test_every_key_in_its_order():
    spec = Param(
        "up", choices=["up", "down"], label="Direction", help="Which way to sweep"
    ).describe("way", str)
    assert list(spec) == ["name", "type", "default", "choices", "label", "help"]
    assert Param(True).describe("hold", bool) == {
        "name": "hold",
        "type": "bool",
        "default": True,
    }


@pytest.mark.parametrize(
    ("param", "annotation", "word"),
    [
        (Param(1.0), list, "float, int, bool or str"),
        (Param("x"), float, "default"),
        (Param(True), float, "default"),
        (Param(1.5), int, "default"),
        (Param(0.0, min=1, max=-1), float, "min"),
        (Param(5.0, max=1), float, "default"),
        (Param(0.0, min=1), float, "default"),
        (Param(True, min=0), bool, "min"),
        (Param("a", max=3), str, "max"),
        (Param(1, choices=[]), int, "choices"),
        (Param(1, choices=[2, 3]), int, "default"),
        (Param(1, choices=[1, "a"]), int, "choices"),
        (Param(math.inf), float, "default"),
        (Param(0.0, max=math.nan), float, "max"),
        (Param(1.0, unit=3), float, "unit"),
    ],
)
def test_a_wrong_param_is_refused_naming_the_argument(param, annotation, word):
    with pytest.raises(DeclarationError) as caught:
        param.describe("speed", annotation)
    assert "speed" in str(caught.value)
    assert word in str(caught.value)


FLOAT = {"name": "vds", "type": "float", "default": 0.1, "min": -1.0, "max": 1.0}
INT = {"name": "count", "type": "int", "default": 3, "min": 1}
BOOL = {"name": "hold", "type": "bool", "default": False}
STR = {"name": "way", "type": "str", "default": "up", "choices": ["up", "down"]}
PICK = {"name": "gain", "type": "float", "default": 1.0, "choices": [1.0, 10.0]}

# The table of F2. test_manifest.py runs the same table from a manifest (F13).
ACCEPTED = [
    (FLOAT, 0.5, 0.5),
    (FLOAT, 1, 1.0),
    (FLOAT, -1.0, -1.0),
    (INT, 1, 1),
    (INT, 10**6, 10**6),
    (BOOL, True, True),
    (STR, "down", "down"),
    (PICK, 10, 10.0),
]
REFUSED = [
    (FLOAT, 1.5),
    (FLOAT, -1.0001),
    (FLOAT, "0.5"),
    (FLOAT, True),
    (FLOAT, math.nan),
    (FLOAT, math.inf),
    (FLOAT, 10**400),
    (FLOAT, -(10**400)),
    (FLOAT, None),
    (INT, 0),
    (INT, 2.0),
    (INT, True),
    (BOOL, 1),
    (BOOL, "yes"),
    (STR, "sideways"),
    (STR, 3),
    (PICK, 5.0),
]


@pytest.mark.parametrize(("spec", "value", "expected"), ACCEPTED)
def test_accepted_values(spec, value, expected):
    result = check_value(spec, value)
    assert result == expected and type(result) is type(expected)


@pytest.mark.parametrize(("spec", "value"), REFUSED)
def test_refused_values_name_the_parameter(spec, value):
    with pytest.raises(ParameterError) as caught:
        check_value(spec, value)
    assert spec["name"] in str(caught.value)


def test_an_int_too_large_for_a_float_is_refused_like_any_non_finite_number():
    with pytest.raises(ParameterError, match="finite number"):
        check_value(FLOAT, 10**400)


def test_a_refusal_says_what_is_allowed():
    with pytest.raises(ParameterError, match="between -1.0 and 1.0"):
        check_value(FLOAT, 2.0)
    with pytest.raises(ParameterError, match="up, down"):
        check_value(STR, "sideways")


def test_check_values_fills_defaults_and_keeps_the_order():
    assert check_values([FLOAT, INT, BOOL], {"count": 5}) == {
        "vds": 0.1,
        "count": 5,
        "hold": False,
    }
    assert list(check_values([FLOAT, INT, BOOL], None)) == ["vds", "count", "hold"]


def test_an_unknown_parameter_is_refused_listing_the_real_ones():
    with pytest.raises(ParameterError) as caught:
        check_values([FLOAT, INT], {"vdd": 0.2})
    assert (
        "vdd" in str(caught.value)
        and "vds" in str(caught.value)
        and "count" in str(caught.value)
    )
