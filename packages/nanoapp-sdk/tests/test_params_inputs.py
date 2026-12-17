"""M9.1 A9, A11, A12: multi-select, slider and step on Param, as plain data and as rules."""

import pytest

from nanoapp_sdk import DeclarationError, Param, ParameterError, experiment
from nanoapp_sdk.spec import ManifestError, ParamSpec
from nanoapp_sdk.values import convert_values, fill_values

QUANTITIES = ("X", "Y", "R", "theta")


def _multi(default=("X", "R"), kind=list[str], choices=QUANTITIES, **options):
    return Param(default, choices=choices, **options).describe("q", kind)


def _value(spec, value):
    return fill_values([spec], {spec.name: value})[spec.name]


def test_multi_from_annotation():
    spec = _multi(min=1, max=3, choice_labels={"theta": "θ"})
    assert spec.to_data() == {
        "name": "q",
        "type": "list[str]",
        "default": ["X", "R"],
        "min": 1,
        "max": 3,
        "choices": ["X", "Y", "R", "theta"],
        "choice_labels": {"theta": "θ"},
        "label": "Q",
    }
    ints = Param([2], choices=[1, 2, 4]).describe("n", list[int])
    assert (ints.type, ints.default, ints.choices) == ("list[int]", [2], (1, 2, 4))
    floats = Param([1], choices=[1, 2.5]).describe("f", list[float])
    assert floats.type == "list[float]"
    assert [type(c) for c in floats.choices] == [float, float]
    assert [type(c) for c in floats.default] == [float]
    assert _multi(()).default == []  # none ticked at first


def test_multi_needs_choices():
    with pytest.raises(DeclarationError, match="choices"):
        Param(["X"]).describe("q", list[str])
    with pytest.raises(DeclarationError, match="choices"):
        Param([], choices=[]).describe("q", list[str])
    with pytest.raises(DeclarationError, match="default"):
        _multi(("X", "Z"))  # Z is not a choice
    with pytest.raises(DeclarationError, match="default"):
        _multi("X")  # a list of options, not one text
    with pytest.raises(DeclarationError, match="list\\[str\\]"):
        Param([True], choices=[True]).describe("q", list[bool])
    for key in ("unit", "slider", "step"):
        with pytest.raises(DeclarationError, match=key):
            _multi(**{key: "V" if key == "unit" else 1})


def test_multi_value_in_choice_order():
    spec = _multi(("R", "X"))
    assert spec.default == ["X", "R"]
    assert _value(spec, ["R", "Y", "X"]) == ["X", "Y", "R"]
    assert _value(spec, ["theta", "X", "X"]) == ["X", "theta"]
    floats = Param([], choices=[1, 2.5]).describe("f", list[float])
    assert _value(floats, [2.5, 1]) == [1.0, 2.5]
    assert [type(v) for v in _value(floats, [2.5, 1])] == [float, float]
    for bad in ("X", ["Z"], [1], None, [["X"]]):
        with pytest.raises(ParameterError):
            _value(spec, bad)
    with pytest.raises(ParameterError):
        _value(Param([], choices=[1, 2]).describe("n", list[int]), [True])


def test_multi_counts():
    spec = _multi(("X",), min=1, max=2)
    assert _value(spec, ["Y", "R"]) == ["Y", "R"]
    low, problem = spec.convert([])
    assert low is None and (problem.code, problem.facts) == ("too-few", {"min": 1})
    high, problem = spec.convert(["X", "Y", "R"])
    assert high is None and (problem.code, problem.facts) == ("too-many", {"max": 2})
    with pytest.raises(ParameterError, match="at least 1"):
        _value(spec, [])
    with pytest.raises(ParameterError, match="at most 2"):
        _value(spec, ["X", "Y", "R"])
    for options in (
        {"min": 3, "max": 2},
        {"min": 5},
        {"max": 5},
        {"min": 1.5},
        {"min": -1},
        {"max": True},
    ):
        with pytest.raises(DeclarationError, match="min|max"):
            _multi(**options)
    with pytest.raises(DeclarationError, match="default"):
        _multi(("X", "Y", "R"), max=2)
    with pytest.raises(DeclarationError, match="default"):
        _multi((), min=1)


