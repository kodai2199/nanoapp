"""Review fix of M6.4 step 6 (C3): using a past run's parameters fills the form once and a refusal fires once,
with the Runs and the Run bridge wired together."""

from __future__ import annotations


from tests.bridges_support import until
from tests.run_support import RunSet, collect_refusals, open_lockin, project_folder
from tests.runs_support import quick_run

pytest_plugins = ("tests.bridges_support", "tests.runs_support", "tests.run_support")


def _record(
    run_set: RunSet,
    name: str,
    entry: str,
    sample: str,
    experiment: str = "Lock-in sweep",
):
    folder = quick_run(
        project_folder(run_set) / name,
        entry=entry,
        experiment=experiment,
        sample=sample,
    )
    run_set.runs.reload()
    until(lambda: run_set.runs.total, what="the runs")
    return folder


def test_a_refusal_of_use_values_fires_once(run_set: RunSet) -> None:
    open_lockin(run_set)
    folder = _record(run_set, "r2", "nobody:nothing:here", "S8")
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.runs.useParameters(str(folder))
    until(lambda: seen, what="the refusal")
    until(lambda: run_set.run.experiment.get("ref"), what="the form still there")
    assert seen == [
        ("useParameters", "unknown-experiment", {"experiment": "nobody:nothing:here"})
    ]


def test_a_run_of_the_old_fet_plugins_opens_but_cannot_be_repeated(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    old = "transfer-curve:transfer_curve:transfer_curve"
    folder = _record(run_set, "old", old, "S1", experiment="Transfer curve")
    run_set.runs.open(str(folder))
    until(lambda: run_set.runs.opened, what="the run opened")
    assert run_set.runs.opened["project"] == "g"
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.runs.useParameters(str(folder))
    until(lambda: seen, what="the refusal")
    # no plugin of that name is here, and nothing maps it to fet-sweeps (no legacy)
    assert seen == [("useParameters", "unknown-experiment", {"experiment": old})]
