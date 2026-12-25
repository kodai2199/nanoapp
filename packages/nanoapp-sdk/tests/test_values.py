"""The functions that run a whole list of parameters: `resolve`, `*_values`, `parse_number`."""

from nanoapp_sdk.spec import ParamSpec, When
from nanoapp_sdk.values import (
    convert_values,
    resolve,
    shown_values,
)

USE = ParamSpec("use", "str", default="fixed")
VALUE = ParamSpec("value", "float", default=1.0, when=When("use", ("fixed",)))
COUNT = ParamSpec("n", "int", default=1, min=0)


def test_resolve_asks_only_for_the_parameters_shown():
    assert list(resolve([USE, VALUE], lambda spec: (spec.default, None))) == [
        "use",
        "value",
    ]
    assert list(resolve([USE, VALUE], lambda spec: ("inner", None))) == ["use"]


def test_a_when_that_loops_or_names_nothing_hides_its_field():
    loops = ParamSpec("a", "str", default="x", when=When("a", ("x",)))
    lost = ParamSpec("b", "str", default="x", when=When("nowhere", ("x",)))
    assert resolve([loops, lost], lambda spec: (spec.default, None)) == {}


def test_convert_values_reports_what_is_wrong_and_fills_what_is_missing():
    assert convert_values([COUNT], {"n": "-1"})[1]["n"].code == "below-min"
    assert convert_values([COUNT], {}) == ({"n": 1}, {})
    assert convert_values([COUNT], {"m": 1})[1]["m"].code == "unknown-parameter"


def test_an_optional_number_left_empty_in_a_form_is_none():
    spec = ParamSpec("x", "float", default=None, optional=True)
    assert convert_values([spec], {"x": " "}) == ({"x": None}, {})
    assert convert_values([spec], {"x": ""}, form=False)[1]["x"].code == "wrong-type"


def test_shown_values_counts_a_bad_value_as_the_default():
    assert shown_values([COUNT], {"n": -1}) == {"n": 1}
    assert shown_values([USE, VALUE], {"use": "inner"}) == {"use": "inner"}
