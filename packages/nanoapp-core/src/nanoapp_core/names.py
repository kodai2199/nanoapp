"""Names and system folders: a typed name made valid as a folder name on Windows, macOS and Linux,
a folder created beside others without a clash, and the per-user folders of each system.

Standard library only. ``system_folders`` creates nothing.
"""

import os
import re
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

__all__ = [
    "SystemFolders",
    "folder_name",
    "free_name",
    "plain_text",
    "run_folder_name",
    "author_root",
    "local_data",
    "system_folders",
    "unique_folder",
]

_MAX_BYTES = 200
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{port}{i}" for port in ("COM", "LPT") for i in "123456789¹²³"}
)


def _cut(text: str, limit: int) -> str:
    text = text[:limit]
    while len(text.encode("utf-8")) > _MAX_BYTES:
        text = text[:-1]
    return text.strip(" .")


def folder_name(text: str, *, fallback: str = "unnamed", limit: int = 80) -> str:
    """Turn a typed name into a folder name valid on Windows, macOS and Linux.

    >>> folder_name("con.txt")
    'con_.txt'
    >>> folder_name("a/b  c.")
    'a_b c'
    """
    name = unicodedata.normalize("NFC", text)
    name = _SPACES.sub(" ", name)
    name = _FORBIDDEN.sub("_", name).strip(" .")
    name = _cut(name, limit)
    stem, dot, rest = name.partition(".")
    if stem.rstrip(" ").upper() in _RESERVED:
        name = _cut(stem.rstrip(" ")[: max(limit - 1, 1)] + "_" + dot + rest, limit)
    return name or fallback


def _value_text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(value, "g")
    return str(value)


# what the date and time of a name not yet made are shown as (see `run_folder_name`)
START_STAMP = "YYYY-MM-DD_hhmmss"


def run_folder_name(
    started: datetime | None,
    experiment: str,
    name: str = "",
    parameters: Sequence[tuple[str, object, str | None]] = (),
) -> str:
    """The folder name of a run: date, time, experiment, run name, chosen parameters.

    ``parameters`` are ``(name, value, unit)`` in the order the experiment lists them
    in ``in_name``. The name is for people only; the record never relies on it.
    ``started`` None: the name of a run not begun, with `START_STAMP` where its date and time
    will be.

    >>> run_folder_name(datetime(2026, 11, 28, 14, 2, 13), "Transfer curve", "S12",
    ...                 [("vds", 0.1, "V")])
    '2026-11-28_140213_transfer-curve_S12_vds=0.1V'
    """
    stamp = START_STAMP if started is None else started.strftime("%Y-%m-%d_%H%M%S")
    parts = [stamp, "-".join(experiment.lower().split())]
    if name.strip():
        parts.append(name.strip())
    parts += [
        f"{key}={_value_text(value)}{unit or ''}" for key, value, unit in parameters
    ]
    return folder_name("_".join(parts), limit=120)


def free_name(parent: Path, name: str, *, own: Path | None = None) -> str:
    """Return ``name``, or ``name (2)``, ``name (3)`` ... when taken in ``parent``; nothing is made.

    The clash rule is that of ``unique_folder``: an entry of ``parent`` with the same name
    ignoring case. ``own``, when given, is an entry that does not count (a folder being renamed
    does not clash with itself). A missing ``parent`` has no entries.
    """
    try:
        taken = {
            entry.name.casefold()
            for entry in parent.iterdir()
            if own is None or entry.name != own.name
        }
    except FileNotFoundError:
        taken = set()
    n = 1
    while True:
        candidate = name if n == 1 else f"{name} ({n})"
        if candidate.casefold() not in taken:
            return candidate
        n += 1


def unique_folder(parent: Path, name: str) -> Path:
    """Create and return ``parent / name``, or ``name (2)``, ``name (3)`` ... when taken.

    A name is taken when an entry of ``parent`` has the same name ignoring case.
    ``parent`` must exist; the OSError is raised otherwise.

    >>> unique_folder(parent, "S12").name, unique_folder(parent, "s12").name  # doctest: +SKIP
    ('S12', 's12 (2)')
    """
    taken = {entry.name.casefold() for entry in parent.iterdir()}
    n = 1
    while True:
        candidate = name if n == 1 else f"{name} ({n})"
        n += 1
        if candidate.casefold() in taken:
            continue
        path = parent / candidate
        try:
            path.mkdir(exist_ok=False)
        except FileExistsError:
            taken = {entry.name.casefold() for entry in parent.iterdir()}
            taken.add(candidate.casefold())
            continue
        return path


@dataclass(frozen=True)
class SystemFolders:
    """The per-user folders of the system: settings, logs and documents."""

    settings: Path
    logs: Path
    documents: Path

    @property
    def data(self) -> Path:
        """The default data folder, ``NanoApp`` inside the documents folder."""
        return self.documents / "NanoApp"


def _absolute(environ: Mapping[str, str], key: str) -> Path | None:
    value = environ.get(key, "")
    if value and Path(value).is_absolute():
        return Path(value)
    return None


def system_folders(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> SystemFolders:
    """Return the per-user folders for ``platform``; nothing is created.

    >>> system_folders({}, "darwin", Path("/Users/a")).logs.as_posix()
    '/Users/a/Library/Logs/NanoApp'
    """
    env = os.environ if environ is None else environ
    plat = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    if plat == "win32":
        roaming = (
            Path(env["APPDATA"]) if env.get("APPDATA") else home / "AppData" / "Roaming"
        )
        local = (
            Path(env["LOCALAPPDATA"])
            if env.get("LOCALAPPDATA")
            else home / "AppData" / "Local"
        )
        profile = Path(env["USERPROFILE"]) if env.get("USERPROFILE") else home
        return SystemFolders(
            roaming / "NanoApp", local / "NanoApp" / "Logs", profile / "Documents"
        )
    if plat == "darwin":
        return SystemFolders(
            home / "Library" / "Application Support" / "NanoApp",
            home / "Library" / "Logs" / "NanoApp",
            home / "Documents",
        )
    config = _absolute(env, "XDG_CONFIG_HOME") or home / ".config"
    state = _absolute(env, "XDG_STATE_HOME") or home / ".local" / "state"
    documents = _absolute(env, "XDG_DOCUMENTS_DIR") or home / "Documents"
    return SystemFolders(config / "nanoapp", state / "nanoapp" / "logs", documents)


def author_root() -> Path:
    """Where the app keeps its copies of the authors' plugins and their environments: the
    user's local app data, never inside a zip or an AppImage. Not beside the shipped plugins'
    environments, which tidying these must never reach."""
    return local_data() / "authors"


def local_data(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """The app's folder in the user's local app data."""
    env = os.environ if environ is None else environ
    plat = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    if plat == "win32":
        local = env.get("LOCALAPPDATA")
        return (Path(local) if local else home / "AppData" / "Local") / "NanoApp"
    if plat == "darwin":
        return home / "Library" / "Application Support" / "NanoApp"
    data = env.get("XDG_DATA_HOME", "")
    # an XDG path is a POSIX one: "/x" is absolute here even where a drive letter is needed
    base = (
        Path(data)
        if data and PurePosixPath(data).is_absolute()
        else home / ".local" / "share"
    )
    return base / "nanoapp"


def plain_text(value: object) -> str:
    """An author's text as one string: the text, or the English one of a per-language mapping."""
    if isinstance(value, Mapping):
        return str(value.get("en") or "")
    return "" if value is None else str(value)


def natural_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """A sort key that reads digits as numbers: S2 before S10."""
    return tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
        for part in re.split(r"(\d+)", text)
        if part
    )
