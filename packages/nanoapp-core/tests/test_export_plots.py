"""PNG export of several curves, families and maps (M6.4 F6)."""

from __future__ import annotations

import logging
import math
import time
from pathlib import Path

import matplotlib.image
import numpy as np
import pytest
from nanoapp_core import export as export_module
from nanoapp_core import palette
from nanoapp_core.export import export
from nanoapp_core.record import RecordWriter
from nanoapp_core.table import StoredRun, open_run, seal

STARTED = "2026-11-28T13:02:13.512+00:00"
COLUMNS = [
    {"name": "vg", "unit": "V"},
    {"name": "bias", "unit": "V"},
    {"name": "ids", "unit": "µA"},
    {"name": "igs", "unit": "µA"},
    {"name": "x", "unit": "V"},
    {"name": "y", "unit": "mm"},
    {"name": "r", "unit": "Ω"},
    {"name": "phase", "unit": "°"},
    {"name": "tag", "unit": ""},
]


def make(folder: Path, points: list[dict], plots: list) -> StoredRun:
    record = {
        "run": "r1",
        "name": "S12",
        "made_by": {"kind": "experiment", "name": "Map"},
        "source": {"bench": {}},
        "columns": COLUMNS,
        "plots": plots,
        "started": STARTED,
        "safe": True,
    }
    folder.mkdir(parents=True, exist_ok=True)
    writer = RecordWriter(folder, record)
    writer.points(points)
    writer.close(state="done", ended=STARTED, safe=True)
    seal(folder, writer.record)
    return open_run(folder)


def png(path: Path) -> np.ndarray:
    """The decoded image (RGBA floats); raises when the file is no PNG."""
    return matplotlib.image.imread(path, format="png")


def coloured(image: np.ndarray) -> int:
    """How many pixels are neither white, grey nor black."""
    rgb = image[..., :3]
    return int(((rgb.max(axis=2) - rgb.min(axis=2)) > 0.1).sum())


def near(image: np.ndarray, colour, tol: float = 0.01) -> int:
    """How many pixels are within `tol` of `colour` (RGB floats) on every channel."""
    target = np.array(colour[:3])
    return int((np.abs(image[..., :3] - target) < tol).all(axis=2).sum())


def sweep(n: int = 5) -> list[dict]:
    return [
        {"vg": i / 10, "ids": i * i, "igs": -i, "bias": 0.1, "tag": "a"}
        for i in range(n)
    ]


def grid_points(nx: int, ny: int, skip: set[tuple[int, int]] = frozenset()):
    """Map points x = column index, y = row index, serpentine order."""
    points = []
    for j in range(ny):
        for i in range(nx) if j % 2 == 0 else reversed(range(nx)):
            if (i, j) not in skip:
                points.append({"x": float(i), "y": float(j), "r": 1.0 + i + 2 * j})
    return points


def test_pair_and_mapping_shapes_still_work(tmp_path: Path) -> None:
    plots = [["vg", "ids"], {"x": "vg", "y": "ids", "log_y": True}]
    run = make(tmp_path / "run", sweep(), plots)
    paths = export(run, ["png"], tmp_path / "out")
    assert len(paths) == 2
    assert all(png(p).shape[2] == 4 for p in paths)


def test_several_curves_on_one_plot(tmp_path: Path) -> None:
    run = make(tmp_path / "run", sweep(), [{"x": "vg", "y": ["ids", "igs"]}])
    [path] = export(run, ["png"], tmp_path / "out")
    assert path.name == "vg-ids-igs.png"
    assert coloured(png(path)) > 0


def test_several_curves_skips_a_bad_column_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    run = make(tmp_path / "run", sweep(), [{"x": "vg", "y": ["ids", "tag"]}])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        [path] = export(run, ["png"], tmp_path / "out")
    assert png(path) is not None
    assert any("tag" in r.getMessage() for r in caplog.records)


def test_family_one_curve_per_value(tmp_path: Path) -> None:
    points = [
        {"vg": i / 10, "ids": i * g, "bias": g, "tag": "a"}
        for g in (0.5, 1.2, 2.0)
        for i in range(4)
    ]
    run = make(tmp_path / "run", points, [{"x": "vg", "y": "ids", "by": "bias"}])
    [path] = export(run, ["png"], tmp_path / "out")
    assert path.name == "vg-ids-by-bias.png"
    assert coloured(png(path)) > 0