def test_multi_in_when():
    def declare(*values):
        @experiment(name="E", columns={"x": "V"})
        def measure(
            run,
            q: list[str] = Param(["X"], choices=QUANTITIES),
            phase: float = Param(0.0, when=("q", list(values))),
        ):
            pass

        return measure.__nanoapp__.spec.parameters

    specs = declare("theta", "Y")
    assert specs[1].when.values == ("theta", "Y")
    assert convert_values(specs, {"q": ["X"]})[0] == {"q": ["X"]}
    assert convert_values(specs, {"q": ["X", "Y"]})[0] == {
        "q": ["X", "Y"],
        "phase": 0.0,
    }
    assert "phase" in convert_values(specs, {"q": ["theta"], "phase": 1})[0]
    assert convert_values(specs, {"q": [], "phase": 1})[0] == {"q": []}
    with pytest.raises(DeclarationError, match="Z"):
        declare("Z")


def test_slider_needs_bounds():
    spec = Param(0.004, unit="V", min=0.004, max=5, slider=True).describe("a", float)
    assert (spec.slider, spec.min, spec.max) == ("linear", 0.004, 5.0)
    assert Param(3, min=1, max=9, slider=True).describe("n", int).slider == "linear"
    assert Param(3, min=1, max=9, slider=False).describe("n", int).slider is None
    for options in ({"min": 0}, {"max": 9}, {}):
        with pytest.raises(DeclarationError, match="slider.*min.*max|min.*max.*slider"):
            Param(3, slider=True, **options).describe("n", int)
    for kind, value in ((str, "a"), (bool, True)):
        with pytest.raises(DeclarationError, match="slider"):
            Param(value, slider=True).describe("n", kind)
    with pytest.raises(DeclarationError, match="slider"):
        Param(3, min=1, max=9, slider="steep").describe("n", int)


def test_log_slider_needs_positive_min():
    spec = Param(137.0, min=0.001, max=102000, slider="log").describe("f", float)
    assert spec.slider == "log"
    for low in (0, -1):
        with pytest.raises(DeclarationError, match="log.*above 0|above 0.*log"):
            Param(5.0, min=low, max=10, slider="log").describe("f", float)


def test_step_positive_and_whole_for_int():
    wait = Param(1.0, unit="s", min=0.0, step=0.1).describe("wait", float)
    assert wait.step == 0.1 and Param(1, step=2).describe("n", int).step == 2
    assert Param(1.0, step=1).describe("w", float).step == 1.0
    for kind, default, step in (
        (float, 1.0, 0),
        (float, 1.0, -0.1),
        (int, 1, 0),
        (int, 1, 0.5),
        (int, 1, True),
        (float, 1.0, "0.1"),
        (float, 1.0, float("inf")),
    ):
        with pytest.raises(DeclarationError, match="step"):
            Param(default, step=step).describe("n", kind)
    for kind, value in ((str, "a"), (bool, True)):
        with pytest.raises(DeclarationError, match="step"):
            Param(value, step=1).describe("n", kind)


def test_new_keys_round_trip():
    specs = [
        Param(0.004, unit="V", min=0.004, max=5, step=0.001, slider=True).describe(
            "a", float
        ),
        Param(137.0, min=0.001, max=102000, slider="log").describe("f", float),
        Param(21, min=2, max=10001, step=1).describe("n", int),
        _multi(min=1),
        Param([1], choices=[1, 2]).describe("i", list[int]),
        Param([1.5], choices=[1.5]).describe("g", list[float]),
    ]
    assert (
        specs[0].to_data()["slider"] == "linear" and specs[0].to_data()["step"] == 0.001
    )
    assert specs[1].to_data()["slider"] == "log"
    for spec in specs:
        assert ParamSpec.from_data(spec.to_data()) == spec
    with pytest.raises(ManifestError, match="slider"):
        ParamSpec.from_data({**specs[0].to_data(), "slider": "steep"})
    with pytest.raises(ManifestError, match="step"):
        ParamSpec.from_data({**specs[0].to_data(), "step": 0})
