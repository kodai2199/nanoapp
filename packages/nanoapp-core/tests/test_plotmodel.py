"""What a plot is as data (`nanoapp_core.plotmodel`): ticks, families, the map grid, the models."""

from __future__ import annotations

import math

import pytest
from nanoapp_core.plotmodel import (
    GridAxis,
    LinesModel,
    MapSpec,
    families,
    lines_model,
    log_ticks,
    map_grid,
    map_model,
    nice_bounds,
    nice_ticks,
    plot_spec,
    tick_text,
)


def map_cells(xs, ys, zs, grid_x, grid_y):
    return map_grid(xs, ys, zs, grid_x, grid_y)[:3]


def grid_points(nx: int, ny: int, skip: set[tuple[int, int]] = frozenset()):
    """Map points x = column index, y = row index, serpentine order."""
    points = []
    for j in range(ny):
        for i in range(nx) if j % 2 == 0 else reversed(range(nx)):
            if (i, j) not in skip:
                points.append({"x": float(i), "y": float(j), "r": 1.0 + i + 2 * j})
    return points


# --- ticks ------------------------------------------------------------------------------------------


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


# --- families and the map grid -----------------------------------------------------------------------


def test_families_fold_past_24_into_others() -> None:
    values = [float(v) for v in range(30) for _ in range(2)]
    found, others = families(values)
    assert [v for v, _ in found] == [float(v) for v in range(24)]
    assert found[0][1] == [0, 1] and found[23][1] == [46, 47]
    assert others == list(range(48, 60))
    small, none = families([2.0, 1.0, 2.0, math.nan, None])
    assert small == [(2.0, [0, 2]), (1.0, [1])]
    assert none == []


def test_map_cells_serpentine_with_missing_cells() -> None:
    points = grid_points(3, 2, skip={(1, 1)})
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    zs = [p["r"] for p in points]
    grid_x, grid_y, cells = map_cells(xs, ys, zs, None, None)
    assert grid_x == [0.0, 1.0, 2.0] and grid_y == [0.0, 1.0]
    assert [len(cells), len(cells[0])] == [2, 3]  # rows are y, columns are x
    assert cells[0] == [1.0, 2.0, 3.0]
    assert cells[1][0] == 3.0 and cells[1][2] == 5.0
    assert math.isnan(cells[1][1])


def test_map_cells_near_points_go_to_the_nearest_cell_far_ones_are_left_out() -> None:
    xs, ys, zs = [0.1, 0.9, 2.4, 5.0], [0.0, 0.0, 10.0, -3.0], [1.0, 2.0, 3.0, 4.0]
    grid_x, grid_y, cells = map_cells(xs, ys, zs, [0.0, 1.0, 2.0], [0.0, 10.0])
    assert grid_x == [0.0, 1.0, 2.0] and grid_y == [0.0, 10.0]
    # (5, -3) is more than one spacing from the grid: left out, not put on the edge cell
    assert cells[0][:2] == [1.0, 2.0] and math.isnan(cells[0][2])
    assert cells[1][2] == 3.0  # (2.4, 10) lands on (2, 10)
    assert all(math.isnan(v) for v in cells[1][:2])


def test_map_cells_given_grid_in_any_order() -> None:
    _, _, cells = map_cells([0.0, 1.0], [0.0, 0.0], [7.0, 8.0], [1.0, 0.0], [0.0])
    assert cells[0] == [8.0, 7.0]  # columns follow the given order


def _kept(grid: list[float], xs: list[float]) -> list[int | None]:
    return [GridAxis(grid).place(x) for x in xs]


def test_a_point_goes_to_its_nearest_cell_on_an_uneven_grid() -> None:
    assert _kept([0, 1, 10], [4]) == [1]
    assert _kept([0, 1, 10], [6]) == [2]
    assert _kept([10, 1, 0], [4]) == [1]  # indices follow the grid as given


def test_a_point_past_an_end_is_kept_up_to_that_ends_own_gap() -> None:
    grid = [0, 1, 10]
    assert _kept(grid, [-1]) == [0]  # end gap 1
    assert _kept(grid, [-1.5]) == [None]
    assert _kept(grid, [19]) == [2]  # end gap 9
    assert _kept(grid, [19.5]) == [None]


def test_a_one_value_axis_keeps_every_point_in_its_cell() -> None:
    assert _kept([0], [0.0001, -50.0, 3e6]) == [0, 0, 0]
    _, _, cells, off = map_grid([0.0001], [0], [7.0], [0], [0])
    assert cells == [[7.0]] and off == 0


# --- the models -------------------------------------------------------------------------------------


def test_map_scales() -> None:
    cells = [[1.0, 0.0, -2.0], [100.0, math.nan, 10.0]]
    spec = {"map": True, "x": "x", "y": "y", "z": "z"}

    def model(scale: str, z: list[float]):
        found = plot_spec({**spec, "scale": scale})
        assert isinstance(found, MapSpec)
        xs = [float(i) for i in range(len(z))]
        return map_model(found, [xs, [0.0] * len(z), z], {})

    flat = [v for row in cells for v in row if math.isfinite(v)]
    assert (model("log", flat).lo, model("log", flat).hi) == (1.0, 100.0)
    assert model("log", flat).hidden == 2
    symmetric = model("symmetric", flat)
    assert (symmetric.lo, symmetric.hi, symmetric.hidden) == (-100.0, 100.0, 0)
    linear = model("linear", flat)
    assert (linear.lo, linear.hi, linear.hidden) == (-2.0, 100.0, 0)
    with pytest.raises(ValueError):
        model("log", [0.0, -1.0])
    zero = model("symmetric", [0.0])
    assert zero.lo < zero.hi


def test_a_map_is_titled_and_ticked_from_its_grid() -> None:
    spec = plot_spec({"map": True, "x": "x", "y": "y", "z": "r", "scale": "linear"})
    assert isinstance(spec, MapSpec)
    points = grid_points(3, 2, skip={(1, 1)})
    columns = [[p[k] for p in points] for k in ("x", "y", "r")]
    model = map_model(spec, columns, {"x": "V", "r": "Ω"})
    assert model.x_title == "x [V]" and model.y_title == "y"
    assert model.z_title == "r [Ω]\n(grey: no point)"
    assert model.x_at == (0, 1, 2) and model.x_labels == ("0", "1", "2")


def test_a_curve_there_and_back_is_two_pieces_the_backward_one_dashed() -> None:
    xs = [0.0, 1.0, 2.0, 1.0, 0.0]
    ys = [0.0, 1e-3, 2e-3, 1e-3, 0.0]
    model = lines_model(
        [("I", xs, ys, "#123456")], "V", ["I"], {"V": "V", "I": "A"}, False, False, True
    )
    assert isinstance(model, LinesModel)
    assert [p.backward for p in model.pieces] == [False, True]
    assert model.pieces[0].label == "I" and model.pieces[1].label == ""
    assert (
        model.pieces[1].xs[0] == 2.0
    )  # a part starts at the last point of the one before
    assert (model.y.prefix, model.y.factor) == ("m", 1e-3)
    assert model.y.title == "I [mA]" and model.x.title == "V [V]"


def test_a_log_axis_drops_zero_and_keeps_its_unit_whole() -> None:
    model = lines_model(
        [("I", [0.0, 1.0, 2.0], [0.0, 1e-6, -2e-6], None)],
        "V",
        ["I"],
        {"V": "V", "I": "A"},
        False,
        True,
        False,
    )
    assert model.dropped == 1
    assert model.y.title == "|I| [A]" and model.y.factor == 1.0
    assert model.pieces[0].ys == (1e-6, 2e-6)