def test_families_fold_past_24_into_others() -> None:
    values = [float(v) for v in range(30) for _ in range(2)]
    families, others = export_module._families(values)
    assert [v for v, _ in families] == [float(v) for v in range(24)]
    assert families[0][1] == [0, 1] and families[23][1] == [46, 47]
    assert others == list(range(48, 60))
    small, none = export_module._families([2.0, 1.0, 2.0, math.nan, None])
    assert small == [(2.0, [0, 2]), (1.0, [1])]
    assert none == []


def test_family_of_thirty_values_exports(tmp_path: Path) -> None:
    points = [
        {"vg": i / 10, "ids": i + g, "bias": float(g)}
        for g in range(30)
        for i in range(3)
    ]
    run = make(tmp_path / "run", points, [{"x": "vg", "y": "ids", "by": "bias"}])
    [path] = export(run, ["png"], tmp_path / "out")
    assert coloured(png(path)) > 0


def test_family_label_has_value_and_unit() -> None:
    units = {"bias": "V"}
    # as on the screen: the column's label, the value, the unit (M6.4 fix 78d)
    assert export_module._family_label("bias", 1.2, units) == "bias 1.2 V"
    assert export_module._family_label("bias", 0.1 + 0.2, units) == "bias 0.3 V"
    assert export_module._family_label("tag", "a", {}) == "tag a"
    labels = {"bias": {"en": "Vg", "it": "Tensione"}}
    assert export_module._family_label("bias", -10.0, units, labels) == "Vg -10 V"


