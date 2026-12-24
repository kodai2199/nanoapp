"""The record of a run on disk: run.json, the point journal and the log. Standard library only."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import sys
import threading
import time
from collections.abc import Callable, Container, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from nanoapp_core.store import Store, lock_file, read_json, resolved, unlink, unlock

RECORD_FORMAT = 5
PREVIOUS_FORMAT = 4  # still read: its role rows lack `wired_to`
RUN_FILE = "run.json"
JOURNAL = "points.jsonl"
LOG = "log.jsonl"
INPUTS_DIR = "inputs"  # the files a run was given as file parameters, beside run.json
EXPORTS_DIR = "exports"  # where a run's exports go unless told otherwise
# The keys of run.json besides `format` and `source`: the common part every record has from its
# start (the runner writes them; tests/rules/test_spec_facts.py checks it), and what its ending sets
# (`problems` only when there were some).
COMMON_KEYS = (
    "run",
    "name",
    "sample",
    "notes",
    "user",
    "project",
    "made_by",
    "parameters",
    "columns",
    "plots",
    "in_name",
    "started",
    "offset",
    "app",
)
ENDING_KEYS = (
    "state",
    "ended",
    "error",
    "error_code",
    "error_facts",
    "ran",
    "problems",
    "points",
)

_LEVELS = frozenset({"debug", "info", "warning", "error"})


class RecordError(Exception):
    """Data could not be written. ``path`` is the file, ``cause`` the OSError."""

    def __init__(self, path: Path, cause: OSError) -> None:
        super().__init__(f"Could not write {path}: {cause.strerror or cause}")
        self.path = path
        self.cause = cause


# Held by a run's writer, on a file of its own that nobody reads or writes (a lock may refuse
# the IO of others), so that every process knows the run is going; the system frees it when
# the process dies.
LOCK = "points.lock"


def _lock(fd: int) -> bool:
    """Look without waiting; False when the writer holds it. OSError from a disk that cannot."""
    try:
        if sys.platform == "win32":  # it has no shared lock
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError, PermissionError:
        return False
    return True


def _hold(folder: Path) -> int | None:
    """The writer's lock on its run; None where the disk cannot lock."""
    try:
        for _ in range(3):  # one looking at this moment holds it briefly
            if (fd := lock_file(folder / LOCK)) is not None:
                return fd
            time.sleep(0.01)
    except OSError:
        pass
    drop_lock(folder)
    return None


def drop_lock(folder: Path) -> None:
    """Remove the lock file of a run that nobody records; one that cannot go is left."""
    with contextlib.suppress(OSError):
        unlink(folder / LOCK)


def is_recording(folder: Path) -> bool:
    """Whether a process, this one or another, is writing the run in `folder` now.

    Ask before reading run.json: a record read first may be older than the answer.
    """
    try:
        fd = os.open(Path(folder) / LOCK, os.O_RDONLY)
    except FileNotFoundError, NotADirectoryError:
        return False
    except OSError:  # it is there: a run that may be going is left alone
        return True
    for _ in range(3):  # on Windows two who look at once hold each other off
        try:
            if _lock(fd):
                unlock(fd)
                return False
        except OSError:
            os.close(fd)
            return False
        time.sleep(0.01)
    os.close(fd)
    return True


def is_going(folder: Path, active: Container[Path]) -> bool:
    """Whether a run is going in `folder`: one of ours (`active`, resolved paths), or one
    another process records."""
    return (bool(active) and resolved(folder) in active) or is_recording(folder)


def recording_in(folder: Path) -> bool:
    """Whether any run below `folder` is being recorded, readable record or not."""
    return any(is_recording(found.parent) for found in Path(folder).rglob(LOCK))


