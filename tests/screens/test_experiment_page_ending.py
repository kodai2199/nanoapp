"""What the page says, in the eye's first look, when a run ends NOT safe (M6 step 10 Kd, item 1) and
while it stops (item 3): the state tag, the status line's items and the progress line.
Tones are read as the codes the screens set; the words are the words files'."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tools.fakes import run as run_fake

from tests.harness.page import open_run, PageScreen
from tests.harness.experiments import Make
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def tag_of(page: PageScreen) -> tuple[str, str]:
    one = page.visible("header.stateTag")
    return str(one.property("text")), str(one.property("tone"))


def status_entries(page: PageScreen) -> dict[str, str]:
    """The status line's instruments and roles: text -> status."""
    rows = page.handle("shell.statusLine.entryRows").all()
    return {
        str(i.property("text")): str(i.property("status"))
        for i in rows
        if i.exists() and i.shown()
    }


def stopped_not_safe() -> run_fake.Scene:
    return run_fake._ended(  # noqa: SLF001
        "stopped",
        47,
        run_fake.line(39, "State: stopped"),
        elapsed=39.0,
        safe=False,
        not_safe=(run_fake.UNSAFE,),
        blockers=(Problem("not-safe", {"role": "gate", "channel": "smu1:a"}),),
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
    bar = page.visible("plotCard.runProgress")
    assert str(bar.property("leftText")) == "47 of 81 points"
    assert str(bar.property("middleText")) == "00:38 elapsed"
    assert str(bar.property("rightText")) == ""
    assert bar.property("barShown")


def test_while_a_run_goes_the_progress_line_keeps_its_estimate(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    bar = page.visible("plotCard.runProgress")
    assert str(bar.property("rightText")) == "about 00:26 left"
