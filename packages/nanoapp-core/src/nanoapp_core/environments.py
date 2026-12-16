"""Build and locate one uv environment per plugin folder."""

import contextlib
import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO

from nanoapp_core.store import Store
from nanoapp_core.uvprogress import Progress, UvProgress, network_cause

log = logging.getLogger(__name__)

_STAMP = "nanoapp-stamp"
_TAIL_LINES = 10
_POLL = 0.1  # how often a running uv is checked for `stop` and for the time limit
_TERMINATE_WAIT = 2.0
_NO_STAMP = "0" * 12

# (folder root, folder for the environments of the plugins under it): process-wide, see `keep_outside`
_outside: list[tuple[Path, Path]] = []

# one lock per environment path, process-wide: two builds of one environment never overlap
_build_locks: dict[Path, threading.Lock] = {}
_build_locks_guard = threading.Lock()


class EnvironmentProblem(Exception):
    """A plugin's environment could not be built.

    `cause` is "uv-missing", "lock-outdated", "lock-missing", "build-failed" or
    "cancelled" (the caller asked to stop). `message` is the English sentence (command line,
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


def keep_outside(root: Path, envs: Path) -> None:
    """Plugins under ``root`` get their environments in ``envs``, not in their own folder.

    For plugin folders the app must not write into (its own install). Process-wide; a second
    call for the same ``root`` replaces the first.
    """
    root = Path(root).resolve()
    _outside[:] = [(known, where) for known, where in _outside if known != root]
    _outside.append((root, Path(envs).resolve()))


def env_path(folder: Path) -> Path:
    """The environment folder of ``folder``: its ``.venv``, or ``<envs>/<name>-<12 hex of stamp>``.

    The second form for a plugin under a `keep_outside` root; the name changes with the
    plugin's files, so a new build never reuses an old environment.
    """
    folder = Path(folder).resolve()
    for root, envs in _outside:
        if folder.is_relative_to(root):
            stamp = _fingerprint(folder) or _NO_STAMP
            return envs / f"{folder.name}-{stamp[:12]}"
    return folder / ".venv"


def _is_outside(folder: Path) -> bool:
    return env_path(folder).name != ".venv"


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


def _stamp_path(folder: Path) -> Path:
    return env_path(folder) / _STAMP


def _fingerprint(folder: Path) -> str | None:
    """Hash of pyproject.toml and uv.lock, or None when either is unreadable."""
    digest = hashlib.sha256()
    for name in ("pyproject.toml", "uv.lock"):
        try:
            data = (Path(folder) / name).read_bytes()
        except OSError:
            return None
        digest.update(str(len(data)).encode() + b":" + data)
    return digest.hexdigest()


def is_current(folder: Path) -> bool:
    """True when the environment exists and was built from the present files."""
    if not python_path(folder).exists():
        return False
    fingerprint = _fingerprint(folder)
    if fingerprint is None:
        return False
    try:
        return _stamp_path(folder).read_text(encoding="utf-8").strip() == fingerprint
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
    """
    folder = Path(folder)
    with _build_lock(env_path(folder), plugin, stop):
        return _ensure(plugin, folder, uv, python, offline, timeout, stop, progress)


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
    uv = uv or find_uv()
    if is_current(folder):
        return python_path(folder)
    if not (folder / "uv.lock").is_file():
        raise EnvironmentProblem(
            plugin,
            "lock-missing",
            f"Plugin {plugin} has no uv.lock; run `uv lock` in {folder}.",
        )
    # Only what the plugin needs to run is installed, so no network is needed for
    # the author's test tools; --inexact leaves them alone when they are there.
    command = [
        uv,
        "sync",
        "--locked",
        "--no-dev",
        "--inexact",
        "--color",
        "never",
        "--project",
        str(folder),
    ]
    if python is not None:
        command += ["--python", python]
    if offline:
        command.append("--offline")
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")
    }
    target = env_path(folder)
    outside = _is_outside(folder)
    if outside:
        # the plugin's folder is not ours to write into: uv builds the environment elsewhere
        env["UV_PROJECT_ENVIRONMENT"] = str(target)
        target.parent.mkdir(parents=True, exist_ok=True)
    if stop is not None and stop.is_set():
        raise _cancelled(plugin)
    # A half-built environment must not look current.
    (target / _STAMP).unlink(missing_ok=True)
    extra = {}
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
        tail = _tail(partial or "")
        raise EnvironmentProblem(
            plugin,
            "build-failed",
            f"Building the environment of plugin {plugin} timed out after "
            f"{timeout:g} seconds.\n{tail}".rstrip(),
            tail,
            timeout,
        ) from None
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
    fingerprint = _fingerprint(folder)
    if fingerprint is not None:
        (target / _STAMP).write_text(fingerprint, encoding="utf-8")
    if outside:
        _remove_older(target)
    return _interpreter(target)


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
            # the stamp first: an environment that is half deleted must never look current
            try:
                (other / _STAMP).unlink(missing_ok=True)
            except OSError:
                pass
            shutil.rmtree(other, onexc=_make_writable)


def _make_writable(function, path, error) -> None:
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
    """Builds environments for those who wait, one build per plugin at a time.

    `wait` returns when the build is over; whoever waits can leave at any moment (by
    setting its `wake` event) without hurting the others. The build goes on while
    anyone still waits; when the last one leaves, uv is stopped, in the background.
    """

    def __init__(self, **options: object):
        self._options = options
        self._lock = threading.Lock()
        self._running: dict[str, _Build] = {}

    def wait(self, plugin: str, folder: Path, wake: threading.Event) -> Path:
        """The interpreter of `plugin`, once built; `wake` set earlier ends the wait.

        Raises what `ensure` raises, and EnvironmentProblem "cancelled" when `wake`
        was set before the build ended. The same event is also set when the build ends.
        """
        with self._lock:
            build = self._running.get(plugin)
            fresh = build is None or build.stop.is_set()
            if fresh:
                previous = build.thread if build is not None else None
                build = _Build()
                self._running[plugin] = build
                build.thread = threading.Thread(
                    target=self._run,
                    args=(plugin, Path(folder), build, previous),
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
            if self._running.get(plugin) is build:
                del self._running[plugin]
            waiting = list(build.waiters)
        for wake in waiting:
            wake.set()
