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
from tests.run_support import ready_with_plot as ready, RunSet, open_lockin
from tools.fakes.run import FakeControl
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
    until(lambda: rs.run.view["started"] == 100.0, what="the run to begin")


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
    until(lambda: run_set.run.view["state"] == "done", what="the result")
    assert run_set.run.view["kept"] == [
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
    until(lambda: run_set.run.view["state"] == "failed", what="the result")
    assert run_set.run.view["keepZeroed"] == ["gate"]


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
    roles = new[0][1]["picks"]
    assert all(item.pop("units") == {} for items in roles.values() for item in items)
    assert roles == {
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


def test_the_run_bridge_puts_the_old_picks_back(run_set: RunSet) -> None:
    open_lockin(run_set)
    run_set.runs.parametersWanted.emit(
        run_fake.LOCKIN,
        {
            "values": {"frequency": 200.0},
            "sample": "S1",
            "picks": {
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
            "units": {"frequency": "Hz"},
        },
    )
    until(lambda: run_set.run.sample == "S1", what="the values")
    assert run_set.run.values["frequency"] == "200"
    (pick,) = run_set.run.picks["sources"]
    assert (pick["channel"], pick["atEnd"], pick["settings"]["points"]) == (
        "sr830:aux1",
        "keep",
        "21",
    )
    assert run_set.run.picks["lockin"][0]["channel"] == "sr830:ref"
    assert run_set.run.picks["meter"] == []


def test_a_channel_the_instruments_no_longer_has_is_dropped_and_shown(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    run_set.runs.parametersWanted.emit(
        run_fake.LOCKIN,
        {
            "values": {},
            "sample": "S2",
            "picks": {
                "sources": [
                    {"channel": "smu1:a", "settings": {}, "atEnd": "zero"},
                    {"channel": "gone:ch", "settings": {}, "atEnd": "zero"},
                ]
            },
            "units": {"frequency": "Hz"},
        },
    )
    until(lambda: run_set.run.sample == "S2", what="the values")
    assert [p["channel"] for p in run_set.run.picks["sources"]] == ["smu1:a"]
    until(lambda: "sources" in run_set.run.problems, what="the problem")
    problem = run_set.run.problems["sources"]
    assert (problem["code"], problem["facts"]) == (
        "not-on-instruments",
        {"channels": ["gone:ch"]},
    )


def test_settings_a_record_gives_no_unit_take_their_defaults_if_they_have_one(
    run_set: RunSet,
) -> None:
    """A record without units: a setting with none is the same, one with a unit may not be."""
    open_lockin(run_set)
    pick = {
        "channel": "sr830:aux1",
        "settings": {"points": 21, "start": 0.5},
        "atEnd": "keep",
    }
    run_set.runs.parametersWanted.emit(
        run_fake.LOCKIN,
        {"values": {}, "sample": "S1", "picks": {"sources": [pick]}, "units": {}},
    )
    until(lambda: run_set.run.sample == "S1", what="the values")
    (shown,) = run_set.run.picks["sources"]
    assert shown["channel"] == "sr830:aux1" and shown["settings"]["points"] == "21"
    assert shown["settings"]["start"] != "0.5"
