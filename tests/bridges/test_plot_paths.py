"""The line of a PlotFeed in pixels of the plot area, for the Qt Quick Shapes (M7 step 1b, D3)."""

from __future__ import annotations

import math
from typing import Any

import pytest

from nanoapp.plot import CurvesFeed, PlotFeed


def make(width: int = 200, height: int = 100) -> PlotFeed:
    feed = CurvesFeed("x", ["y"]).feed
    feed.xName, feed.xUnit, feed.yName, feed.yUnit = "Vg", "V", "Ids", "A"
    feed.setWidth(width)
    feed.setHeight(height)
    return feed


def points(feed: PlotFeed) -> list[list[tuple[float, float]]]:
    return [[(p.x(), p.y()) for p in run] for run in feed.paths]


def test_the_paths_are_pixels_of_the_plot_area_with_y_down(qapp: Any) -> None:
    feed = make(200, 100)
    feed.append([0.0, 1.0, 2.0], [0.0, 1.0, 0.0])
    feed.flush()
    (run,) = points(feed)
    assert run[0] == pytest.approx((0.0, 100.0))
    assert run[-1] == pytest.approx((200.0, 100.0))
    assert min(y for _, y in run) == pytest.approx(0.0)  # the largest y is the top
    assert all(0.0 <= x <= 200.0 and 0.0 <= y <= 100.0 for x, y in run)


def test_no_points_no_paths_and_clear_empties_them(qapp: Any) -> None:
    feed = make()
    feed.flush()
    assert feed.paths == []
    feed.append([0.0, 1.0], [0.0, 1.0])
    feed.flush()
    assert len(feed.paths) == 1
    feed.clear()
    feed.flush()
    assert feed.paths == []


def test_a_log_axis_is_drawn_in_its_own_space(qapp: Any) -> None:
    feed = make(100, 90)
    feed.append([0.0, 1.0, 2.0], [1e-9, 1e-6, 1e-3])
    feed.logY = True
    feed.flush()
    ys = [y for _, y in points(feed)[0]]
    assert ys == pytest.approx([90.0, 45.0, 0.0])


PLOT = """
    property var feed: null
    AppPlot { objectName: "plot"; x: 0; y: 0; width: 800; height: 500; feed: win.feed }
"""


def test_the_shape_draws_the_line_in_the_curve_colour(
    show_window: Any, qapp: Any
) -> None:
    shown = show_window(PLOT, scheme="light", width=800, height=500)
    feed = make()
    shown.window.setProperty("feed", feed)
    xs = [i / 100 for i in range(101)]
    feed.append(xs, [x * x for x in xs])
    feed.flush()
    shown.wait_images()
    shown.settle()
    picture = shown.grab()
    plot = shown.find("plot")
    colour = plot.property("lines").toVariant()[0]["series"].property("lineColour")
    area = plot.property("area")
    # on y = x * x the middle column's line sits a quarter of the way up the area
    x = int(area.x() + area.width() / 2)
    column = [
        picture.pixelColor(x, y)
        for y in range(int(area.y()), int(area.y() + area.height()))
    ]
    hits = [
        i
        for i, c in enumerate(column)
        if abs(c.red() - colour.red())
        + abs(c.green() - colour.green())
        + abs(c.blue() - colour.blue())
        < 60
    ]
    assert hits, "no pixel of the curve colour in the middle column"
    at = (hits[0] + hits[-1]) / 2 / area.height()
    assert at == pytest.approx(0.75, abs=0.04)
    shown.window.setProperty("feed", None)


def test_the_line_is_thinned_to_device_pixels_but_drawn_in_logical_ones(
    qapp: Any,
) -> None:
    plain, sharp = make(200, 100), make(200, 100)
    sharp.setPixelRatio(2.0)
    for feed in (plain, sharp):
        feed.append(
            [i / 4000 for i in range(4000)], [math.sin(i * 0.37) for i in range(4000)]
        )
        feed.flush()
    (run,) = points(sharp)
    assert len(run) > 1.5 * len(points(plain)[0])  # the finer line
    assert all(0.0 <= x <= 200.0 and 0.0 <= y <= 100.0 for x, y in run)
    assert run[-1][0] == pytest.approx(200.0, abs=0.5)  # logical width, not 400