def test_family_with_several_y_is_an_unknown_shape(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    plot = {"x": "vg", "y": ["ids", "igs"], "by": "bias"}
    run = make(tmp_path / "run", sweep(), [plot])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        assert export(run, ["png"], tmp_path / "out") == []
    assert caplog.records


@pytest.mark.parametrize(
    "plot",
    [
        42,
        {"x": "vg"},
        {"map": True, "x": "x", "y": "y"},
        {"map": True, "x": "x", "y": "y", "z": "r", "scale": "cubic"},
        {"x": "vg", "y": 3},
        ["vg"],
    ],
)
def test_unknown_shapes_warn_and_do_not_crash(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, plot: object
) -> None:
    run = make(tmp_path / "run", sweep(), [plot, ["vg", "ids"]])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        paths = export(run, ["png"], tmp_path / "out")
    assert [p.name for p in paths] == ["vg-ids.png"]
    assert caplog.records


def test_map_cells_serpentine_with_missing_cells() -> None:
    points = grid_points(3, 2, skip={(1, 1)})
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    zs = [p["r"] for p in points]
    grid_x, grid_y, cells = export_module._map_cells(xs, ys, zs, None, None)
    assert grid_x == [0.0, 1.0, 2.0] and grid_y == [0.0, 1.0]
    assert [len(cells), len(cells[0])] == [2, 3]  # rows are y, columns are x
    assert cells[0] == [1.0, 2.0, 3.0]
    assert cells[1][0] == 3.0 and cells[1][2] == 5.0
    assert math.isnan(cells[1][1])


def test_map_cells_near_points_go_to_the_nearest_cell_far_ones_are_left_out() -> None:
    xs, ys, zs = [0.1, 0.9, 2.4, 5.0], [0.0, 0.0, 10.0, -3.0], [1.0, 2.0, 3.0, 4.0]
    grid_x, grid_y, cells = export_module._map_cells(
        xs, ys, zs, [0.0, 1.0, 2.0], [0.0, 10.0]
    )
    assert grid_x == [0.0, 1.0, 2.0] and grid_y == [0.0, 10.0]
    # (5, -3) is more than one spacing from the grid: left out, not put on the edge cell
    assert cells[0][:2] == [1.0, 2.0] and math.isnan(cells[0][2])
    assert cells[1][2] == 3.0  # (2.4, 10) lands on (2, 10)
    assert all(math.isnan(v) for v in cells[1][:2])


def test_map_cells_given_grid_in_any_order() -> None:
    _, _, cells = export_module._map_cells(
        [0.0, 1.0], [0.0, 0.0], [7.0, 8.0], [1.0, 0.0], [0.0]
    )
    assert cells[0] == [8.0, 7.0]  # columns follow the given order


def test_map_scales() -> None:
    cells = [[1.0, 0.0, -2.0], [100.0, math.nan, 10.0]]
    norm, cmap, hidden = export_module._map_scale("log", cells)
    assert (norm.vmin, norm.vmax, hidden) == (1.0, 100.0, 2)
    norm, cmap, hidden = export_module._map_scale("symmetric", cells)
    assert (norm.vmin, norm.vmax, hidden) == (-100.0, 100.0, 0)
    assert float(norm(0.0)) == pytest.approx(0.5)
    norm, cmap, hidden = export_module._map_scale("linear", cells)
    assert (norm.vmin, norm.vmax, hidden) == (-2.0, 100.0, 0)
    assert export_module._map_scale("log", [[0.0, -1.0]]) is None
    zero = export_module._map_scale("symmetric", [[0.0]])
    assert zero is not None and zero[0].vmin < zero[0].vmax


@pytest.mark.parametrize("scale", ["linear", "log", "symmetric", None])
def test_map_png_for_each_scale(tmp_path: Path, scale: str | None) -> None:
    points = grid_points(4, 3)
    for p in points:
        p["r"] = p["r"] - 5 if scale == "symmetric" else p["r"] - 2
    plot = {"map": True, "x": "x", "y": "y", "z": "r"}
    if scale:
        plot["scale"] = scale
    run = make(tmp_path / "run", points, [plot])
    [path] = export(run, ["png"], tmp_path / "out")
    assert path.name == "map-r.png"
    image = png(path)
    cmap = export_module._cmap(scale or "linear")
    # the smallest cell has the bottom colour (log: the smallest positive one); the
    # largest has the top one, but for a symmetric map cell -4 of 4 is the extreme
    assert near(image, cmap(0.0)) > 20_000
    if scale != "symmetric":
        assert near(image, cmap(1.0)) > 20_000


def test_log_map_with_zeros_and_negatives_notes_and_survives(tmp_path: Path) -> None:
    points = grid_points(3, 3)
    points[0]["r"], points[1]["r"], points[2]["r"] = 0.0, -4.0, 10.0
    plot = {"map": True, "x": "x", "y": "y", "z": "r", "scale": "log"}
    run = make(tmp_path / "run", points, [plot])
    [path] = export(run, ["png"], tmp_path / "out")
    assert coloured(png(path)) > 0


def test_map_with_nothing_to_draw_warns(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    points = grid_points(2, 2)
    for p in points:
        p["r"] = -1.0
    plot = {"map": True, "x": "x", "y": "y", "z": "r", "scale": "log"}
    run = make(tmp_path / "run", points, [plot])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        assert export(run, ["png"], tmp_path / "out") == []
    assert any("r" in r.getMessage() for r in caplog.records)


def test_an_empty_cell_is_background(tmp_path: Path) -> None:
    def image(skip: set[tuple[int, int]]) -> np.ndarray:
        points = grid_points(2, 2, skip=skip)
        for p in points:
            p["r"] = p["x"] + 2 * p["y"]  # 0..3 whether or not (1, 1) is there
        plot = {"map": True, "x": "x", "y": "y", "z": "r"}
        folder = tmp_path / f"run{len(skip)}"
        [path] = export(make(folder, points, [plot]), ["png"], folder / "out")
        return png(path)

    full, partial = image(set()), image({(1, 1)})
    assert full.shape == partial.shape
    assert coloured(full) - coloured(partial) > 0.1 * coloured(full)
    assert (full[0, 0] == 1.0).all()  # the figure's corner is opaque white


def test_map_with_given_grid_and_off_grid_points(tmp_path: Path) -> None:
    points = [
        {"x": 0.1, "y": 0.0, "r": 1.0},
        {"x": 1.9, "y": 5.0, "r": 2.0},
        {"x": 9.0, "y": 100.0, "r": 3.0},
    ]
    plot = {
        "map": True,
        "x": "x",
        "y": "y",
        "z": "r",
        "xs": [0.0, 1.0, 2.0],
        "ys": [0.0, 5.0],
        "label": "Resistance",
    }
    run = make(tmp_path / "run", points, [plot])
    [path] = export(run, ["png"], tmp_path / "out")
    assert coloured(png(path)) > 0


def test_two_maps_one_png_each(tmp_path: Path) -> None:
    points = grid_points(3, 3)
    for p in points:
        p["phase"] = p["r"] * 10
    plots = [
        {"map": True, "x": "x", "y": "y", "z": "r"},
        {"map": True, "x": "x", "y": "y", "z": "phase", "scale": "symmetric"},
        {"map": True, "x": "y", "y": "x", "z": "r"},
    ]
    run = make(tmp_path / "run", points, plots)
    paths = export(run, ["png"], tmp_path / "out")
    assert [p.name for p in paths] == [
        "map-r-x-y.png",
        "map-phase.png",
        "map-r-y-x.png",
    ]
    assert all(coloured(png(p)) > 0 for p in paths)


def test_a_200_by_200_map_is_quick(tmp_path: Path) -> None:
    points = grid_points(200, 200)
    plot = {"map": True, "x": "x", "y": "y", "z": "r"}
    run = make(tmp_path / "run", points, [plot])
    started = time.perf_counter()
    [path] = export(run, ["png"], tmp_path / "out")
    assert time.perf_counter() - started < 10
    assert coloured(png(path)) > 0


def test_csv_export_is_unchanged_with_new_plots(tmp_path: Path) -> None:
    plots = [
        {"x": "vg", "y": ["ids", "igs"]},
        {"map": True, "x": "vg", "y": "bias", "z": "ids"},
    ]
    run = make(tmp_path / "run", sweep(2), plots)
    [path] = export(run, ["csv"], tmp_path / "out")
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    assert (
        lines[0] == "vg [V],bias [V],ids [µA],igs [µA],x [V],y [mm],r [Ω],phase [°],tag"
    )
    assert lines[1].startswith("0.0,0.1,0,0,,,,,a")


def test_an_empty_cell_of_a_symmetric_map_is_grey_not_a_value(tmp_path: Path) -> None:
    grey = 0xF2 / 255, 0xF4 / 255, 0xF7 / 255

    def greys(skip: set[tuple[int, int]]) -> int:
        points = grid_points(3, 3, skip=skip)
        for p in points:
            p["r"] = p["x"] + p["y"] - 2  # signed, zero in the middle
        plot = {"map": True, "x": "x", "y": "y", "z": "r", "scale": "symmetric"}
        folder = tmp_path / f"run{len(skip)}"
        [path] = export(make(folder, points, [plot]), ["png"], folder / "out")
        rgb = png(path)[..., :3]
        return int((np.abs(rgb - grey) < 0.004).all(axis=2).sum())

    assert greys(set()) < 1000  # only anti-aliased text edges
    assert greys({(1, 1)}) > 10_000  # one cell of nine, at 300 dpi


# M6.4 fix 3: no map without a grid on noisy axes, grid limits, unhashable families, legends


def test_a_map_without_a_grid_on_noisy_axes_is_skipped_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    rng = np.random.default_rng(1)
    points = [
        {"x": float(x), "y": float(y), "r": 1.0} for x, y in rng.random((20_000, 2))
    ]
    plot = {"map": True, "x": "x", "y": "y", "z": "r"}
    run = make(tmp_path / "run", points, [plot])
    started = time.perf_counter()
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        assert export(run, ["png"], tmp_path / "out") == []
    assert time.perf_counter() - started < 10
    assert any("declare the grid" in r.getMessage() for r in caplog.records)


def test_a_declared_grid_lets_noisy_axes_through(tmp_path: Path) -> None:
    points = [{"x": i / 1000, "y": 0.0, "r": float(i)} for i in range(500)]
    plot = {
        "map": True,
        "x": "x",
        "y": "y",
        "z": "r",
        "xs": [i / 10 for i in range(5)],
        "ys": [0.0],
    }
    [path] = export(make(tmp_path / "run", points, [plot]), ["png"], tmp_path / "out")
    assert png(path) is not None


def test_points_off_a_declared_grid_are_counted_in_one_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    points = [
        {"x": 0.0, "y": 0.0, "r": 1.0},
        {"x": 1.0, "y": 0.0, "r": 2.0},
        {"x": 2.0, "y": 0.0, "r": 3.0},
        {"x": 9.0, "y": 0.0, "r": 4.0},
        {"x": 1.0, "y": 50.0, "r": 5.0},
        {"x": 2.4, "y": 0.0, "r": 6.0},  # within one spacing: the nearest cell
    ]
    plot = {
        "map": True,
        "x": "x",
        "y": "y",
        "z": "r",
        "xs": [0, 1, 2],
        "ys": [0.0, 1.0],
    }
    run = make(tmp_path / "run", points, [plot])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        [path] = export(run, ["png"], tmp_path / "out")
    assert png(path) is not None
    warned = [r.getMessage() for r in caplog.records if "grid" in r.getMessage()]
    assert len(warned) == 1 and "2 point(s)" in warned[0]


def test_the_edge_cell_is_not_overwritten_by_a_far_point() -> None:
    _, _, cells = export_module._map_cells(
        [2.0, 100.0], [0.0, 0.0], [7.0, 99.0], [0.0, 1.0, 2.0], [0.0]
    )
    assert cells[0][2] == 7.0


def _figure():
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), layout="tight")
    FigureCanvasAgg(figure)
    return figure, figure.subplots()