def now_iso() -> str:
    """The current time in UTC, to the millisecond: ``2026-11-28T13:02:13.512+00:00``."""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def local_offset() -> str:
    """The machine's current UTC offset as ``+01:00``."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    return stamp[-6:]


# The record as the rest of the program reads it: the common part, and one source block.

_INSTRUMENTS_KEYS = (
    "roles",
    "started_kept",
    "instruments",
    "safe",
    "not_safe",
    "no_limits",
)


def _list(value: object) -> list:
    return list(value) if isinstance(value, (list, tuple)) else []


@dataclass(frozen=True)
class InstrumentsSnapshot:
    """Where an experiment's data came from: the instruments it ran on (`source.bench`)."""

    roles: list = field(default_factory=list)
    started_kept: list = field(default_factory=list)
    instruments: list = field(default_factory=list)
    safe: bool | None = None
    not_safe: list = field(default_factory=list)
    no_limits: Mapping | None = None

    @classmethod
    def from_json(cls, data: object) -> InstrumentsSnapshot:
        data = data if isinstance(data, Mapping) else {}
        safe = data.get("safe")
        no_limits = data.get("no_limits")
        return cls(
            roles=_list(data.get("roles")),
            started_kept=_list(data.get("started_kept")),
            instruments=_list(data.get("instruments")),
            safe=safe if isinstance(safe, bool) else None,
            not_safe=_list(data.get("not_safe")),
            no_limits=no_limits if isinstance(no_limits, Mapping) else None,
        )

    def to_json(self) -> dict:
        return {key: getattr(self, key) for key in _INSTRUMENTS_KEYS}

    @property
    def simulated(self) -> bool:
        """Whether any instrument only pretended."""
        return any(
            isinstance(item, Mapping) and item.get("simulated") is True
            for item in self.instruments
        )

    @property
    def unlimited(self) -> tuple[str, ...]:
        """The instruments the run accepted without limits."""
        found = self.no_limits.get("instruments") if self.no_limits else None
        return tuple(str(item) for item in _list(found))


@dataclass(frozen=True)
class Input:
    """One run an analysis read: its id, name, folder (relative to the project) and
    which of its columns stood for each name the analysis asked for."""

    run: str
    name: str
    folder: str
    columns: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_json(cls, data: Mapping) -> Input:
        columns = data.get("columns")
        return cls(
            run=str(data.get("run") or ""),
            name=str(data.get("name") or ""),
            folder=str(data.get("folder") or ""),
            columns=(
                {str(k): str(v) for k, v in columns.items()}
                if isinstance(columns, Mapping)
                else {}
            ),
        )

    def to_json(self) -> dict:
        return {
            "run": self.run,
            "name": self.name,
            "folder": self.folder,
            "columns": dict(self.columns),
        }


@dataclass(frozen=True)
class Inputs:
    """Where an analysis's data came from: the runs it read (`source.inputs`)."""

    items: tuple[Input, ...] = ()

    @classmethod
    def from_json(cls, data: object) -> Inputs:
        return cls(
            tuple(
                Input.from_json(item)
                for item in _list(data)
                if isinstance(item, Mapping)
            )
        )

    def to_json(self) -> list[dict]:
        return [item.to_json() for item in self.items]


def instruments_changed(record: Mapping, **fields: object) -> dict:
    """The `source` block of a set of instruments record with `fields` of the instruments replaced."""
    source = record.get("source")
    instruments = source.get("bench") if isinstance(source, Mapping) else None
    return {"bench": {**(instruments or InstrumentsSnapshot().to_json()), **fields}}


@dataclass(frozen=True)
class Record:
    """A run's record, in format 4. The common part is read the same
    way for every kind; `source` is a `InstrumentsSnapshot` or an `Inputs` and only the few places that
    show it should ask. `raw` is the format-4 dict, to write back or to read other keys."""

    raw: dict
    source: InstrumentsSnapshot | Inputs

    def get(self, key: str, default: object = None) -> object:
        return self.raw.get(key, default)

    @property
    def made_by(self) -> dict:
        found = self.raw.get("made_by")
        return found if isinstance(found, dict) else {}

    @property
    def kind(self) -> str:
        """`experiment` or `analysis`."""
        return str(self.made_by.get("kind") or "experiment")

    @property
    def user(self) -> dict:
        found = self.raw.get("user")
        return found if isinstance(found, dict) else {}

    @property
    def parameters(self) -> list:
        return _list(self.raw.get("parameters"))

    @property
    def in_name(self) -> list:
        return _list(self.raw.get("in_name"))

    # What a list or a search may say of any run, whatever its source.

    @property
    def simulated(self) -> bool:
        return isinstance(self.source, InstrumentsSnapshot) and self.source.simulated

    @property
    def safe(self) -> bool | None:
        return (
            self.source.safe if isinstance(self.source, InstrumentsSnapshot) else None
        )

    @property
    def not_safe(self) -> tuple[str, ...]:
        if isinstance(self.source, InstrumentsSnapshot):
            return tuple(str(item) for item in self.source.not_safe)
        return ()

    @property
    def unlimited(self) -> tuple[str, ...]:
        return (
            self.source.unlimited
            if isinstance(self.source, InstrumentsSnapshot)
            else ()
        )


