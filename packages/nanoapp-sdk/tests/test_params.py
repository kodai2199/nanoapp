"""F2: Param as plain data, and the one set of rules that accepts or refuses a value."""

import math
from dataclasses import replace

import pytest

from nanoapp_sdk import DeclarationError, Param, ParameterError
from nanoapp_sdk.spec import ParamSpec, When
from nanoapp_sdk.values import fill_values


def check_value(spec, value):
    """What `fill_values` makes of one given value: the converted value, or the refusal."""
    return fill_values([spec], {spec.name: value})[spec.name]


def test_a_param_becomes_plain_data_with_only_the_keys_given():
    spec = Param(0.1, unit="V", min=-1, max=1).describe("vds", float).to_data()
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
    assert Param(3).describe("n", int).to_data() == {
        "name": "n",
        "type": "int",
        "default": 3,
        "label": "N",
    }


def test_a_float_param_stores_whole_numbers_as_floats():
    spec = Param(-20, unit="V", choices=[-20, 20]).describe("vg", float).to_data()
    assert spec["default"] == -20.0 and type(spec["default"]) is float
    assert [type(c) for c in spec["choices"]] == [float, float]


def test_every_key_in_its_order():
    spec = (
        Param(
            "up", choices=["up", "down"], label="Direction", help="Which way to sweep"
        )
        .describe("way", str)
        .to_data()
    )
    assert list(spec) == ["name", "type", "default", "choices", "label", "help"]
    assert Param(True).describe("hold", bool).to_data() == {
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
        param.describe("speed", annotation).to_data()
    assert "speed" in str(caught.value)
    assert word in str(caught.value)


FLOAT = ParamSpec.from_data(
    {"name": "vds", "type": "float", "default": 0.1, "min": -1.0, "max": 1.0}
)
INT = ParamSpec.from_data({"name": "count", "type": "int", "default": 3, "min": 1})
BOOL = ParamSpec.from_data({"name": "hold", "type": "bool", "default": False})
STR = ParamSpec.from_data(
    {"name": "way", "type": "str", "default": "up", "choices": ["up", "down"]}
)
PICK = ParamSpec.from_data(
    {"name": "gain", "type": "float", "default": 1.0, "choices": [1.0, 10.0]}
)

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
    assert spec.name in str(caught.value)


def test_an_int_too_large_for_a_float_is_refused_like_any_non_finite_number():
    with pytest.raises(ParameterError, match="finite number"):
        check_value(FLOAT, 10**400)


def test_a_refusal_says_what_is_allowed():
    with pytest.raises(ParameterError, match="between -1.0 and 1.0"):
        check_value(FLOAT, 2.0)
    with pytest.raises(ParameterError, match="up, down"):
        check_value(STR, "sideways")


def test_check_values_fills_defaults_and_keeps_the_order():
    assert fill_values([FLOAT, INT, BOOL], {"count": 5}) == {
        "vds": 0.1,
        "count": 5,
        "hold": False,
    }
    assert list(fill_values([FLOAT, INT, BOOL], None)) == ["vds", "count", "hold"]


def test_an_unknown_parameter_is_refused_listing_the_real_ones():
    with pytest.raises(ParameterError) as caught:
        fill_values([FLOAT, INT], {"vdd": 0.2})
    assert (
        "vdd" in str(caught.value)
        and "vds" in str(caught.value)
        and "count" in str(caught.value)
    )


# M6.4 F10: group and when -----------------------------------------------------------


def test_group_and_when_are_plain_data_after_the_label_and_help():
    spec = (
        Param(1.0, label="Start", group="Sweep", when=("use", ["inner", "outer"]))
        .describe("start", float)
        .to_data()
    )
    assert spec["group"] == "Sweep"
    assert spec["when"] == {"name": "use", "values": ["inner", "outer"]}
    assert list(spec) == ["name", "type", "default", "label", "group", "when"]


def test_a_single_value_in_when_becomes_a_list_and_a_group_may_have_languages():
    spec = (
        Param(0.0, group={"en": "Timing", "it": "Tempi"}, when=("use", "fixed"))
        .describe("value", float)
        .to_data()
    )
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
        Param(1.0, **change).describe("x", float).to_data()
    assert word in str(caught.value)


def test_a_field_whose_condition_is_false_is_left_out_and_not_defaulted():
    use = ParamSpec.from_data(
        {
            "name": "use",
            "type": "str",
            "default": "fixed",
            "choices": ["fixed", "inner"],
        }
    )
    value = ParamSpec.from_data(
        {
            "name": "value",
            "type": "float",
            "default": 1.0,
            "min": 0.0,
            "when": {"name": "use", "values": ["fixed"]},
        }
    )
    start = ParamSpec.from_data(
        {
            "name": "start",
            "type": "float",
            "default": 0.0,
            "when": {"name": "use", "values": ["inner"]},
        }
    )
    assert fill_values([use, value, start], None) == {"use": "fixed", "value": 1.0}
    assert fill_values([use, value, start], {"use": "inner"}) == {
        "use": "inner",
        "start": 0.0,
    }


def test_a_value_given_for_a_hidden_field_is_ignored_even_if_it_is_wrong():
    use = ParamSpec.from_data({"name": "use", "type": "str", "default": "a"})
    other = ParamSpec.from_data(
        {
            "name": "other",
            "type": "float",
            "default": 1.0,
            "when": {"name": "use", "values": ["b"]},
        }
    )
    assert fill_values([use, other], {"other": "junk"}) == {"use": "a"}
    with pytest.raises(ParameterError, match="unknown parameter 'nope'"):
        fill_values([use, other], {"nope": 1})


def test_a_condition_may_refer_to_a_field_later_in_the_list_and_to_a_given_value():
    shown = ParamSpec.from_data(
        {
            "name": "shown",
            "type": "int",
            "default": 3,
            "when": {"name": "flag", "values": [True]},
        }
    )
    flag = ParamSpec.from_data({"name": "flag", "type": "bool", "default": False})
    assert list(fill_values([shown, flag], {"flag": True})) == ["shown", "flag"]
    assert fill_values([shown, flag], None) == {"flag": False}


def test_a_field_hidden_by_a_hidden_field_stays_hidden():
    a = ParamSpec.from_data({"name": "a", "type": "str", "default": "x"})
    b = ParamSpec.from_data(
        {
            "name": "b",
            "type": "str",
            "default": "y",
            "when": {"name": "a", "values": ["z"]},
        }
    )
    c = ParamSpec.from_data(
        {
            "name": "c",
            "type": "str",
            "default": "w",
            "when": {"name": "b", "values": ["y"]},
        }
    )
    assert fill_values([a, b, c], None) == {"a": "x"}


def test_a_hidden_field_is_not_checked_but_a_shown_one_is():
    use = ParamSpec.from_data({"name": "use", "type": "bool", "default": True})
    n = ParamSpec.from_data(
        {
            "name": "n",
            "type": "int",
            "default": 1,
            "min": 0,
            "when": {"name": "use", "values": [True]},
        }
    )
    with pytest.raises(ParameterError, match="parameter 'n'"):
        fill_values([use, n], {"n": -1})
    assert fill_values([use, n], {"use": False, "n": -1}) == {"use": False}


def test_a_condition_on_an_unknown_field_is_refused():
    n = ParamSpec.from_data(
        {
            "name": "n",
            "type": "int",
            "default": 1,
            "when": {"name": "zzz", "values": [1]},
        }
    )
    with pytest.raises(ParameterError, match="zzz"):
        fill_values([n], None)


# Review fixes ---------------------------------------------------------------


def test_when_compares_the_type_as_well_as_the_value():
    switch = ParamSpec.from_data({"name": "n", "type": "bool", "default": True})
    flag = ParamSpec.from_data({"name": "x", "type": "float", "default": 1.0})
    for values, shown in (([1], False), ([True], True), (["1"], False)):
        dependent = replace(flag, when=When("n", tuple(values)))
        assert ("x" in fill_values([switch, dependent], None)) is shown
    number = ParamSpec.from_data({"name": "n", "type": "int", "default": 1})
    for values, shown in (([True], False), (["1"], False), ([1], True)):
        dependent = replace(flag, when=When("n", tuple(values)))
        assert ("x" in fill_values([number, dependent], None)) is shown
    text = ParamSpec.from_data({"name": "n", "type": "str", "default": "1"})
    dependent = replace(flag, when=When("n", (1,)))
    assert "x" not in fill_values([text, dependent], None)


def test_when_still_matches_a_whole_float_given_as_an_int_on_plain_data():
    gain = ParamSpec.from_data({"name": "g", "type": "float", "default": 10.0})
    dependent = ParamSpec.from_data(
        {
            "name": "x",
            "type": "float",
            "default": 1.0,
            "when": {"name": "g", "values": [10]},
        }
    )
    assert "x" in fill_values([gain, dependent], None)


@pytest.mark.parametrize("group", ["", "   ", {"en": " "}])
def test_an_empty_group_is_refused_like_an_empty_name(group):
    with pytest.raises(DeclarationError, match="argument 'x': group"):
        Param(1.0, group=group).describe("x", float).to_data()
