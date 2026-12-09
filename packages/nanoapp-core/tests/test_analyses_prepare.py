"""M8 4a: the inputs an analysis is given, read from the runs' Parquet tables in SI units."""

import importlib.util
import json
import math
import time
from pathlib import Path

import pytest

from nanoapp_core import analyses

_spec = importlib.util.spec_from_file_location(
    "analyses_support", Path(__file__).with_name("analyses_support.py")
)
support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(support)
block, plugin_of, make_run = support.analysis_block, support.plugin_of, support.make_run

FET = {"vg": "V", "ids": "A", "elapsed": "s"}


def offer_of(tmp_path, columns, runs, **kwargs):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", columns, **kwargs)])
    (offer,) = analyses.offers([plugin], runs)
    return offer


@pytest.fixture
def project(tmp_path):
    return tmp_path / "data" / "giulio" / "P"


def test_the_inputs_carry_the_run_its_parameters_and_the_chosen_columns(
    tmp_path, project
):
    run = make_run(
        project, "r1", support.sweep(4, scale=2.0), FET,
        run="id1", name="Sweep A", sample="chip 4", parameters={"vds": 0.1, "mode": "fast"},
    )  # fmt: skip
    offer = offer_of(tmp_path, {"vg": "V", "ids": "A"}, [run])
    (item,) = analyses.prepare(offer, [run])
    assert item == {
        "id": "id1",
        "name": "Sweep A",
        "sample": "chip 4",
        "fields": {},
        "parameters": {"vds": 0.1, "mode": "fast"},
        "units": {"vg": "V", "ids": "A"},
        "columns": {"vg": [-1.0, 0.0, 1.0, 2.0], "ids": [0.0, 2.0, 4.0, 6.0]},
    }
    json.dumps(item)  # it travels as JSON


def test_an_unnamed_run_is_named_by_its_folder(tmp_path, project):
    run = make_run(project, "2026-12-01_run", support.sweep(), FET)
    offer = offer_of(tmp_path, {"vg": "V"}, [run])
    assert analyses.prepare(offer, [run])[0]["name"] == "2026-12-01_run"


def test_milliamps_reach_the_analysis_as_amps(tmp_path, project):
    rows = [{"vg": 0.0, "ids": 0.1}, {"vg": 1.0, "ids": 2.5}, {"vg": 2.0, "ids": None}]
    run = make_run(project, "r1", rows, {"vg": "mV", "ids": "mA"})
    offer = offer_of(tmp_path, {"vg": "V", "ids": "A"}, [run])
    (item,) = analyses.prepare(offer, [run])
    assert item["columns"]["ids"][:2] == [
        1e-4,
        2.5e-3,
    ]  # exactly: divided, not multiplied
    assert item["columns"]["ids"][2] is None  # a gap stays a gap
    assert item["columns"]["vg"] == [0.0, 1e-3, 2e-3]
    assert item["units"] == {"vg": "V", "ids": "A"}


def test_a_column_goes_up_a_prefix_too(tmp_path, project):
    run = make_run(project, "r1", [{"i": 2.0e-6}], {"i": "A"})
    offer = offer_of(tmp_path, {"i": "uA"}, [run])
    (item,) = analyses.prepare(offer, [run])
    assert item["columns"]["i"] == [pytest.approx(2.0)]


def test_integer_columns_come_as_floats(tmp_path, project):
    run = make_run(project, "r1", [{"n": 1}, {"n": 2}], {"n": ""})
    offer = offer_of(tmp_path, {"n": ""}, [run])
    assert analyses.prepare(offer, [run])[0]["columns"]["n"] == [1.0, 2.0]


def test_a_mapping_chooses_the_run_column(tmp_path, project):
    rows = [
        {"gate": 0.0, "drain": 1.0, "other": 5.0},
        {"gate": 1.0, "drain": 2.0, "other": 6.0},
    ]
    run = make_run(project, "r1", rows, {"gate": "V", "drain": "V", "other": "V"})
    offer = offer_of(tmp_path, {"x": "V", "y": "V"}, [run])
    assert offer.mapping == {"x": "gate", "y": "gate"}  # the first of the unit, both
    (item,) = analyses.prepare(offer, [run], {"y": "other"})
    assert item["columns"] == {"x": [0.0, 1.0], "y": [5.0, 6.0]}


def test_a_mapping_to_a_column_of_another_unit_is_refused(tmp_path, project):
    run = make_run(project, "r1", support.sweep(), FET)
    offer = offer_of(tmp_path, {"vg": "V", "ids": "A"}, [run])
    with pytest.raises(
        ValueError, match=r"column 'elapsed' is in s, but the analysis needs A"
    ):
        analyses.prepare(offer, [run], {"ids": "elapsed"})


def test_a_mapping_to_a_missing_column_or_an_unknown_input_is_refused(
    tmp_path, project
):
    run = make_run(project, "r1", support.sweep(), FET)
    offer = offer_of(tmp_path, {"vg": "V"}, [run])
    with pytest.raises(ValueError, match="no column 'nope'"):
        analyses.prepare(offer, [run], {"vg": "nope"})
    with pytest.raises(ValueError, match="no input column 'zz'"):
        analyses.prepare(offer, [run], {"zz": "vg"})


