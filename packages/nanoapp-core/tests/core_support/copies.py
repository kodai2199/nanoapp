"""What the copy tests share: fresh process-wide state and a plugin folder written by hand."""

import subprocess
import sys
from pathlib import Path

import pytest
from nanoapp_core import copies, environments


@pytest.fixture
def fresh(monkeypatch):
    """The process-wide state of copies and environments, empty for one test."""
    monkeypatch.setattr(environments, "_outside", [])
    monkeypatch.setattr(environments, "_used", set())
    monkeypatch.setattr(copies, "_copies", {})
    monkeypatch.setattr(copies, "_shown", {})
    monkeypatch.setattr(copies, "_is_author", None)


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def files_of(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def script(code: str, *args: object) -> subprocess.Popen:
    """Another app: a real process that talks over its pipes, one line at a time."""
    return subprocess.Popen(
        [sys.executable, "-c", code, *map(str, args)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
