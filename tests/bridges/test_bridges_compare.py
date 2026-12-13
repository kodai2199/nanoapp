"""The Compare bridge on stored runs (M8 step 7b): the plots the runs share, their curves and legend, the
log axis, the PNG and CSV files in the exports folder, and what is refused."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges.compare import Compare

from tests.harness.compare import compare_run
from tests.runs_support import Rig, rig, shown_folders  # noqa: F401  (fixtures)
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def compare(rig: Callable[..., Rig]) -> Iterator[tuple[Compare, Rig]]:  # noqa: F811
    one = rig()
    bridge = Compare(one.bridges.context, one.bridges.shell)
    yield bridge, one
    bridge.shutdown()
    bridge.release()


def signals(bridge: Compare) -> tuple[list[tuple], list[tuple]]:
    refused: list[tuple] = []
    done: list[tuple] = []
    bridge.refusedProblem.connect(
        lambda action, problem: refused.append(
            (action, problem["code"], problem["facts"])
        )
    )
    bridge.done.connect(lambda *a: done.append(a))
    return refused, done


def opened(bridge: Compare, *folders: Path) -> tuple[list[tuple], list[tuple]]:
    refused, done = signals(bridge)
    bridge.open([str(one) for one in folders])
    until(
        lambda: refused or any(d[0] == "compare" for d in done), what="the comparison"
    )
    return refused, done


def two(one: Rig, **fields: Any) -> tuple[Path, Path]:
    return (
        compare_run(one.project / "a", "A", vds=0.1, **fields),
        compare_run(one.project / "b", "B", vds=0.5, scale=2.0, **fields),
    )


def test_open_gives_the_shared_plots_with_a_curve_per_run(compare) -> None:
    bridge, one = compare
    refused, _ = opened(bridge, *two(one))
    assert refused == []
    assert bridge.count == 2 and bridge.shared == 2 and not bridge.loading
    assert bridge.runs == ["A", "B"]
    plots = bridge.plots
    assert [p["name"] for p in plots] == ["vg-i", "vg-ig"]
    assert plots[0]["kind"] == "lines"
    series = plots[0]["series"]
    assert [s["colour"] for s in series if s["legend"]] == [0, 1]
    assert all(s["feed"].count > 0 for s in series)


def test_the_legend_names_what_differs(compare) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    assert [s["label"] for s in bridge.plots[0]["series"] if s["legend"]] == [
        "vds = 0.1 V",
        "vds = 0.5 V",
    ]
    assert [s["label"] for s in bridge.plots[0]["series"] if s["colour"] == 1] == [
        "vds = 0.5 V"
    ] * 4


def test_the_legend_is_the_run_names_when_nothing_differs(compare) -> None:
    bridge, one = compare
    opened(
        bridge,
        compare_run(one.project / "a", "A"),
        compare_run(one.project / "b", "B"),
    )
    assert [s["label"] for s in bridge.plots[0]["series"] if s["legend"]] == ["A", "B"]


def test_directions_draw_backward_parts_dashed(compare) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    plot = bridge.plots[0]
    assert plot["directions"] is True
    mine = [s for s in plot["series"] if s["colour"] == 0]
    assert [(s["dashed"], s["cycle"], s["legend"]) for s in mine] == [
        (False, 1, True),
        (True, 1, False),
        (False, 2, False),
        (True, 2, False),
    ]
    assert bridge.plots[1]["directions"] is False
    assert [s["dashed"] for s in bridge.plots[1]["series"]] == [False, False]


def test_a_part_goes_on_from_the_last_point_of_the_one_before(compare) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    parts = [s["feed"] for s in bridge.plots[0]["series"] if s["colour"] == 0]
    # BACK has nine points: 0 1 2 | 1 0 | 1 2 | 1 0, each part after the first starts where the last ended
    assert [f.count for f in parts] == [3, 3, 3, 3]
    assert parts[1].reading(0)["xText"].endswith("2.000 V")


def test_the_log_axis_is_the_plots_own_and_follows_into_the_figure(
    compare, tmp_path
) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    feeds = [s["feed"] for s in bridge.plots[0]["series"]]
    assert not any(f.logY for f in feeds)
    bridge.setLogY(0, True)
    assert all(f.logY for f in feeds)
    assert not any(s["feed"].logY for s in bridge.plots[1]["series"])
    assert bridge._comparison.plots[0].log_y is True
    bridge.setLogY(0, False)
    assert not any(f.logY for f in feeds)


def test_export_png_goes_to_the_first_runs_exports_folder(compare) -> None:
    bridge, one = compare
    a, b = two(one)
    opened(bridge, a, b)
    refused, done = signals(bridge)
    bridge.exportPng("")
    until(lambda: refused or done, what="the export")
    assert refused == []
    assert done == [("exportPng", str(a / "exports"))]  # two plots: the folder
    assert sorted(p.name for p in (a / "exports").iterdir()) == [
        "compare-vg-i.png",
        "compare-vg-ig.png",
    ]


def test_export_csv_writes_every_point_of_every_run(compare, tmp_path) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    target = tmp_path / "out"
    refused, done = signals(bridge)
    bridge.exportCsv(str(target))
    until(lambda: refused or done, what="the export")
    assert done == [("exportCsv", str(target / "compare.csv"))]
    with (target / "compare.csv").open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["run", "plot", "x", "y", "direction", "cycle"]
    assert len(rows) == 1 + 2 * 2 * 9
    assert {r[4] for r in rows[1:] if r[1] == "vg-i"} == {"forward", "backward"}
    assert {r[4] for r in rows[1:] if r[1] == "vg-ig"} == {""}


def test_show_opens_where_the_last_export_went(compare, shown_folders) -> None:  # noqa: F811
    bridge, one = compare
    a, b = two(one)
    opened(bridge, a, b)
    refused, done = signals(bridge)
    bridge.show("")
    assert refused[0][:2] == ("show", "not-found")  # nothing exported yet
    bridge.exportCsv("")
    until(lambda: any(d[0] == "exportCsv" for d in done), what="the export")
    bridge.show("")
    assert shown_folders == [a / "exports"]


def test_fewer_than_two_runs_is_refused(compare) -> None:
    bridge, one = compare
    refused, _ = opened(bridge, compare_run(one.project / "a", "A"))
    assert refused == [("compare", "fewer-than-two", {})]


def test_a_folder_that_is_no_run_of_the_user_is_refused(compare, tmp_path) -> None:
    bridge, one = compare
    a = compare_run(one.project / "a", "A")
    stray = compare_run(tmp_path / "elsewhere" / "x", "X")
    refused, _ = opened(bridge, a, stray)
    assert refused == [("compare", "not-found", {"what": "thing"})]
    assert bridge.count == 0


def test_runs_that_share_no_plot_say_so(compare) -> None:
    bridge, one = compare
    a = compare_run(one.project / "a", "A", plots=(("vg", "i"),))
    b = compare_run(one.project / "b", "B", plots=(("vg", "ig"),))
    refused, _ = opened(bridge, a, b)
    assert refused == [("compare", "nothing-shared", {})]
    assert bridge.shared == 0 and bridge.count == 2


def test_close_forgets_the_comparison(compare) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    bridge.close()
    assert bridge.plots == [] and bridge.runs == [] and bridge.count == 0
    refused, _ = signals(bridge)
    bridge.exportPng("")
    assert refused == [("exportPng", "nothing-compared", {})]


def test_a_second_open_replaces_the_first(compare) -> None:
    bridge, one = compare
    a, b = two(one)
    c = compare_run(one.project / "c", "C", vds=0.9)
    opened(bridge, a, b)
    opened(bridge, a, b, c)
    assert bridge.count == 3
    assert [s["label"] for s in bridge.plots[0]["series"] if s["legend"]] == [
        "vds = 0.1 V",
        "vds = 0.5 V",
        "vds = 0.9 V",
    ]


def _made_by(folder: Path, made_by: dict, parameters: list) -> Path:
    """The run in `folder` as the record of a plugin's entry (`made_by`) with `parameters`."""
    path = folder / "run.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["made_by"] = made_by
    record["parameters"] = parameters
    path.write_text(json.dumps(record), encoding="utf-8")
    return folder


