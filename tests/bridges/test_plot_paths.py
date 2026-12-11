"""The line of a PlotFeed in pixels of the plot area, for the Qt Quick Shapes (M7 step 1b, D3)."""

from __future__ import annotations

import math
import time
from typing import Any

import pytest

from nanoapp.plot import PlotFeed


def make(width: int = 200, height: int = 100) -> PlotFeed:
    feed = PlotFeed()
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


def test_a_new_size_redraws_the_paths(qapp: Any) -> None:
    feed = make(200, 100)
    feed.append([0.0, 1.0], [0.0, 1.0])
    feed.flush()
    feed.setWidth(300)
    feed.setHeight(50)
    feed.flush()
    run = points(feed)[0]
    assert run[-1] == pytest.approx((300.0, 0.0)) and run[0] == pytest.approx(
        (0.0, 50.0)
    )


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


def test_the_line_breaks_at_a_point_that_is_not_a_number(qapp: Any) -> None:
    feed = make(100, 100)
    feed.append([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 0.5, 0.0])
    feed.flush()
    feed._line = ([0.0, 1.0, math.nan, 2.0, 3.0], [0.0, 1.0, 5.0, 0.5, 0.0])
    runs = feed._pixel_paths((0.0, 3.0), (0.0, 1.0))
    assert [len(run) for run in runs] == [2, 2]


def test_a_flush_of_100000_points_on_a_1000_pixel_plot_takes_under_50_ms(
    qapp: Any,
) -> None:
    n = 100_000
    feed = make(1000, 500)
    feed.append(
        [i / n for i in range(n)],
        [math.sin(i / 4000) * (1 + i % 7 / 50) for i in range(n)],
    )
    best = math.inf
    for _ in range(
        3
    ):  # CPU time of the whole re-thin and re-draw: a busy machine does not fail it
        feed._thinner = None
        began = time.process_time()
        feed.flush()
        best = min(best, (time.process_time() - began) * 1000)
    assert feed.count == n and 1500 <= sum(map(len, feed.paths)) <= 2100
    assert best < 50, best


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


def dense(feed: PlotFeed, n: int = 4000) -> None:
    feed.append([i / n for i in range(n)], [math.sin(i * 0.37) for i in range(n)])
    feed.flush()


def test_the_line_is_thinned_to_device_pixels_but_drawn_in_logical_ones(
    qapp: Any,
) -> None:
    plain, sharp = make(200, 100), make(200, 100)
    sharp.setPixelRatio(2.0)
    dense(plain)
    dense(sharp)
    assert plain._thinner.columns == 200 and sharp._thinner.columns == 400
    assert len(sharp._line[0]) > 1.5 * len(plain._line[0])  # the finer line
    runs = points(sharp)
    assert len(runs) == 1
    assert all(0.0 <= x <= 200.0 and 0.0 <= y <= 100.0 for x, y in runs[0])
    assert runs[0][-1][0] == pytest.approx(200.0, abs=0.5)  # the logical width, not 400


def test_a_change_of_screen_ratio_redraws_the_line(qapp: Any) -> None:
    feed = make(200, 100)
    dense(feed)
    before = len(feed._line[0])
    feed.setPixelRatio(1.5)
    feed.flush()
    assert feed._thinner.columns == 300 and len(feed._line[0]) > before
    feed.setPixelRatio(0.5)  # below one device pixel per pixel is no screen
    feed.flush()
    assert feed._thinner.columns == 200
