"""M8.2 P6: ``plan=`` on ``@experiment``: what the run will set, role by role, before it runs."""

import pytest

from nanoapp_sdk import Param, Roles, experiment, kinds, testing
from nanoapp_sdk.declare.form import (
    PLAN_POINTS,
    PluginError,
    build_form,
    run_plan,
    thin_levels,
)
from nanoapp_sdk.tooling import manifest
from sdk_support import DC, refused


def make(plan, **given):
    @experiment(name="Sweep", columns={"x": "V"}, plan=plan, **given)
    def sweep(
        run,
        gate: DC,
        drain: DC,
        top: float = Param(1.0, unit="V", min=0, max=5),
        settle: float = Param(0.5, unit="s"),
    ):
        pass

    return sweep.__nanoapp__


ROLES = {
    "gate": {"channel": "R:1", "kind": "DC"},
    "drain": {"channel": "R:2", "kind": "DC"},
}


def planned(spec, params=None):
    return run_plan(spec, build_form(spec, params, ROLES))


# --- declaration -------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [3, "plan", lambda a, b: None, lambda *, form: None])
def test_a_plan_must_be_a_function_of_the_form(bad):
    message = refused(lambda: make(bad))
    assert message.startswith("test_plan.py:")
    assert "plan" in message and "form" in message


def test_a_plan_is_stored_and_flagged_in_the_spec():
    def levels(form):
        return {}

    spec = make(levels)
    assert spec.plan is levels and spec.spec.plan is True
    plain = make(None)
    assert plain.plan is None and plain.spec.plan is False


def test_the_manifest_says_the_experiment_has_a_plan_only_when_it_has():
    block = manifest.block_of("m:sweep", make(lambda form: {}).func)
    assert block["plan"] is True and list(block).index("plan") > list(block).index(
        "format"
    )
    plain = manifest.block_of("m:sweep", make(None).func)
    assert "plan" not in plain


# --- run_plan ------------------------------------------------------------------------------


def test_a_plan_gives_each_roles_levels_in_order_as_floats():
    spec = make(lambda form: {"gate": [0, form.top], "drain": (1, 2, 3)})
    assert planned(spec, {"top": 2}) == {
        "levels": {"gate": [0.0, 2.0], "drain": [1.0, 2.0, 3.0]},
        "seconds": None,
        "points": None,
        "rows": None,
    }


def test_a_plan_may_add_the_time_the_run_takes():
    spec = make(lambda form: {"levels": {"drain": [0, 1]}, "seconds": 2 * form.settle})
    assert planned(spec) == {
        "levels": {"drain": [0.0, 1.0]},
        "seconds": 1.0,
        "points": None,
        "rows": None,
    }


def test_a_plan_may_say_how_many_points_the_run_measures():
    spec = make(lambda form: {"levels": {"drain": [0, 1]}, "points": 5})
    assert planned(spec)["points"] == 5


def test_a_plan_may_say_how_many_points_one_repeat_has():
    spec = make(lambda form: {"levels": {"drain": [0, 1]}, "points": 6, "rows": 3})
    assert planned(spec)["rows"] == 3


def test_no_plan_or_a_plan_that_gives_none_has_no_levels():
    assert planned(make(None)) == {
        "levels": {},
        "seconds": None,
        "points": None,
        "rows": None,
    }
    assert planned(make(lambda form: None)) == {
        "levels": {},
        "seconds": None,
        "points": None,
        "rows": None,
    }


@pytest.mark.parametrize(
    "returned, wanted",
    [
        ([1, 2], "dict"),
        ({"nowhere": [1]}, "'nowhere'"),
        ({"gate": 3}, "list of numbers"),
        ({"gate": [1, "a"]}, "level 2"),
        ({"gate": [1, True]}, "level 2"),
        ({"gate": [1, float("nan")]}, "level 2"),
        ({"gate": [1, float("inf")]}, "level 2"),
        ({3: [1]}, "keys"),
        ({"levels": {"gate": [1]}, "seconds": "soon"}, "seconds"),
        ({"levels": {"gate": [1]}, "seconds": -1}, "seconds"),
        ({"levels": {"gate": [1]}, "seconds": float("nan")}, "seconds"),
        ({"levels": {"gate": [1]}, "extra": 1}, "extra"),
        ({"levels": {"gate": [1]}, "points": 1.5}, "points"),
        ({"levels": {"gate": [1]}, "points": -1}, "points"),
        ({"levels": {"gate": [1]}, "points": True}, "points"),
        ({"levels": {"gate": [1]}, "rows": 1.5}, "rows"),
        ({"levels": {"gate": [1]}, "rows": True}, "rows"),
    ],
)
def test_a_plan_that_returns_something_unusable_is_the_plugins_error(returned, wanted):
    spec = make(lambda form: returned)
    with pytest.raises(PluginError) as caught:
        planned(spec)
    assert "plan" in str(caught.value) and wanted in str(caught.value)


