"""Compare: shared plots, legend, series, directions, PNG and CSV; directions and per-axis prefixes in a run's PNG (M8 step 4b)."""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib.image
import pytest

from nanoapp_core import export as export_module
from nanoapp_core import palette
from nanoapp_core.compare import compare, legend, shared_plots, write_csv, write_png
from nanoapp_core.record import RecordWriter
from nanoapp_core.errors import Refused
from nanoapp_core.table import StoredRun, open_run, seal

STARTED = "2026-11-28T13:02:13.512+00:00"
COLUMNS = [
    {"name": "vds", "unit": "V"},
    {"name": "vg", "unit": "V"},
    {"name": "ids", "unit": "A"},
    {"name": "ig", "unit": "A"},
]
PLOTS = [["vg", "ids"], {"x": "vg", "y": "ig", "log_y": True}]
BACK = [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 1.0, 0.0]  # two cycles there and back


def make(
    folder: Path,
    name: str = "S",
    vds: float = 0.1,
    vg: list[float] | None = None,
    plots: list | None = None,
    parameters: list | None = None,
    columns: list | None = None,
    points: list[dict] | None = None,
) -> StoredRun:
    gate = vg if vg is not None else [0.0, 1.0, 2.0]
    record = {
        "run": folder.name,
        "name": name,
        "made_by": {"kind": "experiment", "name": "Transfer"},
        "source": {"bench": {}},
        "columns": columns or COLUMNS,
        "plots": PLOTS if plots is None else plots,
        "parameters": parameters or [],
        "started": STARTED,
        "safe": True,
    }
    folder.mkdir(parents=True, exist_ok=True)
    writer = RecordWriter(folder, record)
    writer.points(
        points
        or [
            {"vds": vds, "vg": v, "ids": 1e-9 * (i + 1), "ig": 2e-12 * (i + 1)}
            for i, v in enumerate(gate)
        ]
    )
    writer.close(state="done", ended=STARTED, safe=True)
    seal(folder, writer.record)
    return open_run(folder)


def param(name: str, value: object, unit: str = "") -> dict:
    return {"name": name, "value": value, "unit": unit}


def spy_axes(monkeypatch) -> list:
    seen: list = []
    real = export_module.paint_curves

    def spy(axes, *args, **kwargs):
        real(axes, *args, **kwargs)
        seen.append(axes)

    monkeypatch.setattr(export_module, "paint_curves", spy)
    return seen


def test_shared_plots_keeps_what_every_run_declares(tmp_path: Path) -> None:
    a = make(tmp_path / "a", plots=PLOTS + [["vg", "vds"]])
    b = make(tmp_path / "b", plots=[["vg", "ig"], ["vg", "ids"]])
    assert shared_plots([a, b]) == PLOTS  # first run's order and options
    assert shared_plots([a]) == PLOTS + [["vg", "vds"]]


LABELLED = [{**c, "label": "V_DS"} if c["name"] == "vds" else c for c in COLUMNS]


@pytest.mark.parametrize(
    "a, b, labels, expected",
    [
        (  # a differing parameter
            {"parameters": [param("vds", 5, "V"), param("n", 3)]},
            {"parameters": [param("vds", 0.1, "V"), param("n", 3)]},
            None,
            ["vds = 5 V", "vds = 0.1 V"],
        ),
        (
            {"vds": 0.1},
            {"vds": 0.5},
            None,
            ["vds = 0.1 V", "vds = 0.5 V"],
        ),  # a constant column
        (
            {"vds": 1.0, "columns": LABELLED},
            {"vds": 2.0, "columns": LABELLED},
            None,
            ["V_DS = 1 V", "V_DS = 2 V"],
        ),
        (  # two differing: joined with a comma
            {"vds": 0.1, "parameters": [param("temp", 20, "°C")]},
            {"vds": 0.5, "parameters": [param("temp", 30, "°C")]},
            None,
            ["temp = 20 °C, vds = 0.1 V", "temp = 30 °C, vds = 0.5 V"],
        ),
        (
            {"name": "First"},
            {"name": "Second"},
            None,
            ["First", "Second"],
        ),  # none differ
        (  # the labels given by the caller
            {"parameters": [param("vds", 5, "V")]},
            {"parameters": [param("vds", 0.1, "V")]},
            [{"vds": "Drain voltage"}] * 2,
            ["Drain voltage = 5 V", "Drain voltage = 0.1 V"],
        ),
        (  # a missing value is a dash alone
            {"parameters": [param("length", None, "m")]},
            {"parameters": [param("length", 1e-05, "m")]},
            [{"length": "Channel length"}, {}],
            ["Channel length = –", "length = 1e-05 m"],
        ),
    ],
)
def test_legend_names_what_differs_between_the_runs(tmp_path, a, b, labels, expected):
    runs = [make(tmp_path / "a", **a), make(tmp_path / "b", **b)]
    assert legend(runs, labels or ()) == expected


