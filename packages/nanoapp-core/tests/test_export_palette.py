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
    values = [float(v) for v in range(30) for _ in range(2)]
    table = pa.table({"x": [float(i) for i in range(60)], "y": [1.0] * 60, "g": values})
    spec = plotmodel.LineSpec("x", ["y"], "g", False, False)
    colours = _line_colours(table, spec)
    assert colours[:24] == [palette.curve_colour(i) for i in range(24)]
    assert set(colours[24:]) == {palette.OTHERS[False]}


def test_a_family_of_four_has_the_fourth_hue_of_the_screen() -> None:
    table = pa.table(
        {
            "x": [0.0, 1.0] * 4,
            "y": [1.0] * 8,
            "g": [0.0] * 2 + [1.0] * 2 + [2.0] * 2 + [3.0] * 2,
        }
    )
    spec = plotmodel.LineSpec("x", ["y"], "g", False, False)
    assert _line_colours(table, spec)[3] == palette.CURVE_HUES[False][3]


def test_the_map_colour_map_has_the_screens_stops_for_every_scale() -> None:
    for scale, stops in palette.STOPS.items():
        cmap = export_module._cmap(scale)
        for i, stop in enumerate(stops):
            at = i / (len(stops) - 1)
            got = matplotlib.colors.to_rgb(cmap(at))
            want = matplotlib.colors.to_rgb(stop)
            assert all(abs(a - b) < 0.01 for a, b in zip(got, want)), (scale, i)


def test_the_family_label_uses_the_columns_label() -> None:
    labels = {"vg": "Vg"}
    units = {"vg": "V"}
    assert export_module._family_label("vg", -10.0, units, labels) == "Vg -10 V"
    # a language mapping gives its English text, as the other exports' titles do
    labels = {"vg": {"en": "Gate", "it": "Gate it"}}
    assert export_module._family_label("vg", 2.0, units, labels) == "Gate 2 V"


def test_the_png_export_hands_the_columns_labels_to_the_family_legend(
    tmp_path, monkeypatch
) -> None:
    from nanoapp_core.record import RecordWriter
    from nanoapp_core.table import open_run, seal

    record = {
        "run": "r1",
        "name": "S",
        "made_by": {"kind": "experiment", "name": "E"},
        "source": {"bench": {}},
        "columns": [
            {"name": "vg", "unit": "V", "label": {"en": "Gate", "it": "Gate it"}},
            {"name": "ids", "unit": "A"},
            {"name": "bias", "unit": "V", "label": "Vg"},
        ],
        "plots": [{"x": "vg", "y": "ids", "by": "bias"}],
        "started": "2026-11-28T13:02:13.512+00:00",
        "safe": True,
    }
    folder = tmp_path / "run"
    folder.mkdir()
    writer = RecordWriter(folder, record)
    writer.points(
        [{"vg": 0.0, "ids": 1.0, "bias": -10.0}, {"vg": 1.0, "ids": 2.0, "bias": -10.0}]
    )
    writer.close(state="done", ended=record["started"], safe=True)
    seal(folder, writer.record)
    seen = {}
    real = export_module._draw_lines

    def spy(axes, table, units, spec, labels=None):
        seen["legend"] = [export_module._family_label("bias", -10.0, units, labels)]
        return real(axes, table, units, spec, labels)

    monkeypatch.setattr(export_module, "_draw_lines", spy)
    export_module.export(open_run(folder), ["png"], tmp_path / "out")
    assert seen["legend"] == ["Vg -10 V"]
