"""A run's points as a table: journal to Parquet, reading a run back, interrupted runs."""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from nanoapp_core.record import (
    JOURNAL,
    LOG,
    RUN_FILE,
    RecordFormatError,  # noqa: F401  (re-exported: it is raised by open_run)
    check_format,
    is_recording,
    drop_lock,
    now_iso,
    read_journal,
    read_log,
)
from nanoapp_core.errors import ProblemValueError
from nanoapp_core.store import Store, read_json, unlink
from nanoapp_sdk.problem import Problem

POINTS = "points.parquet"
_RECORD_KEY = b"nanoapp.run"
_TORN = "The last point was cut off when the app stopped; it was left out."
UNENDED = "ending-refused"  # the log key of a run whose ending could not be written
_INTERRUPTED = (
    "The run was interrupted: its ending was never written. "
    "Its points up to then are kept."
)


def _kind(value: object) -> str | None:
    """The class of a value: bool, int, float, str, or None for null and anything else is 'other'."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    return "other"


def _array(name: str, values: list[object], warnings: list[str]) -> pa.Array:
    kinds = {_kind(v) for v in values} - {None}
    if not kinds:
        return pa.array(values, type=pa.float64())
    if kinds == {"bool"}:
        return pa.array(values, type=pa.bool_())
    if kinds == {"int"}:
        return pa.array(values, type=pa.int64())
    if kinds <= {"int", "float"}:
        return pa.array(values, type=pa.float64())
    if kinds == {"str"}:
        return pa.array(values, type=pa.string())
    warnings.append(f"Column '{name}' mixes text and numbers; it was saved as text.")
    return pa.array([None if v is None else str(v) for v in values], type=pa.string())


def build_table(
    points: Sequence[Mapping[str, object]], record: Mapping
) -> tuple[pa.Table, list[str]]:
    """The points as a table with the record's columns, and any warnings.

    Types come from the values: all bool, int (int64), int and float (float64), all text, or
    all null (float64). Any other mix is saved as text with a warning. A key missing from a
    point is null. Each field carries its unit and the schema the record, as JSON.
    """
    warnings: list[str] = []
    fields = []
    arrays = []
    for column in record["columns"]:
        name = column["name"]
        array = _array(name, [point.get(name) for point in points], warnings)
        unit = column.get("unit") or ""
        fields.append(pa.field(name, array.type, metadata={b"unit": unit.encode()}))
        arrays.append(array)
    metadata = {_RECORD_KEY: json.dumps(record, ensure_ascii=False).encode()}
    schema = pa.schema(fields, metadata=metadata)
    return pa.Table.from_arrays(arrays, schema=schema), warnings


def _seal(folder: Path, record: Mapping) -> tuple[list[str], int]:
    points, torn = read_journal(folder / JOURNAL)
    if not points and (folder / POINTS).exists():
        # the journal went once this table held its points: never write nothing over them
        unlink(folder / JOURNAL)
        rows = pq.read_metadata(folder / POINTS).num_rows
        return _short(rows, record), rows
    aside = []
    if (folder / POINTS).exists() and _damaged(folder / POINTS):
        kept = Store(folder / POINTS, None).set_aside()
        aside = [f"The points table was damaged: it is kept as {kept.name}."]
    table, warnings = build_table(points, record)
    if torn:
        warnings.insert(0, _TORN)
    with Store(folder / POINTS, None).writing() as part:
        pq.write_table(table, part)
    unlink(folder / JOURNAL)
    return [*aside, *warnings, *_short(table.num_rows, record)], table.num_rows


def _short(rows: int, record: Mapping) -> list[str]:
    recorded = record.get("points") or 0
    if rows >= recorded:
        return []
    return [f"The points table holds {rows} of the {recorded} points recorded."]


def _damaged(path: Path) -> bool:
    """The table cannot be parsed. One that only cannot be read now raises OSError here."""
    data = path.read_bytes()
    try:  # from memory: an OSError of pyarrow is then a damaged page, not the disk
        pq.read_table(pa.BufferReader(data))
    except pa.ArrowInvalid, OSError:
        return True
    return False


def seal(folder: Path, record: Mapping) -> list[str]:
    """Turn the journal into ``points.parquet`` and remove the journal; return the warnings.

    The table is written to a temp file and moved into place, so it is whole or absent.
    A torn last journal line is dropped and warned about. If anything fails the journal
    stays and the exception propagates.
    """
    return _seal(Path(folder), record)[0]


def read_points(folder: Path) -> pa.Table:
    """The run's points: ``points.parquet``, else built from the journal (not yet sealed).
    `points-missing` when the record counts points and neither file is there."""
    folder = Path(folder)
    path = folder / POINTS
    if path.exists():
        return pq.read_table(path)
    record = read_json(folder / RUN_FILE)
    if record.get("points") and not (folder / JOURNAL).exists():
        raise ProblemValueError(
            Problem("points-missing", {"file": f"{folder.name}/{POINTS}"})
        )
    points, _ = read_journal(folder / JOURNAL)
    return build_table(points, record)[0]


def numbers(data: pa.Table, column: str, power: int = 0) -> list[float | None]:
    """The values of `column` as floats times ten to the `power` (a gap is None).

    ValueError when the column is missing or does not hold numbers.
    """
    if column not in data.column_names:
        raise ProblemValueError(Problem("no-column", {"column": column}))
    array = data.column(column)
    if not (pa.types.is_floating(array.type) or pa.types.is_integer(array.type)):
        raise ProblemValueError(Problem("text-column", {"column": column}))
    values = pc.cast(array, pa.float64())
    if power > 0:
        values = pc.multiply(values, float(10**power))
    elif power < 0:
        values = pc.divide(
            values, float(10**-power)
        )  # divided: 0.1 mA is exactly 1e-4 A
    return values.to_pylist()


@dataclass
class StoredRun:
    """A run opened from its folder: its record, and its table and log on demand."""

    folder: Path
    record: dict
    interrupted_now: bool

    def table(self) -> pa.Table:
        """The points, with units in the field metadata."""
        return read_points(self.folder)

    def log(self) -> list[dict]:
        """The log lines, oldest first."""
        return read_log(self.folder / LOG)

    @property
    def units(self) -> dict[str, str]:
        """Each column's unit, from the record."""
        return {
            c["name"]: c.get("unit") or "" for c in self.record.get("columns") or []
        }


