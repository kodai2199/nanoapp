"""While a run goes, another experiment's form is free: the next measurement is set up there,
and goes to the queue to follow the run (Start itself waits for the run's end)."""

import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.runcontrol import Request

from tests.bridges_support import settle, until
from nanoapp.bridges.shell import Reopen
from tests.queue_support import QueueSet, ready
from tests.run_support import collect_refusals, wired
from tools.fakes.run import FakeControl, make_offer, transfer_spec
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
    wired(qs.rs)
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
    run.setNotes(run.notesRun, "for later")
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
    until(lambda: ("add", 1) in seen, what="the queue telling it added")
    assert queue.waiting == 1 and run.runRef == REF and run.view["busy"]


def held(owner: Any, name: str) -> threading.Event:
    """`owner.name(...)` waits for the event given back."""
    gate, real = threading.Event(), getattr(owner, name)

    def slow(*args: Any, **kwargs: Any) -> Any:
        assert gate.wait(30)
        return real(*args, **kwargs)

    setattr(owner, name, slow)
    return gate


@pytest.mark.parametrize("way", ["add", "addSeries"])
@pytest.mark.parametrize(
    ("meanwhile", "goes_on"),
    [("nothing", True), ("stop", False), ("clear", False), ("start", False)],
)
def test_what_is_still_being_added_goes_on_after_the_run_it_was_added_under(
    queue_set: QueueSet, way: str, meanwhile: str, goes_on: bool
) -> None:
    """Adding a series takes seconds: a Stop pressed meanwhile is for what it adds too. (The
    core's part, with every way the run can end: `test_runqueue_follow.py`.)"""
    control = running(queue_set)
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    gate = held(fake, "add" if way == "add" else "add_series")
    if way == "add":
        queue.add()
    else:
        queue.addSeries("vds", "0.1, 0.2", False, {})
    assert queue.busy
    if meanwhile == "stop":
        run.stop()
    elif meanwhile == "clear":
        queue.clear()
    elif meanwhile == "start":  # the run is over, and another is started by hand
        control.show(run="r1", state="done", busy=False, safe=True)
        control.blockers = ()
        show(queue_set.rs, REF)
        until(lambda: run.canStart, what="Start")
        run.start()
        until(lambda: not run._start.going, what="the start over")
    gate.set()
    until(lambda: not queue.busy and queue.waiting > 0, what="the runs lined up")
    assert fake.view().on == goes_on


@pytest.mark.parametrize("button", ["proceed", "run"])
@pytest.mark.parametrize("stopped", [False, True])
def test_a_continue_waiting_behind_an_add_does_nothing_after_a_stop(
    queue_set: QueueSet, button: str, stopped: bool
) -> None:
    running(queue_set)
    queue, fake = queue_set.queue, queue_set.fake
    fake.show(held=Problem("held-stopped"))  # so the add itself does not go on
    until(lambda: queue.held, what="the hold")
    gate = held(fake, "add")
    queue.add()
    getattr(queue, button)()
    if stopped:
        queue_set.rs.run.stop()
    gate.set()
    until(lambda: not queue.busy, what="the jobs")
    assert len(fake.called(button)) == (0 if stopped else 1)


def starting(queue_set: QueueSet, **last: Any) -> tuple[FakeControl, threading.Event]:
    """Start pressed after the run `last`, its checks held; the form shown is B's."""
    control = running(queue_set)
    run = queue_set.rs.run
    control.show(**last)
    until(lambda: not run.view["busy"], what="the last run over")
    control.blockers = ()
    show(queue_set.rs, REF)
    until(lambda: run.canStart, what="Start")
    checks = held(control, "start")
    run.start()
    control.blockers = (Problem("run-active"),)  # the core's, while that start goes
    show(queue_set.rs, OTHER)
    until(lambda: not run.owed(), what="the other form's check")
    return control, checks


@pytest.mark.parametrize("last", [{}, {"run": "r0", "state": "done"}])
@pytest.mark.parametrize("fails", [False, True])
def test_what_is_added_while_a_run_starts_follows_it_unless_the_start_fails(
    queue_set: QueueSet, last: dict[str, Any], fails: bool
) -> None:
    control, checks = starting(queue_set, **last)
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    gate = held(fake, "add")
    queue.add()
    assert queue.busy
    if fails:
        control.refuse["start"] = OSError("full")
    else:
        control.show(run="r1", state="running", busy=True, experiment=REF)
    checks.set()
    until(lambda: not run._start.going, what="the start over")
    gate.set()
    until(lambda: not queue.busy, what="the run lined up")
    assert fake.view().on == (not fails)


def test_the_run_before_says_nothing_of_the_one_that_starts(
    queue_set: QueueSet,
) -> None:
    """Until the start is through its checks the view is still the run before's, here a failed one."""
    _, checks = starting(queue_set, run="r0", state="failed", safe=False)
    queue = queue_set.queue
    queue.add()
    until(lambda: not queue.busy, what="the run lined up")
    assert queue_set.fake.view().on
    checks.set()
    until(lambda: not queue_set.rs.run._start.going, what="the start over")


def test_adding_to_follow_a_run_does_not_take_a_hold_point_away(
    queue_set: QueueSet,
) -> None:
    """Only a pressed Run or Continue goes past one: the first run waits for a person."""
    running(queue_set)
    queue, fake = queue_set.queue, queue_set.fake
    fake.add(queue_set.rs.run.present_request())
    queue.addHold(fake.view().entries[0].id)
    assert [e.kind for e in fake.view().entries] == ["hold", "run"]
    queue.add()
    until(lambda: not queue.busy and queue.waiting == 2, what="the run lined up")
    assert not fake.view().on


