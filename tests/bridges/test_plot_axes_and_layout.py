"""Review fixes of M6.4 step 6, batch D: plot axes, relabel, the run's layout, the experiment map."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from nanoapp_core.formcheck import FormResult
from PySide6.QtCore import QCoreApplication

from nanoapp.bridges.run.fields import _experiment_map
from nanoapp.mapfeed import MapFeed
from nanoapp_core.plotmodel import GridAxis, LineSpec, plot_spec

from nanoapp.plot import BuiltPlot, CurvesFeed, PlotFeed
from tests.bridges_support import until
from tests.run_support import RunSet, open_project
from tools.fakes.run import FakeControl, make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.runs_support")

REF = "plug:mod:exp"


def labels(ticks: list[dict[str, Any]]) -> list[str]:
    return [t["label"] for t in ticks]


# --- D1 --------------------------------------------------------------------------------------


def test_a_log_axis_scales_its_ticks_only_for_a_plain_unit(qapp: Any) -> None:
    for axis in ("x", "y"):
        feed = PlotFeed()
        setattr(feed, f"log{axis.upper()}", True)
        feed.append([1e-3, 1e-2, 1.0, 100.0], [1e-3, 1e-2, 1.0, 100.0])
        feed.flush()
        ticks = lambda: labels(getattr(feed, f"{axis}Ticks"))  # noqa: E731
        raw = ["0.001", "0.01", "0.1", "1", "10", "100"]
        setattr(feed, f"{axis}Unit", "µA")  # already prefixed
        assert ticks() == raw
        setattr(feed, f"{axis}Unit", "")  # no unit
        assert ticks() == raw
        setattr(feed, f"{axis}Unit", "A")  # plain: scaled by thousands
        assert ticks() == ["1m", "10m", "100m", "1", "10", "100"]


# --- D2 --------------------------------------------------------------------------------------


def test_the_history_tells_its_plots_again_when_the_language_changes(rig: Any) -> None:
    project = rig()
    folder = project.real("m", points=5, plots=(("vg", "i"),))
    project.reload()
    assert project.open(folder) == []
    seen: list[int] = []
    project.runs.plotsChanged.connect(lambda: seen.append(1))
    project.bridges.context.language = "it"
    project.runs.relabel()
    assert seen == [1]


# --- D3 --------------------------------------------------------------------------------------

FORM_LAYOUT = {
    "columns": [{"name": "vg", "unit": "V"}, {"name": "ids", "unit": "A"}],
    "plots": [{"x": "vg", "y": ["ids"]}],
}
RUN_LAYOUT = {
    "columns": [{"name": "f", "unit": "Hz"}, {"name": "X", "unit": "V"}],
    "plots": [{"x": "f", "y": ["X"]}, {"x": "f", "y": ["X"], "log_x": True}],
}


def ready(rs: RunSet) -> FakeControl:
    rs.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.folderName, what="the first check")
    return control


def begin(
    control: FakeControl, rs: RunSet, started: float = 100.0, **more: Any
) -> None:
    control.show(
        state="running",
        busy=True,
        run="r1",
        experiment=REF,
        title="x",
        started=started,
        folder=Path("/data/u/g/r1"),
        **more,
    )
    until(lambda: rs.run.view["started"] == started, what="the run to begin")


def titles(rs: RunSet) -> list[str]:
    return [p["title"] for p in rs.run.plots]


def announce(control: FakeControl, layout: dict[str, Any]) -> None:
    worker = threading.Thread(target=lambda: control.kwargs["on_layout"]("r1", layout))
    worker.start()
    worker.join()


def test_a_form_check_does_not_touch_the_plots_of_a_run_that_began(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    begin(control, run_set)
    announce(control, RUN_LAYOUT)
    until(lambda: len(run_set.run.plots) == 2, what="the run's plots")
    before = [p["feed"] for p in run_set.run.plots]
    for layout in (FORM_LAYOUT, None):  # what a form check that comes late gives
        late = (FormResult((), layout, None, None), (), "x")
        run_set.run._check.show(late, None)
        QCoreApplication.processEvents()
        assert titles(run_set) == ["X / f", "X / f"]
        assert [p["feed"] for p in run_set.run.plots] == before


def test_the_form_layout_still_shapes_the_plots_before_any_run(run_set: RunSet) -> None:
    control = ready(run_set)
    control.layout = FORM_LAYOUT
    run_set.run.setName("again")
    until(lambda: run_set.run._plots.layout is not None, what="the form's layout")
    begin(control, run_set)
    assert titles(run_set) == ["ids / vg"]


def test_a_new_run_without_a_layout_does_not_keep_the_earlier_runs(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    begin(control, run_set)
    announce(control, RUN_LAYOUT)
    until(lambda: len(run_set.run.plots) == 2, what="the run's plots")
    begin(control, run_set, started=200.0)
    assert titles(run_set) == ["ids / vg"]  # the manifest's


def test_a_form_check_after_a_run_is_kept_for_the_next_run(run_set: RunSet) -> None:
    control = ready(run_set)
    begin(control, run_set)
    announce(control, RUN_LAYOUT)
    until(lambda: len(run_set.run.plots) == 2, what="the run's plots")
    other = {
        "columns": [{"name": "a", "unit": "V"}, {"name": "b", "unit": "A"}],
        "plots": [{"x": "a", "y": ["b"]}],
    }
    late = (FormResult((), other, None, None), (), "x")
    run_set.run._check.show(late, None)
    assert titles(run_set) == ["X / f", "X / f"]  # the shown run is untouched
    begin(control, run_set, started=200.0)  # run 2 announced no layout
    assert titles(run_set) == ["b / a"]


def test_the_plot_shown_is_kept_within_the_rebuilt_plots(run_set: RunSet) -> None:
    control = ready(run_set)
    begin(control, run_set)
    announce(control, RUN_LAYOUT)
    until(lambda: len(run_set.run.plots) == 2, what="the run's plots")
    run_set.run.setPlot(1)
    assert run_set.run.plot == 1
    run_set.run.use_layout(REF, FORM_LAYOUT)  # one plot: nothing at 1 any more
    run_set.run._plots.run_layout = None
    run_set.run.apply_layout()
    assert len(run_set.run.plots) == 1 and run_set.run.plot == 0


# --- D4 --------------------------------------------------------------------------------------


def test_curves_appearing_are_told_at_most_ten_times_a_second(run_set: RunSet) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [make_offer(plots=({"x": "vg", "y": "ids", "by": "gate"},))],
    )
    control = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the first check")
    begin(control, run_set)
    seen: list[int] = []
    run_set.run.plotsChanged.connect(
        lambda: seen.append(len(run_set.run.plots[0]["series"]))
    )
    for i in range(12):
        run_set.run._watch.on_points("r1", [{"vg": 0.0, "ids": 1.0, "gate": float(i)}])
    assert seen and seen[0] == 1  # the first goes out at once
    assert len(seen) <= 2
    until(lambda: seen[-1] == 12, what="the last state")
    assert len(seen) <= 3


# --- D5 / D6 ---------------------------------------------------------------------------------


def test_the_experiment_map_describes_every_kind_of_plot() -> None:
    offer = make_offer(
        plots=(
            ["vg", "ids"],
            {"x": "vg", "y": ["ids", "ig"], "log_x": True},
            {"x": "vg", "y": "ids", "by": "vds", "log_y": True},
            {"map": True, "x": "vg", "y": "vds", "z": "ids", "scale": "log"},
        ),
        column_labels={"vg": {"en": "Gate", "it": "Porta"}},
    )
    plots = _experiment_map(offer, "it")["plots"]
    assert [p["kind"] for p in plots] == ["lines", "lines", "lines", "map"]
    assert [p["ys"] for p in plots] == [["ids"], ["ids", "ig"], ["ids"], ["vds"]]
    assert [p["by"] for p in plots] == [None, None, "vds", None]
    assert [p["z"] for p in plots] == [None, None, None, "ids"]
    assert [(p["logX"], p["logY"]) for p in plots] == [
        (False, False),
        (True, False),
        (False, True),
        (False, False),
    ]
    assert plots[1]["x"] == "vg" and plots[1]["y"] == "ids"  # the keys QML reads
    assert plots[1]["titleIds"] == {"x": "vg", "ys": ["ids", "ig"]}
    assert plots[1]["titleLabels"] == {"x": "Porta", "ys": ["ids", "ig"]}
    assert set(_experiment_map(offer, "it")["columns"]) == {"vg", "ids", "ig", "vds"}


def test_a_built_plot_gives_the_ids_and_labels_its_title_is_made_of() -> None:
    from PySide6.QtCore import QObject

    parent = QObject()
    spec = LineSpec("vg", ["ids", "ig"], None, False, False)
    built = BuiltPlot(spec, {"vg": {"en": "Gate", "it": "Porta"}}, {}, "it", parent)
    entry = built.entry()
    assert entry["title"] == "ids, ig / vg"
    assert entry["titleIds"] == {"x": "vg", "ys": ["ids", "ig"]}
    assert entry["titleLabels"] == {"x": "Porta", "ys": ["ids", "ig"]}
    built.relabel("en")
    assert built.entry()["titleLabels"]["x"] == "Gate"
    assert plot_spec(["a", "b"]) is not None
    built.delete()


def test_a_curve_taking_points_inside_the_extent_does_not_wake_the_others(
    qapp: Any,
) -> None:
    family = CurvesFeed("x", ["a", "b"])
    a, b = (c["feed"] for c in family.series())
    family.append_columns({"x": [0.0, 10.0], "a": [0.0, 10.0], "b": [0.0, 10.0]})
    a.flush()
    b.flush()
    assert not b._timer.isActive()
    a.append([5.0], [5.0])  # inside the extent
    assert a._timer.isActive() and not b._timer.isActive()
    a.flush()
    a.append([20.0], [20.0])  # the extent grew
    assert b._timer.isActive()


# --- D8 --------------------------------------------------------------------------------------


def test_a_declared_grid_with_a_repeated_value_is_one_column_live_and_exported(
    qapp: Any,
) -> None:
    grid = [1.0, 2.0, 2.0, 3.0]
    axis = GridAxis(grid)
    assert [axis.nearest(x) for x in (3.0, 2.0)] == [2, 1]
    assert [axis.place(x) for x in (3.0, 2.0, 9.0)] == [2, 1, None]
    feed = MapFeed(xs=grid, ys=[0.0])
    feed.append([1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [10.0, 20.0, 30.0])
    feed.flush()
    assert feed.xs == [1.0, 2.0, 3.0] and feed.columns == 3
    assert [feed.cell(c, 0) for c in range(3)] == [10.0, 20.0, 30.0]


def test_a_layout_without_labels_falls_back_to_the_manifests_column_labels(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [
            make_offer(
                plots=(["vg", "ids"],),
                column_labels={"vg": "Gate", "ids": "Current"},
            )
        ],
    )
    control = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the first check")

    def named() -> list[dict[str, Any]]:
        return [p["titleLabels"] for p in run_set.run.plots]

    begin(control, run_set)
    announce(control, FORM_LAYOUT)  # a record from before column labels existed
    until(
        lambda: named() == [{"x": "Gate", "ys": ["Current"]}],
        what="the manifest's labels",
    )
    labelled = {
        "columns": [
            {"name": "vg", "unit": "V", "label": "Own gate"},
            {"name": "ids", "unit": "A"},
        ],
        "plots": [{"x": "vg", "y": ["ids"]}],
    }
    begin(control, run_set, started=200.0)
    announce(control, labelled)
    until(
        lambda: named() == [{"x": "Own gate", "ys": ["Current"]}],
        what="the record's own label",
    )
