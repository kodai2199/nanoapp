"""Telling you (M6.3 step 2, H8 and H9): when the queue holds, and when a queue of runs ends,
the window asks for attention and the notifier sends a desktop notification; a run on its own
tells nothing. The fake queue plays the core (`core_says`), a recorder stands in for the
system's notification."""

from __future__ import annotations


import pytest

from nanoapp_sdk.problem import Problem
from tests.harness.page import open_run, PageScreen
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_queue import core_says
from tests.bridges_support import act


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


@pytest.mark.parametrize(
    ("code", "told"),
    [
        ("en", ("Queue held", "Run 3 of 5 waits. Stopped by you")),
        ("it", ("Coda in attesa", "La misura 3 di 5 attende. Fermata a mano")),
    ],
)
def test_a_hold_from_none_tells_once_with_the_run_that_waits(
    experiments_screen: Make, code: str, told: tuple[str, str]
) -> None:
    page = open_run(experiments_screen, "queue")
    act(page.screen.shown.bridges.language, "setLanguage", code=code)
    sent = listen(page)
    assert alerts(page) == 0
    core_says(page, held=Problem("held-stopped"))
    settle(page)
    assert sent == [told]
    assert alerts(page) == 1


@pytest.mark.parametrize(
    ("code", "told"),
    [
        ("en", ("Queue held", "Run 3 of 5 waits. Held here, as you asked")),
        (
            "it",
            (
                "Coda in attesa",
                "La misura 3 di 5 attende. In attesa qui, come richiesto",
            ),
        ),
    ],
)
def test_a_hold_point_tells_what_you_asked(
    experiments_screen: Make, code: str, told: tuple[str, str]
) -> None:
    page = open_run(experiments_screen, "queue")
    act(page.screen.shown.bridges.language, "setLanguage", code=code)
    sent = listen(page)
    core_says(page, held=Problem("held-point"))
    settle(page)
    assert sent == [told]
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


def test_a_hold_in_a_queue_not_seen_going_has_the_sentence_alone(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-held-stopped")
    sent = listen(page)
    core_says(page, on=False, held=None, position=None, total=None)
    settle(page)
    assert sent == []  # a queue put off from a hold (cleared) is not "done"
    core_says(page, on=True, position=None, total=None, held=Problem("held-stopped"))
    settle(page)
    assert sent == [("Queue held", "Stopped by you")]


def test_a_queue_of_three_that_ends_says_done(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    core_says(page, total=3, position=3)
    settle(page)
    core_says(page, on=False, held=None, position=None, total=None)
    settle(page)
    assert sent == [("Queue done", "3 runs")]
    assert alerts(page) == 1


def test_a_queue_of_one_that_ends_tells_nothing(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    core_says(page, total=1, position=1)
    core_says(page, on=False, held=None, position=None, total=None)
    settle(page)
    assert sent == [] and alerts(page) == 0


def test_a_run_on_its_own_tells_nothing(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    sent = listen(page)
    settle(page)
    assert sent == [] and alerts(page) == 0


def test_the_switch_off_keeps_the_alert_and_drops_the_notification(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    act(
        page.screen.shown.bridges.settings,
        "set",
        scope="app",
        name="queue_notifications",
        value=False,
    )
    core_says(page, held=Problem("held-stopped"))
    settle(page)
    assert sent == [] and alerts(page) == 1


def test_a_hold_after_the_last_run_names_no_run_that_waits(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    core_says(page, total=5, position=5)
    settle(page)
    core_says(page, held=Problem("held-stopped"))
    settle(page)
    assert sent == [("Queue held", "Stopped by you")]


def test_a_queue_cleared_while_a_run_goes_says_nothing_when_it_ends(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    sent = listen(page)
    core_says(page, total=3, position=2)
    settle(page)
    page.screen.shown.bridges.queue.clear()
    core_says(page, total=2, position=2)
    settle(page)
    core_says(page, on=False, held=None, position=None, total=None)
    settle(page)
    assert sent == [] and alerts(page) == 0
    # the next queue tells again
    core_says(page, on=True, total=3, position=3)
    settle(page)
    core_says(page, on=False, held=None, position=None, total=None)
    settle(page)
    assert sent == [("Queue done", "3 runs")]
