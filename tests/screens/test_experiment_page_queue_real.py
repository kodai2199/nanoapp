"""One real queue flow, by keys, on an experiment's page (M6 step 9, part D): a series of three
values from "Add a series…", run one after another from the queue on the simulated source
meter and the core's test plugin `scenarios`, off-screen, a real worker process each. The
project is opened and the bench made ready through the bridges; the rest is keys. Waits are on
properties, never fixed sleeps."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from tests.bridges_support import gone, until, worker_token  # noqa: F401
from tests.bridges.test_bridges_run_real import REF
from tests.screens.test_experiment_page_real import (
    Keys,
    focus_card,
    Start,
    make_context,
    ready_bench,
)

pytest_plugins = ("tests.bridges_support",)

# Three values of `stop`: two, three and four points at the default step of 0.5 V.
VALUES = "0.5, 1.0, 1.5"
POINTS = (2, 3, 4)


def open_page(keys: Keys) -> None:
    """The Experiments section, the experiment's card, Enter: its page."""
    run = keys.run
    keys.key(Qt.Key.Key_2)
    keys.wait(
        lambda: keys.shown.bridges.shell.section == "experiments",
        "the Experiments section",
    )
    keys.wait(lambda: keys.focus_in("experimentGrid"), "the focus on the list")
    focus_card(keys, "Tagged")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: bool(keys.prop("experimentPage", "visible")), "the page")
    keys.wait(lambda: run.canStart, "the form checked")


def dialog_prop(keys: Keys, name: str, prop: str) -> Any:
    """A property of an object in the dialog's popup layer (not under the window's content)."""
    return keys.shown.find(name).property(prop)


def add_the_series(keys: Keys, values: str = VALUES, wait: bool = False) -> None:
    """Add a series…, the parameter `stop`, the values, "Wait for me between runs" if `wait`, Add."""
    keys.tab_to("addSeriesButton")
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: bool(dialog_prop(keys, "seriesDialog", "opened")), "the series dialog"
    )
    keys.wait(lambda: keys.focus_in("seriesValuesInput"), "the focus in the values")
    keys.shown.settle()  # the dialog's own focus is given when it is open
    # the parameter: back to the box, Enter opens its list, Down, Enter picks
    keys.key(Qt.Key.Key_Backtab)
    keys.wait(
        lambda: keys.focus_in("seriesParameterInput"), "the focus on the parameter"
    )
    keys.key(Qt.Key.Key_Return)
    keys.key(Qt.Key.Key_Down)
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: dialog_prop(keys, "seriesParameter", "currentValue") == "stop",
        "stop chosen",
    )
    keys.key(Qt.Key.Key_Tab)
    keys.wait(
        lambda: keys.focus_in("seriesValuesInput"), "the focus back in the values"
    )
    keys.type_over(values)
    keys.wait(
        lambda: str(dialog_prop(keys, "seriesPreview", "text")).startswith(
            f"That makes {len(values.split(','))} runs"
        ),
        "the preview",
    )
    assert dialog_prop(keys, "seriesAdd", "enabled")
    if wait:  # Tab to the switch, Space, and back to the values for Enter
        keys.key(Qt.Key.Key_Tab)
        keys.wait(lambda: keys.focus_in("seriesWaitBetween"), "the focus on the switch")
        keys.key(Qt.Key.Key_Space)
        keys.wait(
            lambda: dialog_prop(keys, "seriesWaitBetween", "checked") is True,
            "waiting on",
        )
        keys.key(Qt.Key.Key_Backtab)
        keys.wait(
            lambda: keys.focus_in("seriesValuesInput"), "the focus back in values"
        )
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: not dialog_prop(keys, "seriesDialog", "opened"), "the dialog closed"
    )