def test_a_family_whose_values_cannot_be_hashed_is_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    import pyarrow as pa

    figure, axes = _figure()
    table = pa.table({"x": [1.0, 2.0], "y": [1.0, 2.0], "g": [[1], [2]]})
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        drawn = export_module._draw_lines(
            axes, table, {}, export_module._Lines("x", ["y"], "g", False, False)
        )
    assert drawn is False
    assert any("'g'" in r.getMessage() for r in caplog.records)


def test_a_long_legend_stays_outside_the_axes() -> None:
    import pyarrow as pa

    n = 14
    table = pa.table(
        {
            "x": [0.0, 1.0] * n,
            "y": [float(i) for i in range(n) for _ in range(2)],
            "g": [float(i) for i in range(n) for _ in range(2)],
        }
    )
    figure, axes = _figure()
    export_module._draw_lines(
        axes, table, {}, export_module._Lines("x", ["y"], "g", False, False)
    )
    figure.canvas.draw()
    legend = axes.get_legend().get_window_extent()
    plot = axes.get_window_extent()
    assert legend.x0 >= plot.x1  # beside the axes, covering no curve
    assert (
        legend.x1 <= figure.bbox.x1 and legend.y0 >= 0 and legend.y1 <= figure.bbox.y1
    )


def test_a_short_legend_stays_inside() -> None:
    import pyarrow as pa

    table = pa.table({"x": [0.0, 1.0], "a": [1.0, 2.0], "b": [2.0, 1.0]})
    figure, axes = _figure()
    export_module._draw_lines(
        axes, table, {}, export_module._Lines("x", ["a", "b"], None, False, False)
    )
    figure.canvas.draw()
    assert axes.get_legend().get_window_extent().x1 <= axes.get_window_extent().x1


