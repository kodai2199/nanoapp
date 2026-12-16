"""The Run bridge's plan (M8.2 B, R9): an experiment that declares `plan` has the levels its run
will set asked of the control as the form changes, and the page gets them thinned, counted and
timed; the headings (R8) of fet-sweeps come with the form. Fake control; no real instrument."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from nanoapp_core import plugins
from nanoapp_core.experiments import offers
from nanoapp_core.formcheck import PlanResult
from nanoapp_core.runcontrol import Request

from tests.bridges_support import until
from tests.run_support import RunSet, open_project
from tools.fakes import run as run_fake
from tools.fakes.run import make_offer

from nanoapp.bridges.run.fields import _experiment_map


REAL_PLUGINS = Path(__file__).parents[2] / "plugins"

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def answer(request: Request) -> PlanResult:
    """A plan that follows the form: the gate goes from 0 to the `vds` value, in 3 levels."""
    top = float(request.values["vds"])
    return PlanResult(
        {"gate": (0.0, top / 2, top), "drain": (0.1,)},
        {"gate": 3_000_001, "drain": 1},
        1.5,
        3_000_000,
        request=request,
    )


def opened(rs: RunSet, hook: Any = answer, *, declares: bool = True) -> Any:
    def setup(control: Any) -> None:
        control.offer_list = [make_offer()]
        control.plan_hook = hook
        if declares:
            control.specs["plug:mod:exp"] = run_fake.plan_spec()

    rs.controls.setup = setup
    control = open_project(rs)
    rs.experiments.open("plug:mod:exp")
    return control


def test_an_experiment_without_a_plan_asks_nothing_and_shows_no_plan(
    run_set: RunSet,
) -> None:
    control = opened(run_set, declares=False)
    until(lambda: run_set.run.folderName, what="the first check")
    assert run_set.run.experiment["plans"] is False
    assert run_set.run.plan == {} and control.called("plan") == []


def test_the_levels_are_asked_in_the_background_and_shown_with_count_and_time(
    run_set: RunSet,
) -> None:
    control = opened(run_set)
    until(lambda: run_set.run.plan, what="the plan")
    assert run_set.run.experiment["plans"] is True
    shown = run_set.run.plan
    assert shown["levels"] == {"gate": [0.0, 0.05, 0.1], "drain": [0.1]}
    assert shown["counts"] == {"gate": 3_000_001, "drain": 1}
    assert shown["points"] == 3_000_000 and shown["seconds"] == 1.5
    assert control.threads["plan"] != threading.main_thread().name


def test_without_a_point_count_the_longest_role_gives_it(run_set: RunSet) -> None:
    def hook(request: Request) -> PlanResult:
        return PlanResult({"gate": (0.0, 1.0)}, {"gate": 7}, request=request)

    opened(run_set, hook)
    until(lambda: run_set.run.plan, what="the plan")
    assert run_set.run.plan["points"] == 7 and run_set.run.plan["seconds"] is None


def test_a_changed_value_asks_again_and_the_newest_answer_is_the_one_shown(
    run_set: RunSet,
) -> None:
    opened(run_set)
    until(lambda: run_set.run.plan, what="the first plan")
    run_set.run.setValue("vds", "0.4")
    until(lambda: run_set.run.plan["levels"]["gate"][-1] == 0.4, what="the new plan")


def test_an_answer_for_a_form_that_went_on_is_dropped(run_set: RunSet) -> None:
    gate = threading.Event()
    control = opened(run_set)
    until(lambda: run_set.run.plan, what="the first plan")
    control.plan_gate = gate
    run_set.run.setValue("vds", "0.4")
    until(lambda: len(control.called("plan")) == 2, what="the held ask")
    run_set.run.setValue("vds", "0.6")
    gate.set()
    until(lambda: run_set.run.plan["levels"]["gate"][-1] == 0.6, what="the latest plan")
    assert run_set.run.plan["levels"]["gate"][-1] == 0.6


def test_a_form_that_does_not_fit_or_a_failing_plan_shows_no_plan(
    run_set: RunSet,
) -> None:
    problem = {"field": "vds", "message": "too high"}
    mode = {"now": "problems"}

    def hook(request: Request) -> PlanResult:
        if mode["now"] == "problems":
            return PlanResult(problems=(problem,), request=request)
        if mode["now"] == "error":
            return PlanResult(
                error={"type": "KeyError", "message": "boom"}, request=request
            )
        return answer(request)

    control = opened(run_set, hook)
    until(lambda: control.called("plan"), what="the first ask")
    until(lambda: not run_set.run.launching("plan"), what="the answer")
    assert run_set.run.plan == {}
    mode["now"] = "error"
    run_set.run.setValue("vds", "0.3")
    until(
        lambda: len(control.called("plan")) == 2 and not run_set.run.launching("plan"),
        what="the error",
    )
    assert run_set.run.plan == {}
    mode["now"] = "ok"
    run_set.run.setValue("vds", "0.5")
    until(lambda: run_set.run.plan, what="the plan back")


def test_another_experiment_clears_the_plan(run_set: RunSet) -> None:
    def setup(control: Any) -> None:
        control.offer_list = [make_offer(), make_offer(entry="mod:other", name="Other")]
        control.plan_hook = answer
        control.specs["plug:mod:exp"] = run_fake.plan_spec()

    run_set.controls.setup = setup
    open_project(run_set)
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.plan, what="the plan")
    run_set.experiments.open("plug:mod:other")
    until(lambda: run_set.run.plan == {}, what="no plan")


# --- headings (R8): what the form carries of them ----------------------------------------


def fet_map(name: str) -> dict[str, Any]:
    """The experiment map the bridge builds for a fet-sweeps experiment, from its real manifest."""
    ref = f"fet-sweeps:fet_sweeps:{name}"
    offer = next(o for o in offers([REAL_PLUGINS], None) if o.ref == ref)
    entry = plugins.find_experiment([REAL_PLUGINS], ref)[1]
    return _experiment_map(offer, "it", entry.spec)


HEADINGS = {
    "transfer_curve": [
        ("Drain", "Drain", ["vds"]),
        ("Gate sweep", "Sweep del gate", ["vg_start", "vg_stop", "step"]),
        ("Direction", "Direzione", ["sweep_back", "cycles"]),
        ("Timing", "Tempi", ["settle"]),
    ],
    "output_curve": [
        ("Drain", "Drain", ["vds_start", "vds_stop", "vds_step"]),
        ("Gate sweep", "Sweep del gate", ["gate_voltages"]),
        ("Direction", "Direzione", ["sweep_back", "cycles"]),
        ("Timing", "Tempi", ["settle"]),
    ],
    "gate_drain_map": [
        ("Gate", "Gate", ["vg_start", "vg_stop", "vg_step"]),
        ("Drain", "Drain", ["vds_start", "vds_stop", "vds_step"]),
        ("Lines", "Linee", ["lines"]),
        ("Timing", "Tempi", ["settle", "line_settle"]),
    ],
}


def test_every_fet_sweeps_field_sits_under_a_heading_in_the_declared_order() -> None:
    for name, wanted in HEADINGS.items():
        shown = fet_map(name)
        assert [(g["name"]) for g in shown["headings"]] == [w[0] for w in wanted], name
        assert [g["label"] for g in shown["headings"]] == [w[1] for w in wanted], name
        assert not any(g["folded"] for g in shown["headings"])
        for heading, _label, fields in wanted:
            under = [p["name"] for p in shown["parameters"] if p["heading"] == heading]
            assert under == fields, (name, heading)
        assert shown["plans"] is True