def test_a_text_column_is_refused(tmp_path, project):
    run = make_run(project, "r1", [{"label": "a"}, {"label": "b"}], {"label": "V"})
    offer = offer_of(tmp_path, {"x": "V"}, [run])
    with pytest.raises(ValueError, match="holds text, not numbers"):
        analyses.prepare(offer, [run])


def test_an_optional_column_missing_from_a_run_is_left_out(tmp_path, project):
    both = make_run(
        project, "r1", [{"vg": 0.0, "vds": 0.1}], {"vg": "V", "vds": "V"}, run="a"
    )
    only = make_run(project, "r2", [{"vg": 0.0}], {"vg": "V"}, run="b")
    offer = offer_of(tmp_path, {"vg": "V", "vds": "V"}, [both], optional=("vds",))
    assert offer.mapping == {"vg": "vg", "vds": "vds"}
    first, second = analyses.prepare(offer, [both, only])
    assert set(first["columns"]) == {"vg", "vds"}
    assert set(second["columns"]) == {"vg"}
    assert second["units"] == {"vg": "V"}


def test_an_optional_column_nobody_picked_is_left_out(tmp_path, project):
    run = make_run(project, "r1", [{"vg": 0.0, "x": 1.0}], {"vg": "V", "x": "V"})
    offer = offer_of(tmp_path, {"vg": "V", "vds": "V"}, [run], optional=("vds",))
    assert offer.mapping == {"vg": "vg"}
    assert set(analyses.prepare(offer, [run])[0]["columns"]) == {"vg"}


def test_a_needed_column_missing_from_the_mapping_is_refused(tmp_path, project):
    run = make_run(project, "r1", support.sweep(), FET)
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    (offer,) = analyses.offers([plugin], [run])
    import dataclasses

    bare = dataclasses.replace(
        offer, columns=tuple(dataclasses.replace(c, pick=None) for c in offer.columns)
    )
    with pytest.raises(ValueError, match="No column was chosen for 'vg'"):
        analyses.prepare(bare, [run])


def test_several_runs_come_in_the_order_given(tmp_path, project):
    a = make_run(project, "r1", support.sweep(2), FET, run="a")
    b = make_run(project, "r2", support.sweep(3), FET, run="b")
    offer = offer_of(tmp_path, {"vg": "V"}, [b, a])
    assert [i["id"] for i in analyses.prepare(offer, [b, a])] == ["b", "a"]


LENGTH = {
    "name": "length",
    "type": "float",
    "optional": True,
    "unit": "m",
    "remember": "sample",
}


def test_each_run_carries_the_sample_fields_of_its_own_sample(tmp_path, project):
    runs = [
        make_run(project, f"r{i}", support.sweep(2), FET, run=f"id{i}", sample=sample)
        for i, sample in enumerate(["A", "B", "A", ""])
    ]
    offer = offer_of(tmp_path, {"vg": "V"}, runs, parameters=[LENGTH])
    values = {"A": {"length": 5e-5, "other": 1}, "B": {"length": 1e-4}}
    items = analyses.prepare(offer, runs, values=values)
    assert [i["fields"] for i in items] == [
        {"length": 5e-5},
        {"length": 1e-4},
        {"length": 5e-5},
        {},
    ]
    assert [i["fields"] for i in analyses.prepare(offer, runs)] == [{}] * 4


def _make_running(run):
    """Turn a sealed run into one still being recorded: journal, no table, state running."""
    (run / "points.parquet").unlink()
    (run / "points.jsonl").write_text(
        "".join(json.dumps(p) + "\n" for p in support.sweep(2)), encoding="utf-8"
    )
    data = json.loads((run / "run.json").read_text(encoding="utf-8"))
    data["state"] = "running"
    (run / "run.json").write_text(json.dumps(data), encoding="utf-8")


def _bytes_of(folder):
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def test_a_run_still_recording_is_not_read_nor_sealed(tmp_path, project):
    run = make_run(project, "r1", support.sweep(3), FET)
    offer = offer_of(tmp_path, {"vg": "V"}, [run])
    _make_running(run)
    before = _bytes_of(run)
    with pytest.raises(ValueError, match="still being recorded"):
        analyses.prepare(offer, [run])
    assert _bytes_of(run) == before  # not sealed, not marked interrupted


def test_a_run_of_100_000_points_is_prepared_and_encoded_in_well_under_2_s(
    tmp_path, project
):
    rows = [{"vg": i * 1e-3, "ids": math.sin(i), "vds": 0.1} for i in range(100_000)]
    run = make_run(project, "r1", rows, {"vg": "V", "ids": "mA", "vds": "V"})
    offer = offer_of(tmp_path, {"vg": "V", "ids": "A", "vds": "V"}, [run])
    # CPU time, not wall time: the bound is the work's cost, and a busy machine that
    # deschedules the process must not count as the work being slow.
    start = time.process_time()
    payload = analyses.prepare(offer, [run])
    text = json.dumps(payload)
    elapsed = time.process_time() - start
    assert len(payload[0]["columns"]["vg"]) == 100_000 and len(text) > 1_000_000
    assert elapsed < 2.0, f"{elapsed:.2f} s"
