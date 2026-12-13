"""The window title says what goes (M6.3 step 2, Q4): "Held · ", "Paused · ", "Run 2 of 5 · "
for a queue, "Running · " for a run on its own, then the plain title again. The fake control
and queue of the picture states drive the run; both languages."""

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

PLAIN = "NanoApp - g"

PREFIXES = {
    "en": {
        "running": "Running · ",
        "paused": "Paused · ",
        "queue": "Run 2 of 5 · ",
        "queue-held-stopped": "Held · ",
        "done": "",
        "form": "",
    },
    "it": {
        "running": "Misura in corso · ",
        "paused": "In pausa · ",
        "queue": "Misura 2 di 5 · ",
        "queue-held-stopped": "In attesa · ",
        "done": "",
        "form": "",
    },
}


def title(page: PageScreen) -> str:
    return str(page.screen.shown.window.title())


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("state", list(PREFIXES["en"]))
def test_the_title_starts_with_what_goes(
    experiments_screen: Make, code: str, state: str
) -> None:
    page = open_run(experiments_screen, state)
    act(page.screen.shown.bridges.language, "setLanguage", code=code)
    want = PREFIXES[code][state] + PLAIN
    page.screen.shown.wait_until(
        lambda: title(page) == want, f"{want!r}, is {title(page)!r}"
    )


def test_the_title_follows_the_queue_and_goes_plain_again(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    shown = page.screen.shown
    shown.wait_until(lambda: title(page) == "Run 2 of 5 · " + PLAIN, "run 2 of 5")
    core_says(page, held=Problem("held-stopped"))
    shown.wait_until(lambda: title(page) == "Held · " + PLAIN, "held")
    core_says(page, held=None, position=3)
    shown.wait_until(lambda: title(page) == "Run 3 of 5 · " + PLAIN, "run 3 of 5")
    core_says(page, on=False, held=None, position=None, total=None)
    shown.wait_until(lambda: title(page) == "Running · " + PLAIN, "the run alone")
