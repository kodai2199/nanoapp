"""The Instruments instrument card says why in a short form that fits its lines (at the smallest window too, in
English and Italian), and the whole sentence is one step away: the tooltip and the instrument's menu."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest
from tools.fakes import instruments as instruments_fake
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt

from tests.harness.screen import TEXT_SLACK
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.screens.test_instruments_screen_instruments import menu_texts, open_menu
from tests.bridges.test_bridges_plugin_problem_texts import failed_build, language

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

LOCK = "The plugin’s lock file is out of date. Ask its author for a new one, or run “uv lock” in its folder, then prepare it again."
LOCK_IT = "Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo."
LONG = "the worker process exited with code 1 while reading the gate channel of the instrument"


@dataclass(frozen=True)
class Kind:
    """One reason a card can show: how the instrument is made, the whole status in each language and the
    short one (`None`: the core's own sentence, elided)."""

    name: str
    changes: dict[str, Any]
    full: tuple[str, str]
    short: tuple[str, str] | None
    elided: bool = False  # the core's sentence, with no code: the card cuts it, the tooltip has it whole


def _kinds() -> list[Kind]:
    def lost(why: Any) -> dict[str, Any]:
        return {"state": "not reachable", "reason": why, "in_use": False}

    return [
        Kind(
            "lock-outdated",
            lost(failed_build("lock-outdated")),
            (f"Not reachable: {LOCK}", f"Non raggiungibile: {LOCK_IT}"),
            (
                "Not reachable: Lock file out of date",
                "Non raggiungibile: File di blocco non aggiornato",
            ),
        ),
        Kind(
            "refusal-long",
            lost(Problem("error", {"detail": LONG})),
            (f"Not reachable: {LONG}", f"Non raggiungibile: {LONG}"),
            None,
            elided=True,
        ),
        Kind(
            "silent-refusal",
            {
                "state": "not responding",
                "reason": Problem("error", {"detail": LONG}),
                "in_use": False,
            },
            (f"Not responding: {LONG}", f"Non risponde: {LONG}"),
            None,
            elided=True,
        ),
        Kind(
            "changing",
            {
                "state": "not connected",
                "reason": Problem("plugin-changing", {"plugin": "meter"}),
                "in_use": False,
            },
            (
                "Not connected: meter is being changed in Settings; try again when it is done",
                "Non connesso: meter è in modifica nelle Impostazioni; riprovare quando ha finito",
            ),
            None,
        ),
    ]


KINDS = _kinds()


def instruments_of(kinds: list[Kind]) -> Any:
    named = [
        replace(
            instruments_fake.instrument(
                name=k.name, address="SIM::0", channels=(), **k.changes
            )
        )
        for k in kinds
    ]
    return replace(instruments_fake.add_view(), instruments=tuple(named))


def card_parts(screen: InstrumentsScreen, name: str) -> tuple[Any, Any, Any]:
    card = screen.instrument(name)
    return card, card.named_below("instrumentStatus"), card


def narrow(screen: InstrumentsScreen, small: bool) -> None:
    if small:
        window = screen.shown.window
        window.resize(960, 600)
        screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
        screen.shown.settle()


def check_each(screen: InstrumentsScreen, wanted: int, kinds: list[Kind]) -> None:
    for kind in kinds:
        card, status, _ = card_parts(screen, kind.name)
        text = card.property("statusText")
        # the state at the right of the first line, the reason in words on a line of its own
        state, _, why = kind.full[wanted].partition(": ")
        assert text == state, kind.name
        assert status.property("truncated") is False, (kind.name, text)
        reason = card.named_below("instrumentReason")
        assert reason.property("text") == why, kind.name
        assert kind.elided or reason.property("truncated") is False, kind.name
        assert reason.rect_in(card).bottom() <= card.item().height(), (kind.name, text)
        assert status.rect_in(card).bottom() <= card.item().height(), (kind.name, text)
        if card.property("actionText"):
            button = card.part("actionButton")
            # side by side on the first line, in either order
            assert (
                status.rect_in(card).right() <= button.rect_in(card).left() + TEXT_SLACK
                or button.rect_in(card).right()
                <= status.rect_in(card).left() + TEXT_SLACK
            ), (kind.name, text)
            assert button.rect_in(card).right() <= card.item().width() + TEXT_SLACK, (
                kind.name
            )


@pytest.mark.parametrize("small", [False, True], ids=["default", "960x600"])
@pytest.mark.parametrize("lang", ["en", "it"])
def test_every_reason_fits_the_card_and_keeps_clear_of_the_button(
    instruments_screen: Make, lang: str, small: bool
) -> None:
    screen = ready(instruments_screen, instruments_of(KINDS))
    if lang == "it":
        language(screen, "it")
    narrow(screen, small)
    check_each(screen, 0 if lang == "en" else 1, KINDS)
    language(screen, "it" if lang == "en" else "en")
    check_each(screen, 1 if lang == "en" else 0, KINDS)


def test_an_instrument_with_nothing_to_say_has_no_reason_in_its_menu(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.attention_view())
    menu = open_menu(screen, "smu1")
    assert len(menu_texts(menu)) == 5 and menu_texts(menu)[0] == "Disconnect"
    screen.key(Qt.Key.Key_Escape)
