"""The side bar's brand row: under our own title bar, a margin under the top edge; under the
system's on macOS (28 px bar over our content, traffic lights on the left), right under that bar,
at the same left edge."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPointF

pytest_plugins = ("tests.bridges_support",)

SIDEBAR = """
Item {{ Component.onCompleted: {{ {setup} }} }}
AppSidebar {{ id: bar; objectName: "bar"; width: 232; height: 400; name: "NanoApp"
Item {{ objectName: "first"; Layout.fillWidth: true; Layout.preferredHeight: 20 }} }}
"""
OWN = "Theme.ownFrame = true"
MAC = "Theme.ownFrame = false; Theme.titleInsetTop = 28; Theme.titleInsetLeft = 72"


def _centre_y(shown: Any, name: str) -> float:
    item = shown.find(name)
    return item.mapToScene(QPointF(0, item.height() / 2)).y()


def _top_y(shown: Any, name: str) -> float:
    return shown.find(name).mapToScene(QPointF(0, 0)).y()


def test_under_our_own_title_bar_the_brand_row_is_where_it_was(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(SIDEBAR.format(setup=OWN))
    assert _top_y(shown, "brandRow") == 16
    assert shown.find("brandRow").height() == 32
    assert _centre_y(shown, "brandMark") == 32
    assert _top_y(shown, "first") == 68


def test_under_the_traffic_lights_the_brand_row_starts_at_the_left_edge_below_them(
    show_window: Callable[..., Any],
) -> None:
    own = (
        show_window(SIDEBAR.format(setup=OWN))
        .find("brandMark")
        .mapToScene(QPointF(0, 0))
        .x()
    )
    shown = show_window(SIDEBAR.format(setup=MAC))
    assert shown.find("brandMark").mapToScene(QPointF(0, 0)).x() == own
    assert _top_y(shown, "brandRow") == 28
    assert _centre_y(shown, "brandMark") == 28 + 16


def test_the_body_keeps_its_gap_under_the_brand_row(
    show_window: Callable[..., Any],
) -> None:
    for setup in (OWN, MAC):
        shown = show_window(SIDEBAR.format(setup=setup))
        row_bottom = _top_y(shown, "brandRow") + shown.find("brandRow").height()
        assert _top_y(shown, "first") - row_bottom == 20
