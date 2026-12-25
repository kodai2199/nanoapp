"""Build and locate one uv environment per plugin folder."""

import contextlib
import fnmatch
import functools
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, NamedTuple
from urllib.parse import urlsplit
from urllib.request import url2pathname

from nanoapp_core.problems import sentence
from nanoapp_core.store import Store, lock_file, resolved, unlock
from nanoapp_core.uvprogress import Progress, UvProgress, network_cause
from nanoapp_sdk.problem import Problem

log = logging.getLogger(__name__)

STAMP = "nanoapp-stamp"
_TAIL_LINES = 10
_POLL = 0.1  # how often a running uv is checked for `stop` and for the time limit
_TERMINATE_WAIT = 2.0
_NO_STAMP = "0" * 12

# (folder root, folder for the environments of the plugins under it, and for a root of copies the
# author's folder of one): process-wide, see `keep_outside`
_outside: list[tuple[Path, Path, Callable[[Path], Path | None] | None]] = []

# one lock per environment path, process-wide: two builds of one environment never overlap
_build_locks: dict[Path, threading.Lock] = {}
_build_locks_guard = threading.Lock()


class EnvironmentProblem(Exception):
    """A plugin's environment could not be built.

    `cause` is "uv-missing", "lock-outdated", "lock-missing", "build-failed",
    "not-prepared" (a copy whose environment is not built), "not-written" (the disk refused the
    stamp), "cancelled" (the caller asked to stop) or what a copy cannot hold: "own-workspace",
    "workspace-source", "source-inside", "source-left-out", "workspace-member". `message` is the English sentence (command line,
    logs); a window words the `cause` itself. `detail` is what the tool said, uv's own last
    lines ("" when it said nothing or was not run), kept apart from our words so it can be shown
    as the tool's; `timeout` is the seconds a build was given when it ran out of them; `network` is
    "no-connection" or "network-timeout" when uv's words say the network was the cause ("" otherwise).
    """

    def __init__(
        self,
        plugin: str,
        cause: str,
        message: str,
        detail: str = "",
        timeout: float | None = None,
        network: str = "",
    ):
        super().__init__(message)
        self.network = network
        self.plugin = plugin
        self.cause = cause
        self.detail = detail
        self.timeout = timeout


class ChangedMeanwhile(Exception):
    """The author's dependencies changed since the copy was taken: nothing was stamped."""


@dataclass(frozen=True)
class Copy:
    """A copy of an author's plugin (see `copies`, which makes them)."""

    folder: Path
    home: Path  # the author's folder
    code: str  # 12 hex of names and contents


def keep_outside(
    root: Path, envs: Path, home_of: Callable[[Path], Path | None] | None = None
) -> None:
    """Plugins under ``root`` get their environments in ``envs``, not in their own folder.

    For plugin folders the app must not write into (its own install), and, with ``home_of`` (the
    author's folder of a copy), for copies: those are built by ``prepare`` only. Process-wide; a
    second call for the same ``root`` replaces the first.
    """
    root = Path(root).resolve()
    _outside[:] = [known for known in _outside if known[0] != root]
    _outside.append((root, Path(envs).resolve(), home_of))


def _root_of(folder: Path):
    return next((known for known in _outside if folder.is_relative_to(known[0])), None)


def env_path(folder: Path, wanted: str | None = None) -> Path:
    """The environment folder of ``folder``: its ``.venv``, or ``<envs>/<name>-<hash of needs>``.

    The second form for a plugin under a `keep_outside` root; the name changes with what the
    plugin needs, so a new build never reuses an old environment. `wanted` is `needs(folder)` when
    the caller has it already: it reads the inside files.
    """
    folder = Path(folder).resolve()
    known = _root_of(folder)
    if known is None:
        return folder / ".venv"
    _, envs, home_of = known
    if home_of is None:
        return envs / f"{folder.name}-{(wanted or needs(folder) or _NO_STAMP)[:12]}"
    home = home_of(folder) or folder
    name = author_env(folder, home, wanted)
    return envs / (name or f"{folder.name}-{_NO_STAMP}")


