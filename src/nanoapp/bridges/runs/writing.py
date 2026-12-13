"""What a job writes (an export, notes, the trash) and the problem an error says."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Any

from nanoapp_core import export as core_export
from nanoapp_core.datafolder import (
    set_notes,
)
from nanoapp_core.record import (
    RecordFormatError,
)
from nanoapp_core.problems import Problem
from nanoapp_core.table import open_run

from nanoapp.bridges import trash as system_trash
from nanoapp.bridges.base import one_line


def _write_export(folder: Path, kind: str) -> list[str]:
    """Export the run into its `exports/` folder; the files written."""
    stored = open_run(folder)
    return [str(path) for path in core_export.export(stored, [kind])]


def _write_notes(folder: Path, text: str, active: Collection[Path]) -> tuple[Path, str]:
    """Write the notes into the run's record (the core's `set_notes`): the folder and the text."""
    set_notes(folder, text, active=active)
    return folder, text


def _move_to_trash(folder: Path) -> tuple[bool, str]:
    """Move the run's folder to the system's trash: `(moved, why not)`."""
    return system_trash.move_to_trash(folder)


def _trash_all(paths: list[Path]) -> list[tuple[Path, bool, str]]:
    """Move each run's folder to the system's trash; stop at the first that cannot be:
    `(folder, moved, why not)` for each tried."""
    tried: list[tuple[Path, bool, str]] = []
    for path in paths:
        moved, why = _move_to_trash(path)
        tried.append((path, moved, why))
        if not moved:
            break
    return tried


def _write_list(rows: list[dict[str, Any]], path: Path, kind: str) -> str:
    return str(core_export.export_run_list(rows, path, kind))


def _write_code(error: BaseException) -> str:
    if isinstance(error, PermissionError):
        return "not-writable"
    if isinstance(error, OSError):
        return "os-error"
    return "invalid" if isinstance(error, ValueError) else "internal"


def _read_problem(error: BaseException) -> Problem:
    """What a run that could not be read says in the catalog."""
    if isinstance(error, RecordFormatError):
        return Problem("record-format", {"found": error.found})
    if isinstance(error, FileNotFoundError):
        return Problem("not-found", {"what": "thing"})
    return Problem("unreadable", {"reason": one_line(error)})
