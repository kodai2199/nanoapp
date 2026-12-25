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


def test_the_log_axis_is_the_plots_own(compare) -> None:
    bridge, one = compare
    opened(bridge, *two(one))
    feeds = [s["feed"] for s in bridge.plots[0]["series"]]
    assert not any(f.logY for f in feeds)
    feeds[0].logY = True  # the switch of the view: every curve of the plot follows
    assert all(f.logY for f in feeds)
    assert not any(s["feed"].logY for s in bridge.plots[1]["series"])
    feeds[0].logY = False
    assert not any(f.logY for f in feeds)


def test_an_export_does_not_bring_back_a_folder_renamed_outside(compare) -> None:
    bridge, one = compare
    a, b = two(one)
    opened(bridge, a, b)
    refused, done = signals(bridge)
    a.rename(a.with_name("renamed by hand"))
    bridge.exportPng("")
    until(lambda: refused or done, what="the answer")
    assert done == [] and refused[0][:2] == ("exportPng", "not-found")
    assert not a.exists()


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


def test_the_legend_labels_the_parameters_of_an_experiment_run(compare) -> None:
    bridge, one = compare
    made = {
        "kind": "experiment",
        "plugin": "fet-sweeps",
        "version": "0.1.0",
        "entry": "fet_sweeps:transfer_curve",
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
    assert shown == ["Drain voltage V_ds = 0.1 V", "Drain voltage V_ds = 0.5 V"]
    # a legend of parameters names quantities: QML draws the subscript; a run's name stays as typed
    assert [s["quantity"] for s in bridge.plots[0]["series"] if s["legend"]] == [
        True,
        True,
    ]


def test_a_run_of_the_old_plugin_names_compares_beside_one_of_fet_sweeps(
    compare,
) -> None:
    bridge, one = compare
    old = {"kind": "experiment", "plugin": "transfer-curve", "name": "Transfer curve"}
    old["entry"] = "transfer_curve:transfer_curve"
    new = {**old, "plugin": "fet-sweeps", "entry": "fet_sweeps:transfer_curve"}
    a = _made_by(
        compare_run(one.project / "a", "A"), old, [{"name": "vds", "value": 0.1}]
    )
    b = _made_by(
        compare_run(one.project / "b", "B"), new, [{"name": "vds", "value": 0.5}]
    )
    assert opened(bridge, a, b)[0] == []
    # the old plugin is not here: its run keeps the record's words, the new one has the manifest's
    shown = [s["label"] for s in bridge.plots[0]["series"] if s["legend"]]
    assert shown == ["vds = 0.1", "Drain voltage V_ds = 0.5"]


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


def test_a_run_without_a_plots_column_is_said_in_the_windows_language(
    compare, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge, one = compare
    folders = two(one)
    for folder in folders:
        record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        record["plots"].append({"x": "vg", "y": "other"})
        (folder / "run.json").write_text(json.dumps(record), encoding="utf-8")
    refused, _ = opened(bridge, *folders)
    assert refused == []
    monkeypatch.setattr(type(bridge._context), "language", "it")
    assert [note["text"] for note in bridge.notes] == [
        "“A” non ha la colonna “other”.",
        "“B” non ha la colonna “other”.",
    ]


def test_a_run_without_its_data_file_is_named(compare) -> None:
    bridge, one = compare
    a, b = two(one)
    (b / "points.parquet").unlink()
    refused, _ = opened(bridge, a, b)
    assert refused == [("compare", "points-missing", {"file": "b/points.parquet"})]
