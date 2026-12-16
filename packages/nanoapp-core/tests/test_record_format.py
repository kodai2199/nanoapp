"""Record format 4: the common fields and one source block; any other format is refused (M8 R5)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from nanoapp_core.datafolder import DataFolder, last_parameters, set_notes
from nanoapp_core.record import (
    RECORD_FORMAT,
    RUN_FILE,
    InstrumentsSnapshot,
    Input,
    Inputs,
    Record,
    RecordFormatError,
    read_record,
)
from nanoapp_core.store import Store
from nanoapp_core.table import open_run
from nanoapp_core.tidy import Refused, edit_run

STARTED = "2026-11-28T13:02:13.512+00:00"
ENDED = "2026-11-28T13:03:13.512+00:00"
INSTRUMENTS = {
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
            "plugin": "fet-sweeps",
            "version": "0.1.0",
            "entry": "fet-sweeps:sweep",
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
        "source": {"instruments": copy.deepcopy(INSTRUMENTS)},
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


def test_a_current_format_record_reads_with_its_instruments() -> None:
    data = record2()
    record = read_record(data)
    assert isinstance(record, Record) and record.kind == "experiment"
    assert RECORD_FORMAT == 5 and record.raw == data
    assert record.made_by == data["made_by"]
    assert record.source == InstrumentsSnapshot(
        roles=INSTRUMENTS["roles"],
        started_kept=["gate"],
        instruments=INSTRUMENTS["instruments"],
        safe=False,
        not_safe=["sim:a left at 1 V"],
        no_limits=INSTRUMENTS["no_limits"],
    )
    assert record.source.to_json() == INSTRUMENTS
    assert (record.simulated, record.safe, record.not_safe, record.unlimited) == (
        True,
        False,
        ("sim:a left at 1 V",),
        ("sim:a",),
    )


@pytest.mark.parametrize(
    "source",
    [
        None,
        "instruments",
        {},
        {"instruments": None},
        {"inputs": {}},
        {"instruments": {}, "inputs": []},
        {"stuff": {}},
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


@pytest.mark.parametrize("found", [1, 3, 0, None, "5", True, 6, 99])
def test_a_record_that_is_not_format_4_or_5_is_refused(found: object) -> None:
    data = record2()
    if found is None:
        del data["format"]
    else:
        data["format"] = found
    with pytest.raises(RecordFormatError, match="another development version") as error:
        read_record(data)
    assert error.value.found == found and isinstance(error.value, ValueError)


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


# --- list, reopen, export --------------------------------------------------------
