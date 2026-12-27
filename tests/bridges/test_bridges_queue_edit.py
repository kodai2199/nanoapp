"""`Queue.edit` and `Run.fill_form` against a locked form and a failed fill (M6 step 8 fix Y1)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from nanoapp_core.runcontrol import Request
from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import FORM_REF, make_entry
from nanoapp_sdk.problem import Problem
from tests.bridges.test_bridges_queue import refusals

GONE = Problem("unknown-experiment", {"experiment": FORM_REF})

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def _going(queue_set: QueueSet) -> None:
    control = ready(queue_set)
    control.show(state="running", busy=True, run="r1", started=1.0, experiment=FORM_REF)
    until(lambda: queue_set.rs.run.locked, what="the run")


def test_edit_while_a_run_goes_is_refused_locked_before_the_entry_is_taken(
    queue_set: QueueSet,
) -> None:
    _going(queue_set)
    request = Request(FORM_REF, {"vds": "0.7"}, "later", "", "")
    queue_set.fake.show(entries=(make_entry(1, request=request),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    before = dict(queue_set.rs.run.values)
    seen = refusals(queue_set.queue)
    queue_set.queue.edit(1)
    assert seen == [("edit", "locked", {})]
    assert queue_set.fake.called("take") == []
    assert queue_set.queue.waiting == 1
    assert queue_set.rs.run.name != "later" and queue_set.rs.run.values == before


def test_a_step_of_a_temperature_series_is_not_edited(queue_set: QueueSet) -> None:
    """The form holds no temperature: the step would come back without it."""
    ready(queue_set)
    series = {"id": "s", "step": 1, "of": 2, "settle": {"channel": "cryo:sample"}}
    request = Request(FORM_REF, {"vds": "0.7"}, series=series)
    queue_set.fake.show(entries=(make_entry(1, request=request),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    seen = refusals(queue_set.queue)
    queue_set.queue.edit(1)
    assert seen == [("edit", "entry-temperature-step", {})]
    assert queue_set.fake.called("take") == [] and queue_set.queue.waiting == 1


def test_fill_form_leaves_a_locked_form_alone(queue_set: QueueSet) -> None:
    _going(queue_set)
    run = queue_set.rs.run
    before = (dict(run.values), run.name, run.sample, run.notes)
    assert run.fill_form(Request(FORM_REF, {"vds": "0.9"}, "x", "y", "z")) == Problem(
        "locked"
    )
    assert (dict(run.values), run.name, run.sample, run.notes) == before


def test_a_fill_that_fails_puts_the_entry_back_in_its_place(
    queue_set: QueueSet, monkeypatch: Any
) -> None:
    ready(queue_set)
    request = Request(FORM_REF, {"vds": "0.7"}, "second", "", "")
    queue_set.fake.show(
        entries=(make_entry(1), make_entry(2, request=request), make_entry(3))
    )
    until(lambda: queue_set.queue.waiting == 3, what="the view")
    monkeypatch.setattr(queue_set.rs.run, "fill_form", lambda request: GONE)
    seen = refusals(queue_set.queue)
    queue_set.queue.edit(2)
    assert seen == [("edit", "unknown-experiment", {"experiment": FORM_REF})]
    until(
        lambda: (
            replace(
                queue_set.fake.view().entries[1].request,
                described=None,
                confirmation=(),
            )
            == request
        ),
        what="the entry moved to its place",  # the core cannot insert: add, then move
    )
    assert len(queue_set.fake.view().entries) == 3


def test_a_fill_that_raises_puts_the_entry_back_and_refuses(
    queue_set: QueueSet, monkeypatch: Any
) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")

    def boom(request: Request) -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(queue_set.rs.run, "fill_form", boom)
    seen = refusals(queue_set.queue)
    queue_set.queue.edit(1)
    assert seen == [("edit", "internal", {"detail": "boom"})]
    until(lambda: queue_set.fake.called("add"), what="the entry added back")
    until(lambda: queue_set.queue.waiting == 1, what="the entry back")


def test_an_entry_that_cannot_go_back_is_told_lost(
    queue_set: QueueSet, monkeypatch: Any
) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    monkeypatch.setattr(queue_set.rs.run, "fill_form", lambda request: GONE)
    queue_set.fake.refuse["add"] = RuntimeError("no")
    seen = refusals(queue_set.queue)
    queue_set.queue.edit(1)
    until(lambda: len(seen) == 2, what="the entry lost")
    assert seen[0][:2] == ("edit", "unknown-experiment")
    assert seen[1] == ("edit", "entry-lost", {})


def test_a_job_waiting_its_turn_is_refused_when_a_leaving_began_meanwhile(
    queue_set: QueueSet,
) -> None:
    """M6 step 8 fix Y4: the check of `leaving` is made when the job runs, not only when asked."""
    import threading

    ready(queue_set)
    gate = threading.Event()
    queue_set.fake.gate = gate
    seen = refusals(queue_set.queue)
    queue_set.rs.run.setName("one")
    queue_set.queue.add()
    until(lambda: queue_set.fake.called("add"), what="the first add")
    queue_set.rs.run.setName("two")
    queue_set.queue.add()  # waits its turn behind the first
    queue_set.queue.addSeries("vds", "1:2:1")
    queue_set.queue.leaving = lambda: True  # the way out began while they waited
    gate.set()
    until(lambda: len(seen) == 2, what="the refusals")
    assert seen == [("add", "leaving", {}), ("addSeries", "leaving", {})]
    assert len(queue_set.fake.called("add")) == 1
    assert queue_set.fake.called("add_series") == []