def test_legend_tells_units_apart(tmp_path: Path) -> None:
    a = make(tmp_path / "a", parameters=[param("g", 5, "V"), param("n", 1)])
    b = make(tmp_path / "b", parameters=[param("g", 5, "mV"), param("n", 2)])
    assert compare([a, b]).legend == ["g = 5 V, n = 1", "g = 5 mV, n = 2"]


def test_legend_names_each_sample_s_value_in_sample_order(tmp_path: Path) -> None:
    samples = {"S10": 3.0, "S2": 2.0, "S1": 1.0}
    a = make(
        tmp_path / "a", parameters=[{**param("l", None, "m"), "by_sample": samples}]
    )
    b = make(tmp_path / "b", parameters=[param("l", 5, "m")])
    assert legend([a, b]) == ["l = S1: 1 m \u00b7 S2: 2 m \u00b7 S10: 3 m", "l = 5 m"]
    words = lambda value, unit, by_sample, name: f"{value}|{unit}|{by_sample}"  # noqa: E731
    assert legend([a, b], shown=words)[1] == "l = 5|m|None"
    assert legend([a, b], shown=words)[0].startswith("l = None|m|{'S1': 1.0")


def test_legend_tells_the_callback_which_parameter_a_value_is_of(
    tmp_path: Path,
) -> None:
    a = make(tmp_path / "a", parameters=[param("regime", "linear"), param("n", 3)])
    b = make(tmp_path / "b", parameters=[param("regime", "saturation"), param("n", 4)])
    asked: list[tuple[object, str]] = []

    def words(value: object, unit: str, by_sample: object, name: str) -> str:
        asked.append((value, name))
        return f"<{value}>"

    assert legend([a, b], shown=words) == [
        "regime = <linear>, n = <3>",
        "regime = <saturation>, n = <4>",
    ]
    assert asked == [("linear", "regime"), (3, "n"), ("saturation", "regime"), (4, "n")]


def test_compare_series_and_colours(tmp_path: Path) -> None:
    runs = [
        make(tmp_path / "a", name="A", vds=1.0),
        make(tmp_path / "b", name="B", vds=2.0),
        make(tmp_path / "c", name="C", vds=3.0),
    ]
    result = compare(runs)
    assert result.runs == ["A", "B", "C"]
    assert result.legend == ["vds = 1 V", "vds = 2 V", "vds = 3 V"]
    assert [p.name for p in result.plots] == ["vg-ids", "vg-ig"]
    first = result.plots[0]
    assert (first.x, first.y, first.directions) == ("vg", "ids", False)
    assert [s.colour for s in first.series] == [
        palette.curve_colour(i) for i in range(3)
    ]
    assert [s.label for s in first.series] == result.legend
    assert first.series[0].x == [0.0, 1.0, 2.0]
    assert first.series[0].y == pytest.approx([1e-9, 2e-9, 3e-9])
    assert result.plots[1].log_y is True
    # without directions one forward segment holds every row
    assert [(g.direction, g.cycle, g.rows) for g in first.series[0].segments] == [
        ("forward", 1, [0, 1, 2])
    ]


