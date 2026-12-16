"""The Add instrument sheet lists only what is found; what each driver found is in the Search
details dialog, and the drivers that could not search are counted in one line (M9.1 P17)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtQuick import QQuickItem

from tools.fakes import instruments as instruments_fake
from nanoapp_core.search import Found, Searched
from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.harness.instruments import InstrumentsScreen, Make, open_add, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

SIM = Found(
    "sim",
    "sim-source-meter",
    "Simulated source meter",
    "SIM::1",
    "Source meter 1",
    True,
)


def view_with(found: tuple[Found, ...], *searched: Searched) -> Any:
    base = instruments_fake.add_view()
    return replace(base, search=replace(base.search, found=found, searched=searched))


def sheet_texts(screen: InstrumentsScreen, name: str) -> list[str]:
    return [str(h.property("text")) for h in screen.shown_at(f"popups.addSheet.{name}")]


def open_details(screen: InstrumentsScreen) -> None:
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    screen.shown.click(screen.visible("popups.addSheet.searchDetails"))
    screen.wait(
        lambda: screen.handle("popups.addSheet.details").property("opened"),
        "the dialog opening",
    )


def rows(screen: InstrumentsScreen) -> list[tuple[str, str]]:
    return [
        (
            str(h.part("nameLabel").property("text")),
            str(h.part("outcome").property("text")),
        )
        for h in screen.shown_in("popups.addSheet.details.rows")
    ]


MIXED = (
    Searched("sim-source-meter", "Simulated source meter", "found", None),
    Searched("keithley", "Keithley 2612", "nothing", None),
    Searched("visa-raw", "VISA instrument", "cannot-search", None),
    Searched("ghost", "ghost", "unsupported-system", None),
    Searched(
        "flaky", "Flaky meter", "failed", Problem("error", {"detail": "no answer"})
    ),
)


def test_the_sheet_has_no_line_for_a_driver_that_found_nothing(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    assert screen.items("searchedLine") == []
    assert sheet_texts(screen, "noneFound") == []
    assert [h.property("text") for h in screen.shown_in("popups.addSheet.found")] != []


def test_a_search_that_finds_nothing_says_so_once(instruments_screen: Make) -> None:
    screen = ready(
        instruments_screen,
        view_with((), MIXED[1], MIXED[2]),
    )
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    assert sheet_texts(screen, "noneFound") == ["No instruments found"]
    assert screen.items("searchedLine") == []
    assert sheet_texts(screen, "failedLine") == []


def test_while_searching_there_is_no_none_found_line(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, view_with((), MIXED[1]))
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    screen.show(
        replace(
            screen.live.current,
            search=replace(screen.live.current.search, searching=True),
        )
    )
    screen.wait(
        lambda: screen.handle("popups.addSheet.searchingLine").shown(), "searching"
    )
    assert sheet_texts(screen, "noneFound") == []
    assert not screen.handle("popups.addSheet.searchDetails").property("enabled")


def test_the_dialog_lists_every_driver_with_what_it_found(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_details(screen)
    shown = rows(screen)
    assert [name for name, _ in shown] == [
        "Flaky meter",
        "ghost",
        "Keithley 2612",
        "Simulated source meter",
        "VISA instrument",
    ]
    outcomes = dict(shown)
    assert outcomes["Simulated source meter"] == "SIM::1 · Source meter 1"
    assert outcomes["Keithley 2612"] == "Nothing found"
    assert outcomes["VISA instrument"] == (
        "Not searched\nGPIB and USB instruments cannot be searched: type the address"
    )
    assert outcomes["ghost"] == "Not searched"
    assert outcomes["Flaky meter"] == "Could not search: no answer"
    failed = [
        h.property("failed") for h in screen.shown_in("popups.addSheet.details.rows")
    ]
    assert failed == [True, False, False, False, False]


def test_the_dialog_and_the_sheet_are_in_italian_too(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_details(screen)
    screen.shown.bridges.language.setLanguage("it")
    until(lambda: screen.shown.bridges.language.language == "it", what="it")
    screen.shown.settle()
    dialog = screen.handle("popups.addSheet.details")
    assert dialog.property("title") == "Cosa ha trovato ogni driver"
    outcomes = dict(rows(screen))
    assert outcomes["Keithley 2612"] == "Nessun risultato"
    assert outcomes["Flaky meter"] == "Ricerca non riuscita: no answer"
    assert sheet_texts(screen, "failedLine") == ["1\u00a0driver non ha potuto cercare"]


def test_drivers_that_could_not_search_are_counted_in_one_line(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    assert sheet_texts(screen, "failedLine") == ["1 driver could not search"]
    two = MIXED + (
        Searched("odd", "Odd meter", "timeout", Problem("error", {"detail": "slow"})),
    )
    screen.show(view_with((SIM,), *two))
    screen.wait(
        lambda: sheet_texts(screen, "failedLine") == ["2 drivers could not search"],
        "the count",
    )


def test_not_searched_and_nothing_found_are_not_failures(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, view_with((), *MIXED[1:4]))
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    assert sheet_texts(screen, "failedLine") == []


def test_escape_closes_the_dialog_and_gives_focus_back_to_the_button(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_details(screen)
    screen.key(Qt.Key.Key_Escape)
    dialog = screen.handle("popups.addSheet.details")
    screen.wait(lambda: not dialog.property("opened"), "the dialog closing")
    assert screen.handle("popups.addSheet").property("opened")
    screen.wait(
        lambda: screen.handle("popups.addSheet.searchDetails").property("activeFocus"),
        "focus on the button",
    )


def test_the_close_button_closes_the_dialog(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_details(screen)
    screen.shown.click(screen.visible("popups.addSheet.details.closeButton"))
    dialog = screen.handle("popups.addSheet.details")
    screen.wait(lambda: not dialog.property("opened"), "the dialog closing")


def test_tab_goes_from_search_again_to_search_details_then_the_address(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, view_with((SIM,), *MIXED))
    open_add(screen)
    until(lambda: not screen.instruments.searching, what="the search done")
    screen.focus_on(screen.visible("popups.addSheet.searchAgain"))
    screen.key(Qt.Key.Key_Tab)
    details = screen.handle("popups.addSheet.searchDetails")
    screen.wait(lambda: details.property("activeFocus"), "focus on the details button")
    screen.key(Qt.Key.Key_Tab)
    address = screen.field(screen.visible("popups.addSheet.driverChoice"))
    screen.wait(lambda: address.property("activeFocus"), "focus on the model box")


def test_tens_of_drivers_scroll_inside_a_dialog_that_fits_the_window(
    instruments_screen: Make,
) -> None:
    many = tuple(
        Searched(f"driver-{n}", f"Driver {n}", "nothing", None) for n in range(40)
    )
    screen = ready(instruments_screen, view_with((SIM,), *many))
    open_details(screen)

    def scrolled() -> float:
        dialog = screen.handle("popups.addSheet.details").item()
        return float(dialog.findChild(QQuickItem, "dialogBody").property("contentY"))

    dialog = screen.handle("popups.addSheet.details")
    body = dialog.item().findChild(QQuickItem, "dialogBody")
    assert float(body.property("contentHeight")) > float(body.property("height")) > 0
    assert float(dialog.property("height")) <= screen.shown.window.height()  # type: ignore[union-attr]
    assert len(screen.shown_in("popups.addSheet.details.rows")) == 40
    screen.key(Qt.Key.Key_PageDown)
    screen.wait(lambda: scrolled() > 0, "Page Down scrolling")
    screen.key(Qt.Key.Key_PageUp)
    screen.wait(lambda: scrolled() == 0, "Page Up scrolling back")
