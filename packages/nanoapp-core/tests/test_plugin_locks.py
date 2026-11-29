"""Every plugin's lock file records the SDK version the workspace has now.

A stale lock makes `uv sync --locked` fail on a fresh checkout, where no old
environment hides it. Checked without uv and without the network.
"""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKIPPED = {".venv", "node_modules", "old"}


def _sdk_version() -> str:
    text = (ROOT / "packages" / "nanoapp-sdk" / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    return tomllib.loads(text)["project"]["version"]


def _locks() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("uv.lock")
        if not SKIPPED.intersection(path.relative_to(ROOT).parts)
    )


def _recorded(lock: Path) -> str | None:
    data = tomllib.loads(lock.read_text(encoding="utf-8"))
    for package in data.get("package", []):
        if package.get("name") == "nanoapp-sdk":
            return package.get("version")
    return None


def test_the_plugin_locks_are_found() -> None:
    names = {path.parent.name for path in _locks()}
    assert {"scenarios", "file-source-meter", "finders", "sim-source-meter"} <= names


def test_every_lock_records_the_sdk_version_of_the_workspace() -> None:
    expected = _sdk_version()
    stale = {}
    for lock in _locks():
        recorded = _recorded(lock)
        if recorded is not None and recorded != expected:
            stale[str(lock.relative_to(ROOT))] = recorded
    assert not stale, f"SDK is {expected}; run `uv lock` in each folder: {stale}"
