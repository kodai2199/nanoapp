"""A queue held for its summary at the turn (M6.4 review fixes): the hold's `confirm` {code,
detail} is worded from its code, before the core's sentence, and a `confirm-changed` hold also
lists the lines that differ, place by place ("Was: ..." / "Now: ..."), all of them: "Continue"
accepts only what can be read. Fake queue (`core_says`), Italian included."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QPointF, Qt
from nanoapp_sdk.problem import Problem

from tests.harness.experiments import Make
from tools.fakes import run as run_fake
from tests.screens.test_experiment_page_queue import (
    core_says,
    form_page,
    open_run,
    text_of,
    visible_one,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def held_for(code: str, facts: dict) -> Problem:
    problem = Problem(code, facts)
    return Problem(
        "held-refused", {"blockers": [], "problems": {"": problem.to_json()}}
    )


def lines_of(page: Any) -> list[str]:
    visible_one(page, "queueCard.heldText")  # opens the list
    return [str(i.property("text")) for i in page.screen.items("queueHeldLine")]


@pytest.mark.parametrize(
    ("code", "facts", "words"),
    [
        (
            "confirm-failed",
            {"detail": "it broke"},
            "Cannot start: The summary could not be made: it broke",
        ),
        (
            "confirm-problem",
            {"lines": ["too hot"]},
            "Cannot start: The summary was refused: too hot",
        ),
    ],
)
def test_a_hold_for_its_summary_is_worded_from_its_code_not_the_sentence(
    experiments_screen: Make, code: str, facts: dict, words: str
) -> None:
    page = form_page(experiments_screen, "queue")
    core_says(page, held=held_for(code, facts))
    assert text_of(page, "queueCard.heldText") == words
    assert lines_of(page) == []


def test_a_summary_that_changed_says_so_and_lists_what_differs(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    old = ("Drain 0.2 V", "81 points", "Outputs on")
    new = ("Drain 0.2 V", "161 points", "Outputs on", "A new line")
    core_says(page, held=held_for("confirm-changed", {"shown": old, "now": new}))
    assert (
        text_of(page, "queueCard.heldText")
        == "What it would run changed since it was queued"
    )
    # only the lines one list has and the other lacks, a pair at a time
    assert lines_of(page) == ["Was: 81 points", "Now: 161 points", "Now: A new line"]


@pytest.mark.parametrize(
    ("old", "new", "shown"),
    [
        (
            ("Up", "Down"),
            ("Down", "Up"),
            ["Was: Up", "Now: Down", "Was: Down", "Now: Up"],
        ),
        (
            ("40 V", "1 V"),
            ("40 V", "40 V", "1 V"),
            ["Was: 1 V", "Now: 40 V", "Now: 1 V"],
        ),
    ],
    ids=["reordered", "repeated"],
)
def test_every_change_is_listed(
    experiments_screen: Make, old: tuple, new: tuple, shown: list
) -> None:
    page = form_page(experiments_screen, "queue")
    core_says(page, held=held_for("confirm-changed", {"shown": old, "now": new}))
    # a unit is kept with its number
    assert [line.replace("\xa0", " ") for line in lines_of(page)] == shown


def test_a_long_change_is_read_by_keyboard_in_the_smallest_window(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue", size=(1024, 768))
    old = tuple(f"ch{i}: 1 V" for i in range(30))
    new = tuple(f"ch{i}: 2 V" for i in range(30))
    core_says(
        page,
        entries=run_fake.entries(*(0.1 * i for i in range(1, 11))),
        held=held_for("confirm-changed", {"shown": old, "now": new}),
    )
    assert len(lines_of(page)) == 60
    page.screen.shown.settle()
    queue = page.screen.find("queueList")
    scroller = page.screen.find("queueHeldScroller")
    shown = page.screen.shown
    window = shown.window
    queue.item().setProperty("focus", True)
    for _ in range(20):
        if window.activeFocusItem() == scroller.item():
            break
        shown.tab()
    assert window.activeFocusItem() == scroller.item(), "Tab does not reach the changes"
    assert page.screen.items("scrollerFocus")[0].isVisible()

    def pos() -> float:
        return scroller.property("contentY")

    end = scroller.property("contentHeight") - scroller.height()
    steps = []
    for key, move in (
        (Qt.Key.Key_Down, "down"),
        (Qt.Key.Key_PageDown, "page"),
        (Qt.Key.Key_Up, "up"),
        (Qt.Key.Key_PageUp, "page up"),
        (Qt.Key.Key_End, "end"),
        (Qt.Key.Key_Home, "home"),
        (Qt.Key.Key_End, "end"),
    ):
        shown.key(key)
        steps.append(pos())
    down, page_down, up, page_up, at_end, home, last = steps
    assert 0 < down < page_down <= down + scroller.height()  # no line is skipped
    assert up < page_down and page_up < up
    assert (at_end, home, last) == (end, 0, end)
    shown.settle()

    def box(item: Any) -> tuple[float, float]:
        return tuple(item.mapToScene(QPointF(0, y)).y() for y in (0, item.height()))

    top, bottom = box(scroller)
    last_top, last_bottom = box(page.screen.items("queueHeldLine")[-1])
    assert top <= last_top and last_bottom <= bottom + 0.5
    popup = queue.item()
    height = popup.property("y") + popup.property("height")  # the list's own bottom
    assert height <= page.screen.shown.window.height()
    for name in ("continueButton", "addAnotherRunButton"):
        part = (
            queue.part("card.continueButton").item()
            if name == "continueButton"
            else page.screen.items("addAnotherRunButton")[0]
        )
        above, below = box(part)
        assert bottom <= above and below <= height, (name, above, below, height)
    shown.tab()  # Tab goes on: it is no trap
    assert window.activeFocusItem() == queue.part("card.continueButton").item()
