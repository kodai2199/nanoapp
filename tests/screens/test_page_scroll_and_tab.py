"""What the pages of the window share: the scroll that shows a control, and Tab leaving by both ends."""

from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtCore import QMetaObject, Qt

SCROLLER = """
AppScroller {
    objectName: "scroller"; width: 200; height: 100; contentHeight: 400
    function show(name: string): void {
        reveal(name === "outside" ? outside : name === "low" ? low : high, 10)
    }
    function showLow(): void { show("low") }
    function showHigh(): void { show("high") }
    function showOutside(): void { show("outside") }
    Rectangle { id: high; y: 50; width: 20; height: 20 }
    Rectangle { id: low; y: 200; width: 20; height: 20 }
}
Item { id: outside; y: 300; width: 20; height: 20 }
"""


def test_the_scroll_shows_a_control_with_the_margin_around_it(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(SCROLLER)
    scroller = shown.find("scroller")
    for ask, y in (
        ("showLow", 130),  # its bottom, 220, and the margin end the view
        ("showLow", 130),  # in sight already: nothing moves
        ("showHigh", 40),  # its top and the margin begin the view
        ("showOutside", 40),  # not of the content
    ):
        QMetaObject.invokeMethod(scroller, ask)
        assert scroller.property("contentY") == y, ask


PAGE = """
Item {
    width: 300; height: 200
    AppButton { id: before; objectName: "before"; text: "Before" }
    AppButton { x: 150; text: "Nearer before" }
    ScreenPage {
        y: 50; width: 300; height: 50
        prevItem: before; nextItem: after
        Item { objectName: "off"; focus: true }
    }
    AppButton { y: 100; text: "Nearer after" }
    AppButton { id: after; objectName: "after"; y: 150; text: "After" }
}
"""


@pytest.mark.parametrize(
    ("key", "name"), [(Qt.Key.Key_Tab, "after"), (Qt.Key.Key_Backtab, "before")]
)
def test_tab_leaves_a_page_whose_focused_control_cannot_answer_it(
    show_window: Callable[..., Any], key: Qt.Key, name: str
) -> None:
    """The control was switched off under the focus: the page itself hears the key."""
    shown = show_window(PAGE)
    shown.find("off").forceActiveFocus()
    shown.key(key)
    assert shown.find(name).property("activeFocus") is True
    assert shown.warnings == []
