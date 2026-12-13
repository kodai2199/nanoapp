"""The points table and reopening a run: journal to Parquet, interrupted runs."""

from __future__ import annotations

import json
import math
import shutil

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from nanoapp_core.record import (
    JOURNAL,
    LOG,
    RECORD_FORMAT,
    RUN_FILE,
    BenchSnapshot,
    RecordWriter,
    read_log,
)
from nanoapp_core.store import Store, read_json
from nanoapp_core.table import (
    POINTS,
    RecordFormatError,
    StoredRun,
    build_table,
    open_run,
    read_points,
    seal,
)

STARTED = "2026-11-28T13:02:13.512+00:00"
COLUMNS = [
    {"name": "vg", "unit": "V"},
    {"name": "ids", "unit": "A"},
    {"name": "elapsed", "unit": "s"},
]
RECORD = {
    "run": "r1",
    "name": "S12",
    "columns": COLUMNS,
    "made_by": {"kind": "experiment"},
    "started": STARTED,
    "source": {"bench": BenchSnapshot(safe=True).to_json()},
}
INTERRUPTED = (
    "The run was interrupted: the app stopped before it ended. "
    "Its points up to then are kept."
)
TORN = "The last point was cut off when the app stopped; it was left out."


def spec(*names: str) -> dict:
    """A record whose columns are ``names``, all in volts."""
    return {**RECORD, "columns": [{"name": n, "unit": "V"} for n in names]}


def column(values: list, name: str = "x") -> tuple[pa.Table, list[str]]:
    return build_table([{name: v} for v in values], spec(name))


def make_run(
    folder, points=(), *, end: dict | None = None, record=RECORD, crash=False
) -> dict:
    """Write a run with the record writer; ``end`` closes it, ``crash`` leaves it running."""
    folder.mkdir(parents=True, exist_ok=True)
    writer = RecordWriter(folder, record)
    writer.points(list(points))
    if end is not None:
        writer.close(**end)
    else:
        for out in writer._outs:  # the process "died": files closed, run.json untouched
            out.close()
    return read_json(folder / RUN_FILE)


# --- build_table ---------------------------------------------------------------


def test_floats():
    table, warnings = column([1.5, -2.0, 0.0])
    assert table.schema.field("x").type == pa.float64()
    assert table.column("x").to_pylist() == [1.5, -2.0, 0.0]
    assert warnings == []


def test_ints_are_int64():
    table, _ = column([1, 2, 3])
    assert table.schema.field("x").type == pa.int64()
    assert table.column("x").to_pylist() == [1, 2, 3]


def test_int_and_float_make_float64():
    table, warnings = column([1, 2.5])
    assert table.schema.field("x").type == pa.float64()
    assert table.column("x").to_pylist() == [1.0, 2.5]
    assert warnings == []


def test_bools():
    table, _ = column([True, False])
    assert table.schema.field("x").type == pa.bool_()
    assert table.column("x").to_pylist() == [True, False]


def test_text():
    table, _ = column(["a", "é"])
    assert table.schema.field("x").type == pa.string()
    assert table.column("x").to_pylist() == ["a", "é"]


def test_nan_and_infinity_are_kept():
    table, _ = column([math.nan, math.inf, -math.inf, 1.0])
    values = table.column("x").to_pylist()
    assert math.isnan(values[0])
    assert values[1:] == [math.inf, -math.inf, 1.0]
    assert table.column("x").null_count == 0


def test_mixed_column_becomes_text_with_a_warning():
    table, warnings = column([1, "a", 2.5, None])
    assert table.schema.field("x").type == pa.string()
    assert table.column("x").to_pylist() == ["1", "a", "2.5", None]
    assert warnings == ["Column 'x' mixes text and numbers; it was saved as text."]


def test_bool_with_numbers_is_a_mix():
    table, warnings = column([True, 1])
    assert table.schema.field("x").type == pa.string()
    assert len(warnings) == 1