def test_two_curves_have_two_colours(tmp_path: Path) -> None:
    run = make(tmp_path / "run", sweep(), [{"x": "vg", "y": ["ids", "igs"]}])
    [path] = export(run, ["png"], tmp_path / "out")
    image = png(path)
    first, second = (matplotlib.colors.to_rgb(palette.curve_colour(i)) for i in (0, 1))
    assert near(image, first, 0.02) > 200 and near(image, second, 0.02) > 200


def test_the_others_curve_of_a_family_is_grey(tmp_path: Path) -> None:
    grey = matplotlib.colors.to_rgb(palette.OTHERS[False])

    def greys(values: int) -> int:
        points = [
            {"vg": i / 10, "ids": 10.0 * g + i, "bias": float(g)}
            for g in range(values)
            for i in range(4)
        ]
        run = make(
            tmp_path / f"run{values}", points, [{"x": "vg", "y": "ids", "by": "bias"}]
        )
        [path] = export(run, ["png"], tmp_path / f"out{values}")
        return near(png(path), grey, 0.004)

    assert greys(24) < 1000  # every curve has its own colour
    assert greys(40) > 20_000  # the 16 later ones are folded into one grey curve


def test_the_zero_cell_of_a_symmetric_map_has_the_centre_colour(tmp_path: Path) -> None:
    points = grid_points(3, 3)
    for p in points:
        p["r"] = p["x"] + p["y"] - 2  # zero on the anti-diagonal: three cells of nine
    plot = {"map": True, "x": "x", "y": "y", "z": "r", "scale": "symmetric"}
    [path] = export(make(tmp_path / "run", points, [plot]), ["png"], tmp_path / "out")
    centre = matplotlib.colors.to_rgb(palette.DIVERGING[2])
    assert near(png(path), centre, 0.01) > 100_000


