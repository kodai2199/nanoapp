"""PNG export of several curves, families and maps (M6.4 F6)."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import matplotlib.colors
import matplotlib.image
import numpy as np
import pytest
from nanoapp_core import export as export_module
from nanoapp_core import palette, plotmodel
from nanoapp_core.export import export
from nanoapp_core.record import RecordWriter
from nanoapp_core.table import StoredRun, open_run, seal

from core_support.plots import grid_points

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


def make(
    folder: Path, points: list[dict], plots: list, columns: list[dict] = COLUMNS
) -> StoredRun:
    record = {
        "run": "r1",
        "name": "S12",
        "made_by": {"kind": "experiment", "name": "Map"},
        "source": {"bench": {}},
        "columns": columns,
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


def test_family_label_has_value_and_unit() -> None:
    units = {"bias": "V"}
    # as on the screen: the column's label, the value, the unit (M6.4 fix 78d)
    assert export_module._family_label("bias", 1.2, units) == "bias 1.2 V"
    assert export_module._family_label("bias", 0.1 + 0.2, units) == "bias 0.3 V"
    assert export_module._family_label("tag", "a", {}) == "tag a"
    labels = {"bias": {"en": "Vg", "it": "Tensione"}}
    assert export_module._family_label("bias", -10.0, units, labels) == "Vg -10 V"


@pytest.mark.parametrize(
    "plot",
    [
        42,
        {"x": "vg"},
        {"map": True, "x": "x", "y": "y"},
        {"map": True, "x": "x", "y": "y", "z": "r", "scale": "cubic"},
        {"x": "vg", "y": 3},
        ["vg"],
        {"x": "vg", "y": ["ids", "igs"], "by": "bias"},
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


# M6.4 fix 3: no map without a grid on noisy axes, grid limits, unhashable families, legends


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
    _, _, cells, _ = plotmodel.map_grid(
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
            axes, table, {}, plotmodel.LineSpec("x", ["y"], "g", False, False)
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
        axes, table, {}, plotmodel.LineSpec("x", ["y"], "g", False, False)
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
        axes, table, {}, plotmodel.LineSpec("x", ["a", "b"], None, False, False)
    )
    figure.canvas.draw()
    assert axes.get_legend().get_window_extent().x1 <= axes.get_window_extent().x1


def test_the_zero_cell_of_a_symmetric_map_has_the_centre_colour(tmp_path: Path) -> None:
    points = grid_points(3, 3)
    for p in points:
        p["r"] = p["x"] + p["y"] - 2  # zero on the anti-diagonal: three cells of nine
    plot = {"map": True, "x": "x", "y": "y", "z": "r", "scale": "symmetric"}
    [path] = export(make(tmp_path / "run", points, [plot]), ["png"], tmp_path / "out")
    centre = matplotlib.colors.to_rgb(palette.DIVERGING[2])
    assert near(png(path), centre, 0.01) > 100_000


# M6.4 fix 4: the off-grid rule, one-value axes, the cell cap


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
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plotmodel, "MAX_CELLS", 400 * 400)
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


def test_a_record_without_columns_still_exports(tmp_path: Path) -> None:
    run = make(tmp_path / "run", sweep(), [["vg", "ids"]])
    del run.record["columns"]
    [path] = export(run, ["png"], tmp_path / "out")
    assert png(path) is not None


@pytest.mark.parametrize(
    ("plot_keys", "z", "least"),
    [
        ({}, lambda p: p["x"] + 2 * p["y"], 50_000),
        ({"scale": "symmetric"}, lambda p: p["x"] + p["y"] - 2, 10_000),
    ],
    ids=["sequential", "symmetric"],
)
def test_an_empty_cell_is_the_neutral_grey_not_a_value_and_a_full_map_has_none(
    tmp_path: Path, plot_keys, z, least
) -> None:
    neutral = matplotlib.colors.to_rgb(palette.EMPTY[False])

    def count(skip: set[tuple[int, int]]) -> int:
        points = grid_points(3, 3, skip=skip)
        for p in points:
            p["r"] = z(p)
        plot = {"map": True, "x": "x", "y": "y", "z": "r", **plot_keys}
        folder = tmp_path / f"run{len(skip)}"
        [path] = export(make(folder, points, [plot]), ["png"], folder / "out")
        image = png(path)
        assert (image[0, 0] == 1.0).all()  # the figure's corner is opaque white
        return near(image, neutral, 0.002)

    assert count(set()) < 1000  # only anti-aliased text edges
    assert count({(1, 1)}) > least  # one cell of nine, at 300 dpi


def test_a_picture_draws_the_labels_with_their_subscripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Axis titles, the colour bar and a family's legend say V_g as V with a g below (Q4)."""
    seen: list[tuple[str, str, str, list[str]]] = []

    def keep(figure, path: Path) -> None:
        axes = figure.axes[0]
        legend = axes.get_legend()
        seen.append(
            (
                axes.get_xlabel(),
                axes.get_ylabel(),
                figure.axes[-1].get_ylabel(),
                [t.get_text() for t in legend.get_texts()] if legend else [],
            )
        )

    monkeypatch.setattr(export_module, "_save_figure", keep)
    labelled = [
        {"name": "vg", "unit": "V", "label": {"en": "V_g", "it": "V_g"}},
        {"name": "bias", "unit": "V", "label": "V_ds"},
        {"name": "ids", "unit": "µA", "label": "i_ds"},
        {"name": "x", "unit": "V"},
        {"name": "y", "unit": "V"},
    ]
    points = [
        {"vg": i, "ids": i * g * 1.0, "bias": g, "x": i, "y": g}
        for g in (1, 2)
        for i in range(4)
    ]
    plots = [
        {"x": "vg", "y": "ids", "by": "bias"},
        {"x": "vg", "y": "ids"},
        {"map": True, "x": "vg", "y": "bias", "z": "ids"},
    ]
    run = make(tmp_path / "run", points, plots, labelled)
    export(run, ["png"], tmp_path / "out")
    family, single, grid = seen
    assert family[:2] == (r"V$_\mathregular{g}$ [V]", r"i$_\mathregular{ds}$ [µA]")
    assert family[3][0] == r"V$_\mathregular{ds}$ 1 V"
    assert single[0] == r"V$_\mathregular{g}$ [V]"
    assert grid[:2] == (r"V$_\mathregular{g}$ [V]", r"V$_\mathregular{ds}$ [V]")
    assert grid[2].startswith(r"i$_\mathregular{ds}$ [µA]")
    assert "_" not in family[0].replace("$_", "")


