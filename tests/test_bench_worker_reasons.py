"""A worker or instrument error on the Bench card, in the app's language: the core gives a code and facts, the
card says it short, the tooltip and the menu say it whole; what the plugin itself said is quoted and marked as
its own words, never mixed into one of ours."""

from __future__ import annotations

import pytest
from nanoapp_core.plugins import Coded
from PySide6.QtCore import Qt

from tests.bench_screen_support import Make, ready
from tests.bridges_support import until
from tests.test_bench_card_reason import Kind, bench_of, card_parts, check_each, narrow
from tests.test_bench_screen_instruments import menu_texts, open_menu
from tests.test_core_texts_review import language

pytest_plugins = ("tests.bench_screen_support", "tests.test_bench_card_reason")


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
