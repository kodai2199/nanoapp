"""What "Continue" accepts is what was on the screen when it was pressed."""

from __future__ import annotations

import dataclasses
import threading

import pytest
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ExperimentSpec

from tests.bridges_support import until
from tests.queue_support import QueueSet, ready

pytest_plugins = ("tests.queue_support",)


@pytest.mark.parametrize("behind_an_add", [True, False])
def test_two_continues_start_nothing_that_was_never_on_screen(
    real_queue_set: QueueSet, behind_an_add: bool
) -> None:
    control = ready(real_queue_set)
    queue, run = real_queue_set.queue, real_queue_set.rs.run
    ref = queue._run.present_request().experiment
    spec = control.specs.get(ref) or control.spec(ref)
    if spec is None:
        spec = ExperimentSpec.from_data(
            {"entry": "mod:exp", "kind": "experiment", "name": "x", "confirm": True}
        )
    control.specs[ref] = dataclasses.replace(spec, confirm=True)
    control.confirm_lines = ["gate up to 1 V"]
    run.setName("a")
    queue.add()
    until(lambda: queue.waiting == 1, what="entry a")
    control.blockers = (Problem("output-not-zero", {"role": "gate", "value": 1.0}),)
    queue.run()
    until(lambda: queue.held.get("code", "").startswith("held-"), what="a hold")
    control.blockers = ()  # the output is zeroed
    control.confirm_lines = ["gate up to 40 V"]  # what `a` would run has changed
    if behind_an_add:  # its summary takes a while: the card still shows the old hold
        control.confirm_gate = gate = threading.Event()
        run.setName("b")
        queue.add()
    queue.proceed()
    queue.proceed()
    if behind_an_add:
        control.confirm_gate = None
        gate.set()
    until(lambda: not queue.busy, what="the jobs")
    assert control.called("start") == []
    assert queue.held["changed"] == [["gate up to 1\xa0V"], ["gate up to 40\xa0V"]]
