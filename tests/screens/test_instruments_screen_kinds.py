"""The instruments screen M6.4 (step 7d): channels with their kinds, list roles, kept channels with Zero,
no kind named in QML, and the add sheet's focus while rows arrive late. Keys and mouse, on the fake instruments."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from nanoapp_core.live.views import SearchView
from nanoapp_core.search import Found

from tools.fakes import instruments as fake
from tests.bridges_support import until
from tests.harness.instruments import Make, open_add, ready, texts
from tests.harness.screen import accessible

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

QML = Path(__file__).resolve().parents[2] / "src" / "nanoapp" / "qml"


# one instrument, once, with its channels under it


def test_a_channel_row_reads_channel_and_its_name_in_italian(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, fake.lists_view())
    screen.handle("shell.nav.languageSwitch").activated.emit("it")
    until(lambda: screen.shown.bridges.language.language == "it", what="it")
    assert texts(screen.row_parts("nameLabel"))[0] == "Canale ref"


def test_an_instrument_shows_once_with_its_channels_and_their_kinds(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, fake.lists_view())
    assert len(screen.instrument_cards()) == 1
    assert texts(screen.row_parts("nameLabel")) == [
        "Channel ref",
        "Channel sine",
        "Channel aux1",
        "Channel aux2",
        "Channel aux3",
        "Channel aux4",
        "Channel in1",
        "Channel in2",
        "Channel in3",
        "Channel in4",
        "Channel in",
    ]
    kinds = texts(screen.row_parts("kindsLabel"))
    assert kinds[0] == "Lock-in · Frequency source"
    assert kinds[1] == "Sine output" and kinds[2] == "DC source"
    assert kinds[6] == "Voltmeter" and kinds[10] == "Multimeter"


# no kind named in QML


def test_no_qml_file_names_a_kind() -> None:
    named = re.compile(r"""["'](SourceMeter|Raw|DCSource|LockIn|Voltmeter)["']""")
    found = [
        f"{path.name}:{number}"
        for path in sorted(QML.rglob("*.qml"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if named.search(line)
    ]
    assert found == []


# the add sheet keeps its focus while rows arrive


def _found(address: str) -> Found:
    return Found(
        "sim", "sim-source-meter", "Simulated source meter", address, None, True
    )


def test_the_first_row_takes_the_focus_once_and_later_rows_do_not(
    instruments_screen: Make,
) -> None:
    searching = replace(fake.add_view(), search=SearchView(True, (), ()))
    screen = ready(instruments_screen, searching)
    open_add(screen)
    assert screen.focus_name() == "addressInput"
    screen.show(
        replace(searching, search=SearchView(True, (_found("SIM::5"),), ())),
        lambda: len(screen.shown_in("popups.addSheet.found")) == 1,
    )
    screen.wait(
        lambda: screen.focus_name() == "foundRow", "the first row has the focus"
    )
    screen.show(
        replace(
            searching, search=SearchView(True, (_found("SIM::1"), _found("SIM::5")), ())
        ),
        lambda: len(screen.shown_in("popups.addSheet.found")) == 2,
    )
    # SIM::1 sorts before the focused SIM::5: the focus stays with SIM::5
    assert screen.focus_name() == "foundRow"
    assert accessible(screen.shown.focus_item(), "Name") == "SIM::5"


# --- step 7e: the instruments redesigned: one instrument card with its channels, one card per list ------------------


def test_the_instrument_with_kinds_is_one_full_width_card_holding_its_rows(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, fake.lists_view())
    (card,) = screen.instrument_cards()
    assert card.property("fullWidth") is True
    rows = screen.rows()
    assert len(rows) == 11
    inside = card.rect_in(card)
    assert all(row.rect_in(card).y() > 0 for row in rows)
    assert all(row.rect_in(card).bottom() <= inside.bottom() for row in rows)
    # the channel names line up across rows
    for name in ("nameLabel",):
        xs = {round(h.rect_in(card).x()) for h in screen.row_parts(name)}
        assert len(xs) == 1, name
