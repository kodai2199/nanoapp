"""The core lets the control go only after the ending listeners have returned, so a check made at the end
can still be told run-active; it then sends a change notice, and the form is checked again and Start is live."""

from types import SimpleNamespace


from tests.bridges_support import settle, until
from tests.run_support import RunSet
from tests.bridges.test_bridges_run_run import going, ready
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_the_run_blocker_clears_when_the_control_is_released_after_the_ending(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    run = run_set.run
    until(lambda: run.canStart, what="Start live")
    going(control, run_set, run="r1", started=100.0)
    control.blockers = (
        Problem("run-active", {"experiment": "Transfer curve"}),
    )  # the core holds it
    # the run ends: the view says Done at once, the core still holds the control
    control.show(state="done", busy=False, run="r1", started=100.0)
    control.end(SimpleNamespace(run="r1", state="done"))
    until(
        lambda: run.view["state"] == "done" and not run.view["busy"], what="the ending"
    )
    until(lambda: run.blocker.get("code") == "run-active", what="the check at the end")
    settle()
    control.blockers = ()  # the listeners returned: the core releases and sends a change notice
    control.kwargs["on_change"]()
    until(
        lambda: run.canStart and not run.blocker,
        what=f"the form checked again (blocker {dict(run.blocker)})",
    )


def test_change_notices_while_another_holder_keeps_the_control_do_not_check_each(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    run = run_set.run
    until(lambda: run.canStart, what="Start live")
    # the last run's parameters read after the first check still ask for a check of their own
    until(lambda: not run.launching(), what="the last read")
    # the bench lent to someone else: run-active with no run named, and no ending to wait for
    control.blockers = (Problem("run-active", {"experiment": ""}),)
    run._check.schedule()
    until(lambda: run.blocker.get("code") == "run-active", what="the blocker")
    until(
        lambda: not (run.launching("check") or run._check.check_timer.isActive()),
        what="the check",
    )
    checks = len(control.called("check"))
    for _ in range(20):
        control.kwargs["on_change"]()
    settle(5)
    until(
        lambda: not (run.launching("check") or run._check.check_timer.isActive()),
        what="no check",
    )
    assert len(control.called("check")) == checks


def test_start_stays_off_from_the_ending_until_a_fresh_check_says_yes(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    run = run_set.run
    until(lambda: run.canStart, what="Start live")
    going(control, run_set, run="r1", started=100.0)
    until(lambda: not run.canStart, what="Start off while the run goes")
    seen: list[bool] = []
    run.canStartChanged.connect(lambda: seen.append(run.canStart))
    control.blockers = (
        Problem("run-active", {"experiment": "Transfer curve"}),
    )  # the core holds it for the ending's listeners
    control.show(state="done", busy=False, run="r1", started=100.0)
    control.end(SimpleNamespace(run="r1", state="done"))
    until(
        lambda: run.view["state"] == "done" and not run.view["busy"], what="the ending"
    )
    until(lambda: run.blocker.get("code") == "run-active", what="the check at the end")
    settle()
    # the check from before the run is not taken for this one: Start never blinked on
    assert True not in seen, seen
    control.blockers = ()
    control.kwargs["on_change"]()
    until(lambda: run.canStart, what="Start once the control is let go")
