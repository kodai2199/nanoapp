"""The instruments screen's limits on a fake live instruments: a refusal in words under its field, a limit sent on Enter and on leaving the field, Esc."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt

from nanoapp_core.errors import Refused
from tests.harness.instruments import Make, ready
from tests.bridges_support import until
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


# --- limits: refusal in words, in place -------------------------------------------

LIMIT_WORDS = [
    ("invalid", {"reason": "not-a-number"}, "A number, please."),
    ("invalid", {"reason": "negative"}, "Not below zero."),
    ("invalid", {"reason": "zero-step"}, "Above zero."),
    ("invalid", {"reason": "not-finite"}, "A finite number."),
    ("below-output", {"value": 2.0}, "Below what the channel is at now (2)."),
    ("output-not-zero", {"role": "gate", "value": 2.0}, "Bring outputs to zero first."),
    ("busy", {"name": "gate"}, "Wait for the channel to arrive."),
    ("beyond-limit", {"value": 25.0}, "Beyond the safety limit (25)."),
]


@pytest.mark.parametrize(("code", "facts", "words"), LIMIT_WORDS)
def test_a_refused_limit_shows_its_words_under_its_field_and_nothing_else_changes(
    instruments_screen: Make, code: str, facts: dict[str, Any], words: str
) -> None:
    screen = ready(instruments_screen)
    screen.live.refuse["set_channel_limit"] = Refused(Problem(code, facts))
    fields = screen.limits("smu1:a")
    screen.type_into(fields[1], "abc")
    screen.key(Qt.Key.Key_Return)
    until(lambda: fields[1].property("errorText") == words, what="the words")
    assert fields[1].property("text") == "abc"
    others = [f for i, f in enumerate(fields) if i != 1]
    assert all(f.property("errorText") == "" for f in others)
    assert fields[0].property("text") == "25"
    # nothing else on the screen changed: no message, the other channel's fields clean
    assert not screen.shown_at("banners.messageBanner")
    assert all(f.property("errorText") == "" for f in screen.limits("smu1:b"))
    assert screen.shown.warnings == []


def test_a_limit_is_sent_on_enter_and_on_leaving_the_field(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    fields = screen.limits("smu1:a")
    screen.type_into(fields[0], "30")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            ("set_channel_limit", "smu1", "a", "max_voltage", "30") in screen.live.calls
        ),
        what="Enter",
    )
    screen.type_into(fields[2], "0.5")
    screen.shown.tab()
    until(
        lambda: (
            ("set_channel_limit", "smu1", "a", "max_step", "0.5") in screen.live.calls
        ),
        what="leaving the field",
    )


def test_esc_in_a_field_with_unsaved_text_restores_it_and_a_second_esc_leaves(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    fields = screen.limits("smu1:a")
    screen.type_into(fields[0], "99")
    assert fields[0].property("text") == "99"
    screen.key(Qt.Key.Key_Escape)
    assert fields[0].property("text") == "25"
    assert screen.shown.bridges.shell.project != ""
    assert screen.live.called("set_channel_limit") == []
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: screen.shown.bridges.shell.project == "" or screen.instruments.closing,
        what="Esc leaves the project",
    )
