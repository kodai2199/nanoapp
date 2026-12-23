"""Copies of an author's plugin: everything the app starts from such a plugin starts from one.

A copy never changes once made. Each open app has its own folder of them, held by a lock that the
system frees when the app (and the last of its workers) ends; `tidy` deletes the free ones.
Process-wide and thread-safe.
"""

import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import sys
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from nanoapp_core import environments
from nanoapp_core.environments import Copy
from nanoapp_core.errors import Refused
from nanoapp_core.store import lock_file, rename, resolved, unlock
from nanoapp_sdk.problem import Problem

log = logging.getLogger(__name__)

MAX_FILES = 2000
MAX_BYTES = 20 * 1024 * 1024
_TRIES = 3  # a file that goes while it is copied: an editor that saves by renaming
_OLD = ".old"  # moved aside to be deleted; whatever keeps this name is garbage


@dataclass(frozen=True)
class Shown:
    copy: Copy | None
    problem: Problem | None  # why the newest save is not shown


_copies: dict[Path, Copy] = {}  # by folder
_locks: dict[Path, int] = {}  # by app folder: the descriptor that holds its lock
_shown: dict[Path, Shown] = {}  # by home
_is_author: Callable[[Path], bool] | None = None


def copy_of(path: Path) -> Copy | None:
    """The copy that `path` is, or is inside."""
    path = resolved(path)
    return next((_copies[p] for p in (path, *path.parents) if p in _copies), None)


def held_by(copy: Copy) -> tuple[int, ...]:
    """The descriptors a worker in `copy` inherits (not on Windows), so that the copy and the
    environments stay while it lives, also when its app has been killed."""
    fd = _locks.get(copy.folder.parents[1])
    return () if fd is None or sys.platform == "win32" else (fd,)


def only_copies(is_author: Callable[[Path], bool] | None) -> None:
    """From now on the folders `is_author` knows are used only through a copy."""
    global _is_author
    _is_author = is_author


def show(home: Path, shown: Shown) -> None:
    _shown[resolved(home)] = shown


def shown(home: Path) -> Shown | None:
    """What to use for the plugin in `home`; None: the folder as it is."""
    home = resolved(home)
    found = _shown.get(home)
    if found is None and _is_author is not None and _is_author(home):
        return Shown(None, Problem("plugin-reading", {"plugin": home.name}))
    return found


def author_text(text: str, copy: Copy) -> str:
    """`text` with the author's path where it has the copy's: as it is, escaped as in JSON or a
    `repr`, or with forward slashes."""
    folder, home = str(copy.folder), str(copy.home)
    windows = sys.platform == "win32" or folder[1:2] == ":"
    forms = {}
    for form in (
        lambda p: p,
        lambda p: p.replace("\\", "\\\\"),
        lambda p: json.dumps(p)[1:-1],
        lambda p: p.replace("\\", "/"),
    ):
        forms.setdefault(form(folder), form(home))
    for old, new in forms.items():
        # not a longer name that starts alike: `iv-2`, `iv.bak`
        pattern = re.escape(old) + r"(?![\w-]|\.\w)"
        text = re.sub(pattern, lambda _: new, text, flags=re.I if windows else 0)
    return text


def worker_env(copy: Copy) -> dict[str, str]:
    """The plugin itself is not installed: code under `src` is found through PYTHONPATH."""
    src = copy.folder / "src"
    if not src.is_dir():
        return {}
    before = os.environ.get("PYTHONPATH")
    return {"PYTHONPATH": str(src) + (os.pathsep + before if before else "")}


def _too_big() -> Refused:
    return Refused(Problem("folder-too-big"))


def _files(home: Path) -> Iterator[tuple[str, Path, os.stat_result | None]]:
    """`(relative name, path, stat)` of what is copied, in a fixed order; a folder's name ends
    in "/" and has no stat. Refuses a folder too big without opening a file."""
    count = size = 0
    folders = [(home, "")]
    while folders:
        folder, prefix = folders.pop()
        with os.scandir(folder) as entries:
            found = sorted(entries, key=lambda entry: entry.name)
        for entry in found:
            if entry.name.startswith(".") or entry.name == "__pycache__":
                continue
            path, name = Path(entry.path), prefix + entry.name
            try:
                info = entry.stat()  # a link to a file is copied as the file
            except FileNotFoundError:
                continue  # a dangling link, or gone already
            if stat.S_ISDIR(info.st_mode):
                linked = entry.is_symlink() or os.path.isjunction(path)
                if not linked and not (path / "pyvenv.cfg").exists():
                    folders.append((path, name + "/"))
                    yield name + "/", path, None
            elif stat.S_ISREG(info.st_mode):  # reading a pipe would never end
                count, size = count + 1, size + info.st_size
                if count > MAX_FILES or size > MAX_BYTES:
                    raise _too_big()
                yield name, path, info


def _read(path: Path, limit: int) -> bytes:
    with open(path, "rb") as file:
        return file.read(limit)