def test_missing_key_is_null():
    table, warnings = build_table([{"vg": 1.0, "ids": 2.0}, {"vg": 2.0}], RECORD)
    assert table.column_names == ["vg", "ids", "elapsed"]
    assert table.column("elapsed").to_pylist() == [None, None]
    assert table.schema.field("elapsed").type == pa.float64()
    assert table.column("ids").to_pylist() == [2.0, None]
    assert warnings == []


def test_nulls_do_not_change_the_type():
    table, _ = column([1, None, 3])
    assert table.schema.field("x").type == pa.int64()
    assert table.column("x").to_pylist() == [1, None, 3]


def test_columns_follow_the_record_and_extra_keys_are_ignored():
    record = spec("b", "a")
    table, _ = build_table([{"a": 1.0, "b": 2.0, "zzz": 3.0}], record)
    assert table.column_names == ["b", "a"]


def test_zero_points_give_an_empty_table_with_the_columns():
    table, warnings = build_table([], RECORD)
    assert table.num_rows == 0
    assert table.column_names == ["vg", "ids", "elapsed"]
    assert all(f.type == pa.float64() for f in table.schema)
    assert warnings == []


def test_units_and_record_are_in_the_metadata():
    table, _ = build_table([{"vg": 1.0, "ids": 2.0, "elapsed": 0.1}], RECORD)
    assert table.schema.field("vg").metadata == {b"unit": b"V"}
    assert table.schema.field("elapsed").metadata == {b"unit": b"s"}
    assert json.loads(table.schema.metadata[b"nanoapp.run"]) == RECORD


# --- seal ----------------------------------------------------------------------


def test_seal_writes_parquet_and_removes_the_journal(tmp_path):
    points = [{"vg": 1.0, "ids": 2.0, "elapsed": 0.5}, {"vg": 2.0, "ids": 3.0}]
    record = make_run(tmp_path, points, end={"state": "done"})
    warnings = seal(tmp_path, record)
    assert warnings == []
    assert not (tmp_path / JOURNAL).exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([POINTS, RUN_FILE, LOG])
    table = pq.read_table(tmp_path / POINTS)
    assert table.column("vg").to_pylist() == [1.0, 2.0]
    assert table.column("elapsed").to_pylist() == [0.5, None]


def test_parquet_keeps_units_and_record(tmp_path):
    record = make_run(tmp_path, [{"vg": 1.0}], end={"state": "done"})
    seal(tmp_path, record)
    schema = pq.read_schema(tmp_path / POINTS)
    assert schema.field("ids").metadata == {b"unit": b"A"}
    assert json.loads(schema.metadata[b"nanoapp.run"]) == record


def test_seal_drops_a_torn_last_line(tmp_path):
    record = make_run(tmp_path, [{"vg": 1.0}, {"vg": 2.0}], end={"state": "done"})
    with open(tmp_path / JOURNAL, "a", encoding="utf-8") as f:
        f.write('{"vg": 3.')
    warnings = seal(tmp_path, record)
    assert warnings == [TORN]
    assert pq.read_table(tmp_path / POINTS).column("vg").to_pylist() == [1.0, 2.0]


def test_seal_reports_a_mixed_column(tmp_path):
    record = make_run(
        tmp_path, [{"vg": 1}, {"vg": "a"}], end={"state": "done"}, record=spec("vg")
    )
    assert seal(tmp_path, record) == [
        "Column 'vg' mixes text and numbers; it was saved as text."
    ]


def test_a_failed_seal_keeps_the_journal(tmp_path, monkeypatch):
    record = make_run(tmp_path, [{"vg": 1.0}], end={"state": "done"})

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pq, "write_table", boom)
    with pytest.raises(OSError, match="disk full"):
        seal(tmp_path, record)
    assert (tmp_path / JOURNAL).exists()
    assert not (tmp_path / POINTS).exists()
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


# --- read_points ---------------------------------------------------------------


