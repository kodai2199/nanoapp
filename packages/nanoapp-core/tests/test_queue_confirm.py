"""The queue asks for a confirmation only of an experiment that declares `confirm`: any
other is added with () and nothing is asked, so a bench that cannot take it yet holds the
queue at its blocker instead of refusing the add."""

import dataclasses

import pytest
from nanoapp_core.errors import RunRefused
from nanoapp_core.runqueue import RunQueue

from core_support import queue_requests
from nanoapp_sdk.problem import Problem


class Control(queue_requests.Control):
    """The sweep's manifest block, with or without `confirm`; a confirm that reports a pick
    problem, as the core does for a role the bench has no channel for."""

    def __init__(self, confirms: bool):
        super().__init__()
        self.confirms = confirms

    def spec(self, ref):
        found = (
            queue_requests.lockin_sweep_spec() if ref == queue_requests.REF else None
        )
        if found is None or self.confirms:
            return found
        return dataclasses.replace(found, confirm=False)

    def confirm(self, request):
        self.confirmed.append(request)
        problem = {"field": "sources", "message": "not picked"}
        return type("Confirmed", (), {"lines": (), "problems": (problem,)})()


@pytest.fixture
def plain():
    return Control(confirms=False)


@pytest.fixture
def asking():
    return Control(confirms=True)


def _queue(control):
    return RunQueue(control)


def test_the_sweep_declares_confirm_in_its_manifest():
    assert queue_requests.lockin_sweep_spec().confirm is True


def test_without_confirm_an_entry_is_added_unasked_and_holds_at_its_blocker(plain):
    missing = Problem("missing-role", {"role": "sources"})
    plain.blockers = (missing,)
    queue = _queue(plain)
    try:
        entry = queue.add(queue_requests.request("fixed"))
        assert entry.confirmation == () and plain.confirmed == []
        queue.run()
        assert plain.started == []
        assert queue.view().held == Problem(
            "held-refused", {"blockers": [missing.to_json()], "problems": {}}
        )
        assert len(queue.view().entries) == 1
    finally:
        queue.close()


def test_a_series_without_confirm_is_added_unasked(plain):
    queue = _queue(plain)
    try:
        entries = queue.add_series(
            queue_requests.request("fixed"), "sources[0].value", "0:1:0.5"
        )
        assert len(entries) == 3 and plain.confirmed == []
        assert {e.confirmation for e in entries} == {()}
    finally:
        queue.close()


def test_with_confirm_the_problems_still_refuse_the_add(asking):
    queue = _queue(asking)
    try:
        with pytest.raises(RunRefused, match="not picked"):
            queue.add(queue_requests.request("fixed"))
        assert len(asking.confirmed) == 1 and queue.view().entries == ()
    finally:
        queue.close()


class Turn(queue_requests.Control):
    """A control whose summary the test changes between the add and the entry's turn."""

    def __init__(self, declares: bool = True):
        super().__init__()
        self.declares = declares

    def spec(self, ref):
        found = super().spec(ref)
        if found is None or self.declares:
            return found
        return dataclasses.replace(found, confirm=False)


def test_a_queued_run_whose_summary_is_unchanged_starts_with_its_lines():
    control = Turn()
    queue = _queue(control)
    try:
        entry = queue.add(queue_requests.request("fixed"))
        queue.run()
        assert len(control.confirmed) == 2  # at the add, and again at the turn
        assert [r.confirmation for r in control.started] == [entry.confirmation]
        assert entry.confirmation == ("Sources go to 1 V",)
    finally:
        queue.close()


def test_a_queued_run_whose_summary_changed_is_refused_at_its_turn():
    control = Turn()
    queue = _queue(control)
    try:
        queue.add(queue_requests.request("fixed"))
        control.lines = ("Sources go to 2 V",)
        queue.run()
        assert control.started == []
        reason, (blockers, problems) = queue.view().held
        assert reason == "refused" and blockers == ()
        assert problems == {
            "": Problem(
                "confirm-changed",
                {"shown": ("Sources go to 1 V",), "now": ("Sources go to 2 V",)},
            )
        }
        assert len(queue.view().entries) == 1  # it waits, not dropped
    finally:
        queue.close()


def test_a_queued_run_whose_summary_now_fails_is_refused_with_that_reason():
    control = Turn()
    queue = _queue(control)
    try:
        queue.add(queue_requests.request("fixed"))
        control.confirm_raises = RuntimeError("worker gone")
        queue.run()
        assert control.started == []
        reason, (_, problems) = queue.view().held
        assert reason == "refused" and problems[""][0] == "confirm-failed"
    finally:
        queue.close()


def test_a_queued_run_without_a_confirmation_is_not_asked_at_its_turn():
    control = Turn(declares=False)
    queue = _queue(control)
    try:
        queue.add(queue_requests.request("fixed"))
        queue.run()
        assert control.confirmed == [] and len(control.started) == 1
    finally:
        queue.close()