class Copies:
    """This app's copies, under `<root>/copies/<8 hex>`; their environments are in `<root>/envs`."""

    def __init__(self, root: Path):
        root = Path(root).resolve()
        self._all, self._envs = root / "copies", root / "envs"
        self._all.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._closed = False
        with self._among_apps():
            self._mine = self._all / secrets.token_hex(4)
            self._mine.mkdir()
            _locks[self._mine] = lock_file(self._mine / "lock")
        environments.keep_outside(
            self._all,
            self._envs,
            home_of=lambda folder: getattr(copy_of(folder), "home", None),
        )

    @contextlib.contextmanager
    def _among_apps(self) -> Iterator[None]:
        """One app at a time makes, deletes or looks for free folders."""
        fd = lock_file(self._all / "lock", wait=True)
        try:
            yield
        finally:
            unlock(fd)

    def look(self, home: Path) -> tuple:
        """Names, dates and sizes of what `take` would copy."""
        return tuple(
            (name, info.st_mtime_ns, info.st_size) if info else (name, 0, 0)
            for name, _, info in _files(resolved(home))
        )

    def take(self, home: Path) -> Copy:
        """A copy of `home`; the same one as before when the contents are the same. Raises
        `Refused` (folder-too-big) or OSError."""
        home = resolved(home)
        for attempt in range(_TRIES):
            # longer than the name it takes, so a path too long for Windows fails now
            temporary = self._mine / ("t" + secrets.token_hex(7))
            try:
                temporary.mkdir()  # no parents: a closed app's folder stays gone
                code = self._write(home, temporary / home.name)
                return self._publish(temporary, home, code)
            except FileNotFoundError:
                if attempt == _TRIES - 1:
                    raise
            finally:
                shutil.rmtree(temporary, ignore_errors=True)
        raise AssertionError("unreachable")

    def _write(self, home: Path, target: Path) -> str:
        """Copy `home` into `target`; the hash is of the very bytes written."""
        target.mkdir()
        digest, left = hashlib.sha256(), MAX_BYTES
        for name, path, info in list(_files(home)):  # refused before any read
            if info is None:
                (target / name).mkdir()
                data = b""
            else:
                data = _read(path, left + 1)
                left -= len(data)
                if left < 0:
                    raise _too_big()
                (target / name).write_bytes(data)
            encoded = name.encode("utf-8", "surrogateescape")
            digest.update(b"%d:%s%d:" % (len(encoded), encoded, len(data)) + data)
        return digest.hexdigest()[:12]

    def _publish(self, temporary: Path, home: Path, code: str) -> Copy:
        with self._lock:
            if self._closed:
                raise RuntimeError("the copies are closed")
            number = 0
            while True:  # a second folder with these very files has its own copy
                parent = self._mine / (f"{code}-{number}" if number else code)
                copy = Copy(parent / home.name, home, code)
                kept = _copies.get(copy.folder)
                if kept == copy and copy.folder.is_dir():
                    return copy
                if not parent.exists():
                    break
                number += 1
            rename(temporary, parent)
            _copies[copy.folder] = copy
            return copy

    def tidy(self, homes: Iterable[Path]) -> None:
        """At start: delete the folders of apps that have ended and, when no other app is open,
        the environments that no plugin in `homes` needs any more. What cannot be moved is left
        for the next start."""
        doomed, others = [], False
        with self._among_apps():
            for folder in self._all.iterdir():
                if folder == self._mine or not folder.is_dir():
                    continue
                moved = _take_away(folder)
                if moved is None:
                    others = True
                else:
                    doomed.append(moved)
            if not others:
                doomed += self._unneeded([resolved(home) for home in homes])
        for folder in doomed:
            _delete(folder)

    def _unneeded(self, homes: list[Path]) -> list[Path]:
        """The environments of authors' plugins to delete, already moved aside."""
        wanted = {environments.author_env(home, home) for home in homes}
        # a plugin whose files cannot be read now keeps every environment of its name
        unreadable = {home.name for home in homes if environments.needs(home) is None}
        doomed = []
        for folder in self._envs.glob("*"):
            found = re.fullmatch(r"(.+)-[0-9a-f]{16}(\..*\.old)?", folder.name)
            if not found or not folder.is_dir():
                continue
            if not found[2]:
                if folder.name in wanted or found[1] in unreadable:
                    continue
                folder = self._take_env(folder)
            if folder is not None:
                doomed.append(folder)
        return doomed

    def _take_env(self, env: Path) -> Path | None:
        """Move `env` aside unless it is being built or a copy of this app runs in it."""
        try:
            fd = lock_file(env.with_name(env.name + ".lock"))
        except OSError:
            return None
        if fd is None:
            return None  # being built
        try:
            # asked now, with no copy able to appear meanwhile: one taken and prepared
            # since `tidy` began is here too
            with self._lock:
                own = {
                    environments.env_path(copy.folder).name
                    for copy in list(_copies.values())
                    if copy.folder.is_relative_to(self._mine)
                }
                return None if env.name in own else _move_aside(env)
        finally:
            unlock(fd)

    def close(self) -> None:
        """Delete this app's copies. Call once its workers have ended."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        for folder in [f for f in list(_copies) if f.is_relative_to(self._mine)]:
            del _copies[folder]
        for home, found in list(_shown.items()):
            if found.copy and found.copy.folder.is_relative_to(self._mine):
                del _shown[home]
        with self._among_apps():
            unlock(_locks.pop(self._mine))
            moved = _take_away(self._mine)
        if moved is not None:
            _delete(moved)


def _take_away(folder: Path) -> Path | None:
    """Move the app folder `folder` aside if its app and workers have ended, else None."""
    if folder.name.endswith(_OLD):
        return folder
    try:
        fd = lock_file(folder / "lock")
    except OSError:
        return None
    if fd is None:
        return None
    unlock(fd)  # Windows moves no folder with an open file; no one else looks meanwhile
    return _move_aside(folder)


def _move_aside(folder: Path) -> Path | None:
    """Rename `folder` to be deleted: at once whole and gone, or (refused) left as it is."""
    aside = folder.with_name(f"{folder.name}.{secrets.token_hex(2)}{_OLD}")
    try:
        rename(folder, aside)
    except OSError:
        log.info("%s is in use; left for the next start", folder)
        return None
    return aside


def _delete(folder: Path) -> None:
    shutil.rmtree(folder, onexc=environments.make_writable)
