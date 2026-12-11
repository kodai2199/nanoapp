"""The window's own title bar (specs/title_bar.html): the window buttons, the drag area, the
resize handles, the insets, and the app window's flags. Off-screen, on Linux: our frame."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QUrl
from PySide6.QtQml import QQmlComponent, qmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from tests.item_walk import walk
from tests.screens.test_leaving_screen import going, run_of, shown_sheet
from tests.experiments_screen_support import Make

pytest_plugins = ("tests.bridges_support", "tests.experiments_screen_support")

# macOS keeps the system's title bar over our content (traffic lights; specs/title_bar.html):
# no frame, no window buttons, no drag area of ours; the left of the top band is kept free instead.
ON_MAC = sys.platform == "darwin"
OWN_FRAME = "Item { Component.onCompleted: Theme.ownFrame = true }"


def _visibility(window: Any) -> Any:
    return window.visibility()


# --- AppWindowButtons ----------------------------------------------------------------------


def test_the_buttons_minimize_maximize_and_restore_their_window(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(f"{OWN_FRAME}\nAppWindowButtons {{ x: 400 }}")
    window = shown.window
    shown.click(shown.find("windowMaximize"))
    shown.wait_until(
        lambda: _visibility(window) == window.Visibility.Maximized,
        "the window to maximize",
    )
    assert shown.find("windowMaximize").property("label") == "Restore"
    shown.click(shown.find("windowMaximize"))
    shown.wait_until(
        lambda: _visibility(window) == window.Visibility.Windowed,
        "the window to restore",
    )
    assert shown.find("windowMaximize").property("label") == "Maximize"
    shown.click(shown.find("windowMinimize"))
    shown.wait_until(
        lambda: _visibility(window) == window.Visibility.Minimized,
        "the window to minimize",
    )


def test_the_close_button_closes_its_window(show_window: Callable[..., Any]) -> None:
    shown = show_window(f"{OWN_FRAME}\nAppWindowButtons {{ x: 400 }}")
    shown.click(shown.find("windowClose"))
    shown.wait_until(lambda: not shown.window.isVisible(), "the window to close")


def test_the_buttons_are_in_order_with_names_and_icons(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(f'{OWN_FRAME}\nAppWindowButtons {{ objectName: "bar" }}')
    bar = shown.find("bar")
    names = ["windowMinimize", "windowMaximize", "windowClose"]
    xs = [shown.find(name).x() for name in names]
    assert xs == sorted(xs) and len(set(xs)) == 3
    assert [shown.find(name).property("label") for name in names] == [
        "Minimize",
        "Maximize",
        "Close",
    ]
    assert [shown.find(name).property("iconName") for name in names] == [
        "window-minimize",
        "window-maximize",
        "window-close",
    ]
    assert all(shown.find(name).width() == 46 for name in names)
    assert bar.width() == 46 * 3
    # none of them takes part in the Tab order
    assert not any(shown.find(name).property("focusPolicy") for name in names)


def test_the_glyphs_keep_their_size_in_the_wide_buttons(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(f'{OWN_FRAME}\nAppWindowButtons {{ objectName: "bar" }}')
    for name in ("windowMinimize", "windowMaximize", "windowClose"):
        glyph = shown.find(name).property("contentItem").childItems()[0]
        assert (glyph.width(), glyph.height()) == (10, 10)


def test_the_close_button_turns_to_the_danger_fill_when_hovered(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(f"{OWN_FRAME}\nAppWindowButtons {{ x: 400 }}")
    shown.wait_images()
    quiet = shown.grab().pixelColor(QPoint(400 + 46 * 2 + 2, 2))
    shown.hover(shown.find("windowClose"))
    shown.wait_images()
    hot = shown.grab().pixelColor(QPoint(400 + 46 * 2 + 2, 2))
    assert hot != quiet
    assert hot.red() > hot.green() + 50  # danger red


# --- AppDragArea ---------------------------------------------------------------------------

AREA = """
AppDragArea { id: area; objectName: "area"; anchors.fill: parent;
    property int moves: 0; property int toggles: 0
    onMoveRequested: moves++; onToggleRequested: toggles++ }
