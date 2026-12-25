"""The Experiments bridge's order: `shown` by last use (the default) or by name, kept for each user."""

from __future__ import annotations

import pytest
from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.run_support import RunSet, open_project, project_folder, record_run
from tests.runs_support import quick_run
from tools.fakes.run import make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")

BROKEN = make_offer(
    name="a-broken",
    plugin="a-broken",
    entry="a:b",
    problem=Problem("manifest", {"detail": "Cannot read it."}),
)
OFFERS = [
    make_offer("Transfer curve", "p", "m:t"),
    BROKEN,
    make_offer("noise", "p", "m:n"),
    make_offer("\u00c9cho", "p", "m:e"),
    make_offer("Output curve", "p", "m:o"),
]
BY_NAME = ["a-broken", "\u00c9cho", "noise", "Output curve", "Transfer curve"]


def names(run_set: RunSet) -> list[str]:
    return [offer["name"] for offer in run_set.experiments.shown]


def ran(run_set: RunSet, name: str, day: int) -> None:
    folder = project_folder(run_set) / f"{name}-{day}"
    record_run(folder, name, f"2026-05-{day:02}T10:00:00+02:00")


@pytest.fixture
def listed(run_set: RunSet) -> RunSet:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", list(OFFERS)
    )
    open_project(run_set)
    until(lambda: len(run_set.experiments.offers) == len(OFFERS), what="the offers")
    return run_set


def test_the_last_used_come_first_the_rest_by_name_and_the_damaged_last(
    listed: RunSet,
) -> None:
    assert listed.experiments.order == "last-used"
    never = ["\u00c9cho", "noise", "Output curve", "Transfer curve", "a-broken"]
    assert names(listed) == never
    ran(listed, "Transfer curve", 1)
    ran(listed, "Output curve", 2)
    ran(listed, "Transfer curve", 3)
    for day in (4, 5, 6, 7):  # used last, and removed since
        ran(listed, f"Removed {day}", day)
    listed.experiments.reload()  # only the runs changed, not the offers
    wanted = ["Transfer curve", "Output curve", "\u00c9cho", "noise", "a-broken"]
    until(lambda: names(listed) == wanted, what="the last used first")
    listed.experiments.filter = "curve"
    assert names(listed) == ["Transfer curve", "Output curve"]


def test_by_name_ignores_case_accents_and_use_and_keeps_to_the_filter(
    listed: RunSet,
) -> None:
    ran(listed, "Transfer curve", 1)
    listed.experiments.reload()
    until(lambda: names(listed)[0] == "Transfer curve", what="the last used first")
    listed.experiments.setOrder("name")
    assert names(listed) == BY_NAME
    listed.experiments.filter = "curve"
    assert names(listed) == ["Output curve", "Transfer curve"]


def test_the_order_is_kept_for_the_user_and_another_has_their_own(
    listed: RunSet,
) -> None:
    experiments, shell = listed.experiments, listed.base.shell
    said: list[str] = []
    experiments.orderChanged.connect(lambda: said.append(experiments.order))
    experiments.setOrder("name")
    assert said == ["name"]
    user = shell.current_user()
    kept = listed.base.context.data_folder.user(user.folder.name)
    assert kept.settings.experiment_order == "name"
    shell.leaveUser()
    until(lambda: experiments.order == "last-used", what="no user: the default")


def test_an_unknown_order_is_refused(listed: RunSet) -> None:
    refused: list[str] = []
    listed.experiments.refusedProblem.connect(lambda _, p: refused.append(p["code"]))
    listed.experiments.setOrder("size")
    assert refused == ["invalid-value"]
    assert listed.experiments.order == "last-used"


def test_of_two_experiments_with_one_name_the_one_that_ran_is_the_last_used(
    run_set: RunSet,
) -> None:
    offers = [make_offer("Transfer curve", plugin, "m:t") for plugin in ("a", "mine")]
    run_set.controls.setup = lambda control: setattr(control, "offer_list", offers)
    open_project(run_set)
    folder = project_folder(run_set)
    quick_run(folder / "r", experiment="Transfer curve", entry="mine:m:t")
    experiments = run_set.experiments
    experiments.reload()
    until(lambda: experiments.lastUsed == "mine:m:t", what="the last used")
    assert [item["ref"] for item in experiments.latest] == ["mine:m:t"]
    assert [offer["ref"] for offer in experiments.shown] == ["mine:m:t", "a:m:t"]
    # a plugin that is not there any more: its name is all there is to go by
    quick_run(folder / "r", experiment="Transfer curve", entry="gone:m:t")
    experiments.reload()
    until(lambda: experiments.lastUsed == "a:m:t", what="the first of that name")