def test_read_points_of_an_unsealed_run(tmp_path):
    make_run(tmp_path, [{"vg": 1.0, "ids": 2.0, "elapsed": 0.1}], crash=True)
    table = read_points(tmp_path)
    assert table.column_names == ["vg", "ids", "elapsed"]
    assert table.column("ids").to_pylist() == [2.0]
    assert table.schema.field("vg").metadata == {b"unit": b"V"}
    assert (tmp_path / JOURNAL).exists()


def test_read_points_prefers_parquet(tmp_path):
    record = make_run(tmp_path, [{"vg": 1.0}], end={"state": "done"})
    seal(tmp_path, record)
    assert read_points(tmp_path).column("vg").to_pylist() == [1.0]


# --- open_run ------------------------------------------------------------------


def test_open_a_done_run(tmp_path):
    record = make_run(
        tmp_path,
        [{"vg": 1.0, "ids": 2.0, "elapsed": 0.1}],
        end={"state": "done"},
    )
    stored = open_run(tmp_path)
    assert isinstance(stored, StoredRun)
    assert stored.folder == tmp_path
    assert stored.record == record
    assert stored.interrupted_now is False
    assert stored.table().num_rows == 1
    assert stored.units == {"vg": "V", "ids": "A", "elapsed": "s"}
    assert stored.log() == read_log(tmp_path / LOG)
    assert not (tmp_path / JOURNAL).exists()
    assert (tmp_path / POINTS).exists()


def test_open_a_done_run_whose_seal_failed_seals_it_now(tmp_path):
    record = make_run(tmp_path, [{"vg": 1.0}, {"vg": 2.0}], end={"state": "failed"})
    with open(tmp_path / JOURNAL, "a", encoding="utf-8") as f:
        f.write('{"vg"')
    stored = open_run(tmp_path)
    assert stored.interrupted_now is False
    assert stored.record["state"] == "failed"
    assert stored.table().num_rows == 2
    assert not (tmp_path / JOURNAL).exists()
    assert read_json(tmp_path / RUN_FILE) == record
    assert read_log(tmp_path / LOG)[-1]["message"] == TORN


def test_open_an_interrupted_run(tmp_path):
    make_run(
        tmp_path,
        [
            {"vg": 1.0, "ids": 2.0, "elapsed": 0.25},
            {"vg": 2.0, "ids": 3.0, "elapsed": 1.5},
        ],
        crash=True,
    )
    stored = open_run(tmp_path)
    assert stored.interrupted_now is True
    assert stored.record["state"] == "interrupted"
    assert stored.record["ended"] == "2026-11-28T13:02:15.012+00:00"
    assert stored.record["points"] == 2
    assert stored.record["source"]["bench"]["safe"] is True
    assert stored.table().num_rows == 2
    assert not (tmp_path / JOURNAL).exists()
    assert read_json(tmp_path / RUN_FILE) == stored.record
    last = read_log(tmp_path / LOG)[-1]
    assert last["level"] == "warning"
    assert last["source"] == "core"
    assert last["message"] == INTERRUPTED
    assert "time" in last


def test_an_interrupted_run_without_a_known_safety_gets_none(tmp_path):
    record = {**RECORD, "source": {"bench": BenchSnapshot().to_json()}}
    make_run(tmp_path, [{"vg": 1.0}], crash=True, record=record)
    assert open_run(tmp_path).record["source"]["bench"]["safe"] is None


def test_interrupted_without_elapsed_ends_at_the_last_log_line(tmp_path):
    folder = tmp_path
    folder.mkdir(exist_ok=True)
    writer = RecordWriter(folder, RECORD)
    writer.points([{"vg": 1.0}])
    writer.log("info", "experiment", "hello", time="2026-11-28T13:05:00.000+00:00")
    for out in writer._outs:
        out.close()
    stored = open_run(folder)
    assert stored.record["ended"] == "2026-11-28T13:05:00.000+00:00"


