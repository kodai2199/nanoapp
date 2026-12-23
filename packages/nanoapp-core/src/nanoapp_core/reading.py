"""Reading an author's plugin: each save becomes a described copy, or a mistake with file and line.

The plugin's code runs in one place, `_describe`: a `sync` process in the copy, ended with its
children on a time limit, on close and with the app. A plugin with a driver is never run by the
watcher (`Reader`'s own thread): loading a driver could disturb a connected instrument, so its
code runs at `read_drivers` only.
"""

import ast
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
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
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

_POLL = 0.1  # how often a running sync is checked for `stop` and for the time limit
_TRIES = 3  # dependencies edited again while their environment is made
_TAIL = 4000  # bytes of stderr kept: a plugin may print without end
_LINE = 100_000
_SLOWEST = 60  # looks between two tries of a folder that cannot be read
_TYPED_DRIVER = re.compile(  # at the start of a line: a comment about one is none
    rb"^[ \t]*(@[ \t]*(\w+\.)*driver\b|(from\b[^\n#]*)?\bimport\b[^\n#]*\bdriver\b)",
    re.M,
)

# by copy folder: what reading it gave (None: it was read well). A copy never changes, so it
# is not read twice; `Reader.again` forgets a failure.
_outcomes: dict[Path, Problem | None] = {}


def has_driver(home: Path) -> bool:
    """Whether the last description has a driver, or a `.py` file that a copy takes has one.
    Before any description, the generated part the author wrote counts too."""
    home = resolved(home)
    return _has_driver(home, home)


def _has_driver(home: Path, files: Path, described: bool = False) -> bool:
    """`described`: what the last description said, also one that nothing shows."""
    found = copying.shown(home)
    last = found.copy.folder if found and found.copy else files
    return described or _declares_driver(last) or _names_driver(files)


def _project(folder: Path) -> dict:
    """pyproject.toml; raises OSError, or ValueError (which names the line)."""
    data = (folder / "pyproject.toml").read_bytes()
    try:
        return tomllib.loads(data.decode("utf-8"))
    except UnicodeDecodeError as error:
        line = data.count(b"\n", 0, error.start) + 1
        raise ValueError(f"not UTF-8 (at line {line})") from None


def _declared(folder: Path) -> list[dict]:
    try:
        blocks = _project(folder)["tool"]["nanoapp"]["declared"]
        return [block for block in blocks if isinstance(block, dict)]
    except OSError, ValueError, KeyError, TypeError:
        return []


def _declares_driver(folder: Path) -> bool:
    return any(block.get("kind") == "driver" for block in _declared(folder))


def _names_driver(folder: Path) -> bool:
    for parent, folders, files in os.walk(folder):
        folders[:] = [
            name
            for name in folders
            if not environments.not_copied(Path(parent, name), True)
        ]
        for name in files:
            if name.endswith(".py") and not name.startswith("."):
                if _file_names_driver(Path(parent, name)):
                    return True
    return False


def _file_names_driver(path: Path) -> bool:
    """The source names the SDK's own: `driver` imported absolutely (a re-export or another
    name must not hide it), the bare name called or decorating, or `x.driver` where x came
    from nanoapp_sdk by an import."""
    try:
        if not path.is_file():  # reading a pipe would never end
            return False
        data = path.read_bytes()
        tree = ast.parse(data)
    except OSError:
        return False
    except SyntaxError, ValueError, RecursionError, MemoryError:
        # none of it can run; but a driver being typed is still one
        return _TYPED_DRIVER.search(data) is not None
    nodes, sdk = list(ast.walk(tree)), set()
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for one in node.names:
                module = getattr(node, "module", one.name) or ""
                if module.split(".")[0] == "nanoapp_sdk" and not getattr(
                    node, "level", 0
                ):
                    sdk.add(one.asname or one.name.split(".")[0])
    for node in nodes:
        if isinstance(node, ast.ImportFrom):
            # a relative one names a file of the plugin, which is looked at itself
            found = not node.level and any(a.name == "driver" for a in node.names)
        elif isinstance(node, ast.Attribute):
            found = node.attr == "driver" and getattr(node.value, "id", None) in sdk
        elif isinstance(node, ast.Call):
            found = _is_driver(node.func)
        else:
            found = any(map(_is_driver, getattr(node, "decorator_list", ())))
        if found:
            return True
    return False


def _is_driver(node: ast.expr) -> bool:
    return isinstance(node, ast.Name) and node.id == "driver"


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
        if (
            code is None and not stop.is_set()
        ):  # too long: it says where it is, and ends
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                process.stdin.write(b"?")
                process.stdin.flush()
                process.wait(2.0)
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

    where = said.get("stuck") or _file_of(copy, said.get("loading", ""))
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

    for block in _declared(copy.folder):
        name = find(block, str(block.get("entry", "")))
        if name is not None:
            return Problem("copy-path", {"name": author_text(name, copy)})
    return None


