"""The data folder as people see it: users with their profiles, groups of runs at any depth,
and the list of runs read from their records. Standard library, ``names`` and ``record`` only.

A user is a folder of the data folder; a group is any other folder inside a user; a run is a
folder holding a ``run.json`` and is never a user, a group, nor searched for more runs.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from nanoapp_core.names import folder_name, unique_folder
from nanoapp_core.record import RECORD_FORMAT, RUN_FILE, read_json, write_json

__all__ = [
    "PROFILE",
    "Profile",
    "ProfileDamaged",
    "THEMES",
    "RunStats",
    "RunSummary",
    "User",
    "Workspace",
    "is_run",
    "last_values",
    "set_notes",
]

PROFILE = "profile.json"
_BENCH_FILE = "bench.toml"
THEMES = ("system", "light", "dark")
log = logging.getLogger("nanoapp.core.workspace")


@dataclass(frozen=True)
class Profile:
    """A user's name as typed and preferences: language, theme, last group, exports after a run.

    ``theme`` is one of ``THEMES``; anything else in a file falls back to ``"system"``.
    """

    name: str
    language: str = "en"
    theme: str = "system"
    last_group: str | None = None
    export_after_run: tuple[str, ...] = ("csv", "png")

    def to_json(self) -> dict:
        """The ``profile.json`` content, ``export_after_run`` as a list."""
        return {
            "format": RECORD_FORMAT,
            "name": self.name,
            "language": self.language,
            "theme": self.theme,
            "last_group": self.last_group,
            "export_after_run": list(self.export_after_run),
        }

    @classmethod
    def from_json(cls, data: Mapping, *, name: str) -> Profile:
        """Read ``data``; a bad or missing field falls back alone to its default.

        ``name`` is the default for the name (the folder's). A missing field is silent,
        since an older profile may lack newer fields; one warning lists the invalid ones.
        """
        default = cls(name=name)
        bad: list[str] = []

        def text(key: str, fallback: str) -> str:
            value = data.get(key)
            if isinstance(value, str) and value:
                return value
            if key in data:
                bad.append(key)
            return fallback

        profile_name = text("name", default.name)
        language = text("language", default.language)
        theme = text("theme", default.theme)
        if theme not in THEMES:
            if "theme" not in bad:
                bad.append("theme")
            theme = default.theme
        last_group = data.get("last_group", ...)
        if (
            last_group is not ...
            and last_group is not None
            and not isinstance(last_group, str)
        ):
            bad.append("last_group")
            last_group = default.last_group
        exports = data.get("export_after_run")
        if isinstance(exports, list) and all(isinstance(e, str) for e in exports):
            export_after_run = tuple(exports)
        else:
            if "export_after_run" in data:
                bad.append("export_after_run")
            export_after_run = default.export_after_run
        if bad:
            log.warning(
                "Profile of %r: invalid %s, defaults used",
                name,
                ", ".join(bad),
            )
        return cls(
            profile_name,
            language,
            theme,
            default.last_group if last_group is ... else last_group,
            export_after_run,
        )


class ProfileDamaged(Exception):
    """A ``profile.json`` exists but cannot be read or is not an object; ``path`` is the file.

    Raised instead of overwriting it: what is in it may be worth more than the defaults.
    """

    def __init__(self, path: Path, reason: object) -> None:
        super().__init__(f"Profile {path} is unusable: {reason}")
        self.path = path


@dataclass(frozen=True)
class User:
    """A user: the folder in the data folder and the profile read from it."""

    folder: Path
    profile: Profile


def is_run(folder: Path) -> bool:
    """Whether ``folder`` is a run: it holds a ``run.json``."""
    return (folder / RUN_FILE).is_file()


@dataclass(frozen=True)
class RunSummary:
    """What the run list shows of one run, read from its ``run.json`` alone.

    ``parameters`` are ``(name, value, unit)``; ``user`` is the name as typed.
    """

    folder: Path
    run: str
    name: str
    sample: str
    notes: str
    experiment: str
    parameters: tuple[tuple[str, object, str | None], ...]
    state: str
    started: str
    ended: str | None
    points: int
    user: str
    group: str
    simulated: bool = False
    no_limits: tuple[str, ...] = ()
    safe: bool | None = None
    not_safe: tuple[str, ...] = ()
    in_name: tuple[str, ...] = ()
    duration: float | None = None

    def row(self, relative_to: Path | None = None) -> dict:
        """One flat row for a table: the folder (posix, relative to ``relative_to`` when
        given), the run's facts, then one key per parameter, ``vds [V]`` or ``n`` without unit.
        """
        folder = self.folder
        if relative_to is not None:
            folder = folder.relative_to(relative_to)
        row: dict = {
            "folder": folder.as_posix(),
            "started": self.started,
            "ended": self.ended,
            "state": self.state,
            "experiment": self.experiment,
            "name": self.name,
            "sample": self.sample,
            "points": self.points,
            "notes": self.notes,
            "simulated": self.simulated,
            "no_limits": ", ".join(self.no_limits),
            "safe": self.safe,
            "not_safe": ", ".join(self.not_safe),
        }
        for key, value, unit in self.parameters:
            row[f"{key} [{unit}]" if unit else key] = value
        return row


@dataclass(frozen=True)
class RunStats:
    """How many runs a folder holds and when the newest started (as stored; None if none).

    ``count`` counts every run folder, readable or not; ``last_started`` comes from the
    readable ones.
    """

    count: int
    last_started: str | None


def _summary(folder: Path, record: object) -> RunSummary:
    """Build a summary from a record; ValueError when it is not one."""
    if not isinstance(record, dict):
        raise ValueError("not a JSON object")
    started = record.get("started")
    if not isinstance(started, str):
        raise ValueError("no start time")
    ended = record.get("ended")
    experiment = record.get("experiment")
    user = record.get("user")
    parameters = tuple(
        (str(p["name"]), p.get("value"), p.get("unit") or None)
        for p in record.get("parameters") or ()
    )
    try:
        points = int(record.get("points") or 0)
    except (TypeError, ValueError) as error:
        raise ValueError("points is not a number") from error
    return RunSummary(
        folder=folder,
        run=str(record.get("run") or ""),
        name=str(record.get("name") or ""),
        sample=str(record.get("sample") or ""),
        notes=str(record.get("notes") or ""),
        experiment=str(experiment.get("name") or "")
        if isinstance(experiment, dict)
        else "",
        parameters=parameters,
        state=str(record.get("state") or ""),
        started=started,
        ended=ended if isinstance(ended, str) else None,
        points=points,
        user=str(user.get("name") or "") if isinstance(user, dict) else "",
        group=str(record.get("group") or ""),
        simulated=_simulated(record),
        no_limits=_names(record.get("no_limits"), "instruments"),
        safe=record["safe"] if isinstance(record.get("safe"), bool) else None,
        not_safe=_names(record.get("not_safe")),
        in_name=_names(record.get("in_name")),
        duration=_seconds(started, ended),
    )


def _seconds(started: str, ended: object) -> float | None:
    """Seconds from ``started`` to ``ended``; None when either is missing or not a time."""
    if not isinstance(ended, str):
        return None
    try:
        span = datetime.fromisoformat(ended) - datetime.fromisoformat(started)
    except ValueError, TypeError:
        return None
    return max(0.0, span.total_seconds())


def _simulated(record: dict) -> bool:
    instruments = record.get("instruments")
    return isinstance(instruments, list) and any(
        isinstance(item, dict) and item.get("simulated") is True for item in instruments
    )


def _names(value: object, key: str | None = None) -> tuple[str, ...]:
    """The names in a list, or in the list under `key` of a mapping; () for anything else."""
    if key is not None:
        value = value.get(key) if isinstance(value, dict) else None
    if not isinstance(value, list):
        return ()
    return tuple(str(item) for item in value)


def _merge(
    a: tuple[int, str | None], b: tuple[int, str | None]
) -> tuple[int, str | None]:
    """Add two (count, newest start) pairs."""
    if a[1] is None or (b[1] is not None and b[1] > a[1]):
        return a[0] + b[0], b[1]
    return a[0] + b[0], a[1]


def _subfolders(folder: Path) -> list[os.DirEntry]:
    """The non-hidden subfolders of ``folder``; none if it cannot be listed."""
    try:
        with os.scandir(folder) as entries:
            return [e for e in entries if not e.name.startswith(".") and e.is_dir()]
    except OSError:
        return []


class Workspace:
    """The users, groups and runs under one data folder. Nothing is created unasked."""

    def __init__(self, data_folder: Path) -> None:
        self.data_folder = Path(data_folder)

    def _load(self, folder: Path) -> User:
        path = folder / PROFILE
        fallback = Profile(name=folder.name)
        try:
            data = read_json(path)
        except FileNotFoundError:
            return User(folder, fallback)
        except (OSError, ValueError) as error:  # includes JSONDecodeError
            log.warning("Profile %s unusable, defaults: %s", path, error)
            return User(folder, fallback)
        if not isinstance(data, dict):
            log.warning("Profile %s unusable, defaults: not a JSON object", path)
            return User(folder, fallback)
        return User(folder, Profile.from_json(data, name=folder.name))

    def users(self) -> list[User]:
        """Every folder of the data folder that is not hidden and not a run, by name.

        A folder without ``profile.json`` is a user with the folder's name, and nothing is
        written. A damaged profile falls back to defaults with a warning. A missing data
        folder gives an empty list and is not created.
        """
        users = [
            self._load(Path(entry.path))
            for entry in _subfolders(self.data_folder)
            if not is_run(Path(entry.path))
        ]
        return sorted(users, key=lambda u: u.profile.name.casefold())

    def user(self, folder_name: str) -> User:
        """The user whose folder is ``folder_name``; LookupError when there is none."""
        folder = self.data_folder / folder_name
        if (
            not folder_name
            or Path(folder_name).name != folder_name
            or folder_name.startswith(".")
            or not folder.is_dir()
            or is_run(folder)
        ):
            raise LookupError(f"No user {folder_name!r} in {self.data_folder}")
        return self._load(folder)

    def create_user(self, name: str) -> User:
        """Make a user: a folder named from ``name`` (never one that exists) and its profile.

        The data folder is made if needed. The profile keeps ``name`` as typed.
        """
        self.data_folder.mkdir(parents=True, exist_ok=True)
        folder = unique_folder(self.data_folder, folder_name(name))
        profile = Profile(name=name)
        write_json(folder / PROFILE, profile.to_json())
        return User(folder, profile)

    def use(self, user: User) -> User:
        """Mark a first use: write the profile if the folder has none. Returns the user as stored."""
        if not (user.folder / PROFILE).exists():
            write_json(user.folder / PROFILE, user.profile.to_json())
        return self._load(user.folder)

    def save_profile(self, user: User, profile: Profile) -> User:
        """Write ``profile`` into the user's folder and return the user with it.

        ProfileDamaged, with nothing written, when the folder already holds a ``profile.json``
        that cannot be read or is not an object. A missing one is written.
        """
        path = user.folder / PROFILE
        try:
            current = read_json(path)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:  # includes JSONDecodeError
            raise ProfileDamaged(path, error) from error
        else:
            if not isinstance(current, dict):
                raise ProfileDamaged(path, "not a JSON object")
        write_json(user.folder / PROFILE, profile.to_json())
        return User(user.folder, profile)

    def groups(self, user: User) -> list[str]:
        """The groups of ``user`` as relative posix paths, at any depth, sorted.

        Runs are not groups and are not entered, so their ``exports`` folders never appear.
        """
        found: list[str] = []

        def walk(folder: Path, prefix: str) -> None:
            for entry in _subfolders(folder):
                path = Path(entry.path)
                if is_run(path):
                    continue
                relative = f"{prefix}{entry.name}"
                found.append(relative)
                walk(path, f"{relative}/")

        walk(user.folder, "")
        return sorted(found, key=str.casefold)

    def group_folder(self, user: User, group: str) -> Path:
        """The folder ``group`` (``a/b``) in ``user``, made with its parents.

        Each part becomes a valid folder name. ValueError names a group that is empty, ``.``,
        ``..``, absolute, or with a part that is a run.
        """
        folder = self._group_path(user, group)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def bench_path(self, user: User, group: str) -> Path:
        """The group's ``bench.toml``; nothing is made. ValueError as for ``group_folder``."""
        return self._group_path(user, group) / _BENCH_FILE

    def bench_candidates(self, user: User, group: str) -> list[Path]:
        """The benches a new group may start from: its parent group's (for ``a/b/c``, that of
        ``a/b``), then the one of the user's last group when that is another group.

        Paths only: they may not exist.
        """
        found: list[Path] = []
        target = self.bench_path(user, group)
        parts = group.replace("\\", "/").split("/")
        if len(parts) > 1:
            found.append(self.bench_path(user, "/".join(parts[:-1])))
        last = user.profile.last_group
        if last:
            try:
                path = self.bench_path(user, last)
            except ValueError:
                return found
            if path != target and path not in found:
                found.append(path)
        return found

    def _group_path(self, user: User, group: str) -> Path:
        """The folder of ``group`` (``a/b``) in ``user``; nothing is made.

        Each part becomes a valid folder name. ValueError names the group when it is empty,
        ``.``, ``..``, absolute, or a part of it is a run.
        """
        parts = group.replace("\\", "/").split("/")
        if (
            PurePosixPath(group).is_absolute()
            or PureWindowsPath(group).is_absolute()
            or PureWindowsPath(group).drive
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError(f"{group!r} is not a valid group path")
        folder = user.folder
        for part in parts:
            folder = folder / folder_name(part)
            if is_run(folder):
                raise ValueError(f"{part!r} in group {group!r} is a run, not a group")
        return folder

    def runs(self, folder: Path, *, below: bool = True) -> list[RunSummary]:
        """Every run under ``folder``, newest first, read from ``run.json`` alone.

        A run folder is not searched further. A record that cannot be read is skipped
        with one warning naming it; this never raises.

        ``below=False`` lists only the runs directly in ``folder``, none of its subgroups.
        """
        found: list[RunSummary] = []

        def walk(parent: Path) -> None:
            for entry in _subfolders(parent):
                path = Path(entry.path)
                try:
                    record = read_json(path / RUN_FILE)
                except FileNotFoundError, NotADirectoryError, IsADirectoryError:
                    if below:
                        walk(path)
                    continue
                except (OSError, ValueError) as error:
                    log.warning("Run %s skipped, record unreadable: %s", path, error)
                    continue
                try:
                    found.append(_summary(path, record))
                except (ValueError, KeyError, TypeError, AttributeError) as error:
                    log.warning("Run %s skipped, record unusable: %s", path, error)

        walk(Path(folder))
        found.sort(key=lambda r: (r.started, r.folder.as_posix()), reverse=True)
        return found

    def _scan(
        self, parent: Path, prefix: str, groups: dict[str, RunStats] | None
    ) -> tuple[int, str | None]:
        """Count the runs under ``parent`` with the rules of ``runs``, reading each record once.

        A run folder whose record cannot be read still counts (with no start time).

        When ``groups`` is given, each group below ``parent`` is added to it by relative path,
        counting the runs in it and in the groups below it.
        """
        total: tuple[int, str | None] = (0, None)
        for entry in _subfolders(parent):
            path = Path(entry.path)
            try:
                record = read_json(path / RUN_FILE)
            except FileNotFoundError, NotADirectoryError, IsADirectoryError:
                relative = f"{prefix}{entry.name}"
                below = self._scan(path, f"{relative}/", groups)
                if groups is not None:
                    groups[relative] = RunStats(*below)
                total = _merge(total, below)
                continue
            except (OSError, ValueError) as error:
                log.warning("Run %s skipped, record unreadable: %s", path, error)
                total = _merge(total, (1, None))  # still a run folder: it counts
                continue
            try:
                started = _summary(path, record).started
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                log.warning("Run %s skipped, record unusable: %s", path, error)
                total = _merge(total, (1, None))
                continue
            total = _merge(total, (1, started))
        return total

    def stats(self, folder: Path) -> RunStats:
        """The count and newest start of every run under ``folder``, at any depth.

        Same rules as ``runs``: a run folder is not searched further, hidden folders are
        skipped, a record that cannot be read is skipped with one warning; never raises.
        """
        return RunStats(*self._scan(Path(folder), "", None))

    def group_stats(self, user: User) -> dict[str, RunStats]:
        """``stats`` of each group of ``user``, keyed and ordered as ``groups`` returns them.

        A group counts the runs in it and in the groups below it. The user's folder is
        walked once and each record read once.
        """
        found: dict[str, RunStats] = {}
        self._scan(user.folder, "", found)
        return {key: found[key] for key in sorted(found, key=str.casefold)}

    def user_stats(self) -> dict[str, RunStats]:
        """``stats`` of each user's folder, keyed by the folder's name, for every user."""
        return {user.folder.name: self.stats(user.folder) for user in self.users()}


def last_values(group_folder: Path, experiment: str) -> Mapping | None:
    """What a form starts from: the newest run of `experiment` directly in this group.

    `experiment` is the name the experiment declares. Subgroups are not looked at, nor are
    runs whose record cannot be read. Returns `{"parameters": {name: value}, "sample": text}`,
    or None when the group has no such run.
    """
    best: tuple[str, str, dict] | None = None
    for entry in _subfolders(Path(group_folder)):
        try:
            record = read_json(Path(entry.path) / RUN_FILE)
            started = record["started"]
            declared = record["experiment"]
            if not isinstance(started, str) or declared["name"] != experiment:
                continue
        except OSError, ValueError, KeyError, TypeError:
            continue
        if best is None or (started, entry.name) > best[:2]:
            best = (started, entry.name, record)
    if best is None:
        return None
    record = best[2]
    parameters = {}
    for item in record.get("parameters") or ():
        if isinstance(item, dict) and "name" in item:
            parameters[str(item["name"])] = item.get("value")
    return {"parameters": parameters, "sample": str(record.get("sample") or "")}


def set_notes(run_folder: Path, notes: str, *, active: Collection[Path] = ()) -> None:
    """Write a run's notes: the record read and rewritten whole, atomically.

    ValueError for a folder that is not a run, a record that cannot be read, and a folder
    in `active` (the runs going now): a going run keeps its record in its writer, so the
    caller changes its notes through that writer. A run that has no ending and is not
    active was interrupted: it is completed first, the way `table.open_run` completes it,
    then its notes are written. Nothing is written for a refused folder.
    """
    folder = Path(run_folder)
    path = folder / RUN_FILE
    if _resolved(folder) in {_resolved(Path(one)) for one in active}:
        raise ValueError(
            f"{folder} is a run going now: change its notes through its writer"
        )
    try:
        record = read_json(path)
    except FileNotFoundError:
        raise ValueError(f"{folder} is not a run: it has no {RUN_FILE}") from None
    except (OSError, ValueError) as error:
        raise ValueError(f"{folder}: the record cannot be read ({error})") from None
    if not isinstance(record, dict):
        raise ValueError(f"{folder}: the record is not a JSON object")
    if record.get("state") == "running":  # not active, so left unfinished
        from nanoapp_core.table import RecordFormatError, open_run

        try:
            record = open_run(folder).record
        except (RecordFormatError, KeyError, TypeError, ValueError, OSError) as error:
            raise ValueError(
                f"{folder}: the run cannot be completed ({error})"
            ) from None
    record["notes"] = str(notes)
    write_json(path, record)


def _resolved(folder: Path) -> Path:
    try:
        return folder.resolve()
    except OSError:
        return folder
