"""The components of the Frame look (M4.1, step 3), driven off-screen in both colour schemes."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tests.harness.items import walk
from tests.screens.test_theme import TOKENS
from tests.screens.test_controls import (
    LONG,
    MIN_WIDTH,
    QML_DIR,
    SCHEMES,
    SPACINGS,
    paints_outside,
)

TARGET_HEIGHT = 28
# Roughly the margin a card grid keeps round its cards: the selection ring and the focus ring.
GRID_MARGIN = TOKENS["selectionRingWidth"] + TOKENS["focusWidth"]

INTERACTIVE = """
Column {
    x: 20; y: 20; spacing: 12; width: 400
    AppNavItem { objectName: "nav"; title: "Anna Rossi"; subtitle: "3 runs"; initials: "AR"; width: 232
        property int clicks: 0; property int activations: 0
        onClicked: clicks++; onActivated: activations++ }
    AppSelectCard { objectName: "card"; title: "Transfer"; width: 300
        property int clicks: 0; property int activations: 0
        onClicked: clicks++; onActivated: activations++ }
    AppDashedCard { objectName: "dashed"; text: "New project"; width: 300
        property int clicks: 0; onClicked: clicks++ }
    AppSegmented { objectName: "seg"; label: "Language"; currentValue: "en"; width: 160
        model: [{ value: "en", text: "EN" }, { value: "it", text: "IT" }] }
    AppButton { objectName: "keyed"; text: "Open"; variant: "accent"; keys: ["\\u21b5"] }
    AppSearchField { objectName: "search"; placeholderText: "Find"; clearLabel: "Clear"; keys: ["/"] }
}
"""
ORDER = ["nav", "card", "dashed", "seg", "keyed", "search"]


def child_named(root: Any, name: str) -> Any:
    for item in walk(root, f"looking for {name!r}"):
        if item.objectName() == name:
            return item
    pytest.fail(f"no item called {name!r}")


def child_titled(root: Any, title: str) -> Any:
    for item in walk(root, f"looking for the title {title!r}"):
        if item.property("title") == title:
            return item
    pytest.fail(f"no item titled {title!r}")


def values(value: Any) -> list[Any]:
    """A QML array property as a Python list."""
    return list(value.toVariant() if hasattr(value, "toVariant") else value)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_tab_visits_the_frame_components_with_a_ring_and_they_are_tall_enough(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(INTERACTIVE, scheme=scheme, height=520)
    for name in ORDER:
        shown.tab()
        assert shown.focus_name() == name
        found = shown.find(name)
        # Cards and rows show the current look (accent border and soft ring); the rest the solid ring.
        if name in ("nav", "card", "dashed"):
            assert shown.selection_ring(found), f"no soft ring on {name}"
            assert not shown.ring_visible(found), f"a solid ring on {name}"
        else:
            assert shown.ring_visible(found), f"no focus ring on {name}"
        assert shown.find(name).property("height") >= TARGET_HEIGHT
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_click_gives_focus_without_a_ring(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(INTERACTIVE, scheme=scheme, height=520)
    for name in ("nav", "card", "dashed", "seg"):
        shown.click(shown.find(name))
        assert shown.focus_name() == name
        assert not shown.ring_visible(shown.find(name)), f"ring after a click on {name}"
        assert not shown.selection_ring(shown.find(name)), (
            f"soft ring after a click on {name}"
        )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_enter_and_space_activate_the_rows_and_cards(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(INTERACTIVE, scheme=scheme, height=520)
    for name in ("nav", "card"):
        shown.tab() if name == "nav" else shown.tab()
        shown.key(Qt.Key.Key_Return)
        assert shown.find(name).property("activations") == 1
        shown.key(Qt.Key.Key_Space)
        assert shown.find(name).property("clicks") == 1
    shown.tab()
    shown.key(Qt.Key.Key_Return)
    shown.key(Qt.Key.Key_Space)
    assert shown.find("dashed").property("clicks") == 2


MENUS = """
Column {
    x: 20; y: 20; spacing: 12
    AppNavItem { objectName: "nav"; title: "Anna Rossi"; initials: "AR"; width: 232; hasMenu: true
        menuLabel: "More"; property int asked: 0; onMenuRequested: where => asked++ }
    AppSelectCard { objectName: "card"; title: "Transfer"; width: 300; hasMenu: true
        menuLabel: "More"; property int asked: 0; onMenuRequested: where => asked++ }
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", ["nav", "card"])
def test_the_menu_is_asked_for_by_the_button_a_right_click_and_two_keys(
    show_window: Callable[..., Any], scheme: str, name: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(MENUS, scheme=scheme)
    item = shown.find(name)
    assert child_named(item, "moreButton").property("opacity") == 0
    shown.hover(item)
    more = child_named(item, "moreButton")
    assert more.property("opacity") == 1
    assert more.property("height") >= TARGET_HEIGHT
    shown.click(more)
    assert item.property("asked") == 1
    shown.click_at(item, Qt.MouseButton.RightButton, across=1 / 3)
    assert item.property("asked") == 2
    item.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.key(Qt.Key.Key_Menu)
    assert item.property("asked") == 3
    shown.key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert item.property("asked") == 4


GRID = """
AppCardGrid {{
    objectName: "grid"; x: 0; y: 0; width: {width}; height: {height}; label: "Projects"
    model: [{{ n: "a" }}, {{ n: "b" }}, {{ n: "c" }}, {{ n: "d" }}, {{ n: "e" }}, {{ n: "f" }}, {{ n: "g" }}]
    delegate: AppSelectCard {{ required property var modelData; title: modelData.n }}
    trailing: AppDashedCard {{ objectName: "trailingCard"; text: "New" }}
    property int edges: 0
    property int activated_index: -1
    property int removed_index: -1
    onLeftEdge: edges++
    onActivated: index => activated_index = index
    onRemoveRequested: index => removed_index = index
}}
"""


def grid_width(columns: int) -> int:
    return (
        2 * GRID_MARGIN
        + columns * TOKENS["cardMinWidth"]
        + (columns - 1) * TOKENS["gridGap"]
    )


def show_grid(
    show_window: Callable[..., Any], scheme: str, columns: int, height: int = 700
) -> Any:
    shown = show_window(
        GRID.format(width=grid_width(columns), height=height),
        scheme=scheme,
        width=grid_width(columns),
        height=height,
    )
    shown.tab()
    assert shown.focus_name() == "grid"
    return shown


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("columns", [2, 3, 4])
def test_the_grid_has_the_columns_that_fit_and_the_arrows_move_in_two_dimensions(
    show_window: Callable[..., Any], scheme: str, columns: int
) -> None:
    from PySide6.QtCore import Qt

    shown = show_grid(show_window, scheme, columns)
    grid = shown.find("grid")
    assert grid.property("columns") == columns
    assert grid.property("count") == 8
    assert grid.property("currentIndex") == 0
    shown.key(Qt.Key.Key_Left)
    assert grid.property("edges") == 1
    assert grid.property("currentIndex") == 0
    shown.key(Qt.Key.Key_Right)
    assert grid.property("currentIndex") == 1
    shown.key(Qt.Key.Key_Down)
    assert grid.property("currentIndex") == 1 + columns
    shown.key(Qt.Key.Key_Up)
    assert grid.property("currentIndex") == 1
    shown.key(Qt.Key.Key_End)
    assert grid.property("currentIndex") == 7
    shown.key(Qt.Key.Key_Right)
    assert grid.property("currentIndex") == 7
    shown.key(Qt.Key.Key_Home)
    assert grid.property("currentIndex") == 0
    assert grid.property("edges") == 1
    shown.key(Qt.Key.Key_Up)
    assert grid.property("currentIndex") == 0
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("columns", [2, 3, 4])
def test_down_from_a_short_last_row_reaches_the_trailing_cell(
    show_window: Callable[..., Any], scheme: str, columns: int
) -> None:
    from PySide6.QtCore import Qt

    shown = show_grid(show_window, scheme, columns)
    grid = shown.find("grid")
    for _ in range(columns - 1):
        shown.key(Qt.Key.Key_Right)
    for _ in range(4):
        shown.key(Qt.Key.Key_Down)
    assert grid.property("currentIndex") == 7
    assert grid.property("count") - 1 == 7  # the trailing cell is the last one


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_grid_activates_removes_and_asks_for_a_menu_on_the_current_card(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_grid(show_window, scheme, 2)
    grid = shown.find("grid")
    shown.key(Qt.Key.Key_Right)
    shown.key(Qt.Key.Key_Return)
    assert grid.property("activated_index") == 1
    shown.key(Qt.Key.Key_Delete)
    assert grid.property("removed_index") == 1
    shown.key(Qt.Key.Key_End)
    shown.key(Qt.Key.Key_Delete)
    assert grid.property("removed_index") == 1  # the trailing cell cannot be removed
    shown.key(Qt.Key.Key_Return)
    assert grid.property("activated_index") == 7


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_grid_scrolls_the_current_card_into_view(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_grid(show_window, scheme, 2, height=300)
    grid = shown.find("grid")
    flick = grid.property("contentItem")
    assert flick.property("contentY") == 0
    shown.key(Qt.Key.Key_End)
    shown.wait_until(lambda: flick.property("contentY") > 0, "the grid did not scroll")
    card = child_named(grid, "trailingCard")
    top = card.mapToItem(grid, 0, 0).y()
    assert 0 <= top and top + card.height() <= grid.height()
    shown.key(Qt.Key.Key_Home)
    shown.wait_until(
        lambda: flick.property("contentY") == 0, "the grid did not scroll back"
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_clicking_a_card_selects_it_and_a_double_click_activates_it(
    show_window: Callable[..., Any], scheme: str
) -> None:

    shown = show_grid(show_window, scheme, 2)
    grid = shown.find("grid")
    card = child_titled(grid, "d")
    shown.click(card)
    assert grid.property("currentIndex") == 3
    assert card.property("selected") is True
    shown.click_at(card, double=True)
    assert grid.property("activated_index") == 3


OVERLAY = """
Item {
    id: stage
    objectName: "stage"
    anchors.fill: parent
    property var picked: []
    property var closes: 0
    Item { id: anchor; objectName: "anchor"; x: 40; y: 40; width: 100; height: 40 }
    AppButton { id: opener; objectName: "opener"; x: 40; y: 200; text: "Open" }
    AppMenu {
        id: menu; objectName: "menu"
        items: [{ id: "open", text: "Open", iconName: "folder-open", keys: ["\\u21b5"] },
                { id: "new", text: "New project inside", iconName: "folder-plus" },
                { separator: true },
                { id: "trash", text: "Move to trash", iconName: "trash-2", danger: true, keys: ["Del"] },
                { note: true, text: "Goes to the trash." }]
        onTriggered: itemId => stage.picked = stage.picked.concat([itemId])
        onClosed: stage.closes++
    }
    function openMenu() { menu.openAt(anchor, Qt.point(0, 40)) }
}
"""


def open_menu(shown: Any) -> Any:
    from PySide6.QtCore import QMetaObject

    shown.find("opener").forceActiveFocus()
    QMetaObject.invokeMethod(shown.find("stage"), "openMenu")
    menu = shown.find("menu")
    shown.wait_until(lambda: menu.property("opened"), "the menu did not open")
    return menu


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_menu_moves_with_the_keys_and_triggers_on_enter(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(OVERLAY, scheme=scheme)
    menu = open_menu(shown)
    assert menu.property("currentIndex") == 0
    shown.key(Qt.Key.Key_Down)
    assert menu.property("currentIndex") == 1
    shown.key(Qt.Key.Key_Down)
    assert menu.property("currentIndex") == 3  # the separator is skipped
    shown.key(Qt.Key.Key_Down)
    assert menu.property("currentIndex") == 3  # and the note, which is no item
    shown.key(Qt.Key.Key_Home)
    assert menu.property("currentIndex") == 0
    shown.key(Qt.Key.Key_End)
    assert menu.property("currentIndex") == 3
    shown.key(Qt.Key.Key_Up)
    assert menu.property("currentIndex") == 1
    shown.key(Qt.Key.Key_Return)
    assert values(shown.find("stage").property("picked")) == ["new"]
    assert not menu.property("opened")
    assert shown.focus_name() == "opener"
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_menu_jumps_by_first_letter_and_closes_on_escape_with_focus_back(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(OVERLAY, scheme=scheme)
    menu = open_menu(shown)
    shown.type("m")
    assert menu.property("currentIndex") == 3
    shown.type("n")
    assert menu.property("currentIndex") == 1
    shown.type("q")
    assert menu.property("currentIndex") == 1
    shown.key(Qt.Key.Key_Escape)
    assert not menu.property("opened")
    assert values(shown.find("stage").property("picked")) == []
    assert shown.focus_name() == "opener"


def find_text(root: Any, text: str) -> Any:
    for item in walk(root, f"looking for the text {text!r}"):
        if item.property("text") == text and item.property("color") is not None:
            return item
    raise AssertionError(f"no text {text!r}")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_danger_item_is_the_only_red_text_and_a_click_outside_closes(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    shown = show_window(OVERLAY, scheme=scheme)
    menu = open_menu(shown)
    content = menu.property("contentItem")
    danger = find_text(content, "Move to trash").property("color")
    other = find_text(content, "Open").property("color")
    assert danger != other
    assert danger.name() == ("#ff9a9a" if scheme == "dark" else "#b42318")
    QTest.mouseClick(
        shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(600, 440),
    )
    shown.wait_until(lambda: not menu.property("opened"), "the menu did not close")
    assert values(shown.find("stage").property("picked")) == []
    assert shown.focus_name() == "opener"


SEGMENTED = """
Column {
    x: 20; y: 20; spacing: 12
    AppButton { objectName: "before"; text: "Before" }
    AppSegmented { objectName: "seg"; label: "Language"; width: 200; currentValue: "en"
        property var chosen: []
        model: [{ value: "en", text: "EN" }, { value: "it", text: "IT" }, { value: "fr", text: "FR" }]
        onActivated: value => chosen = chosen.concat([value]) }
    AppButton { objectName: "after"; text: "After" }
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_segmented_row_is_one_tab_stop_and_chooses_with_left_and_right(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(SEGMENTED, scheme=scheme)
    shown.tab()
    shown.tab()
    assert shown.focus_name() == "seg"
    shown.tab()
    assert shown.focus_name() == "after"
    shown.key(Qt.Key.Key_Backtab)
    assert shown.focus_name() == "seg"
    seg = shown.find("seg")
    shown.key(Qt.Key.Key_Right)
    shown.key(
        Qt.Key.Key_Left
    )  # the caller has not moved the value, so it is still "en"
    assert values(seg.property("chosen")) == ["it"]
    assert seg.property("height") >= TARGET_HEIGHT


FINDER = """
Item {
    id: stage
    objectName: "stage"
    anchors.fill: parent
    property var queries: []
    property int picked: -1
    property int closes: 0
    AppButton { objectName: "opener"; x: 40; y: 40; text: "Open" }
    AppFinder {
        id: finder; objectName: "finder"; placeholderText: "Find anything"
        results: [{ kind: "user", title: "Anna Rossi", initials: "AR", trailing: "user" },
                  { kind: "project", title: "Transfer curves", subtitle: "Anna Rossi", iconName: "folder" },
                  { kind: "command", title: "Settings", iconName: "settings" }]
        hints: [{ keys: ["\\u2191", "\\u2193"], label: "choose" }, { keys: ["\\u21b5"], label: "go" }]
        onQueryChanged: text => stage.queries = stage.queries.concat([text])
        onActivated: index => stage.picked = index
        onClosed: stage.closes++
    }
    function openFinder() { finder.openWith("tra") }
}
"""


def open_finder(shown: Any) -> Any:
    from PySide6.QtCore import QMetaObject

    shown.find("opener").forceActiveFocus()
    QMetaObject.invokeMethod(shown.find("stage"), "openFinder")
    finder = shown.find("finder")
    shown.wait_until(lambda: finder.property("opened"), "the finder did not open")
    shown.wait_until(
        lambda: (
            shown.focus_item() is not None
            and shown.focus_item().property("text") == "tra"
        ),
        "no focus in the field",
    )
    return finder


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_finder_opens_with_the_text_and_the_caret_at_its_end_and_reports_typing(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(FINDER, scheme=scheme, height=600)
    finder = open_finder(shown)
    field = shown.focus_item()
    assert field.property("cursorPosition") == 3
    assert field.property("selectedText") == ""
    shown.type("n")
    assert values(shown.find("stage").property("queries")) == ["tran"]
    assert finder.property("text") == "tran"
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_finder_moves_chooses_with_enter_and_returns_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(FINDER, scheme=scheme, height=600)
    finder = open_finder(shown)
    assert finder.property("currentIndex") == 0
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Down)
    assert finder.property("currentIndex") == 2
    shown.key(Qt.Key.Key_Up)
    assert finder.property("currentIndex") == 1
    shown.key(Qt.Key.Key_Return)
    assert shown.find("stage").property("picked") == 1
    assert not finder.property("opened")
    assert shown.focus_name() == "opener"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_finder_closes_on_escape_and_focus_returns(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(FINDER, scheme=scheme, height=600)
    finder = open_finder(shown)
    shown.key(Qt.Key.Key_Escape)
    assert not finder.property("opened")
    assert shown.find("stage").property("picked") == -1
    assert shown.focus_name() == "opener"


SHADOW = """
property color body: Theme.surfaceCard
Rectangle {
    anchors.fill: parent
    color: Theme.surface
    Rectangle { id: box; x: 100; y: 100; width: 120; height: 60; color: Theme.surfaceCard
        AppShadow { target: parent; radius: 0 } }
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_shadow_is_darker_than_the_canvas_just_outside_and_nothing_inside(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(SHADOW, scheme=scheme)
    image = shown.grab()
    canvas = image.pixelColor(20, 20)
    body = shown.window.property("body")
    for x, y in ((160, 164), (160, 172), (110, 166), (96, 130), (224, 130), (160, 96)):
        edge = image.pixelColor(x, y)
        assert edge.lightness() < canvas.lightness(), f"no shadow at {x},{y}"
    assert image.pixelColor(160, 130).name() == body.name()
    assert image.pixelColor(110, 110).name() == body.name()


BADGES = """
property color accent: Theme.accent
property color accentText: Theme.accentContrast
property color neutral: Theme.badgeFill
property color neutralText: Theme.textSecondary
property color markTile: LogoSpec.tile
property color markDot: LogoSpec.dot
Rectangle {
    anchors.fill: parent
    color: Theme.surface
    AppAvatar { x: 20; y: 20; initials: "AR"; tone: "accent"; size: 48 }
    AppAvatar { x: 100; y: 20; initials: "BV"; size: 48 }
    AppMark { x: 180; y: 20; size: 48 }
}
"""


def has_pixel(image: Any, colour: Any, box: tuple[int, int, int, int]) -> bool:
    x0, y0, x1, y1 = box
    return any(
        image.pixelColor(x, y).name() == colour.name()
        for x in range(x0, x1)
        for y in range(y0, y1)
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_mark_and_the_avatar_are_drawn_in_token_colours(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(BADGES, scheme=scheme)
    image = shown.grab()
    root = shown.window
    assert has_pixel(image, root.property("accent"), (20, 20, 68, 68))
    assert has_pixel(image, root.property("accentText"), (20, 20, 68, 68))
    assert has_pixel(image, root.property("neutral"), (100, 20, 148, 68))
    assert has_pixel(image, root.property("neutralText"), (100, 20, 148, 68))
    # The mark keeps the brand's own colours in both schemes (specs/logo.html, "The palette does
    # not follow light and dark"): the tile and the lit dots come from LogoSpec, not from tokens.
    assert has_pixel(image, root.property("markTile"), (180, 20, 228, 68))
    assert has_pixel(image, root.property("markDot"), (180, 20, 228, 68))


def test_no_qml_file_uses_a_shader_effect() -> None:
    banned = re.compile(
        r"MultiEffect|ShaderEffect|layer\.(effect|enabled)|DropShadow|GaussianBlur|QtQuick\.Effects"
        r"|Qt5Compat|OpacityMask|Glow"
    )
    found = [
        p.name
        for p in QML_DIR.rglob("*.qml")
        if banned.search(p.read_text(encoding="utf-8"))
    ]
    assert found == []


LONGS = {
    "AppNavItem": f'AppNavItem {{ width: 232; title: "{LONG}"; subtitle: "{LONG}"; trailingText: "{LONG}"; initials: "AR"; hasMenu: true }}',
    "AppSelectCard": f'AppSelectCard {{ width: 300; title: "{LONG}"; subtitle: "{LONG}"; iconName: "folder"; tag: "Last used"; leftText: "{LONG}"; rightText: "{LONG}"; hasMenu: true }}',
    "AppUserProjectCard": f'AppUserProjectCard {{ width: 232; initials: "AR"; userName: "{LONG}" }}',
    "AppContentHeader": f'AppContentHeader {{ width: {MIN_WIDTH}; initials: "AR"; crumbs: ["{LONG}", "{LONG}"]; title: "{LONG}"; subtitle: "{LONG}"; AppButton {{ text: "{LONG}"; variant: "accent"; keys: ["\\u21b5"] }} }}',
    "AppStatusLine": f'AppStatusLine {{ width: {MIN_WIDTH}; stateText: "{LONG}"; hints: [{{ keys: ["Ctrl N"], label: "{LONG}" }}, {{ keys: ["Del"], label: "{LONG}" }}] }}',
    "AppDashedCard": f'AppDashedCard {{ width: 300; text: "{LONG}"; keys: ["Ctrl N"] }}',
    "AppSteps": f'AppSteps {{ width: 300; steps: [{{ title: "{LONG}", text: "{LONG}", state: "current" }}] }}',
    "AppSettingRow": f'AppSettingRow {{ width: 400; title: "{LONG}"; note: "{LONG}"; AppButton {{ text: "{LONG}" }} }}',
    "AppNavLabel": f'AppNavLabel {{ width: 232; text: "{LONG}"; actionLabel: "New" }}',
    "AppSegmented": f'AppSegmented {{ width: 200; label: "x"; currentValue: 1; model: [{{ value: 1, text: "{LONG}" }}, {{ value: 2, text: "{LONG}" }}] }}',
    "AppSidebar": f'AppSidebar {{ width: 232; height: 400; name: "{LONG}"; AppNavItem {{ title: "{LONG}"; initials: "AR" }} foot: [AppNavItem {{ small: true; title: "{LONG}"; iconName: "settings" }}] }}',
}


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(LONGS))
def test_long_text_stays_inside_the_frame_components(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    name: str,
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    source = LONGS[name].replace("{", '{ objectName: "subject"; x: 20; y: 20;', 1)
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=500)
    shown.wait_images()
    assert paints_outside(shown.find("subject")) == []
    assert shown.warnings == []


POPUPS = {
    "AppMenu": f'AppMenu {{ objectName: "subject"; items: [{{ id: "a", text: "{LONG}", iconName: "folder", keys: ["Ctrl N"] }}, {{ note: true, text: "{LONG}" }}] }}',
    "AppFinder": f'AppFinder {{ objectName: "subject"; placeholderText: "{LONG}"; results: [{{ title: "{LONG}", subtitle: "{LONG}", trailing: "{LONG}", initials: "AR" }}]; hints: [{{ keys: ["Ctrl N"], label: "{LONG}" }}] }}',
}


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(POPUPS))
def test_long_text_stays_inside_the_menu_and_the_finder(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    name: str,
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    shown = show_window(POPUPS[name], scheme=scheme, width=MIN_WIDTH, height=500)
    popup = shown.find("subject")
    popup.open()
    shown.wait_until(lambda: popup.property("opened"), "the popup did not open")
    shown.wait_images()
    content = popup.property("contentItem")
    assert paints_outside(content) == []
    assert popup.property("width") <= MIN_WIDTH
    assert shown.warnings == []


# --- the font setting reaches every text ----------------------------------------------------------
TEXT_TYPE = re.compile(
    r"(?<![\w.])(Text|TextInput|TextField|TextArea|TextEdit|Label)\s*\{"
)


def blocks(source: str, pattern: re.Pattern[str]) -> list[tuple[int, str]]:
    """(line, body) of every `Type { ... }` the pattern finds, braces matched."""
    found = []
    for match in pattern.finditer(source):
        depth, i = 1, match.end()
        while depth and i < len(source):
            depth += {"{": 1, "}": -1}.get(source[i], 0)
            i += 1
        found.append(
            (source.count("\n", 0, match.start()) + 1, source[match.end() : i])
        )
    return found


FONT_FILES = sorted(
    p
    for folder in ("Controls", "Dev", "Screens")
    for p in (QML_DIR / folder).glob("*.qml")
)


@pytest.mark.parametrize("path", FONT_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_text_item_takes_its_family_from_the_theme(path: Path) -> None:
    # The splash wordmark is the one brand use: it sets the brand font, not the user's family.
    brand = "font.family: LogoSpec.fontFamily" if path.name == "AppSplash.qml" else ""
    for line, body in blocks(path.read_text(encoding="utf-8"), TEXT_TYPE):
        assert (
            "font.family: Theme.fontFamily" in body
            or (brand and brand in body)
            or re.search(r"(?<![\w.])font\s*:", body)
        ), f"{path.name}:{line}: a text without Theme.fontFamily"


def test_the_font_rule_catches_a_text_without_a_family() -> None:
    assert [line for line, _body in blocks('Text { text: "x" }', TEXT_TYPE)] == [1]
    assert blocks("AppLabel { }", TEXT_TYPE) == []


GALLERY_WINDOW = """
property Item overlayItem: loader.Overlay.overlay
function setFamily(family) {{ Theme.fontFamily = family }}
Loader {{
    id: loader
    anchors.fill: parent
    Component.onCompleted: setSource("{url}", {{ openDialog: "{opened}" }})
}}
"""
TEXT_CLASSES = ("QQuickText", "QQuickTextInput", "QQuickTextEdit")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("opened", ["", "both", "menu", "finder"])
def test_switching_the_theme_family_changes_every_text_of_the_gallery_popups_included(
    show_window: Callable[..., Any], opened: str, scheme: str
) -> None:
    from PySide6.QtCore import QMetaObject, Q_ARG

    url = (QML_DIR / "Dev" / "Gallery.qml").as_uri()
    shown = show_window(
        GALLERY_WINDOW.format(url=url, opened=opened),
        scheme=scheme,
        width=1120,
        height=720,
    )
    shown.wait_images()

    def gallery() -> (
        Any
    ):  # found again on each use: a wrapper kept across a wait may be stale
        return next(
            item
            for item in walk(shown.window.contentItem())
            if item.property("ready") is not None
        )

    shown.wait_until(
        lambda: gallery().property("ready") is True,
        "the gallery did not open its popup",
    )
    shown.settle()
    family = "Courier New"
    QMetaObject.invokeMethod(shown.window, "setFamily", Q_ARG("QVariant", family))
    shown.settle()
    texts = [
        item
        for root in (shown.window.contentItem(), shown.window.property("overlayItem"))
        for item in walk(root)
        if any(item.inherits(name) for name in TEXT_CLASSES)
    ]
    assert len(texts) > 20
    wrong = [
        (item.property("text") or "")[:20]
        for item in texts
        if item.property("font").family() != family
    ]
    assert wrong == []


# --- the reference's sizes, the tag and the find field -----------------------------------------------
SIZES = """
Column {
    x: 20; y: 20; spacing: 12; width: 400
    AppButton { objectName: "plain"; text: "Save" }
    AppButton { objectName: "large"; text: "Open"; variant: "accent"; large: true; keys: ["\u21b5"] }
    AppNavItem { objectName: "nav"; title: "Anna"; subtitle: "3 runs"; initials: "AR"; width: 232 }
    AppNavItem { objectName: "small"; title: "New user"; iconName: "plus"; small: true; width: 232 }
    AppSelectCard { objectName: "card"; title: "Transfer"; width: 300 }
    AppLabel { objectName: "title"; text: "Projects"; role: "title" }
    AppLabel { objectName: "cardTitle"; text: "Transfer"; role: "card" }
}
"""


def test_the_sizes_are_the_reference_ones(show_window: Callable[..., Any]) -> None:
    shown = show_window(SIZES, height=600)
    assert shown.find("plain").property("height") == 34
    assert shown.find("large").property("height") == 40
    assert shown.find("nav").property("height") == 52
    assert shown.find("small").property("height") == 34
    assert shown.find("card").property("height") == 120
    assert shown.find("title").property("font").pixelSize() == 28
    assert shown.find("cardTitle").property("font").pixelSize() == 16
    assert shown.warnings == []


TAG_CARD = """
AppSelectCard {{
    objectName: "card"; x: 20; y: 20; width: {width}; hasMenu: true
    title: "{title}"; subtitle: "in Graphene"; tag: "Last used"; leftText: "9 runs"; rightText: "21 May"
}}
"""


def title_and_tag(shown: Any) -> tuple[Any, Any]:
    card = shown.find("card")
    title = next(
        i
        for i in walk(card)
        if i.property("text") == card.property("title")
        and i.property("truncated") is not None
    )
    tag = next(
        i
        for i in walk(card)
        if i.property("text") == "Last used" and i.property("truncated") is not None
    )
    return title, tag


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_tag_follows_the_title_and_never_elides_the_title_gives_way(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    short = show_window(TAG_CARD.format(width=300, title="Transfer"), scheme=scheme)
    title, tag = title_and_tag(short)
    title_right = title.mapToItem(short.find("card"), title.width(), 0).x()
    tag_left = tag.mapToItem(short.find("card"), 0, 0).x()
    assert 0 <= tag_left - title_right <= 20  # on the same line, right after the title
    assert tag.property("truncated") is False
    long = show_window(TAG_CARD.format(width=300, title=LONG), scheme=scheme)
    title, tag = title_and_tag(long)
    assert title.property("truncated") is True
    assert tag.property("truncated") is False
    assert tag.property("contentWidth") <= tag.property("width") + 1
    assert paints_outside(long.find("card")) == []


def test_the_find_field_has_the_reference_width_in_the_gallery(
    show_window: Callable[..., Any],
) -> None:
    url = (QML_DIR / "Dev" / "Gallery.qml").as_uri()
    shown = show_window(
        f'Loader {{ anchors.fill: parent; Component.onCompleted: setSource("{url}") }}',
        width=1120,
        height=720,
    )
    shown.wait_images()
    field = next(
        i
        for i in walk(shown.window.contentItem())
        if i.property("placeholderText") == "Find a project"
        and i.property("clearLabel")
    )
    assert field.property("width") == 320


# --- review fixes: the grid keeps a valid selection, the ring comes back, the states, the chord caps ----
LETTERS = "abcdefghij"
MUTABLE_GRID = """
AppCardGrid {{
    objectName: "grid"; x: 0; y: 0; width: {width}; height: {height}; label: "Projects"; keyRole: "{key}"
    model: "{letters}".split("").map(n => ({{ n: n, k: n }}))
    delegate: AppSelectCard {{ required property var modelData; title: modelData.n }}
    trailing: AppDashedCard {{ objectName: "trailingCard"; text: "New" }}
    emptyItem: Item {{ objectName: "emptyMark" }}
    function setNames(names) {{ model = names.split("").map(n => ({{ n: n, k: n }})) }}
}}
"""


def show_mutable(
    show_window: Callable[..., Any],
    scheme: str,
    letters: str = LETTERS,
    key: str = "",
    columns: int = 2,
    height: int = 700,
) -> Any:
    shown = show_window(
        MUTABLE_GRID.format(
            width=grid_width(columns), height=height, key=key, letters=letters
        ),
        scheme=scheme,
        width=grid_width(columns),
        height=height,
    )
    shown.tab()
    assert shown.focus_name() == "grid"
    return shown


def set_names(shown: Any, names: str) -> None:
    from PySide6.QtCore import Q_ARG, QMetaObject

    QMetaObject.invokeMethod(shown.find("grid"), "setNames", Q_ARG("QVariant", names))
    shown.settle()


def selected_titles(grid: Any) -> list[str]:
    return [
        i.property("title")
        for i in walk(grid)
        if i.property("selected") is True and i.property("title") is not None
    ]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_grid_keeps_a_valid_selection_when_the_model_shrinks_empties_and_regrows(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_mutable(show_window, scheme)
    grid = shown.find("grid")
    shown.key(Qt.Key.Key_End)
    assert grid.property("currentIndex") == 10  # the trailing cell
    set_names(shown, "ab")
    assert grid.property("count") == 3
    assert grid.property("currentIndex") == 2  # still the trailing cell
    assert shown.find("trailingCard").property("selected") is True
    set_names(shown, "abcd")  # the trailing cell stays current while the model grows
    assert grid.property("currentIndex") == 4
    set_names(shown, "")
    assert grid.property("count") == 1
    assert grid.property("currentIndex") == 0
    assert shown.find("trailingCard").property("selected") is True
    assert (
        shown.find("emptyMark") is not None
    )  # the empty state shows with a trailing cell
    shown.key(Qt.Key.Key_Return)
    set_names(shown, "abc")  # a model that was empty selects its first card
    assert grid.property("currentIndex") == 0
    assert selected_titles(grid) == ["a"]
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("key", ["", "k"])
def test_the_grid_selects_the_card_that_takes_the_place_of_a_removed_one(
    show_window: Callable[..., Any], scheme: str, key: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_mutable(show_window, scheme, letters="abcde", key=key)
    grid = shown.find("grid")
    shown.key(Qt.Key.Key_Right)
    shown.key(Qt.Key.Key_Down)  # "d"
    assert selected_titles(grid) == ["d"]
    set_names(shown, "abce")  # "d" itself goes: "e" takes its place
    assert grid.property("currentIndex") == 3
    assert selected_titles(grid) == ["e"]
    set_names(shown, "abc")  # the last card goes: the trailing cell is last
    assert grid.property("currentIndex") == 3
    assert shown.find("trailingCard").property("selected") is True
    set_names(shown, "abcde")
    shown.key(Qt.Key.Key_Home)
    shown.key(Qt.Key.Key_Down)  # "c"
    assert selected_titles(grid) == ["c"]
    set_names(shown, "bcde")  # an earlier card goes
    if key:
        assert grid.property("currentIndex") == 1  # the selection follows "c"
        assert selected_titles(grid) == ["c"]
    else:
        assert grid.property("currentIndex") == 2  # it keeps its index
        assert selected_titles(grid) == ["d"]
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_grid_keeps_the_current_card_in_view_when_a_resize_changes_the_columns(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_mutable(show_window, scheme, columns=2, height=300)
    grid = shown.find("grid")
    flick = grid.property("contentItem")
    shown.key(Qt.Key.Key_End)
    shown.wait_until(lambda: flick.property("contentY") > 0, "the grid did not scroll")
    grid.setProperty("width", grid_width(4))
    shown.wait_until(
        lambda: (
            0
            <= child_named(grid, "trailingCard").mapToItem(grid, 0, 0).y()
            <= grid.height() - 100
        ),
        "the current card left the view after the resize",
    )


def opener_with_ring(shown: Any) -> bool:
    opener = shown.find("opener")
    return opener.property("activeFocus") and opener.property("visualFocus")


DIALOG = """
Item {
    id: stage
    anchors.fill: parent
    AppButton { objectName: "opener"; x: 40; y: 40; text: "Open"; onClicked: dialog.open() }
    AppDialog {
        id: dialog; objectName: "dialog"; title: "Sure?"
        buttons: [AppButton { objectName: "no"; text: "No"; onClicked: dialog.close() },
                  AppButton { objectName: "yes"; text: "Yes"; variant: "accent"; onClicked: dialog.close() }]
        AppLabel { text: "Body" }
    }
}
"""
OUTSIDE = (620, 590)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("how", ["keyboard", "mouse"])
@pytest.mark.parametrize("overlay", ["menu", "finder", "dialog"])
def test_focus_comes_back_with_its_ring_only_when_the_keyboard_was_used(
    show_window: Callable[..., Any], scheme: str, how: str, overlay: str
) -> None:
    from PySide6.QtCore import QMetaObject, QPoint, Qt
    from PySide6.QtTest import QTest

    source = {"menu": OVERLAY, "finder": FINDER, "dialog": DIALOG}[overlay]
    shown = show_window(source, scheme=scheme, height=600)
    name = {"menu": "menu", "finder": "finder", "dialog": "dialog"}[overlay]
    opener = shown.find("opener")
    if how == "keyboard":
        shown.tab()
        assert opener_with_ring(shown)
    else:
        shown.click(opener)
    if overlay == "dialog":  # the button opens it
        if how == "keyboard":
            shown.key(Qt.Key.Key_Return)
    else:
        assert how == "keyboard" or not opener.property("visualFocus")
        QMetaObject.invokeMethod(
            shown.find("stage"), "openMenu" if overlay == "menu" else "openFinder"
        )
    popup = shown.find(name)
    shown.wait_until(lambda: popup.property("opened"), f"the {overlay} did not open")
    if how == "keyboard":
        shown.key(Qt.Key.Key_Escape)
    elif overlay == "dialog":
        shown.click(shown.find("no"))
    else:
        QTest.mouseClick(
            shown.window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(*OUTSIDE),
        )
    shown.wait_until(lambda: not popup.property("opened"), f"the {overlay} stayed open")
    shown.wait_until(
        lambda: opener.property("activeFocus"), "the focus did not come back"
    )
    assert bool(opener.property("visualFocus")) == (how == "keyboard")
    assert shown.ring_visible(opener) == (how == "keyboard")


MANY = (
    "["
    + ", ".join(f'{{ title: "Row {i}", initials: "R{i}" }}' for i in range(10))
    + "]"
)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_finder_scrolls_to_keep_the_current_row_in_view(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(
        FINDER.replace(
            FINDER[FINDER.index("results:") : FINDER.index("hints:")],
            f"results: {MANY}\n        ",
        ),
        scheme=scheme,
        height=600,
    )
    finder = open_finder(shown)

    def view() -> (
        Any
    ):  # found again on each use: a wrapper kept across a key may be stale
        return next(
            i
            for i in walk(finder.property("contentItem"))
            if i.inherits("QQuickListView")
        )

    assert (
        view().property("height") == finder.property("maxRows") * TOKENS["navRowHeight"]
    )
    for _ in range(9):
        shown.key(Qt.Key.Key_Down)
    assert finder.property("currentIndex") == 9
    row = TOKENS["navRowHeight"]
    shown.wait_until(
        lambda: (
            view().property("contentY") <= 9 * row
            and 10 * row <= view().property("contentY") + view().property("height")
        ),
        "the current row is out of view",
    )
    for _ in range(9):
        shown.key(Qt.Key.Key_Up)
    shown.wait_until(
        lambda: view().property("contentY") == 0, "the list did not scroll back"
    )


STATES = """
property color pressedFill: Theme.surfacePressed
property color disabledText: Theme.textDisabled
Column {
    x: 20; y: 20; spacing: 12; width: 400
    AppNavItem { objectName: "nav"; title: "Anna Rossi"; subtitle: "3 runs"; initials: "AR"; width: 232 }
    AppNavItem { objectName: "navOff"; title: "Anna Rossi"; subtitle: "3 runs"; initials: "AR"; width: 232; enabled: false }
    AppSelectCard { objectName: "card"; title: "Transfer"; width: 300 }
    AppSelectCard { objectName: "cardOff"; title: "Transfer"; width: 300; enabled: false }
    AppDashedCard { objectName: "dashed"; text: "New project"; width: 300 }
    AppDashedCard { objectName: "dashedOff"; text: "New project"; width: 300; enabled: false }
}
"""
TITLES = {"nav": "Anna Rossi", "card": "Transfer", "dashed": "New project"}


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(TITLES))
def test_rows_and_cards_have_a_pressed_and_a_disabled_look(
    show_window: Callable[..., Any], scheme: str, name: str
) -> None:
    shown = show_window(STATES, scheme=scheme, height=600)
    window = shown.window
    pressed = window.property("pressedFill").name()
    disabled = window.property("disabledText").name()
    item = shown.find(name)

    def fills(subject: Any) -> list[str]:
        return [
            i.property("color").name()
            for i in walk(subject.property("background"))
            if i.isVisible() and i.property("color") is not None
        ]

    assert find_text(item, TITLES[name]).property("color").name() != disabled
    assert pressed not in fills(item)
    shown.press(item)
    assert item.property("down") is True
    assert pressed in fills(item)
    shown.release(item)
    off = shown.find(name + "Off")
    assert find_text(off, TITLES[name]).property("color").name() == disabled
    shown.press(off)
    assert off.property("down") is False
    assert pressed not in fills(off)
    shown.release(off)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_tag_is_a_pill(show_window: Callable[..., Any], scheme: str) -> None:
    shown = show_window(
        'AppTag { objectName: "tag"; x: 20; y: 20; text: "Last used" }', scheme=scheme
    )
    tag = shown.find("tag")
    assert tag.property("radius") * 2 >= tag.property("height")


def test_one_cap_is_drawn_per_chord(show_window: Callable[..., Any]) -> None:
    shown = show_window(
        'AppKeys { objectName: "keys"; x: 20; y: 20; keys: ["Ctrl U", "\\u21b5"] }'
    )
    keys = shown.find("keys")
    caps = sorted(
        (
            i
            for i in walk(keys)
            if i is not keys
            and i.property("onAccent") is not None
            and i.property("text") is not None
        ),
        key=lambda cap: cap.mapToItem(keys, 0, 0).x(),
    )
    assert [c.property("text") for c in caps] == ["Ctrl U", "↵"]
    single = show_window('AppKey { objectName: "cap"; text: "Ctrl" }')
    assert caps[0].property("width") > single.find("cap").property("width")


ROW_PAIR = """
Column {{
    x: 20; y: 20; spacing: 12; width: 400
    {kind} {{ objectName: "plain"; {props}; width: {width} }}
    {kind} {{ objectName: "menu"; {props}; width: {width}; hasMenu: true; menuLabel: "More" }}
}}
"""
PAIRS = {
    "AppNavItem": (
        232,
        'title: "Anna Rossi"; subtitle: "14 measurements, last 21 May"; initials: "AR"; trailingText: "Today"',
        ["Anna Rossi", "14 measurements, last 21 May"],
    ),
    "AppSelectCard": (
        300,
        'title: "A long enough project name"; subtitle: "Top level, 2 projects inside"; tag: "Last used"; leftText: "12 runs"; rightText: "21 May 2026"',
        ["A long enough project name", "Top level, 2 projects inside"],
    ),
}


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("kind", sorted(PAIRS))
def test_the_more_button_reserves_no_room_and_hides_the_trailing_text_while_shown(
    show_window: Callable[..., Any], scheme: str, kind: str
) -> None:
    width, props, texts = PAIRS[kind]
    shown = show_window(
        ROW_PAIR.format(kind=kind, props=props, width=width), scheme=scheme, height=400
    )
    plain, menu = shown.find("plain"), shown.find("menu")
    for text in texts:
        assert find_text(menu, text).property("width") == find_text(
            plain, text
        ).property("width"), f"the menu button took room from {text!r}"
    more = child_named(menu, "moreButton")
    assert more.property("opacity") == 0
    assert more.property("x") + more.property("width") <= menu.property("width")
    assert more.property("x") > menu.property("width") - 60  # at the right end
    trailing = "Today" if kind == "AppNavItem" else "21 May 2026"
    shown.hover(menu)
    assert more.property("opacity") == 1
    if kind == "AppNavItem":
        assert find_text(menu, trailing).property("opacity") == 0
        assert find_text(plain, trailing).property("opacity") == 1
    assert shown.warnings == []


# The project name in the session card has 148 px beside the badge: the Italian "Curve di trasferimento" is
# about 160 px wide, and any realistic name can be longer, so it elides (its full text is the accessible name).
MEANT_TO_ELIDE = ["Curve di trasferimento"]


def elided_texts(root: Any) -> list[str]:
    return sorted(
        item.property("text")
        for item in walk(root)
        if item.isVisible() and item.property("truncated") is True
    )


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("language", ["en", "it"])
def test_nothing_elides_in_the_gallery_side_bar_and_cards_at_the_default_sizes(
    qapp: Any, show_window: Callable[..., Any], scheme: str, language: str
) -> None:
    from PySide6.QtCore import QCoreApplication, QTranslator

    translator = QTranslator()
    if language == "it":
        assert translator.load(str(QML_DIR.parents[1] / "i18n" / "app_it.qm"))
        QCoreApplication.installTranslator(translator)
    try:
        url = (QML_DIR / "Dev" / "Gallery.qml").as_uri()
        shown = show_window(
            f'Loader {{ anchors.fill: parent; Component.onCompleted: setSource("{url}") }}',
            scheme=scheme,
            width=1120,
            height=720,
        )
        shown.wait_images()
        found = elided_texts(shown.find("frameSidebar")) + elided_texts(
            shown.find("frameGrid")
        )
    finally:
        QCoreApplication.removeTranslator(translator)
    assert [t for t in found if t not in MEANT_TO_ELIDE] == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_current_look_is_the_accent_border_and_the_soft_ring_only_with_the_keyboard(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(INTERACTIVE, scheme=scheme, height=520)
    card = shown.find("card")
    card.setProperty("selected", True)
    shown.settle()
    # Selected, the keyboard elsewhere: accent border, no ring.
    assert not shown.selection_ring(card)
    shown.tab(2)
    assert shown.focus_name() == "card"
    assert shown.selection_ring(card) and not shown.ring_visible(card)
    shown.key(Qt.Key.Key_Tab)
    assert not shown.selection_ring(card)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_grid_never_shows_more_than_four_columns(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_grid(show_window, scheme, 7, height=500)
    assert shown.find("grid").property("columns") == TOKENS["gridMaxColumns"] == 4
    # The cards stretch to fill the row instead of leaving room on the right.
    card = child_titled(shown.find("grid"), "a")
    assert card.property("width") > TOKENS["cardMinWidth"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_status_line_state_text_is_flush_right_whatever_the_hints(
    show_window: Callable[..., Any], scheme: str
) -> None:
    for hints in (
        "[]",
        '[{ keys: ["Del"], label: "trash" }, { keys: ["Esc"], label: "back" }]',
    ):
        shown = show_window(
            f'AppStatusLine {{ objectName: "line"; x: 0; y: 0; width: 960; stateText: "No instruments in use"; hints: {hints} }}',
            scheme=scheme,
            width=960,
            height=100,
        )
        label = next(
            item
            for item in walk(shown.find("line"))
            if item.property("text") == "No instruments in use"
            and item.objectName() != "line"
        )
        right = label.mapToScene(label.boundingRect().topRight()).x()
        # The content padding of the line, on the right.
        assert right == 960 - (TOKENS["space4"] + TOKENS["space1"])


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_action_of_a_message_keeps_its_whole_label(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(
        'AppMessage { objectName: "msg"; x: 20; y: 20; width: 360; tone: "warning"; actionLabel: "Impostazioni"; actionButton.objectName: "act"; text: "The data folder cannot be used right now." }',
        scheme=scheme,
        width=420,
        height=200,
    )
    button = shown.find("act")
    assert button.property("width") >= button.property("implicitWidth")


TALL = """
Item {
    id: stage
    objectName: "stage"
    anchors.fill: parent
    Item { id: anchor; objectName: "anchor"; x: 40; y: 150; width: 100; height: 40 }
    AppButton { id: opener; objectName: "opener"; x: 300; y: 20; text: "Open" }
    AppMenu {
        id: menu; objectName: "menu"
        items: [{ id: "open", text: "Open" },
                { note: true, text: "@NOTE@" },
                { id: "last", text: "Last" }]
    }
    function openMenu() { menu.openAt(anchor, Qt.point(0, 40)) }
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_menu_with_a_long_note_fits_the_window_and_scrolls(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    note = " / ".join(f"File c{i}.py, line {i}, in main" for i in range(60))
    shown = show_window(
        TALL.replace("@NOTE@", note), scheme=scheme, width=480, height=300
    )
    menu = open_menu(shown)
    shown.settle()
    window_height = shown.window.height()
    assert menu.property("y") >= 0
    assert (
        menu.property("y") + menu.property("height") <= window_height
    )  # inside, not past the bottom
    # the rows that do not fit are reached by the keys: the last one is in view
    shown.key(Qt.Key.Key_End)
    shown.settle()
    assert menu.property("currentIndex") == 2
    flick = shown.find("menu").property("contentItem")
    assert flick.property("contentY") > 0
