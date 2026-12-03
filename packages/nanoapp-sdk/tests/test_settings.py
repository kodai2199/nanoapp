"""M6.4 F4: Settings, a class of Params that a role carries."""

from __future__ import annotations

import pytest

from nanoapp_sdk import DeclarationError, File, Param, ParameterError
from nanoapp_sdk.params import Settings


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner", "outer"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))
    start: float = Param(
        -1.0, unit="V", when=("use", ["inner", "outer"]), group="Sweep"
    )
    points: int = Param(11, min=2, when=("use", ["inner", "outer"]), group="Sweep")


def test_describe_lists_the_fields_in_class_order_as_plain_data():
    specs = Source.describe()
    assert [s["name"] for s in specs] == ["use", "value", "start", "points"]
    assert specs[0] == {
        "name": "use",
        "type": "str",
        "default": "fixed",
        "choices": ["fixed", "inner", "outer"],
    }
    assert specs[1]["when"] == {"name": "use", "values": ["fixed"]}
    assert specs[2]["group"] == "Sweep" and specs[2]["unit"] == "V"


def test_from_values_gives_attributes_and_as_dict_for_the_fields_that_show():
    got = Source.from_values({"value": 0.5})
    assert got.use == "fixed" and got.value == 0.5
    assert got.as_dict() == {"use": "fixed", "value": 0.5}
    swept = Source.from_values({"use": "inner", "points": 5})
    assert swept.as_dict() == {"use": "inner", "start": -1.0, "points": 5}
    assert Source.from_values(None).as_dict() == {"use": "fixed", "value": 0.0}


def test_a_hidden_field_has_no_value_and_says_why():
    got = Source.from_values({})
    with pytest.raises(AttributeError, match="start"):
        got.start
    with pytest.raises(AttributeError, match="nope"):
        got.nope


def test_a_wrong_value_is_a_parameter_error_and_an_unknown_one_too():
    with pytest.raises(ParameterError, match="points"):
        Source.from_values({"use": "inner", "points": 1})
    with pytest.raises(ParameterError, match="unknown parameter 'zzz'"):
        Source.from_values({"zzz": 1})


def test_a_subclass_adds_to_the_fields():
    class Plus(Source):
        extra: bool = Param(True)

    assert [s["name"] for s in Plus.describe()] == [
        "use",
        "value",
        "start",
        "points",
        "extra",
    ]


def test_a_field_without_a_type_is_refused_naming_the_class_and_field():
    class Bare(Settings):
        x = Param(1.0)

    with pytest.raises(DeclarationError, match=r"Bare.*'x'"):
        Bare.describe()


def test_a_wrong_param_is_refused_naming_the_class_and_field():
    class Wrong(Settings):
        x: float = Param("one")

    with pytest.raises(DeclarationError, match=r"Wrong.*'x'"):
        Wrong.describe()


def test_a_file_field_is_refused():
    class WithFile(Settings):
        table: File = Param(suffixes=(".csv",))

    with pytest.raises(DeclarationError, match=r"WithFile.*'table'.*File"):
        WithFile.describe()


def test_when_must_name_a_field_of_the_same_settings():
    class Lost(Settings):
        x: float = Param(1.0, when=("elsewhere", "a"))

    with pytest.raises(DeclarationError, match=r"Lost.*'x'.*elsewhere"):
        Lost.describe()


def test_when_values_must_fit_the_type_of_the_field_they_name():
    class Odd(Settings):
        n: int = Param(1)
        x: float = Param(1.0, when=("n", "one"))

    with pytest.raises(DeclarationError, match=r"Odd.*'x'.*'n'"):
        Odd.describe()


def test_when_values_of_a_float_field_are_stored_as_floats():
    class Level(Settings):
        gain: float = Param(1.0, choices=(1, 10))
        trim: float = Param(0.0, when=("gain", 10))

    assert Level.describe()[1]["when"] == {"name": "gain", "values": [10.0]}
    assert Level.from_values({"gain": 10}).as_dict() == {"gain": 10.0, "trim": 0.0}
    assert Level.from_values({}).as_dict() == {"gain": 1.0}


def test_when_may_not_name_itself_or_loop():
    class Loop(Settings):
        a: str = Param("x", when=("b", "x"))
        b: str = Param("x", when=("a", "x"))

    with pytest.raises(DeclarationError, match="Loop"):
        Loop.describe()
