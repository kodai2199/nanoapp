"""The points table and reopening a run: journal to Parquet, interrupted runs."""

from __future__ import annotations

import errno
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from nanoapp_core import record, table, tidy
from nanoapp_core.datafolder import set_notes
from nanoapp_core.errors import ProblemValueError
from nanoapp_core.export import export
from nanoapp_core.record import (
    is_recording,
    JOURNAL,
    LOG,
    RECORD_FORMAT,
    RUN_FILE,
    InstrumentsSnapshot,
    RecordWriter,
    read_log,
)
from nanoapp_core.store import Store, lock_file, read_json, unlock
from nanoapp_core.table import (
    POINTS,
    RecordFormatError,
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
    "source": {"bench": InstrumentsSnapshot(safe=True).to_json()},
}
INTERRUPTED = (
    "The run was interrupted: its ending was never written. "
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
        unlock(writer._held)  # the system frees it; the file stays
    return read_json(folder / RUN_FILE)


# --- build_table ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "kind", "expected"),
    [
        ([1.5, -2.0, 0.0], pa.float64(), [1.5, -2.0, 0.0]),
        ([1, 2, 3], pa.int64(), [1, 2, 3]),
        ([1, None, 3], pa.int64(), [1, None, 3]),
        ([1, 2.5], pa.float64(), [1.0, 2.5]),
        ([True, False], pa.bool_(), [True, False]),
        (["a", "é"], pa.string(), ["a", "é"]),
    ],
)
def test_a_column_takes_the_type_of_its_values(values, kind, expected):
    table, warnings = column(values)
    assert table.schema.field("x").type == kind
    assert table.column("x").to_pylist() == expected
    assert warnings == []


def test_nan_and_infinity_are_kept():
    table, _ = column([math.nan, math.inf, -math.inf, 1.0])
    values = table.column("x").to_pylist()
    assert math.isnan(values[0])
    assert values[1:] == [math.inf, -math.inf, 1.0]
    assert table.column("x").null_count == 0


@pytest.mark.parametrize("values", [[1, "a", 2.5, None], [True, 1]])
def test_mixed_column_becomes_text_with_a_warning(values):
    table, warnings = column(values)
    assert table.schema.field("x").type == pa.string()
    assert warnings == ["Column 'x' mixes text and numbers; it was saved as text."]


def test_missing_key_is_null_and_extra_keys_and_column_order_follow_the_record():
    table, warnings = build_table([{"vg": 1.0, "ids": 2.0}, {"vg": 2.0}], RECORD)
    assert table.column_names == ["vg", "ids", "elapsed"]
    assert table.column("elapsed").to_pylist() == [None, None]
    assert table.schema.field("elapsed").type == pa.float64()
    assert table.column("ids").to_pylist() == [2.0, None]
    assert warnings == []
    table, _ = build_table([{"a": 1.0, "b": 2.0, "zzz": 3.0}], spec("b", "a"))
    assert table.column_names == ["b", "a"]


def test_zero_points_give_an_empty_table_with_the_columns():
    table, warnings = build_table([], RECORD)
    assert table.num_rows == 0
    assert table.column_names == ["vg", "ids", "elapsed"]
    assert all(f.type == pa.float64() for f in table.schema)
    assert warnings == []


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


# --- open_run ------------------------------------------------------------------


def test_open_a_done_run(tmp_path):
    record = make_run(
        tmp_path, [{"vg": 1.0, "ids": 2.0, "elapsed": 0.1}], end={"state": "done"}
    )
    stored = open_run(tmp_path)
    assert stored.record == record and stored.interrupted_now is False
    assert stored.table().num_rows == 1
    assert stored.units == {"vg": "V", "ids": "A", "elapsed": "s"}
    assert stored.log() == read_log(tmp_path / LOG)
    assert not (tmp_path / JOURNAL).exists() and (tmp_path / POINTS).exists()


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


def test_interrupted_without_elapsed_ends_at_the_last_log_line(tmp_path):
    folder = tmp_path
    folder.mkdir(exist_ok=True)
    writer = RecordWriter(folder, RECORD)
    writer.points([{"vg": 1.0}])
    writer.log("info", "experiment", "hello", time="2026-11-28T13:05:00.000+00:00")
    for out in writer._outs:
        out.close()
    unlock(writer._held)
    stored = open_run(folder)
    assert stored.record["ended"] == "2026-11-28T13:05:00.000+00:00"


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


class Killed(BaseException):
    """The app dies here: nothing after it runs."""


def cut_short_at(patch, step: str, failure: type[BaseException]) -> None:
    """Fail the completion of a run just before `step`."""

    def fail(*args, **kwargs):
        raise failure(errno.ENOSPC, "No space left on device")

    if step == "journal-removal":  # the table is in place
        unlink = Path.unlink
        patch.setattr(
            Path,
            "unlink",
            lambda self, *a: fail() if self.name == JOURNAL else unlink(self, *a),
        )
    elif step == "log":  # the journal is gone
        patch.setattr(table, "append_log", fail)
    else:  # run.json
        write = Store.write
        patch.setattr(
            Store,
            "write",
            lambda self, data: (
                fail() if self.path.name == RUN_FILE else write(self, data)
            ),
        )


