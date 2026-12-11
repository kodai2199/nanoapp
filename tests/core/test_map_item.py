"""The map as a picture: `MapItem` paints cells, the colour bar and axes are worked out (M6.4 step 8a)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtGui import QColor, QImage, QPainter

from nanoapp import mapitem
from nanoapp.mapfeed import MapFeed
from nanoapp.mapitem import (
    DIVERGING,
    EMPTY,
    OFF,
    VIRIDIS,
    MapItem,
    axis_ticks,
    axis_title,
    bar_ticks,
    _picks,
    colour_at,
    empty_colour,
    off_colour,
)

THEME = Path(mapitem.__file__).parent / "qml" / "NanoApp" / "Theme" / "Theme.qml"


def fill(feed: MapFeed, cells: list[tuple[float, float, float]]) -> None:
    feed.append([c[0] for c in cells], [c[1] for c in cells], [c[2] for c in cells])


def pixel(image: QImage, column: int, row: int) -> tuple[int, int, int]:
    """The colour of a cell: row 0 (the lowest y) is the bottom line of the picture."""
    c = QColor(image.pixel(column, image.height() - 1 - row))
    return c.red(), c.green(), c.blue()


def item_of(feed: MapFeed, dark: bool = False) -> MapItem:
    item = MapItem()
    item.dark = dark
    item.feed = feed
    return item


def painted(item: MapItem, width: int, height: int) -> QImage:
    """What `paint` draws on a surface of `width` by `height`."""
    item.setWidth(width)
    item.setHeight(height)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    item.paint(painter)
    painter.end()
    return image


def rgb(image: QImage, x: int, y: int) -> tuple[int, int, int]:
    c = QColor(image.pixel(x, y))
    return c.red(), c.green(), c.blue()


def distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return max(abs(p - q) for p, q in zip(a, b))


# --- the colours -----------------------------------------------------------------------------


def test_the_colour_scales_run_from_their_first_to_their_last_stop() -> None:
    assert colour_at("linear", 0.0) == (0x44, 0x01, 0x54)
    assert colour_at("linear", 1.0) == (0xFD, 0xE7, 0x25)
    assert colour_at("log", 0.5) == colour_at("linear", 0.5)  # one gradient for both
    assert colour_at("symmetric", 0.0) == (0x1F, 0x4E, 0x9C)
    assert colour_at("symmetric", 0.5) == (0xDC, 0xDA, 0xD4)
    assert colour_at("symmetric", 1.0) == (0xA8, 0x20, 0x1A)
    assert colour_at("linear", -3.0) == colour_at("linear", 0.0)  # clamped
    assert colour_at("linear", 3.0) == colour_at("linear", 1.0)
    assert len(VIRIDIS) == 9 and len(DIVERGING) == 5


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("scale", ["linear", "symmetric"])
def test_an_empty_or_off_cell_is_unlike_any_colour_of_the_scale(
    scale: str, dark: bool
) -> None:
    empty, off = empty_colour(dark), off_colour(dark)
    assert distance(empty, off) >= 30
    for i in range(101):
        z = colour_at(scale, i / 100)
        assert distance(z, empty) >= 30, (i, z, empty)
        if (
            scale == "linear"
        ):  # a cell is off only on a log scale, which shares the gradient
            assert distance(z, off) >= 30, (i, z, off)


def test_the_empty_colour_is_the_themes_sunken_surface() -> None:
    text = THEME.read_text(encoding="utf-8")
    found = re.search(r'surfaceSunken: dark \? "(#\w+)" : "(#\w+)"', text)
    assert found
    assert (found.group(2), found.group(1)) == (EMPTY[False], EMPTY[True])


# --- cells at the right pixels -----------------------------------------------------------------


def test_cells_are_pixels_of_the_image_and_the_rest_is_empty(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 1.0, 2.0], [0.0, 1.0])
    fill(feed, [(0.0, 0.0, 0.0), (2.0, 0.0, 10.0), (1.0, 1.0, 5.0)])
    item = item_of(feed)
    image = item.image()
    assert (image.width(), image.height()) == (3, 2)
    assert pixel(image, 0, 0) == colour_at("linear", 0.0)
    assert pixel(image, 2, 0) == colour_at("linear", 1.0)
    assert pixel(image, 1, 1) == colour_at("linear", 0.5)
    assert pixel(image, 1, 0) == empty_colour(False)  # nothing yet
    assert pixel(image, 0, 1) == empty_colour(False)
    assert pixel(image, 2, 1) == empty_colour(False)


def test_a_serpentine_fill_lands_cell_by_cell(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 1.0, 2.0], [0.0, 1.0, 2.0])
    n = 0
    for row in range(
        2
    ):  # two rows done: the first left to right, the second right to left
        columns = [0, 1, 2] if row % 2 == 0 else [2, 1, 0]
        for column in columns:
            fill(feed, [(float(column), float(row), float(n))])
            n += 1
    image = item_of(feed).image()
    assert [pixel(image, c, 0) for c in range(3)] == [
        colour_at("linear", v / 5) for v in (0, 1, 2)
    ]
    assert [pixel(image, c, 1) for c in range(3)] == [
        colour_at("linear", v / 5) for v in (5, 4, 3)
    ]
    assert all(pixel(image, c, 2) == empty_colour(False) for c in range(3))


def test_painting_scales_cells_without_smoothing(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 1.0], [0.0, 1.0])
    fill(feed, [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0)])
    shown = painted(item_of(feed), 40, 20)
    low, high = colour_at("linear", 0.0), colour_at("linear", 1.0)
    assert rgb(shown, 2, 17) == low and rgb(shown, 19, 10) == low  # bottom left cell
    assert rgb(shown, 20, 9) == high and rgb(shown, 39, 0) == high  # top right cell
    assert rgb(shown, 5, 3) == empty_colour(False)  # top left: nothing yet
    colours = {shown.pixel(x, y) for x in range(40) for y in range(20)}
    assert len(colours) == 3  # three colours, no blending at the edges


def test_no_cells_is_the_empty_colour_everywhere(qapp: Any) -> None:
    shown = painted(
        item_of(MapFeed()),
        30,
        20,
    )
    assert {shown.pixel(x, y) for x in range(30) for y in range(20)} == {
        QColor(*empty_colour(False)).rgb()
    }


def test_the_dark_theme_has_its_own_empty_and_off_colours(qapp: Any) -> None:
    feed = MapFeed("log", [0.0, 1.0], [0.0])
    fill(feed, [(0.0, 0.0, -1.0)])  # not positive: nothing the scale can show
    light, dark = item_of(feed).image(), item_of(feed, dark=True).image()
    assert pixel(light, 0, 0) == off_colour(False)
    assert pixel(dark, 0, 0) == off_colour(True)
    assert pixel(light, 1, 0) == empty_colour(False)
    assert pixel(dark, 1, 0) == empty_colour(True)
    assert off_colour(False) != empty_colour(False) and OFF != EMPTY


def test_the_three_scales_colour_a_known_value(qapp: Any) -> None:
    cells = [(0.0, 0.0, -4.0), (1.0, 0.0, 1.0), (2.0, 0.0, 100.0), (3.0, 0.0, 4.0)]
    shown = {}
    for scale in ("linear", "log", "symmetric"):
        feed = MapFeed(scale, [0.0, 1.0, 2.0, 3.0], [0.0])
        fill(feed, cells)
        shown[scale] = item_of(feed).image()
    # linear: -4..100, so 1 is at 5/104
    assert pixel(shown["linear"], 1, 0) == colour_at("linear", 5 / 104)
    # log: 1..100 (the negative cell is off), so 4 is at log10(4)/2
    assert pixel(shown["log"], 3, 0) == colour_at("log", 0.30103)
    assert pixel(shown["log"], 0, 0) == off_colour(False)
    # symmetric: +-100, so 0 would be the middle and -4 a little under it
    assert pixel(shown["symmetric"], 0, 0) == colour_at(
        "symmetric", round(0.48 * 255) / 255
    )
    assert pixel(shown["symmetric"], 2, 0) == colour_at("symmetric", 1.0)


def test_choosing_the_scale_paints_again_and_the_feed_remembers(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 1.0, 2.0], [0.0])
    fill(feed, [(0.0, 0.0, 1.0), (1.0, 0.0, 10.0), (2.0, 0.0, 100.0)])
    item = item_of(feed)
    assert item.colourScale == "linear" and feed.declaredScale == "linear"
    before = pixel(item.image(), 1, 0)
    item.colourScale = "log"
    assert (
        feed.scale == "log"
        and item.colourScale == "log"
        and feed.declaredScale == "linear"
    )
    assert pixel(item.image(), 1, 0) == colour_at("log", 0.5) != before
    item.colourScale = "cubic"  # not a scale: nothing changes
    assert item.colourScale == "log"


# --- repaints, and the size that matters --------------------------------------------------------


def test_repaints_come_at_most_ten_a_second(qapp: Any) -> None:
    now = [0.0]
    item = MapItem(clock=lambda: now[0])
    feed = MapFeed("linear", clock=lambda: now[0])
    item.feed = feed
    made = item.renders  # the first, at once
    for i in range(50):  # fifty batches in 0.05 s: one image at most
        now[0] += 0.001
        fill(feed, [(float(i), 0.0, float(i))])
        feed.flush()
    assert item.renders - made <= 1
    assert item._timer.isActive()  # the last state is still to come
    for _ in range(5):
        now[0] += 0.1
        fill(feed, [(100.0, 0.0, 1.0)])
        feed.flush()
    assert item.renders - made <= 7
    item.render()  # what the timer does: the picture ends up current
    assert item.image().width() == feed.columns


def test_a_map_of_200_by_200_cells_is_one_image_made_fast(qapp: Any) -> None:
    n = 200
    xs = [i * 0.01 for i in range(n)]
    feed = MapFeed("linear", xs, xs)
    feed.append(
        [x for x in xs for _ in xs],
        [y for _ in xs for y in xs],
        [(i % 37) * 1e-6 for i in range(n * n)],
    )
    item = item_of(feed)
    # CPU time, not wall time: the bound is the work's cost, and a busy machine that
    # deschedules the process must not count as the work being slow.
    start = time.process_time()
    item.render()
    spent = time.process_time() - start
    print(f"200 x 200 cells: one image in {spent * 1000:.1f} ms")
    assert item.image().size().width() == n and spent < 0.2, spent
    start = time.process_time()
    shown = painted(item, 600, 600)
    assert time.process_time() - start < 0.2
    assert rgb(shown, 1, 598) == colour_at("linear", 0.0)  # cell (0, 0), bottom left


def test_a_skipped_grid_is_the_empty_picture(qapp: Any) -> None:
    feed = MapFeed()
    feed.append(
        [float(i) for i in range(401)],
        [float(i % 400) for i in range(401)],
        [1.0] * 401,
    )
    assert feed.skipped
    item = item_of(feed)
    assert item.image().isNull() and item.xTicks == [] and item.zTicks == []


# --- axes and colour bar ----------------------------------------------------------------------


def test_axis_labels_stand_at_cell_centres_and_keep_the_first_and_last() -> None:
    few = axis_ticks([0.0, 0.5, 1.0], "V")
    assert few == [
        {"at": 1 / 6, "label": "0.0"},
        {"at": 3 / 6, "label": "0.5"},
        {"at": 5 / 6, "label": "1.0"},
    ]
    many = axis_ticks([i * 0.25 for i in range(41)], "V")
    assert [t["label"] for t in many] == [
        "0.0",
        "2.5",
        "5.0",
        "7.5",
        "10.0",
    ]  # every tenth cell
    assert many[0]["at"] == pytest.approx(0.5 / 41)
    assert many[-1]["at"] == pytest.approx(40.5 / 41)
    assert axis_ticks([], "V") == []
    assert axis_ticks([3.0], "V") == [{"at": 0.5, "label": "3"}]


def test_the_labelled_cells_are_evenly_spaced_and_end_the_axis() -> None:
    assert _picks(31) == [0, 6, 12, 18, 24, 30]
    assert _picks(16) == [0, 3, 6, 9, 12, 15]
    assert _picks(5) == [0, 1, 2, 3, 4] and _picks(1) == [0]
    assert _picks(11) == [0, 2, 4, 6, 8, 10]
    odd = _picks(14)  # no stride divides 13 cells evenly: spread, the ends kept
    assert odd[0] == 0 and odd[-1] == 13 and len(odd) == 5


def test_axis_labels_share_a_prefix_with_the_title() -> None:
    values = [0.0, 0.002, 0.004]
    assert [t["label"] for t in axis_ticks(values, "V")] == ["0", "2", "4"]
    assert axis_title("Vg", "V", 0.0, 0.004) == "Vg (mV)"
    assert axis_title("Vg", "mV", 0.0, 4.0) == "Vg (mV)"
    assert axis_title("f", "", 0.0, 4.0) == "f"
    assert [t["label"] for t in axis_ticks([0.0, 0.25], "")] == ["0.00", "0.25"]


def test_the_colour_bar_names_its_ends_and_the_middle_of_a_symmetric_one() -> None:
    linear = bar_ticks(3e-7, 4.2e-6, "linear", "V")
    assert [t["at"] for t in linear] == [0.0, 1.0]
    assert [t["label"] for t in linear] == ["0.3", "4.2"]  # the unit is in the title
    symmetric = bar_ticks(-5e-6, 5e-6, "symmetric", "V")
    assert [t["at"] for t in symmetric] == [0.0, 0.5, 1.0]
    assert [t["label"] for t in symmetric] == ["-5", "0", "5"]
    ragged = bar_ticks(4e-7, 6.61e-6, "linear", "V")
    assert [t["label"] for t in ragged] == [
        "0.40",
        "6.61",
    ]  # one count of decimals for both
    log = bar_ticks(1e-9, 1e-5, "log", "A")
    assert [t["at"] for t in log][0] == 0.0 and [t["at"] for t in log][-1] == 1.0
    assert 3 <= len(log) <= 5  # the ends and the decades between, never crowding
    assert all(b["at"] - a["at"] >= 0.16 for a, b in zip(log, log[1:]))
    assert bar_ticks(2.0, 2.0, "linear", "") == [{"at": 0.0, "label": "2"}]
    assert bar_ticks(1.0, 0.0, "linear", "") == []


def test_the_item_says_what_is_around_the_cells(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 0.5, 1.0], [0.0, 0.1])
    feed.xName, feed.xUnit = "gate", "V"
    feed.yName, feed.yUnit = "bias", "V"
    feed.zName, feed.zUnit = "R", "V"
    fill(feed, [(0.0, 0.0, 3e-6), (1.0, 0.1, 9e-6)])
    item = item_of(feed)
    assert item.xTitle == "gate (V)" and item.yTitle == "bias (mV)"
    assert item.zTitle == "R (µV)"
    assert [t["label"] for t in item.xTicks] == ["0.0", "0.5", "1.0"]
    assert [t["label"] for t in item.yTicks] == ["0", "100"]
    assert item.zRange == [3e-6, 9e-6]
    assert [t["label"] for t in item.zTicks] == ["3", "9"]


def test_a_reading_names_the_cell_and_says_when_it_is_empty(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 0.2], [0.0, 1.0])
    feed.xName, feed.xUnit = "gate", "V"
    feed.yName, feed.yUnit = "bias", "V"
    feed.zName, feed.zUnit = "R", "V"
    fill(feed, [(0.2, 1.0, 3.1e-6)])
    item = item_of(feed)
    full = item.readingAt(0.9, 0.9)
    assert (full["column"], full["row"], full["z"]) == (1, 1, 3.1e-6)
    assert full["xText"] == "gate 0.200 V" and full["yText"] == "bias 1.000 V"
    assert full["zText"] == "R 3.10 µV"  # volts under a volt take a prefix
    empty = item.readingAt(0.1, 0.1)
    assert (
        empty["z"] is None and empty["zText"] == "" and empty["xText"] == "gate 0.000 V"
    )
    assert item.reading(1, 1) == full
    assert item.readingAt(1.5, 0.5) == {} and item.reading(7, 7) == {}
    assert MapItem().readingAt(0.5, 0.5) == {}


def test_the_item_follows_its_feed_and_lets_go_of_the_old_one(qapp: Any) -> None:
    first, second = MapFeed(), MapFeed()
    item = item_of(first)
    fill(first, [(0.0, 0.0, 1.0)])
    item.render()
    assert item.image().width() == 1
    item.feed = second
    made = item.renders
    fill(first, [(1.0, 0.0, 1.0)])
    first.flush()
    assert (
        item.renders == made and not item._timer.isActive()
    )  # the old feed no longer matters
    assert item.image().isNull() and item.feed is second


def test_can_log_says_whether_any_cell_is_above_zero(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 1.0], [0.0])
    assert not feed.canLog
    fill(feed, [(0.0, 0.0, -1.0), (1.0, 0.0, 0.0)])
    assert not feed.canLog
    fill(feed, [(1.0, 0.0, 2.0)])
    assert feed.canLog
    fill(feed, [(1.0, 0.0, -2.0)])  # the cell was overwritten
    assert not feed.canLog
    feed.clear()
    assert not feed.canLog


# M6.4 fix 78d D1: a narrow range keeps digits until its two ends read differently


@pytest.mark.parametrize(
    ("lo", "hi", "unit", "labels"),
    [
        (300.1, 300.4, "K", ["300.1", "300.4"]),
        (100.01, 100.04, "Ω", ["100.01", "100.04"]),
        (1.0001, 1.0002, "V", ["1.0001", "1.0002"]),
        (300.0, 300.4, "K", ["300.0", "300.4"]),
        (-300.4, 300.4, "K", ["-300", "0", "300"]),
    ],
)
def test_the_colour_bars_ends_always_read_differently(
    lo: float, hi: float, unit: str, labels: list[str]
) -> None:
    scale = "symmetric" if lo < 0 else "linear"
    assert [t["label"] for t in bar_ticks(lo, hi, scale, unit)] == labels


# M6.4 fix 78d D8: the item survives a feed deleted under it


def test_a_deleted_feed_lets_the_item_go_on(qapp: Any) -> None:
    import shiboken6

    feed = MapFeed("linear", [0.0, 1.0], [0.0, 1.0])
    fill(feed, [(0.0, 0.0, 1.0)])
    feed.flush()
    item = item_of(feed)
    assert item.drawn == 1
    shiboken6.delete(feed)
    assert item.feed is None  # let go when its feed went
    item.render()  # a render with no feed is the empty picture
    assert item.drawn == 0 and item.zTicks == []
    assert item.colourScale == "linear" and item.reading(0, 0) == {}
    other = MapFeed("linear", [0.0, 1.0], [0.0, 1.0])
    fill(other, [(1.0, 1.0, 2.0)])
    item.feed = other
    assert item.feed is other and item.drawn == 1


def test_setting_a_new_feed_when_the_old_one_is_already_deleted_does_not_raise(
    qapp: Any,
) -> None:
    import shiboken6

    feed = MapFeed("linear", [0.0], [0.0])
    item = item_of(feed)
    item._feed = feed  # as if its `destroyed` had not been heard yet
    shiboken6.delete(feed)
    item._feed = feed
    item.feed = None
    assert item.feed is None


# M6.4 fix 78d D12: a big map paints only the cells that changed


def _ramp(n: int) -> tuple[list[float], list[float]]:
    return [i * 0.01 for i in range(n)], [j * 0.1 for j in range(n)]


def test_the_feeds_range_follows_every_way_a_cell_is_written(qapp: Any) -> None:
    import random

    rng = random.Random(7)
    feed = MapFeed("linear", [0.0, 1.0, 2.0], [0.0, 1.0, 2.0])
    cells: dict[tuple[float, float], float] = {}
    for _ in range(400):
        x, y = float(rng.randrange(3)), float(rng.randrange(3))
        z = rng.choice([-5.0, -1.0, 0.0, 0.5, 2.0, 7.0, rng.uniform(-9, 9)])
        feed.append([x], [y], [z])
        cells[(x, y)] = z  # overwrites included
        values = list(cells.values())
        positive = [v for v in values if v > 0]
        feed.scale = rng.choice(["linear", "log", "symmetric"])
        want = {
            "linear": [min(values), max(values)],
            "log": [min(positive), max(positive)] if positive else [],
            "symmetric": [
                -max(abs(v) for v in values) or -1.0,
                max(abs(v) for v in values) or 1.0,
            ],
        }[feed.scale]
        assert list(feed.zRange) == want
        assert feed.hidden == (
            len(values) - len(positive) if feed.scale == "log" else 0
        )
        assert feed.canLog == bool(positive)


def test_the_feed_hands_over_only_the_cells_written_since(qapp: Any) -> None:
    feed = MapFeed("linear", [0.0, 1.0], [0.0, 1.0])
    feed.append([0.0, 1.0], [0.0, 1.0], [1.0, 2.0])
    assert sorted(feed.take_changes()) == [(0, 0, 1.0), (1, 1, 2.0)]
    assert feed.take_changes() == []
    feed.append([1.0, 1.0], [0.0, 0.0], [3.0, 4.0])  # one cell, twice
    assert feed.take_changes() == [(1, 0, 4.0)]
    epoch = feed.epoch
    feed.append([0.0], [0.0], [5.0])
    assert feed.epoch == epoch  # a declared grid never changes
    grown = MapFeed("linear")
    grown.append([0.0], [0.0], [1.0])
    before = grown.epoch
    grown.append([1.0], [0.0], [1.0])
    assert grown.epoch > before  # a new axis value is a grid change


def test_painting_only_the_changes_gives_the_same_picture_as_a_full_one(
    qapp: Any,
) -> None:
    xs, ys = _ramp(30)
    feed = MapFeed("linear", xs, ys)
    item = item_of(feed)
    pinned = {(xs[0], ys[0]), (xs[-1], ys[-1])}  # the range's two ends stay as they are
    fill(feed, [(xs[0], ys[0], 0.0), (xs[-1], ys[-1], 1.0)])
    feed.flush()
    item.render()
    full = item.full_renders
    for step in range(5):
        batch = [
            (xs[(7 * step + k) % 30], ys[(3 * step + k) % 30], (k % 10) / 10)
            for k in range(40)
        ]
        fill(feed, [c for c in batch if (c[0], c[1]) not in pinned])
        feed.flush()
        item.render()
    assert (
        item.full_renders == full
    )  # the range stayed, the grid too: only changes painted
    fresh = item_of(feed)
    assert item.image() == fresh.image()


@pytest.mark.parametrize("change", ["range", "scale", "dark", "grid"])
def test_a_new_range_scale_theme_or_grid_makes_the_picture_again(
    qapp: Any, change: str
) -> None:
    xs, ys = _ramp(4)
    feed = MapFeed(
        "linear", None if change == "grid" else xs, None if change == "grid" else ys
    )
    item = item_of(feed)
    fill(feed, [(xs[0], ys[0], 1.0), (xs[1], ys[1], 2.0)])
    feed.flush()
    item.render()
    full = item.full_renders
    if change == "range":
        fill(feed, [(xs[2], ys[2], 9.0)])
    elif change == "scale":
        feed.scale = "symmetric"
    elif change == "dark":
        item.dark = True
    else:
        fill(feed, [(xs[3], ys[3], 1.5)])
    feed.flush()
    item.render()
    assert item.full_renders == full + 1
    assert item.image() == item_of(feed, dark=change == "dark").image()


def test_a_400_by_400_fill_costs_each_update_little(qapp: Any) -> None:
    import random

    n = 400
    xs, ys = _ramp(n)
    rng = random.Random(3)
    feed = MapFeed("linear", xs, ys)
    item = item_of(feed)
    fill(
        feed, [(xs[0], ys[0], 0.0), (xs[1], ys[0], 1.0)]
    )  # the range, once and for all
    feed.flush()
    item.render()
    full = item.full_renders
    spent: list[float] = []
    cells = [
        (xs[i], ys[j])
        for j in range(n)
        for i in range(n)
        if (i, j) not in ((0, 0), (1, 0))
    ]
    for start in range(0, len(cells), 300):
        batch = [(x, y, rng.random()) for x, y in cells[start : start + 300]]
        began = time.process_time()
        fill(feed, batch)
        feed.flush()
        item.render()
        spent.append(time.process_time() - began)
    assert item.full_renders == full  # never again from every cell
    assert feed.filled == 160_000
    spent.sort()
    assert (
        spent[len(spent) // 2] < 0.015
    )  # the median update; the old rebuild took 70-100 ms
    assert spent[-1] < 0.1  # and none stalls
