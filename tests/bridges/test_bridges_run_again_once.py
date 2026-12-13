"""Review fix of M6.4 step 6 (C3): using a past run's parameters fills the form once and a refusal fires once,
with the Runs and the Run bridge wired together."""

from __future__ import annotations

from typing import Any

from tools.fakes import run as run_fake

from tests.bridges_support import until
from tests.run_support import RunSet, collect_refusals, open_lockin, project_folder
from tests.runs_support import quick_run

pytest_plugins = ("tests.bridges_support", "tests.runs_support", "tests.run_support")


def _spy(run_set: RunSet) -> list[Any]:
    calls: list[Any] = []
    real = run_set.run._edit.use

    def use(*args: Any, **kwargs: Any) -> None:
        calls.append(args)
        real(*args, **kwargs)

    run_set.run._edit.use = use  # type: ignore[method-assign]
    return calls


def _record(run_set: RunSet, name: str, entry: str, sample: str):
    folder = quick_run(
        project_folder(run_set) / name,
        entry=entry,
        experiment="Lock-in sweep",
        sample=sample,
    )
    run_set.runs.reload()
    until(lambda: run_set.runs.total, what="the runs")
    return folder


def test_one_use_values_fills_the_form_once(run_set: RunSet) -> None:
    open_lockin(run_set)
    calls = _spy(run_set)
    folder = _record(run_set, "r1", run_fake.LOCKIN, "S9")
    run_set.runs.useParameters(str(folder))
    # the form's own read of the newest run may set the sample first: wait for the fill itself
    until(lambda: calls and run_set.run.sample == "S9", what="the values")
    assert len(calls) == 1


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
