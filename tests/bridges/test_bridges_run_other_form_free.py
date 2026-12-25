"""While a run goes, another experiment's form is free: the next measurement is set up there,
and goes to the queue to follow the run (Start itself waits for the run's end)."""

import threading
from typing import Any

import pytest

from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tests.run_support import collect_refusals
from tools.fakes.run import FakeControl, make_offer
from tests.bridges.test_bridges_run_belongs import OTHER, show
from tests.bridges.test_bridges_run_run import REF, going
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def running(qs: QueueSet) -> FakeControl:
    """Experiment A runs; the form shown is B's (`OTHER`), valid, and the instruments say busy."""
    qs.rs.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [make_offer(), make_offer("Output characteristic", entry="mod:other")],
    )
    control = ready(qs)
    going(control, qs.rs)
    show(qs.rs, OTHER)
    until(lambda: qs.rs.run.folderName, what="the other form's check")
    control.blockers = (Problem("run-active", {"experiment": "Transfer curve"}),)
    qs.rs.run.setSample("")  # a check that sees the instruments busy
    until(lambda: qs.rs.run.blocker.get("code") == "run-active", what="the blocker")
    return control


def test_the_form_of_another_experiment_takes_edits_and_checks_them(
    queue_set: QueueSet,
) -> None:
    control = running(queue_set)
    run = queue_set.rs.run
    seen = collect_refusals(run.refusedProblem)
    run.setValue("vds", "0.7")
    run.setName("next")
    run.setSample("S2")
    run.setNotes("for later")
    assert (run.values["vds"], run.name, run.sample, run.notes) == (
        "0.7",
        "next",
        "S2",
        "for later",
    )
    until(lambda: control.called("check")[-1][0].values["vds"] == "0.7", what="check")
    control.problems = {"vds": Problem("below-min", {"min": -1.0, "unit": "V"})}
    run.setValue("vds", "9")
    until(lambda: run.problems.get("vds"), what="the problem")
    assert run.problems["vds"]["code"] == "below-min"
    run.defaults()
    assert run.values["vds"] != "9" and run.name == "next"
    assert seen == []
    # the notes were this form's: the running record is not touched
    assert control.called("set_notes") == []
    # the run goes on, and its own form stays what runs
    assert (run.view["busy"], run.locked, run.runShown) == (True, True, False)
    show(queue_set.rs, REF)
    run.setValue("vds", "0.9")
    assert [s[:2] for s in seen] == [("setValue", "locked")]
    show(queue_set.rs, OTHER)
    assert run.name == "next"  # kept for B


def test_add_to_queue_queues_the_shown_form_to_follow_the_run(
    queue_set: QueueSet,
) -> None:
    running(queue_set)
    run, queue = queue_set.rs.run, queue_set.queue
    run.setValue("vds", "0.7")
    run.setName("next")
    seen: list[tuple[str, object]] = []
    queue.done.connect(lambda action, detail: seen.append((action, detail)))
    queue.add()
    until(lambda: queue.on, what="the queue on")
    (request,) = queue_set.fake.called("add")[0]
    assert (request.experiment, request.name) == (OTHER, "next")
    assert request.values["vds"] == "0.7"
    assert queue_set.fake.called("run") == [()]
    until(lambda: ("add", 1) in seen, what="the queue telling it added")
    assert queue.waiting == 1 and run.runRef == REF and run.view["busy"]


@pytest.mark.parametrize("way", ["add", "addSeries"])
@pytest.mark.parametrize(
    ("meanwhile", "goes_on"),
    [
        ("nothing", True),
        ("done", True),
        ("stop", False),
        ("stop, saved as done", False),
        ("failed", False),
        ("not safe", False),
        ("another run", False),
    ],
)
def test_what_is_still_being_added_starts_only_if_the_run_went_well(
    queue_set: QueueSet, way: str, meanwhile: str, goes_on: bool
) -> None:
    """Adding a series takes seconds: a Stop pressed meanwhile is for what it adds too."""
    control = running(queue_set)
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    core = "add" if way == "add" else "add_series"
    gate, real = threading.Event(), getattr(fake, core)

    def slow(*args: Any, **kwargs: Any) -> Any:
        assert gate.wait(30)
        return real(*args, **kwargs)

    setattr(fake, core, slow)
    if way == "add":
        queue.add()
    else:
        queue.addSeries("vds", "0.1, 0.2", False, {})
    assert queue.busy
    if meanwhile.startswith("stop"):
        run.stop()
    ended = {
        "done": {"state": "done", "busy": False, "safe": True},
        "stop, saved as done": {"state": "done", "busy": False, "safe": True},
        "failed": {"state": "failed", "busy": False, "safe": True},
        "not safe": {"state": "done", "busy": False, "safe": False},
        "another run": {"run": "r2"},
    }.get(meanwhile)
    if ended:
        control.show(**{"run": "r1", **ended})
    gate.set()
    until(lambda: not queue.busy and queue.waiting > 0, what="the runs lined up")
    assert fake.called("run") == ([()] if goes_on else [])
