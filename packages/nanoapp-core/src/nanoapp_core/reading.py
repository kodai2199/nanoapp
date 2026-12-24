"""Reading an author's plugin: one copy of it, described, or a mistake with file and line.

A plugin is read when the app opens and when it is installed. Once loaded it runs from its copy
until the app is reopened, whatever happens to its folder; one that never loaded can be read
again. The plugin's code runs in one place, `_describe`: a `sync` process in the copy, ended
with its children on a time limit, on close and with the app.
"""

import contextlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Mapping
from importlib.metadata import version
from pathlib import Path

from nanoapp_core import copies as copying
from nanoapp_core import create, environments
from nanoapp_core.copies import Copies, Copy, Shown, author_text
from nanoapp_core.errors import Refused
from nanoapp_core.plugins import environment_problem
from nanoapp_core.store import resolved
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import PROTOCOL

log = logging.getLogger(__name__)

_POLL = 0.1  # how often `stop` and a time limit are looked at
_TRIES = 3  # dependencies edited again while their environment is made
_AT_ONCE = 4  # readings that go on together: each runs uv and Python
_TAIL = 4000  # bytes of stderr kept: a plugin may print without end
_LINE = 100_000


def _project(folder: Path) -> dict:
    """pyproject.toml; raises OSError, or ValueError (which names the line)."""
    data = (folder / "pyproject.toml").read_bytes()
    try:
        return tomllib.loads(data.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        line = data.count(b"\n", 0, error.start) + 1
        raise ValueError(f"not UTF-8 (at line {line})") from None


# --- the one place that runs the plugin's code ----------------------------------------------


def _end_tree(process: subprocess.Popen) -> None:
    """Kill `process` and everything it started. Outside Windows it leads its own group, which
    outlives it while a child of the plugin does."""
    try:
        if sys.platform != "win32":
            os.killpg(process.pid, signal.SIGKILL)
        elif process.poll() is None:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
    except OSError, subprocess.SubprocessError:
        pass
    process.kill()
    process.wait()


def _sync(
    copy: Copy, python: Path, stop: threading.Event, timeout: float
) -> tuple[dict, int | None, str]:
    """`sync --report` in the copy: `(what it said, its exit code or None when it was ended,
    the end of its stderr)`."""
    env = dict(os.environ)
    env.pop("VIRTUAL_ENV", None)
    env |= {"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", **copying.worker_env(copy)}
    apart: dict = (
        {"creationflags": subprocess.CREATE_NO_WINDOW}
        if sys.platform == "win32"
        else {"start_new_session": True, "pass_fds": copying.held_by(copy)}
    )
    # its standard input stays open and empty: its end is how the process learns we are gone
    process = subprocess.Popen(
        [str(python), "-m", "nanoapp_sdk", "sync", "--report"],
        cwd=copy.folder,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **apart,
    )
    said: dict = {}
    tail = bytearray()

    def reports() -> None:
        for line in iter(lambda: process.stdout.readline(_LINE), b""):
            with contextlib.suppress(ValueError, TypeError):
                said.update(json.loads(line))

    def noise() -> None:
        while chunk := process.stderr.read1(65536):
            tail.extend(chunk)
            del tail[:-_TAIL]

    readers = [threading.Thread(target=f, daemon=True) for f in (reports, noise)]
    code = None
    try:
        for reader in readers:
            reader.start()
        deadline = time.monotonic() + timeout
        while code is None and not stop.is_set() and time.monotonic() < deadline:
            with contextlib.suppress(subprocess.TimeoutExpired):
                code = process.wait(_POLL)
    finally:
        _end_tree(process)
        for reader, seconds in zip(readers, (5.0, 0.5), strict=True):
            reader.join(seconds)  # a child of its own may keep stderr open
        with contextlib.suppress(OSError):
            process.stdin.close()
    return said, code, bytes(tail).decode("utf-8", errors="replace")


def _sdk_lines(folder: Path) -> str:
    """The two lines that bring the plugin of `folder` to this app's SDK, each ending in the
    table it goes under, as a comment."""
    major, minor = version("nanoapp-sdk").split(".")[:2]
    wanted = f"nanoapp-sdk>={major}.{minor},<{major}.{int(minor) + 1}"
    old = _project(folder).get("project", {}).get("dependencies", [])
    others = [
        one
        for one in old
        if re.split(r"[^\w.-]", one.strip())[0].lower().replace("_", "-")
        != "nanoapp-sdk"
    ]
    return (
        f"dependencies = {json.dumps([wanted, *others], ensure_ascii=False)}  # [project]\n"
        f"nanoapp-sdk = {create.sdk_source()}  # [tool.uv.sources]"
    )


def _describe(
    copy: Copy, python: Path, stop: threading.Event, timeout: float
) -> Problem | None:
    """Write the manifest of `copy` from its code; None when it is described."""
    said, code, tail = _sync(copy, python, stop, timeout)

    def mistake(text: str) -> Problem:
        return Problem("plugin-mistake", {"text": author_text(text, copy)})

    where = _file_of(copy, said.get("loading", ""))
    if said.get("protocol", PROTOCOL) > PROTOCOL:
        return Problem("sdk-new", {})
    if said.get("protocol", PROTOCOL) < PROTOCOL or (
        # an SDK from before `--report` refuses it before any code of the plugin
        "protocol" not in said and "unrecognized arguments: --report" in tail
    ):
        return Problem("sdk-old", {"lines": _sdk_lines(copy.folder)})
    if "done" in said:
        return _refuse_copy_path(copy)
    if missing := said.get("missing"):
        return Problem("entry-missing", missing)
    if "mistake" in said:
        return mistake(said["mistake"])
    if code is None:
        return Problem("plugin-endless", {"file": where, "seconds": round(timeout)})
    lines = tail.strip().splitlines()
    last = author_text(lines[-1].strip(), copy) if lines else ""
    return Problem("program-ended", {"file": where, "code": code, "detail": last})


def _file_of(copy: Copy, module: str) -> str:
    """The file of `module` as the author knows it; the plugin's name when none was loading."""
    if not module:
        return copy.home.name
    stem = module.replace(".", "/")
    names = [
        f"{at}{stem}{end}" for at in ("", "src/") for end in (".py", "/__init__.py")
    ]
    return next((n for n in names if (copy.folder / n).is_file()), names[0])


def _refuse_copy_path(copy: Copy) -> Problem | None:
    """A value built from `__file__` holds the copy's path. The two random names in it survive
    every way of writing a path, so they are what is looked for."""
    marks = (copy.code, copy.folder.parents[1].name)

    def find(value: object, name: str) -> str | None:
        if isinstance(value, str):
            return name if any(mark in value.lower() for mark in marks) else None
        if isinstance(value, dict):
            name = str(value.get("name", name))
            value = [*value, *value.values()]
        if isinstance(value, list):
            return next(filter(None, (find(one, name) for one in value)), None)
        return None

    try:
        blocks = _project(copy.folder)["tool"]["nanoapp"]["declared"]
        blocks = [block for block in blocks if isinstance(block, dict)]
    except OSError, ValueError, KeyError, TypeError:
        return None
    for block in blocks:
        name = find(block, str(block.get("entry", "")))
        if name is not None:
            return Problem("copy-path", {"name": author_text(name, copy)})
    return None


def _take(copies: Copies, home: Path) -> Copy:
    try:
        copy = copies.take(home)
        (copy.folder / "pyproject.toml").stat()  # gone at this instant: a save
        return copy
    except OSError as error:  # the folder's trouble, not the environment's
        name = Path(error.filename).name + ": " if error.filename else ""
        facts = {"detail": f"{name}{error.strerror or error}"}
        raise Refused(Problem("folder-unread", facts)) from None


def _attempt(
    copies: Copies,
    home: Path,
    stop: threading.Event,
    progress: Callable | None,
    timeout: float,
    slots: contextlib.AbstractContextManager,
    env: Mapping,
) -> Shown:
    plugin = environments.folder_name(home)
    for _ in range(_TRIES):
        copy = _take(copies, home)
        try:
            _project(copy.folder)
        except ValueError as error:
            facts = {"detail": f"pyproject.toml: {error}"}
            return Shown(None, Problem("manifest", facts))
        try:
            if not environments.is_current(copy.folder):
                if progress:  # from here it is "preparing": uv may take minutes
                    progress(environments.Progress("resolving"))
                environments.lock(plugin, home, stop=stop, **env)
                copy = _take(copies, home)  # with its uv.lock
                environments.prepare(plugin, copy, stop=stop, progress=progress, **env)
        except environments.ChangedMeanwhile:
            continue
        python = environments.python_path(copy.folder)
        with slots:  # the plugin's own code, which the time limit counts
            problem = None if stop.is_set() else _describe(copy, python, stop, timeout)
        return Shown(None, problem) if problem else Shown(copy, None)
    return Shown(None, Problem("kept-changing", {"plugin": plugin}))


def read(
    copies: Copies,
    home: Path,
    *,
    stop: threading.Event | None = None,
    progress: Callable | None = None,
    timeout: float = 60.0,
    slots: contextlib.AbstractContextManager | None = None,
    **env: object,
) -> Shown:
    """Copy, prepare and describe the plugin in `home`; nothing is shown. Every failure is the
    problem of what it gives. `timeout` is what describing may take; `env` goes to
    `environments.lock` and `prepare` (`uv`, `python`, `offline`); `slots` is held while
    the plugin's code runs."""
    home = resolved(home)
    stop = stop or threading.Event()
    plugin = environments.folder_name(home)
    unread = Shown(None, Problem("plugin-reading", {"plugin": plugin}))
    try:
        slots = slots or contextlib.nullcontext()
        found = _attempt(copies, home, stop, progress, timeout, slots, env)
    except environments.EnvironmentProblem as error:
        if error.cause == "cancelled":
            return unread
        found = Shown(None, environment_problem(error))
    except Refused as error:
        found = Shown(None, error.problem)
    except OSError as error:
        facts = {"plugin": plugin, "cause": "not-written", "detail": str(error)}
        found = Shown(None, Problem("environment", facts))
    except Exception as error:  # one bad plugin must not stop the others
        log.exception("reading %s failed", home)
        facts = {"type": type(error).__name__, "detail": str(error)}
        found = Shown(None, Problem("unexpected", facts))
    return unread if stop.is_set() else found


# --- the readings of the app ----------------------------------------------------------------


class _Reading:
    def __init__(self) -> None:
        self.state = "reading"  # or "preparing"
        self.stop = threading.Event()  # set when the plugin is forgotten, and on close


class Reader:
    """Reads the authors' plugins, each on its own thread.

    `on_change(home)` is called on those threads when a reading begins, begins to build and
    ends. `progress(home, Progress)` hears what uv says meanwhile; the other `options` are
    `read`'s. Join with `close` before `Copies.close`; a listener does not call it.
    """

    def __init__(
        self,
        copies: Copies,
        homes: Callable[[], list[Path]],
        on_change: Callable[[Path], None],
        *,
        progress: Callable | None = None,
        timeout: float = 60.0,
        **options: object,
    ):
        self._copies, self._homes, self._on_change = copies, homes, on_change
        self._progress, self._timeout, self._env = progress, timeout, options
        self._lock = threading.Lock()  # what follows, and what is shown of a plugin
        self._readings: dict[Path, _Reading] = {}  # the ones going on, by home
        self._threads: list[threading.Thread] = []
        self._slots = threading.Semaphore(_AT_ONCE)
        self._started = self._closed = False
        self._begun = False  # `start` has listed and asked for every plugin

    def start(self) -> None:
        """Read every plugin. Until now `read` does nothing: old environments may still be
        moving away, and what is installed meanwhile is among the plugins listed here."""
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
        try:
            # `read` shows each as unread before the next: of two with one name the first
            # listed wins, whichever reading ends first
            for home in self._homes():
                self.read(home)
        finally:  # also when it fails: nothing is left "to be read" for the opening to wait on
            self._begun = True

    def read(self, home: Path) -> None:
        """Read the plugin in `home`, unless it is loaded or being read."""
        home = resolved(home)
        with self._lock:
            found = copying.shown(home)
            if not self._started or self._closed or home in self._readings:
                return
            if found and found.copy:
                return
            reading = _Reading()
            thread = threading.Thread(
                target=self._run, args=(home, reading), name=f"read-{home.name}"
            )
            thread.start()  # first: if it cannot, the plugin is not left "reading"
            if found and found.problem and found.problem.code != "plugin-reading":
                copying.forget(home)  # read again, it goes after the others
            copying.show(home, copying.unread(home))
            self._readings[home] = reading
            self._threads.append(thread)

    def forget(self, home: Path) -> None:
        """The plugin is removed: what is shown of it goes, and a reading of it ends."""
        home = resolved(home)
        with self._lock:
            reading = self._readings.pop(home, None)
            if reading is not None:
                reading.stop.set()
            copying.forget(home)

    def state(self, home: Path) -> str:
        """ "reading", "preparing", "mistake" or "ready"."""
        home = resolved(home)
        with self._lock:
            reading = self._readings.get(home)
            found = copying.shown(home)
        if reading is not None:
            return reading.state
        if found and found.copy:
            return "ready"
        unread = found is None or found.problem.code == "plugin-reading"
        return "reading" if unread else "mistake"

    def pending(self, home: Path) -> str:
        """The state of a reading that goes or is still to begin, else "": a folder nobody
        asked to read has none."""
        if not self._begun:
            return "reading"
        with self._lock:
            reading = self._readings.get(resolved(home))
        return reading.state if reading else ""

    def wait(self, stop: threading.Event, until: Callable[[], bool]) -> None:
        """Block until `until()` is true, `stop` is set or the reader is closed."""
        while not (self._closed or until() or stop.wait(_POLL)):
            pass

    def close(self) -> None:
        """End uv and sync at once and wait for every reading to be over."""
        with self._lock:
            self._closed = True
            for reading in self._readings.values():
                reading.stop.set()
        for thread in self._threads:  # no more are added once closed
            thread.join()

    def _tell(self, home: Path) -> None:
        try:
            self._on_change(home)
        except Exception:
            log.exception("a listener of the plugins failed")

    def _run(self, home: Path, reading: _Reading) -> None:
        def progress(event) -> None:
            if reading.state != "preparing":
                reading.state = "preparing"
                self._tell(home)
            if self._progress is not None:
                self._progress(home, event)

        self._tell(home)
        found = read(
            self._copies,
            home,
            stop=reading.stop,
            progress=progress,
            timeout=self._timeout,
            slots=self._slots,
            **self._env,
        )
        with self._lock:
            if self._readings.get(home) is not reading:
                return  # forgotten
            del self._readings[home]
            if not reading.stop.is_set():
                copying.show(home, found)
        self._tell(home)
