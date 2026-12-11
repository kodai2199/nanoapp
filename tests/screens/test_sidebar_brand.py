"""The side bar's brand row: level with the system's traffic lights on macOS (28 px bar over our
content), as it always was under our own title bar."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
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


def test_under_the_traffic_lights_the_mark_is_level_with_them(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(SIDEBAR.format(setup=MAC))
    assert _centre_y(shown, "brandMark") == pytest.approx(14, abs=1)
    assert _centre_y(shown, "brandRow") == pytest.approx(14, abs=1)
    # the name shares the mark's centre, and clears the traffic lights
    assert shown.find("brandMark").mapToScene(QPointF(0, 0)).x() >= 72


def test_the_body_of_the_side_bar_does_not_move_with_the_title_bar(
    show_window: Callable[..., Any],
) -> None:
    assert _top_y(show_window(SIDEBAR.format(setup=MAC)), "first") == 68
