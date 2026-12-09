"""Another experiment's page while a run goes: a form that cannot run says why and is not queued (the
form's own reason comes before "a run is going"), one "Add to queue" only, and once the form waits in the
queue the line says so. The fake core says `run-active` first among the other experiment's blockers, as
the real one does."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

from nanoapp import _run_fake as run_fake
from tests.bridges_support import until
from tests.experiment_page_support import PageScreen, open_run, ready_other
from tests.experiments_screen_support import Make
from tests.test_experiment_page_belongs import other_page
from tests.test_experiment_page_queue import CTRL_SHIFT, core_says, queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

CTRL = Qt.KeyboardModifier.ControlModifier


def other_while_running(make: Make, ready: bool) -> PageScreen:
    page = open_run(make, "running")
    if ready:
        ready_other(page)
    other = other_page(page)
    other.screen.shown.settle()
    return other


def test_a_form_that_cannot_run_says_why_and_is_not_queued(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=False)
    screen = other.screen
    assert other.run.blocker["code"] == "run-active"
    assert other.run.ownBlocker["code"] == "missing-role"
    assert screen.items("startLineRow")
    assert screen.texts("startLine") == ["Needs probe: no channel chosen"]
    assert not any(h.property("visible") for h in screen.items("startWaitLine"))
    assert not screen.one("queueNextButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.key(Qt.Key.Key_Return, CTRL_SHIFT)
    screen.shown.settle()
    assert queue_calls(other, "add") == []
    assert "probe" in str(screen.one("experimentMessage").property("text"))


def test_a_form_that_can_run_is_queued_and_the_line_waits_for_the_run(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    assert other.run.ownBlocker == {}
    assert screen.items("startLineRow") == []
    assert screen.texts("startWaitLine") == [
        "Starts when Transfer curve ends: add it to the queue"
    ]
    assert screen.one("queueNextButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.wait_until(lambda: queue_calls(other, "add"), "the queue asked to add")


def test_there_is_one_add_to_queue_while_another_experiment_runs(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    shown = [
        h
        for name in ("queueNextButton", "addToQueueButton")
        for h in screen.items(name)
        if h.property("visible")
    ]
    assert [str(h.property("text")) for h in shown] == ["Add to queue"]
    assert screen.one("queueNextButton").property("visible")


def test_a_form_with_no_run_going_has_its_own_add_to_queue_only(
    experiments_screen: Make,
) -> None:
    screen = open_run(experiments_screen, "form").screen
    assert screen.one("addToQueueButton").property("visible")
    assert not any(h.property("visible") for h in screen.items("queueNextButton"))


def test_the_line_says_the_form_is_queued_once_it_is(experiments_screen: Make) -> None:
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    entry = run_fake.entries(0.1)[0]
    mine = replace(
        entry, request=replace(entry.request, experiment=run_fake.RESISTANCE)
    )
    core_says(other, entries=(mine,), on=True, position=1, total=1)
    until(
        lambda: (
            screen.texts("startWaitLine") == ["Queued: starts when Transfer curve ends"]
        ),
        what="the line to say it is queued",
    )
    assert "add it to the queue" not in " ".join(screen.texts("startWaitLine"))
