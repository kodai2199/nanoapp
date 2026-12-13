"""`Run.ended(state)` once for EVERY run, keyed by run id, even when a queue chain starts the
next run before the window read the view of the one before (M6 step 8 fix Y4)."""

from __future__ import annotations

from types import SimpleNamespace

from tests.bridges_support import settle, until
from tests.run_support import RunSet
from tests.bridges.test_bridges_run_run import going, ready

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_a_chain_does_not_hide_the_ending_of_the_run_before(run_set: RunSet) -> None:
    control = ready(run_set)
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    going(control, run_set, run="rA", started=100.0)
    # A ends and B starts before the window's thread read the view once.
    # (the fake tells the window at once, the window reads on its next turn)
    control.show(state="stopped", busy=False, run="rA", started=100.0)
    control.show(state="running", busy=True, run="rB", started=200.0)
    control.end(SimpleNamespace(run="rA", state="stopped"))
    until(lambda: run_set.run.view["started"] == 200.0 and ended, what="the chain")
    assert ended == ["stopped"]
    control.show(state="done", busy=False, run="rB", started=200.0)
    control.end(SimpleNamespace(run="rB", state="done"))
    until(lambda: len(ended) == 2, what="the second ending")
    settle()
    assert ended == ["stopped", "done"]


def test_a_run_whose_ending_the_view_showed_is_told_once(run_set: RunSet) -> None:
    control = ready(run_set)
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    going(control, run_set, run="rA", started=100.0)
    control.show(state="done", busy=False, run="rA", started=100.0)
    until(lambda: ended, what="the ending")
    control.end(SimpleNamespace(run="rA", state="done"))
    control.end(SimpleNamespace(run="rA", state="done"))
    control.end(None)  # nothing began: nothing to tell
    settle()
    assert ended == ["done"]
