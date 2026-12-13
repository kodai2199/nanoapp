"""A control or a queue that could not be made is told to the window, and a refusal because the
control is closed reaches it as a code (M6 step 8 fix X4)."""

from __future__ import annotations

from typing import Any

from nanoapp_core.errors import RunRefused
from tests.bridges_support import enter_project, until
from tests.queue_support import QueueSet, ready
from tests.run_support import RunSet, collect_refusals
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def _fail(sentence: str) -> Any:
    def make(*args: object, **kwargs: object) -> None:
        raise RuntimeError(sentence)

    return make


def test_a_control_that_could_not_be_made_is_told_to_the_window(
    run_set: RunSet,
) -> None:
    run = run_set.run
    assert run.unavailable == ""
    run_set.base.context.control_factory = _fail("no control")
    enter_project(run_set.base, "g")
    until(lambda: run_set.base.bench.active, what="the bench")
    until(lambda: run.unavailable, what="the sentence")
    assert run.unavailable == "no control"
    assert (run.blocker["code"], run.blocker["facts"]) == (
        "unavailable",
        {"detail": "no control"},
    )
    assert run.canStart is False
    refused = collect_refusals(run.refusedProblem)
    run.start()
    assert refused and refused[0][1] in ("unavailable", "no-experiment")
    run_set.base.shell.leaveProject()
    until(lambda: run.unavailable == "", what="the sentence gone with the project")
    assert run.blocker == {}


def test_the_reason_goes_with_it_when_the_control_goes_after_the_project(
    run_set: RunSet,
) -> None:
    """The project's reset can come before the hub clears its reason: once the hub says there is
    nothing unavailable, the blocker that named it goes too (a full run caught it left behind)."""
    run = run_set.run
    hub = run._hub
    hub.unavailable = "no control"
    run._watch.control_moved(None, None)
    assert (run.blocker["code"], run.blocker["facts"]) == (
        "unavailable",
        {"detail": "no control"},
    )
    hub.unavailable = ""
    run._watch.control_moved(None, None)
    assert run.unavailable == ""
    assert run.blocker == {}


def test_a_queue_that_could_not_be_made_is_told_and_the_queue_refuses(
    queue_set: QueueSet,
) -> None:
    rs = queue_set.rs
    rs.base.context.queue_factory = _fail("no queue")
    enter_project(rs.base, "g")
    until(lambda: rs.controls.made and rs.base.bench.active, what="the control")
    until(lambda: rs.run.unavailable, what="the sentence")
    assert rs.run.unavailable == "no queue"
    assert (rs.run.blocker["code"], rs.run.blocker["facts"]) == (
        "unavailable",
        {"detail": "no queue"},
    )
    assert rs.run.canStart is False
    refused = collect_refusals(queue_set.queue.refusedProblem)
    queue_set.queue.add()
    queue_set.queue.run()
    assert refused[0] == ("add", "unavailable", {"detail": "no queue"})
    assert refused[1][:2] == ("run", "unavailable")


def test_a_project_with_both_made_is_available(queue_set: QueueSet) -> None:
    ready(queue_set)
    assert queue_set.rs.run.unavailable == ""
    assert queue_set.rs.run.blocker.get("code") != "unavailable"


def test_a_refusal_because_the_control_is_closed_reaches_the_window_as_a_code(
    queue_set: QueueSet,
) -> None:
    control = ready(queue_set)
    refused = collect_refusals(queue_set.rs.run.refusedProblem)
    control.refuse["start"] = RunRefused(
        "The run control closed.", (Problem("project-closing"),)
    )
    queue_set.rs.run.start()
    until(lambda: refused, what="the refusal")
    assert [r[:2] for r in refused] == [("start", "project-closing")]


def test_the_queue_refuses_with_the_same_code(queue_set: QueueSet) -> None:
    ready(queue_set)
    refused = collect_refusals(queue_set.queue.refusedProblem)
    queue_set.fake.refuse = {"add": RunRefused("x", (Problem("project-closing"),))}
    queue_set.queue.add()
    until(lambda: refused, what="the refusal")
    assert [r[:2] for r in refused] == [("add", "project-closing")]
