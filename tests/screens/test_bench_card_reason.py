"""The Bench instrument card says why in a short form that fits its lines (at the smallest window too, in
English and Italian), and the whole sentence is one step away: the tooltip and the instrument's menu."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest
from tools.fakes import bench as bench_fake
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt

from tests.harness.screen import TEXT_SLACK
from tests.harness.bench import BenchScreen, Make, ready
from tests.bridges_support import until
from tests.screens.test_bench_screen_instruments import menu_texts, open_menu
from tests.bridges.test_bridges_plugin_problem_texts import failed_build, language

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")

LOCK = (
    "The plugin’s lock file is out of date. Ask its author for a new one, or run “uv lock” in its folder, then prepare it again."
)
LOCK_IT = "Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo."
NO_LOCK = "The plugin has no lock file. Ask its author for one, or run “uv lock” in its folder, then prepare it again."
NO_LOCK_IT = "Il plugin non ha un file di blocco. Chiederlo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo."
UV = "uv is not installed, and NanoApp needs it to prepare a plugin."
UV_IT = "uv non è installato, e NanoApp ne ha bisogno per preparare un plugin."
SHORT = "no answer within 5 s"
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

    ghost = Problem("no-plugin", {"plugin": "ghost-plugin", "found": ["a", "b"]})
    late = Problem("plugin-unusable", {"plugin": "late-broken"})
    other = Problem(
        "wrong-system",
        {"plugin": "wrong-os", "system": "linux", "systems": ["windows"]},
    )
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
            "lock-missing",
            lost(failed_build("lock-missing")),
            (f"Not reachable: {NO_LOCK}", f"Non raggiungibile: {NO_LOCK_IT}"),
            (
                "Not reachable: No lock file",
                "Non raggiungibile: Manca il file di blocco",
            ),
        ),
        Kind(
            "build-failed",
            lost(failed_build("build-failed", "error: no luck\nsecond line")),
            (
                "Not reachable: The plugin’s environment could not be built. uv says: “error: no luck / second line”",
                "Non raggiungibile: Non si è potuto costruire l’ambiente del plugin. uv riporta: “error: no luck / second line”",
            ),
            (
                "Not reachable: Environment not built",
                "Non raggiungibile: Ambiente non costruito",
            ),
        ),
        Kind(
            "timeout",
            lost(failed_build("build-failed", "downloading", 30.0)),
            (
                "Not reachable: Building the plugin’s environment took too long and was stopped. uv says: “downloading”",
                "Non raggiungibile: La costruzione dell’ambiente del plugin è durata troppo ed è stata interrotta. uv riporta: “downloading”",
            ),
            (
                "Not reachable: Build took too long",
                "Non raggiungibile: Costruzione troppo lunga",
            ),
        ),
        Kind(
            "uv-missing",
            lost(failed_build("uv-missing")),
            (f"Not reachable: {UV}", f"Non raggiungibile: {UV_IT}"),
            (
                "Not reachable: uv is not installed",
                "Non raggiungibile: uv non è installato",
            ),
        ),
        Kind(
            "no-plugin-reason",
            lost(ghost),
            (
                "Not reachable: There is no plugin named “ghost-plugin”. Plugins found: a and b.",
                "Non raggiungibile: Non esiste nessun plugin chiamato “ghost-plugin”. Plugin trovati: a e b.",
            ),
            (
                "Not reachable: Plugin “ghost-plugin” is missing",
                "Non raggiungibile: Plugin “ghost-plugin” assente",
            ),
        ),
        Kind(
            "no-plugin",
            {"problem": ghost, "state": "not connected", "in_use": False},
            (
                "There is no plugin named “ghost-plugin”. Plugins found: a and b.",
                "Non esiste nessun plugin chiamato “ghost-plugin”. Plugin trovati: a e b.",
            ),
            ("Plugin “ghost-plugin” is missing", "Plugin “ghost-plugin” assente"),
        ),
        Kind(
            "plugin-unusable",
            {"problem": late, "state": "not connected", "in_use": False},
            (
                "The plugin “late-broken” cannot be used; Settings, Plugins says why.",
                "Il plugin “late-broken” non si può usare: Impostazioni, Plugin ne spiega il motivo.",
            ),
            ("Plugin not usable", "Plugin non utilizzabile"),
        ),
        Kind(
            "wrong-system",
            {"problem": other, "state": "not connected", "in_use": False},
            (
                "wrong-os is not made for Linux; it is made for Windows.",
                "wrong-os non è fatto per Linux, ma per Windows.",
            ),
            ("Not made for Linux", "Non fatto per Linux"),
        ),
        Kind(
            "refusal",
            lost(Problem("error", {"detail": SHORT})),
            (f"Not reachable: {SHORT}", f"Non raggiungibile: {SHORT}"),
            None,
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
    ]


KINDS = _kinds()


def bench_of(kinds: list[Kind]) -> Any:
    named = [
        replace(
            bench_fake.instrument(
                name=k.name, address="SIM::0", channels=(), **k.changes
            )
        )
        for k in kinds
    ]
    return replace(bench_fake.add_view(), instruments=tuple(named))


def card_parts(screen: BenchScreen, name: str) -> tuple[Any, Any, Any]:
    card = screen.instrument(name)
    return card, card.named_below("instrumentStatus"), card


def narrow(screen: BenchScreen, small: bool) -> None:
    if small:
        window = screen.shown.window
        window.resize(960, 600)
        screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
        screen.shown.settle()


def check_each(screen: BenchScreen, wanted: int, kinds: list[Kind]) -> None:
    for kind in kinds:
        card, status, _ = card_parts(screen, kind.name)
        text = card.property("statusText")
        assert text == (kind.short or kind.full)[wanted], kind.name
        assert kind.elided or status.property("truncated") is False, (kind.name, text)
        assert status.rect_in(card).bottom() <= card.item().height(), (kind.name, text)
        if card.property("actionText"):
            button = card.part("actionButton")
            assert (
                status.rect_in(card).right() <= button.rect_in(card).left() + TEXT_SLACK
            ), (kind.name, text)
            assert button.rect_in(card).right() <= card.item().width() + TEXT_SLACK, (
                kind.name
            )


@pytest.mark.parametrize("small", [False, True], ids=["default", "960x600"])
@pytest.mark.parametrize("lang", ["en", "it"])
def test_every_reason_fits_the_card_and_keeps_clear_of_the_button(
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
def test_the_whole_sentence_is_in_the_tooltip_and_in_the_instruments_menu(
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
        assert kind.full[wanted] in str(card.property("statusFull")), kind.name
    for kind in KINDS[:3] + KINDS[5:6] + KINDS[7:8]:
        menu = open_menu(screen, kind.name)
        assert kind.full[wanted] in menu_texts(menu), kind.name
        screen.key(Qt.Key.Key_Escape)
        until(lambda: not menu.property("opened"), what="the menu closed")


def test_an_instrument_with_nothing_to_say_has_no_reason_in_its_menu(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    menu = open_menu(screen, "smu1")
    assert len(menu_texts(menu)) == 5 and menu_texts(menu)[0] == "Disconnect"
    screen.key(Qt.Key.Key_Escape)