@pytest.mark.parametrize("step", ["journal-removal", "log", "record"])
@pytest.mark.parametrize("failure", [Killed, OSError])
@pytest.mark.parametrize("times", [1, 2])
def test_completing_a_run_cut_short_loses_no_point(
    tmp_path, monkeypatch, step, failure, times
):
    make_run(
        tmp_path,
        [{"vg": 1.0, "elapsed": 0.25}, {"vg": 2.0, "elapsed": 1.5}],
        crash=True,
    )
    with open(tmp_path / JOURNAL, "a", encoding="utf-8") as f:
        f.write('{"vg": 3.0, "elaps')
    with monkeypatch.context() as patch:
        cut_short_at(patch, step, failure)
        for _ in range(times):
            with pytest.raises(failure):
                open_run(tmp_path)
    for _ in range(2):
        stored = open_run(tmp_path)
        assert stored.table()["vg"].to_pylist() == [1.0, 2.0]
        assert stored.record["state"] == "interrupted"
        assert stored.record["points"] == 2
        assert stored.record["ended"] == "2026-11-28T13:02:15.012+00:00"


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


def test_an_interrupted_run_without_a_known_safety_gets_none(tmp_path):
    record = {**RECORD, "source": {"bench": InstrumentsSnapshot().to_json()}}
    make_run(tmp_path, [{"vg": 1.0}], crash=True, record=record)
    assert open_run(tmp_path).record["source"]["bench"]["safe"] is None


# the app that records a run holds a lock on it: another process leaves it alone

RECORDER = """
import json, sys
from nanoapp_core.record import RecordWriter
writer = RecordWriter(sys.argv[1], json.loads(sys.argv[2]))
writer.points([{"vg": 1.0, "elapsed": 0.5}])
print("recording", flush=True)
sys.stdin.readline()
"""