def author_env(folder: Path, home: Path, wanted: str | None = None) -> str | None:
    """The name of the environment for the copy `folder` of the author's `home`, or None.

    A relative local package means another package from another place, so the places count too. 16 hex,
    not 12: the two kinds may share one folder, and neither removes the other's.
    """
    wanted = wanted or needs(folder)
    if wanted is None:
        return None
    digest = hashlib.sha256(wanted.encode())
    for local in _local(Path(folder)):
        if not os.path.isabs(local.place):
            place = os.path.normpath(Path(home) / local.place)
            digest.update(place.encode() + b"\0")
    return f"{folder_name(Path(home))}-{digest.hexdigest()[:16]}"


def folder_name(home: Path) -> str:
    """The name of a plugin's folder; a drive's root has none."""
    return home.name or "root"


def _table(value: object, *keys: str) -> dict:
    """The table at `keys`; {} when there is none."""
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, dict) else {}


class _Local(NamedTuple):
    """A package uv.lock takes from this computer."""

    name: str
    version: str
    kind: str  # "directory", "editable", "virtual", "path", "registry" or "git"
    place: str  # as uv.lock writes it: relative to the project, or absolute
    files: tuple[
        str, ...
    ]  # what it installs from, the same way; () for a folder of code


def _local(folder: Path) -> tuple[_Local, ...]:
    """The local packages of `folder`'s uv.lock, the plugin itself apart: every way a
    pyproject.toml can name one ends here, forks and dependency groups too."""
    try:
        return _parse_lock((folder / "uv.lock").read_bytes())
    except OSError:
        return ()


@functools.lru_cache(maxsize=64)  # asked at every look; a large lock is slow to parse
def _parse_lock(data: bytes) -> tuple[_Local, ...]:
    try:
        packages = tomllib.loads(data.decode("utf-8")).get("package")
    except ValueError:
        return ()
    found = []
    for package in packages if isinstance(packages, list) else []:
        for kind, place in _table(package, "source").items():
            if not isinstance(place, str) or kind == "subdirectory":
                continue
            if place.startswith("file://"):  # also a git repository on this computer
                place = url2pathname(urlsplit(place).path)
            # what has a URL is elsewhere; "." is the plugin's own entry, or a registry there
            if "://" in place or (
                kind != "registry" and os.path.normpath(place) == "."
            ):
                continue
            files = (place,) if kind == "path" else ()
            if kind == "registry":
                dists = [package.get("sdist"), *package.get("wheels", [])]
                files = tuple(
                    os.path.join(place, dist["path"])
                    for dist in dists
                    if isinstance(dist, dict) and "path" in dist
                )
            name, version = package.get("name", ""), package.get("version", "")
            found.append(_Local(name, version, kind, place, files))
    return tuple(found)


def _file_hash(file: Path) -> str:
    """As uv.lock records it."""
    with open(file, "rb") as opened:
        return hashlib.file_digest(opened, "sha256").hexdigest()


def not_copied(entry: Path, is_dir: bool) -> bool:
    """Whether a copy leaves `entry` of a plugin's folder out (see `copies`)."""
    if entry.name.startswith(".") or entry.name == "__pycache__":
        return True
    return is_dir and (
        entry.is_symlink()
        or os.path.isjunction(entry)
        or entry.name.endswith(".egg-info")  # what `uv lock` leaves for setuptools
        or (entry / "pyvenv.cfg").exists()
    )


def _workspace_of(home: Path) -> Path | None:
    """The parent folder whose uv workspace `home` is a member of, by uv's rules: the nearest
    pyproject.toml above decides; `*` stops at "/" in `members`, not in `exclude`."""
    for root in home.parents:
        if not (root / "pyproject.toml").is_file():
            continue
        workspace = _table(_project(root), "tool", "uv", "workspace")
        inside = home.relative_to(root)

        def patterns(key: str) -> list[str]:
            value = workspace.get(key)
            value = value if isinstance(value, list) else []
            return [os.path.normpath(one) for one in value if isinstance(one, str)]

        member = any(inside.full_match(p) for p in patterns("members"))
        excluded = any(
            fnmatch.fnmatchcase(inside.as_posix(), Path(p).as_posix())
            for p in patterns("exclude")
        )
        return root if member and not excluded else None
    return None


def _refused(plugin: str, cause: str, detail: str) -> EnvironmentProblem:
    facts = {"plugin": plugin, "cause": cause, "detail": detail}
    said = sentence(Problem("environment", facts))
    return EnvironmentProblem(plugin, cause, said, detail)


