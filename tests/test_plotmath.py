"""The arithmetic of the plot (M6 step 5): thinning, ticks, SI parts, the nearest point. No Qt."""

from __future__ import annotations

import math
import random
import time

import pytest

from nanoapp.plotmath import (
    Thinner,
    axis_prefix,
    log_ticks,
    nearest,
    nice_bounds,
    nice_ticks,
    si,
    thin,
    tick_text,
)

# --- thin ------------------------------------------------------------------------------------------


def test_thin_keeps_the_first_the_last_and_the_extremes_of_each_column() -> None:
    xs = [float(i) for i in range(1000)]
    ys = [math.sin(i / 40) for i in range(1000)]
    tx, ty = thin(xs, ys, 10)
    assert tx[0] == 0.0 and tx[-1] == 999.0
    assert len(tx) <= 2 * 10 + 2
    assert max(ty) == max(ys) and min(ty) == min(ys)
    assert tx == sorted(tx)


def test_a_thinned_line_of_100000_points_has_about_two_points_per_pixel() -> None:
    n = 100_000
    xs = [i / n for i in range(n)]
    ys = [math.sin(i / 300) + random.Random(1).random() * 0.01 for i in range(n)]
    tx, ty = thin(xs, ys, 1000)
    assert len(tx) <= 2 * 1000 + 2
    assert len(tx) == len(ty)
    assert len(tx) >= 1000


def test_thin_of_few_points_returns_them_all() -> None:
    xs, ys = [0.0, 1.0, 2.0], [5.0, 1.0, 3.0]
    assert thin(xs, ys, 100) == (xs, ys)
    assert thin([], [], 10) == ([], [])


def test_thin_leaves_out_non_finite_points() -> None:
    tx, ty = thin([0.0, 1.0, 2.0, math.nan], [1.0, math.inf, 3.0, 4.0], 10)
    assert tx == [0.0, 2.0] and ty == [1.0, 3.0]


def test_thin_keeps_the_order_of_a_hysteresis_loop() -> None:
    # Up the sweep, then down it: the two passes through a column stay two separate runs.
    xs = [float(i) for i in range(101)] + [float(i) for i in range(100, -1, -1)]
    ys = [0.0] * 101 + [1.0] * 101
    tx, ty = thin(xs, ys, 10)
    arrival = [i for i, _ in enumerate(ty)]
    assert arrival == sorted(arrival)
    assert ty[0] == 0.0 and ty[-1] == 1.0
    changes = sum(1 for a, b in zip(ty, ty[1:]) if a != b)
    assert changes == 1  # the loop turns once, at its far end


def test_the_incremental_thinner_gives_what_the_batch_thin_gives() -> None:
    rng = random.Random(7)
    xs = [i / 5000 for i in range(5000)]
    ys = [rng.random() for _ in xs]
    thinner = Thinner(0.0, 1.0, 100)
    for start in range(0, 5000, 321):
        thinner.extend(xs[start : start + 321], ys[start : start + 321])
    assert thinner.points() == thin(xs, ys, 100, lo=0.0, hi=1.0)


def test_appending_costs_time_in_the_new_points_not_in_all_of_them() -> None:
    n = 200_000
    xs = [i / n for i in range(n)]
    ys = [math.sin(i / 100) for i in range(n)]
    thinner = Thinner(0.0, 1.0, 1000)
    thinner.extend(xs[:-100], ys[:-100])
    start = time.perf_counter()
    for _ in range(50):
        thinner.extend(xs[-100:-99], ys[-100:-99])  # one point, again and again
    one_by_one = time.perf_counter() - start
    start = time.perf_counter()
    thin(xs, ys, 1000)
    whole = time.perf_counter() - start
    assert one_by_one < whole / 5


def test_a_point_outside_the_range_is_refused_not_misplaced() -> None:
    thinner = Thinner(0.0, 1.0, 10)
    assert thinner.extend([0.5, 2.0], [1.0, 1.0]) is False
    assert thinner.extend([0.5], [1.0]) is True


# --- ticks -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lo", "hi", "expected"),
    [
        (0, 10, [0, 2, 4, 6, 8, 10]),
        (0, 1, [0, 0.2, 0.4, 0.6, 0.8, 1.0]),
        (-1, 1, [-1.0, -0.5, 0.0, 0.5, 1.0]),
        (0, 3, [0, 1, 2, 3]),
        (1e-6, 5e-6, [1e-6, 2e-6, 3e-6, 4e-6, 5e-6]),
    ],
)
def test_nice_ticks_step_by_1_2_or_5(lo: float, hi: float, expected: list) -> None:
    ticks = nice_ticks(lo, hi, 5)
    assert ticks == pytest.approx(expected, rel=1e-9, abs=1e-15)
    assert all(lo - 1e-12 <= t <= hi + 1e-12 for t in ticks)


