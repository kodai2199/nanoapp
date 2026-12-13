"""The functions that run a whole list of parameters: `resolve`, `*_values`, `parse_number`."""

import pytest

from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.spec import ParamSpec, When
from nanoapp_sdk.values import (
    convert_values,
    fill_values,
    parse_number,
    resolve,
    shown_values,
)

USE = ParamSpec("use", "str", default="fixed")
VALUE = ParamSpec("value", "float", default=1.0, when=When("use", ("fixed",)))
COUNT = ParamSpec("n", "int", default=1, min=0)


def test_parse_number_reads_typed_numbers_and_nothing_else():
    assert parse_number(" 1,5e3 ") == 1500.0
    assert parse_number("1,000") == 1.0  # a comma is never a thousands separator
    for text in ("1 000", "1_0", "nan", "inf", "1,0,0", "", 3):
        assert parse_number(text) is None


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


def test_shown_values_counts_a_bad_value_as_the_default():
    assert shown_values([COUNT], {"n": -1}) == {"n": 1}
    assert shown_values([USE, VALUE], {"use": "inner"}) == {"use": "inner"}


def test_fill_values_refuses_a_name_no_parameter_has_listing_the_real_ones():
    with pytest.raises(ParameterError, match=r"unknown parameter 'm'.*are: n"):
        fill_values([COUNT], {"m": 1})


def test_fill_values_refuses_a_when_that_names_no_parameter():
    with pytest.raises(ParameterError, match="no such parameter"):
        fill_values([VALUE], {})