def _refuse_place(plugin: str, home: Path, place: str) -> None:
    """Refuse a local package inside the plugin that a run would not take from its copy: a
    folder of code, or a file the copy lacks or is not named relative to it."""
    written = Path(os.path.normpath(home / place))
    target = resolved(written)
    if not (written.is_relative_to(home) or target.is_relative_to(home)):
        return
    if target.is_dir():
        raise _refused(plugin, "source-inside", place)
    if os.path.isabs(place) or not written.is_relative_to(home):
        raise _refused(plugin, "source-left-out", place)
    parts = [written, *written.parents][: len(written.relative_to(home).parts)]
    if any(not_copied(part, part != written) for part in parts):
        raise _refused(plugin, "source-left-out", place)


def _refuse_outside_copy(plugin: str, home: Path) -> None:
    """A copy holds the plugin's folder and nothing else: refuse, before anything is written,
    what pyproject.toml shows of code a run would take from the folder itself, or of a lock
    file that would go elsewhere. `_refuse_locked` sees the rest."""
    for name, source in _table(_project(home), "tool", "uv", "sources").items():
        for one in source if isinstance(source, list) else [source]:
            if _table(one).get("workspace") is True:
                raise _refused(plugin, "workspace-source", name)
            if isinstance(_table(one).get("path"), str):
                _refuse_place(plugin, home, one["path"])
    # after the sources, so a package taken from the plugin's own workspace is named
    if "workspace" in _table(_project(home), "tool", "uv"):
        raise _refused(plugin, "own-workspace", str(home))
    if (root := _workspace_of(home)) is not None:
        raise _refused(plugin, "workspace-member", str(root))


def _refuse_locked(plugin: str, home: Path) -> None:
    """The same for every local package of uv.lock, which must be up to date."""
    for local in _local(home):
        for place in local.files or (local.place,):
            _refuse_place(plugin, home, place)


def _is_outside(folder: Path) -> bool:
    return _root_of(Path(folder).resolve()) is not None


def _is_copy(folder: Path) -> bool:
    known = _root_of(Path(folder).resolve())
    return known is not None and known[2] is not None


def _interpreter(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def find_uv() -> str:
    """The uv to run: beside this interpreter, at the root of a zip install, else ``UV``, else ``"uv"``.

    The beside-this-environment lookup also covers a uv installed with the app as a tool, as
    the script installs it where the user's PATH may not reach yet. A zip install keeps its uv at
    its root, above the folder of its Python (``sys.prefix``).
    """
    name = "uv.exe" if sys.platform == "win32" else "uv"
    folder = "Scripts" if sys.platform == "win32" else "bin"
    prefix = Path(sys.prefix)
    for bin_dir in (Path(sys.executable).parent, prefix / folder, prefix.parent):
        candidate = bin_dir / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return os.environ.get("UV") or "uv"


def repair_home(env: Path, python_home: Path) -> bool:
    """Point ``env``'s ``pyvenv.cfg`` at ``python_home`` when its ``home`` names a folder that is gone.

    A Windows environment's interpreter reads ``home`` from there and an absolute one goes stale
    when the folder holding both the environment and its Python is moved. True when rewritten;
    False when nothing needed it or the file cannot be written (read-only folder).
    """
    cfg = Path(env) / "pyvenv.cfg"
    try:
        lines = cfg.read_bytes().decode("utf-8").splitlines(keepends=True)
    except OSError:
        return False
    for number, line in enumerate(lines):
        key, equals, value = line.partition("=")
        if not equals or key.strip() != "home":
            continue
        if value.strip() and Path(value.strip()).is_dir():
            return False
        ending = line[len(line.rstrip("\r\n")) :]
        lines[number] = f"home = {python_home}{ending}"
        try:
            return Store(cfg, None).write_text("".join(lines))
        except OSError:
            return False
    return False


def python_path(folder: Path) -> Path:
    """The environment's interpreter, whether or not it exists yet; always absolute.

    Workers start in the plugin folder as working directory, so a path relative to the current
    directory would not lead the interpreter there.
    """
    return _interpreter(env_path(folder))


def _project(folder: Path) -> dict:
    """The folder's pyproject.toml; {} when it cannot be read."""
    try:
        return tomllib.loads(
            (folder / "pyproject.toml").read_bytes().decode("utf-8-sig")
        )
    except OSError, ValueError:
        return {}


def needs(folder: Path) -> str | None:
    """Hash of what the environment is built from: pyproject.toml without [tool.nanoapp] (the
    manifest changes with every new parameter and needs no build), uv.lock and the files it
    installs from inside the folder: one rebuilt under the same name may leave both as they
    were. None when any cannot be read."""
    try:
        return _needs(Path(folder))
    except OSError:
        return None


def _needs(folder: Path) -> str | None:
    """`needs`, saying which file cannot be read."""
    project = _project(folder)
    lock_file_bytes = (folder / "uv.lock").read_bytes()
    if not project:
        return None
    tool = project.get("tool")
    if isinstance(tool, dict):
        tool.pop("nanoapp", None)
        if not tool:
            del project["tool"]
    text = json.dumps(project, sort_keys=True, default=str)
    digest = hashlib.sha256(text.encode() + b"\0" + lock_file_bytes)
    folder = resolved(folder)
    for local in _local(folder):
        for file in local.files:
            inside = Path(os.path.normpath(folder / file))
            if not os.path.isabs(file) and inside.is_relative_to(folder):
                digest.update(_file_hash(inside).encode())
    return digest.hexdigest()


def is_current(folder: Path) -> bool:
    """True when the environment exists and was built from the present files. For an
    author's plugin ask it of the copy: the folder's own `.venv` is not what the app uses."""
    wanted = needs(folder)
    if wanted is None:
        return False
    env = env_path(folder, wanted)
    if not _interpreter(env).exists():
        return False
    try:
        return (env / STAMP).read_text(encoding="utf-8").strip() == wanted
    except OSError:
        return False


def is_ready(plugin: str, folder: Path) -> bool:
    """True when `ensure` would find the stamp and build nothing; starts no process."""
    return is_current(folder)


def _tail(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-_TAIL_LINES:])


