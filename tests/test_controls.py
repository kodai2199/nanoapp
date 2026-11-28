"""The component library `NanoApp.Controls` (M4 spec, F1, F4, F9), driven off-screen.

Every test runs in both colour schemes. Keys are sent to a real window, so Tab order, focus rings,
activation and the dialogs are seen as a user would see them.
"""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
QML_DIR = ROOT / "src" / "nanoapp" / "qml" / "NanoApp"
SCHEMES = ["light", "dark"]

# One instance of every component, with the words it needs.
COMPONENTS: dict[str, str] = {
    "AppLabel": 'AppLabel { text: "Hello"; role: "title" }',
    "Icon": 'Icon { name: "settings" }',
    "AppButton": 'AppButton { text: "Save"; iconName: "check"; variant: "accent" }',
    "AppIconButton": 'AppIconButton { label: "Settings"; iconName: "settings" }',
    "AppTextField": 'AppTextField { label: "Name"; errorText: "Taken"; iconName: "user" }',
    "AppSearchField": 'AppSearchField { text: "ab"; placeholderText: "Search"; clearLabel: "Clear" }',
    "AppComboBox": (
        'AppComboBox { label: "Language"; currentValue: 2;'
        ' model: [{ value: 1, text: "One" }, { value: 2, text: "Two" }] }'
    ),
    "AppSwitch": 'AppSwitch { text: "Dark"; checked: true }',
    "AppCard": 'AppCard { AppLabel { text: "Inside" } }',
    "AppList": (
        'AppList { label: "Items"; width: 200; height: 100; model: ["a", "b"];'
        ' delegate: AppListRow { required property string modelData; title: modelData; iconName: "user" } }'
    ),
    "AppListRow": 'AppListRow { title: "Anna"; subtitle: "3 runs"; trailingText: "Today"; iconName: "user" }',
    "AppPageHeader": 'AppPageHeader { title: "Groups"; path: ["Anna"]; backLabel: "Back"; width: 300 }',
    "AppDialog": 'AppDialog { title: "Title"; AppLabel { text: "Body" } }',
    "AppConfirmDialog": (
        'AppConfirmDialog { title: "Remove?"; message: "Sure?"; confirmText: "Yes"; cancelText: "No" }'
    ),
    "AppMessage": 'AppMessage { tone: "warning"; text: "Careful"; closeLabel: "Close"; width: 300 }',
    "AppEmptyState": (
        'AppEmptyState { iconName: "users"; title: "Nothing"; text: "Add one"; width: 300;'
        ' AppButton { text: "Add" } }'
    ),
    "AppBusy": "AppBusy { }",
    "AppShadow": (
        "Item { width: 120; height: 80; Rectangle { id: r; x: 30; y: 20; width: 60; height: 30;"
        " AppShadow { target: r } } }"
    ),
    "AppMark": "AppMark { }",
    "AppAvatar": 'AppAvatar { initials: "AR"; tone: "accent" }',
    "AppKey": 'AppKey { text: "Ctrl" }',
    "AppKeys": 'AppKeys { keys: ["Ctrl", ","] }',
    "AppTag": 'AppTag { text: "Last used" }',
    "AppSidebar": (
        'AppSidebar { name: "NanoApp"; width: 232; height: 300\n'
        '  AppNavLabel { text: "Users"; actionLabel: "New user" }\n'
        '  AppNavItem { title: "Anna"; subtitle: "3 runs"; initials: "AR" }\n'
        '  foot: [AppNavItem { small: true; title: "Settings"; iconName: "settings" }] }'
    ),
    "AppNavItem": 'AppNavItem { title: "Anna"; subtitle: "3 runs"; initials: "AR"; width: 232; hasMenu: true }',
    "AppNavLabel": 'AppNavLabel { text: "Users"; actionLabel: "New user"; width: 232 }',
    "AppSessionCard": (
        'AppSessionCard { caption: "Session"; initials: "AR"; userName: "Anna"; groupName: "Transfer";'
        " width: 232 }"
    ),
    "AppContentHeader": (
        'AppContentHeader { initials: "AR"; crumbs: ["Anna"]; title: "Groups"; subtitle: "4 groups";'
        ' width: 600; AppButton { text: "Open"; variant: "accent"; keys: ["\u21b5"] } }'
    ),
    "AppStatusLine": (
        'AppStatusLine { width: 600; stateText: "No instruments"; hints: [{ keys: ["Del"], label: "trash" }] }'
    ),
    "AppSelectCard": (
        'AppSelectCard { title: "Transfer"; subtitle: "in Graphene"; iconName: "folder"; tag: "Last used";'
        ' leftText: "9 runs"; rightText: "21 May"; hasMenu: true; width: 300 }'
    ),
    "AppDashedCard": 'AppDashedCard { text: "New group"; keys: ["N"]; width: 300 }',
    "AppCardGrid": (
        'AppCardGrid { width: 600; height: 300; model: [{ n: "a" }, { n: "b" }]\n'
        "  delegate: AppSelectCard { required property var modelData; title: modelData.n }\n"
        '  trailing: AppDashedCard { text: "New" } }'
    ),
    "AppMenu": (
        'AppMenu { items: [{ id: "a", text: "Open" }, { separator: true }, { id: "b", text: "Trash",'
        ' danger: true }, { note: true, text: "Careful" }] }'
    ),
    "AppSegmented": (
        'AppSegmented { label: "Language"; currentValue: "en"; width: 160;'
        ' model: [{ value: "en", text: "EN" }, { value: "it", text: "IT" }] }'
    ),
    "AppSteps": 'AppSteps { width: 300; steps: [{ title: "One", text: "First", state: "done" }, { title: "Two", state: "current" }] }',
    "AppSettingRow": 'AppSettingRow { title: "Font"; note: "Inter"; width: 400; AppSwitch { text: "On" } }',
    "AppFinder": 'AppFinder { placeholderText: "Find"; results: [{ title: "Anna", initials: "AR" }] }',
    "AppToolTip": 'AppToolTip { text: "Tip"; visible: true }',
}


