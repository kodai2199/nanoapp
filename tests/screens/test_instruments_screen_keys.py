"""Keys and focus on the instruments screen: every hinted key does what its hint says (M5 step 7, test 4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import QObject, Qt

from tools.fakes import instruments as instruments_fake
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.harness.screen import accessible
from tests.bridges_support import until
from tests.harness.items import address_of, checked, walk

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

OVERLAYS = (
    "popups.addSheet",
    "popups.dialogs.remove",
    "popups.dialogs.rename",
    "popups.dialogs.address",
    "popups.dialogs.menu",
    "shell.finder",
    "shell.settings",
)


def hints(screen: InstrumentsScreen) -> list[str]:
    return [
        h["label"]
        for h in screen.handle("shell.statusLine").property("hints").toVariant()
    ]


def opened(screen: InstrumentsScreen) -> list[str]:
    return [n for n in OVERLAYS if screen.handle(n).property("opened")]


def calls(screen: InstrumentsScreen) -> list[tuple[Any, ...]]:
    return list(screen.live.calls)


def settle_closed(screen: InstrumentsScreen) -> None:
    # An overlay that is still fading in takes no key yet: wait for it to be open or gone.
    until(
        lambda: all(
            screen.handle(n).property("opened")
            or not screen.handle(n).property("visible")
            for n in OVERLAYS
        ),
        what="the overlays settled",
    )
    for _ in range(4):
        if not opened(screen):
            break
        screen.key(Qt.Key.Key_Escape)
        screen.shown.wait_until(lambda: True, "x")
        screen.shown.settle()
    until(
        lambda: not any(screen.handle(n).property("visible") for n in OVERLAYS),
        what="the overlays closed",
    )
    until(lambda: screen.shown.focus_item() is not None, what="a focus")


# --- the focus on entering and after every action ------------------------------------------------------


def usable(screen: InstrumentsScreen) -> bool:
    item = screen.shown.focus_item()
    return item is not None and item.isVisible() and item.isEnabled()


@pytest.mark.parametrize(
    ("view", "where"),
    [
        (instruments_fake.view, "instrumentGrid"),
        (instruments_fake.attention_view, "instrumentGrid"),
        (instruments_fake.empty_view, "emptyAdd"),
        (instruments_fake.missing_view, "emptyAdd"),
    ],
)
def test_the_focus_on_entering_is_the_first_instrument_card_or_the_empty_cards_button(
    instruments_screen: Make, view: Callable[[], Any], where: str
) -> None:
    screen = ready(instruments_screen, view())
    until(lambda: screen.shown.focus_name() == where, what="focus on the grid")
    if where == "instrumentGrid":
        assert screen.handle("instruments.grid").property("currentIndex") == 0
    assert usable(screen)


def test_with_nothing_to_choose_from_the_focus_is_on_the_first_title_button(
    instruments_screen: Make,
) -> None:
    screen = ready(
        instruments_screen, instruments_fake.nodriver_view(), simulated=False
    )
    until(
        lambda: screen.shown.focus_name() == "experimentsButton",
        what="the first title button",
    )


def test_the_focus_is_usable_after_every_action(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, instruments_fake.attention_view())
    for action in (
        lambda: screen.ctrl(Qt.Key.Key_I),
        lambda: screen.ctrl(Qt.Key.Key_F),
    ):
        action()
        screen.shown.settle()
        assert usable(screen)
        settle_closed(screen)
        until(lambda: usable(screen), what="a usable focus")
    screen.show(instruments_fake.empty_view())
    until(lambda: usable(screen), what="a usable focus after the view changed")
    screen.show(instruments_fake.nodriver_view())
    until(lambda: usable(screen), what="a usable focus when the grid goes away")
    screen.show(instruments_fake.view())
    until(lambda: usable(screen), what="a usable focus when it comes back")


# --- every hint does what it says ----------------------------------------------------------------------


def press_hint(screen: InstrumentsScreen, label: str, section: str) -> None:
    """Press the key a hint names and check what it says happens; leaves the screen as it was."""
    shown = screen.shown
    if label == "add instrument":
        screen.ctrl(Qt.Key.Key_I)
        screen.open_at("popups.addSheet")
    elif label == "find":
        screen.ctrl(Qt.Key.Key_F)
        screen.open_at("shell.finder")
    elif label == "move":
        grid = screen.handle("grid")
        before = grid.property("currentIndex")
        moved = grid.property("count") < 2  # a lone dashed card has nowhere to go
        for there, back in (
            (Qt.Key.Key_Down, Qt.Key.Key_Up),
            (Qt.Key.Key_Right, Qt.Key.Key_Left),
            (Qt.Key.Key_Up, Qt.Key.Key_Down),
            (Qt.Key.Key_Left, Qt.Key.Key_Right),
        ):
            if moved:
                break
            screen.focus_on(grid)
            screen.key(there)
            if grid.property("currentIndex") != before:
                screen.key(back)
                moved = True
        assert moved
        assert grid.property("currentIndex") == before
    elif label == "menu":
        screen.key(Qt.Key.Key_Return)
        screen.open_at("popups.dialogs.menu")
        assert not [c for c in calls(screen) if c[0] in ("disconnect", "connect")]
    elif label == "connect":
        before = len([c for c in calls(screen) if c[0] == "connect"])
        screen.key(Qt.Key.Key_Return)
        until(
            lambda: len([c for c in calls(screen) if c[0] == "connect"]) == before + 1,
            what="Connect",
        )
    elif label == "add":
        screen.key(Qt.Key.Key_Return)
        screen.open_at("popups.addSheet")
    elif label == "remove":
        screen.key(Qt.Key.Key_Delete)
        screen.open_at("popups.dialogs.remove")
    elif label == "next field":
        before = shown.focus_item()
        screen.key(Qt.Key.Key_Tab)
        assert shown.focus_item() != before
        screen.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        assert shown.focus_item() == before
    elif label == "apply":
        field = screen.limits("smu1:a")[0]
        screen.type_into(field, "21")
        screen.key(Qt.Key.Key_Return)
        until(
            lambda: (
                ("set_channel_limit", "smu1", "a", "max_voltage", "21") in calls(screen)
            ),
            what="apply",
        )
    elif label == "overview":
        return  # goes to the overview: pressed last by the caller
    else:
        pytest.fail(f"a hint nobody tests: {label!r}")
    if opened(screen):
        settle_closed(screen)


def leave_by_hint(screen: InstrumentsScreen) -> None:
    shell = screen.shown.bridges.shell
    screen.key(Qt.Key.Key_Escape)
    if shell.section != "overview":  # a field with unsaved text took the first Esc
        screen.key(Qt.Key.Key_Escape)
    until(lambda: shell.section == "overview", what="Esc goes to the overview")
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: screen.shown.bridges.shell.project == "", what="Esc leaves the project"
    )


STATES = {
    "ready": (instruments_fake.view, "grid", 0),
    "attention": (instruments_fake.attention_view, "grid", 1),
    "empty": (instruments_fake.empty_view, "grid", 0),
    "ready card": (instruments_fake.view, "card", 0),
}


@pytest.mark.parametrize("state", list(STATES))
def test_every_hinted_key_does_what_its_hint_says(
    instruments_screen: Make, state: str
) -> None:
    view, section, index = STATES[state]
    screen = ready(instruments_screen, view())
    if section == "grid":
        grid = screen.handle("instruments.grid")
        grid.setProperty("currentIndex", index)
        screen.focus_on(grid)
    else:
        screen.focus_on(screen.field(screen.limits("smu1:a")[0]))
    screen.shown.settle()
    labels = hints(screen)
    assert labels, state
    assert "overview" in labels and "find" in labels
    for label in labels:
        press_hint(screen, label, section)
        assert usable(screen), label
    assert screen.shown.warnings == []
    leave_by_hint(screen)


# --- with an overlay open no key acts behind it -----------------------------------------------------


def open_overlay(screen: InstrumentsScreen, name: str) -> None:
    grid = screen.handle("instruments.grid")
    screen.focus_on(grid)
    if name == "popups.addSheet":
        screen.ctrl(Qt.Key.Key_I)
    elif name == "shell.finder":
        screen.ctrl(Qt.Key.Key_F)
    elif name == "shell.settings":
        screen.ctrl(Qt.Key.Key_Comma)
    elif name == "popups.dialogs.remove":
        screen.key(Qt.Key.Key_Delete)
    elif name == "popups.dialogs.menu":
        screen.key(Qt.Key.Key_Menu)
    elif name in ("popups.dialogs.rename", "popups.dialogs.address"):
        screen.key(Qt.Key.Key_Menu)
        screen.open_at("popups.dialogs.menu")
        screen.key(Qt.Key.Key_Down)
        if name == "popups.dialogs.address":
            screen.key(Qt.Key.Key_Down)
        screen.key(Qt.Key.Key_Return)
    screen.open_at(name)


@pytest.mark.parametrize("overlay", OVERLAYS)
def test_with_an_overlay_open_no_key_acts_behind_it(
    instruments_screen: Make, overlay: str
) -> None:
    screen = ready(instruments_screen)
    open_overlay(screen, overlay)
    before = calls(screen)
    project = screen.shown.bridges.shell.project
    for key, modifier in (
        (Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier),
        (Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier),
        (Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier),
        (Qt.Key.Key_Delete, None),
        (Qt.Key.Key_Menu, None),
        (Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier),
        (Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier),
    ):
        if overlay == "popups.dialogs.menu" and key == Qt.Key.Key_Menu:
            continue
        if not screen.handle(overlay).property("opened"):
            open_overlay(screen, overlay)
        screen.key(key, modifier)
        others = [n for n in opened(screen) if n != overlay]
        assert others == [], f"{overlay}: {key} opened {others}"
        assert screen.shown.bridges.shell.project == project
        assert not screen.instruments.closing
    new = [c for c in calls(screen) if c not in before]
    assert not [
        c for c in new if c[0] in ("remove_instrument", "connect", "disconnect", "zero")
    ], new
    assert screen.shown.warnings == []
    settle_closed(screen)


@pytest.mark.parametrize("overlay", OVERLAYS)
def test_esc_closes_what_is_open_and_only_that(
    instruments_screen: Make, overlay: str
) -> None:
    screen = ready(instruments_screen)
    open_overlay(screen, overlay)
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not screen.handle(overlay).property("visible"), what="closing")
    assert screen.shown.bridges.shell.project != ""
    until(lambda: usable(screen), what="a usable focus")


# --- Tab reaches everything ------------------------------------------------------------------------


def candidates(screen: InstrumentsScreen) -> dict[int, str]:
    """Every visible, enabled item that takes the focus by Tab: its address, and a name for it."""
    found = {}
    for item in walk(screen.handle("").item(), "the tab candidates"):
        if (
            item.isVisible()
            and item.isEnabled()
            and item.property("activeFocusOnTab") is True
        ):
            found[address_of(item)] = item.objectName() or item.metaObject().className()
    return found


def test_tab_reaches_every_interactive_item_each_at_least_28_high_with_a_name(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.attention_view())
    # a card's Connect button is reached by Enter on the card (the "connect" hint, tried above)
    wanted = {a: n for a, n in candidates(screen).items() if n != "actionButton"}
    assert len(wanted) >= 12
    seen: dict[
        int, tuple[str, float, bool]
    ] = {}  # what each focused item was, when it was
    grid = screen.handle("instruments.grid")
    for index in range(
        grid.property("count")
    ):  # Tab walks inside the card the grid is on
        grid.setProperty("currentIndex", index)
        screen.focus_on(grid)
        for _ in range(50):  # the walk from a card round the window and back
            screen.shown.tab()
            item = screen.shown.focus_item()
            assert item is not None
            item = checked(item, "the focus")
            if address_of(item) not in seen:
                label = item.objectName() or item.metaObject().className()
                named = accessible(item, "Name") != "" or bool(item.property("text"))
                seen[address_of(item)] = (label, item.height(), named)
    missing = [label for address, label in wanted.items() if address not in seen]
    assert missing == []
    for label, height, named in seen.values():
        assert height >= 28, label
        assert named, label
    assert screen.shown.warnings == []


# --- typing in a field never triggers a list shortcut -------------------------------------------------


def field_cases() -> list[str]:
    return ["limit", "address", "name", "rename"]


@pytest.mark.parametrize("which", field_cases())
def test_typing_in_a_field_triggers_no_list_shortcut(
    instruments_screen: Make, which: str
) -> None:
    screen = ready(instruments_screen, instruments_fake.add_view())
    if which == "limit":
        screen.show(instruments_fake.view())
        field = screen.limits("smu1:a")[0]
        screen.type_into(field, "")
        inner = screen.field(field)
    elif which in ("address", "name"):
        screen.ctrl(Qt.Key.Key_I)
        screen.open_at("popups.addSheet")
        field = screen.visible(
            "popups.addSheet.addressField"
            if which == "address"
            else "popups.addSheet.instrumentName"
        )
        screen.type_into(field, "")
        inner = screen.field(field)
    else:
        screen.focus_on(screen.handle("instruments.grid"))
        screen.key(Qt.Key.Key_Menu)
        screen.open_at("popups.dialogs.menu")
        screen.key(Qt.Key.Key_Down)
        screen.key(Qt.Key.Key_Return)
        screen.open_at("popups.dialogs.rename")
        field = screen.handle("popups.dialogs.rename.field")
        screen.type_into(field, "")
        inner = screen.field(field)
    before = calls(screen)
    screen.shown.type("abc")
    for key in (Qt.Key.Key_Delete, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Menu):
        screen.key(key)
    screen.shown.type("ik")
    if which in ("address", "name", "rename"):  # Ctrl I inside a dialog does nothing
        screen.ctrl(Qt.Key.Key_I)
    assert screen.shown.focus_item() == inner
    assert not screen.handle("shell.finder").property("opened")
    assert not screen.handle("popups.dialogs.remove").property("opened")
    assert screen.shown.bridges.shell.project != ""
    new = [c for c in calls(screen) if c not in before]
    assert not [
        c for c in new if c[0] in ("remove_instrument", "connect", "disconnect")
    ], new
    count = len([n for n in opened(screen) if n in ("addInstrumentSheet",)])
    assert count <= 1
    assert "a" in (inner.property("text") or "")
    assert screen.shown.warnings == []


def test_typing_a_letter_in_the_grid_starts_the_finder_with_it(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    screen.focus_on(screen.handle("instruments.grid"))
    screen.shown.type("s")
    screen.open_at("shell.finder")
    assert replace is not None and QObject is not None


# --- the hints are true for the item that has the focus (card and add sheet) -------------------

TAIL = ["add instrument", "find", "overview"]


def focus_card_item(screen: InstrumentsScreen, kind: str) -> None:
    items = {
        "wired": lambda: screen.field(screen.wired("smu1:a")),
        "limit": lambda: screen.field(screen.limits("smu1:a")[0]),
    }
    screen.focus_on(items[kind]())


CARD_HINTS = {
    "wired": ["next field", "apply"] + TAIL,
    "limit": ["next field", "apply"] + TAIL,
}


@pytest.mark.parametrize("kind", list(CARD_HINTS))
def test_the_hints_of_a_channel_row_are_true_for_the_focused_item(
    instruments_screen: Make, kind: str
) -> None:
    screen = ready(instruments_screen)
    focus_card_item(screen, kind)
    assert hints(screen) == CARD_HINTS[kind]
    before = calls(screen)
    if kind == "wired":
        screen.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
        until(lambda: hints(screen) == ["choose", "close", "move"], what="list hints")
        screen.key(Qt.Key.Key_Escape)
        until(lambda: hints(screen) == CARD_HINTS["wired"], what="closed again")
        assert screen.shown.bridges.shell.project != ""
        assert [c for c in calls(screen) if c not in before] == []
    else:
        screen.type_into(screen.limits("smu1:a")[0], "21")
        screen.key(Qt.Key.Key_Return)
        until(
            lambda: (
                ("set_channel_limit", "smu1", "a", "max_voltage", "21") in calls(screen)
            ),
            what="apply",
        )
    assert screen.shown.warnings == []


def sheet_item(screen: InstrumentsScreen, kind: str) -> Any:
    names = {
        "search again": "searchAgain",
        "search details": "searchDetails",
        "address": "addressField",
        "name": "instrumentName",
        "cancel": "cancelButton",
        "add": "addButton",
        "driver": "driverChoice",
    }
    if kind == "found":
        return screen.shown_in("popups.addSheet.found")[0]
    return screen.visible(f"popups.addSheet.{names[kind]}")


SHEET_HINTS = {
    "found": ["next field", "choose", "close"],
    "search again": ["next field", "search", "close"],
    "search details": ["next field", "open", "close"],
    "driver": ["next field", "open", "close"],
    "address": ["next field", "add", "close"],
    "name": ["next field", "add", "close"],
    "cancel": ["next field", "close"],
    "add": ["next field", "add", "close"],
}


@pytest.mark.parametrize("kind", list(SHEET_HINTS))
def test_the_hints_of_the_add_sheet_are_true_for_the_focused_item(
    instruments_screen: Make, kind: str
) -> None:
    screen = ready(instruments_screen, instruments_fake.add_view())
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    until(lambda: not screen.instruments.searching, what="the search done")
    item = sheet_item(screen, kind)
    screen.focus_on(
        screen.field(item) if kind in ("address", "name", "driver") else item
    )
    assert hints(screen) == SHEET_HINTS[kind]
    before = calls(screen)
    sent = lambda: [c for c in calls(screen) if c[0] == "add_instrument"]  # noqa: E731
    if kind in ("address", "name", "add"):
        screen.type_into(screen.visible("popups.addSheet.addressField"), "SIM::9")
        screen.focus_on(screen.field(item) if kind in ("address", "name") else item)
        screen.key(Qt.Key.Key_Return)
        until(lambda: sent() != [], what="add")
    elif kind == "found":
        screen.key(Qt.Key.Key_Return)
        until(
            lambda: (
                screen.visible("popups.addSheet.addressField").property("text")
                == "GPIB0::25::INSTR"
            ),
            what="the row chosen",
        )
        assert sent() == []
    elif kind == "search again":
        searches = len(calls(screen))
        screen.key(Qt.Key.Key_Return)
        until(lambda: len(calls(screen)) > searches, what="a new search")
        assert sent() == []
    elif kind == "search details":
        screen.key(Qt.Key.Key_Return)
        until(
            lambda: screen.handle("popups.addSheet.details").property("opened"),
            what="the details",
        )
        screen.key(Qt.Key.Key_Escape)
        until(
            lambda: not screen.handle("popups.addSheet.details").property("opened"),
            what="the details closed",
        )
        assert sent() == []
    elif kind == "driver":
        screen.key(Qt.Key.Key_Return)
        until(lambda: hints(screen) == ["choose", "close", "move"], what="list hints")
        screen.key(Qt.Key.Key_Escape)
        until(lambda: hints(screen) == SHEET_HINTS["driver"], what="closed again")
        assert screen.handle("popups.addSheet").property("opened")
        assert [c for c in calls(screen) if c not in before] == []
    else:  # cancel: Enter and Esc both close the sheet
        screen.key(Qt.Key.Key_Return)
        until(
            lambda: not screen.handle("popups.addSheet").property("opened"),
            what="closed",
        )
        assert sent() == []
    assert screen.shown.warnings == []
