"""The Inter typeface the app ships, and the system's own UI family.

Importing this module touches no Qt; `load` and `system_family` need a QGuiApplication.
"""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger("nanoapp.app")

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FAMILY = "Inter"
FILES = (
    "Inter-Regular.ttf",
    "Inter-Medium.ttf",
    "Inter-SemiBold.ttf",
    "Inter-Bold.ttf",
)

# Font ids Qt gave each file added, so a second `load` adds nothing.
_loaded: dict[Path, int] = {}
# The system's family as first asked, before the app sets its own font on the application.
_system: str | None = None


def load() -> str:
    """Add the Inter files to Qt and return the family name, "Inter".

    Safe to call twice. A missing or unloadable file logs one warning and gives "", so the
    caller falls back to the system font.
    """
    from PySide6.QtGui import QFontDatabase

    problems: list[str] = []
    for name in FILES:
        path = FONT_DIR / name
        if path in _loaded:
            continue
        if not path.is_file():
            problems.append(f"{name} is missing")
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            problems.append(f"{name} cannot be loaded")
        else:
            _loaded[path] = font_id
    if problems:
        log.warning(
            "Inter not loaded from %s, using the system font: %s",
            FONT_DIR,
            ", ".join(problems),
        )
        return ""
    return FAMILY


def system_family() -> str:
    """The system's default UI family, read once: the first answer is kept.

    The app asks it before it sets its own font, so what it gives is the system's, never ours.
    """
    global _system
    if _system is None:
        from PySide6.QtGui import QFontDatabase

        _system = QFontDatabase.systemFont(
            QFontDatabase.SystemFont.GeneralFont
        ).family()
    return _system
