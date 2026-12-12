"""The QML kit (M8.0.1, stage F): the card, the row, the form dialog and the choice list, driven
off-screen. What each one does for every screen is proved here once; the screens keep only their
own walks."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

FORM = """
    AppButton { objectName: "opener"; x: 20; y: 20; text: "Open"; onClicked: form.open() }
    AppFormDialog {
        id: form
        objectName: "form"
        title: "Name it"
        cancelText: "Cancel"; cancelName: "formCancel"
        submitText: "Create"; submitName: "formCreate"
        errorName: "formError"
        ready: false
        property int sent: 0
        onSubmitted: sent++
        AppTextField { id: first; objectName: "first"; field.objectName: "firstInput"; label: "Name"
            onTextChanged: form.ready = text !== "" }
        AppTextField { objectName: "second"; field.objectName: "secondInput"; label: "Other" }
    }
"""


def opened_form(show_window: Callable[..., Any]) -> tuple[Any, Any]:
    shown = show_window(FORM)
    form = shown.find("form")
    form.open()
    shown.wait_until(lambda: form.property("opened"), "the form did not open")
    return shown, form


def test_the_first_field_has_focus(show_window: Callable[..., Any]) -> None:
    shown, _form = opened_form(show_window)
    shown.wait_until(
        lambda: shown.focus_name() == "firstInput", "the first field has no focus"
    )


def test_enter_submits_only_when_ready(show_window: Callable[..., Any]) -> None:
    from PySide6.QtCore import Qt

    shown, form = opened_form(show_window)
    shown.key(Qt.Key.Key_Return)
    assert form.property("sent") == 0
    assert not shown.find("formCreate").property("enabled")
    shown.type("Anna")
    assert form.property("ready")
    shown.key(Qt.Key.Key_Return)
    assert form.property("sent") == 1
    shown.key(Qt.Key.Key_Enter)
    assert form.property("sent") == 2


def test_enter_in_the_other_field_submits_too(show_window: Callable[..., Any]) -> None:
    from PySide6.QtCore import Qt

    shown, form = opened_form(show_window)
    shown.type("Anna")
    shown.tab()
    assert shown.focus_name() == "secondInput"
    shown.key(Qt.Key.Key_Return)
    assert form.property("sent") == 1


def test_escape_cancels_and_the_cancel_button_closes(
    show_window: Callable[..., Any],
) -> None:
    from PySide6.QtCore import Qt

    shown, form = opened_form(show_window)
    shown.type("Anna")
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: not form.property("visible"), "Esc did not close")
    assert form.property("sent") == 0
    form.open()
    shown.wait_until(lambda: form.property("opened"), "the form did not reopen")
    shown.click(shown.find("formCancel"))
    shown.wait_until(lambda: not form.property("visible"), "Cancel did not close")
    assert form.property("sent") == 0


def test_the_submit_button_sends_when_ready(show_window: Callable[..., Any]) -> None:
    shown, form = opened_form(show_window)
    shown.type("Anna")
    shown.click(shown.find("formCreate"))
    assert form.property("sent") == 1


def test_the_error_line_shows_a_refusal(show_window: Callable[..., Any]) -> None:
    shown, form = opened_form(show_window)
    line = shown.find("formError")
    assert not line.property("visible")
    form.setProperty("error", "Taken")
    shown.settle()
    assert line.property("visible")
    assert line.property("text") == "Taken"
    assert shown.warnings == []


CHOICES = """
    AppChoiceList {
        id: list
        objectName: "choices"
        width: 300
        rowName: "choice"; textName: "choiceText"
        items: [{ text: "One", icon: "folder" }, { text: "Two", icon: "folder" },
                { text: "Three", icon: "folder-plus" }]
        property int picked: 0
        property int entered: -1
        onChosen: index => picked++
        onActivated: index => entered = index
    }
    AppButton { objectName: "after"; x: 400; text: "After" }