def _lock_outdated(stderr: str) -> bool:
    low = stderr.lower()
    return "lockfile" in low and ("needs to be updated" in low or "--locked" in low)


def _cancelled(plugin: str) -> EnvironmentProblem:
    return EnvironmentProblem(
        plugin,
        "cancelled",
        f"Building the environment of plugin {plugin} was cancelled.",
    )


def _run(
    command: list[str],
    folder: Path,
    env: dict[str, str],
    timeout: float,
    stop: threading.Event | None,
    plugin: str,
    on_line: Callable[[str], None] | None = None,
    pass_fds: tuple[int, ...] = (),
) -> subprocess.CompletedProcess[str]:
    """Run uv like `subprocess.run`, but end it early when `stop` is set.

    uv's stderr is read line by line as it comes, each line given to `on_line`.
    """
    proc = subprocess.Popen(
        command,
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        pass_fds=pass_fds,
    )
    out: list[str] = []
    err: list[str] = []

    def pump(
        pipe: IO[str], into: list[str], each: Callable[[str], None] | None
    ) -> None:
        for line in pipe:
            into.append(line)
            if each is not None:
                try:
                    each(line.rstrip("\r\n"))
                except (
                    Exception
                ):  # a listener's fault must not stop the pipe being read
                    log.exception("a uv progress listener failed")

    assert proc.stdout is not None and proc.stderr is not None
    readers = [
        threading.Thread(target=pump, args=(proc.stdout, out, None), daemon=True),
        threading.Thread(target=pump, args=(proc.stderr, err, on_line), daemon=True),
    ]
    for reader in readers:
        reader.start()

    def drained() -> None:
        for reader in readers:
            reader.join(_TERMINATE_WAIT)

    deadline = time.monotonic() + timeout
    while True:
        try:
            proc.wait(timeout=max(0.0, min(_POLL, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            if stop is not None and stop.is_set():
                _end(proc)
                drained()
                raise _cancelled(plugin) from None
            if time.monotonic() >= deadline:
                _end(proc)
                drained()
                raise subprocess.TimeoutExpired(
                    command, timeout, stderr="".join(err)
                ) from None
            continue
        except BaseException:
            _end(proc)
            raise
        drained()
        return subprocess.CompletedProcess(
            command, proc.returncode, "".join(out), "".join(err)
        )


def _end(proc: subprocess.Popen[str]) -> None:
    """Terminate uv, then kill it if it does not go."""
    proc.terminate()
    try:
        proc.wait(timeout=_TERMINATE_WAIT)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def ensure(
    plugin: str,
    folder: Path,
    *,
    uv: str | None = None,
    python: str | None = None,
    offline: bool = False,
    timeout: float = 600.0,
    stop: threading.Event | None = None,
    progress: Callable[[Progress], None] | None = None,
) -> Path:
    """Make `<folder>/.venv` match the plugin's lock file and return its interpreter.

    When `stop` is set while uv runs, uv is ended and EnvironmentProblem with cause
    "cancelled" is raised (within a fraction of a second). `progress` hears what uv says as it
    says it (see `uvprogress`), in the thread that builds.

    A copy is never built here (cause "not-prepared"), nor waits for a build: what brings an
    output to zero must not wait for a download.
    """
    folder = Path(folder)
    if _is_copy(folder):
        if not is_current(folder):
            raise EnvironmentProblem(
                plugin,
                "not-prepared",
                f"The environment of plugin {plugin} is not prepared.",
            )
        return python_path(folder)
    with _build_lock(env_path(folder), plugin, stop):
        return _ensure(plugin, folder, uv, python, offline, timeout, stop, progress)


@contextlib.contextmanager
def _told(plugin: str, copy: Copy | None = None) -> Iterator[None]:
    """What the disk refuses (a file held by another program, unreadable, gone) is told, of the
    author's file and not the copy's."""
    try:
        yield
    except OSError as error:
        said = str(error)
        if copy is not None and isinstance(error.filename, str | Path):
            said = str(error.filename).replace(str(copy.folder), str(copy.home))
            said = f"{said}: {error.strerror}"
        raise _refused(plugin, "not-written", said) from None


def lock(
    plugin: str,
    home: Path,
    *,
    uv: str | None = None,
    python: str | None = None,
    offline: bool = False,
    timeout: float = 600.0,
    stop: threading.Event | None = None,
) -> None:
    """`uv lock` in the author's folder `home`: the one file the app writes there."""
    home = Path(home).resolve()
    with _told(plugin):
        _refuse_outside_copy(plugin, home)
        command = [uv or find_uv(), "lock", "--color", "never", "--project", str(home)]
        command += ["--python", python] if python is not None else []
        command += ["--offline"] if offline else []
        flags, pins = _upgrades(home)
        with _build_lock(home, plugin, stop):

            def run(*more: str) -> None:
                env = _clean_environ()
                _uv(plugin, [*command, *more], home, env, timeout, stop, None)

            try:
                run(*flags, *pins)
            except EnvironmentProblem as error:
                if not pins or error.cause != "build-failed" or error.timeout:
                    raise
                run(*flags)  # the pyproject.toml no longer takes the pinned version
        _refuse_locked(plugin, home)


def _upgrades(home: Path) -> tuple[list[str], list[str]]:
    """What makes `uv lock` read again a file rebuilt under the same name: it keeps the old
    hash and dependencies unless told to upgrade the package. For a file named by path, only
    when uv.lock lacks its hash (upgrading needs the other packages' metadata). A local
    registry records none, so its packages are upgraded at their version; those pins are
    second, to be dropped when pyproject.toml now asks for another."""
    local, flags, pins = _local(home), [], []
    if not local:
        return flags, pins
    locked = (home / "uv.lock").read_bytes()
    for one in local:
        if one.kind == "path":
            file = home / one.place
            # an absolute path into the plugin is refused, and uv keeps it once the author
            # has made it relative
            kept = os.path.isabs(one.place) and file.is_relative_to(home)
            if kept or (file.is_file() and _file_hash(file).encode() not in locked):
                flags += ["--upgrade-package", one.name]
        elif one.kind == "registry":
            # two versions under markers: two pins would contradict each other
            single = len({o.version for o in local if o.name == one.name}) == 1
            # a file replaced by a newer version: a pin would ask for the one that is gone
            there = all((home / file).is_file() for file in one.files)
            pin = f"{one.name}=={one.version}" if single and there else one.name
            pins += ["--upgrade-package", pin]
    return flags, pins


def prepare(
    plugin: str,
    copy: Copy,
    *,
    uv: str | None = None,
    python: str | None = None,
    offline: bool = False,
    timeout: float = 600.0,
    stop: threading.Event | None = None,
    progress: Callable[[Progress], None] | None = None,
) -> Path:
    """The interpreter of the environment `copy` needs, built first if it is not there.

    uv runs in the author's folder, so relative sources hold, and installs nothing that points
    back into it or beside it. Raises ChangedMeanwhile when the folder no longer fits the copy,
    else what `ensure` raises.
    """
    with _told(plugin, copy):
        _refuse_outside_copy(plugin, copy.home)
        _refuse_locked(plugin, copy.home)
        target = env_path(copy.folder)
        with (
            _build_lock(target, plugin, stop),
            _between_apps(target, plugin, stop, timeout) as held,
        ):
            if not is_current(copy.folder):
                if not (copy.folder / "uv.lock").is_file():
                    raise _lock_missing(plugin, copy.home)
                wanted = _needs(copy.folder)
                if wanted is None:  # an empty pyproject.toml
                    raise _lock_missing(plugin, copy.home)

                def fits() -> tuple:
                    with contextlib.suppress(OSError):
                        info = (copy.home / "uv.lock").stat()
                        return (
                            needs(copy.home) == wanted,
                            info.st_mtime_ns,
                            info.st_size,
                        )
                    return (False,)

                before = fits()
                if not before[0]:
                    raise ChangedMeanwhile(plugin)
                _drop_unstamped(plugin, target)
                # copied, not linked: an edit in the author's .venv would reach ours and uv's cache
                flags = ["--no-install-project", "--no-editable", "--link-mode=copy"]
                # or uv installs what it once built under that name, rebuilt since or not
                for name in sorted({local.name for local in _local(copy.folder)}):
                    flags += ["--reinstall-package", name]
                try:
                    _sync(
                        plugin, copy.home, target, flags, uv, python, offline, timeout,
                        stop, progress, held,
                    )  # fmt: skip
                except EnvironmentProblem as error:
                    if error.cause != "cancelled" and fits() != before:
                        raise ChangedMeanwhile(plugin) from None
                    raise
                if fits() != before:
                    raise ChangedMeanwhile(plugin)
                (target / STAMP).write_text(wanted, encoding="utf-8")
            return _interpreter(target)


@contextlib.contextmanager
def _between_apps(
    target: Path, plugin: str, stop: threading.Event | None, timeout: float
) -> Iterator[tuple[int, ...]]:
    """Hold environment ``target`` against another open app building it. Yields what uv
    inherits (not on Windows): one that outlives its app holds the environment until it ends."""
    target.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while (fd := lock_file(target.with_name(target.name + ".lock"))) is None:
        if (stop or threading.Event()).wait(_POLL):
            raise _cancelled(plugin)
        if time.monotonic() >= deadline:
            raise _timed_out(plugin, timeout)
    try:
        yield () if sys.platform == "win32" else (fd,)
    finally:
        unlock(fd, inherited=True)  # a stray child of uv must not keep it


@contextlib.contextmanager
def _build_lock(
    target: Path, plugin: str, stop: threading.Event | None
) -> Iterator[None]:
    """Hold the lock of environment ``target``; a wait for it still obeys ``stop``."""
    with _build_locks_guard:
        lock = _build_locks.setdefault(target, threading.Lock())
    while not lock.acquire(timeout=_POLL):
        if stop is not None and stop.is_set():
            raise _cancelled(plugin)
    try:
        yield
    finally:
        lock.release()


def _timed_out(plugin: str, timeout: float, tail: str = "") -> EnvironmentProblem:
    said = (
        f"Building the environment of plugin {plugin} timed out after "
        f"{timeout:g} seconds.\n{tail}"
    )
    return EnvironmentProblem(plugin, "build-failed", said.rstrip(), tail, timeout)


def _lock_missing(plugin: str, folder: Path) -> EnvironmentProblem:
    return EnvironmentProblem(
        plugin,
        "lock-missing",
        f"Plugin {plugin} has no uv.lock; run `uv lock` in {folder}.",
    )


def _ensure(
    plugin: str,
    folder: Path,
    uv: str | None,
    python: str | None,
    offline: bool,
    timeout: float,
    stop: threading.Event | None,
    progress: Callable[[Progress], None] | None = None,
) -> Path:
    if is_current(folder):
        return python_path(folder)
    if not (folder / "uv.lock").is_file():
        raise _lock_missing(plugin, folder)
    target = env_path(folder)
    outside = _is_outside(folder)
    # no lock file beside a `.venv`: in a clone it would count as the user's work
    between = (
        _between_apps(target, plugin, stop, timeout)
        if outside
        else contextlib.nullcontext(())
    )
    with _told(plugin), between as held:
        if is_current(folder):  # another app built it meanwhile
            return python_path(folder)
        # --inexact leaves the author's test tools alone when they are there.
        flags = ["--inexact"]
        if outside:
            _drop_unstamped(plugin, target)
        elif target.is_dir() and not (target / STAMP).exists():
            # theirs, so not deleted: what a cut-off build left is installed again
            flags.append("--reinstall")
        again = "--reinstall" in flags

        def sync(offline: bool) -> None:
            _sync(
                plugin, folder, target if outside else None, flags, uv, python,
                offline, timeout, stop, progress, held,
            )  # fmt: skip

        try:
            # from uv's cache first: online, --reinstall asks the index for all of it again
            sync(offline or again)
        except EnvironmentProblem as error:
            if not again or offline or error.cause != "build-failed" or error.timeout:
                raise
            sync(False)
        wanted = needs(folder)
        if wanted is not None:
            (target / STAMP).write_text(wanted, encoding="utf-8")
    if outside:
        _remove_older(target)
    return _interpreter(target)


def _drop_unstamped(plugin: str, target: Path) -> None:
    """Delete the environment `target` of ours when it has no stamp: its build was cut off, and
    uv would take a half-installed package as installed. Refused when a file stays (held open)."""
    if (target / STAMP).exists() or not target.exists():
        return
    shutil.rmtree(target, onexc=make_writable)
    if target.exists():
        raise _refused(plugin, "not-written", str(target))


def _clean_environ() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if key not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")
    }


def _sync(
    plugin: str,
    project: Path,
    outside: Path | None,
    flags: list[str],
    uv: str | None,
    python: str | None,
    offline: bool,
    timeout: float,
    stop: threading.Event | None,
    progress: Callable[[Progress], None] | None,
    held: tuple[int, ...] = (),
) -> None:
    """`uv sync` of `project`, into `outside` or else its `.venv`."""
    # Only what the plugin needs to run is installed, so no network is needed for
    # the author's test tools.
    command = [uv or find_uv(), "sync", "--locked", "--no-dev", *flags]
    command += ["--color", "never", "--project", str(project)]
    if python is not None:
        command += ["--python", python]
    if offline:
        command.append("--offline")
    env = _clean_environ()
    target = outside or project / ".venv"
    if outside:
        # the plugin's folder is not ours to write into: uv builds the environment elsewhere
        env["UV_PROJECT_ENVIRONMENT"] = str(outside)
        outside.parent.mkdir(parents=True, exist_ok=True)
    if stop is not None and stop.is_set():
        raise _cancelled(plugin)
    # A half-built environment must not look current.
    (target / STAMP).unlink(missing_ok=True)
    _uv(plugin, command, project, env, timeout, stop, progress, held)


def _uv(
    plugin: str,
    command: list[str],
    folder: Path,
    env: dict[str, str],
    timeout: float,
    stop: threading.Event | None,
    progress: Callable[[Progress], None] | None,
    held: tuple[int, ...] = (),
) -> None:
    """Run uv; its failures become EnvironmentProblem."""
    extra: dict = {"pass_fds": held} if held else {}
    if progress is not None:
        reader = UvProgress()

        def on_line(line: str) -> None:
            event = reader.feed(line)
            if event is not None:
                progress(event)

        progress(Progress("resolving"))
        extra["on_line"] = on_line
    try:
        done = _run(command, folder, env, timeout, stop, plugin, **extra)
    except FileNotFoundError:
        raise EnvironmentProblem(
            plugin,
            "uv-missing",
            f"Plugin {plugin} needs its own environment, but uv was not found "
            "and NanoApp needs it to build one. Install uv (https://docs.astral.sh/uv/) "
            "and try again.",
        ) from None
    except subprocess.TimeoutExpired as exc:
        partial = exc.stderr
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", errors="replace")
        raise _timed_out(plugin, timeout, _tail(partial or "")) from None
    if done.returncode != 0:
        if _lock_outdated(done.stderr):
            raise EnvironmentProblem(
                plugin,
                "lock-outdated",
                f"The uv.lock of plugin {plugin} does not match its pyproject.toml; "
                f"run `uv lock` in {folder}.",
            )
        tail = _tail(done.stderr)
        network = network_cause(done.stderr)
        said = {
            "no-connection": "There is no connection to the package index",
            "network-timeout": "The download timed out",
        }.get(network, f"Building the environment of plugin {plugin} failed")
        raise EnvironmentProblem(
            plugin,
            "build-failed",
            f"{said}.\n{tail}".rstrip(),
            tail,
            network=network,
        )


def _remove_older(target: Path) -> None:
    """Delete the other environments of ``target``'s plugin (``<name>-<12 hex>``) beside it."""
    name = target.name.rsplit("-", 1)[0]
    older = re.compile(re.escape(name) + r"-[0-9a-f]{12}")
    try:
        siblings = list(target.parent.iterdir())
    except OSError:
        return
    for other in siblings:
        if other != target and older.fullmatch(other.name) and other.is_dir():
            fd = lock_file(other.with_name(other.name + ".lock"))
            if fd is None:  # another app is building it
                continue
            # the stamp first: an environment that is half deleted must never look current
            try:
                (other / STAMP).unlink(missing_ok=True)
            except OSError:
                pass
            shutil.rmtree(other, onexc=make_writable)
            unlock(fd)


def make_writable(function, path, error) -> None:
    """`rmtree` handler: a read-only entry (Windows) is made writable and tried again; else skipped."""
    try:
        os.chmod(path, 0o700)
        function(path)
    except OSError:
        pass


class _Build:
    def __init__(self) -> None:
        self.stop = threading.Event()
        self.waiters: set[threading.Event] = set()
        self.done = False
        self.result: Path | None = None
        self.error: BaseException | None = None
        self.thread: threading.Thread | None = None


class Builds:
    """Builds environments for those who wait, one build per plugin folder at a time.

    `wait` returns when the build is over; whoever waits can leave at any moment (by
    setting its `wake` event) without hurting the others. The build goes on while
    anyone still waits; when the last one leaves, uv is stopped, in the background.
    """

    def __init__(self, **options: object):
        self._options = options
        self._lock = threading.Lock()
        self._running: dict[Path, _Build] = {}

    def wait(self, plugin: str, folder: Path, wake: threading.Event) -> Path:
        """The interpreter of `plugin`, once built; `wake` set earlier ends the wait.

        Raises what `ensure` raises, and EnvironmentProblem "cancelled" when `wake`
        was set before the build ended. The same event is also set when the build ends.
        """
        folder = Path(folder)
        with self._lock:
            build = self._running.get(folder)
            fresh = build is None or build.stop.is_set()
            if fresh:
                previous = build.thread if build is not None else None
                build = _Build()
                self._running[folder] = build
                build.thread = threading.Thread(
                    target=self._run,
                    args=(plugin, folder, build, previous),
                    name=f"build-{plugin}",
                    daemon=True,
                )
            assert build is not None
            build.waiters.add(wake)
            if fresh:
                assert build.thread is not None
                build.thread.start()
        wake.wait()
        with self._lock:
            build.waiters.discard(wake)
            finished = build.done
            if not finished and not build.waiters:
                build.stop.set()
        if not finished:
            raise _cancelled(plugin)
        if build.error is not None:
            raise build.error
        assert build.result is not None
        return build.result

    def _run(
        self,
        plugin: str,
        folder: Path,
        build: _Build,
        previous: threading.Thread | None,
    ) -> None:
        if previous is not None:
            previous.join()  # a stopped build of the same folder is still ending
        try:
            build.result = ensure(plugin, folder, stop=build.stop, **self._options)
        except BaseException as exc:
            build.error = exc
        with self._lock:
            build.done = True
            if self._running.get(folder) is build:
                del self._running[folder]
            waiting = list(build.waiters)
        for wake in waiting:
            wake.set()
