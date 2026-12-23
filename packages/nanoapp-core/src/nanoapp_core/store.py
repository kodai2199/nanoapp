"""Every file the app keeps: read, written whole or not at all, and set aside when damaged.

One way to write atomically, one way to name a set-aside copy, one refusal of another version.
Standard library only.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import sys
import threading
import time
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

DAMAGED_SUFFIX = ".damaged"
VERSION_KEY = "format"  # what every file we keep already calls its version

_REPLACE_TRIES = 6  # the first try and five more, 50 ms apart
_REPLACE_PAUSE = 0.05


class StoreRefused(Exception):
    """A file of another version than the one asked for. Nothing was moved."""

    def __init__(self, path: Path, found: object, wanted: int) -> None:
        super().__init__(f"{path}: format {found!r}, this version reads {wanted}")
        self.path = path
        self.found = found
        self.wanted = wanted


def read_json(path: Path) -> dict:
    """Read a JSON file; raises OSError, or ValueError for bad content. Moves nothing.

    For a file that must not be set aside when it is damaged (a run's record is shown as
    damaged, never moved); ``Store.read`` is the reader for the rest. Windows refuses to open a
    file at the moment it is replaced: tried again.
    """
    return json.loads(_again(Path(path).read_text, "utf-8"))


def _again(action, *args):
    """``action(*args)``, tried again for a moment when it is refused for permission.

    On Windows a reader or scanner holding a file keeps it from being replaced or renamed.
    """
    for attempt in range(_REPLACE_TRIES):
        try:
            return action(*args)
        except PermissionError:
            if attempt == _REPLACE_TRIES - 1:
                raise
            time.sleep(_REPLACE_PAUSE)


def resolved(path: Path | str) -> Path:
    """`path` made absolute with links followed; as given when the system cannot."""
    try:
        return Path(path).resolve()
    except OSError:
        return Path(path)


def rename(old: Path, new: Path) -> None:
    """``os.rename`` of a file or folder, tried again for a moment when Windows refuses it."""
    _again(os.rename, old, new)


def lock_file(path: Path, *, wait: bool = False) -> int | None:
    """Lock `path` (made if missing) against every other holder, in this process too; the
    system frees it when the process ends. The descriptor to `unlock`, or None when it is held
    (with `wait`, waits for it instead)."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    how = fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB)
                    fcntl.flock(fd, how)
                return fd
            except OSError as error:
                # only "someone holds it" may be waited for: a disk that cannot lock at all
                # must be told, not waited for ever
                held = isinstance(error, (BlockingIOError, PermissionError))
                if not held and error.errno != errno.EDEADLK:
                    raise
                if not wait:
                    os.close(fd)
                    return None
                time.sleep(_REPLACE_PAUSE)  # Windows has no wait without a time limit
    except BaseException:
        os.close(fd)
        raise


def unlock(fd: int, *, inherited: bool = False) -> None:
    """Let go. A child process that inherited the descriptor goes on holding the lock, unless
    `inherited` frees it for them too."""
    if sys.platform == "win32":  # closing alone frees it only some time later
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    elif inherited:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


@dataclass(frozen=True)
class Store:
    """One file we keep. ``version`` is None for a file without a version field."""

    path: Path
    version: int | None
    kind: str = "json"  # "json" or "toml"; the format ``read`` parses

    def read(self) -> dict | None:
        """The file's content; None when it is missing or damaged (then set aside).

        See ``read_kept`` for what is damaged and what is refused.
        """
        return self.read_kept()[0]

    def read_kept(self) -> tuple[dict | None, Path | None]:
        """``(content, kept)``: the file's content, or None when it is missing or damaged,
        and where a damaged file was set aside (None when nothing moved).

        Damaged is: not UTF-8, not parseable, or not an object. A folder in the file's place
        or a file that cannot be read raises OSError and nothing is moved. A version other
        than ``self.version`` (a missing one included) raises ``StoreRefused``.
        """
        try:
            if self.kind == "toml":
                data = tomllib.loads(_again(self.path.read_text, "utf-8"))
            else:
                data = read_json(self.path)
        except FileNotFoundError:
            return None, None
        except ValueError:  # UnicodeDecodeError, JSONDecodeError and TOMLDecodeError
            return None, self.set_aside()
        if not isinstance(data, dict):
            return None, self.set_aside()
        found = data.get(VERSION_KEY)
        if self.version is not None and (
            found != self.version or isinstance(found, bool)
        ):
            raise StoreRefused(self.path, found, self.version)
        return data, None

    def write(self, data: Mapping) -> None:
        """Write ``data`` as JSON, whole or not at all; the version, when set, comes first."""
        if self.kind != "json":
            raise ValueError(f"{self.path}: no writer for {self.kind}, use write_text")
        body = dict(data)
        if self.version is not None:
            body.pop(VERSION_KEY, None)
            body = {VERSION_KEY: self.version, **body}
        self.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n")

    def write_text(self, text: str, *, exclusive: bool = False) -> bool:
        """Write ``text`` whole or not at all. Line endings are written as given.

        With ``exclusive`` an existing file wins: nothing is replaced and False is returned.
        Otherwise returns True.
        """
        if not exclusive:
            with self.writing() as part:
                part.write_text(text, encoding="utf-8", newline="")
            return True
        part = self._part()
        try:
            part.write_text(text, encoding="utf-8", newline="")
            _fsync(part)
            try:
                os.link(part, self.path)
            except FileExistsError:
                return False
            except OSError:  # no hard links here (exFAT, some shares)
                return self._create_exclusive(text)
            return True
        finally:
            part.unlink(missing_ok=True)

    @contextlib.contextmanager
    def writing(self) -> Iterator[Path]:
        """A path to write the file's new content to; it takes the file's name when done.

        Nobody meets the file empty or cut short: a failure leaves the old file and no part.
        """
        part = self._part()
        try:
            yield part
            _fsync(part)
            _again(os.replace, part, self.path)
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    def set_aside(self) -> Path | None:
        """Move the file to ``<name>.damaged``, or ``.damaged.2``, ``.3`` ... when taken.

        Returns where it went, None when there is no file. An earlier copy is never
        overwritten. Raises OSError when the file cannot be moved.
        """
        if not os.path.lexists(self.path):
            return None
        base = self.path.name + DAMAGED_SUFFIX
        kept = self.path.with_name(base)
        number = 1
        while os.path.lexists(kept):
            number += 1
            kept = self.path.with_name(f"{base}.{number}")
        os.replace(self.path, kept)
        return kept

    def _part(self) -> Path:
        name = f".{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        return self.path.with_name(name)

    def _create_exclusive(self, text: str) -> bool:
        """Create the file with ``text``, False when it exists; a partial file is removed."""
        try:
            f = open(self.path, "x", encoding="utf-8", newline="")
        except FileExistsError:
            return False
        try:
            with f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        except BaseException:
            self.path.unlink(missing_ok=True)
            raise
        return True


def _fsync(path: Path) -> None:
    with open(path, "rb+") as f:
        os.fsync(f.fileno())
