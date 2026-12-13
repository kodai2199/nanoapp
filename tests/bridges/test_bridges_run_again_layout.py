"""M6.4 step 6e1 on the bridges: the run's own layout reaches the live plots, the run-again button gives
back the picks of the old run, and the result says what the run left on."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from tools.fakes import run as run_fake
from nanoapp_core.store import Store, read_json
from PySide6.QtCore import QCoreApplication

from tests.bridges_support import until
from tests.run_support import RunSet, open_lockin, open_project
from tools.fakes.run import FakeControl, make_offer
from tests.runs_support import quick_run

pytest_plugins = ("tests.bridges_support", "tests.runs_support", "tests.run_support")

REF = "plug:mod:exp"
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


def begin(control: FakeControl, rs: RunSet, **more: Any) -> None:
    control.show(
        state="running",
        busy=True,
        run="r1",
        experiment=REF,
        title="x",
        started=100.0,
        folder=Path("/data/u/g/r1"),
        **more,
    )
    until(lambda: rs.run.started == 100.0, what="the run to begin")


def titles(rs: RunSet) -> list[str]:
    return [p["title"] for p in rs.run.plots]


# the run's layout --------------------------------------------------------------------


def test_the_layout_the_run_announces_replaces_the_forms(run_set: RunSet) -> None:
    control = ready(run_set)
    run_set.run.use_layout(REF, FORM_LAYOUT)
    begin(control, run_set)
    assert titles(run_set) == ["ids / vg"]
    sent = control.kwargs["on_layout"]
    worker = threading.Thread(target=lambda: sent("r1", RUN_LAYOUT))
    worker.start()
    worker.join()
    until(lambda: len(run_set.run.plots) == 2, what="the run's plots")
    assert titles(run_set) == ["X / f", "X / f"]
    assert [p["logX"] for p in run_set.run.plots] == [False, True]


def test_a_layout_of_an_earlier_run_is_ignored(run_set: RunSet) -> None:
    control = ready(run_set)
    begin(control, run_set)
    before = titles(run_set)
    control.kwargs["on_layout"]("old", RUN_LAYOUT)
    QCoreApplication.processEvents()
    assert titles(run_set) == before


def test_a_bridge_attached_late_reads_the_layout_on_the_view(run_set: RunSet) -> None:
    control = ready(run_set)
    run_set.run.use_layout(REF, FORM_LAYOUT)
    begin(control, run_set, layout=RUN_LAYOUT)
    assert len(run_set.run.plots) == 2 and titles(run_set) == ["X / f", "X / f"]


def test_a_view_without_a_layout_leaves_the_forms(run_set: RunSet) -> None:
    control = ready(run_set)
    run_set.run.use_layout(REF, FORM_LAYOUT)
    begin(control, run_set)
    assert titles(run_set) == ["ids / vg"]


# the result's kept channels ----------------------------------------------------------


def test_the_result_lists_what_the_run_left_kept(run_set: RunSet) -> None:
    control = ready(run_set)
    begin(control, run_set)
    control.show(
        state="done",
        run="r1",
        experiment=REF,
        started=100.0,
        folder=Path("/data/u/g/r1"),
        safe=True,
        kept=(("gate", "m:a", 0.5, "V"), ("sources[1]", "smu1:b", None, "V")),
    )
    until(lambda: run_set.run.result.get("state") == "done", what="the result")
    assert run_set.run.result["kept"] == [
        {"role": "gate", "channel": "m:a", "value": 0.5, "unit": "V"},
        {"role": "sources[1]", "channel": "smu1:b", "value": None, "unit": "V"},
    ]


def test_the_result_lists_the_kept_channels_the_ending_brought_to_zero(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    begin(control, run_set)
    control.show(
        state="failed",
        run="r1",
        experiment=REF,
        started=100.0,
        safe=True,
        keep_zeroed=("gate",),
    )
    until(lambda: run_set.run.result.get("state") == "failed", what="the result")
    assert run_set.run.result["keepZeroed"] == ["gate"]


def test_a_run_that_left_nothing_kept_has_an_empty_list(run_set: RunSet) -> None:
    control = ready(run_set)
    begin(control, run_set)
    control.show(state="done", run="r1", experiment=REF, started=100.0, safe=True)
    until(lambda: run_set.run.result.get("state") == "done", what="the result")
    assert run_set.run.result["kept"] == []


# Running again ---------------------------------------------------------------------------

ROWS = [
    {
        "name": "lockin",
        "kind": "LockIn",
        "instrument": "sr830",
        "channel": "ref",
        "settings": {},
        "at_end": "keep",
        "kept": None,
    },
    {
        "name": "sources[0]",
        "kind": "DCSource",
        "instrument": "smu1",
        "channel": "a",
        "settings": {"use": "outer", "value": 1.5},
        "at_end": "zero",
        "kept": None,
    },
    {
        "name": "sources[1]",
        "kind": "DCSource",
        "instrument": "sr830",
        "channel": "aux1",
        "settings": {"use": "inner", "start": 0.5, "stop": 2.0, "points": 21},
        "at_end": "keep",
        "kept": None,
    },
]


def _with_roles(project: Any, name: str, rows: list | None) -> Path:
    folder = quick_run(
        project.project / name, entry=run_fake.LOCKIN, experiment="Lock-in sweep"
    )
    record = read_json(folder / "run.json")
    if rows is None:
        record["source"]["bench"].pop("roles", None)
    else:
        record["source"]["bench"]["roles"] = rows
    Store(folder / "run.json", None).write(record)
    return folder


def test_use_values_gives_the_picks_of_the_record_in_the_forms_shape(rig) -> None:
    project = rig()
    folder = _with_roles(project, "r", ROWS)
    project.reload()
    new = []
    project.runs.parametersWanted.connect(lambda *a: new.append(a))
    project.runs.useParameters(str(folder))
    until(lambda: new, what="the values")
    assert len(new) == 1
    assert new[0][3] == {
        "lockin": [{"channel": "sr830:ref", "settings": {}, "atEnd": "keep"}],
        "sources": [
            {
                "channel": "smu1:a",
                "settings": {"use": "outer", "value": 1.5},
                "atEnd": "zero",
            },
            {
                "channel": "sr830:aux1",
                "settings": {"use": "inner", "start": 0.5, "stop": 2.0, "points": 21},
                "atEnd": "keep",
            },
        ],
    }


def test_a_record_without_roles_says_empty_roles(rig) -> None:
    project = rig()
    folder = _with_roles(project, "r", None)
    project.reload()
    new = []
    project.runs.parametersWanted.connect(lambda *a: new.append(a))
    project.runs.useParameters(str(folder))
    until(lambda: new, what="the values")
    assert len(new) == 1
    assert new[0][3] == {}


def test_the_run_bridge_puts_the_old_picks_back(run_set: RunSet) -> None:
    open_lockin(run_set)
    run_set.runs.parametersWanted.emit(
        run_fake.LOCKIN,
        {"frequency": 200},
        "S1",
        {
            "lockin": [{"channel": "sr830:ref", "settings": {}, "atEnd": "keep"}],
            "sources": [
                {
                    "channel": "sr830:aux1",
                    "settings": {
                        "use": "inner",
                        "start": 0.5,
                        "stop": 2.0,
                        "points": 21,
                    },
                    "atEnd": "keep",
                }
            ],
        },
    )
    until(lambda: run_set.run.sample == "S1", what="the values")
    assert run_set.run.values["frequency"] == "200"
    assert run_set.run.picks["sources"] == [
        {
            "channel": "sr830:aux1",
            "settings": {
                "use": "inner",
                "value": "0",
                "start": "0.5",
                "stop": "2",
                "points": "21",
            },
            "atEnd": "keep",
            "atEndDefault": "zero",
        }
    ]
    assert run_set.run.picks["lockin"][0]["channel"] == "sr830:ref"
    assert run_set.run.picks["meter"] == []


def test_a_channel_the_bench_no_longer_has_is_dropped_and_shown(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    run_set.runs.parametersWanted.emit(
        run_fake.LOCKIN,
        {},
        "S2",
        {
            "sources": [
                {"channel": "smu1:a", "settings": {}, "atEnd": "zero"},
                {"channel": "gone:ch", "settings": {}, "atEnd": "zero"},
            ]
        },
    )
    until(lambda: run_set.run.sample == "S2", what="the values")
    assert [p["channel"] for p in run_set.run.picks["sources"]] == ["smu1:a"]
    until(lambda: "sources" in run_set.run.problems, what="the problem")
    problem = run_set.run.problems["sources"]
    assert (problem["code"], problem["facts"]) == (
        "not-on-bench",
        {"channels": ["gone:ch"]},
    )


def test_empty_roles_leave_the_picks_alone(run_set: RunSet) -> None:
    open_lockin(run_set)
    before = run_set.run.picks
    run_set.runs.parametersWanted.emit(run_fake.LOCKIN, {"frequency": 300}, "S3", {})
    until(lambda: run_set.run.sample == "S3", what="the values")
    assert run_set.run.values["frequency"] == "300" and run_set.run.picks == before


def test_picks_asked_before_the_offers_are_read_wait_for_them(run_set: RunSet) -> None:
    open_lockin(run_set)
    run_set.run._edit.wanted = None
    wanted = (
        run_fake.LOCKIN,
        {},
        "S4",
        {"sources": [{"channel": "smu1:a", "settings": {}, "atEnd": "zero"}]},
    )
    run_set.run._edit.wanted = wanted
    run_set.run._edit.offers_changed()
    until(lambda: run_set.run.sample == "S4", what="the values")
    assert [p["channel"] for p in run_set.run.picks["sources"]] == ["smu1:a"]
