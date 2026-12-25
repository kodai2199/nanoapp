"""The settings, the app's log and the places plugins live. Standard library and ``store`` only.

One document, a scope for each owner, and every setting lives in one scope:

- ``AppSettings``: this computer (``<settings folder>/settings.json``);
- ``UserSettings``: one lab user (``<user folder>/settings.json``, in the data folder).

There is no project scope: no setting sits in a project's files (``connections.toml`` is the
project's choice of channels, not a setting).

Each scope has one declaration (a frozen dataclass with its defaults and one check per field),
one reader (``read_settings``) and one writer (``write_settings``), both through ``Store``.
"""

from __future__ import annotations

import contextlib
import json
import logging
import logging.handlers
import re
from collections.abc import Callable
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, Self

from nanoapp_core.store import Store, StoreRefused, read_json, resolved, saving

SETTINGS_FILE = "settings.json"
LOG_FILE = "nanoapp.log.jsonl"
INSTRUMENTS_FILE = "instruments.toml"
APP_FORMAT = 2  # the shape of the app scope's file: changing it raises this
USER_FORMAT = 2  # the same, for the user scope's file
_LANGUAGE = re.compile(r"[A-Za-z_-]{2,8}")
FONTS = ("inter", "system")
THEMES = ("system", "light", "dark")
# Where a project opens: the overview, a section, or where the person left it ("last").
LANDINGS = ("overview", "instruments", "experiments", "runs", "last")
# How the experiments are listed: the last used first, or by name.
EXPERIMENT_ORDERS = ("last-used", "name")

# The narrowest share of the space beside the side bar a page's column may take.
MIN_SHARE = 0.3

log = logging.getLogger("nanoapp.core.settings")


# A check takes what a file or a caller gives and returns the value to keep; ValueError, naming
# what a good value is, when it is not one.
def _flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError("true or false")


def _text(value: object) -> str:
    if isinstance(value, str) and value:
        return value
    raise ValueError("a text")


def _text_or_none(value: object) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise ValueError("a string or null")


def _code(value: object) -> str:
    if isinstance(value, str) and _LANGUAGE.fullmatch(value):
        return value
    raise ValueError("a code of 2 to 8 letters, _ or -")


def _code_or_none(value: object) -> str | None:
    return None if value is None else _code(value)


def _folder(value: object) -> Path | None:
    if value is None:
        return None
    if isinstance(value, str | Path) and Path(value).is_absolute():
        return Path(value)
    raise ValueError("an absolute path or null")


def _size(value: object) -> tuple[int, int] | None:
    if value is None:
        return None
    if (
        isinstance(value, list | tuple)
        and len(value) == 2
        and all(
            isinstance(n, int) and not isinstance(n, bool) and 200 <= n <= 20000
            for n in value
        )
    ):
        return (value[0], value[1])
    raise ValueError("two sizes between 200 and 20000, or null")


def _one_of(*options: str) -> Callable[[object], str]:
    def check(value: object) -> str:
        if value in options:
            return value
        raise ValueError(" or ".join(f'"{option}"' for option in options))

    return check


def _kinds(value: object) -> tuple[str, ...]:
    if isinstance(value, list | tuple) and all(isinstance(kind, str) for kind in value):
        return tuple(value)
    raise ValueError("a list of texts")


def _share(value: object) -> float:
    if (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and (value == 0 or MIN_SHARE <= value <= 1)
    ):
        return float(value)
    raise ValueError(f"0 or a share from {MIN_SHARE} to 1")


def _last_channels(value: object) -> dict[str, dict[str, str]]:
    if isinstance(value, dict) and all(
        isinstance(key, str)
        and isinstance(roles, dict)
        and all(isinstance(k, str) and isinstance(v, str) for k, v in roles.items())
        for key, roles in value.items()
    ):
        return {key: dict(roles) for key, roles in value.items()}
    raise ValueError("a table of experiments, each a table of role and channel")


