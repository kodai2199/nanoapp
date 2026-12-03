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
        "experiment": {"name": "Map"},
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


def test_family_groups_fold_past_24_into_others() -> None:
    values = [float(v) for v in range(30) for _ in range(2)]
    groups, others = export_module._family_groups(values)
    assert [v for v, _ in groups] == [float(v) for v in range(24)]
    assert groups[0][1] == [0, 1] and groups[23][1] == [46, 47]
    assert others == list(range(48, 60))
    small, none = export_module._family_groups([2.0, 1.0, 2.0, math.nan, None])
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
    assert export_module._family_label("bias", 1.2, units) == "bias = 1.2 V"
    assert export_module._family_label("bias", 0.1 + 0.2, units) == "bias = 0.3 V"
    assert export_module._family_label("tag", "a", {}) == "tag = a"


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


def test_map_cells_off_grid_points_go_to_the_nearest_cell() -> None:
    xs, ys, zs = [0.1, 0.9, 2.4, 5.0], [0.0, 0.0, 10.0, -3.0], [1.0, 2.0, 3.0, 4.0]
    grid_x, grid_y, cells = export_module._map_cells(
        xs, ys, zs, [0.0, 1.0, 2.0], [0.0, 10.0]
    )
    assert grid_x == [0.0, 1.0, 2.0] and grid_y == [0.0, 10.0]
    assert cells[0] == [1.0, 2.0, 4.0]  # (5, -3) lands on (2, 0)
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
    assert coloured(png(path)) > 0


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
    grey = 0xBD / 255

    def greys(skip: set[tuple[int, int]]) -> int:
        points = grid_points(3, 3, skip=skip)
        for p in points:
            p["r"] = p["x"] + p["y"] - 2  # signed, zero in the middle
        plot = {"map": True, "x": "x", "y": "y", "z": "r", "scale": "symmetric"}
        folder = tmp_path / f"run{len(skip)}"
        [path] = export(make(folder, points, [plot]), ["png"], folder / "out")
        rgb = png(path)[..., :3]
        return int((np.abs(rgb - grey) < 0.01).all(axis=2).sum())

    assert greys(set()) < 1000  # only anti-aliased text edges
    assert greys({(1, 1)}) > 10_000  # one cell of nine, at 300 dpi