class RecordFormatError(ValueError):
    """A record not in the format this version reads (``found`` is the format it says)."""

    def __init__(self, found: object, why: str | None = None) -> None:
        self.found = found
        super().__init__(
            "This run was written by another development version of NanoApp "
            + (
                f"({why})."
                if why
                else f"(record format {found if found is not None else 'unknown'}); "
                f"this version reads format {RECORD_FORMAT} only."
            )
        )


def check_format(data: Mapping) -> None:
    """RecordFormatError unless `data` is a record in the current format."""
    found = data.get("format")
    if found not in (PREVIOUS_FORMAT, RECORD_FORMAT) or isinstance(found, bool):
        raise RecordFormatError(found)


def read_record(source: Path | str | Mapping) -> Record:
    """The record in a run folder, or an already read `run.json` dict.
    ValueError if it is not a JSON object; RecordFormatError if its format is not 4."""
    data = source if isinstance(source, Mapping) else read_json(Path(source) / RUN_FILE)
    if not isinstance(data, Mapping):
        raise ValueError("not a JSON object")
    check_format(data)
    raw = dict(data)
    block = raw.get("source")
    # formats 4 and 5 carry one source block, in full: the instruments, or the runs an analysis read
    if (
        not isinstance(block, Mapping)
        or ("bench" in block) == ("inputs" in block)
        or len(block) != 1
        or not isinstance(block.get("bench", block.get("inputs")), (Mapping, list))
        or isinstance(block.get("bench"), list)
        or isinstance(block.get("inputs"), Mapping)
    ):
        raise RecordFormatError(
            data.get("format"), "its record has no complete source block"
        )
    if "inputs" in block:
        found: InstrumentsSnapshot | Inputs = Inputs.from_json(block["inputs"])
    else:
        found = InstrumentsSnapshot.from_json(block["bench"])
    return Record(raw, found)


def _read_lines(path: Path) -> tuple[list[dict], bool]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return [], False
    lines = raw.split(b"\n")
    items: list[dict] = []
    torn = False
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line.decode("utf-8"))
            if not isinstance(item, dict):
                raise ValueError("not a JSON object")
        except ValueError as error:  # includes UnicodeDecodeError and JSONDecodeError
            if number == len(lines) or (
                number == len(lines) - 1 and not lines[-1].strip()
            ):
                torn = True
                break
            raise ValueError(f"{path}: line {number} is not valid: {error}") from error
        items.append(item)
    return items, torn


def read_journal(path: Path) -> tuple[list[dict], bool]:
    """The points of a journal and whether its last line was torn (dropped).

    A missing file gives ``([], False)``. A bad line anywhere but last raises ValueError.
    """
    return _read_lines(path)


def read_log(path: Path) -> list[dict]:
    """The lines of a log, tolerating a torn last line like ``read_journal``."""
    return _read_lines(path)[0]


class _Out:
    """One append-only file with its own fsync schedule."""

    def __init__(self, path: Path, now: float) -> None:
        self.path = path
        self.file: IO[str] | None = open(path, "a", encoding="utf-8", newline="\n")
        self.synced = now

    def write(self, text: str, now: Callable[[], float], every: float) -> None:
        assert self.file is not None
        if (
            os.fstat(self.file.fileno()).st_nlink == 0
        ):  # unlinked: a write would vanish silently
            raise FileNotFoundError(
                errno.ENOENT, os.strerror(errno.ENOENT), str(self.path)
            )
        self.file.write(text)
        self.file.flush()
        if now() - self.synced >= every:
            os.fsync(self.file.fileno())
            self.synced = now()

    def close(self) -> None:
        """Sync and close; the file is dropped even if that fails."""
        file, self.file = self.file, None
        if file is None:
            return
        try:
            file.flush()
            os.fsync(file.fileno())
        finally:
            file.close()