class _Scope:
    """What the scopes share: a check per field (``checks``), the way a field is changed
    (``with_value``) and the file's content (``to_json``)."""

    checks: ClassVar[dict[str, Callable[[object], object]]]
    format: ClassVar[int]

    def with_value(self, name: str, value: object) -> Self:
        """A copy with ``name`` set to ``value``; ValueError when there is no such setting
        in this scope or the value is not a good one."""
        check = self.checks.get(name)
        if check is None:
            raise ValueError(f"no setting {name!r} in {type(self).__name__}")
        try:
            return replace(self, **{name: check(value)})
        except ValueError as error:
            raise ValueError(f"{name} must be {error}") from error

    def to_json(self) -> dict:
        """The file's content: every field, paths as text and tuples as lists."""
        data: dict = {}
        for item in fields(self):
            value = getattr(self, item.name)
            if isinstance(value, Path):
                value = str(value)
            elif isinstance(value, tuple):
                value = list(value)
            data[item.name] = value
        return data


@dataclass(frozen=True)
class AppSettings(_Scope):
    """What this computer remembers across launches.

    ``data_folder`` is None for the default data folder (``SystemFolders.data``). ``last_user``
    is a user's folder name. ``window`` is the main window's (width, height), None until one is
    saved. ``last_language`` is the language last used here: the screen before any user is
    chosen shows in it and a new user starts with it. ``font`` is ``"inter"`` (the typeface
    the app ships) or ``"system"``. ``simulated`` shows simulated instruments.
    ``queue_notifications`` is whether a desktop notification tells when the queue holds or ends.
    ``intro_seen`` is whether the opening animation was shown once. ``update_check`` asks GitHub
    for a newer release at start-up (M7).
    """

    data_folder: Path | None = None
    last_user: str | None = None
    window: tuple[int, int] | None = None
    last_language: str = "en"
    font: str = "inter"
    simulated: bool = False
    queue_notifications: bool = True
    intro_seen: bool = False
    update_check: bool = True

    format: ClassVar[int] = APP_FORMAT
    checks: ClassVar[dict[str, Callable[[object], object]]] = {
        "data_folder": _folder,
        "last_user": _text_or_none,
        "window": _size,
        "last_language": _code,
        "font": _one_of(*FONTS),
        "simulated": _flag,
        "queue_notifications": _flag,
        "intro_seen": _flag,
        "update_check": _flag,
    }


@dataclass(frozen=True)
class UserSettings(_Scope):
    """One lab user's choices, which follow them: ``name`` as typed (the folder's name until
    one is typed), ``language`` and ``other_language`` (the last one other than English, for the
    side bar's switch), ``theme`` (one of ``THEMES``), ``last_project``, ``export_after_run``
    (the kinds written after a run), ``landing`` (one of ``LANDINGS``) and ``last_channels``
    (per experiment id, the channel last chosen for each role: a new project starts from it) and ``column_share`` (the share of the space beside the
    side bar that a page's column takes; 0 is the screen's default) and ``experiment_order`` (one of
    ``EXPERIMENT_ORDERS``)."""

    name: str
    language: str = "en"
    other_language: str | None = None
    theme: str = "system"
    last_project: str | None = None
    export_after_run: tuple[str, ...] = ("csv", "png")
    landing: str = "overview"
    last_channels: dict[str, dict[str, str]] = field(default_factory=dict)
    column_share: float = 0.0
    experiment_order: str = "last-used"

    format: ClassVar[int] = USER_FORMAT
    checks: ClassVar[dict[str, Callable[[object], object]]] = {
        "name": _text,
        "language": _code,
        "other_language": _code_or_none,
        "theme": _one_of(*THEMES),
        "last_project": _text_or_none,
        "export_after_run": _kinds,
        "landing": _one_of(*LANDINGS),
        "last_channels": _last_channels,
        "column_share": _share,
        "experiment_order": _one_of(*EXPERIMENT_ORDERS),
    }


