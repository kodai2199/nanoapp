"""The run belongs to the experiment it started from: another experiment's page is its own."""

import threading

from nanoapp_core.runcontrol import Request
from tests.bridges_support import settle, until
from tests.run_support import RunSet, open_project
from tools.fakes.run import FakeControl, make_offer
from tests.bridges.test_bridges_run_run import REF, going

pytest_plugins = ("tests.bridges_support", "tests.run_support")

OTHER = "plug:mod:other"


def two(run_set: RunSet) -> FakeControl:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [make_offer(), make_offer("Output characteristic", entry="mod:other")],
    )
    control = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the first form")
    return control


def show(run_set: RunSet, ref: str) -> None:
    run_set.experiments.open(ref)
    until(lambda: run_set.run.experiment.get("ref") == ref, what="the form of " + ref)


def test_the_run_is_shown_only_on_the_experiment_it_started_from(
    run_set: RunSet,
) -> None:
    control = two(run_set)
    run = run_set.run
    assert (run.runRef, run.runShown) == ("", True)
    show(run_set, OTHER)
    assert run.runShown  # nothing has run yet: any page is free
    show(run_set, REF)
    going(control, run_set)
    assert (run.runRef, run.runExperiment, run.runShown) == (
        REF,
        "Transfer curve",
        True,
    )
    plots = run.plots
    assert plots
    show(run_set, OTHER)
    settle()
    assert (run.runRef, run.runExperiment, run.runShown) == (
        REF,
        "Transfer curve",
        False,
    )
    # the run itself goes on, whatever page is shown
    assert (run.view["busy"], run.view["state"], run.locked) == (True, "running", True)
    assert [p["feed"] for p in run.plots] == [p["feed"] for p in plots]
    show(run_set, REF)
    assert run.runShown
    assert [p["feed"] for p in run.plots] == [p["feed"] for p in plots]  # not rebuilt


def test_the_ended_run_stays_with_its_experiment(run_set: RunSet) -> None:
    control = two(run_set)
    run = run_set.run
    going(control, run_set)
    control.show(state="done", busy=False, run="r1", experiment=REF, started=100.0)
    until(lambda: run.view["state"] == "done", what="the ending")
    show(run_set, OTHER)
    assert (run.runRef, run.runShown) == (REF, False)
    assert run.view["state"] == "done"
    show(run_set, REF)
    assert run.runShown
    # a run of the other experiment takes the page it started from
    show(run_set, OTHER)
    going(control, run_set, experiment=OTHER, started=200.0, run="r2")
    assert (run.runRef, run.runExperiment, run.runShown) == (
        OTHER,
        "Output characteristic",
        True,
    )
    show(run_set, REF)
    assert not run.runShown


def test_the_project_moving_forgets_the_run(run_set: RunSet) -> None:
    control = two(run_set)
    going(control, run_set)
    run_set.run._project_moved()
    assert (run_set.run.runRef, run_set.run.runExperiment, run_set.run.runShown) == (
        "",
        "",
        True,
    )


def test_a_refused_start_leaves_the_last_run_with_its_experiment(
    run_set: RunSet,
) -> None:
    control = two(run_set)
    run = run_set.run
    going(control, run_set)
    control.show(state="done", busy=False, run="r1", experiment=REF, started=100.0)
    until(lambda: run.view["state"] == "done", what="the ending")
    show(run_set, OTHER)
    until(lambda: run.folderName, what="the check")
    control.refuse["start"] = RuntimeError("boom")
    run.start()
    until(lambda: control.called("start"), what="the start")
    until(lambda: not run._start.going, what="its end")
    assert (run.runRef, run.runShown) == (REF, False)


def test_the_folder_name_of_another_experiment_is_not_shown_until_its_check_answers(
    run_set: RunSet,
) -> None:
    control = two(run_set)
    run = run_set.run
    until(lambda: run.folderName == "run-x", what="the first check")
    gate = threading.Event()

    def named(request: Request) -> str:
        gate.wait(30)
        return "run-other"

    control.folder_name = named  # type: ignore[method-assign]
    show(run_set, OTHER)
    assert run.folderName == ""
    gate.set()
    until(lambda: run.folderName == "run-other", what="the check of the other form")
