"""Telling you (M6.3 step 2, H8 and H9): when the queue holds, and when a queue of runs ends,
the window asks for attention and the notifier sends a desktop notification; a run on its own
tells nothing. The fake queue plays the core (`core_says`), a recorder stands in for the
system's notification."""

from __future__ import annotations


from nanoapp_sdk.problem import Problem
from tests.harness.page import open_run, PageScreen
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_queue import core_says

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def listen(page: PageScreen) -> list[tuple[str, str]]:
    """Every notification the app sends from now on (the app is never the active window)."""
    sent: list[tuple[str, str]] = []
    notifier = page.screen.shown.bridges.notifier
    notifier._send = lambda title, text: sent.append((title, text))
    notifier._active = lambda: False
    return sent


def alerts(page: PageScreen) -> int:
    return int(page.screen.find("queueTelling").property("alerts"))


def settle(page: PageScreen) -> None:
    page.screen.shown.settle()


def test_a_hold_from_none_tells_once_with_the_run_that_waits(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    assert alerts(page) == 0
    core_says(page, held=Problem("held-stopped"))
    settle(page)
    assert sent == [("Queue held", "Run 3 of 5 waits. Stopped by you")]
    assert alerts(page) == 1


def test_a_queue_that_stays_held_tells_nothing_more(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    core_says(page, held=Problem("held-stopped"))
    settle(page)
    core_says(page, held=Problem("held-stopped"), hold_after=True)
    core_says(page, held=Problem("held-failed", {"error": "boom"}))
    settle(page)
    assert len(sent) == 1 and alerts(page) == 1
    core_says(page, held=None)  # continued...
    core_says(page, held=Problem("held-stopped"))  # ...and held again: told again
    settle(page)
    assert len(sent) == 2 and alerts(page) == 2


def test_a_queue_of_three_that_ends_says_done(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    core_says(page, total=3, position=3)
    settle(page)
    core_says(page, on=False, held=None, position=None, total=None)
    settle(page)
    assert sent == [("Queue done", "3 runs")]
    assert alerts(page) == 1


def test_the_switch_off_keeps_the_alert_and_drops_the_notification(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    page.screen.shown.bridges.settings.set("app", "queue_notifications", False)
    core_says(page, held=Problem("held-stopped"))
    settle(page)
    assert sent == [] and alerts(page) == 1
