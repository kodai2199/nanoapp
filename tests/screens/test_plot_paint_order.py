"""The plot's grid and axes are drawn behind its curves and marks, and a mark on the edge of the plot
area shows whole: with the grid and axes hidden, the pixels of the curve are the same but for a
little blending into what lies below (a grid line over the curve shows as a break in it)."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QPointF

from nanoapp.plot import CurvesFeed
from tests.screens.test_plot_curves import PLOT, give

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def off(a: Any, b: Any) -> int:
    return max(abs(x - y) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))


@pytest.mark.parametrize("scheme", ("light", "dark"))
def test_curves_and_marks_are_drawn_over_the_grid_and_axes(
    show_window: Any, scheme: str
) -> None:
    # from the corner of the axes, flat along the y = 6 grid line, to the top right corner
    bundle = CurvesFeed("vg", ["ids"], None, units={"vg": "V", "ids": "A"})
    points = [(0, 0), (2, 6), (8, 6), (10, 10)]
    bundle.append_rows([{"vg": float(x), "ids": y} for x, y in points])
    shown = show_window(PLOT, scheme=scheme, width=800, height=500)
    give(shown, bundle)
    area = shown.find("plot").property("area")
    colour = bundle.series()[0]["feed"]._series.property("lineColour")
    with_grid = shown.grab()
    shown.find("yTitle").parentItem().setVisible(False)
    shown.settle()
    without = shown.grab()

    def at(across: float, down: float, dx: int = 0, dy: int = 0) -> tuple[int, int]:
        spot = QPointF(
            area.x() + area.width() * across, area.y() + area.height() * down
        )
        p = shown.find("plot").mapToScene(spot).toPoint()
        return p.x() + dx, p.y() + dy

    for percent in range(25, 76):  # the flat stretch and the pixels beside it
        for dy in (-1, 0, 1):
            spot = at(percent / 100, 0.4, 0, dy)
            assert off(with_grid.pixelColor(*spot), without.pixelColor(*spot)) < 24, (
                spot
            )
    for across, down, dx, dy in [
        (0, 1, 0, 0),
        (0, 1, -1, 0),
        (0, 1, 0, 1),
        (1, 0, 1, 0),
        (1, 0, 0, -1),
    ]:
        spot = at(
            across, down, dx, dy
        )  # the corner marks, on both axis lines and beyond them
        assert off(with_grid.pixelColor(*spot), colour) < 40, spot
