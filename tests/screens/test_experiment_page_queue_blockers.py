"""Another experiment's page while a run goes: a form that cannot run says why and is not queued (the
form's own reason comes before "a run is going"), one "Add to runs queue" only, and once the form waits in the
queue the line says so. The fake core says `run-active` first among the other experiment's blockers, as
the real one does."""

from __future__ import annotations


from PySide6.QtCore import Qt


from tests.harness.page import open_run, PageScreen, ready_other
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_belongs import other_page
from tests.screens.test_experiment_page_queue import CTRL_SHIFT, queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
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
    # the form's own reason is the Connections tag's (a red line only for a reason no card holds)
    assert other.present("header.startLineRow") == []
    assert other.says("form.connections.readyTag") == "probe needs a channel"
    assert other.visible("form.connections.readyTag").property("tone") == "danger"
    assert not other.present("header.startWaitLine")
    assert not other.visible("header.queueNextButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.key(Qt.Key.Key_Return, CTRL_SHIFT)
    screen.shown.settle()
    assert queue_calls(other, "add") == []
    assert "probe" in str(other.visible("messageLine").property("text"))


def test_a_form_that_can_run_is_queued_and_the_line_waits_for_the_run(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    assert other.run.ownBlocker == {}
    assert other.present("header.startLineRow") == []
    assert other.texts_at("header.startWaitLine") == [
        "Starts when Transfer curve ends: add it to the queue"
    ]
    assert other.visible("header.queueNextButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.wait_until(lambda: queue_calls(other, "add"), "the queue asked to add")


def test_there_is_one_add_to_queue_while_another_experiment_runs(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    shown = [
        h
        for path in ("header.queueNextButton", "form.addToQueueButton")
        for h in other.present(path)
        if h.property("visible")
    ]
    assert [str(h.property("text")) for h in shown] == ["Add to runs queue"]
    assert other.visible("header.queueNextButton").property("visible")