def test_a_run_another_process_records_is_left_alone(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    other = subprocess.Popen(
        [sys.executable, "-c", RECORDER, str(folder), json.dumps(RECORD)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert other.stdout.readline() == "recording\n"
        before = (folder / RUN_FILE).read_bytes()
        stored = open_run(folder)
        assert stored.record["state"] == "running" and not stored.interrupted_now
        assert stored.table().num_rows == 1  # the points can be read meanwhile
        with pytest.raises(ValueError, match="going"):
            set_notes(folder, "mine")
        with pytest.raises(tidy.Refused) as refused:
            tidy.edit_run(folder, name="n", sample="", notes="")
        assert refused.value.code == "in-run"
        assert (folder / RUN_FILE).read_bytes() == before
        assert not (folder / POINTS).exists()
    finally:
        other.kill()  # the lock goes with the process
        other.wait()
        other.stdin.close()
        other.stdout.close()
    assert (folder / "points.lock").exists()  # a killed writer leaves it
    assert open_run(folder).record["state"] == "interrupted"
    assert read_points(folder).num_rows == 1
    assert not (folder / "points.lock").exists()


def test_a_writer_holds_its_run_until_the_ending_is_written(tmp_path, monkeypatch):
    writer = RecordWriter(tmp_path, RECORD)
    write = Store.write
    seen = []

    def look(self, data):
        seen.append(is_recording(tmp_path))  # a second handle, in this process
        write(self, data)

    monkeypatch.setattr(Store, "write", look)
    writer.close(state="done")
    assert seen == [True] and not is_recording(tmp_path)


def test_the_lock_is_a_file_of_its_own_and_goes_with_the_run(tmp_path):
    writer = RecordWriter(tmp_path, RECORD)
    fd = lock_file(tmp_path / JOURNAL)  # a lock on the points would refuse their IO
    assert fd is not None and is_recording(tmp_path)
    unlock(fd)
    writer.close(state="done")
    assert not (tmp_path / "points.lock").exists()


def test_a_disk_that_cannot_lock_is_recorded_on_without_one(tmp_path, monkeypatch):
    def unable(fd, *, shared):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(record, "lock_file", lambda path: unable(0, shared=False))
    monkeypatch.setattr(record, "_lock", unable)
    writer = RecordWriter(tmp_path, RECORD)
    writer.points([{"vg": 1.0}])
    assert not is_recording(tmp_path)
    assert writer.close(state="done")["points"] == 1


def test_a_table_with_fewer_rows_than_were_recorded_is_said(tmp_path):
    make_run(tmp_path, [{"vg": 1.0}], end={"state": "done"})
    short = ["The points table holds 1 of the 2 points recorded."]
    record = {**read_json(tmp_path / RUN_FILE), "points": 2}
    assert seal(tmp_path, record) == short  # from the journal
    assert seal(tmp_path, record) == short  # the journal gone, the table as it is


@pytest.mark.parametrize("state", ["done", "running"])
@pytest.mark.parametrize("damage", ["footer", "page"])
def test_a_damaged_table_is_made_again_from_the_journal_beside_it(
    tmp_path, state, damage
):
    make_run(
        tmp_path,
        [{"vg": 1.0}, {"vg": 2.0}],
        crash=state == "running",
        end={"state": state} if state == "done" else None,
    )
    bad = b"not a table"
    if damage == "page":  # a sound footer over data that cannot be decoded
        pq.write_table(pa.table({"vg": [1.0, 2.0]}), tmp_path / POINTS)
        good = (tmp_path / POINTS).read_bytes()
        bad = good[:4] + b"\xff" * 16 + good[20:]
    (tmp_path / POINTS).write_bytes(bad)
    stored = open_run(tmp_path)
    assert stored.table().num_rows == 2 and not (tmp_path / JOURNAL).exists()
    assert (tmp_path / (POINTS + ".damaged")).read_bytes() == bad
    assert any(
        "points.parquet.damaged" in x["message"] for x in read_log(tmp_path / LOG)
    )


def test_a_damaged_table_with_nothing_beside_it_is_left(tmp_path):
    make_run(tmp_path, [], end={"state": "done"})
    (tmp_path / POINTS).write_bytes(b"not a table")
    open_run(tmp_path)
    assert (tmp_path / POINTS).read_bytes() == b"not a table"


def test_a_look_at_the_same_moment_costs_neither_side_the_lock(tmp_path, monkeypatch):
    real, busy = record.lock_file, [None, None]
    monkeypatch.setattr(
        record, "lock_file", lambda path: busy.pop() if busy else real(path)
    )
    writer = RecordWriter(tmp_path, RECORD)
    assert is_recording(tmp_path)  # the writer tried again
    writer.close(state="done")
    (tmp_path / record.LOCK).touch()
    held = [True, False, False]  # two who look at once, on Windows
    monkeypatch.setattr(record, "_lock", lambda fd: held.pop())
    monkeypatch.setattr(record, "unlock", os.close)
    assert not is_recording(tmp_path)


def test_a_lock_that_cannot_be_looked_at_leaves_a_going_run_alone(
    tmp_path, monkeypatch
):
    writer = RecordWriter(tmp_path, RECORD)
    writer.points([{"vg": 1.0}])

    def no_more_files(*args):
        raise OSError(errno.EMFILE, "Too many open files")

    with monkeypatch.context() as full:
        full.setattr(record.os, "open", no_more_files)
        assert is_recording(tmp_path)
    assert open_run(tmp_path).record["state"] == "running"
    writer.close(state="done")


def test_a_table_unreadable_for_a_moment_is_not_set_aside(tmp_path, monkeypatch):
    make_run(tmp_path, [{"vg": 1.0}], end={"state": "done"})
    pq.write_table(pa.table({"vg": [1.0]}), tmp_path / POINTS)

    read = Path.read_bytes

    def held(self):
        if self.name == POINTS:
            raise PermissionError(errno.EACCES, "in use")
        return read(self)

    with monkeypatch.context() as busy:
        busy.setattr(Path, "read_bytes", held)
        with pytest.raises(PermissionError):
            open_run(tmp_path)
    assert not list(tmp_path.glob("*.damaged")) and (tmp_path / JOURNAL).exists()


def test_a_damaged_log_keeps_no_run_from_being_completed(tmp_path):
    make_run(tmp_path, [{"vg": 1.0, "elapsed": 1.0}], crash=True)
    (tmp_path / LOG).write_text("not json\n{}\n", encoding="utf-8")
    assert open_run(tmp_path).record["state"] == "interrupted"


def test_an_ending_that_cannot_be_put_in_words_frees_the_run(tmp_path):
    writer = RecordWriter(tmp_path, RECORD)
    with pytest.raises(UnicodeEncodeError):
        writer.close(state="failed", error="\ud800")
    assert not is_recording(tmp_path)


def test_a_run_whose_points_file_is_gone_says_so_and_exports_nothing(tmp_path):
    folder = tmp_path / "r"
    make_run(folder, [{"vg": 1.0}], end={"state": "done", "ended": None})
    open_run(folder)  # sealed
    (folder / POINTS).unlink()
    (folder / JOURNAL).unlink(missing_ok=True)
    with pytest.raises(ProblemValueError) as error:
        open_run(folder).table()
    assert error.value.problem.code == "points-missing"
    with pytest.raises(ProblemValueError):
        export(open_run(folder), ["csv"])


def test_a_run_with_no_points_needs_no_points_file(tmp_path):
    folder = tmp_path / "r"
    make_run(folder, end={"state": "failed", "ended": None})
    for name in (POINTS, JOURNAL):
        (folder / name).unlink(missing_ok=True)
    assert open_run(folder).table().num_rows == 0
