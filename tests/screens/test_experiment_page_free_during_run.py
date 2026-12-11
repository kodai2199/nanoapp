"""While a run goes, another experiment's page is free to set up the next measurement: its fields
take edits, Start waits (with the reason) and "Add to queue" is the way on, by button or Ctrl+Enter.
The running experiment's own page stays locked."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from tests.experiment_page_support import PageScreen, open_run, ready_other
from tests.experiments_screen_support import Make
from tests.screens.test_experiment_page_belongs import other_page

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

CTRL = Qt.KeyboardModifier.ControlModifier


def queue_calls(page: PageScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in page.screen.seams.queues[-1].calls if c[0] == name]


def test_the_page_of_another_experiment_is_free_while_a_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    # the running experiment's own page: locked
    assert page.inputs() and not any(h.property("enabled") for h in page.inputs())
    assert screen.texts("parametersCorner") == ["Locked while measuring"]
    ready_other(page)
    other = other_page(page)
    assert screen.items("otherRunLine") == []
    assert other.inputs() and all(h.property("enabled") for h in other.inputs())
    assert screen.one("runNameInput").property("enabled")
    assert screen.one("runSampleInput").property("enabled")
    assert screen.items("parametersCorner") == []
    # Start waits, and says why
    start = screen.one("startButton")
    assert start.property("visible") and not start.property("enabled")
    assert screen.texts("startWaitLine") == [
        "Starts when Transfer curve ends: add it to the queue"
    ]
    add = screen.one("queueNextButton")
    assert add.property("visible") and add.property("enabled")
    assert add.property("text") == "Add to queue"
    assert screen.one("addSeriesButton").property("enabled")
    # an edit is kept for this experiment
    other.run.setValue(other.run.experiment["parameters"][0]["name"], "0.4")
    screen.shown.settle()
    # the add button queues the form as shown
    screen.click(add)
    screen.shown.wait_until(lambda: queue_calls(other, "add"), "the queue asked to add")
    request = queue_calls(other, "add")[0][1]
    assert request.experiment == run_fake.RESISTANCE
    assert request.values[other.run.experiment["parameters"][0]["name"]] == "0.4"
    assert not [c for c in other.calls if c[0] == "start"]


def test_ctrl_enter_on_the_other_page_adds_to_the_queue_instead_of_starting(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    ready_other(page)
    other = other_page(page)
    screen = other.screen
    hints = screen.one("experimentPage").property("hints").toVariant()
    assert [str(h["label"]) for h in hints][0] == "add to queue"
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.wait_until(lambda: queue_calls(other, "add"), "the queue asked to add")
    assert not [c for c in other.calls if c[0] == "start"]


def test_the_running_page_is_still_locked_after_a_visit_and_edits_stay(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    other = other_page(page)
    other.run.setName("next")
    screen.shown.settle()
    screen.shown.click(screen.one("runBarShow"))
    screen.shown.wait_until(
        lambda: page.run.experiment.get("ref") == run_fake.REF, "the run's page"
    )
    screen.shown.settle()
    assert not any(h.property("enabled") for h in page.inputs())
    assert screen.items("startWaitLine") == [] and screen.items("queueNextButton") == []
    other_page(page)
    assert page.run.name == "next"
