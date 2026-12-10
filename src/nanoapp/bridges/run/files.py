"""What a file parameter of the form reads from disk, off the window's thread."""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from nanoapp_core.experiments import (
    _FILE_CEILING_KB,
    _FILE_KB,
)
from PySide6.QtCore import (
    QUrl,
)

log = logging.getLogger("nanoapp.run")

FILE_CODES = ("bad-suffix", "too-big", "unreadable", "not-local")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+://")  # a scheme, not a drive letter
WATCH_EVERY = 2000  # ms between looks at the files a form holds (see `RunFiles.watch`)


class _FileRefused(Exception):
    """A picked file the form will not take: `code` is one of `FILE_CODES`."""

    def __init__(self, code: str, detail: list[Any]) -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


def _is_file(value: object) -> bool:
    """A file parameter's value as the core takes it: has the bytes."""
    return isinstance(value, Mapping) and isinstance(
        value.get("data"), (bytes, bytearray)
    )


def _file_entry(value: Mapping[str, Any], changed: bool) -> dict[str, Any]:
    """What the form shows of a read file: never its bytes."""
    data = bytes(value["data"])
    return {
        "name": str(value.get("name") or ""),
        "path": str(value.get("path") or ""),
        "size": len(data),
        "sha256": str(value.get("sha256") or hashlib.sha256(data).hexdigest()),
        "changed": changed,
    }


def _local_path(text: str) -> str:
    """A path or a `file:` URL (what a dialog gives) as a local path; "" for a URL that names no
    local file."""
    if text.startswith("file:"):
        local = QUrl(text).toLocalFile()  # Qt gives "C:/x" on Windows
        return str(Path(local)) if local else ""
    return "" if _URL.match(text) else text


def _read_file(path: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    """Read `path` for the file parameter `spec`, off the window's thread: `{"value": {name, data,
    sha256, path}, "disk": (mtime_ns, size)}`, or `_FileRefused` (bad-suffix: [suffixes],
    too-big: [kB], unreadable: [why])."""
    name = Path(path).name
    suffixes = [str(s) for s in spec.get("suffixes") or ()]
    if suffixes and not name.lower().endswith(tuple(s.lower() for s in suffixes)):
        raise _FileRefused("bad-suffix", suffixes)
    limit = min(int(spec.get("max_kb") or _FILE_KB), _FILE_CEILING_KB)
    try:
        with open(path, "rb") as handle:
            found = os.fstat(handle.fileno())
            if found.st_size > limit * 1024:
                raise _FileRefused("too-big", [limit])
            data = handle.read(limit * 1024 + 1)
    except OSError as error:
        raise _FileRefused("unreadable", [error.strerror or str(error)]) from error
    if len(data) > limit * 1024:
        raise _FileRefused("too-big", [limit])
    value = {
        "name": name,
        "data": data,
        "sha256": hashlib.sha256(data).hexdigest(),
        "path": str(path),
    }
    return {"value": value, "disk": (found.st_mtime_ns, found.st_size)}


def _changed_on_disk(
    entries: Sequence[tuple[str, str, tuple[int, int]]],
) -> list[tuple[str, tuple[int, int]]]:
    """The `(name, disk)` of the files whose time or size is no longer what was read, or that
    are gone (off the window's thread)."""
    found = []
    for name, path, disk in entries:
        try:
            now = os.stat(path)
            same = (now.st_mtime_ns, now.st_size) == disk
        except OSError:
            same = False
        if not same:
            found.append((name, disk))
    return found


def _file_key(ref: str, name: str) -> str:
    """The launch key of a read of file field `name` of experiment `ref`."""
    return f"file:{ref}:{name}"


def _not_read(error: BaseException) -> None:
    """A read that failed leaves what is shown as it is; the next one asks again."""
    log.warning("A read failed: %s", error)