def test_compare_of_a_series_names_and_colours_each_step_by_its_value(
    tmp_path: Path,
) -> None:
    def step(name: str, value: float, series: str = "s1") -> StoredRun:
        run = make(tmp_path / name, name=name)
        run.record["series"] = {
            "id": series,
            "step": 1,
            "of": 3,
            "value": {"name": "temperature", "unit": "K", "set": value},
        }
        return run

    # given out of order: the colour follows the value, the legend says it, whatever the runs' names
    result = compare([step("a", 300.0), step("b", 80.0), step("c", 150.0)])
    assert result.legend == [
        "temperature 300 K",
        "temperature 80 K",
        "temperature 150 K",
    ]
    assert [s.colour for s in result.plots[0].series] == [
        palette.curve_colour(slot) for slot in (2, 0, 1)
    ]
    # runs of two series are not one family: the usual legend and colours
    mixed = compare([step("d", 80.0), step("e", 150.0, series="s2")])
    assert mixed.legend == ["d", "e"]
    assert [s.colour for s in mixed.plots[0].series] == [
        palette.curve_colour(0),
        palette.curve_colour(1),
    ]


def test_compare_directions_split_there_and_back_by_cycle(tmp_path: Path) -> None:
    plots = [{"x": "vg", "y": "ids", "directions": True}]
    runs = [
        make(tmp_path / "a", vg=BACK, plots=plots),
        make(tmp_path / "b", vg=BACK, plots=plots, vds=0.2),
    ]
    plot = compare(runs).plots[0]
    assert plot.directions
    segments = plot.series[0].segments
    assert [(g.direction, g.cycle, g.rows) for g in segments] == [
        ("forward", 1, [0, 1, 2]),
        ("backward", 1, [3, 4]),
        ("forward", 2, [5, 6]),
        ("backward", 2, [7, 8]),
    ]


def test_png_one_per_shared_plot_and_log_axis(tmp_path: Path, monkeypatch) -> None:
    runs = [make(tmp_path / "a", vds=1.0), make(tmp_path / "b", vds=2.0)]
    seen = spy_axes(monkeypatch)
    paths = write_png(compare(runs), tmp_path / "out")
    assert [p.name for p in paths] == ["compare-vg-ids.png", "compare-vg-ig.png"]
    for path in paths:
        assert matplotlib.image.imread(path, format="png").shape[2] == 4
    assert [a.get_yscale() for a in seen] == ["linear", "log"]
    assert "|ig|" in seen[1].get_ylabel()
    assert len(seen[0].get_lines()) == 2
    assert [t.get_text() for t in seen[0].get_legend().get_texts()] == [
        "vds = 1 V",
        "vds = 2 V",
    ]
    # nothing is overwritten
    again = write_png(compare(runs), tmp_path / "out")
    assert not set(again) & set(paths)


def test_png_directions_draw_backward_dashed(tmp_path: Path, monkeypatch) -> None:
    plots = [{"x": "vg", "y": "ids", "directions": True}]
    runs = [
        make(tmp_path / "a", vg=BACK, plots=plots),
        make(tmp_path / "b", vg=BACK, plots=plots, vds=0.2),
    ]
    seen = spy_axes(monkeypatch)
    write_png(compare(runs), tmp_path / "out")
    styles = [line.get_linestyle() for line in seen[0].get_lines()]
    assert styles == ["-", "--", "-", "--"] * 2
    colours = [line.get_color() for line in seen[0].get_lines()]
    assert colours[0] == palette.curve_colour(0)
    assert colours[2] == palette.cycle_colour(palette.curve_colour(0), 2)
    assert colours[0] != colours[2]
    assert colours[4] == palette.curve_colour(1)


