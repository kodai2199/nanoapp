"""The app's settings file and its JSON-lines log. Standard library and ``record`` only."""

from __future__ import annotations

import json
import logging
import logging.handlers
import shutil
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from nanoapp_core.record import SETTINGS_FORMAT, read_json, write_json

SETTINGS_FILE = "settings.json"
LOG_FILE = "nanoapp.log.jsonl"
INSTRUMENTS_FILE = "instruments.toml"
DAMAGED_SUFFIX = ".damaged"
_LANGUAGE = re.compile(r"[A-Za-z_-]{2,8}")
FONTS = ("inter", "system")

log = logging.getLogger("nanoapp.core.settings")


@dataclass
class AppSettings:
    """What the app remembers between launches.

    ``data_folder`` is None for the default data folder (``SystemFolders.data``), which the
    caller chooses. ``last_user`` is a user's folder name. ``window`` is the main window's
    (width, height), None until one is saved. ``language`` is a language code of 2 to 8
    letters, ``_`` or ``-``; None until one is chosen. ``other_language`` is the last
    language other than English chosen (same form), for the side bar's switch. ``font`` is ``"inter"`` (the typeface
    the app ships) or ``"system"``. ``simulated`` shows the simulated instruments.
    ``queue_notifications`` sends a desktop notification when the queue holds or ends.
    ``intro_seen`` is whether the opening animation has been shown once. ``update_check`` asks
    GitHub for a newer release at start-up (M7).
    """

    data_folder: Path | None = None
    last_user: str | None = None
    window: tuple[int, int] | None = None
    language: str | None = None
    other_language: str | None = None
    font: str = "inter"
    simulated: bool = False
    queue_notifications: bool = True
    intro_seen: bool = False
    update_check: bool = True


def load_settings(folder: Path) -> AppSettings:
    """Read the settings in ``folder`` (``SystemFolders.settings``); never raises for a bad file.

    A missing file gives the defaults without a log line. A file that cannot be read, is not
    JSON or not an object gives the defaults; a field of the wrong type (a relative
    ``data_folder`` is one) falls back alone. Either way one warning names the file and what
    was wrong. Unknown keys are ignored.
    """
    path = folder / SETTINGS_FILE
    try:
        data = read_json(path)
    except FileNotFoundError:
        return AppSettings()
    except (
        OSError,
        ValueError,
    ) as error:  # includes UnicodeDecodeError and JSONDecodeError
        log.warning("Settings file %s is unusable, using defaults: %s", path, error)
        return AppSettings()
    if not isinstance(data, dict):
        log.warning(
            "Settings file %s is unusable, using defaults: not a JSON object", path
        )
        return AppSettings()
    settings = AppSettings()
    bad: list[str] = []
    data_folder = data.get("data_folder")
    if isinstance(data_folder, str) and Path(data_folder).is_absolute():
        settings.data_folder = Path(data_folder)
    elif data_folder is not None:
        bad.append("data_folder (an absolute path or null)")
    last_user = data.get("last_user")
    if isinstance(last_user, str):
        settings.last_user = last_user
    elif last_user is not None:
        bad.append("last_user (a string or null)")
    window = data.get("window")
    if (
        isinstance(window, list)
        and len(window) == 2
        and all(
            isinstance(n, int) and not isinstance(n, bool) and 200 <= n <= 20000
            for n in window
        )
    ):
        settings.window = (window[0], window[1])
    elif window is not None:
        bad.append("window (two sizes between 200 and 20000, or null)")
    language = data.get("language")
    if isinstance(language, str) and _LANGUAGE.fullmatch(language):
        settings.language = language
    elif language is not None:
        bad.append("language (a code of 2 to 8 letters, _ or -, or null)")
    other_language = data.get("other_language")
    if isinstance(other_language, str) and _LANGUAGE.fullmatch(other_language):
        settings.other_language = other_language
    elif other_language is not None:
        bad.append("other_language (a code of 2 to 8 letters, _ or -, or null)")
    simulated = data.get("simulated")
    if isinstance(simulated, bool):
        settings.simulated = simulated
    elif simulated is not None:
        bad.append("simulated (true or false)")
    queue_notifications = data.get("queue_notifications")
    if isinstance(queue_notifications, bool):
        settings.queue_notifications = queue_notifications
    elif queue_notifications is not None:
        bad.append("queue_notifications (true or false)")
    intro_seen = data.get("intro_seen")
    if isinstance(intro_seen, bool):
        settings.intro_seen = intro_seen
    elif intro_seen is not None:
        bad.append("intro_seen (true or false)")
    update_check = data.get("update_check")
    if isinstance(update_check, bool):
        settings.update_check = update_check
    elif update_check is not None:
        bad.append("update_check (true or false)")
    font = data.get("font")
    if font in FONTS:
        settings.font = font
    elif font is not None:
        bad.append('font ("inter" or "system")')
    if bad:
        log.warning("Settings file %s: ignored %s", path, ", ".join(bad))
    return settings


def instruments_path(folder: Path) -> Path:
    """The instruments of this PC: ``instruments.toml`` beside ``settings.json``."""
    return folder / INSTRUMENTS_FILE


