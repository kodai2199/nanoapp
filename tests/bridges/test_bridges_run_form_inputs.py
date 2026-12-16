"""The form's new inputs on the Run bridge (M9.1, B1): a multi-select is a field of kind `multi`
holding a list in the choices' order, a number may carry a slider and arrows (`slider`, `step`)."""

from __future__ import annotations

from typing import Any

from nanoapp_core.experiments import check_parameter_specs
from nanoapp_core.formcheck import FormResult
from tests.bridges.test_bridges_run_roles import change, offering
from tests.bridges_support import until
from tests.run_support import RunSet
from tools.fakes.run import _flaw, make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"
MULTI = {
    "name": "q", "label": "Quantities", "type": "list[str]", "default": ["X", "Y"],
    "choices": ["X", "Y", "R", "theta"], "choice_labels": {"theta": "θ"}, "min": 1, "max": 3,
}  # fmt: skip
HARMONICS = {
    "name": "h", "type": "list[int]", "choices": [1, 2, 3], "default": [], "label": "Harmonics",
}  # fmt: skip
AMPLITUDE = {
    "name": "amp", "type": "float", "unit": "V", "default": 0.5, "min": 0.004, "max": 5.0,
    "slider": "linear", "step": 0.1, "label": "Amplitude",
}  # fmt: skip
FREQUENCY = {
    "name": "freq", "type": "float", "unit": "Hz", "default": 137.0, "min": 0.001, "max": 1000.0,
    "slider": "log", "label": "Frequency",
}  # fmt: skip
PLAIN = {"name": "n", "type": "int", "default": 3, "label": "Points"}
OFFER = make_offer(parameters=(MULTI, HARMONICS, AMPLITUDE, FREQUENCY, PLAIN))


def opened(rs: RunSet) -> Any:
    """The experiment with the new inputs open, its checks the real core's; the control."""
    control = offering(rs, OFFER)

    def real(request: Any) -> FormResult:
        _, problems = check_parameter_specs(list(OFFER.parameters), request.values)
        flaws = tuple(_flaw(name, problem) for name, problem in problems.items())
        return FormResult(flaws, None, None, request)

    control.form_hook = real
    rs.experiments.open(REF)
    until(lambda: rs.run.experiment.get("parameters"), what="the form")
    until(lambda: not rs.run.launching(), what="the last read")
    return control


def fields(rs: RunSet) -> dict[str, dict[str, Any]]:
    return {p["name"]: p for p in rs.run.experiment["parameters"]}


def test_multi_field(run_set: RunSet) -> None:
    opened(run_set)
    shown = fields(run_set)
    q = shown["q"]
    assert q["kind"] == "multi"
    assert q["choices"] == ["X", "Y", "R", "theta"]
    assert q["choiceLabels"] == ["X", "Y", "R", "θ"]
    assert (q["min"], q["max"]) == (1, 3)  # counts of ticked options
    assert q["default"] == ["X", "Y"]
    assert run_set.run.values["q"] == ["X", "Y"]
    # a list of numbers: choices as text, like a choice's; none ticked at first
    assert shown["h"]["kind"] == "multi" and shown["h"]["choices"] == ["1", "2", "3"]
    assert run_set.run.values["h"] == []


def test_multi_saved_in_choice_order(run_set: RunSet) -> None:
    control = opened(run_set)
    run = run_set.run
    request = change(run_set, control, lambda: run.setValue("q", ["theta", "X"]))
    assert run.values["q"] == ["X", "theta"]  # the choices' order, not the ticking's
    assert request.values["q"] == ["X", "theta"]
    # numbers go to the core as numbers, in order
    request = change(run_set, control, lambda: run.setValue("h", ["3", "1"]))
    assert request.values["h"] == [1, 3]
    converted, problems = check_parameter_specs(list(OFFER.parameters), request.values)
    assert (
        problems == {} and converted["h"] == [1, 3] and converted["q"] == ["X", "theta"]
    )
    # defaults put it back
    change(run_set, control, run.defaults)
    assert run.values["q"] == ["X", "Y"] and run.values["h"] == []


def test_multi_count_errors(run_set: RunSet) -> None:
    control = opened(run_set)
    run = run_set.run
    change(run_set, control, lambda: run.setValue("q", []))
    until(lambda: "q" in run.problems, what="too few")
    assert run.problems["q"]["code"] == "too-few" and run.problems["q"]["facts"] == {
        "min": 1
    }
    assert not run.canStart
    change(run_set, control, lambda: run.setValue("q", ["X", "Y", "R", "theta"]))
    until(lambda: run.problems.get("q", {}).get("code") == "too-many", what="too many")
    assert run.problems["q"]["facts"] == {"max": 3}
    change(run_set, control, lambda: run.setValue("q", ["R"]))
    until(lambda: "q" not in run.problems, what="no problem")


def test_slider_and_step_in_field(run_set: RunSet) -> None:
    opened(run_set)
    shown = fields(run_set)
    assert (shown["amp"]["slider"], shown["amp"]["step"]) == ("linear", 0.1)
    assert (shown["freq"]["slider"], shown["freq"]["step"]) == ("log", 0)
    assert (shown["n"]["slider"], shown["n"]["step"]) == (
        "",
        0,
    )  # none asked: no slider, no arrows
    assert shown["amp"]["kind"] == "number" and shown["n"]["kind"] == "integer"
    assert run_set.run.values["amp"] == "0.5"  # the number stays text, typed freely