# --- one reading ----------------------------------------------------------------------------


@dataclass
class _Reading:
    copy: Copy | None = None  # the newest one taken
    driver: bool = False
    described: bool = (
        False  # the last description had a driver: given, then maybe said anew
    )
    locked: bool = False  # `uv lock` ran: it may have written in the author's folder
    problem: Problem | None = None


def _take(copies: Copies, home: Path) -> Copy:
    try:
        return copies.take(home)
    except OSError as error:  # the folder's trouble, not the environment's
        name = Path(error.filename).name + ": " if error.filename else ""
        facts = {"detail": f"{name}{error.strerror or error}"}
        raise Refused(Problem("folder-unread", facts)) from None


def _attempt(
    result: _Reading,
    copies: Copies,
    home: Path,
    stop: threading.Event,
    progress: Callable | None,
    timeout: float,
    env: Mapping,
    watched: bool,
) -> None:
    plugin = environments.folder_name(home)
    for _ in range(_TRIES):
        copy = result.copy = _take(copies, home)
        try:
            _project(copy.folder)
        except ValueError as error:
            result.problem = Problem("manifest", {"detail": f"pyproject.toml: {error}"})
            return
        result.driver = _has_driver(home, copy.folder, result.described)
        if (failed := _outcomes.get(copy.folder)) is not None:
            result.problem = failed
            return
        try:
            if not environments.is_current(copy.folder):
                result.locked = True
                environments.lock(plugin, home, stop=stop, **env)
                copy = result.copy = _take(copies, home)  # with its uv.lock
                result.driver = _has_driver(home, copy.folder, result.described)
                environments.prepare(plugin, copy, stop=stop, progress=progress, **env)
        except environments.ChangedMeanwhile:
            continue
        if not (watched and result.driver):
            if copy.folder not in _outcomes:
                python = environments.python_path(copy.folder)
                result.problem = _describe(copy, python, stop, timeout)
                if stop.is_set():
                    return
                _outcomes[copy.folder] = result.problem
            result.problem = _outcomes[copy.folder]
            # a driver the look at the files missed, and remembered; a failure says nothing
            has = _declares_driver(copy.folder)
            if has or result.problem is None:
                result.described = has
            result.driver = result.driver or has
        return
    result.problem = Problem("plugin-reading", {"plugin": plugin})


def _reading(
    copies: Copies,
    home: Path,
    stop: threading.Event,
    progress: Callable | None,
    timeout: float,
    env: Mapping,
    watched: bool,
    described: bool = False,
) -> _Reading:
    """One reading of `home`. Every failure is its `problem`; "plugin-reading": read again."""
    result = _Reading(described=described)
    plugin = environments.folder_name(home)
    try:
        _attempt(result, copies, home, stop, progress, timeout, env, watched)
    except environments.EnvironmentProblem as error:
        if error.cause == "cancelled":
            result.problem = Problem("plugin-reading", {"plugin": plugin})
        else:
            result.problem = environment_problem(error)
            if result.copy:
                _outcomes[result.copy.folder] = result.problem
    except Refused as error:
        result.problem = error.problem
    except OSError as error:
        facts = {"plugin": plugin, "cause": "not-written", "detail": str(error)}
        result.problem = Problem("environment", facts)
    except Exception as error:  # one bad plugin must not stop the others
        log.exception("reading %s failed", home)
        facts = {"type": type(error).__name__, "detail": str(error)}
        result.problem = Problem("unexpected", facts)
    if stop.is_set():
        result.problem = Problem("plugin-reading", {"plugin": plugin})
    return result


def _as_shown(home: Path, result: _Reading) -> Shown:
    """A failed reading keeps the last good copy and says why."""
    if result.problem is None:
        return Shown(result.copy, None)
    before = copying.shown(home)
    return Shown(before.copy if before else None, result.problem)


def read(
    copies: Copies,
    home: Path,
    *,
    stop: threading.Event | None = None,
    progress: Callable | None = None,
    timeout: float = 60.0,
    **env: object,
) -> Shown:
    """Copy, prepare and describe the plugin in `home`, driver or not; nothing is shown.
    `timeout` is what describing may take; `env` goes to `environments.lock` and `prepare`
    (`uv`, `python`, `offline`)."""
    home = resolved(home)
    stop = stop or threading.Event()
    result = _reading(copies, home, stop, progress, timeout, env, watched=False)
    return _as_shown(home, result)


# --- the watcher ----------------------------------------------------------------------------


