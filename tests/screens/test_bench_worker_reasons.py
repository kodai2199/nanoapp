"""A worker or instrument error on the Bench card, in the app's language: the core gives a code and facts, the
card says it short, the tooltip and the menu say it whole; what the plugin itself said is quoted and marked as
its own words, never mixed into one of ours."""

from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import Path

import pytest
from nanoapp_core.plugins import Coded
from PySide6.QtCore import Qt

from tests.bench_screen_support import Make, ready
from tests.bridges_support import until
from tests.screens.test_bench_card_reason import (
    Kind,
    bench_of,
    card_parts,
    check_each,
    narrow,
)
from tests.screens.test_bench_screen_instruments import menu_texts, open_menu
from tests.bridges.test_bridges_plugin_problem_texts import language

pytest_plugins = ("tests.bench_screen_support", "tests.screens.test_bench_card_reason")


def lost(why: Coded, state: str = "not reachable") -> dict:
    return {"state": state, "reason": why, "in_use": False}


KINDS = [
    Kind(
        "driver-said",
        lost(
            Coded(
                "nothing answers at SIM::0",
                "driver-said",
                detail="nothing answers at SIM::0",
            )
        ),
        (
            "Not reachable: The plugin says: “nothing answers at SIM::0”",
            "Non raggiungibile: Il plugin riporta: “nothing answers at SIM::0”",
        ),
        None,
        elided=True,  # the plugin's own sentence is the card's, cut where it must be
    ),
    Kind(
        "connect-timeout",
        lost(Coded("no answer within 5 s", "connect-timeout", seconds=5)),
        (
            "Not reachable: Nothing answered within 5 s.",
            "Non raggiungibile: Nessuna risposta entro 5 s.",
        ),
        (
            "Not reachable: No answer in time",
            "Non raggiungibile: Nessuna risposta in tempo",
        ),
    ),
    Kind(
        "process-ended",
        lost(
            Coded("ended", "process-ended", exit_code=1, last="boom"),
            "not responding",
        ),
        (
            "Not responding: The plugin’s process ended (exit code 1). Its last line: “boom”",
            "Non risponde: Il processo del plugin è terminato (codice di uscita 1). Ultima riga: “boom”",
        ),
        ("Not responding: Process ended", "Non risponde: Processo terminato"),
    ),
    # a traceback comes from Python as a list of lines, not a JS array: still joined with " / "
    Kind(
        "died-with-a-traceback",
        lost(
            Coded(
                "ended",
                "died-waiting",
                method="call",
                exit_code=3,
                tail=[
                    "Traceback (most recent call last):",
                    '  File "x.py", line 3',
                    "RuntimeError: boom",
                ],
            )
        ),
        (
            'Not reachable: The plugin’s process ended while it was asked “call” (exit code 3). The process says: “Traceback (most recent call last): / File "x.py", line 3 / RuntimeError: boom”',
            'Non raggiungibile: Il processo del plugin è terminato mentre gli si chiedeva “call” (codice di uscita 3). Il processo riporta: “Traceback (most recent call last): / File "x.py", line 3 / RuntimeError: boom”',
        ),
        ("Not reachable: Process ended", "Non raggiungibile: Processo terminato"),
    ),
    Kind(
        "manifest-differs",
        lost(
            Coded(
                "differs",
                "manifest-differs",
                name="sim",
                fields=["roles"],
                folder="/p/sim",
            )
        ),
        (
            "Not reachable: The manifest of “sim” no longer matches its code (differs in: roles). Run “python -m nanoapp_sdk sync” in /p/sim.",
            "Non raggiungibile: Il manifesto di “sim” non corrisponde più al suo codice (differisce in: roles). Va eseguito “python -m nanoapp_sdk sync” in /p/sim.",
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
    bench_screen: Make, lang: str, small: bool
) -> None:
    screen = ready(bench_screen, bench_of(KINDS))
    if lang == "it":
        language(screen, "it")
    narrow(screen, small)
    check_each(screen, 0 if lang == "en" else 1, KINDS)
    language(screen, "it" if lang == "en" else "en")
    check_each(screen, 1 if lang == "en" else 0, KINDS)


@pytest.mark.parametrize("lang", ["en", "it"])
def test_the_whole_sentence_is_in_the_tooltip_and_the_menu(
    bench_screen: Make, lang: str
) -> None:
    wanted = 0 if lang == "en" else 1
    screen = ready(bench_screen, bench_of(KINDS))
    if lang == "it":
        language(screen, "it")
    for kind in KINDS:
        card, status, _ = card_parts(screen, kind.name)
        tip = status.object_below("instrumentStatusTip")
        assert str(tip.property("text")).split("\n")[0] == kind.full[wanted], kind.name
        menu = open_menu(screen, kind.name)
        assert kind.full[wanted] in menu_texts(menu), kind.name
        screen.key(Qt.Key.Key_Escape)
        until(lambda: not menu.property("opened"), what="the menu closed")


@pytest.mark.parametrize("lang", ["en", "it"])
def test_each_card_tooltip_opens_on_hover_with_its_whole_text(
    bench_screen: Make, lang: str
) -> None:
    wanted = 0 if lang == "en" else 1
    screen = ready(bench_screen, bench_of(KINDS))
    if lang == "it":
        language(screen, "it")
    for kind in KINDS:
        _, status, _ = card_parts(screen, kind.name)
        tip = status.object_below("instrumentStatusTip")
        assert tip.property("text"), kind.name
        screen.shown.scroll_into_view(
            status.item()
        )  # the lower cards are below the window
        screen.shown.hover(status)
        screen.shown.wait_until(
            lambda tip=tip: tip.property("visible") is True,
            f"the tooltip of {kind.name}",
        )
        assert str(tip.property("text")).split("\n")[0] == kind.full[wanted]


def test_a_long_tooltip_does_not_hold_back_the_next_card_s(
    bench_screen: Make,
) -> None:
    """A crash's traceback makes a tall tooltip: moving on to the next card still opens its own."""
    trace = "\n".join(f'  File "/a/b/c{i}.py", line {i}, in main' for i in range(12))
    crash = Kind(
        "crash",
        lost(Coded("ended", "process-ended", exit_code=1, last=trace)),
        ("", ""),
        None,
    )
    same = [
        k for k in KINDS if k.name != "died-with-a-traceback"
    ]  # as many cards as fit the window
    kinds = [crash, *same, *[replace(k, name=f"{k.name}-2") for k in same]]
    screen = ready(bench_screen, bench_of(kinds))
    for kind in kinds:
        _, status, _ = card_parts(screen, kind.name)
        tip = status.object_below("instrumentStatusTip")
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
    }  # worded in `worker.request`, not by `Coded(...)`
    for name in ("worker.py", "instruments.py"):
        for node in ast.walk(ast.parse((core / name).read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", getattr(node.func, "attr", "")) == "Coded"
                and len(node.args) > 1
                and isinstance(node.args[1], ast.Constant)
            ):
                found.add(node.args[1].value)
    return sorted(found)


@pytest.mark.parametrize("lang", ["en", "it"])
def test_every_reason_has_a_whole_text_in_the_tooltip_and_the_menu(
    bench_screen: Make, lang: str
) -> None:
    codes = _core_codes()
    assert len(codes) >= 18
    kinds = [
        Kind(f"c{i}", lost(Coded(f"english {code}", code)), ("", ""), None)
        for i, code in enumerate(codes)
    ]
    screen = ready(bench_screen, bench_of(kinds))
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
