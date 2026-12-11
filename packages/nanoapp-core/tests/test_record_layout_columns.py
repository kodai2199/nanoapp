"""What a saved run records since M6.4 (F4, F6-F9, R5, R7, R14): a layout's columns and
plots, the files in `inputs/` and their hash, each role's settings, ending and what it was
left holding, the bindings taken over kept, the confirmed lines, a start that never ran."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from nanoapp_core import cli, table
from nanoapp_core.record import RECORD_FORMAT
from nanoapp_core.jsonio import read_json
from nanoapp_core.runner import _input_name

HERE = Path(__file__).resolve().parent


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rig = _load("record_m64_kept", "kept_rig.py")
picks = _load("record_m64_picks", "test_cli_picks.py")
make_rig, run, requests, token = rig.make_rig, rig.run, rig.requests, rig.token
exp, BOTH = rig.exp, rig.BOTH


def folder_of(out):
    return out.result.folder


def read(folder):
    return read_json(folder / "run.json")


@pytest.fixture
def command(tmp_path, monkeypatch, capsys):
    """`command(cfg, experiment, *args)`: the run command in this process; the run folder."""
    monkeypatch.setenv("UV_OFFLINE", "1")

    def go(cfg, experiment, *args):
        plugins = [a for p in picks.PLUGINS for a in ("--plugins", p)]
        argv = ["run", experiment, *map(str, picks.base.save_args(tmp_path))]
        code = cli.main(
            [*argv, "--settings", str(cfg), *map(str, plugins), *map(str, args)]
        )
        assert code == 0, capsys.readouterr().err
        (found,) = (tmp_path / "data" / "Giulio" / "FETs").glob("*/run.json")
        found = found.parent
        return found

    return go


def test_a_fixed_run_has_no_layout_flag_and_records_that_it_ran(
    make_rig, tmp_path, run
):
    out = run(rig.two_rig(make_rig, tmp_path), BOTH, exp("uses_gate"))
    record = read(folder_of(out))
    assert record["format"] == RECORD_FORMAT
    assert "layout" not in record and "confirmation" not in record
    assert record["columns"] == [
        {"name": "vg", "unit": "V", "label": "Vg"},
        {"name": "elapsed", "unit": "s"},
    ]
    assert record["ran"] is True and record["source"]["bench"]["started_kept"] == []
    assert "problems" not in record


def test_a_layout_run_records_the_columns_and_plots_the_layout_gave(tmp_path, command):
    folder = command(
        picks.lock_in_bench(tmp_path),
        picks.SWEEP,
        "--set",
        "tau=0.01",
        "--pick",
        "sources=lockin1:aux3,lockin1:aux1",
        "--setting",
        "sources[0].use=inner",
        "--setting",
        "sources[0].points=3",
        "--setting",
        "sources[1].value=0.5",
        "--end",
        "sources[1]=keep",
    )
    record = read(folder)
    assert record["layout"] is True
    names = [c["name"] for c in record["columns"]]
    assert names[:2] == ["aux3", "aux1"] and names[-1] == "elapsed"
    assert "X" in names and record["plots"]
    by_name = {r["name"]: r for r in record["source"]["bench"]["roles"]}
    assert set(by_name) >= {"lockin", "sources[0]", "sources[1]"}
    first, second = by_name["sources[0]"], by_name["sources[1]"]
    assert (first["instrument"], first["channel"]) == ("lockin1", "aux3")
    # a setting its `when` hides is left out
    assert first["settings"]["use"] == "inner" and "value" not in first["settings"]
    assert first["settings"]["points"] == 3
    assert second["settings"]["value"] == 0.5 and "points" not in second["settings"]
    assert second["at_end"] == "keep" and first["at_end"] == "zero"
    assert second["kept"] == {"value": 0.5, "unit": "V"}
    assert first["kept"] is None
    assert first["limit_units"] == {
        "max_level": "V",
        "max_step": "V",
        "step_delay": "s",
    }
    assert not (folder / "inputs").exists()
    # the table and the export read the layout's record
    stored = table.open_run(folder)
    assert stored.table().column_names[:2] == ["aux3", "aux1"]
    assert stored.units["aux3"] == "V"
    exported = {p.name for p in (folder / "exports").iterdir()}
    assert {"points.csv", "aux3-X-Y.png", "aux3-R.png"} <= exported


def test_a_run_that_ended_before_the_layout_has_no_columns_and_no_plots(
    make_rig, tmp_path, run
):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("flaky_layout"))
    record = read(folder_of(out))
    assert record["layout"] is True
    assert record["columns"] == [] and record["plots"] == []
    assert record["ran"] is False
    stored = table.open_run(folder_of(out))
    assert stored.table().num_rows == 0 and stored.units == {}


def test_a_pulses_run_keeps_its_file_in_inputs_with_the_hash(tmp_path, command):
    voltages = tmp_path / "volts.csv"
    data = b"gate\n0.0\n1.0\n"
    voltages.write_bytes(data)
    folder = command(
        picks.source_meter_bench(tmp_path),
        picks.PULSES,
        "--set",
        f"voltages=@{voltages}",
        "--set",
        "bias_points=2",
    )
    assert (folder / "inputs" / "volts.csv").read_bytes() == data
    (row,) = [p for p in read(folder)["parameters"] if p["name"] == "voltages"]
    assert row == {
        "name": "voltages",
        "value": "volts.csv",
        "unit": "",
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "path": "inputs/volts.csv",
    }
    json.dumps(read(folder))
    assert list(
        p.name for p in folder.iterdir() if p.is_dir() and p.name != "exports"
    ) == ["inputs"]


def test_two_files_with_one_name_do_not_overwrite_each_other():
    taken: set[str] = set()
    assert _input_name("v.csv", taken) == "v.csv"
    assert _input_name("v.csv", taken) == "v (2).csv"
    assert _input_name("V.csv", taken) == "V (3).csv"
    with pytest.raises(OSError):
        _input_name("../v.csv", taken)


def test_a_parameter_hidden_by_when_is_not_recorded_and_a_file_is_not_a_value(tmp_path):
    from nanoapp_core.runner import Runner
    from nanoapp_sdk.tooling.manifest import ExperimentSpec
    from nanoapp_sdk.declare.params import File

    declared = ExperimentSpec(
        "m:x",
        "X",
        parameters=(
            {"name": "use", "type": "str", "unit": ""},
            {"name": "v", "type": "float", "unit": "V"},
            {"name": "f", "type": "file", "unit": ""},
        ),
    )
    values = {
        "use": "inner",
        "f": File("a.csv", b"1\n"),
    }  # `v` is hidden: not in values
    rows = Runner._record_parameters(declared, values, ["use", "f"], tmp_path)
    assert [r["name"] for r in rows] == ["use", "f"]
    assert rows[1]["path"] == "inputs/a.csv" and rows[1]["size"] == 2
    assert (tmp_path / "inputs" / "a.csv").read_bytes() == b"1\n"


def test_a_channel_left_kept_is_in_the_record_and_a_take_over_says_so(
    make_rig, tmp_path, run, requests
):
    bench = rig.two_rig(make_rig, tmp_path)
    first = run(bench, BOTH, exp("keeps_gate"), {"level": 0.5})
    roles = {r["name"]: r for r in read(folder_of(first))["source"]["bench"]["roles"]}
    assert roles["gate"]["at_end"] == "keep"
    assert roles["gate"]["kept"] == {"value": 0.5, "unit": "V"}
    assert roles["drain"]["kept"] is None
    assert read(folder_of(first))["source"]["bench"]["started_kept"] == []
    out = run(bench, BOTH, exp("refused"))
    record = read(folder_of(out))
    assert record["source"]["bench"]["started_kept"] == ["gate"]
    assert record["ran"] is False
    assert [p["field"] for p in record["problems"]] == ["level"]
    assert {r["name"]: r["kept"] for r in record["source"]["bench"]["roles"]} == {
        "gate": None,
        "drain": None,
    }


def test_the_confirmed_lines_go_into_the_record(make_rig, tmp_path, run):
    bench = rig.two_rig(make_rig, tmp_path)
    lines = ("Gate goes to 0.2 V", "Check the cable")
    out = run(bench, BOTH, exp("uses_gate"), confirmation=lines)
    assert read(folder_of(out))["confirmation"] == list(lines)