class _Plugin:
    def __init__(self) -> None:
        self.look: object = None  # the last one
        self.read: object = None  # the one the last reading began from
        self.again = False
        self.gone = 0  # looks in a row without it
        self.busy = ""  # "reading" or "preparing"
        self.newest: Path | None = None  # the folder of the last copy taken
        self.driver = False
        self.described = False  # the last description had a driver
        self.wait = self.due = 0  # looks before an unreadable folder is tried again
        self.reading = threading.Lock()
        self.thread: threading.Thread | None = None
        self.stop = threading.Event()  # set when the plugin goes, and on close


class Reader:
    """Looks at the authors' plugins every `every` seconds and reads each one that was saved.

    One thread looks; each reading has its own thread. `on_change(home)` is called on those
    threads. `progress(home, Progress)` hears what uv says while an environment is made; the
    other `options` are `read`'s. Join with `close` before `Copies.close`.

    A listener returns soon and does not call `close` (it would join its own thread) nor, from
    the "preparing" call, `read_drivers` of that plugin (it holds the lock that waits for).
    """

    def __init__(
        self,
        copies: Copies,
        homes: Callable[[], list[Path]],
        on_change: Callable[[Path], None],
        *,
        every: float = 1.0,
        progress: Callable | None = None,
        timeout: float = 60.0,
        **options: object,
    ):
        self._copies, self._homes, self._on_change = copies, homes, on_change
        self._every, self._progress = every, progress
        self._timeout, self._env = timeout, options
        self._lock = threading.RLock()  # the plugins and what is shown of them
        self._plugins: dict[Path, _Plugin] = {}
        self._stop = threading.Event()
        self._stops: set = set()  # of the `read_drivers` going on: `close` sets them
        self._idle = threading.Condition(self._lock)  # no `read_drivers` is going on
        self._threads: list[threading.Thread] = []  # also of plugins that are gone
        self._thread = threading.Thread(target=self._watch, name="reader", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        """End uv and sync at once and wait for every reading to be over."""
        with self._lock:
            self._stop.set()
            for stop in [*self._stops, *(p.stop for p in self._plugins.values())]:
                stop.set()
        if self._thread.is_alive():
            self._thread.join()
        for thread in self._threads:
            thread.join()
        with self._idle:
            self._idle.wait_for(lambda: not self._stops)

    def again(self, home: Path) -> None:
        """Read `home` again, also when its files are as they were ("Prepare again")."""
        with self._lock:
            plugin = self._plugins.get(resolved(home))
            if plugin is not None:
                plugin.again = True

    def state(self, home: Path) -> str:
        home = resolved(home)
        with self._lock:
            plugin = self._plugins.get(home)
            found = copying.shown(home)
            if plugin is not None and plugin.busy:
                return plugin.busy
            if found and found.problem and found.problem.code != "plugin-reading":
                return "mistake"
            if plugin is not None and self._unshown(home, plugin):
                return "changed" if found and found.copy else "new"
            return "ready" if found and found.copy else "reading"

    def drivers(self) -> list[Path]:
        with self._lock:
            return [
                home
                for home, plugin in self._plugins.items()
                if self._unshown(home, plugin)
            ]

    def _unshown(self, home: Path, plugin: _Plugin) -> bool:
        """A driver plugin whose newest save is not what is shown."""
        if not plugin.driver or plugin.newest is None:
            return False
        found = copying.shown(home)
        return (
            found is None
            or found.problem is not None
            or found.copy is None
            or found.copy.folder != plugin.newest
        )

    def read_drivers(
        self, homes: Iterable[Path], stop: threading.Event
    ) -> dict[Path, Shown]:
        """Read these driver plugins, running their code, and show nothing. A plugin that
        failed is tried again, a removed one is left out. When `stop` is set, the rest says
        "plugin-reading"."""
        results = {}
        with self._lock:
            self._stops.add(stop)
            if self._stop.is_set():
                stop.set()
        try:
            for home in map(resolved, homes):
                with self._lock:
                    known = home in self._plugins
                if not known and home not in map(resolved, self._homes()):
                    continue
                with self._lock:
                    plugin = self._plugins.setdefault(home, _Plugin())
                # the watcher may be in a long download of this plugin
                got = False
                while not (got or stop.is_set()):
                    got = plugin.reading.acquire(timeout=_POLL)
                if not got:
                    again = Problem("plugin-reading", {"plugin": home.name})
                    results[home] = _as_shown(home, _Reading(problem=again))
                    continue
                try:
                    if _outcomes.get(plugin.newest) is not None:
                        _outcomes.pop(plugin.newest, None)
                    result = self._one(home, plugin, stop, watched=False)
                    results[home] = _as_shown(home, result)
                finally:
                    plugin.reading.release()
        finally:
            with self._idle:
                self._stops.discard(stop)
                self._idle.notify_all()
        return results

    def show(self, results: Mapping[Path, Shown]) -> None:
        for home, found in results.items():
            home = resolved(home)
            with self._lock:
                if home not in self._plugins or self._stop.is_set():
                    continue  # removed since it was read
                copying.show(home, found)
                self._retry_later(self._plugins[home], found.problem)
            self._tell(home)

    def _retry_later(self, plugin: _Plugin, problem: Problem | None) -> None:
        """A folder that could not be read is tried again, less and less often: nothing may
        change when it can be."""
        if problem is None or problem.code != "folder-unread":
            plugin.wait = 0
        else:
            plugin.wait = plugin.due = min(2 * plugin.wait or 1, _SLOWEST)

    def _tell(self, home: Path) -> None:
        try:
            self._on_change(home)
        except Exception:
            log.exception("a listener of the plugins failed")

    def _watch(self) -> None:
        while not self._stop.wait(self._every):
            try:
                self._look()
            except Exception:  # the watcher outlives whatever goes wrong
                log.exception("looking at the plugins failed")

    def _look(self) -> None:
        homes = {resolved(home) for home in self._homes()}
        for home in homes:
            try:
                look = self._copies.look(home)
            except Refused as error:
                look = error.problem.code
            except OSError as error:
                look = str(error)
            with self._lock:
                plugin = self._plugins.setdefault(home, _Plugin())
                plugin.gone = 0
                # two looks alike: a file still being written is not read
                settled, plugin.look = look == plugin.look, look
                if plugin.due:
                    plugin.due -= 1
                    if not plugin.due:
                        plugin.read = None
                if (
                    not settled
                    or (look == plugin.read and not plugin.again)
                    or (plugin.thread is not None and plugin.thread.is_alive())
                    or self._stop.is_set()
                ):
                    continue
                if plugin.again:  # here: a reading going on would store it again
                    _outcomes.pop(plugin.newest, None)
                plugin.read, plugin.again, plugin.due = look, False, 0
                plugin.busy = "reading"
                plugin.thread = threading.Thread(
                    target=self._run, args=(home, plugin), name=f"read-{home.name}"
                )
                plugin.thread.start()
                self._threads = [t for t in self._threads if t.is_alive()]
                self._threads.append(plugin.thread)
        with self._lock:
            missing = [known for known in self._plugins if known not in homes]
        for home in missing:
            with self._lock:
                plugin = self._plugins[home]
                plugin.gone += 1
                # a manifest saved by renaming is away for a moment
                if plugin.gone < 2:
                    continue
                plugin.stop.set()
                del self._plugins[home]
                copying.forget(home)
            self._tell(home)

    def _run(self, home: Path, plugin: _Plugin) -> None:
        self._tell(home)
        with plugin.reading:
            result = self._one(home, plugin, plugin.stop, watched=True)
            if result.locked and result.copy is not None:
                self._pass_over(home, plugin, result.copy)
            with self._lock:
                plugin.busy = ""
                if self._plugins.get(home) is not plugin or plugin.stop.is_set():
                    return
                self._retry_later(plugin, result.problem)
                if result.problem and result.problem.code == "plugin-reading":
                    plugin.read = None  # the files moved under us: once more
                elif result.driver and result.problem is None:
                    # prepared only: the instruments go on with what is shown, and an
                    # earlier mistake is over
                    found = copying.shown(home)
                    if found and found.copy:
                        copying.show(home, Shown(found.copy, None))
                    else:
                        copying.forget(home)
                else:
                    copying.show(home, _as_shown(home, result))
        self._tell(home)

    def _pass_over(self, home: Path, plugin: _Plugin, copy: Copy) -> None:
        """A uv.lock we wrote is no save of the author's: when the folder is just what was
        read, its look counts as read."""
        with contextlib.suppress(Refused, OSError, RuntimeError):
            look = self._copies.look(home)
            if self._copies.take(home).folder == copy.folder:
                plugin.read = plugin.look = look

    def _one(
        self, home: Path, plugin: _Plugin, stop: threading.Event, watched: bool
    ) -> _Reading:
        def progress(event) -> None:
            if plugin.busy != "preparing" and watched:
                plugin.busy = "preparing"
                self._tell(home)
            if self._progress is not None:
                self._progress(home, event)

        result = _reading(
            self._copies,
            home,
            stop,
            progress,
            self._timeout,
            self._env,
            watched,
            plugin.described,
        )
        with self._lock:
            if result.copy is not None:
                plugin.newest, plugin.driver = result.copy.folder, result.driver
            plugin.described = result.described
        return result
