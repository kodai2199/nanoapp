"""Reading and writing JSON files: the one place. Standard library only."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Mapping
from pathlib import Path

_REPLACE_TRIES = 6  # the first try and five more, 50 ms apart
_REPLACE_PAUSE = 0.05


def write_json(path: Path, data: Mapping) -> None:
    """Write ``data`` to ``path`` whole or not at all: a temp file beside it, fsync, then replace."""
    temp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(_REPLACE_TRIES):
            try:
                os.replace(temp, path)
                break
            except (
                PermissionError
            ):  # Windows: another reader or a scanner holds the file for a moment
                if attempt == _REPLACE_TRIES - 1:
                    raise
                time.sleep(_REPLACE_PAUSE)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def rename(old: Path, new: Path) -> None:
    """``os.rename``, tried again for a moment when it is refused for permission: on Windows a folder
    cannot be renamed while a reader (the app's own listing, a scanner) still holds a file in it."""
    for attempt in range(_REPLACE_TRIES):
        try:
            os.rename(old, new)
            return
        except PermissionError:
            if attempt == _REPLACE_TRIES - 1:
                raise
            time.sleep(_REPLACE_PAUSE)


def read_json(path: Path) -> dict:
    """Read a JSON file written by ``write_json``; raises OSError, or ValueError for bad content."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)
