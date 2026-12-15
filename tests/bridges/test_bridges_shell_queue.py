"""The shell's runs queue (M8.2 part E): the list and the side sheet open by name inside a project only, and the
Experiments bridge can set up an experiment for the sheet without showing its page."""

from __future__ import annotations

import pytest

from nanoapp.bridges.navigator import Navigator
from tests.bridges.test_bridges_experiments import collect_pairs, collect_refusals
from tests.bridges.test_bridges_navigator import in_project, nav, opened  # noqa: F401
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")


@pytest.mark.parametrize("name", ["queue", "nextRun"])
def test_the_queue_list_and_the_next_run_sheet_open_only_inside_a_project(
    nav: Navigator,  # noqa: F811
    run_set: RunSet,
    name: str,
) -> None:
    seen = opened(nav)
    assert not nav.open(name, {})
    in_project(run_set)
    assert nav.open(name, {})
    assert seen == [(name, {})]
    nav.shown(name, True)
    assert nav.overlayOpen and name in nav.sheets
    assert not nav.open(name, {})  # open already: not twice
    nav.shown(name, False)
    assert not nav.overlayOpen


def test_choose_sets_the_experiment_up_and_stays_on_the_page(run_set: RunSet) -> None:
    open_project(run_set)
    run_set.base.shell.setSection("runs")
    seen = collect_pairs(run_set.experiments.done)
    run_set.experiments.choose("plug:mod:exp")
    assert run_set.run.experiment["ref"] == "plug:mod:exp"
    assert run_set.base.shell.section == "runs"
    assert seen == [("choose", "plug:mod:exp")]


def test_choose_refuses_an_unknown_experiment(run_set: RunSet) -> None:
    open_project(run_set)
    seen = collect_refusals(run_set.experiments.refusedProblem)
    run_set.experiments.choose("nope")
    assert seen == [("choose", "unknown-experiment", {"experiment": "nope"})]
    assert run_set.run.experiment.get("ref") is None
