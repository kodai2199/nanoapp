"""The title line's chips (M8.2 part E, R2): `AppContentHeader` has a place for chips after the state tag, and
the runs-queue chip is the first of them while a queue exists. Nothing clipped or overlapping at 1024 x 768,
1280 x 800 and 2560 x 1440."""

from __future__ import annotations

from typing import Any

import pytest

from tests.harness.experiments import Make
from tests.harness.items import items_named
from tests.harness.page import PageScreen, open_run
from tests.screens.test_screens import box

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZES = [(1024, 768), (1280, 800), (2560, 1440)]

HEAD = """
AppContentHeader {
    objectName: "head"
    width: 900
    title: "Transfer curve"
    beside: AppTag { objectName: "state"; text: "Running" }
    chips: [AppTag { objectName: "extra"; text: "Done" }]
}
"""


def test_the_header_has_a_place_for_chips_after_the_state_tag(show_window: Any) -> None:
    shown = show_window(HEAD, width=900, height=200)
    shown.settle()
    shown.window.grabWindow()
    root = shown.window.contentItem()
    state = box(items_named(root, "state")[0])
    extra = box(items_named(root, "extra")[0])
    assert extra[0] >= state[0] + state[2]
    assert abs(extra[1] - state[1]) <= 2


def test_with_no_queue_the_header_shows_no_queue_chip(show_window: Any) -> None:
    shown = show_window(HEAD, width=900, height=200)
    shown.settle()
    assert items_named(shown.window.contentItem(), "queueChip") == []


def chip_of(page: PageScreen) -> Any:
    found = page.screen.items("queueChip")
    assert len(found) == 1
    return found[0].item()


@pytest.mark.parametrize("size", SIZES)
def test_the_queue_chip_sits_in_the_title_line_clear_of_the_buttons(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "queue", size=size)
    for _ in range(3):
        page.screen.shown.window.grabWindow()
        page.screen.shown.settle()
    chip = box(chip_of(page))
    window = page.screen.shown.window
    assert chip[0] + chip[2] <= window.width()
    assert chip[2] >= 100
    buttons = [
        found
        for name in ("pauseButton", "stopButton")
        for found in page.screen.items(name)
    ]
    assert buttons, "the run's buttons are in the title line"
    for found in buttons:
        other = box(found.item())
        apart = (
            chip[0] + chip[2] <= other[0]
            or other[0] + other[2] <= chip[0]
            or chip[1] + chip[3] <= other[1]
            or other[1] + other[3] <= chip[1]
        )
        assert apart, (chip, other)
