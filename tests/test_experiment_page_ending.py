"""What the page says, in the eye's first look, when a run ends NOT safe (M6 step 10 Kd, item 1) and
while it stops (item 3): the state tag, the status line's items and the progress line.
Tones are read as the codes the screens set; the words are the words files'."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from nanoapp import _run_fake as run_fake
from nanoapp_core.experiments import Blocker
from tests.experiment_page_support import PageScreen, open_run
from tests.experiments_screen_support import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)


def tag_of(page: PageScreen) -> tuple[str, str]:
    one = page.screen.one("stateTag")
    return str(one.property("text")), str(one.property("tone"))


def status_entries(page: PageScreen) -> dict[str, str]:
    """The status line's instruments and roles: text -> status."""
    return {
        str(i.property("text")): str(i.property("status"))
        for i in page.screen.items("statusEntry")
    }


def stopped_not_safe() -> run_fake.Scene:
    return run_fake._ended(  # noqa: SLF001
        "aborted",
        47,
        run_fake.line(39, "State: aborted"),
        elapsed=39.0,
        safe=False,
        not_safe=(run_fake.UNSAFE,),
        blockers=(Blocker("not-safe", ("gate", "smu1:a")),),
        bench="notsafe",
    )


STATES: dict[str, Callable[[], Any]] = {"stopped-notsafe": stopped_not_safe}


@pytest.fixture
def more_states(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, make in STATES.items():
        monkeypatch.setitem(run_fake.STATES, name, make)


@pytest.mark.parametrize(
    ("state", "text"),
    [
        ("notsafe", "Failed · NOT safe"),
        ("stopped-notsafe", "Stopped · NOT safe"),
    ],
)
def test_a_run_that_ended_not_safe_says_so_in_its_tag_in_the_danger_tone(
    experiments_screen: Make, more_states: None, state: str, text: str
) -> None:
    page = open_run(experiments_screen, state)
    assert tag_of(page) == (text, "danger")


@pytest.mark.parametrize(
    ("state", "text", "tone"),
    [
        ("failed", "Failed", "danger"),
        ("lost", "Failed", "danger"),
        ("stopped", "Stopped", "warning"),
        ("done", "Done", "success"),
    ],
)
def test_a_run_that_ended_safe_keeps_its_plain_tag(
    experiments_screen: Make, state: str, text: str, tone: str
) -> None:
    page = open_run(experiments_screen, state)
    assert tag_of(page) == (text, tone)


@pytest.mark.parametrize("section", ["experiments", "runs", "bench"])
def test_the_status_lines_item_of_a_role_not_safe_is_in_the_danger_tone(
    experiments_screen: Make, section: str
) -> None:
    page = open_run(experiments_screen, "notsafe")
    screen = page.screen
    screen.shown.bridges.shell.setSection(section)
    screen.shown.settle()
    entries = status_entries(page)
    assert entries["gate at 2.000 V"] == "bad", entries


def test_the_status_lines_item_of_a_role_away_but_safe_stays_amber(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form-away")
    entries = status_entries(page)
    assert entries["gate at 2.000 V"] == "warn", entries


# 3. while a run stops, no estimate


@pytest.mark.parametrize("state", ["stopping", "making-safe"])
def test_while_a_run_stops_the_progress_line_has_no_estimate(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    bar = page.screen.one("runProgress")
    assert str(bar.property("leftText")) == "47 of 81 points"
    assert str(bar.property("middleText")) == "00:38 elapsed"
    assert str(bar.property("rightText")) == ""
    assert bar.property("barShown")


def test_while_a_run_goes_the_progress_line_keeps_its_estimate(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    bar = page.screen.one("runProgress")
    assert str(bar.property("rightText")) == "about 00:26 left"