ANALYSIS = {
    "kind": "analysis",
    "plugin": "fet-analyses",
    "version": "0.1.0",
    "entry": "fet_analyses:threshold_voltage",
    "name": {"en": "Threshold voltage", "it": "Tensione di soglia"},
}


def test_the_legend_words_the_parameters_by_their_declared_labels(compare) -> None:
    bridge, one = compare
    a = _made_by(
        compare_run(one.project / "a", "A"),
        ANALYSIS,
        [{"name": "channel_length", "value": None, "unit": "m"}],
    )
    b = _made_by(
        compare_run(one.project / "b", "B", scale=2.0),
        ANALYSIS,
        [{"name": "channel_length", "value": 1e-05, "unit": "m"}],
    )
    opened(bridge, a, b)
    shown = [s["label"] for s in bridge.plots[0]["series"] if s["legend"]]
    assert shown == ["Channel length = \u2013", "Channel length = 10 \u00b5m"]


def test_the_legend_labels_follow_the_apps_language(compare) -> None:
    bridge, one = compare
    one.bridges.context.language = "it"
    a = _made_by(
        compare_run(one.project / "a", "A"),
        ANALYSIS,
        [{"name": "channel_length", "value": 2e-05, "unit": "m"}],
    )
    b = _made_by(
        compare_run(one.project / "b", "B", scale=2.0),
        ANALYSIS,
        [{"name": "channel_length", "value": 1e-05, "unit": "m"}],
    )
    opened(bridge, a, b)
    shown = [s["label"] for s in bridge.plots[0]["series"] if s["legend"]]
    assert shown == [
        "Lunghezza del canale = 20 \u00b5m",
        "Lunghezza del canale = 10 \u00b5m",
    ]