def read_settings[S: _Scope](
    scope: type[S], folder: Path, **required: object
) -> tuple[S, Path | None]:
    """The ``scope``'s settings in ``folder``'s settings file, and where an unusable file
    went: ``(settings, kept)``. Never raises for a bad file.

    ``required`` gives the fields without a default (a user's ``name``). A missing file gives
    defaults silently. A damaged file, or one of another format, is set aside through ``Store``
    (``kept`` is where it went) and the defaults are used, with one warning. A file that
    cannot be read is not moved: defaults, a warning, ``kept`` None. A field that is not a good
    value falls back alone, and one warning names it; unknown keys are ignored.
    """
    path = folder / SETTINGS_FILE
    store = Store(path, scope.format)
    settings = scope(**required)
    try:
        data, kept = store.read_kept()
    except StoreRefused:  # another format: set aside like a damaged file
        data, kept = None, _set_aside(store)
    except OSError as error:
        log.warning("Settings file %s cannot be read, defaults: %s", path, error)
        return settings, None
    if data is None:
        if kept is not None:
            log.warning("Settings file %s unusable, kept as %s, defaults", path, kept)
        return settings, kept
    bad = []
    for name in scope.checks:
        if name not in data:
            continue
        try:
            settings = settings.with_value(name, data[name])
        except ValueError as error:
            bad.append(str(error))
    if bad:
        log.warning("Settings file %s: ignored %s", path, "; ".join(bad))
    return settings, None


def _set_aside(store: Store) -> Path | None:
    """``store``'s file moved aside; a failure is logged, never raised."""
    try:
        return store.set_aside()
    except OSError as error:
        log.warning("Settings file %s not set aside: %s", store.path, error)
        return None


def write_settings(folder: Path, settings: _Scope) -> None:
    """Write ``settings`` to ``folder``'s settings file (``folder`` made if missing), whole or
    not at all. OSError when it cannot be done."""
    folder.mkdir(parents=True, exist_ok=True)
    Store(folder / SETTINGS_FILE, settings.format).write(settings.to_json())


def save_change[S: _Scope](folder: Path, held: S, new: S) -> None:
    """Write the change from ``held`` to ``new`` on the file as it is now: another app may
    have saved other settings since ``held`` was read. OSError when it cannot be done, a file
    that cannot be read included."""
    folder.mkdir(parents=True, exist_ok=True)
    with saving(folder / SETTINGS_FILE):
        try:
            data = read_json(folder / SETTINGS_FILE)
        except FileNotFoundError, ValueError:
            data = None
        if isinstance(data, dict) and data.get("format") == held.format:
            for name in held.checks:
                if getattr(new, name) == getattr(held, name):
                    with contextlib.suppress(KeyError, ValueError):
                        new = new.with_value(name, data[name])
        write_settings(folder, new)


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

    An author's plugin that is loaded (see `copies`) is listed also when no folder here leads
    to it any more: it is away, or a link to it went or points elsewhere.

    A plugin on record as hidden is left out (M7), unless ``include_hidden``: a folder that
    holds one is listed as its other sub-folders instead, and a hidden ``folder`` source is
    not listed. So every caller that looks through these folders offers no hidden plugin.
    """
    # here: this module stays free of the plugin reader
    from nanoapp_core import copies, sources

    records = sources.read(settings_folder)
    hidden = (
        set()
        if include_hidden
        else {resolved(record.path) for record in records if record.hidden}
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
        if record.kind == "folder" and resolved(record.path) not in hidden
    ]
    loaded = set(copies.loaded())
    found: list[Path] = []
    seen: set[Path] = set()
    for folder in candidates:
        if not folder.is_dir() and resolved(folder) not in loaded:
            continue
        for place in _without(folder, hidden):
            if place.resolve() not in seen:
                seen.add(place.resolve())
                found.append(place)
    covered = set(seen)  # what is listed, and the sub-folders looked through
    for place in found:
        with contextlib.suppress(OSError):
            covered.update(
                c.resolve()
                for c in place.iterdir()
                if c.is_dir() and not c.name.startswith(".")
            )
    return found + sorted(loaded - hidden - covered)


def _without(folder: Path, hidden: set[Path]) -> list[Path]:
    """``folder``, or, when a hidden plugin is one of its sub-folders, its other sub-folders."""
    if not any(resolved(path).parent == folder.resolve() for path in hidden):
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
