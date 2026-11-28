"""The system's trash. The bridges call it as ``trash.move_to_trash`` so tests can replace it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile


def move_to_trash(path: Path) -> tuple[bool, str]:
    """Move a file or folder to the trash; ``(False, reason)`` when there is none or it refuses."""
    entry = QFile(str(path))
    if entry.moveToTrash():
        return True, ""
    return False, entry.errorString() or str(path)
