"""A worker or instrument error on the Instruments card, in the app's language: the core gives a code and facts, the
card says it short, the tooltip and the menu say it whole; what the plugin itself said is quoted and marked as
its own words, never mixed into one of ours."""

from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.harness.instruments import Make, ready
from tests.bridges_support import until
from tests.screens.test_instruments_card_reason import (
    Kind,
    instruments_of,
    card_parts,
    check_each,
    narrow,
)
from tests.screens.test_instruments_screen_instruments import menu_texts, open_menu
from tests.bridges.test_bridges_plugin_problem_texts import language
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.harness.instruments",
    "tests.screens.test_instruments_card_reason",
)


def lost(why: Problem, state: str = "not reachable") -> dict:
    return {"state": state, "reason": why, "in_use": False}


KINDS = [
    Kind(
        "driver-said",
        lost(Problem("driver-said", {"detail": "nothing answers at SIM::0"})),
        (
            "Not reachable: The plugin says: “nothing answers at SIM::0”",
            "Non raggiungibile: Il plugin riporta: “nothing answers at SIM::0”",
        ),
        None,
        elided=True,  # the plugin's own sentence is the card's, cut where it must be
    ),
    # a traceback comes from Python as a list of lines, not a JS array: still joined with " / "
    Kind(
        "died-with-a-traceback",
        lost(
            Problem(
                "died-waiting",
                {
                    "name": "sim",
                    "method": "call",
                    "exit_code": 3,
                    "tail": [
                        "Traceback (most recent call last):",
                        '  File "x.py", line 3',
                        "RuntimeError: boom",
                    ],
                },
            )
        ),
        (
            'Not reachable: The plugin’s process (sim) ended while it was asked “call” (exit code 3). The process says: “Traceback (most recent call last): / File "x.py", line 3 / RuntimeError: boom”',
            'Non raggiungibile: Il processo del plugin (sim) è terminato mentre gli si chiedeva “call” (codice di uscita 3). Il processo riporta: “Traceback (most recent call last): / File "x.py", line 3 / RuntimeError: boom”',
        ),
        ("Not reachable: Process ended", "Non raggiungibile: Processo terminato"),
    ),
    Kind(
        "manifest-differs",
        lost(
            Problem(
                "manifest-differs",
                {"name": "sim", "fields": ["roles"], "folder": "/p/sim"},
            )
        ),
        (
            "Not reachable: The manifest of “sim” no longer matches its code (differs in: roles). Run “uv run python -m nanoapp_sdk sync” in /p/sim.",
            "Non raggiungibile: Il manifesto di “sim” non corrisponde più al suo codice (differisce in: roles). Va eseguito “uv run python -m nanoapp_sdk sync” in /p/sim.",
        ),
        (
            "Not reachable: Manifest out of date",
            "Non raggiungibile: Manifesto non aggiornato",
        ),
    ),
]


@pytest.mark.parametrize("small", [False, True], ids=["default", "960x600"])
@pytest.mark.parametrize("lang", ["en", "it"])
def test_each_error_fits_the_card_and_is_worded_again_on_a_switch(
    instruments_screen: Make, lang: str, small: bool
) -> None:
    screen = ready(instruments_screen, instruments_of(KINDS))
    if lang == "it":
        language(screen, "it")
    narrow(screen, small)
    check_each(screen, 0 if lang == "en" else 1, KINDS)
    language(screen, "it" if lang == "en" else "en")
    check_each(screen, 1 if lang == "en" else 0, KINDS)


def test_a_long_tooltip_does_not_hold_back_the_next_card_s(
    instruments_screen: Make,
) -> None:
    """A crash's traceback makes a tall tooltip: moving on to the next card still opens its own."""
    trace = "\n".join(f'  File "/a/b/c{i}.py", line {i}, in main' for i in range(12))
    crash = Kind(
        "crash",
        lost(Problem("process-ended", {"exit_code": 1, "last": trace})),
        ("", ""),
        None,
    )
    same = [
        k for k in KINDS if k.name != "died-with-a-traceback"
    ]  # as many cards as fit the window
    kinds = [crash, *same, *[replace(k, name=f"{k.name}-2") for k in same]]
    screen = ready(instruments_screen, instruments_of(kinds))
    shown_tip = None
    for kind in kinds:
        _, status, _ = card_parts(screen, kind.name)
        tip = status.object_below("instrumentStatusTip")
        if shown_tip is not None:
            # the cards are one under the other: the tall tooltip of the one above hangs over this one
            # until it has faded, as it does for a person's hand
            QTest.mouseMove(screen.shown.window, QPoint(0, 0))
            screen.shown.wait_until(
                lambda: shown_tip.property("visible") is False, "the tooltip gone"
            )
        shown_tip = tip
        screen.shown.scroll_into_view(status.item())
        screen.shown.hover(status)
        screen.shown.wait_until(
            lambda tip=tip: tip.property("visible") is True,
            f"the tooltip of {kind.name}",
        )


def _core_codes() -> list[str]:
    """Every code the core gives a worker or instrument reason (read from its source)."""
    core = Path(__file__).parents[2] / "packages/nanoapp-core/src/nanoapp_core"
    found = {
        "call-timeout",
        "call-quiet",
    }  # worded in `worker.request`, not by a `Problem(...)`
    for name in ("worker.py", "instruments.py"):
        for node in ast.walk(ast.parse((core / name).read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", getattr(node.func, "attr", ""))
                == "Problem"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                found.add(node.args[0].value)
    return sorted(found)


@pytest.mark.parametrize("lang", ["en", "it"])
def test_every_reason_has_a_whole_text_in_the_tooltip_and_the_menu(
    instruments_screen: Make, lang: str
) -> None:
    codes = _core_codes()
    assert len(codes) >= 18
    kinds = [
        Kind(f"c{i}", lost(Problem(code)), ("", ""), None)
        for i, code in enumerate(codes)
    ]
    screen = ready(instruments_screen, instruments_of(kinds))
    if lang == "it":
        language(screen, "it")
    for code, kind in zip(codes, kinds, strict=True):
        card = screen.instrument(kind.name)
        full = str(card.property("statusFull"))
        why = full.split(": ", 1)[-1]
        assert why.strip() and why != full, (
            f"{code}: no reason in the card's whole text"
        )
        assert f"english {code}" not in full, (
            f"{code}: not worded, the core's sentence shows"
        )
        tip = card.named_below("instrumentStatus").object_below("instrumentStatusTip")
        assert str(tip.property("text")).split("\n")[0] == full, code
        menu = open_menu(screen, kind.name)
        assert full in menu_texts(menu), code
        screen.key(Qt.Key.Key_Escape)
        until(lambda: not menu.property("opened"), what="the menu closed")
