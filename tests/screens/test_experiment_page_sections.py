"""What a run shows on the other sections (M6 step 9, part C): the running dot, the status
line's right side, nothing lost on a trip to Bench or Runs, the bench's words for a run."""

from __future__ import annotations

from dataclasses import replace

import pytest
from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.page import go, open_run
from tests.harness.experiments import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

SECTIONS = ["experiments", "bench", "runs"]
ROWS = ["benchRow", "experimentsRow", "runsRow"]
STATUS = {
    "starting": "Starting…",
    "running": "Running 00:38",
    "paused": "Paused",
    "stopping": "Stopping…",
    "making-safe": "Bringing instruments safe…",
}


def status(screen) -> str:
    return str(screen.visible("shell.statusLine.runLabel").property("text"))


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
        assert screen.present("shell.statusLine.runLabel"), section
        assert status(screen) == STATUS[state], section


def test_nothing_is_said_in_the_status_line_when_no_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    for section in SECTIONS:
        to(page.screen, section)
        assert page.screen.present("shell.statusLine.runLabel") == [], section


def test_the_status_line_follows_the_run_from_running_to_its_end(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    to(page.screen, "bench")
    go(page, "stopping")
    assert status(page.screen) == "Stopping…"
    go(page, "stopped")
    assert page.screen.present("shell.statusLine.runLabel") == []


@pytest.mark.parametrize(
    ("state", "dot"), [("running", True), ("paused", True), ("done", False)]
)
def test_the_experiments_entry_wears_a_dot_while_a_run_goes(
    experiments_screen: Make, state: str, dot: bool
) -> None:
    page = open_run(experiments_screen, state)
    for section in SECTIONS:
        to(page.screen, section)
        dots = [
            d
            for row in ROWS
            for d in page.screen.present(f"shell.nav.{row}.runningDot")
        ]
        assert len(dots) == int(dot), section


def test_a_trip_to_bench_and_runs_and_back_loses_nothing(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    notes = page.visible("details.notesField.field")
    screen.focus_on(notes)
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type("kept")
    points = page.visible("plotCard.runPlot").property("feed").property("count")
    values = dict(page.run.values)
    for section in ("bench", "runs", "experiments"):
        to(screen, section)
    assert screen.section() == "experiments"
    assert page.visible("details.notesField.field").property("text") == "kept"
    assert (
        page.visible("plotCard.runPlot").property("feed").property("count")
        == points
        > 0
    )
    assert dict(page.run.values) == values
    assert page.run.view["busy"] and page.says("header.stateTag") == "Running"
    assert len(page.present("header.stopButton")) == 1


def test_the_bench_names_a_run_that_goes_in_its_words(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    live = screen.fake.live
    live.current = replace(live.current, ready=False, waiting=(Problem("in-run"),))
    live.fire()
    to(screen, "bench")
    until(
        lambda: (
            "a run goes"
            in str(screen.visible("shell.bench.header.status").property("text"))
        ),
        what="the reason",
    )
    screen.shown.bridges.bench.refusedProblem.emit(
        "setValue", said(Problem("in-run", {"name": "gate"}))
    )
    until(
        lambda: screen.present("shell.bench.banners.messageBanner") != [],
        what="the refusal",
    )
    text = str(screen.visible("shell.bench.banners.messageBanner").property("text"))
    assert text == "A run is using gate: wait for it to end."
    assert "in-run" not in text


def test_the_bench_words_a_reload_refused_in_run_like_its_other_refusals(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    to(screen, "bench")
    screen.shown.bridges.bench.refusedProblem.emit("reload", said(Problem("in-run")))
    until(
        lambda: screen.present("shell.bench.banners.messageBanner") != [],
        what="the refusal",
    )
    text = str(screen.visible("shell.bench.banners.messageBanner").property("text"))
    assert text == "A run is going: wait for it to end."