def test_an_empty_cell_is_the_neutral_grey_and_a_full_map_has_none(
    tmp_path: Path,
) -> None:
    neutral = matplotlib.colors.to_rgb(palette.EMPTY[False])

    def count(skip: set[tuple[int, int]]) -> int:
        points = grid_points(3, 3, skip=skip)
        plot = {"map": True, "x": "x", "y": "y", "z": "r"}
        folder = tmp_path / f"run{len(skip)}"
        [path] = export(make(folder, points, [plot]), ["png"], folder / "out")
        return near(png(path), neutral, 0.002)

    assert count(set()) < 1000
    assert count({(1, 1)}) > 50_000


# M6.4 fix 4: the off-grid rule, one-value axes, the cell cap


def _kept(grid: list[float], xs: list[float]) -> list[int | None]:
    return export_module._within(grid, xs)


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
    _, _, cells, off = export_module._map_grid([0.0001], [0], [7.0], [0], [0])
    assert cells == [[7.0]] and off == 0


def test_a_five_hundred_by_ten_sweep_without_a_grid_still_draws(
    tmp_path: Path,
) -> None:
    points = [
        {"x": float(i), "y": float(j), "r": float(i + j)}
        for i in range(500)
        for j in range(10)
    ]
    plot = {"map": True, "x": "x", "y": "y", "z": "r"}
    run = make(tmp_path / "run", points, [plot])
    [path] = export(run, ["png"], tmp_path / "out")
    assert png(path) is not None


def test_a_map_past_the_cell_cap_without_a_grid_is_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    points = [{"x": float(i), "y": float(i), "r": 1.0} for i in range(401)]
    plot = {"map": True, "x": "x", "y": "y", "z": "r"}
    run = make(tmp_path / "run", points, [plot])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        assert export(run, ["png"], tmp_path / "out") == []
    assert any("declare the grid" in r.getMessage() for r in caplog.records)


def test_a_plot_that_cannot_be_drawn_is_skipped_and_the_others_are_written(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    points = [{"vg": 0.0, "ids": 0.0, "igs": -1.0, "bias": 0.1, "tag": "a"}] * 3
    plots = [
        {"x": "vg", "y": "ids", "log_x": True, "log_y": True},
        {"x": "vg", "y": "igs"},
    ]
    run = make(tmp_path / "run", points, plots)
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        paths = export(run, ["png"], tmp_path / "out")
    assert [p.name for p in paths if p.name == "vg-igs.png"] == ["vg-igs.png"]
    assert all(png(p) is not None for p in paths)


def test_a_plot_whose_draw_raises_is_skipped_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make(tmp_path / "run", sweep(), [["vg", "ids"], ["vg", "igs"]])
    real = export_module._draw_lines
    calls: list[int] = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("Axis limits cannot be NaN or Inf")
        return real(*args, **kwargs)

    monkeypatch.setattr(export_module, "_draw_lines", flaky)
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        paths = export(run, ["png"], tmp_path / "out")
    assert [p.name for p in paths] == ["vg-igs.png"]
    assert any("skipped" in r.getMessage() for r in caplog.records)


def test_no_log_scale_is_set_when_no_point_survives(tmp_path: Path) -> None:
    figure_module = pytest.importorskip("matplotlib.figure")
    figure = figure_module.Figure()
    axes = figure.subplots()
    table = open_run(
        make(tmp_path / "run", [{"vg": 0.0, "ids": 0.0}] * 2, []).folder
    ).table()
    spec = export_module._Lines(x="vg", ys=["ids"], log_x=True, log_y=True, by=None)
    export_module._draw_lines(axes, table, {}, spec, {})
    assert axes.get_xscale() == "linear"
    assert axes.get_yscale() == "linear"


def test_a_record_without_columns_still_exports(tmp_path: Path) -> None:
    run = make(tmp_path / "run", sweep(), [["vg", "ids"]])
    del run.record["columns"]
    [path] = export(run, ["png"], tmp_path / "out")
    assert png(path) is not None