def test_a_plot_with_a_leg_gives_a_picture_for_each_leg_and_one_without(
    tmp_path: Path,
) -> None:
    columns = [*COLUMNS, {"name": "leg", "unit": ""}]
    up = [{"vg": i, "ids": i + 1.0, "bias": 1.0, "leg": "up"} for i in range(3)]
    back = [{"vg": 2 - i, "ids": 9.0 - i, "bias": 1.0, "leg": "back"} for i in range(3)]
    plots = [{"x": "vg", "y": "ids", "leg": "leg"}]
    legged = make(tmp_path / "a", up + back, plots, columns)
    names = sorted(p.name for p in export(legged, ["png"], tmp_path / "a-out"))
    assert names == ["vg-ids-back.png", "vg-ids-up.png"]
    plain = make(tmp_path / "b", [{**p, "leg": ""} for p in up], plots, columns)
    assert [p.name for p in export(plain, ["png"], tmp_path / "b-out")] == [
        "vg-ids.png"
    ]


def figures(monkeypatch: pytest.MonkeyPatch) -> list:
    """The figures the next export draws, kept instead of saved."""
    seen: list = []
    monkeypatch.setattr(export_module, "_save_figure", lambda f, path: seen.append(f))
    return seen


def lines_of(axes) -> list:
    """The data lines of ``axes``, not the reference lines."""
    return [ln for ln in axes.lines if ln.get_gid() != "reference"]


def test_png_right_axis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``y2`` is a second axis (twinx) in its own named colour, with its title and one legend."""
    seen = figures(monkeypatch)
    plot = {"x": "vg", "y": "ids", "y2": "igs", "y2_title": "Leak_g", "title": "Both"}
    export(make(tmp_path / "a", sweep(), [plot]), ["png"], tmp_path / "out")
    (figure,) = seen
    left, right = figure.axes
    (one,), (two,) = lines_of(left), lines_of(right)
    assert list(two.get_ydata()) == [-i for i in range(5)]  # igs in µA, as stored
    assert one.get_color() == palette.curve_colour(0)
    assert two.get_color() == palette.named("green")
    assert right.get_ylabel() == r"Leak$_\mathregular{g}$ [µA]"
    assert left.get_ylabel() == "ids [µA]"
    assert left.get_title().startswith("Both · ")
    assert [t.get_text() for t in right.get_legend().get_texts()] == [
        "ids [µA]",
        "igs [µA]",
    ]
    # a family beside a right column: the left in blue, the right in green, a shade a value
    points = [{**p, "bias": b} for b in (1.0, 2.0) for p in sweep(3)]
    by = {"x": "vg", "y": "ids", "y2": "igs", "by": "bias"}
    export(make(tmp_path / "b", points, [by]), ["png"], tmp_path / "out")
    left, right = seen[1].axes
    assert [ln.get_color() for ln in lines_of(left)] == [
        palette.tinted("blue", t)[0] for t in (0, 1)
    ]
    assert [ln.get_color() for ln in lines_of(right)] == [
        palette.tinted("green", t)[0] for t in (0, 1)
    ]
    assert (
        len(right.get_legend().get_texts()) == 2
    )  # one entry a value, not a value a side


def test_png_range_and_refs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ranges (in the axis' unit), titles, style, colours, reference lines and the start log keys."""
    seen = figures(monkeypatch)
    plot = {
        "x": "vg",
        "y": "ids",
        "x_range": [0.1, 0.3],
        "y_range": [1, 10],
        "x_title": "Gate_g",
        "style": "points",
        "colors": {"ids": "purple"},
        "lines": [
            {"y": 4, "label": "four"},
            {"x": 0.2, "label": "V_th"},
            {"x": 0.35, "label": "far"},
        ],
        "start": {"log_y": True},
        "last": 2,
    }
    export(make(tmp_path / "a", sweep()[1:], [plot]), ["png"], tmp_path / "out")
    (axes,) = seen[0].axes
    (data,) = lines_of(axes)
    assert axes.get_xlim() == pytest.approx((100, 300))  # mV: the range is volts
    assert axes.get_ylim() == pytest.approx((1, 10))
    assert axes.get_xlabel() == r"Gate$_\mathregular{g}$ [mV]"
    assert data.get_linestyle() == "None" and data.get_marker() == "o"
    assert data.get_color() == palette.named("purple")
    assert len(data.get_xdata()) == 4  # the whole run: "last" is a view switch
    assert axes.get_yscale() == "log"  # the start key
    horizontal, vertical, _ = [ln for ln in axes.lines if ln.get_gid() == "reference"]
    assert list(horizontal.get_ydata()) == [4, 4]
    assert list(vertical.get_xdata()) == pytest.approx([200, 200])  # mV
    assert {t.get_text() for t in axes.texts} >= {
        "four",
        r"V$_\mathregular{th}$",
        "far",
    }
    assert all(t.get_clip_on() for t in axes.texts if t.get_text() == "far")