def append_log(
    folder: Path, messages: Sequence[str | tuple[str, str, Mapping[str, object]]]
) -> None:
    """Append warning lines from the core to the log, after cutting off a torn last line.

    An item is the message, or ``(message, key, args)`` for a line the app can word.
    """
    path = folder / LOG
    lines = ""
    for item in messages:
        message, key, args = (item, None, None) if isinstance(item, str) else item
        line = {"time": now_iso(), "level": "warning", "source": "core"}
        line["message"] = message
        if key is not None:
            line["key"] = key
            line["args"] = dict(args or {})
        lines += json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n"
    with open(path, "a+b") as f:
        f.seek(0)
        raw = f.read()
        if raw and not raw.endswith(b"\n"):
            head, _, tail = raw.rpartition(b"\n")
            try:
                json.loads(tail.decode("utf-8"))
                keep = len(raw)
                lines = "\n" + lines
            except ValueError:  # torn: drop it
                keep = len(head) + 1 if head else 0
            f.truncate(keep)
        f.seek(0, os.SEEK_END)
        f.write(lines.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def _ended(folder: Path, record: Mapping) -> str:
    """When an interrupted run ended: the last point's elapsed, else the last log line, else its start."""
    started = record.get("started")
    points, _ = read_journal(folder / JOURNAL)
    # sealed, and run.json not yet written
    if not points and (folder / POINTS).exists():
        points = pq.read_table(folder / POINTS).to_pylist()
    elapsed = points[-1].get("elapsed") if points else None
    if started and isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool):
        try:
            end = datetime.fromisoformat(started) + timedelta(seconds=elapsed)
            return end.isoformat(timespec="milliseconds")
        except ValueError, OverflowError:
            pass
    for line in reversed(read_log(folder / LOG)):
        if isinstance(line.get("time"), str):
            return line["time"]
    return started


def open_run(folder: Path, *, active: Container[str] = ()) -> StoredRun:
    """Open a run folder. A run left ``running`` that is not in ``active``, and that no
    process is recording, is completed.

    Completing it seals the journal, sets ``interrupted``, its end and point count, logs
    what happened and rewrites run.json. A finished run whose journal was never sealed is
    sealed, keeping its state. An active run is returned as is. Raises FileNotFoundError
    for a folder without run.json and RecordFormatError for a record that is not in
    format 4 (it is from another development version).
    """
    folder = Path(folder)
    path = folder / RUN_FILE
    recording = is_recording(folder)  # before the record is read
    try:
        record = read_json(path)
    except FileNotFoundError:
        raise FileNotFoundError(
            f"{folder} is not a run: it has no {RUN_FILE}"
        ) from None
    check_format(record)
    if record.get("state") == "running":
        if recording or record.get("run") in active:
            return StoredRun(folder, record, False)
        ended = _ended(folder, record)
        # its writer's last word, when run.json itself could not be written
        refused = None
        with contextlib.suppress(ValueError):  # a damaged log keeps no run from ending
            log = read_log(folder / LOG)
            refused = next((x for x in log if x.get("key") == UNENDED), None)
        warnings, rows = _seal(folder, record)
        record.update(state="interrupted", ended=ended, points=rows)
        if refused is None:
            warnings.insert(0, (_INTERRUPTED, "interrupted", {}))
        else:
            record.update(refused["args"])
        if warnings:
            append_log(folder, warnings)
        Store(path, None).write(record)
        drop_lock(folder)
        return StoredRun(folder, record, refused is None)
    if (
        not recording
        and (folder / JOURNAL).exists()
        and (
            not (folder / POINTS).exists()
            or (_damaged(folder / POINTS) and read_journal(folder / JOURNAL)[0])
        )
    ):
        warnings, _ = _seal(folder, record)
        if warnings:
            append_log(folder, warnings)
    return StoredRun(folder, record, False)
