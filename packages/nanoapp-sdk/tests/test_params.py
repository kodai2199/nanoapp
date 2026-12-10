"""F2: Param as plain data, and the one set of rules that accepts or refuses a value."""

import math

import pytest

from nanoapp_sdk import DeclarationError, Param, ParameterError
from nanoapp_sdk.declare.params import check_value, check_values


def test_a_param_becomes_plain_data_with_only_the_keys_given():
    spec = Param(0.1, unit="V", min=-1, max=1).describe("vds", float)
    assert spec == {
        "name": "vds",
        "type": "float",
        "unit": "V",
        "default": 0.1,
        "min": -1.0,
        "max": 1.0,
        "label": "Vds",
    }
    assert list(spec) == [
        "name",
        "type",
        "unit",
        "default",
        "min",
        "max",
        "label",
    ]
    assert Param(3).describe("n", int) == {
        "name": "n",
        "type": "int",
        "default": 3,
        "label": "N",
    }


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
        "label": "Hold",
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


# M6.4 F10: group and when -----------------------------------------------------------


def test_group_and_when_are_plain_data_after_the_label_and_help():
    spec = Param(
        1.0, label="Start", group="Sweep", when=("use", ["inner", "outer"])
    ).describe("start", float)
    assert spec["group"] == "Sweep"
    assert spec["when"] == {"name": "use", "values": ["inner", "outer"]}
    assert list(spec) == ["name", "type", "default", "label", "group", "when"]


def test_a_single_value_in_when_becomes_a_list_and_a_group_may_have_languages():
    spec = Param(
        0.0, group={"en": "Timing", "it": "Tempi"}, when=("use", "fixed")
    ).describe("value", float)
    assert spec["when"] == {"name": "use", "values": ["fixed"]}
    assert spec["group"] == {"en": "Timing", "it": "Tempi"}


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"group": 3}, "group"),
        ({"group": {"it": "x"}}, "group"),
        ({"when": "use"}, "when"),
        ({"when": ("use",)}, "when"),
        ({"when": (3, "a")}, "when"),
        ({"when": ("", "a")}, "when"),
        ({"when": ("use", [])}, "when"),
        ({"when": ("use", [object()])}, "when"),
        ({"when": ("x", "a")}, "itself"),
    ],
)
def test_a_wrong_group_or_when_is_refused_naming_the_argument(change, word):
    with pytest.raises(DeclarationError, match="argument 'x'") as caught:
        Param(1.0, **change).describe("x", float)
    assert word in str(caught.value)


def test_a_field_whose_condition_is_false_is_left_out_and_not_defaulted():
    use = {
        "name": "use",
        "type": "str",
        "default": "fixed",
        "choices": ["fixed", "inner"],
    }
    value = {
        "name": "value",
        "type": "float",
        "default": 1.0,
        "min": 0.0,
        "when": {"name": "use", "values": ["fixed"]},
    }
    start = {
        "name": "start",
        "type": "float",
        "default": 0.0,
        "when": {"name": "use", "values": ["inner"]},
    }
    assert check_values([use, value, start], None) == {"use": "fixed", "value": 1.0}
    assert check_values([use, value, start], {"use": "inner"}) == {
        "use": "inner",
        "start": 0.0,
    }


def test_a_value_given_for_a_hidden_field_is_ignored_even_if_it_is_wrong():
    use = {"name": "use", "type": "str", "default": "a"}
    other = {
        "name": "other",
        "type": "float",
        "default": 1.0,
        "when": {"name": "use", "values": ["b"]},
    }
    assert check_values([use, other], {"other": "junk"}) == {"use": "a"}
    with pytest.raises(ParameterError, match="unknown parameter 'nope'"):
        check_values([use, other], {"nope": 1})


def test_a_condition_may_refer_to_a_field_later_in_the_list_and_to_a_given_value():
    shown = {
        "name": "shown",
        "type": "int",
        "default": 3,
        "when": {"name": "flag", "values": [True]},
    }
    flag = {"name": "flag", "type": "bool", "default": False}
    assert list(check_values([shown, flag], {"flag": True})) == ["shown", "flag"]
    assert check_values([shown, flag], None) == {"flag": False}


def test_a_field_hidden_by_a_hidden_field_stays_hidden():
    a = {"name": "a", "type": "str", "default": "x"}
    b = {
        "name": "b",
        "type": "str",
        "default": "y",
        "when": {"name": "a", "values": ["z"]},
    }
    c = {
        "name": "c",
        "type": "str",
        "default": "w",
        "when": {"name": "b", "values": ["y"]},
    }
    assert check_values([a, b, c], None) == {"a": "x"}


def test_a_hidden_field_is_not_checked_but_a_shown_one_is():
    use = {"name": "use", "type": "bool", "default": True}
    n = {
        "name": "n",
        "type": "int",
        "default": 1,
        "min": 0,
        "when": {"name": "use", "values": [True]},
    }
    with pytest.raises(ParameterError, match="parameter 'n'"):
        check_values([use, n], {"n": -1})
    assert check_values([use, n], {"use": False, "n": -1}) == {"use": False}


def test_a_condition_on_an_unknown_field_is_refused():
    n = {
        "name": "n",
        "type": "int",
        "default": 1,
        "when": {"name": "zzz", "values": [1]},
    }
    with pytest.raises(ParameterError, match="zzz"):
        check_values([n], None)


# Review fixes ---------------------------------------------------------------


def test_when_compares_the_type_as_well_as_the_value():
    switch = {"name": "n", "type": "bool", "default": True}
    flag = {"name": "x", "type": "float", "default": 1.0}
    for values, shown in (([1], False), ([True], True), (["1"], False)):
        dependent = {**flag, "when": {"name": "n", "values": values}}
        assert ("x" in check_values([switch, dependent], None)) is shown
    number = {"name": "n", "type": "int", "default": 1}
    for values, shown in (([True], False), (["1"], False), ([1], True)):
        dependent = {**flag, "when": {"name": "n", "values": values}}
        assert ("x" in check_values([number, dependent], None)) is shown
    text = {"name": "n", "type": "str", "default": "1"}
    dependent = {**flag, "when": {"name": "n", "values": [1]}}
    assert "x" not in check_values([text, dependent], None)


def test_when_still_matches_a_whole_float_given_as_an_int_on_plain_data():
    gain = {"name": "g", "type": "float", "default": 10.0}
    dependent = {
        "name": "x",
        "type": "float",
        "default": 1.0,
        "when": {"name": "g", "values": [10]},
    }
    assert "x" in check_values([gain, dependent], None)


@pytest.mark.parametrize("group", ["", "   ", {"en": " "}])
def test_an_empty_group_is_refused_like_an_empty_name(group):
    with pytest.raises(DeclarationError, match="argument 'x': group"):
        Param(1.0, group=group).describe("x", float)
