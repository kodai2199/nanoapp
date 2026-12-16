"""The PNG export draws like the screen: its curve palette, map stops and family labels (M6.4 fix 78d D2)."""

from __future__ import annotations

import matplotlib.colors
import pyarrow as pa
from nanoapp_core import export as export_module
from nanoapp_core import palette, plotmodel


def _line_colours(table: pa.Table, spec) -> list[str]:
    from matplotlib.figure import Figure

    figure = Figure()
    axes = figure.subplots()
    export_module._draw_lines(axes, table, {}, spec)
    return [matplotlib.colors.to_hex(line.get_color()) for line in axes.get_lines()]


def test_several_curves_take_the_screens_palette_in_order() -> None:
    names = [f"y{i}" for i in range(12)]
    table = pa.table({"x": [0.0, 1.0], **{n: [1.0, 2.0] for n in names}})
    spec = plotmodel.LineSpec("x", names, None, False, False)
    assert _line_colours(table, spec) == [palette.curve_colour(i) for i in range(12)]


def test_a_family_takes_the_palette_not_a_ramp_and_its_others_are_the_grey() -> None:
    n = plotmodel.MAX_CURVES + 6
    values = [float(v) for v in range(n) for _ in range(2)]
    table = pa.table(
        {"x": [float(i) for i in range(2 * n)], "y": [1.0] * 2 * n, "g": values}
    )
    spec = plotmodel.LineSpec("x", ["y"], "g", False, False)
    colours = _line_colours(table, spec)
    kept = plotmodel.MAX_CURVES
    assert colours[:kept] == [palette.curve_colour(i) for i in range(kept)]
    assert set(colours[kept:]) == {palette.OTHERS[False]}


def test_the_map_colour_map_has_the_screens_stops_for_every_scale() -> None:
    for scale, stops in palette.STOPS.items():
        cmap = export_module._cmap(scale)
        for i, stop in enumerate(stops):
            at = i / (len(stops) - 1)
            got = matplotlib.colors.to_rgb(cmap(at))
            want = matplotlib.colors.to_rgb(stop)
            assert all(abs(a - b) < 0.01 for a, b in zip(got, want)), (scale, i)