def test_png_draws_the_right_axis_and_follows_the_start_keys(
    tmp_path: Path, monkeypatch
) -> None:
    plot = {
        "x": "vg",
        "y": "ids",
        "y2": "ig",
        "title": "Gate_g",
        "y2_title": "Leak",
        "start": {"log_y": True},
        "lines": [{"y": 2e-9}],
    }
    runs = [
        make(tmp_path / n, plots=[plot], vds=v) for n, v in (("a", 1.0), ("b", 2.0))
    ]
    seen = spy_axes(monkeypatch)
    write_png(compare(runs), tmp_path / "out")
    (left,) = seen
    right = left.figure.axes[1]
    assert left.get_yscale() == right.get_yscale() == "log"  # the start key, both sides
    assert right.get_ylabel() == "Leak [A]" and left.get_title().startswith(
        r"Gate$_\mathregular{g}$ · "
    )
    assert len(left.get_lines()) == 3 and len(right.get_lines()) == 2  # a curve a run
    assert [ln.get_color() for ln in right.get_lines()] == [
        palette.curve_colour(0),
        palette.curve_colour(1),
    ]
    assert len(right.get_legend().get_texts()) == 2  # one entry a run, not a run a side


def test_csv_columns_and_rows(tmp_path: Path) -> None:
    plots = [{"x": "vg", "y": "ids", "directions": True}, ["vg", "ig"]]
    runs = [
        make(tmp_path / "a", name="A", vg=BACK, plots=plots),
        make(tmp_path / "b", name="B", vg=BACK, plots=plots, vds=0.2),
    ]
    (path,) = write_csv(compare(runs), tmp_path / "out")
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["run", "plot", "x", "y", "direction", "cycle"]
    assert len(rows) - 1 == 2 * 2 * len(BACK)  # runs x plots x points
    assert rows[1] == ["A", "vg-ids", "0.0", "1e-09", "forward", "1"]
    assert rows[4][4:] == ["backward", "1"]
    assert {r[4:] == ["", ""] for r in rows[1:] if r[1] == "vg-ig"} == {True}


def test_run_png_directions_dashed_and_per_axis_prefixes(
    tmp_path: Path, monkeypatch
) -> None:
    plots = [
        {"x": "vg", "y": "ids", "directions": True},
        {"x": "vg", "y": "ig"},
    ]
    run = make(tmp_path / "a", vg=BACK, plots=plots)
    seen = spy_axes(monkeypatch)
    export_module.export(run, ["png"], tmp_path / "out")
    first, second = seen
    styles = [line.get_linestyle() for line in first.get_lines()]
    assert styles == ["-", "--", "-", "--"]
    assert (
        len({line.get_color() for line in first.get_lines()}) == 2
    )  # a shade per cycle
    # ids reaches 9 nA, ig 18 pA: each axis its own prefix, ig does not take ids's
    assert first.get_ylabel() == "ids [nA]"
    assert second.get_ylabel() == "ig [pA]"
    assert first.get_xlabel() == "vg [V]"
    assert max(first.get_lines()[0].get_ydata()) < 1000
    assert max(second.get_lines()[0].get_ydata()) < 1000


def test_compare_by_plot_keeps_each_family_apart(tmp_path: Path) -> None:
    plots = [{"x": "vg", "y": "ids", "by": "vds"}]
    points = [
        {"vds": v, "vg": g, "ids": 1e-9 * (g + 1), "ig": 0.0}
        for v in (0.1, 0.2)
        for g in (0.0, 1.0, 2.0)
    ]
    runs = [
        make(tmp_path / "a", plots=plots, points=points),
        make(tmp_path / "b", plots=plots, points=points, parameters=[param("n", 1)]),
    ]
    segments = compare(runs).plots[0].series[0].segments
    assert [(g.curve, g.rows) for g in segments] == [(0, [0, 1, 2]), (1, [3, 4, 5])]


def test_a_run_still_recording_is_not_compared(tmp_path: Path) -> None:
    done = make(tmp_path / "a", name="A")
    going = make(tmp_path / "b", name="Live")
    going.record["state"] = "running"
    with pytest.raises(Refused, match="Live.*still being recorded"):
        compare([done, going])


