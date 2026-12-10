"""What a run shows on the other sections (M6 step 9, part C): the running dot, the status
line's right side, nothing lost on a trip to Bench or Runs, the bench's words for a run."""

from __future__ import annotations

from dataclasses import replace

import pytest
from nanoapp_core.live.views import Reason
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.experiment_page_support import go, open_run
from tests.experiments_screen_support import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

SECTIONS = ["experiments", "bench", "runs"]
STATUS = {
    "starting": "Starting…",
    "running": "Running 00:38",
    "paused": "Paused",
    "stopping": "Stopping…",
    "making-safe": "Bringing instruments safe…",
}


def status(screen) -> str:
    return str(screen.one("statusRun").property("text"))


def to(screen, section: str) -> None:
    screen.shown.bridges.shell.setSection(section)
    screen.shown.settle()


@pytest.mark.parametrize("state", list(STATUS))
def test_the_status_line_says_the_run_on_every_section(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    screen = page.screen
    for section in SECTIONS:
        to(screen, section)
        assert screen.one("statusRun").property("visible"), section
        assert status(screen) == STATUS[state], section


def test_nothing_is_said_in_the_status_line_when_no_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    for section in SECTIONS:
        to(page.screen, section)
        assert page.screen.items("statusRun") == [], section


def test_the_status_line_follows_the_run_from_running_to_its_end(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    to(page.screen, "bench")
    go(page, "stopping")
    assert status(page.screen) == "Stopping…"
    go(page, "stopped")
    assert page.screen.items("statusRun") == []


@pytest.mark.parametrize(
    ("state", "dot"), [("running", True), ("paused", True), ("done", False)]
)
def test_the_experiments_entry_wears_a_dot_while_a_run_goes(
    experiments_screen: Make, state: str, dot: bool
) -> None:
    page = open_run(experiments_screen, state)
    for section in SECTIONS:
        to(page.screen, section)
        dots = [d for d in page.screen.items("runningDot") if d.property("visible")]
        assert len(dots) == int(dot), section


def test_a_trip_to_bench_and_runs_and_back_loses_nothing(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    notes = screen.one("runNotesInput")
    screen.focus_on(notes)
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type("kept")
    points = screen.one("runPlot").property("feed").property("count")
    values = dict(page.run.values)
    for section in ("bench", "runs", "experiments"):
        to(screen, section)
    assert screen.section() == "experiments"
    assert screen.one("runNotesInput").property("text") == "kept"
    assert screen.one("runPlot").property("feed").property("count") == points > 0
    assert dict(page.run.values) == values
    assert page.run.busy and page.text("stateTag") == "Running"
    assert len(screen.items("stopButton")) == 1


def test_the_bench_names_a_run_that_goes_in_its_words(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    live = screen.fake.live
    live.current = replace(live.current, ready=False, waiting=(Reason("in-run"),))
    live.fire()
    to(screen, "bench")
    until(
        lambda: "a run goes" in str(screen.one("benchStatus").property("text")),
        what="the reason",
    )
    screen.shown.bridges.bench.refused.emit("setValue", "in-run", "gate")
    until(lambda: screen.items("benchMessage") != [], what="the refusal")
    text = str(screen.one("benchMessage").property("text"))
    assert text == "A run is using gate: wait for it to end."
    assert "in-run" not in text


def test_the_bench_words_a_reload_refused_in_run_like_its_other_refusals(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    to(screen, "bench")
    screen.shown.bridges.bench.refused.emit("reload", "in-run", "")
    until(lambda: screen.items("benchMessage") != [], what="the refusal")
    text = str(screen.one("benchMessage").property("text"))
    assert text == "A run goes: wait for it to end."