def test_a_series_of_three_runs_from_the_queue_on_the_simulated_meter(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    keys = Keys(shown)
    bench = ready_bench(shown, ctx)
    pids = set(bench._life.live.pids())
    try:
        run = keys.run
        queue = shown.bridges.queue
        until(
            lambda: any(
                o["ref"] == REF and o["canStart"]
                for o in shown.bridges.experiments.offers
            ),
            what="startable",
        )
        seen: list[tuple[int, int]] = []
        queue.positionChanged.connect(
            lambda: seen.append((queue.position, queue.total))
        )
        open_page(keys)

        add_the_series(keys)
        keys.wait(lambda: queue.waiting == 3, "three entries in the queue")
        keys.wait(
            lambda: len(keys.shown_items("queueRow")) == 3, "three rows in the card"
        )
        assert keys.text("queueCount") == "3 waiting"

        # the queue goes: Run the queue (the button, Enter)
        keys.tab_to("runQueueButton")
        keys.key(Qt.Key.Key_Return)
        # A run lasts about a second and the bridge shows the queue as it is when it
        # gets to it, so a busy machine skips the position of a run (or the page's
        # tag for it): not every one is seen, only that they come in order. The words
        # of the tag are covered in test_experiment_page_queue.
        keys.wait(lambda: queue.waiting == 0, "the last entry taken")
        keys.wait(lambda: not queue.on and not run.busy, "the queue ends")
        positions = [p for p, _ in seen if p > 0]
        assert positions == sorted(positions) and set(positions) <= {1, 2, 3}
        assert all(t == 3 for p, t in seen if p > 0)
        assert run.state == "done" and run.points == POINTS[-1]
        assert "· outputs at zero" in keys.text("detail")
        assert queue.waiting == 0 and not queue.held
        keys.wait(
            lambda: keys.shown_items("queueRow") == [], "the queue's card is empty"
        )
        assert keys.shown_items("runQueueButton") == []

        # three records in Runs
        # Ctrl+3 works from anywhere, a field included: a plain 3 is a digit typed when the
        # focus, as the runs end, rests in a parameter's field (it did on the CI runner)
        keys.ctrl(Qt.Key.Key_3)
        keys.wait(lambda: shown.bridges.shell.section == "runs", "the Runs section")
        keys.wait(lambda: len(keys.shown_items("runRow")) == 3, "three records in Runs")
    finally:
        # also when the body failed: no worker is left behind
        pids |= set(bench._life.live.pids())
        shown.bridges.shell.leaveProject()
        until(lambda: not bench.active, what="left")
    assert gone(sorted(pids)), f"workers left: {sorted(pids)}"
    assert shown.warnings == []


def test_a_series_that_waits_for_me_holds_between_its_runs_and_goes_on_by_keys(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    keys = Keys(shown)
    bench = ready_bench(shown, ctx)
    pids = set(bench._life.live.pids())
    try:
        run = keys.run
        queue = shown.bridges.queue
        until(
            lambda: any(
                o["ref"] == REF and o["canStart"]
                for o in shown.bridges.experiments.offers
            ),
            what="startable",
        )
        open_page(keys)
        add_the_series(keys, "0.5, 1.0", wait=True)
        # run, hold, run: two runs wait, one hold sits between them
        keys.wait(lambda: queue.waiting == 2, "two runs in the queue")
        assert [e["kind"] for e in queue.entries] == ["run", "hold", "run"]
        keys.wait(lambda: len(keys.shown_items("queueHold")) == 1, "a hold in the card")
        keys.tab_to("runQueueButton")
        keys.key(Qt.Key.Key_Return)
        # run 1 goes, then the queue holds at the point
        keys.wait(lambda: queue.held.get("code") == "point", "the queue holds")
        keys.wait(lambda: not run.busy, "run 1 over")
        assert run.state == "done" and run.points == POINTS[0]
        assert keys.text("queueHeldText") == "Held here, as you asked"
        assert queue.waiting == 1
        # Continue by key starts run 2, which is the last
        keys.tab_to("continueButton")
        keys.key(Qt.Key.Key_Return)
        # (run 2 lasts about a second: a slow machine may look only when it is over,
        # so its being taken from the queue is what is waited for, not its running)
        keys.wait(lambda: not queue.held and queue.waiting == 0, "run 2 goes")
        keys.wait(lambda: not queue.on and not run.busy, "the queue ends")
        assert run.state == "done" and run.points == POINTS[1]
        assert queue.waiting == 0 and not queue.held
        keys.wait(lambda: keys.shown_items("queueHold") == [], "no hold left")
    finally:
        pids |= set(bench._life.live.pids())
        shown.bridges.shell.leaveProject()
        until(lambda: not bench.active, what="left")
        assert gone(sorted(pids)), f"workers left: {sorted(pids)}"
    assert shown.warnings == []
