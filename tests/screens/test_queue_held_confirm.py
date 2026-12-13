"""A queue held for its summary at the turn (M6.4 review fixes): the hold's `confirm` {code,
detail} is worded from its code, before the core's sentence, and a `confirm-changed` hold also
lists the lines that differ ("Was: ..." / "Now: ...", at most 6, then "and n more"). Fake queue
(`core_says`), Italian included."""

from __future__ import annotations

from typing import Any

import pytest
from nanoapp_sdk.problem import Problem

from tests.harness.experiments import Make
from tests.screens.test_experiment_page_queue import (
    core_says,
    form_page,
    text_of,
    visible_one,
)
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def held_for(code: str, facts: dict) -> Problem:
    problem = Problem(code, facts)
    return Problem(
        "held-refused", {"blockers": [], "problems": {"": problem.to_json()}}
    )


def lines_of(page: Any) -> list[str]:
    visible_one(page, "queueHeldText")  # draws the page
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
            "confirm-error",
            {"kind": "ValueError", "text": "bad value"},
            "Cannot start: The summary stopped with an error: bad value",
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
    assert text_of(page, "queueHeldText") == words
    assert lines_of(page) == []


def test_a_summary_that_changed_says_so_and_lists_what_differs(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    old = ("Drain 0.2 V", "81 points", "Outputs on")
    new = ("Drain 0.2 V", "161 points", "Outputs on", "A new line")
    core_says(page, held=held_for("confirm-changed", {"shown": old, "now": new}))
    assert (
        text_of(page, "queueHeldText")
        == "What it would run changed since it was queued"
    )
    # only the lines one list has and the other lacks, a pair at a time
    assert lines_of(page) == ["Was: 81 points", "Now: 161 points", "Now: A new line"]


def test_the_lines_that_differ_are_six_at_most_then_how_many_more(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    old = tuple(f"old {i}" for i in range(5))
    new = tuple(f"new {i}" for i in range(5))
    core_says(page, held=held_for("confirm-changed", {"shown": old, "now": new}))
    shown = lines_of(page)
    assert shown[:6] == [
        "Was: old 0",
        "Now: new 0",
        "Was: old 1",
        "Now: new 1",
        "Was: old 2",
        "Now: new 2",
    ]
    assert shown[6] == "and 4 more" and len(shown) == 7


def test_the_raw_lists_are_never_shown(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue")
    core_says(
        page,
        held=held_for(
            "confirm-changed", {"shown": ("only old",), "now": ("only new",)}
        ),
    )
    shown = text_of(page, "queueHeldText") + " ".join(lines_of(page))
    assert "[" not in shown and "('" not in shown and "{" not in shown


def test_a_hold_for_its_summary_with_a_blocker_still_says_the_blocker(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    blocker = Problem("no-limits", {"role": "gate"})
    changed = Problem("confirm-changed", {"shown": ["a"], "now": ["b"]})
    core_says(
        page,
        held=Problem(
            "held-refused",
            {"blockers": [blocker.to_json()], "problems": {"": changed.to_json()}},
        ),
    )
    assert text_of(page, "queueHeldText") == "Cannot start: gate has no limits"


def test_a_summary_that_changed_is_told_in_full_outside_the_window(
    experiments_screen: Make,
) -> None:
    from tests.screens.test_queue_telling import listen, settle

    page = form_page(experiments_screen, "queue")
    sent = listen(page)
    core_says(
        page, held=held_for("confirm-changed", {"shown": ("a", "b"), "now": ("a", "c")})
    )
    settle(page)
    assert sent == [
        (
            "Queue held",
            "Run 3 of 5 waits. What it would run changed since it was queued\nWas: b\nNow: c",
        )
    ]


def test_the_changed_summary_is_worded_in_italian_with_lines_translated_by_the_bridge(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    act(page.screen.shown.bridges.language, "setLanguage", code="it")
    old = ({"en": "81 points", "it": "81 punti"},)
    new = ({"en": "161 points", "it": "161 punti"},)
    core_says(page, held=held_for("confirm-changed", {"shown": old, "now": new}))
    assert (
        text_of(page, "queueHeldText")
        == "Quello che verrebbe eseguito è cambiato da quando è in coda"
    )
    assert lines_of(page) == ["Prima: 81 punti", "Ora: 161 punti"]
    act(page.screen.shown.bridges.language, "setLanguage", code="en")
    page.screen.shown.settle()
    assert lines_of(page) == ["Was: 81 points", "Now: 161 points"]
