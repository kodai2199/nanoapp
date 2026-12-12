"""Record format 4: the common fields and one source block; any other format is refused (M8 R5)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from nanoapp_core import export as export_module
from nanoapp_core.datafolder import DataFolder, last_parameters, set_notes
from nanoapp_core.record import (
    RECORD_FORMAT,
    RUN_FILE,
    BenchSnapshot,
    Input,
    Inputs,
    Record,
    RecordFormatError,
    read_record,
)
from nanoapp_core.store import Store, read_json
from nanoapp_core.table import open_run
from nanoapp_core.tidy import Refused, edit_run

STARTED = "2026-11-28T13:02:13.512+00:00"
ENDED = "2026-11-28T13:03:13.512+00:00"
BENCH = {
    "roles": [
        {"name": "gate", "kind": "source", "instrument": "sim", "channel": "a"},
    ],
    "started_kept": ["gate"],
    "instruments": [
        {"name": "sim", "plugin": "sim-source-meter", "simulated": True},
        {"name": "m", "plugin": "k2400"},
    ],
    "safe": False,
    "not_safe": ["sim:a left at 1 V"],
    "no_limits": {"accepted": STARTED, "instruments": ["sim:a"], "text": "x"},
}


def record2(**fields: object) -> dict:
    """A run.json as the runner writes it."""
    record: dict = {
        "format": RECORD_FORMAT,
        "run": "r1",
        "name": "S12",
        "sample": "chip 4",
        "notes": "first try",
        "user": {"folder": "Giulio", "name": "Giulio"},
        "project": "Graphene",
        "made_by": {
            "kind": "experiment",
            "plugin": "transfer-curve",
            "version": "0.1.0",
            "entry": "transfer-curve:sweep",
            "name": {"en": "Transfer curve", "it": "Curva di trasferimento"},
            "sdk": "1.0",
        },
        "parameters": [{"name": "vds", "value": 0.1, "unit": "V"}],
        "columns": [{"name": "vg", "unit": "V"}, {"name": "elapsed", "unit": "s"}],
        "plots": [{"x": "vg", "y": ["elapsed"]}],
        "in_name": ["vds"],
        "started": STARTED,
        "ended": ENDED,
        "offset": "+00:00",
        "error": None,
        "app": {"core": "0.1.0"},
        "source": {"bench": copy.deepcopy(BENCH)},
        "state": "done",
        "points": 2,
    }
    record.update(fields)
    return record


def put(project: Path, folder: str, record: dict) -> Path:
    path = project / folder
    path.mkdir(parents=True)
    Store(path / RUN_FILE, None).write(record)
    points = [{"vg": 0.0, "elapsed": 0.1}, {"vg": 1.0, "elapsed": 0.2}]
    (path / "points.jsonl").write_text(
        "".join(json.dumps(p) + "\n" for p in points), encoding="utf-8"
    )
    return path


def snapshot(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


# --- reading -------------------------------------------------------------------


def test_a_format_4_record_reads_with_its_bench() -> None:
    data = record2()
    record = read_record(data)
    assert isinstance(record, Record) and record.kind == "experiment"
    assert RECORD_FORMAT == 4 and record.raw == data
    assert record.made_by == data["made_by"]
    assert record.source == BenchSnapshot(
        roles=BENCH["roles"],
        started_kept=["gate"],
        instruments=BENCH["instruments"],
        safe=False,
        not_safe=["sim:a left at 1 V"],
        no_limits=BENCH["no_limits"],
    )
    assert record.source.to_json() == BENCH
    assert (record.simulated, record.safe, record.not_safe, record.unlimited) == (
        True,
        False,
        ("sim:a left at 1 V",),
        ("sim:a",),
    )


def test_a_format_4_record_with_a_bench_that_says_little_reads_with_an_empty_bench() -> (
    None
):
    record = read_record(
        {"format": RECORD_FORMAT, "started": STARTED, "source": {"bench": {}}}
    )
    assert record.kind == "experiment" and record.made_by == {}
    assert record.source == BenchSnapshot()
    assert (record.simulated, record.safe, record.not_safe, record.unlimited) == (
        False,
        None,
        (),
        (),
    )


@pytest.mark.parametrize(
    "source",
    [
        None,
        "bench",
        {},
        {"bench": None},
        {"inputs": {}},
        {"bench": {}, "inputs": []},
        {"stuff": {}},
    ],
    ids=[
        "none",
        "text",
        "empty",
        "no-bench",
        "inputs-not-a-list",
        "both",
        "unknown-key",
    ],
)
def test_a_format_4_record_without_one_complete_source_block_is_refused(
    source: object,
) -> None:
    data = {"format": RECORD_FORMAT, "started": STARTED}
    if source is not None:
        data["source"] = source
    with pytest.raises(RecordFormatError, match="another development version"):
        read_record(data)


def test_a_record_whose_source_is_inputs() -> None:
    inputs = Inputs((Input("r1", "S12", "Giulio/Graphene/r1", {"vg": "vg"}),))
    assert Inputs.from_json(inputs.to_json()) == inputs
    data = record2(source={"inputs": inputs.to_json()})
    data["made_by"] = {**data["made_by"], "kind": "analysis"}
    record = read_record(data)
    assert record.kind == "analysis" and record.source == inputs
    assert (record.simulated, record.safe, record.not_safe, record.unlimited) == (
        False,
        None,
        (),
        (),
    )


def test_reading_a_folder_or_a_dict_gives_the_same(tmp_path: Path) -> None:
    folder = put(tmp_path, "r", record2())
    assert read_record(folder) == read_record(record2())
    assert read_record(str(folder)) == read_record(folder)


# --- other formats are refused ---------------------------------------------------


@pytest.mark.parametrize("found", [1, 3, 0, None, "4", True, 5, 99])
def test_a_record_that_is_not_format_4_is_refused(found: object) -> None:
    data = record2()
    if found is None:
        del data["format"]
    else:
        data["format"] = found
    with pytest.raises(RecordFormatError) as error:
        read_record(data)
    assert error.value.found == found and isinstance(error.value, ValueError)


def test_a_record_of_any_other_format_says_it_is_from_another_development_version() -> (
    None
):
    with pytest.raises(RecordFormatError, match="another development version"):
        read_record({"format": 1, "started": STARTED})
    with pytest.raises(RecordFormatError, match="another development version"):
        read_record({"started": STARTED})


def test_a_run_of_another_format_is_not_opened_listed_tidied_or_read_for_values(
    tmp_path: Path,
) -> None:
    user = tmp_path / "Giulio"
    old = put(
        user / "Graphene", "old", record2(format=3, state="aborted")
    )  # as 0.2.0 wrote it
    put(user / "Graphene", "new", record2())
    before = snapshot(old)
    with pytest.raises(RecordFormatError, match="another development version"):
        open_run(old)
    with pytest.raises(Refused) as refused:
        edit_run(old, name="x", sample="chip 4", notes="", active=())
    assert refused.value.code == "unreadable"
    assert "another development version" in str(refused.value)
    with pytest.raises(ValueError, match="another development version"):
        set_notes(old, "again")
    # the list leaves it out, as it does any record it cannot read; the other shows
    assert [s.folder.name for s in DataFolder(tmp_path).runs(user)] == ["new"]
    assert last_parameters(user / "Graphene", "Transfer curve") is not None
    assert snapshot(old) == before  # nothing was written


# --- tidy ----------------------------------------------------------------------


def test_tidy_keeps_every_value_and_the_format(tmp_path: Path) -> None:
    folder = put(tmp_path / "Giulio" / "Graphene", "r", record2())
    before = read_json(folder / RUN_FILE)
    new = edit_run(folder, name="S12", sample="chip 4", notes="second try", active=())
    assert new == folder  # the name did not change
    after = read_json(folder / RUN_FILE)
    assert after["format"] == 4 and after["notes"] == "second try"
    assert after["source"] == before["source"] and after["made_by"] == before["made_by"]
    for key in ("changes", "notes"):
        before.pop(key, None)
        after.pop(key, None)
    assert after == before


def test_tidy_renaming_a_run_keeps_the_source_and_who_made_it(tmp_path: Path) -> None:
    project = tmp_path / "Giulio" / "Graphene"
    folder = put(project, "r", record2())
    before = read_json(folder / RUN_FILE)
    renamed = edit_run(folder, name="renamed", sample="chip 4", notes="", active=())
    after = read_json(renamed / RUN_FILE)
    assert after["name"] == "renamed"
    assert (after["format"], after["source"], after["made_by"]) == (
        RECORD_FORMAT,
        before["source"],
        before["made_by"],
    )
    assert (
        "transfer-curve" in renamed.name
    )  # the experiment's recorded name, as a folder name


# --- list, reopen, export --------------------------------------------------------


def test_listing_shows_what_the_source_says(tmp_path: Path) -> None:
    user = tmp_path / "Giulio"
    put(user / "Graphene", "r", record2())
    (one,) = DataFolder(tmp_path).runs(user)
    assert (one.simulated, one.safe, one.not_safe, one.no_limits) == (
        True,
        False,
        ("sim:a left at 1 V",),
        ("sim:a",),
    )
    assert one.entry == "transfer-curve:sweep" and one.experiment == {
        "en": "Transfer curve",
        "it": "Curva di trasferimento",
    }


def test_listing_an_analysis_record_asks_nothing_of_a_bench(tmp_path: Path) -> None:
    user = tmp_path / "Giulio"
    data = record2(source={"inputs": [{"run": "r0", "name": "S1", "folder": "a/b"}]})
    data["made_by"] = {**data["made_by"], "kind": "analysis"}
    put(user / "Graphene", "r", data)
    (one,) = DataFolder(tmp_path).runs(user)
    assert (one.simulated, one.safe, one.not_safe, one.no_limits) == (
        False,
        None,
        (),
        (),
    )


def test_reopening_a_format_4_run_rewrites_nothing(tmp_path: Path) -> None:
    folder = put(tmp_path, "r", record2())
    run_json = (folder / RUN_FILE).read_bytes()
    stored = open_run(folder)
    assert stored.record == record2()
    assert stored.table().num_rows == 2
    assert (folder / RUN_FILE).read_bytes() == run_json


def test_an_interrupted_run_is_completed_and_stays_format_4(tmp_path: Path) -> None:
    folder = put(tmp_path, "r", record2(state="running", ended=None))
    assert open_run(folder).interrupted_now is True
    assert read_json(folder / RUN_FILE)["format"] == 4
    assert read_record(folder).source.safe is False


def test_export_title_and_files(tmp_path: Path) -> None:
    run = open_run(put(tmp_path, "r", record2()))
    title = export_module._title(run.record)
    assert title == "Transfer curve · S12 · 2026-11-28 (simulated)"
    (csv,) = export_module.export(run, ["csv"], tmp_path / "out")
    assert csv.read_text(encoding="utf-8-sig").splitlines()[0] == "vg [V],elapsed [s]"
