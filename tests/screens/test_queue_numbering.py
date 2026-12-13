"""The queue's "Run n of m" counts the queue's runs only: a run begun with Start is not one (title, tag,
bar and status line say nothing of the queue until its first run begins), and a queue whose last run
was stopped is not held."""

from __future__ import annotations

import pytest

from tools.fakes import run as run_fake
from nanoapp_sdk.problem import Problem
from tests.harness.page import open_run
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_queue import core_says
from tests.screens.test_window_title import PLAIN, title
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


@pytest.mark.parametrize(
    ("code", "alone", "numbered"),
    [
        ("en", "Running · ", "Run 1 of 1 · "),
        ("it", "Misura in corso · ", "Misura 1 di 1 · "),
    ],
)
def test_a_run_begun_with_start_is_not_run_one_of_the_queue(
    experiments_screen: Make, code: str, alone: str, numbered: str
) -> None:
    page = open_run(experiments_screen, "running")
    shown = page.screen.shown
    act(shown.bridges.language, "setLanguage", code=code)
    core_says(page, entries=run_fake.entries(0.3), on=True, position=0, total=1)
    shown.wait_until(
        lambda: title(page) == alone + PLAIN, f"{alone!r}, {title(page)!r}"
    )
    # the queue's own first run begins
    core_says(page, entries=(), on=True, position=1, total=1)
    shown.wait_until(
        lambda: title(page) == numbered + PLAIN, f"{numbered!r}, {title(page)!r}"
    )


def test_the_tag_the_status_line_and_the_bar_name_a_queue_run_only_once_one_begins(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    shown = screen.shown
    core_says(page, entries=run_fake.entries(0.3), on=True, position=0, total=1)
    assert page.text("stateTag") == "Running"
    assert " of " not in str(screen.one("statusRun").property("text"))
    core_says(page, entries=(), on=True, position=1, total=1)
    shown.wait_until(lambda: page.text("stateTag") == "Running · Run 1 of 1", "the tag")
    assert "Run 1 of 1" in str(screen.one("statusRun").property("text"))


def test_a_hold_after_a_run_begun_with_start_does_not_name_a_number(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    core_says(
        page,
        entries=run_fake.entries(0.3),
        on=True,
        position=0,
        total=1,
        hold_after=True,
    )
    assert page.screen.texts("holdsAfterLine") == ["Holds after this run"]
    core_says(page, position=1)
    page.screen.shown.wait_until(
        lambda: page.screen.texts("holdsAfterLine") == ["Holds after run 1 of 1"],
        "the number",
    )


def test_the_tag_keeps_its_run_while_a_point_hold_holds_the_queue(
    experiments_screen: Make,
) -> None:
    """Run 1 of 3 ends, the queue is held after it and goes on: the tag says "Run 1 of 3"
    the whole time, it did not drop the number while held and take it back."""
    page = open_run(experiments_screen, "done")
    shown = page.screen.shown
    core_says(page, entries=run_fake.entries(0.3), on=True, position=1, total=3)
    shown.wait_until(lambda: page.text("stateTag") == "Done · Run 1 of 3", "run 1 of 3")
    core_says(page, on=False, position=None, total=None, held=Problem("held-point"))
    shown.wait_until(
        lambda: shown.bridges.queue.held.get("code") == "held-point", "the hold"
    )
    assert page.text("stateTag") == "Done · Run 1 of 3"
    core_says(page, on=True, position=1, total=3, held=None)
    assert page.text("stateTag") == "Done · Run 1 of 3"
    core_says(page, entries=(), on=False, position=None, total=None)
    shown.wait_until(lambda: page.text("stateTag") == "Done", "the queue over")