"""


def choice_list(show_window: Callable[..., Any]) -> tuple[Any, Any]:
    shown = show_window(CHOICES)
    shown.tab()
    assert shown.focus_name() == "choices"
    return shown, shown.find("choices")


def test_arrows_home_and_end_move_the_choice_and_stop_at_the_ends(
    show_window: Callable[..., Any],
) -> None:
    from PySide6.QtCore import Qt

    shown, choices = choice_list(show_window)
    for key, expected in [
        (Qt.Key.Key_Down, 1),
        (Qt.Key.Key_Down, 2),
        (Qt.Key.Key_Down, 2),
        (Qt.Key.Key_Up, 1),
        (Qt.Key.Key_End, 2),
        (Qt.Key.Key_Home, 0),
        (Qt.Key.Key_Up, 0),
    ]:
        shown.key(key)
        assert choices.property("current") == expected
    assert choices.property("picked") == 5


def test_enter_chooses_and_other_keys_pass_on(show_window: Callable[..., Any]) -> None:
    from PySide6.QtCore import Qt

    shown, choices = choice_list(show_window)
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Return)
    assert choices.property("entered") == 1
    shown.tab()
    assert shown.focus_name() == "after"


def test_a_click_chooses_a_row_and_takes_focus(show_window: Callable[..., Any]) -> None:
    shown = show_window(CHOICES)
    shown.click(shown.find("after"))
    rows = _rows(shown)
    assert len(rows) == 3
    shown.click(rows[2])
    assert shown.focus_name() == "choices"
    assert shown.find("choices").property("current") == 2
    assert [r.property("picked") for r in _rows(shown)] == [False, False, True]


def test_the_ring_shows_for_the_keyboard_only(show_window: Callable[..., Any]) -> None:
    shown, choices = choice_list(show_window)
    assert choices.property("visualFocus")
    shown.click(shown.find("after"))
    assert not choices.property("visualFocus")
    assert shown.warnings == []


MIXED = """
AppChoiceList {
    id: list
    objectName: "mixed"
    width: 300
    rowName: "mixedRow"
    current: 1
    items: [{ kind: "heading", text: "Head" }, { kind: "item", text: "One" },
            { kind: "item", text: "Two" }, { kind: "heading", text: "Tail" },
            { kind: "item", text: "Three" }]
    selectable: entry => entry.kind === "item"
    nameOf: entry => entry.text
    property int entered: -1
    onActivated: index => entered = index
    rowContent: Component {
        Item {
            id: line
            property var entry
            property int index
            property bool picked
            objectName: "line_" + entry.kind
            implicitHeight: entry.kind === "heading" ? 20 : 40
            Text { objectName: "lineText"; text: line.entry.text }
        }
    }
}
AppButton { objectName: "after"; x: 400; text: "After" }
"""


def _call(item: Any, name: str) -> None:
    from PySide6.QtCore import QMetaObject

    assert QMetaObject.invokeMethod(item, name)


def test_a_row_content_slot_draws_each_row_and_sets_its_height(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(MIXED)
    heads = _walk_named(shown, "line_heading")
    items = _walk_named(shown, "line_item")
    assert len(heads) == 2 and len(items) == 3
    assert [round(i.height()) for i in heads] == [20, 20]
    assert [round(i.height()) for i in items] == [40, 40, 40]
    assert [i.property("picked") for i in items] == [True, False, False]
    assert shown.warnings == []


def test_unselectable_rows_are_skipped_by_the_keys_and_ignore_clicks(
    show_window: Callable[..., Any],
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(MIXED)
    shown.tab()
    mixed = shown.find("mixed")
    for key, expected in [
        (Qt.Key.Key_Down, 2),
        (Qt.Key.Key_Down, 4),
        (Qt.Key.Key_Down, 4),
        (Qt.Key.Key_Up, 2),
        (Qt.Key.Key_Home, 1),
        (Qt.Key.Key_Up, 1),
        (Qt.Key.Key_End, 4),
    ]:
        shown.key(key)
        assert mixed.property("current") == expected
    shown.click(_walk_named(shown, "line_heading")[1])
    assert mixed.property("current") == 4
    shown.click(_walk_named(shown, "line_item")[0])
    assert mixed.property("current") == 1


def test_the_list_is_driven_from_outside_by_its_functions(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(MIXED)
    mixed = shown.find("mixed")
    for name, expected in [
        ("next", 2),
        ("next", 4),
        ("previous", 2),
        ("last", 4),
        ("first", 1),
    ]:
        _call(mixed, name)
        assert mixed.property("current") == expected
    _call(mixed, "activate")
    assert mixed.property("entered") == 1
    assert shown.focus_name() != "mixed"


def test_a_list_that_activates_on_click_activates_once_per_click(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(MIXED)
    mixed = shown.find("mixed")
    mixed.setProperty("clickActivates", True)
    items = _walk_named(shown, "line_item")
    shown.click(items[1])
    assert mixed.property("current") == 2
    assert mixed.property("entered") == 2


def test_no_selectable_row_leaves_nothing_chosen(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(MIXED)
    mixed = shown.find("mixed")
    mixed.setProperty("items", [{"kind": "heading", "text": "Only"}])
    shown.settle()
    _call(mixed, "first")
    assert mixed.property("current") == -1
    _call(mixed, "activate")
    assert mixed.property("entered") == -1


def _walk_named(shown: Any, name: str) -> list[Any]:
    from tests.harness.items import walk

    found = [
        i for i in walk(shown.window.contentItem(), "rows") if i.objectName() == name
    ]
    return sorted(
        found, key=lambda row: row.mapToScene(row.boundingRect().topLeft()).y()
    )


def _rows(shown: Any) -> list[Any]:
    from tests.harness.items import walk

    found = [
        i
        for i in walk(shown.window.contentItem(), "rows")
        if i.objectName() == "choice"
    ]
    return sorted(
        found, key=lambda row: row.mapToScene(row.boundingRect().topLeft()).y()
    )


CARD = """
    ColumnLayout {
        x: 20; y: 20; width: 400
        AppCard {
            id: card
            objectName: "card"
            title: "Details"
            headingName: "cardHeading"
            actions: [AppButton { objectName: "cardAction"; text: "Edit"; small: true }]
            AppLabel { objectName: "body"; text: "Body" }
        }
        AppCard { objectName: "bare"; AppLabel { objectName: "bareBody"; text: "Only content" } }
    }
