"""Adding, renaming, re-addressing and removing instruments from the bench screen (M5 step 7, test 7)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from nanoapp_core.errors import Refused
from tests.harness.bench import BenchScreen, Make, open_add, ready
from tests.harness.screen import accessible
from tests.bridges_support import until
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def calls(screen: BenchScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == name]


def adds_instruments(screen: BenchScreen) -> None:
    """Make the fake core take an added instrument into its view."""
    live = screen.live
    add = live.connections.add_instrument

    def adding(name: str, driver: str, address: str) -> None:
        add(name, driver, address)
        live.current = replace(
            live.current,
            instruments=live.current.instruments
            + (bench_fake.instrument(name=name, address=address, channels=()),),
        )

    live.connections.add_instrument = adding


# --- the sheet --------------------------------------------------------------------------------------


def test_the_sheet_searches_when_it_opens_and_lists_what_is_found(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    assert calls(screen, "search") != []
    rows = screen.shown_in("popups.addSheet.found")
    assert [accessible(r, "Name") for r in rows] == ["SIM::1", "SIM::2"]
    assert [r.property("enabled") for r in rows] == [False, True]
    assert "already here" in accessible(rows[0], "Description")
    lines = [x.property("text") for x in screen.shown_in("popups.addSheet.searched")]
    assert lines == ["GPIB and USB instruments cannot be searched: type the address"]
    assert not screen.handle("popups.addSheet.searchingLine").shown()


def test_the_sheet_shows_a_busy_line_while_searching(bench_screen: Make) -> None:
    searching = replace(bench_fake.add_view().search, searching=True)
    screen = ready(bench_screen, replace(bench_fake.add_view(), search=searching))
    open_add(screen)
    assert screen.handle("popups.addSheet.searchingLine").shown()
    assert screen.handle("popups.addSheet.searchAgain").property("enabled") is False


def test_search_again_searches_again(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    before = len(calls(screen, "search"))
    screen.shown.click(screen.visible("popups.addSheet.searchAgain"))
    until(lambda: len(calls(screen, "search")) == before + 1, what="a second search")


def test_choosing_a_found_row_fills_the_fields_and_selects_the_row(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    row = screen.shown_in("popups.addSheet.found")[1]
    assert screen.shown.selection_ring(row) is None
    screen.shown.click(row)
    assert screen.handle("popups.addSheet.addressField").property("text") == "SIM::2"
    assert (
        screen.handle("popups.addSheet.driverChoice").property("currentValue")
        == "sim-source-meter"
    )
    suggested = screen.bench.suggestName("sim-source-meter")
    assert (
        screen.handle("popups.addSheet.instrumentName").property("text")
        == suggested
        != ""
    )
    assert screen.shown.selection_ring(row) is not None


def test_editing_the_address_or_the_driver_by_hand_clears_the_selection(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    row = screen.shown_in("popups.addSheet.found")[1]
    screen.shown.click(row)
    assert screen.shown.selection_ring(row) is not None
    screen.type_into(screen.visible("popups.addSheet.addressField"), "x", replace=False)
    assert screen.handle("popups.addSheet.addressField").property("text") == "SIM::2x"
    assert screen.shown.selection_ring(row) is None
    screen.shown.click(row)
    assert screen.shown.selection_ring(row) is not None
    # a different driver chosen by hand: the row no longer describes what Add would send
    box = screen.field(screen.visible("popups.addSheet.driverChoice"))
    screen.focus_on(box)
    screen.key(
        Qt.Key.Key_Down
    )  # the next driver cannot be chosen? (visa-raw has no problem)
    if screen.handle("popups.addSheet").property("driver") != "sim-source-meter":
        assert screen.shown.selection_ring(row) is None


def test_a_name_edited_by_hand_is_not_overwritten_by_the_suggestion(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "mine")
    screen.shown.click(screen.shown_in("popups.addSheet.found")[1])
    assert screen.handle("popups.addSheet.instrumentName").property("text") == "mine"


def test_add_sends_the_three_fields_closes_the_sheet_and_focuses_the_new_card(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    adds_instruments(screen)
    open_add(screen)
    screen.shown.click(screen.shown_in("popups.addSheet.found")[1])
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "smu7")
    screen.key(Qt.Key.Key_Return)
    until(lambda: calls(screen, "add_instrument") != [], what="the add call")
    assert calls(screen, "add_instrument")[0][1:] == (
        "smu7",
        "sim-source-meter",
        "SIM::2",
    )
    sheet = screen.handle("popups.addSheet")
    until(lambda: not sheet.property("opened"), what="the sheet closing")
    until(
        lambda: screen.shown.focus_name() == "instrumentGrid", what="the grid focused"
    )
    assert [c.property("name") for c in screen.instrument_cards()] == [
        "smu1",
        "smu7",
    ]
    assert screen.handle("instruments.grid").property("currentIndex") == 1
    until(lambda: calls(screen, "cancel_search") != [], what="the search cancelled")


REFUSALS = [
    ("empty-name", {}, "instrumentName", "Type a name first."),
    ("bad-name", {"name": "a b"}, "instrumentName", "A name can use letters, digits, - and _ (40 at most)."),
    ("exists", {"name": "x", "what": "instrument"}, "instrumentName",
     "There is already an instrument called “x”. Choose another name."),
    ("empty-address", {}, "addressField", "Type an address first."),
]  # fmt: skip


def test_each_refusal_shows_under_the_field_it_concerns_and_the_sheet_stays(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "x")
    for code, facts, field, words in REFUSALS:
        screen.live.refuse["add_instrument"] = Refused(Problem(code, facts))
        screen.type_into(screen.visible("popups.addSheet.instrumentName"), "x")
        screen.key(Qt.Key.Key_Return)
        sheet = screen.handle("popups.addSheet")
        assert sheet.property("opened") is True, code
        assert (
            screen.handle(f"popups.addSheet.{field}").property("errorText") == words
        ), code
        other = "addressField" if field == "instrumentName" else "instrumentName"
        assert screen.handle(f"popups.addSheet.{other}").property("errorText") == "", (
            code
        )
        # typing in the field takes its refusal away
        screen.type_into(screen.visible(f"popups.addSheet.{field}"), "y", replace=False)
        assert screen.handle(f"popups.addSheet.{field}").property("errorText") == "", (
            code
        )
        assert not screen.handle("banners.messageBanner").shown()
    assert screen.shown.warnings == []


def test_an_unknown_driver_is_refused_under_the_driver_box(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    screen.live.refuse["add_instrument"] = Refused(
        Problem("unknown-driver", {"driver": "x"})
    )
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "x")
    screen.key(Qt.Key.Key_Return)
    sheet = screen.handle("popups.addSheet")
    assert sheet.property("opened") is True
    assert sheet.property("driverError") == "Choose a model first."


def test_closing_the_sheet_cancels_the_search_and_esc_closes_it(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    screen.key(Qt.Key.Key_Escape)
    sheet = screen.handle("popups.addSheet")
    until(lambda: not sheet.property("opened"), what="closing")
    until(lambda: calls(screen, "cancel_search") != [], what="the search cancelled")
    until(lambda: screen.shown.focus_item() is not None, what="a focus")


def test_the_dashed_card_the_main_action_and_the_finder_open_the_sheet(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.empty_view())
    sheet = screen.handle("popups.addSheet")
    screen.shown.click(screen.handle("instruments.tile"))
    screen.open_at("popups.addSheet")
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not sheet.property("visible"), what="closing")
    screen.shown.click(screen.handle("header.mainButton"))
    screen.open_at("popups.addSheet")
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not sheet.property("visible"), what="closing")
    screen.ctrl(Qt.Key.Key_F)
    screen.open_at("shell.finder")
    screen.shown.type("Add instrument")
    screen.key(Qt.Key.Key_Return)
    screen.open_at("popups.addSheet")


# --- the instrument's menu and what it does ---------------------------------------------------------


def open_menu(screen: BenchScreen, name: str) -> Any:
    grid = screen.handle("instruments.grid")
    names = [c.property("name") for c in screen.instrument_cards()]
    grid.setProperty("currentIndex", names.index(name))
    screen.focus_on(grid)
    screen.key(Qt.Key.Key_Menu)
    return screen.open_at("popups.dialogs.menu")


def pick(screen: BenchScreen, steps: int) -> None:
    for _ in range(steps):
        screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Return)


def menu_texts(menu: Any) -> list[str]:
    return [
        i.get("text")
        for i in menu.property("items").toVariant()
        if not i.get("separator")
    ]


def test_the_menu_of_a_connected_instrument_has_disconnect_and_of_another_connect(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    menu = open_menu(screen, "smu1")
    assert menu_texts(menu) == [
        "Disconnect",
        "Rename…",
        "Change address…",
        "Remove from this PC",
        "No data is deleted: runs and files stay where they are.",
    ]
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not menu.property("opened"), what="the menu closing")
    menu = open_menu(screen, "smu2")
    assert menu_texts(menu)[0] == "Connect"


def test_the_menu_opens_by_the_menu_key_shift_f10_and_a_right_click(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    grid = screen.handle("instruments.grid")
    screen.focus_on(grid)
    menu = screen.handle("popups.dialogs.menu")
    for key, modifier in (
        (Qt.Key.Key_Menu, None),
        (Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier),
    ):
        screen.key(key, modifier)
        screen.open_at("popups.dialogs.menu")
        screen.key(Qt.Key.Key_Escape)
        until(lambda: not menu.property("opened"), what="the menu closing")
        screen.focus_on(grid)
    button = screen.instrument("smu1").named_below("moreButton")
    screen.shown.click(button)
    screen.open_at("popups.dialogs.menu")


def test_disconnect_lives_in_the_menu_and_a_stray_enter_never_disconnects(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.focus_on(screen.handle("instruments.grid"))
    screen.key(Qt.Key.Key_Return)  # on a connected instrument: its menu
    menu = screen.open_at("popups.dialogs.menu")
    assert calls(screen, "disconnect") == [] and calls(screen, "connect") == []
    screen.key(Qt.Key.Key_Return)  # the first entry
    until(lambda: calls(screen, "disconnect") != [], what="Disconnect")
    assert calls(screen, "disconnect")[0][1:] == ("smu1",)
    assert menu is not None


def test_enter_on_an_instrument_that_is_not_connected_connects_it(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    grid = screen.handle("instruments.grid")
    grid.setProperty("currentIndex", 1)
    screen.focus_on(grid)
    screen.key(Qt.Key.Key_Return)
    until(lambda: calls(screen, "connect") != [], what="Connect")
    assert calls(screen, "connect")[0][1:] == ("smu2",)


def test_try_again_on_a_card_connects_again(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    card = screen.instrument("smu2")
    button = card.with_text("Try again")
    screen.shown.click(button)
    until(lambda: calls(screen, "connect") != [], what="Connect")


def test_the_main_action_connects_every_instrument(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    screen.shown.click(screen.handle("header.mainButton"))
    until(lambda: calls(screen, "connect") != [], what="Connect all")
    assert calls(screen, "connect")[0][1:] == (None,)


# --- rename, change address ----------------------------------------------------------------------------


def test_rename_asks_in_a_small_dialog_and_refuses_in_place(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    open_menu(screen, "smu1")
    pick(screen, 1)
    dialog = screen.open_at("popups.dialogs.rename")
    assert dialog.property("title") == "Rename smu1"
    assert dialog.property("value") == "smu1"
    screen.live.refuse["rename_instrument"] = Refused(
        Problem("exists", {"name": "smu9", "what": "instrument"})
    )
    screen.type_into(dialog.part("field"), "smu9", replace=True)
    screen.key(Qt.Key.Key_Return)
    until(lambda: calls(screen, "rename_instrument") != [], what="Rename")
    assert calls(screen, "rename_instrument")[0][1:] == ("smu1", "smu9")
    assert dialog.property("opened") is True
    assert (
        dialog.property("error")
        == "There is already an instrument called “smu9”. Choose another name."
    )
    assert not screen.handle("banners.messageBanner").shown()
    del screen.live.refuse["rename_instrument"]
    screen.type_into(dialog.part("field"), "smu8", replace=True)
    screen.key(Qt.Key.Key_Return)
    until(lambda: not dialog.property("opened"), what="the dialog closing")
    assert calls(screen, "rename_instrument")[-1][1:] == ("smu1", "smu8")


def test_change_address_asks_in_a_small_dialog_and_refuses_in_place(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    open_menu(screen, "smu1")
    pick(screen, 2)
    dialog = screen.open_at("popups.dialogs.address")
    assert dialog.property("title") == "Change the address of smu1"
    assert dialog.property("value") == "SIM::1"
    screen.live.refuse["set_address"] = Refused(Problem("empty-address"))
    screen.type_into(dialog.part("field"), "", replace=True)
    screen.key(Qt.Key.Key_Return)
    until(lambda: calls(screen, "set_address") != [], what="Change address")
    assert dialog.property("opened") is True
    assert dialog.property("error") == "Type an address first."
    del screen.live.refuse["set_address"]
    screen.type_into(dialog.part("field"), "SIM::3", replace=True)
    screen.key(Qt.Key.Key_Return)
    until(lambda: not dialog.property("opened"), what="the dialog closing")
    assert calls(screen, "set_address")[-1][1:] == ("smu1", "SIM::3")


def test_esc_closes_a_small_dialog_and_the_focus_comes_back_to_the_card(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    open_menu(screen, "smu1")
    pick(screen, 1)
    dialog = screen.open_at("popups.dialogs.rename")
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not dialog.property("opened"), what="the dialog closing")
    until(
        lambda: screen.shown.focus_name() == "instrumentGrid", what="focus on the grid"
    )
    assert calls(screen, "rename_instrument") == []


# --- remove -------------------------------------------------------------------------------------------


def test_del_asks_first_with_cancel_focused_and_names_the_instrument(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.focus_on(screen.handle("instruments.grid"))
    screen.key(Qt.Key.Key_Delete)
    dialog = screen.open_at("popups.dialogs.remove")
    assert dialog.property("title") == "Remove smu1 from this PC?"
    assert "No data is deleted" in dialog.property("message")
    assert "again" in dialog.property("message")
    assert screen.shown.focus_item().property("text") == "Cancel"
    screen.key(Qt.Key.Key_Return)  # Cancel
    until(lambda: not dialog.property("opened"), what="the dialog closing")
    assert calls(screen, "remove_instrument") == []
    until(
        lambda: screen.shown.focus_name() == "instrumentGrid", what="focus on the grid"
    )


def test_confirming_removes_the_instrument_and_the_focus_stays_usable(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    live = screen.live
    remove = live.connections.remove_instrument

    def removing(name: str) -> None:
        remove(name)
        live.current = replace(live.current, instruments=(), roles=(), ready=False,
                               next="add-instrument")  # fmt: skip

    live.connections.remove_instrument = removing
    screen.focus_on(screen.handle("instruments.grid"))
    screen.key(Qt.Key.Key_Delete)
    dialog = screen.open_at("popups.dialogs.remove")
    screen.shown.click(screen.visible("popups.dialogs.remove.confirmButton"))
    until(lambda: calls(screen, "remove_instrument") != [], what="Remove")
    assert calls(screen, "remove_instrument")[0][1:] == ("smu1",)
    until(lambda: not dialog.property("opened"), what="the dialog closing")
    until(lambda: screen.instrument_cards() == [], what="no card")
    item = screen.shown.focus_item()
    assert item is not None and item.isVisible() and item.isEnabled()


def test_remove_from_the_menu_asks_too(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    open_menu(screen, "smu1")
    pick(screen, 3)
    dialog = screen.open_at("popups.dialogs.remove")
    assert dialog.property("title") == "Remove smu1 from this PC?"
    assert calls(screen, "remove_instrument") == []


def test_a_refused_removal_is_a_message_not_a_crash(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["remove_instrument"] = Refused(
        Problem("not-found", {"name": "smu1"})
    )
    screen.focus_on(screen.handle("instruments.grid"))
    screen.key(Qt.Key.Key_Delete)
    screen.open_at("popups.dialogs.remove")
    screen.shown.click(screen.visible("popups.dialogs.remove.confirmButton"))
    until(lambda: screen.handle("banners.messageBanner").shown(), what="the message")
    assert (
        screen.handle("banners.messageBanner").property("text")
        == "“smu1” is not there any more."
    )
    assert screen.shown.warnings == []
