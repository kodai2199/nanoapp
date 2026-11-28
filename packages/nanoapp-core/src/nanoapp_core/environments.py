"""Build and locate one uv environment per plugin folder."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

_STAMP = "nanoapp-stamp"
_TAIL_LINES = 10


class EnvironmentProblem(Exception):
    """A plugin's environment could not be built.

    `cause` is "uv-missing", "lock-outdated", "lock-missing" or "build-failed".
    """

    def __init__(self, plugin: str, cause: str, message: str):
        super().__init__(message)
        self.plugin = plugin
        self.cause = cause


def python_path(folder: Path) -> Path:
    """The environment's interpreter, whether or not it exists yet; always absolute.

    Workers start with the plugin folder as their working directory, so a path
    relative to the current directory would not lead to the interpreter there.
    """
    venv = Path(folder).resolve() / ".venv"
    if sys.platform == "win32":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def _stamp_path(folder: Path) -> Path:
    return Path(folder) / ".venv" / _STAMP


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


def _tail(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-_TAIL_LINES:])


def _lock_outdated(stderr: str) -> bool:
    low = stderr.lower()
    return "lockfile" in low and ("needs to be updated" in low or "--locked" in low)


def ensure(
    plugin: str,
    folder: Path,
    *,
    uv: str = "uv",
    python: str | None = None,
    offline: bool = False,
    timeout: float = 600.0,
) -> Path:
    """Make `<folder>/.venv` match the plugin's lock file and return its interpreter."""
    folder = Path(folder)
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
    # A half-built environment must not look current.
    _stamp_path(folder).unlink(missing_ok=True)
    try:
        done = subprocess.run(
            command,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        raise EnvironmentProblem(
            plugin,
            "uv-missing",
            f"Plugin {plugin} needs its own environment, but uv was not found "
            "and NanoApp needs it to build one.",
        ) from None
    except subprocess.TimeoutExpired as exc:
        partial = exc.stderr
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", errors="replace")
        raise EnvironmentProblem(
            plugin,
            "build-failed",
            f"Building the environment of plugin {plugin} timed out after "
            f"{timeout:g} seconds.\n{_tail(partial or '')}".rstrip(),
        ) from None
    if done.returncode != 0:
        if _lock_outdated(done.stderr):
            raise EnvironmentProblem(
                plugin,
                "lock-outdated",
                f"The uv.lock of plugin {plugin} does not match its pyproject.toml; "
                f"run `uv lock` in {folder}.",
            )
        raise EnvironmentProblem(
            plugin,
            "build-failed",
            f"Building the environment of plugin {plugin} failed.\n{_tail(done.stderr)}".rstrip(),
        )
    fingerprint = _fingerprint(folder)
    if fingerprint is not None:
        _stamp_path(folder).write_text(fingerprint, encoding="utf-8")
    return python_path(folder)