class RecordWriter:
    """Writes one run's record: run.json whole, points and log lines appended.

    Thread-safe. The first OSError becomes a RecordError that is raised once and kept in
    ``failed``; after that ``points``, ``log`` and ``update`` do nothing, and ``close``
    still tries to write the ending without raising.
    """

    def __init__(
        self,
        folder: Path,
        record: Mapping,
        *,
        flush_every: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._folder = Path(folder)
        self._flush_every = flush_every
        self._clock = clock
        self._lock = threading.Lock()
        self._failed: RecordError | None = None
        self._written = 0
        self._closed = False
        self.unended: Callable[[dict, RecordError], None] | None = None
        self._outs: list[_Out] = []
        self._record: dict = {
            "state": "running",
            **record,
            "format": RECORD_FORMAT,
            "points": 0,
        }
        self._held: int | None = None
        path = self._folder / JOURNAL
        try:
            self._journal = _Out(path, clock())
            self._outs.append(self._journal)
            path = self._folder / LOG
            self._log = _Out(path, clock())
            self._outs.append(self._log)
            path = self._folder / RUN_FILE
            self._held = _hold(self._folder)  # before run.json says a run is here
            Store(path, None).write(self._record)
        except OSError as error:
            for out in self._outs:
                try:
                    out.close()
                except OSError:
                    pass
            self._release()
            self._closed = True
            self._failed = RecordError(path, error)
            raise self._failed from error

    @property
    def points_written(self) -> int:
        with self._lock:
            return self._written

    @property
    def record(self) -> dict:
        with self._lock:
            return dict(self._record)

    @property
    def failed(self) -> RecordError | None:
        with self._lock:
            return self._failed

    def _release(self) -> None:
        held, self._held = self._held, None
        if held is not None:
            unlock(held)
            drop_lock(self._folder)

    def _fail(self, path: Path, error: OSError) -> RecordError:
        """Keep the first error; the caller raises it only if it is this one."""
        if self._failed is None:
            self._failed = RecordError(path, error)
        return self._failed

    def _append(self, out: _Out, text: str) -> None:
        if self._failed is not None or self._closed:
            return
        try:
            out.write(text, self._clock, self._flush_every)
        except OSError as error:
            raise self._fail(out.path, error) from error

    def points(self, batch: Sequence[Mapping[str, object]]) -> None:
        """Append one compact JSON line per point."""
        text = "".join(json.dumps(p, separators=(",", ":")) + "\n" for p in batch)
        with self._lock:
            if self._failed is not None or self._closed:
                return
            self._append(self._journal, text)
            self._written += len(batch)

    def log(
        self,
        level: str,
        source: str,
        message: str,
        *,
        where: str | None = None,
        time: str | None = None,
        key: str | None = None,
        args: Mapping[str, object] | None = None,
    ) -> None:
        """Append one log line; ``level`` is debug, info, warning or error.

        ``key`` and ``args`` (a JSON object) name the line for the app, which words it in
        its own language; ``message`` stays the English text. They are written together.
        """
        if level not in _LEVELS:
            raise ValueError(f"Unknown log level {level!r}")
        line = {
            "time": time or now_iso(),
            "level": level,
            "source": source,
            "message": message,
        }
        if where is not None:
            line["where"] = where
        if key is not None:
            line["key"] = key
            line["args"] = dict(args or {})
        text = json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            self._append(self._log, text)

    def _rewrite(self) -> None:
        path = self._folder / RUN_FILE
        try:
            Store(path, None).write(self._record)
        except OSError as error:
            raise self._fail(path, error) from error

    def update(self, **fields: object) -> None:
        """Merge ``fields`` into the record and rewrite run.json."""
        with self._lock:
            if self._failed is not None or self._closed:
                return
            self._record.update(fields)
            self._rewrite()

    def _end(self, ending: dict[str, object]) -> None:
        for out in self._outs:
            try:
                out.close()
            except OSError as error:
                self._fail(out.path, error)
        self._record.update({"ended": now_iso(), **ending, "points": self._written})
        with contextlib.suppress(RecordError):
            self._rewrite()
        if self._failed is not None and self.unended is not None:
            self.unended(self._record, self._failed)
            with contextlib.suppress(RecordError):
                self._rewrite()

    def close(self, **ending: object) -> dict:
        """Close the files and write the final run.json; return the record. Never raises.
        After a failed write `unended` amends the record, written once more (the disk may
        be back) while the run is still held."""
        with self._lock:
            if not self._closed:
                self._closed = True
                try:
                    self._end(ending)
                finally:
                    self._release()  # only now: run.json says how it ended
            return dict(self._record)
