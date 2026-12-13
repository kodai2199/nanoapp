"""The hub's edges: the run bridge after the control is gone, the closing step's references, and a
project reopened while the old control is still closing (M6 step 8 fix X5)."""

from __future__ import annotations

import gc
import threading

from tests.bridges_support import enter_project, make_project, settle, until
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_the_run_bridge_shows_nothing_going_once_the_control_is_gone(
    run_set: RunSet,
) -> None:
    """Between `closing()` and the project's move the old run must not stay "running"."""
    control = open_project(run_set)
    control.show(busy=True, state="running", title="T", started=1.0, run="r1")
    until(lambda: run_set.run.view["busy"], what="the run going")
    assert run_set.run.locked
    run_set.base.bench.hub.closing()  # the bench is closing: nobody sees the control
    assert run_set.run.view["busy"] is False and run_set.run.locked is False
    assert run_set.run.view["state"] == "idle" and run_set.run.canStart is False


def test_the_closing_step_holds_the_control_and_not_the_hub(run_set: RunSet) -> None:
    open_project(run_set)
    hub = run_set.base.bench.hub
    step = hub.closing()
    held = [cell.cell_contents for cell in (step.__closure__ or ())]
    assert hub not in held and run_set.base.bench not in held
    assert not [r for r in gc.get_referents(*held) if r is hub]
    step()


def test_a_project_reopened_while_the_old_control_closes_gets_a_new_one(
    run_set: RunSet,
) -> None:
    """The bench's close timed out while the old control was still closing: the next project's
    control is another one, on another live bench, and the old control is not touched."""
    old = open_project(run_set, "g")
    make_project(run_set.base, "h")
    old_live = run_set.live.live
    gate = threading.Event()
    old.close_gate = gate
    run_set.base.shell.leaveProject()
    until(lambda: old.called("close"), what="the old control closing")
    run_set.base.bench._life._close_timed_out()  # declared closed, the job goes on
    until(lambda: not run_set.base.bench.closing, what="the bench closed")
    assert not old.closed_with[1:] and old.called("abandon") == []
    assert run_set.base.bench.hub.control is None
    enter_project(run_set.base, "h")
    until(lambda: len(run_set.controls.made) == 2, what="the new control")
    new = run_set.controls.control
    assert new is not old and new.live is not old_live
    assert run_set.base.bench.hub.control is new and not new.closed
    gate.set()  # the old one ends later, on its own thread
    settle()
    assert run_set.base.bench.hub.control is new and not new.closed
    assert new.called("close") == [] and new.called("abandon") == []


def test_the_old_controls_late_callbacks_reach_nothing(run_set: RunSet) -> None:
    """Its threads may still call back after the project moved: no line, no point, no change of
    the old run reaches the new project's `Run` (the pipe is the hub's, the control's is not)."""
    old = open_project(run_set, "g")
    make_project(run_set.base, "h")
    run_set.base.shell.leaveProject()
    until(lambda: old.called("close"), what="the old control closing")
    until(lambda: not run_set.base.bench.closing, what="the bench closed")
    enter_project(run_set.base, "h")
    until(lambda: len(run_set.controls.made) == 2, what="the new control")
    new = run_set.controls.control
    until(lambda: new.called("offers"), what="the offers")
    seen: list[str] = []
    run_set.run.stateChanged.connect(lambda: seen.append("state"))
    old.kwargs["on_log"]("r1", {"text": "late", "level": "info"})
    old.kwargs["on_points"]("r1", [{"x": 1.0, "y": 2.0}])
    old.kwargs["on_change"]()
    new.show(
        busy=False
    )  # a signal from the new control, after the old ones: the order is kept
    settle()
    assert run_set.run.log.rowCount() == 0
    assert seen == []