def plugin_folders(
    settings_folder: Path,
    app_root: Path | None,
    shipped: Path | None = None,
    *,
    include_hidden: bool = False,
) -> list[Path]:
    """The folders plugins are looked in, in order.

    ``<app_root>/plugins`` (a checkout), ``shipped`` (the installed app's, only when there is no
    ``app_root``), ``<settings>/plugins``, then each ``folder`` source of ``plugins.toml``.
    Existing folders only, each once.

    A plugin on record as hidden is left out (M7), unless ``include_hidden``: a folder that
    holds one is listed as its other sub-folders instead, and a hidden ``folder`` source is
    not listed. So every caller that looks through these folders offers no hidden plugin.
    """
    # here: this module stays free of the plugin reader
    from nanoapp_core import sources

    records = sources.read(settings_folder)
    hidden = (
        set()
        if include_hidden
        else {_resolved(record.path) for record in records if record.hidden}
    )
    candidates: list[Path] = []
    if app_root is not None:
        candidates.append(app_root / "plugins")
    elif shipped is not None:
        candidates.append(shipped)
    candidates.append(settings_folder / "plugins")
    candidates += [
        record.path
        for record in records
        if record.kind == "folder" and _resolved(record.path) not in hidden
    ]
    found: list[Path] = []
    seen: set[Path] = set()
    for folder in candidates:
        if not folder.is_dir():
            continue
        for place in _without(folder, hidden):
            if place.resolve() not in seen:
                seen.add(place.resolve())
                found.append(place)
    return found


def _resolved(path: Path) -> Path:
    try:
        return Path(path).resolve()
    except OSError:
        return Path(path)


def _without(folder: Path, hidden: set[Path]) -> list[Path]:
    """``folder``, or, when a hidden plugin is one of its sub-folders, its other sub-folders."""
    if not any(_resolved(path).parent == folder.resolve() for path in hidden):
        return [folder]
    try:
        children = sorted(folder.iterdir(), key=lambda path: path.name)
    except OSError:
        return []
    return [
        child
        for child in children
        if child.is_dir()
        and not child.name.startswith(".")
        and child.resolve() not in hidden
    ]


def is_damaged(folder: Path) -> bool:
    """True when ``folder``/``SETTINGS_FILE`` exists but does not load as a JSON object."""
    path = folder / SETTINGS_FILE
    try:
        return not isinstance(read_json(path), dict)
    except FileNotFoundError:
        return False
    except OSError, ValueError:  # UnicodeDecodeError and JSONDecodeError
        return True


def keep_damaged_copy(folder: Path) -> Path | None:
    """Copy a damaged settings file to ``SETTINGS_FILE + DAMAGED_SUFFIX`` beside it, once.

    Returns the copy's path (an existing copy is kept, not overwritten), or None when the file is
    missing or not damaged. The damaged file itself stays where it is.
    """
    if not is_damaged(folder):
        return None
    kept = folder / (SETTINGS_FILE + DAMAGED_SUFFIX)
    if not kept.exists():
        shutil.copyfile(folder / SETTINGS_FILE, kept)
    return kept


def save_settings(folder: Path, settings: AppSettings) -> None:
    """Write ``settings`` to ``folder`` (made, with parents, if missing), whole or not at all."""
    folder.mkdir(parents=True, exist_ok=True)
    keep_damaged_copy(folder)  # what is about to be replaced is not lost
    data = {
        "format": SETTINGS_FORMAT,
        "data_folder": None
        if settings.data_folder is None
        else str(settings.data_folder),
        "last_user": settings.last_user,
        "window": None if settings.window is None else list(settings.window),
    }
    if settings.language is not None:  # absent until chosen, as in older files
        data["language"] = settings.language
    if (
        settings.other_language is not None
    ):  # absent until one is chosen, in older files
        data["other_language"] = settings.other_language
    if settings.font != "inter":  # absent when it is the default, as in older files
        data["font"] = settings.font
    if settings.simulated:  # absent when off, in older files
        data["simulated"] = True
    if not settings.queue_notifications:  # absent when on, in older files
        data["queue_notifications"] = False
    if settings.intro_seen:  # absent until seen, in older files
        data["intro_seen"] = True
    if not settings.update_check:  # absent when on, in older files
        data["update_check"] = False
    write_json(folder / SETTINGS_FILE, data)


class _JsonLinesFormatter(logging.Formatter):
    """One JSON object per record: time (UTC), level, logger, message and, if any, exc."""

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created, UTC).isoformat(
            timespec="milliseconds"
        )
        line = {
            "time": stamp,
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


def setup_app_log(
    folder: Path,
    *,
    max_bytes: int = 1_000_000,
    backups: int = 3,
    level: int = logging.INFO,
) -> logging.Handler:
    """Log the "nanoapp" logger and its children to ``folder``/``LOG_FILE`` as JSON lines.

    ``folder`` (``SystemFolders.logs``) is made if missing. The file rotates at ``max_bytes``,
    keeping ``backups`` old files. The logger's level is set to ``level`` if it is unset or
    higher. Called again for the same folder it adds nothing and returns the same handler;
    callers and tests remove and close the handler it returns.
    """
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOG_FILE
    logger = logging.getLogger("nanoapp")
    target = str(path.absolute())
    for existing in logger.handlers:
        if (
            isinstance(existing, logging.handlers.RotatingFileHandler)
            and existing.baseFilename == target
        ):
            return existing
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8"
    )
    handler.setFormatter(_JsonLinesFormatter())
    logger.addHandler(handler)
    if logger.level == logging.NOTSET or logger.level > level:
        logger.setLevel(level)
    return handler
