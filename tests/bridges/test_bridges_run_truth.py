"""The Run bridge never shows a wrong state at a run's start or end: sampled after every change
it makes, in the order the core really tells it (the real core's views, seen by an independent
reviewer's 50 ms sampler)."""

from __future__ import annotations

import threading
from pathlib import Path

from nanoapp.bridges import run as run_module
from nanoapp.bridges.run import view as view_module
from nanoapp_core.runcontrol import Request

from tests.bridges_support import settle, until
from tests.run_support import RunSet, collect_refusals, open_project
from tools.fakes.run import FakeControl, make_view

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"
REQUEST = Request(REF, {"vds": "0.1"}, "my run", "S", "")
FOLDER = Path("/data/u/g/r1")
FINAL = view_module.FINAL


def watch(run: run_module.Run) -> list[tuple[str, bool, str | None, bool | None, int]]:
    """Every (state, busy, the result's state, its `exporting`, log lines) the bridge shows
    after a change of any of them."""
    seen: list[tuple[str, bool, str | None, bool | None, int]] = []

    def take(*_: object) -> None:
        result = run.result or {}
        seen.append(
            (
                run.view["state"],
                run.view["busy"],
                result.get("state"),
                result.get("exporting"),
                run.log.rowCount(),
            )
        )

    for signal in (run.stateChanged, run.busyChanged, run.resultChanged):
        signal.connect(take)
    run.log.rowsInserted.connect(take)
    run.log.modelReset.connect(take)
    return seen


def ready(rs: RunSet) -> FakeControl:
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.folderName, what="the first check")
    return control


def show(control: FakeControl, **changes: object) -> None:
    base: dict[str, object] = {
        "run": "r1",
        "experiment": REF,
        "title": "Transfer curve",
        "request": REQUEST,
        "started": 100.0,
        "folder": FOLDER,
    }
    base.update(changes)
    control.show(**base)


def test_a_run_ending_never_shows_its_result_before_the_exports_are_told(
    run_set: RunSet,
) -> None:
    """The core says `done` while it still holds the run (`busy`, exports not yet begun), then
    that the exports go, then that the run is free: the page reads "making safe" until the
    exports are told, never a blank tag or a result that says it is not exporting."""
    control = ready(run_set)
    run = run_set.run
    show(control, state="making safe", busy=True)
    until(lambda: run.view["state"] == "making safe", what="making safe")
    seen = watch(run)
    show(control, state="done", busy=True)  # the runner's last event, the loan not back
    settle()
    show(control, state="done", busy=True, exporting=True)  # the ending's own view
    settle()
    show(control, state="done", busy=False, exporting=True)  # the loan is back
    until(lambda: run.view["exporting"] is True, what="the exports going")
    show(control, state="done", busy=False)
    until(lambda: run.view["exporting"] is False, what="the exports written")
    assert seen
    for state, busy, result_state, exporting, _ in seen:
        assert not (busy and state in FINAL), seen  # the tag would be blank
        assert result_state is None or not busy, seen
    # the result first appears with `exporting` already true
    first = next(s for s in seen if s[2] is not None)
    assert first[3] is True, seen


def test_a_start_never_shows_the_last_run_as_the_new_one(run_set: RunSet) -> None:
    """From the moment the page is busy for a new start, the last run's end state, result
    and log are not shown (they were, for one turn, before the core's first view)."""
    control = ready(run_set)
    run = run_set.run
    show(control, state="done", busy=False)
    until(lambda: run.view["state"] == "done", what="the last run")
    control.kwargs["on_log"](
        "r1", {"time": "00:1", "level": "info", "source": "exp", "text": "line"}
    )
    until(lambda: run.log.rowCount() == 1, what="a line")
    control.current = make_view()  # the control's own view: a start did not begin yet
    seen = watch(run)
    gate = threading.Event()
    control.start_gate = gate
    run.start()
    until(lambda: run.view["busy"], what="busy")
    assert run.view["state"] not in FINAL and run.result == {} and run.log.rowCount() == 0
    gate.set()
    show(control, state="starting", busy=True, started=200.0, run="r2")
    until(lambda: run.view["started"] == 200.0, what="the new run")
    for state, busy, result_state, _, lines in seen:
        assert not busy or (
            state not in FINAL and result_state is None and not lines
        ), seen


def test_a_refused_start_leaves_the_last_run_as_it_was(run_set: RunSet) -> None:
    from nanoapp_core.runcontrol import RunRefused

    control = ready(run_set)
    run = run_set.run
    show(control, state="done", busy=False)
    until(lambda: run.view["state"] == "done", what="the last run")
    control.kwargs["on_log"](
        "r1", {"time": "00:1", "level": "info", "source": "exp", "text": "line"}
    )
    until(lambda: run.log.rowCount() == 1, what="a line")
    control.refuse["start"] = RunRefused("Not now.", ())
    refused = collect_refusals(run.refusedProblem)
    run.start()
    until(lambda: refused, what="the refusal")
    until(lambda: not run.view["busy"], what="not busy")
    assert run.view["state"] == "done" and run.view["state"] == "done"
    assert run.log.rowCount() == 1