"""


def _drag(shown: Any, item: Any) -> None:
    start = shown.centre(item)
    QTest.mousePress(
        shown.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
    )
    for step in range(1, 6):
        QTest.mouseMove(shown.window, start + QPoint(step * 8, 0))
    QTest.mouseRelease(
        shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start + QPoint(40, 0),
    )
    shown.settle()


def test_the_drag_area_does_nothing_without_our_frame(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(AREA)
    area = shown.find("area")
    _drag(shown, area)
    shown.click_at(area, double=True)
    assert (area.property("moves"), area.property("toggles")) == (0, 0)
    assert area.property("enabled") is False


def test_the_drag_area_moves_and_toggles_the_window_with_our_frame(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(AREA + OWN_FRAME)
    area = shown.find("area")
    assert area.property("enabled") is True
    _drag(shown, area)
    assert area.property("moves") == 1
    shown.click_at(area, double=True)
    shown.wait_until(
        lambda: _visibility(shown.window) == shown.window.Visibility.Maximized,
        "a double click to maximize",
    )
    assert area.property("toggles") == 1
    shown.click_at(area, double=True)
    shown.wait_until(
        lambda: _visibility(shown.window) == shown.window.Visibility.Windowed,
        "a second double click to restore",
    )


def test_a_control_over_the_drag_area_keeps_its_clicks(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        AREA
        + OWN_FRAME
        + '\nAppButton { objectName: "over"; text: "Go"; x: 40; y: 40'
        + "; property int clicks: 0; onClicked: clicks++ }"
    )
    area = shown.find("area")
    button = shown.find("over")
    shown.click_at(button)
    _drag(shown, button)
    assert button.property("clicks") == 1
    assert area.property("moves") == 0


# --- AppResizeFrame ------------------------------------------------------------------------

HANDLES = {
    "resizeTop": (Qt.CursorShape.SizeVerCursor, "TopEdge"),
    "resizeBottom": (Qt.CursorShape.SizeVerCursor, "BottomEdge"),
    "resizeLeft": (Qt.CursorShape.SizeHorCursor, "LeftEdge"),
    "resizeRight": (Qt.CursorShape.SizeHorCursor, "RightEdge"),
    "resizeTopLeft": (Qt.CursorShape.SizeFDiagCursor, "TopEdge|LeftEdge"),
    "resizeBottomRight": (Qt.CursorShape.SizeFDiagCursor, "BottomEdge|RightEdge"),
    "resizeBottomLeft": (Qt.CursorShape.SizeBDiagCursor, "BottomEdge|LeftEdge"),
}


def test_the_handles_sit_round_the_window_with_their_cursors(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        "Item { Component.onCompleted: { Theme.ownFrame = true; Theme.titleInsetRight = 138 } }\n"
        "AppResizeFrame { }",
        width=600,
        height=400,
    )
    for name, (cursor, _wanted) in HANDLES.items():
        handle = shown.find(name)
        assert handle.property("cursorShape") == cursor, name
        assert handle.isVisible(), name
        size = (handle.width(), handle.height())
        corner = sum(word in name for word in ("Top", "Bottom", "Left", "Right")) == 2
        assert size == (12, 12) if corner else min(size) == 6, name
    # every one is inside the window, and the four edges meet the corners
    rect = QRectF(0, 0, 600, 400)
    for name in HANDLES:
        handle = shown.find(name)
        assert rect.contains(
            handle.mapRectToScene(QRectF(0, 0, handle.width(), handle.height()))
        ), name
    top = shown.find("resizeTop")
    left_corner = shown.find("resizeTopLeft")
    assert top.x() == left_corner.width()
    # the top strip stops short of the window buttons, the right strip starts below them
    # and there is no top-right corner: Close closes from every point
    assert top.x() + top.width() == 600 - 138
    assert shown.find("resizeRight").y() == 40
    assert shown.window.findChild(QObject, "resizeTopRight") is None


def test_the_handles_are_gone_without_our_frame_and_when_maximized(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window('AppResizeFrame { objectName: "frame" }')
    assert not shown.find("resizeTop").isVisible()
    shown = show_window(f'{OWN_FRAME}\nAppResizeFrame {{ objectName: "frame2" }}')
    assert shown.find("resizeTop").isVisible()
    shown.window.showMaximized()
    shown.wait_until(
        lambda: not shown.find("resizeTop").isVisible(), "the handles to go"
    )


# --- the insets ----------------------------------------------------------------------------


def test_the_header_keeps_its_crumbs_and_action_clear_of_the_buttons(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        """Item { Component.onCompleted: { Theme.ownFrame = true; Theme.titleInsetRight = 138 } }
        AppWindowButtons { objectName: "bar"; x: win.width - width; z: 5 }
        AppContentHeader { objectName: "head"; x: 32; y: Theme.contentPadding; width: win.width - 64
            crumbs: ["A very long crumb that would run on and on under the window buttons",
                     "and one more"]
            title: "Projects"; subtitle: "4 projects"
            AppButton { objectName: "action"; text: "Open"; large: true } }""",
        width=700,
    )
    shown.settle()
    bar = shown.find("bar")
    zone = QRectF(bar.x(), 0, bar.width(), bar.height())
    action = shown.find("action")
    box = action.mapRectToScene(QRectF(0, 0, action.width(), action.height()))
    assert not zone.intersects(box)
    labels = [
        item
        for item in walk(shown.window.contentItem(), "the crumbs")
        if item.property("text")
        in (
            "A very long crumb that would run on and on under the window buttons",
            "and one more",
        )
    ]
    assert labels
    for label in labels:
        right = label.mapToScene(QPointF(label.width(), 0)).x()
        assert right <= bar.x(), label.property("text")


def test_the_insets_are_zero_by_default_and_the_window_binds_them(
    start_app: Any, tmp_path: Any
) -> None:
    shown = start_app(tmp_path)
    window = shown.running.window
    assert window.property("ownFrame") is (not ON_MAC)
    buttons = shown.find("windowButtons")
    assert buttons.isVisible() is (not ON_MAC) and buttons.width() == 46 * 3
    component = QQmlComponent(qmlEngine(window))
    component.setData(
        b"import QtQml\nimport NanoApp.Theme\n"
        b"QtObject { property int right: Theme.titleInsetRight\n"
        b"property int left: Theme.titleInsetLeft; property bool own: Theme.ownFrame }",
        QUrl("probe.qml"),
    )
    probe = component.create()
    assert probe is not None, component.errorString()
    assert probe.property("right") == (0 if ON_MAC else buttons.width())
    assert probe.property("left") == (72 if ON_MAC else 0)
    assert probe.property("own") is (not ON_MAC)


def test_the_app_window_is_frameless_on_linux(start_app: Any, tmp_path: Any) -> None:
    shown = start_app(tmp_path)
    flags = shown.running.window.flags()
    if ON_MAC:
        assert not flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.ExpandedClientAreaHint
        assert flags & Qt.WindowType.NoTitleBarBackgroundHint
    else:
        assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.Window


# --- the close path ------------------------------------------------------------------------


def test_the_close_button_still_goes_through_the_run_gate(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "running")
    if ON_MAC:  # the system's close button does just this
        screen.shown.window.close()
    else:
        screen.shown.click(screen.shown.find("windowClose"))
    shown_sheet(screen)
    assert run_of(screen).leaving == "asking"
    assert screen.shown.window.isVisible()


# --- nothing under the buttons -------------------------------------------------------------

TRAFFIC_LIGHTS = 72
MOUSE = ("QQuickMouseArea", "QQuickAbstractButton")


def _under_buttons(screen: Any) -> list[str]:
    shown = screen.shown
    shown.settle()
    shown.window.grabWindow()
    bar = shown.find("windowButtons")
    zone = bar.mapRectToScene(QRectF(0, 0, bar.width(), bar.height()))
    if ON_MAC:  # the traffic lights, at the top left
        zone = QRectF(0, 0, TRAFFIC_LIGHTS, bar.height())
    found: list[str] = []
    for item in walk(shown.window.contentItem(), "the controls under the buttons"):
        if not any(item.inherits(kind) for kind in MOUSE):
            continue
        if not (item.isVisible() and item.isEnabled()) or item.width() < 1:
            continue
        if item.metaObject().indexOfSignal("moveRequested()") >= 0:
            continue  # a drag area lies under the buttons on purpose
        names, up = [], item
        while up is not None:
            names.append(up.objectName())
            up = up.parentItem()
        if {"windowButtons", "resizeTop", "resizeRight"} & set(names):
            continue
        box = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
        if zone.intersects(box):
            found.append(next((n for n in names if n), type(item).__name__))
    return found


@pytest.mark.parametrize("state", ["form", "running"])
@pytest.mark.parametrize("section", ["bench", "experiments", "runs"])
def test_no_control_sits_under_the_buttons(
    experiments_screen: Make, section: str, state: str
) -> None:
    screen = experiments_screen(
        section=section if section != "runs" else None, state=state
    )
    screen.seams.replay()
    if section == "runs":
        screen.key(Qt.Key.Key_3)
    screen.shown.settle()
    assert _under_buttons(screen) == []
    assert isinstance(screen.shown.window.contentItem(), QQuickItem)


# --- the drag areas of the app ---------------------------------------------------------------


@pytest.mark.skipif(ON_MAC, reason="the system's title bar does it")
def test_a_double_click_on_the_side_bar_brand_row_maximizes_the_window(
    start_app: Any, tmp_path: Any
) -> None:
    shown = start_app(tmp_path)
    window = shown.running.window
    QTest.mouseDClick(
        window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(200, 28),
    )
    shown.wait_until(
        lambda: window.visibility() == window.Visibility.Maximized,
        "the window to maximize",
    )


def test_a_click_on_the_corner_of_the_close_button_closes(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        "Item { Component.onCompleted: { Theme.ownFrame = true; Theme.titleInsetRight = 138 } }\n"
        "AppResizeFrame { z: 1 }\n"
        "AppWindowButtons { x: win.width - width }",
        width=600,
        height=400,
    )
    QTest.mouseClick(
        shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(599, 0),
    )
    shown.wait_until(lambda: not shown.window.isVisible(), "the window to close")
