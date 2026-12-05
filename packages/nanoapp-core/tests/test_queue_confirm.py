"""The queue asks for a confirmation only of an experiment that declares `confirm`: any
other is added with () and nothing is asked, so a bench that cannot take it yet holds the
queue at its blocker instead of refusing the add."""

import importlib.util
from pathlib import Path

import pytest
from nanoapp_core.experiments import Blocker
from nanoapp_core.runcontrol import RunRefused

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "queue_confirm_base", HERE / "test_runqueue_m64.py"
)
m64 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m64)


class Control(m64.Control):
    """The sweep's manifest block, with or without `confirm`; a confirm that reports a pick
    problem, as the core does for a role the bench has no channel for."""

    def __init__(self, confirms: bool):
        super().__init__()
        self.confirms = confirms

    def declared(self, ref):
        block = m64._declared() if ref == m64.REF else None
        if block is None or self.confirms:
            return block
        return {k: v for k, v in block.items() if k != "confirm"}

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
    return m64.base.RunQueue(control)


def test_the_sweep_declares_confirm_in_its_manifest():
    assert m64._declared().get("confirm") is True


def test_without_confirm_an_entry_is_added_unasked_and_holds_at_its_blocker(plain):
    missing = Blocker("missing-role", ("sources",))
    plain.blockers = (missing,)
    queue = _queue(plain)
    try:
        entry = queue.add(m64.request("fixed"))
        assert entry.confirmation == () and plain.confirmed == []
        queue.run()
        assert plain.started == []
        reason, (blockers, _) = queue.view().held
        assert reason == "refused" and blockers == (missing,)
        assert len(queue.view().entries) == 1
    finally:
        queue.close()


def test_a_series_without_confirm_is_added_unasked(plain):
    queue = _queue(plain)
    try:
        entries = queue.add_series(m64.request("fixed"), "sources[0].value", "0:1:0.5")
        assert len(entries) == 3 and plain.confirmed == []
        assert {e.confirmation for e in entries} == {()}
    finally:
        queue.close()


def test_with_confirm_the_problems_still_refuse_the_add(asking):
    queue = _queue(asking)
    try:
        with pytest.raises(RunRefused, match="not picked"):
            queue.add(m64.request("fixed"))
        assert len(asking.confirmed) == 1 and queue.view().entries == ()
    finally:
        queue.close()


class Turn(m64.Control):
    """A control whose summary the test changes between the add and the entry's turn."""

    def __init__(self, declares: bool = True):
        super().__init__()
        self.declares = declares

    def declared(self, ref):
        block = super().declared(ref)
        if block is None or self.declares:
            return block
        return {k: v for k, v in block.items() if k != "confirm"}


def test_a_queued_run_whose_summary_is_unchanged_starts_with_its_lines():
    control = Turn()
    queue = _queue(control)
    try:
        entry = queue.add(m64.request("fixed"))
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
        queue.add(m64.request("fixed"))
        control.lines = ("Sources go to 2 V",)
        queue.run()
        assert control.started == []
        reason, (blockers, problems) = queue.view().held
        assert reason == "refused" and blockers == ()
        assert problems == {
            "": (
                "confirm-changed",
                (("Sources go to 1 V",), ("Sources go to 2 V",)),
            )
        }
        assert len(queue.view().entries) == 1  # it waits, not dropped
    finally:
        queue.close()


def test_a_queued_run_whose_summary_now_fails_is_refused_with_that_reason():
    control = Turn()
    queue = _queue(control)
    try:
        queue.add(m64.request("fixed"))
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
        queue.add(m64.request("fixed"))
        queue.run()
        assert control.confirmed == [] and len(control.started) == 1
    finally:
        queue.close()