def test_units_that_differ_by_a_prefix_are_converted_to_the_first_runs(
    tmp_path: Path,
) -> None:
    milli = [dict(c, unit="mA") if c["name"] == "ids" else c for c in COLUMNS]
    points = [
        {"vds": 0.1, "vg": g, "ids": 1e-6 * (g + 1), "ig": 0.0} for g in (0, 1, 2)
    ]
    runs = [
        make(tmp_path / "a", name="A"),
        make(tmp_path / "b", name="B", columns=milli, points=points),
    ]
    first = compare(runs).plots[0]
    assert first.y_unit == "A"
    assert first.series[0].y == pytest.approx([1e-9, 2e-9, 3e-9])
    assert first.series[1].y == pytest.approx([1e-9, 2e-9, 3e-9])  # 1e-6 mA, in A


def test_a_plot_whose_units_are_not_the_same_quantity_is_left_out_and_said(
    tmp_path: Path,
) -> None:
    volts = [dict(c, unit="V") if c["name"] == "ig" else c for c in COLUMNS]
    runs = [make(tmp_path / "a", name="A"), make(tmp_path / "b", columns=volts)]
    result = compare(runs)
    assert [p.name for p in result.plots] == ["vg-ids"]
    assert len(result.notes) == 1 and "ig" in result.notes[0]
    assert "A" in result.notes[0] and "V" in result.notes[0]
    [(x, y, found)] = (
        result.clashes
    )  # the facts behind the sentence, for a window to say its own way
    assert (x, y) == ("vg", "ig") and found == [("ig", "A", "V")]


def test_a_plot_with_right_axis_columns_is_shared_with_a_series_each(
    tmp_path: Path,
) -> None:
    plots = [{"x": "vg", "y": "ids", "y2": ["ig", "vds"]}]
    runs = [make(tmp_path / n, name=n, plots=plots) for n in "ab"]
    (one,) = compare(runs).plots
    assert [[s.run for s in group] for group in one.y2] == [["a", "b"], ["a", "b"]]
    assert one.y2_units == ["A", "V"] and not one.options.colors


def test_a_run_without_a_right_axis_column_is_left_out_of_it_not_called_a_unit_clash(
    tmp_path: Path,
) -> None:
    plots = [{"x": "vg", "y": "ids", "y2": ["ig"]}]
    plain = [c for c in COLUMNS if c["name"] != "ig"]
    points = [{"vds": 0.1, "vg": v, "ids": 1e-9} for v in (0.0, 1.0)]
    runs = [
        make(tmp_path / "a", name="a", plots=plots),
        make(tmp_path / "b", name="b", plots=plots, columns=plain, points=points),
    ]
    result = compare(runs)
    assert result.notes == ["“b” has no column “ig”."] and not result.clashes
    (one,) = result.plots
    assert [len(s.x) for s in one.y2[0]] == [3, 0]  # b has no ig: nothing drawn for it


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_column_one_run_lacks_is_said_and_the_others_are_drawn(
    tmp_path: Path, order: tuple[int, int]
) -> None:
    points = [{"vds": 0.1, "vg": v} for v in (0.0, 1.0)]
    runs = [
        make(tmp_path / "a", name="a"),
        make(tmp_path / "b", name="b", columns=COLUMNS[:2], points=points),
    ]
    named = [f"run {n}" for n in order]  # as the legend and the window name them
    result = compare([runs[n] for n in order], run_names=named)
    assert not result.clashes
    assert result.notes == [f"“run 1” has no column “{c}”." for c in ("ids", "ig")]
    assert [p.y_unit for p in result.plots] == ["A", "A"]
    assert [sorted(len(s.x) for s in p.series) for p in result.plots] == [[0, 3]] * 2


def test_of_two_runs_with_one_name_the_legend_tells_which_lacks_a_column(
    tmp_path: Path,
) -> None:
    points = [{"vds": n, "vg": v} for n in (0.5,) for v in (0.0, 1.0)]
    runs = [
        make(tmp_path / "a", name="a"),
        make(tmp_path / "b", name="b", columns=COLUMNS[:2], points=points),
    ]
    result = compare(runs, run_names=["same", "same"])
    label = result.legend[1]
    assert label != "same" and result.notes[0] == f"“{label}” has no column “ids”."