@pytest.mark.parametrize("state", ["stopped", "failed"])
@pytest.mark.parametrize("busy", [True, False])
def test_what_is_added_while_a_run_is_made_safe_does_not_start(
    queue_set: QueueSet, state: str, busy: bool
) -> None:
    """The run's end is known already at the press; `busy` false: the page has not heard yet."""
    control = running(queue_set)
    queue, fake = queue_set.queue, queue_set.fake
    control.current = replace(control.current, state=state, busy=busy)
    gate = held(fake, "add")
    queue.add()
    assert queue.busy
    control.current = replace(control.current, busy=False)
    gate.set()
    until(lambda: not queue.busy and queue.waiting == 1, what="the run lined up")
    assert not fake.view().on


def test_a_run_that_fails_before_its_start_is_told_is_not_followed(
    queue_set: QueueSet,
) -> None:
    """Its bad ending was heard by the core only: the page still says that it starts."""
    control, checks = starting(queue_set, run="r0", state="done")
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    control.current = replace(control.current, run="r1", state="failed", busy=False)
    fake.renew()  # as the core does at a bad ending
    queue.add()
    until(lambda: not queue.busy and queue.waiting == 1, what="the run lined up")
    assert not fake.view().on
    checks.set()
    until(lambda: not run._start.going, what="the start over")


def test_leaving_is_a_stop_for_what_is_still_being_added(
    queue_set: QueueSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = running(queue_set)
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    monkeypatch.setattr(queue_set.rs.base.instruments, "request", lambda *a: True)
    gate = held(fake, "add")
    queue.add()
    control.current = replace(control.current, state="done", busy=False, safe=True)
    assert run.gate(lambda: None)
    run.leaveConfirm()
    gate.set()
    until(lambda: not queue.busy and queue.waiting == 1, what="the run lined up")
    assert not fake.view().on


@pytest.mark.parametrize("reopens", [False, True])
def test_a_way_out_with_no_question_is_a_stop_too_and_a_reopen_is_not(
    queue_set: QueueSet, monkeypatch: pytest.MonkeyPatch, reopens: bool
) -> None:
    """The run has ended and the add has not landed: nothing goes, nothing waits."""
    control = running(queue_set)
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    monkeypatch.setattr(queue_set.rs.base.instruments, "request", lambda *a: True)
    gate = held(fake, "add")
    queue.add()
    control.show(state="done", busy=False, safe=True, run="r1")
    until(lambda: not run.view["busy"], what="the page to hear")
    assert run.gate(Reopen("reload") if reopens else lambda: None)
    assert run.leaving == ""  # nothing was asked
    gate.set()
    until(lambda: not queue.busy and queue.waiting == 1, what="the run lined up")
    assert fake.view().on is reopens


def test_another_run_of_the_experiment_that_goes_waits_for_a_person(
    queue_set: QueueSet,
) -> None:
    going(ready(queue_set), queue_set.rs)
    run, queue = queue_set.rs.run, queue_set.queue
    run.setNext(True)
    run.setValue("vds", "0.7")
    settle()
    queue.add()
    until(lambda: not queue.busy and queue.waiting == 1, what="the run lined up")
    assert not queue_set.fake.view().on


def test_the_lines_of_an_add_stay_up_as_the_going_run_ends(queue_set: QueueSet) -> None:
    def setup(control: FakeControl) -> None:
        control.offer_list = [make_offer()]
        control.specs[REF] = replace(transfer_spec(), confirm=True)

    queue_set.rs.controls.setup = setup
    control = ready(queue_set)
    folder = Path("/data/u/g/r1")
    going(control, queue_set.rs, folder=folder, request=Request(REF, {}))
    run, queue = queue_set.rs.run, queue_set.queue
    run.setNext(True)
    settle()
    queue.add()
    until(lambda: run.confirming and run.confirmation, what="the lines")
    control.show(state="done", busy=False, safe=True, run="r1", folder=folder)
    until(lambda: not run.view["busy"], what="the end")
    settle()
    assert run.confirming and run.confirmation
    run.cancelConfirm()
    assert run.notesRun == str(folder)  # nothing was changed: the run's form again


def test_nothing_starts_under_the_sheet_a_start_shows(queue_set: QueueSet) -> None:
    control = running(queue_set)
    queue, run, fake = queue_set.queue, queue_set.rs.run, queue_set.fake
    control.specs = {
        **control.specs,
        OTHER: replace(transfer_spec(), confirm=True),
    }
    show(queue_set.rs, REF)
    show(queue_set.rs, OTHER)
    until(lambda: run.folderName, what="the form's check")
    gate = held(fake, "add_series")
    queue.addSeries("vds", "0.1, 0.2", False, {})
    control.blockers = ()
    control.show(state="done", busy=False, safe=True, run="r1")
    run.setSample("x")
    until(lambda: run.canStart, what="Start")
    run.start()
    until(lambda: run.confirming, what="the sheet")
    gate.set()
    until(lambda: not queue.busy and queue.waiting, what="the series lined up")
    assert not fake.view().on
    run.cancelConfirm()


def test_the_connections_of_another_experiment_are_confirmed_while_one_runs(
    queue_set: QueueSet,
) -> None:
    control = running(queue_set)
    run = queue_set.rs.run
    run.editConnections()
    assert run.confirmed is False
    run.setPickChannel("gate", 0, "n:a")
    run.setPickChannel("drain", 0, "m:a")
    run.confirmConnections()
    assert run.confirmed is True
    assert control.called("start") == []