def test_the_table_lists_every_component() -> None:
    declared = {
        line.split()[0]
        for line in (QML_DIR / "Controls" / "qmldir")
        .read_text(encoding="utf-8")
        .splitlines()
        if line[:1].isupper()
    }
    assert declared == set(COMPONENTS)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(COMPONENTS))
def test_a_component_loads_without_warnings(
    show_window: Callable[..., Any], name: str, scheme: str
) -> None:
    shown = show_window(COMPONENTS[name], scheme=scheme)
    shown.wait_images()
    assert shown.warnings == []


ORDER = """
    Column {
        x: 20; y: 20; spacing: 12; width: 400
        AppButton { objectName: "button"; text: "Save" }
        AppIconButton { objectName: "iconButton"; label: "Settings"; iconName: "settings" }
        AppTextField { objectName: "textField"; label: "Name" }
        AppSearchField { objectName: "searchField"; placeholderText: "Search"; clearLabel: "Clear" }
        AppComboBox {
            objectName: "combo"; label: "Language"; currentValue: 1
            model: [{ value: 1, text: "One" }, { value: 2, text: "Two" }]
        }
        AppSwitch { objectName: "switch"; text: "Dark" }
        AppList {
            objectName: "list"; label: "Items"; width: 300; height: 104; model: ["a", "b"]
            delegate: AppListRow { required property string modelData; title: modelData }
        }
    }
"""
ORDER_NAMES = [
    "button",
    "iconButton",
    "textField",
    "searchField",
    "combo",
    "switch",
    "list",
]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_tab_visits_every_interactive_component_in_order_and_shows_the_ring(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(ORDER, scheme=scheme)
    for name in ORDER_NAMES:
        shown.tab()
        assert shown.focus_name() == name
        assert shown.focus_item().property("activeFocus")
        assert shown.ring_visible(shown.find(name)), f"no focus ring on {name}"
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_ring_is_gone_when_focus_leaves(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(ORDER, scheme=scheme)
    shown.tab()
    shown.tab()
    assert not shown.ring_visible(shown.find("button"))


ACTIVATION = """
    Column {
        x: 20; y: 20; spacing: 12
        AppButton { objectName: "button"; text: "Save"; property int clicks: 0; onClicked: clicks++ }
        AppIconButton {
            objectName: "iconButton"; label: "Settings"; iconName: "settings"
            property int clicks: 0; onClicked: clicks++
        }
        AppSwitch { objectName: "switch"; text: "Dark"; property int toggles: 0; onToggled: toggles++ }
        AppButton {
            objectName: "busy"; text: "Saving"; busy: true; property int clicks: 0; onClicked: clicks++
        }
        AppButton {
            objectName: "off"; text: "Off"; enabled: false; property int clicks: 0; onClicked: clicks++
        }
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("key_name", ["Key_Space", "Key_Return", "Key_Enter"])
@pytest.mark.parametrize("name", ["button", "iconButton", "switch"])
def test_buttons_and_switches_activate_with_space_and_enter(
    show_window: Callable[..., Any], name: str, key_name: str, scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(ACTIVATION, scheme=scheme)
    shown.find(name).forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.settle()
    counter = "toggles" if name == "switch" else "clicks"
    assert shown.find(name).property(counter) == 0
    shown.key(getattr(Qt.Key, key_name))
    assert shown.find(name).property(counter) == 1


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_busy_or_disabled_button_takes_no_click_and_a_disabled_one_no_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(ACTIVATION, scheme=scheme)
    for name in ("busy", "off"):
        item = shown.find(name)
        item.forceActiveFocus(Qt.FocusReason.TabFocusReason)
        shown.settle()
        # A busy button keeps the keyboard focus (it may have had it before it got busy).
        assert bool(item.property("activeFocus")) == (name == "busy")
        shown.click(item)
        shown.key(Qt.Key.Key_Space)
        shown.key(Qt.Key.Key_Return)
        shown.key(Qt.Key.Key_Enter)
        assert item.property("clicks") == 0
    # Tab skips the disabled one: the live controls and the busy one, then it wraps round.
    shown.window.contentItem().forceActiveFocus()
    for name in ("button", "iconButton", "switch", "busy", "button"):
        shown.tab()
        assert shown.focus_name() == name


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_click_activates_a_button(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(ACTIVATION, scheme=scheme)
    button = shown.find("button")
    shown.click(button)
    assert button.property("clicks") == 1


LIST = """
    AppList {
        id: list
        objectName: "list"; label: "Items"; x: 20; y: 20; width: 300; height: 120
        property int activatedIndex: -1
        property int activations: 0
        model: ["a", "b", "c", "d", "e", "f"]
        onActivated: index => { activatedIndex = index; activations++ }
        delegate: AppListRow {
            required property string modelData
            objectName: "row_" + modelData
            title: modelData
        }
    }
    property real scrolled: list.view.contentY
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_list_moves_with_the_keys_and_activates_on_enter(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(LIST, scheme=scheme)
    items = shown.find("list")
    shown.tab()
    assert "list" in shown.focus_names()
    assert items.property("currentIndex") == 0
    for key, expected in [
        (Qt.Key.Key_Down, 1),
        (Qt.Key.Key_Down, 2),
        (Qt.Key.Key_Up, 1),
        (Qt.Key.Key_Up, 0),
        (Qt.Key.Key_Up, 0),
        (Qt.Key.Key_End, 5),
        (Qt.Key.Key_Down, 5),
        (Qt.Key.Key_Home, 0),
    ]:
        shown.key(key)
        assert items.property("currentIndex") == expected
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Return)
    assert items.property("activatedIndex") == 1
    assert items.property("activations") == 1
    shown.key(Qt.Key.Key_Enter)
    assert items.property("activations") == 2


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_list_scrolls_the_current_row_into_view(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(LIST, scheme=scheme)
    shown.tab()
    shown.key(Qt.Key.Key_End)
    assert shown.window.property("scrolled") > 0
    shown.key(Qt.Key.Key_Home)
    assert shown.window.property("scrolled") == 0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_clicking_a_row_selects_it_and_a_double_click_activates_it(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    shown = show_window(LIST, scheme=scheme)
    items = shown.find("list")
    row = shown.find("row_b")
    shown.click(row)
    assert items.property("currentIndex") == 1
    point = row.mapToScene(QPointF(row.width() / 2, row.height() / 2)).toPoint()
    QTest.mouseDClick(
        shown.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point
    )
    shown.settle()
    assert items.property("activatedIndex") == 1


@pytest.mark.parametrize("scheme", SCHEMES)
def test_an_empty_list_shows_its_empty_item(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(
        """
        AppList {
            objectName: "list"; label: "Items"; x: 20; y: 20; width: 300; height: 200; model: []
            emptyItem: AppEmptyState { objectName: "empty"; title: "Nothing here" }
        }
        """,
        scheme=scheme,
    )
    empty = shown.find("empty")
    assert empty.isVisible()
    shown.tab()
    assert shown.focus_name() == "list"
    assert shown.ring_visible(shown.find("list"))


FIELDS = """
    Column {
        x: 20; y: 20; spacing: 12; width: 400
        AppTextField {
            objectName: "field"; label: "Name"; errorText: "Already taken"
            property int accepts: 0; onAccepted: accepts++
        }
        AppSearchField {
            objectName: "search"; placeholderText: "Search"; clearLabel: "Clear"; text: "rossi"
        }
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_text_field_shows_its_error_and_emits_accepted(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(FIELDS, scheme=scheme)
    field = shown.find("field")
    labels = [c for c in field.children() if c.property("text") == "Already taken"]
    assert len(labels) == 1 and labels[0].property("visible")
    shown.tab()
    assert shown.focus_name() == "field"
    shown.type("Anna")
    assert field.property("text") == "Anna"
    shown.key(Qt.Key.Key_Return)
    assert field.property("accepts") == 1


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_error_text_is_the_accessible_description(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(
        """
        AppTextField { id: f; label: "Name"; errorText: "Already taken" }
        property string description: f.field.Accessible.description
        property string name: f.field.Accessible.name
        """,
        scheme=scheme,
    )
    assert shown.window.property("description") == "Already taken"
    assert shown.window.property("name") == "Name"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_search_field_clears_on_escape_and_keeps_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(FIELDS, scheme=scheme)
    search = shown.find("search")
    shown.tab(2)
    assert shown.focus_name() == "search"
    assert search.property("text") == "rossi"
    shown.key(Qt.Key.Key_Escape)
    assert search.property("text") == ""
    assert shown.focus_name() == "search"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_clear_button_of_the_search_field_clears_it(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(FIELDS, scheme=scheme)
    search = shown.find("search")
    from PySide6.QtQuick import QQuickItem

    clear = [
        i
        for i in search.findChildren(QQuickItem)
        if i.property("label") == "Clear" and i.isVisible()
    ]
    assert len(clear) == 1
    shown.click(clear[0])
    assert search.property("text") == ""


COMBO = """
    Column {
        x: 20; y: 20; spacing: 12; width: 300
        AppComboBox {
            id: combo
            objectName: "combo"; label: "Language"; currentValue: "en"
            property var picked: []
            model: [{ value: "en", text: "English" }, { value: "it", text: "Italiano" },
                    { value: "de", text: "Deutsch" }]
            onActivated: value => picked = picked.concat([value])
        }
    }
    property bool popupOpen: combo.field.popup.visible
    property string shownText: combo.field.currentText
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_changes_value_with_the_keyboard(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(COMBO, scheme=scheme)
    combo = shown.find("combo")
    shown.tab()
    assert shown.focus_name() == "combo"
    assert combo.property("currentValue") == "en"
    shown.key(Qt.Key.Key_Down)
    assert combo.property("currentValue") == "it"
    shown.key(Qt.Key.Key_Down)
    assert combo.property("currentValue") == "de"
    shown.key(Qt.Key.Key_Up)
    assert combo.property("currentValue") == "it"
    assert combo.property("picked").toVariant() == ["it", "de", "it"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_popup_picks_with_enter(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(COMBO, scheme=scheme)
    combo = shown.find("combo")
    shown.tab()
    shown.key(Qt.Key.Key_Return)  # opens the popup
    shown.wait_until(
        lambda: shown.window.property("popupOpen"), "the combo box popup did not open"
    )
    assert shown.window.property("popupOpen")
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Return)  # picks the highlighted row
    shown.wait_until(
        lambda: not shown.window.property("popupOpen"),
        "the combo box popup did not close",
    )
    assert combo.property("currentValue") == "it"
    assert not shown.window.property("popupOpen")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_follows_current_value(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(COMBO, scheme=scheme)
    combo = shown.find("combo")
    combo.setProperty("currentValue", "de")
    shown.settle()
    assert shown.window.property("shownText") == "Deutsch"


DIALOG = """
    Column {
        x: 20; y: 20; spacing: 12
        AppButton { objectName: "opener"; text: "Open"; onClicked: dialog.open() }
        AppButton { objectName: "other"; text: "Other" }
    }
    AppDialog {
        id: dialog
        objectName: "dialog"
        title: "A dialog"
        buttons: [
            AppButton { objectName: "no"; text: "No"; onClicked: dialog.close() },
            AppButton { objectName: "yes"; text: "Yes"; variant: "accent" }
        ]
        AppTextField { objectName: "dialogField"; label: "Name" }
    }
"""


def _inside(item: Any, ancestor: Any) -> bool:
    while item is not None:
        if item == ancestor:
            return True
        item = item.parentItem()
    return False


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_dialog_traps_tab_closes_on_escape_and_returns_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(DIALOG, scheme=scheme)
    dialog = shown.find("dialog")
    opener = shown.find("opener")
    opener.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.settle()
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    assert dialog.property("visible")
    inside = dialog.property("contentItem")
    assert _inside(shown.focus_item(), inside)
    for _ in range(8):
        shown.tab()
        assert _inside(shown.focus_item(), inside), "focus left the dialog"
    for _ in range(3):
        shown.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        assert _inside(shown.focus_item(), inside), "focus left the dialog"
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: not dialog.property("visible"), "the dialog did not close")
    assert not dialog.property("visible")
    shown.wait_until(
        lambda: shown.focus_name() == "opener", "focus did not return to the opener"
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_dialog_buttons_close_it_and_focus_returns(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(DIALOG, scheme=scheme)
    dialog = shown.find("dialog")
    shown.find("other").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.settle()
    dialog.open()
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    shown.click(shown.find("no"))
    shown.wait_until(lambda: not dialog.property("visible"), "the dialog did not close")
    assert not dialog.property("visible")
    shown.wait_until(lambda: shown.focus_name() == "other", "focus did not return")


CONFIRM = """
    AppButton { objectName: "opener"; x: 20; y: 20; text: "Remove"; onClicked: confirm.open() }
    AppConfirmDialog {
        id: confirm
        objectName: "confirm"
        title: "Remove this group?"
        message: "It holds 12 runs."
        confirmText: "Remove"
        cancelText: "Keep"
        danger: true
        property int confirmed_: 0
        property int cancelled_: 0
        onConfirmed: confirmed_++
        onCancelled: cancelled_++
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_confirm_dialog_starts_on_cancel_and_cancels_on_escape(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    confirm = shown.find("confirm")
    confirm.open()
    shown.wait_until(lambda: confirm.property("opened"), "the dialog did not open")
    assert shown.focus_item().property("text") == "Keep"
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(
        lambda: confirm.property("cancelled_") == 1, "cancelled was not emitted"
    )
    assert confirm.property("cancelled_") == 1
    assert confirm.property("confirmed_") == 0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_confirm_dialog_confirms_with_the_second_button(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    confirm = shown.find("confirm")
    confirm.open()
    shown.wait_until(lambda: confirm.property("opened"), "the dialog did not open")
    shown.tab()
    assert shown.focus_item().property("text") == "Remove"
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(
        lambda: confirm.property("confirmed_") == 1, "confirmed was not emitted"
    )
    assert confirm.property("confirmed_") == 1
    assert confirm.property("cancelled_") == 0
    shown.wait_until(
        lambda: not confirm.property("visible"), "the dialog did not close"
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_cancelling_with_the_button_emits_cancelled_once(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    confirm = shown.find("confirm")
    confirm.open()
    shown.wait_until(lambda: confirm.property("opened"), "the dialog did not open")
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(
        lambda: confirm.property("cancelled_") == 1, "cancelled was not emitted"
    )
    assert confirm.property("cancelled_") == 1


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_message_and_the_header_emit_their_signals(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(
        """
        Column {
            x: 20; y: 20; spacing: 12; width: 400
            AppMessage {
                objectName: "message"; tone: "error"; text: "Failed"; closeLabel: "Close"
                property int closes: 0; onClosed: closes++
            }
            AppPageHeader {
                objectName: "header"; title: "Groups"; path: ["Anna", "Lab"]; backLabel: "Back"
                property int backs: 0; onBack: backs++
            }
        }
        """,
        scheme=scheme,
    )
    from PySide6.QtQuick import QQuickItem

    for name, label, counter in (
        ("message", "Close", "closes"),
        ("header", "Back", "backs"),
    ):
        owner = shown.find(name)
        button = [
            i for i in owner.findChildren(QQuickItem) if i.property("label") == label
        ]
        assert len(button) == 1
        shown.click(button[0])
        assert owner.property(counter) == 1


INTERACTIVE = {
    "AppButton": 'AppButton { text: "Save" }',
    "AppIconButton": 'AppIconButton { label: "Settings"; iconName: "settings" }',
    "AppTextField": 'AppTextField { label: "Name" }',
    "AppSearchField": 'AppSearchField { placeholderText: "Search"; clearLabel: "Clear" }',
    "AppComboBox": (
        'AppComboBox { label: "Language"; currentValue: 1; model: [{ value: 1, text: "One" }] }'
    ),
    "AppSwitch": 'AppSwitch { text: "Dark" }',
    "AppList": 'AppList { label: "Items"; width: 100; height: 100; model: [] }',
    "AppListRow": 'AppListRow { title: "Anna"; subtitle: "3 runs" }',
}


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(INTERACTIVE))
def test_every_interactive_component_has_an_accessible_name(
    show_window: Callable[..., Any], name: str, scheme: str
) -> None:
    target = INTERACTIVE[name]
    shown = show_window(
        f"""
        {target.split("{", 1)[0]}{{ id: widget; {target.split("{", 1)[1]}
        property string accessibleName: widget.{"field." if "Field" in name or "Combo" in name else ""}Accessible.name
        """,
        scheme=scheme,
    )
    assert shown.window.property("accessibleName") != ""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_colours_follow_the_scheme(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(
        'AppButton { id: b; x: 20; y: 20; text: "Save"; variant: "accent" }\n'
        "property color accent: b.background.color\n"
        "property color themeAccent: Theme.accent",
        scheme=scheme,
    )
    assert (
        shown.window.property("accent").name()
        == shown.window.property("themeAccent").name()
    )
    assert shown.window.property("themeAccent").name() == (
        "#5b8cff" if scheme == "dark" else "#2563eb"
    )


# --- the source rules ---------------------------------------------------------------------------

QML_FILES = sorted(
    p for folder in ("Controls", "Dev") for p in (QML_DIR / folder).glob("*.qml")
)
SIZE_NAMES = re.compile(
    r"^\s*[\w.]*?(?:[Mm]argins?|[Ww]idth|[Hh]eight|[Rr]adius|[Pp]adding|spacing|pixelSize|duration|"
    r"[Ss]ize|[Rr]adiusX|[Rr]adiusY)\s*:\s*(.*)$"
)
IDENTIFIER = re.compile(r"[A-Za-z_][\w.]*")
STRING = re.compile(r'"[^"]*"')
NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])")
ALLOWED = {"0", "1", "2"}


def number_violations(text: str) -> list[tuple[int, str]]:
    """(line, number) for a number other than 0, 1, 2 (or a decimal fraction) in a size binding."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        code = line.split("//", 1)[0]
        match = SIZE_NAMES.match(code)
        if not match:
            continue
        value = STRING.sub("", match[1])
        value = IDENTIFIER.sub(" ", value)
        for literal in NUMBER.findall(value):
            if literal not in ALLOWED and "." not in literal:
                found.append((number, literal))
    return found


@pytest.mark.parametrize("path", QML_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_no_number_literal_sets_a_size_outside_the_theme(path: Path) -> None:
    assert number_violations(path.read_text(encoding="utf-8")) == []


def test_the_number_rule_catches_a_pixel_value_and_lets_tokens_pass() -> None:
    assert number_violations("    width: 40\n") == [(1, "40")]
    assert number_violations("    anchors.margins: Theme.space2 * 3\n") == [(1, "3")]
    assert number_violations("    height: parent.height / 2\n") == []
    assert number_violations("    duration: Theme.durationFast\n") == []
    assert number_violations("    Layout.preferredWidth: 1\n") == []
    assert number_violations("    to: 360\n") == []


@pytest.mark.parametrize("path", QML_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_components_import_only_the_basic_style(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"^import QtQuick\.Controls\s*$", text, re.MULTILINE)


# --- long text, at the window's minimum width -----------------------------------------------------

LONG = "Questa \u00e8 un'etichetta molto lunga, di circa sessanta caratteri"
MIN_WIDTH = 720
# Letter spacing in percent: 100 is the font as it is, 160 a font much wider (Windows is wider than
# Linux).
SPACINGS = [100, 160]


def paints_outside(root: Any) -> list[str]:
    """What is wrong with the items under `root`: painted outside it, or text with no room."""
    from PySide6.QtCore import QRectF

    problems = []
    stack = list(root.childItems())
    while stack:
        item = stack.pop()
        if (
            not item.isVisible()
            or item.opacity() == 0
            or item.objectName() == "focusRing"
        ):
            continue  # the focus ring is meant to sit just outside its control
        stack.extend(item.childItems())
        width, height = item.width(), item.height()
        text = item.property("text")
        shown_text = (
            isinstance(text, str)
            and text != ""
            and item.property("contentWidth") is not None
        )
        if shown_text and width < 1:
            problems.append(
                f"{item.metaObject().className()} {text[:12]!r} has no width"
            )
        if width <= 0 or height <= 0:
            continue
        rect = item.mapRectToItem(root, QRectF(0, 0, width, height))
        if (
            rect.left() < -1
            or rect.top() < -1
            or rect.right() > root.width() + 1
            or rect.bottom() > root.height() + 1
        ):
            name = text[:12] if isinstance(text, str) else item.metaObject().className()
            problems.append(
                f"{name!r} paints outside: {rect} not in {root.width()}x{root.height()}"
            )
        # An elided text is as wide as it can be: Qt may count it a pixel or two over with spaced letters.
        elided = item.property("truncated") is True
        if shown_text and not elided and item.property("contentWidth") > width + 1:
            problems.append(f"{text[:12]!r}: the text is wider than its item")
    return problems


OVERFLOW = {
    "AppButton": (
        f'Item {{ objectName: "subject"; x: 20; y: 20; width: 300; height: 40\n'
        f'  AppButton {{ anchors.fill: parent; text: "{LONG}"; iconName: "plus" }} }}'
    ),
    "AppListRow": (
        f'Item {{ objectName: "subject"; x: 20; y: 20; width: 500; height: 60\n'
        f'  AppListRow {{ width: parent.width; title: "{LONG}"; subtitle: "{LONG}"\n'
        f'    trailingText: "{LONG}"; iconName: "user"\n'
        f'    AppIconButton {{ label: "Remove"; iconName: "trash-2" }} }} }}'
    ),
    "AppPageHeader": (
        f'AppPageHeader {{ objectName: "subject"; x: 0; y: 0; width: {MIN_WIDTH}\n'
        f'  title: "{LONG}"; path: ["{LONG}", "{LONG}"]; backLabel: "Indietro"\n'
        f'  AppButton {{ text: "{LONG}" }} }}'
    ),
    "AppEmptyState": (
        f'AppEmptyState {{ objectName: "subject"; x: 20; y: 20; width: 300; height: 400\n'
        f'  iconName: "users"; title: "{LONG}"; text: "{LONG}"\n'
        f'  AppButton {{ text: "{LONG}" }} }}'
    ),
    "AppMessage": (
        f'AppMessage {{ objectName: "subject"; x: 20; y: 20; width: 300; tone: "error"\n'
        f'  text: "{LONG}"; closeLabel: "Chiudi" }}'
    ),
}


def test_the_long_text_is_sixty_characters_or_more() -> None:
    assert len(LONG) >= 60


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(OVERFLOW))
def test_long_text_stays_inside_its_component(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    name: str,
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    shown = show_window(OVERFLOW[name], scheme=scheme, width=MIN_WIDTH)
    shown.wait_images()
    subject = shown.find("subject")
    assert paints_outside(subject) == []
    assert shown.warnings == []


DIALOGS = {
    "AppDialog": (
        f'AppDialog {{ objectName: "subject"; title: "{LONG} {LONG}"\n'
        f'  buttons: [AppButton {{ text: "{LONG}" }}, AppButton {{ text: "{LONG}" }}]\n'
        f'  AppLabel {{ text: "{LONG} {LONG}"; wrap: true; Layout.fillWidth: true }}\n'
        f'  AppTextField {{ label: "{LONG}"; Layout.fillWidth: true }} }}'
    ),
    "AppConfirmDialog": (
        f'AppConfirmDialog {{ objectName: "subject"; title: "{LONG} {LONG}"\n'
        f'  message: "{LONG} {LONG}"; confirmText: "{LONG}"; cancelText: "{LONG}" }}'
    ),
}


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(DIALOGS))
def test_a_dialog_with_long_text_stays_inside_the_window(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    name: str,
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    shown = show_window(DIALOGS[name], scheme=scheme, width=MIN_WIDTH)
    dialog = shown.find("subject")
    dialog.open()
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    assert dialog.property("x") >= 0
    assert dialog.property("y") >= 0
    assert dialog.property("x") + dialog.property("width") <= MIN_WIDTH
    assert dialog.property("y") + dialog.property("height") <= 480
    assert paints_outside(dialog.property("contentItem")) == []
    assert shown.warnings == []


def test_the_overflow_check_sees_a_wide_item(show_window: Callable[..., Any]) -> None:
    shown = show_window(
        'Item { objectName: "subject"; x: 20; y: 20; width: 100; height: 30\n'
        '  Text { text: "too wide for this box"; width: 200 } }'
    )
    assert paints_outside(shown.find("subject")) != []


# --- the card keeps its border ---------------------------------------------------------------------

CARD = """
    AppCard {
        id: card
        objectName: "card"
        x: 20; y: 20; width: 300; height: 220; padding: 0
        AppList {
            label: "Rows"; model: ["a", "b", "c"]
            Layout.fillWidth: true; Layout.fillHeight: true
            delegate: AppListRow { required property string modelData; title: modelData }
        }
    }
    property color divider: Theme.divider
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_list_in_a_card_does_not_cover_its_border(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CARD, scheme=scheme)
    shown.wait_images()
    image = shown.grab()
    card = shown.find("card")
    right = int(card.x() + card.width()) - 1
    expected = shown.window.property("divider")
    for row_y in (card.y() + 26, card.y() + 78, card.y() + 130):
        got = image.pixelColor(right, int(row_y))
        assert got.name() == expected.name(), (
            f"row at {row_y}: {got.name()} is not the border"
        )
    assert image.pixelColor(int(card.x()), int(card.y() + 26)).name() == expected.name()


# --- the ring, hover, pressed ----------------------------------------------------------------------

RING = """
    Column {
        x: 30; y: 30; spacing: 20
        AppButton { objectName: "button"; text: "Save" }
        AppSwitch { objectName: "switch"; text: "Dark" }
        AppIconButton { objectName: "iconButton"; label: "Settings"; iconName: "settings" }
    }
    property color focusColour: Theme.focus
"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", ["button", "switch", "iconButton"])
def test_a_mouse_click_shows_no_ring_and_tab_does(
    show_window: Callable[..., Any], name: str, scheme: str
) -> None:
    shown = show_window(RING, scheme=scheme)
    item = shown.find(name)
    shown.click(item)
    assert item.property("activeFocus")
    assert not shown.ring_visible(item)
    shown.window.contentItem().forceActiveFocus()
    shown.settle()
    for _ in range(3):
        shown.tab()
        if shown.focus_name() == name:
            break
    assert shown.focus_name() == name
    assert shown.ring_visible(item)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", ["button", "switch", "iconButton"])
def test_the_ring_has_a_size_and_the_focus_colour(
    show_window: Callable[..., Any], name: str, scheme: str
) -> None:
    from PySide6.QtCore import QRectF

    shown = show_window(RING, scheme=scheme)
    item = shown.find(name)
    while shown.focus_name() != name:
        shown.tab()
    ring = shown.ring(item)
    assert ring is not None
    assert ring.width() > item.width() or ring.height() > item.height()
    rect = ring.mapRectToScene(QRectF(0, 0, ring.width(), ring.height()))
    assert rect.top() < item.mapToScene(item.boundingRect().topLeft()).y()
    image = shown.grab()
    want = shown.window.property("focusColour")
    for x, y in (
        (rect.center().x(), rect.top() + 1),
        (rect.center().x(), rect.bottom() - 1),
        (rect.left() + 1, rect.center().y()),
    ):
        got = image.pixelColor(int(x), int(y))
        assert all(
            abs(a - b) <= 3 for a, b in zip(got.getRgb()[:3], want.getRgb()[:3])
        ), (
            f"ring pixel at {x:.0f},{y:.0f} is {got.name()}, the focus colour is {want.name()}"
        )


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("variant", ["plain", "accent", "quiet", "danger"])
def test_hover_and_pressed_change_the_background(
    show_window: Callable[..., Any], variant: str, scheme: str
) -> None:
    from PySide6.QtGui import QColor

    shown = show_window(
        'AppButton { id: b; objectName: "b"; x: 30; y: 30; text: "Save"; variant: "VARIANT" }\n'
        "property color bg: b.background.color\n"
        "property color fg: b.foreground".replace("VARIANT", variant),
        scheme=scheme,
    )
    button = shown.find("b")
    rest = shown.window.property("bg").name(QColor.NameFormat.HexArgb)
    shown.hover(button)
    assert button.property("hovered")
    hover = shown.window.property("bg").name(QColor.NameFormat.HexArgb)
    shown.press(button)
    assert button.property("down")
    pressed = shown.window.property("bg").name(QColor.NameFormat.HexArgb)
    shown.release(button)
    assert hover != rest, "hover looks like rest"
    assert pressed != rest, "pressed looks like rest"
    if variant != "danger":
        assert pressed != hover, "pressed looks like hover"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_disabled_button_looks_different(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(
        "Row { x: 30; y: 30; spacing: 20\n"
        '  AppButton { id: on; text: "A" }\n'
        '  AppButton { id: off; text: "A"; enabled: false } }\n'
        "property color a: on.background.color\n"
        "property color b: off.background.color",
        scheme=scheme,
    )
    assert shown.window.property("a") != shown.window.property("b")


# --- a busy button -------------------------------------------------------------------------------

BUSY = """
    AppButton {
        id: b; objectName: "b"; x: 30; y: 30; text: "Save"
        property int clicks: 0
        onClicked: clicks++
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_busy_button_keeps_its_focus_and_ignores_activation(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(BUSY, scheme=scheme)
    button = shown.find("b")
    shown.tab()
    assert shown.focus_name() == "b"
    button.setProperty("busy", True)
    shown.settle()
    assert button.property("activeFocus")
    assert shown.ring_visible(button)
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
        shown.key(key)
    shown.click(button)
    assert button.property("clicks") == 0
    button.setProperty("busy", False)
    shown.settle()
    shown.key(Qt.Key.Key_Space)
    assert button.property("clicks") == 1


# --- required names ------------------------------------------------------------------------------


@pytest.mark.parametrize("source", ["AppIconButton { }", "AppSearchField { }"])
def test_a_missing_accessible_name_is_a_load_error(
    qml_engine: Any, source: str
) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent

    component = QQmlComponent(qml_engine)
    component.setData(
        f"import QtQuick\nimport NanoApp.Controls\n{source}".encode(),
        QUrl("inline.qml"),
    )
    assert component.create() is None
    assert "Required property" in component.errorString()


# --- the pieces that must be shared ------------------------------------------------------------------


def test_every_scroll_bar_is_the_one_from_the_tokens() -> None:
    for name in ("AppList", "AppComboBox"):
        text = (QML_DIR / "Controls" / f"{name}.qml").read_text(encoding="utf-8")
        assert "AppScrollBar" in text, name
        assert re.search(r"ScrollBar\.vertical:\s*ScrollBar\b", text) is None, name


def test_no_component_spells_a_colour_as_a_word() -> None:
    for path in QML_FILES:
        text = path.read_text(encoding="utf-8")
        assert '"transparent"' not in text, path.name
        assert "lint-ok: colour keyword" not in text, path.name


ROUNDED_LIST = """
AppList {
    id: list
    objectName: "list"; label: "Items"; x: 20; y: 20; width: 300; height: 200
    cornerRadius: Theme.radiusLarge
    model: ["a", "b", "c"]
    delegate: AppListRow { required property string modelData; objectName: "row_" + modelData; title: modelData }
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_first_and_last_row_follow_the_corner_radius_of_their_list(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(ROUNDED_LIST, scheme=scheme)
    shown.tab()
    radius = 12
    first, middle, last = (shown.find(f"row_{name}") for name in "abc")

    def corners(row: Any) -> tuple[float, float]:
        background = row.property("background")
        return background.property("topLeftRadius"), background.property(
            "bottomLeftRadius"
        )

    assert corners(first) == (radius, 0)
    assert corners(middle) == (0, 0)
    assert corners(last) == (0, radius)
    ring = shown.ring(first)
    assert ring is not None and ring.property("topLeftRadius") == radius
    assert (
        ring.property("topRightRadius") == radius
        and ring.property("bottomLeftRadius") == 0
    )
    # The ring lies inside the row: it never reaches beyond the row's edge.
    assert ring.mapToItem(first, 0, 0).x() >= 0 and ring.width() <= first.width()


def test_a_row_outside_a_rounded_list_stays_square(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        'AppListRow { objectName: "row"; width: 200; title: "Anna" }', scheme="light"
    )
    background = shown.find("row").property("background")
    assert background.property("topLeftRadius") == 0
    assert background.property("bottomRightRadius") == 0
