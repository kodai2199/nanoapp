"""The Run bridge's drawings (M9.1, B2): the small drawings an experiment's author declares beside a
heading (or beside the fields with no heading) come in the plan's reply and reach the page as
`Run.drawings`, heading name to paths; the plan's levels are keyed by pick. Fake control."""

from __future__ import annotations

import dataclasses
from typing import Any

from nanoapp_core.formcheck import PlanResult
from nanoapp_core.runcontrol import Request

from tests.bridges_support import until
from tests.run_support import RunSet, open_project
from tools.fakes import run as run_fake
from tools.fakes.run import make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"


def path(*levels: float, dashed: bool = False) -> dict[str, Any]:
    return {"levels": list(levels), "dashed": dashed}


def answer(request: Request) -> PlanResult:
    """A drawing beside "Direction" that follows the form, and one beside the loose fields."""
    top = float(request.values["vds"])
    return PlanResult(
        {"gate": (0.0, top)},
        {"gate": 2},
        drawings={
            "Direction": [path(0.0, top, 0.0), path(top, 0.0, dashed=True)],
            "": [path(top)],
        },
        request=request,
    )


def opened(rs: RunSet, hook: Any = answer, **declared: Any) -> Any:
    """The experiment open with a spec: `declared` replaces its fields (`plan=False, drawing=True`)."""

    def setup(control: Any) -> None:
        control.offer_list = [make_offer()]
        control.plan_hook = hook
        control.specs[REF] = dataclasses.replace(run_fake.plan_spec(), **declared)

    rs.controls.setup = setup
    control = open_project(rs)
    rs.experiments.open(REF)
    return control


def test_drawings_follow_the_form(run_set: RunSet) -> None:
    opened(run_set)
    until(lambda: run_set.run.drawings, what="the drawings")
    assert run_set.run.drawings == {
        "Direction": [path(0.0, 0.1, 0.0), path(0.1, 0.0, dashed=True)],
        "": [path(0.1)],
    }
    run_set.run.setValue("vds", "0.4")
    until(lambda: run_set.run.drawings["Direction"][0]["levels"][1] == 0.4, what="new")
    assert run_set.run.drawings[""] == [path(0.4)]


def test_a_drawing_without_a_plan_is_asked_and_drawn(run_set: RunSet) -> None:
    control = opened(run_set, plan=False, drawing=True)
    until(lambda: run_set.run.drawings, what="the drawings")
    assert control.called("plan") and run_set.run.plan["levels"] == {"gate": [0.0, 0.1]}


def test_a_heading_drawing_in_the_manifest_asks_too(run_set: RunSet) -> None:
    spec = run_fake.plan_spec()
    marked = tuple(dataclasses.replace(p, drawing=True) for p in spec.parameters[:1])
    control = opened(run_set, plan=False, parameters=marked + spec.parameters[1:])
    until(lambda: run_set.run.drawings, what="the drawings")
    assert control.called("plan")


def test_no_plan_and_no_drawing_asks_nothing(run_set: RunSet) -> None:
    control = opened(run_set, plan=False)
    until(lambda: run_set.run.folderName, what="the first check")
    assert control.called("plan") == [] and run_set.run.drawings == {}


def test_failed_drawing_leaves_none(run_set: RunSet) -> None:
    mode = {"now": "ok"}

    def hook(request: Request) -> PlanResult:
        found = answer(request)
        if mode["now"] == "dropped":  # the worker left the failed one out
            return dataclasses.replace(
                found, drawings={"": found.drawings[""]}, request=request
            )
        if mode["now"] == "error":
            return PlanResult(
                error={"type": "KeyError", "message": "x"}, request=request
            )
        return found

    control = opened(run_set, hook)
    until(lambda: set(run_set.run.drawings) == {"Direction", ""}, what="both")
    mode["now"] = "dropped"
    run_set.run.setValue("vds", "0.3")
    until(lambda: set(run_set.run.drawings) == {""}, what="the one that is left")
    assert (
        run_set.run.plan["levels"]["gate"][-1] == 0.3
    )  # the plan is shown all the same
    mode["now"] = "error"
    run_set.run.setValue("vds", "0.5")
    until(lambda: len(control.called("plan")) == 3, what="the error")
    until(lambda: run_set.run.drawings == {}, what="none")


def test_another_experiment_clears_the_drawings(run_set: RunSet) -> None:
    def setup(control: Any) -> None:
        control.offer_list = [make_offer(), make_offer(entry="mod:other", name="Other")]
        control.plan_hook = answer
        control.specs[REF] = run_fake.plan_spec()

    run_set.controls.setup = setup
    open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.drawings, what="the drawings")
    run_set.experiments.open("plug:mod:other")
    until(lambda: run_set.run.drawings == {}, what="none")


def test_plan_levels_per_pick(run_set: RunSet) -> None:
    """A plan keyed by pick ("aux[1]") and by parameter reaches the page as the worker keyed it."""

    def hook(request: Request) -> PlanResult:
        return PlanResult(
            {"sine": (0.1, 0.2), "aux[1]": (0.0, 1.0, 2.0), "frequency": (10.0,)},
            {"sine": 2, "aux[1]": 3, "frequency": 1},
            request=request,
        )

    opened(run_set, hook)
    until(lambda: run_set.run.plan, what="the plan")
    shown = run_set.run.plan
    assert shown["levels"] == {
        "sine": [0.1, 0.2],
        "aux[1]": [0.0, 1.0, 2.0],
        "frequency": [10.0],
    }
    assert shown["counts"] == {"sine": 2, "aux[1]": 3, "frequency": 1}
    assert shown["points"] == 3