"""


def test_the_card_has_a_heading_with_its_actions_and_its_content_below(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(CARD)
    card = shown.find("card")
    heading = shown.find("cardHeading")
    action = shown.find("cardAction")
    body = shown.find("body")
    assert heading.property("text") == "Details"
    assert card.property("width") == 400
    assert heading.mapToItem(card, 0, 0).y() < body.mapToItem(card, 0, 0).y()
    assert action.mapToItem(card, 0, 0).x() > heading.mapToItem(card, 0, 0).x()
    assert action.mapToItem(card, 0, 0).y() < body.mapToItem(card, 0, 0).y()
    assert card.property("height") >= body.property("height")
    assert shown.warnings == []


def test_a_card_without_a_title_or_actions_has_no_heading_row(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(CARD)
    bare = shown.find("bare")
    only = shown.find("bareBody")
    assert only.mapToItem(bare, 0, 0).y() < 24
    assert bare.property("height") < shown.find("card").property("height")


ROW = """
    Column {
        x: 20; y: 20; spacing: 8
        AppRow { objectName: "row"; width: 300; height: 40; hasMenu: true; accessibleTitle: "Row"
            property int clicks: 0; property int activations: 0; property int menus: 0
            onClicked: clicks++; onActivated: activations++; onMenuRequested: menus++ }
        AppRow { objectName: "plain"; width: 300; height: 40; accessibleTitle: "Plain"
            property int menus: 0; onMenuRequested: menus++ }
    }
"""


def test_a_row_takes_the_keyboard_and_activates(
    show_window: Callable[..., Any],
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(ROW)
    shown.tab()
    row = shown.find("row")
    assert shown.focus_name() == "row"
    assert row.property("focusShown")
    shown.key(Qt.Key.Key_Return)
    assert row.property("activations") == 1
    shown.key(Qt.Key.Key_Space)
    assert row.property("clicks") == 1


def test_a_row_asks_for_its_menu_four_ways_and_only_when_it_has_one(
    show_window: Callable[..., Any],
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(ROW)
    shown.tab()
    row = shown.find("row")
    shown.key(Qt.Key.Key_Menu)
    shown.key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert row.property("menus") == 2
    shown.key(Qt.Key.Key_F10)
    assert row.property("menus") == 2
    shown.tab()
    shown.key(Qt.Key.Key_Menu)
    shown.key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert shown.find("plain").property("menus") == 0


def test_a_click_gives_a_row_focus_without_the_ring_and_hover_shows_it_hot(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(ROW)
    row = shown.find("row")
    shown.hover(row)
    assert row.property("hot")
    shown.click(row)
    assert shown.focus_name() == "row"
    assert not row.property("focusShown")
    assert row.property("clicks") == 1
    assert shown.warnings == []


PADDED = """
    Item {
        width: 400; height: 300
        AppCard {
            objectName: "padded"; width: 400; height: 300; padding: 6; stretched: true
            AppLabel { objectName: "paddedBody"; text: "Body"; Layout.fillHeight: true }
        }
        AppCard {
            objectName: "loose"; y: 300; width: 400; height: 300; padding: 0
            AppLabel { objectName: "looseBody"; text: "Body" }
        }
    }
"""


def test_the_card_padding_sets_the_room_and_a_stretched_card_fills_its_height(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(PADDED)
    padded, loose = shown.find("padded"), shown.find("loose")
    body, plain = shown.find("paddedBody"), shown.find("looseBody")
    assert body.mapToItem(padded, 0, 0).x() == 6
    assert body.property("height") == 300 - 12
    assert plain.mapToItem(loose, 0, 0).x() == 0
    assert plain.property("height") < 40
    assert shown.warnings == []


@pytest.mark.parametrize(
    "name", ["AppCard", "AppRow", "AppFormDialog", "AppChoiceList"]
)
def test_the_kit_is_exported(name: str) -> None:
    from tests.screens.test_controls import QML_DIR

    declared = (QML_DIR / "Controls" / "qmldir").read_text(encoding="utf-8")
    assert f"\n{name} 1.0 {name}.qml\n" in declared