def test_interrupted_with_nothing_ends_at_the_start(tmp_path):
    make_run(tmp_path, crash=True)
    stored = open_run(tmp_path)
    assert stored.record["ended"] == STARTED
    assert stored.record["points"] == 0
    assert stored.table().num_rows == 0


def test_interrupted_without_a_journal_writes_an_empty_table(tmp_path):
    make_run(tmp_path, [{"vg": 1.0}], crash=True)
    (tmp_path / JOURNAL).unlink()
    stored = open_run(tmp_path)
    assert stored.interrupted_now is True
    assert stored.table().num_rows == 0
    assert (tmp_path / POINTS).exists()


def test_interrupted_with_a_torn_last_point_logs_it(tmp_path):
    make_run(tmp_path, [{"vg": 1.0, "elapsed": 0.5}], crash=True)
    with open(tmp_path / JOURNAL, "a", encoding="utf-8") as f:
        f.write('{"vg": 2.0, "elaps')
    stored = open_run(tmp_path)
    assert stored.record["points"] == 1
    messages = [line["message"] for line in read_log(tmp_path / LOG)]
    assert messages[-2:] == [INTERRUPTED, TORN]


def test_opening_twice_changes_nothing_the_second_time(tmp_path):
    make_run(tmp_path, [{"vg": 1.0, "elapsed": 0.5}], crash=True)
    first = open_run(tmp_path)
    run_json = (tmp_path / RUN_FILE).read_bytes()
    log = (tmp_path / LOG).read_bytes()
    parquet = (tmp_path / POINTS).read_bytes()
    second = open_run(tmp_path)
    assert first.interrupted_now is True
    assert second.interrupted_now is False
    assert second.record == first.record
    assert (tmp_path / RUN_FILE).read_bytes() == run_json
    assert (tmp_path / LOG).read_bytes() == log
    assert (tmp_path / POINTS).read_bytes() == parquet


def test_an_active_run_is_returned_as_is(tmp_path):
    record = make_run(tmp_path, [{"vg": 1.0, "elapsed": 0.5}], crash=True)
    run_json = (tmp_path / RUN_FILE).read_bytes()
    stored = open_run(tmp_path, active={"r1"})
    assert stored.interrupted_now is False
    assert stored.record == record
    assert stored.record["state"] == "running"
    assert (tmp_path / RUN_FILE).read_bytes() == run_json
    assert (tmp_path / JOURNAL).exists()
    assert not (tmp_path / POINTS).exists()
    assert stored.table().num_rows == 1
    assert [m["message"] for m in stored.log()] == []


def test_another_run_being_active_does_not_protect_this_one(tmp_path):
    make_run(tmp_path, [{"vg": 1.0}], crash=True)
    assert open_run(tmp_path, active={"other"}).interrupted_now is True


def test_a_moved_folder_opens(tmp_path):
    make_run(tmp_path / "a", [{"vg": 1.0, "elapsed": 0.5}], crash=True)
    (tmp_path / "deeper").mkdir()
    shutil.move(tmp_path / "a", tmp_path / "deeper" / "b")
    stored = open_run(tmp_path / "deeper" / "b")
    assert stored.folder == tmp_path / "deeper" / "b"
    assert stored.interrupted_now is True
    assert stored.table().num_rows == 1


def test_another_format_is_refused(tmp_path):
    record = make_run(tmp_path, [{"vg": 1.0}], end={"state": "done"})
    Store(tmp_path / RUN_FILE, None).write({**record, "format": 99})
    with pytest.raises(RecordFormatError) as error:
        open_run(tmp_path)
    assert str(error.value) == (
        "This run was written by another development version of NanoApp "
        f"(record format 99); this version reads format {RECORD_FORMAT} only."
    )


def test_a_folder_without_run_json_is_not_a_run(tmp_path):
    with pytest.raises(FileNotFoundError, match="not a run"):
        open_run(tmp_path)
