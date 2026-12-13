"""The Queue bridge: series, running the queue, holds and the form's Start (M6 step 8b)."""

import threading

import pytest
from nanoapp_core.errors import RunRefused

from tests.bridges_support import settle, until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import FORM_REF, make_entry
from tests.bridges.test_bridges_queue import dones, refusals
from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


# Series.


def test_a_preview_gives_the_count_and_the_first_values_as_text(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.fake.series = ((0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 1.0, 2.0), None)
    shown = queue_set.queue.seriesPreview("vds", "0.1:2:0.1")
    assert shown == {
        "count": 8,
        "values": ["0.1", "0.2", "0.3", "0.4", "0.5"],
        "problem": {},
    }
    (request, parameter, text) = queue_set.fake.called("series_values")[0]
    assert (request.experiment, parameter, text) == (FORM_REF, "vds", "0.1:2:0.1")
    assert queue_set.fake.called("add_series") == []


def test_a_preview_keeps_the_values_the_core_gave_with_a_problem(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    above = Problem("series-above-max", {"value": 2.0, "max": 1.0, "unit": "V"})
    queue_set.fake.series = ((0.5, 2.0), above)
    shown = queue_set.queue.seriesPreview("vds", "0.5, 2")
    assert shown == {"count": 2, "values": ["0.5", "2"], "problem": said(above)}


def test_a_preview_that_reads_nothing_says_why(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.series = ((), ("step-zero", ()))
    assert queue_set.queue.seriesPreview("vds", "1:2:0") == {
        "count": 0,
        "values": [],
        "problem": {"code": "step-zero", "detail": []},
    }
    queue_set.fake.refuse["series_values"] = RuntimeError("boom")
    shown = queue_set.queue.seriesPreview("vds", "1")
    assert shown["problem"] == {
        "code": "internal",
        "detail": [],
    }  # the action refused it


def test_a_preview_with_no_experiment_or_no_project_says_so(
    queue_set: QueueSet,
) -> None:
    assert (
        queue_set.queue.seriesPreview("vds", "1")["problem"]["code"] == "no-experiment"
    )
    ready(queue_set, experiment=None)
    assert (
        queue_set.queue.seriesPreview("vds", "1")["problem"]["code"] == "no-experiment"
    )
    queue_set.rs.experiments.open(FORM_REF)
    until(lambda: queue_set.rs.run.folderName, what="the form")
    queue_set.rs.base.shell.leaveProject()
    until(lambda: queue_set.queue._hub.queue is None, what="the project left")
    assert queue_set.queue.seriesPreview("vds", "1")["problem"]["code"] in (
        "no-experiment",
        "closed",
    )


def test_add_series_adds_one_entry_per_value_off_the_window_thread(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    seen = dones(queue_set.queue)
    queue_set.queue.addSeries("vds", "1,2,3")
    until(lambda: seen, what="the series added")
    (request, parameter, text, wait) = queue_set.fake.called("add_series")[0]
    assert (request.experiment, parameter, text, wait) == (
        FORM_REF,
        "vds",
        "1,2,3",
        False,
    )
    assert queue_set.fake.threads["add_series"] != threading.current_thread().name
    assert seen == [("addSeries", 3)]
    until(lambda: queue_set.queue.waiting == 3, what="the entries")


@pytest.mark.parametrize(
    ("error", "code", "facts"),
    [
        (RunRefused("no", problems={"vds": Problem("step-zero")}), "step-zero", {}),
        (
            RunRefused(
                "no", problems={"vds": Problem("series-too-many", {"count": 250})}
            ),
            "series-too-many",
            {"count": 250},
        ),
        (
            RunRefused(
                "no",
                problems={"vds": Problem("series-not-a-number", {"value": "x"})},
            ),
            "series-not-a-number",
            {"value": "x"},
        ),
        (
            RunRefused(
                "no",
                problems={
                    "vds": Problem(
                        "series-below-min", {"value": -2.0, "min": -1.0, "unit": "V"}
                    )
                },
            ),
            "series-below-min",
            {"value": -2.0, "min": -1.0, "unit": "V"},
        ),
        (
            RunRefused("no", (Problem("no-limits", {"role": "drain"}),)),
            "no-limits",
            {"role": "drain"},
        ),
        (RunRefused("The sentence."), "error", {"detail": "The sentence."}),
        (RuntimeError("boom"), "internal", {"detail": "boom"}),
    ],
)
def test_each_series_refusal_has_its_code_and_named_facts(
    queue_set: QueueSet, error: Exception, code: str, facts: object
) -> None:
    ready(queue_set)
    queue_set.fake.refuse["add_series"] = error
    seen = refusals(queue_set.queue)
    queue_set.queue.addSeries("vds", "1:2:1")
    until(lambda: seen, what="the refusal")
    assert seen == [("addSeries", code, facts)]
    assert queue_set.queue.waiting == 0


# Running.


def test_run_switches_the_queue_on_off_the_window_thread(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1), make_entry(2)))
    seen = dones(queue_set.queue)
    queue_set.queue.run()
    until(lambda: queue_set.queue.on, what="the queue on")
    assert queue_set.fake.threads["run"] != threading.current_thread().name
    assert (queue_set.queue.position, queue_set.queue.total) == (1, 2)
    until(lambda: seen, what="the job's end")  # told after the queue is on
    assert seen == [("run", "")]


def test_run_and_proceed_refusals_are_internal(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.refuse["run"] = RuntimeError("boom")
    queue_set.fake.refuse["proceed"] = RuntimeError("bang")
    seen = refusals(queue_set.queue)
    queue_set.queue.run()
    queue_set.queue.proceed()
    until(lambda: len(seen) == 2, what="the refusals")
    assert seen == [
        ("run", "internal", {"detail": "boom"}),
        ("proceed", "internal", {"detail": "bang"}),
    ]


def test_run_with_no_project_is_refused(queue_set: QueueSet) -> None:
    seen = refusals(queue_set.queue)
    queue_set.queue.run()
    queue_set.queue.proceed()
    queue_set.queue.setHoldAfter(True)
    assert [r[:2] for r in seen] == [
        ("run", "closed"),
        ("proceed", "closed"),
        ("setHoldAfter", "closed"),
    ]


def test_hold_after_goes_to_the_queue_and_shows(queue_set: QueueSet) -> None:
    ready(queue_set)
    seen = dones(queue_set.queue)
    queue_set.queue.setHoldAfter(True)
    assert queue_set.fake.called("hold_after") == [(True,)]
    until(lambda: queue_set.queue.holdAfter, what="the switch")
    queue_set.queue.setHoldAfter(False)
    until(lambda: not queue_set.queue.holdAfter, what="the switch off")
    assert seen == [("setHoldAfter", True), ("setHoldAfter", False)]


def test_proceed_after_a_hold_goes_on(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),), held=Problem("held-stopped"))
    until(lambda: queue_set.queue.held, what="the hold")
    queue_set.queue.proceed()
    until(
        lambda: queue_set.queue.on and not queue_set.queue.held, what="the queue going"
    )
    assert queue_set.fake.called("proceed") == [()]


def test_the_jobs_keep_their_order_across_kinds(queue_set: QueueSet) -> None:
    ready(queue_set)
    gate = threading.Event()
    queue_set.fake.gate = gate
    seen = dones(queue_set.queue)
    queue_set.queue.add()
    queue_set.queue.run()
    until(lambda: queue_set.fake.called("add"), what="the add")
    settle()
    assert queue_set.fake.called("run") == []
    gate.set()
    until(lambda: len(seen) == 2, what="both")
    assert [c[0] for c in queue_set.fake.calls if c[0] in ("add", "run")] == [
        "add",
        "run",
    ]


# The form's Start.


def test_start_is_refused_queue_on_while_the_queue_is_on(queue_set: QueueSet) -> None:
    control = ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),), on=True, position=1, total=1)
    until(lambda: queue_set.queue.on, what="the queue on")
    run = queue_set.rs.run
    seen = refusals(run)
    run.start()
    assert [r[:2] for r in seen][:1] == [("start", "queue-on")]
    assert control.called("start") == []
    assert not run.canStart  # step 8 fix Y3: not while the queue is on
    queue_set.fake.show(entries=(), on=False, position=None, total=None)
    until(lambda: not queue_set.queue.on, what="the queue off")
    run.start()
    until(lambda: control.called("start"), what="the start")


def test_a_held_queue_is_not_on_so_start_works(queue_set: QueueSet) -> None:
    control = ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),), held=Problem("held-point"))
    until(lambda: queue_set.queue.held, what="the hold")
    queue_set.rs.run.start()
    until(lambda: control.called("start"), what="the start")