def test_an_exception_in_plan_is_the_plugins_error():
    def plan(form):
        raise RuntimeError("no plan")

    with pytest.raises(PluginError) as caught:
        planned(make(plan))
    assert caught.value.error.type == "RuntimeError"


def meter(plan):
    @experiment(name="Meter", columns={"x": "V"}, plan=plan)
    def meter_sweep(run, out: kinds.SourceMeter):
        pass

    return meter_sweep


def test_testing_plan_gives_the_full_levels_and_raises_what_the_author_raised():
    long = meter(lambda form: {"out": [0] * (PLAN_POINTS + 5)})
    assert len(testing.plan(long)["levels"]["out"]) == PLAN_POINTS + 5

    def plan(form):
        raise KeyError("boom")

    with pytest.raises(KeyError):
        testing.plan(meter(plan))
    with pytest.raises(testing.FormError) as caught:
        testing.plan(meter(lambda form: [1]))
    assert caught.value.what == "plan"


# --- keys: a pick or a parameter ---------------------------------------------------------------


def many(plan):
    @experiment(name="Many", columns={"x": "V"}, plan=plan)
    def many_sources(
        run,
        sine: DC,
        aux: list[DC] = Roles(min=0, max=3),
        frequency: float = Param(1000.0, unit="Hz"),
    ):
        pass

    return many_sources.__nanoapp__


MANY = {
    "sine": {"channel": "R:1", "kind": "DC"},
    "aux": [{"channel": "R:2", "kind": "DC"}, {"channel": "R:3", "kind": "DC"}],
}


def planned_many(spec):
    return run_plan(spec, build_form(spec, None, MANY))


def test_levels_keyed_by_pick():
    spec = many(lambda form: {"sine": [0, 1], "aux[1]": [2, 3], "aux[0]": [4]})
    assert planned_many(spec)["levels"] == {
        "sine": [0.0, 1.0],
        "aux[1]": [2.0, 3.0],
        "aux[0]": [4.0],
    }


def test_levels_keyed_by_parameter():
    spec = many(lambda form: {"levels": {"frequency": [10, 20, 40]}, "points": 3})
    found = planned_many(spec)
    assert found["levels"] == {"frequency": [10.0, 20.0, 40.0]}
    assert found["points"] == 3


@pytest.mark.parametrize("key", ["nowhere", "aux", "aux[2]", "sine.level", "Frequency"])
def test_unknown_key_refused(key):
    spec = many(lambda form: {key: [1]})
    with pytest.raises(PluginError) as caught:
        planned_many(spec)
    message = str(caught.value)
    assert f"'{key}'" in message and "plan" in message
    assert "sine" in message and "aux[1]" in message and "frequency" in message


# --- thinning ----------------------------------------------------------------------------


def test_levels_within_the_limit_are_kept_whole():
    levels = {"gate": [0.0, 1.0], "drain": list(map(float, range(PLAN_POINTS)))}
    thin, counts = thin_levels(levels)
    assert thin == levels and counts == {"gate": 2, "drain": PLAN_POINTS}


def test_longer_levels_are_thinned_evenly_keeping_the_ends_and_the_full_count():
    drain = [float(n) for n in range(1_000_001)]
    thin, counts = thin_levels({"drain": drain, "gate": [0.0, 1.0]})
    assert counts == {"drain": 1_000_001, "gate": 2}
    assert len(thin["drain"]) == PLAN_POINTS and thin["gate"] == [0.0, 1.0]
    assert thin["drain"][0] == 0.0 and thin["drain"][-1] == 1_000_000.0
    steps = [b - a for a, b in zip(thin["drain"], thin["drain"][1:])]
    assert max(steps) - min(steps) <= 1.0  # evenly spread


def test_a_limit_of_one_point_keeps_the_first():
    assert thin_levels({"x": [3.0, 4.0, 5.0]}, 1) == ({"x": [3.0]}, {"x": 3})