def test_the_legend_labels_the_parameters_of_an_experiment_run(compare) -> None:
    bridge, one = compare
    made = {
        "kind": "experiment",
        "plugin": "transfer-curve",
        "version": "0.1.0",
        "entry": "transfer_curve:transfer_curve",
        "name": "Transfer curve",
    }
    a = _made_by(
        compare_run(one.project / "a", "A"),
        made,
        [{"name": "vds", "value": 0.1, "unit": "V"}],
    )
    b = _made_by(
        compare_run(one.project / "b", "B", scale=2.0),
        made,
        [{"name": "vds", "value": 0.5, "unit": "V"}],
    )
    opened(bridge, a, b)
    shown = [s["label"] for s in bridge.plots[0]["series"] if s["legend"]]
    assert shown == ["Drain voltage Vds = 0.1 V", "Drain voltage Vds = 0.5 V"]


def test_the_legend_names_each_sample_s_value_in_sample_order(compare) -> None:
    bridge, one = compare
    a = _made_by(
        compare_run(one.project / "a", "A"),
        ANALYSIS,
        [
            {
                "name": "channel_length",
                "value": None,
                "unit": "m",
                # newest run first, as the core writes it
                "by_sample": {"S10": 3e-05, "S2": 2e-05, "S1": 1e-05},
            }
        ],
    )
    b = _made_by(
        compare_run(one.project / "b", "B", scale=2.0),
        ANALYSIS,
        [{"name": "channel_length", "value": 1e-05, "unit": "m"}],
    )
    opened(bridge, a, b)
    shown = [s["label"] for s in bridge.plots[0]["series"] if s["legend"]]
    assert shown == [
        "Channel length = S1: 10 \u00b5m \u00b7 S2: 20 \u00b5m \u00b7 S10: 30 \u00b5m",
        "Channel length = 10 \u00b5m",
    ]


def test_a_run_still_recording_is_refused_with_the_core_code_and_the_run(
    compare,
) -> None:
    bridge, one = compare
    live = compare_run(one.project / "live", "Live")
    path = live / "run.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["state"] = "running"
    path.write_text(json.dumps(record), encoding="utf-8")
    refused, _ = opened(bridge, live, compare_run(one.project / "b", "B"))
    assert refused == [("compare", "still-recording", {"run": "Live"})]