def test_nice_ticks_are_clean_numbers_not_float_noise() -> None:
    assert nice_ticks(0, 1, 10) == [round(i / 10, 1) for i in range(11)]


def test_nice_ticks_of_an_empty_or_flat_range() -> None:
    assert nice_ticks(3, 3, 5) == [3]
    assert nice_ticks(5, 1, 5) == nice_ticks(1, 5, 5)
    assert nice_ticks(math.nan, 1, 5) == []


def test_nice_bounds_reach_out_to_ticks() -> None:
    assert nice_bounds(0.13, 9.2, 5) == (0.0, 10.0)
    lo, hi = nice_bounds(4.0, 4.0, 5)
    assert lo < 4.0 < hi


def test_log_ticks_are_decades_with_two_and_five_when_there_are_few() -> None:
    assert log_ticks(1e-9, 1e-3) == pytest.approx(
        [1e-9, 1e-8, 1e-7, 1e-6, 1e-5, 1e-4, 1e-3]
    )
    few = log_ticks(1e-6, 1e-4)
    assert few == pytest.approx([1e-6, 2e-6, 5e-6, 1e-5, 2e-5, 5e-5, 1e-4])
    assert log_ticks(2e-6, 3e-5) == pytest.approx([2e-6, 5e-6, 1e-5, 2e-5])
    assert log_ticks(0, 1) == []


def test_tick_text_has_the_digits_the_step_needs() -> None:
    assert tick_text(0.5, 0.5) == "0.5"
    assert tick_text(2.0, 1.0) == "2"
    assert tick_text(-0.0, 0.1) == "0.0"
    assert tick_text(0.25, 0.05) == "0.25"
    assert tick_text(1500.0, 500.0) == "1500"


# --- SI --------------------------------------------------------------------------------------------


def test_si_gives_the_parts_the_bench_gives_for_a_reading() -> None:
    from nanoapp.bridges.bench import format_reading

    for value, unit in [
        (6e-6, "A"),
        (0.1, "V"),
        (48.3e-9, "A"),
        (0.0, "A"),
        (None, "V"),
    ]:
        assert si(value, unit) == format_reading(value, unit)
    assert si(6e-6, "A") == ("6.00", "µA")


@pytest.mark.parametrize(
    ("lo", "hi", "prefix", "factor"),
    [
        (0.0, 6e-6, "µ", 1e-6),
        (-2e-9, 5e-9, "n", 1e-9),
        (-1.0, 1.0, "", 1.0),
        (0.0, 3e-4, "µ", 1e-6),
        (0.0, 0.0, "", 1.0),
        (0.0, 4e3, "k", 1e3),
        (1e-20, 1e-19, "f", 1e-15),
    ],
)
def test_axis_prefix_is_one_prefix_for_the_whole_axis(
    lo: float, hi: float, prefix: str, factor: float
) -> None:
    assert axis_prefix(lo, hi) == (prefix, factor)


# --- nearest ---------------------------------------------------------------------------------------


def test_nearest_in_a_sorted_run_is_a_bisect() -> None:
    xs = [0.0, 1.0, 2.0, 4.0, 8.0]
    assert [nearest(xs, x) for x in (-5, 0.4, 0.6, 3.1, 100)] == [0, 0, 1, 3, 4]
    assert nearest(list(reversed(xs)), 3.1) == 1  # descending too
    assert nearest([], 1.0) == -1


def test_nearest_in_a_loop_picks_the_closest_by_arrival_around_the_cursor() -> None:
    # Up 0..10 then down 10..0: x = 4.2 is as near on the way up as on the way down.
    xs = [float(i) for i in range(11)] + [float(i) for i in range(9, -1, -1)]
    first = nearest(xs, 4.2)
    assert xs[first] == 4.0 and first == 4  # no hint: the first one to arrive
    assert nearest(xs, 4.2, near=15) == 16  # hovering the way down: the one down there
    assert nearest(xs, 4.2, near=3) == 4
    assert nearest(xs, 4.0, near=17) == 16


def test_nearest_skips_points_that_are_not_finite() -> None:
    xs = [0.0, math.nan, 2.0, math.inf, 4.0]
    assert nearest(xs, 3.4) == 4
    assert nearest([math.nan], 1.0) == -1
