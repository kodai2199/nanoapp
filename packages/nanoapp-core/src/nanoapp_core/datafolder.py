"""The data folder as people see it: users and their settings, their projects, the runs in
them, and the list of runs read from the records. Standard library, ``names`` and ``record``
only.

The user folder is a direct folder of the data folder; a project is a direct folder of a user
folder that is not a run (one level: a project never holds another project); a run is a folder
holding ``run.json``, and is never a user, a project, nor searched for more runs.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from nanoapp_core.names import folder_name, plain_text, unique_folder
from nanoapp_core.record import (
    RUN_FILE,
    SETTINGS_FORMAT,
    RecordFormatError,
    check_format,
    read_record,
)
from nanoapp_core.store import Store, read_json

__all__ = [
    "SETTINGS",
    "Settings",
    "SettingsDamaged",
    "THEMES",
    "RunStats",
    "RunSummary",
    "User",
    "DataFolder",
    "is_run",
    "last_parameters",
    "name_parts_of",
    "set_notes",
]

SETTINGS = "settings.json"
_BENCH_FILE = "bench.toml"
THEMES = ("system", "light", "dark")
# Where a project opens: its overview, a section, or the section left last ("last").
LANDINGS = ("overview", "bench", "experiments", "runs", "last")
log = logging.getLogger("nanoapp.core.datafolder")


@dataclass(frozen=True)
class Settings:
    """A user's settings: the name as typed, language, theme, last project, exports after a run,
    where a project opens.

    ``theme`` is one of ``THEMES``; anything else in a file falls back to ``"system"``. ``landing``
    is one of ``LANDINGS``; anything else falls back to ``"overview"``.
    """

    name: str
    language: str = "en"
    theme: str = "system"
    last_project: str | None = None
    export_after_run: tuple[str, ...] = ("csv", "png")
    other_language: str | None = None
    landing: str = "overview"

    def to_json(self) -> dict:
        """The ``settings.json`` content, ``export_after_run`` as a list."""
        data: dict = {
            "format": SETTINGS_FORMAT,
            "name": self.name,
            "language": self.language,
            "theme": self.theme,
            "last_project": self.last_project,
            "export_after_run": list(self.export_after_run),
            "landing": self.landing,
        }
        if self.other_language is not None:  # absent until one is chosen
            data["other_language"] = self.other_language
        return data

    @classmethod
    def from_json(cls, data: Mapping, *, name: str) -> Settings:
        """Read ``data``; a bad or missing field falls back alone to its default.

        ``name`` is the default for the name (the folder's). A missing field is silent
        (the person never set it); one warning lists the invalid ones.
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

        settings_name = text("name", default.name)
        language = text("language", default.language)
        theme = text("theme", default.theme)
        landing = text("landing", default.landing)
        if landing not in LANDINGS:
            if "landing" not in bad:
                bad.append("landing")
            landing = default.landing
        other_language = data.get("other_language")
        if not (isinstance(other_language, str) and other_language):
            if other_language is not None:
                bad.append("other_language")
            other_language = None
        if theme not in THEMES:
            if "theme" not in bad:
                bad.append("theme")
            theme = default.theme
        last_project = data.get("last_project", ...)
        if (
            last_project is not ...
            and last_project is not None
            and not isinstance(last_project, str)
        ):
            bad.append("last_project")
            last_project = default.last_project
        exports = data.get("export_after_run")
        if isinstance(exports, list) and all(isinstance(e, str) for e in exports):
            export_after_run = tuple(exports)
        else:
            if "export_after_run" in data:
                bad.append("export_after_run")
            export_after_run = default.export_after_run
        if bad:
            log.warning(
                "Settings of %r: invalid %s, defaults used",
                name,
                ", ".join(bad),
            )
        return cls(
            settings_name,
            language,
            theme,
            default.last_project if last_project is ... else last_project,
            export_after_run,
            other_language,
            landing,
        )


class SettingsDamaged(Exception):
    """A ``settings.json`` exists but cannot be read or is not an object; ``path`` is the file.

    Raised instead of overwriting it: what is in it may be worth more than the defaults.
    """

    def __init__(self, path: Path, reason: object) -> None:
        super().__init__(f"Settings {path} is unusable: {reason}")
        self.path = path


@dataclass(frozen=True)
class User:
    """A user: the folder in the data folder and the settings read from it."""

    folder: Path
    settings: Settings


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
    experiment: (
        str | Mapping[str, str]
    )  # the name as recorded: a text, or one per language
    parameters: tuple[tuple[str, object, str | None], ...]
    state: str
    started: str
    ended: str | None
    points: int
    user: str
    project: str
    simulated: bool = False
    no_limits: tuple[str, ...] = ()
    safe: bool | None = None
    not_safe: tuple[str, ...] = ()
    in_name: tuple[str, ...] = ()
    duration: float | None = None
    entry: str = ""  # the experiment entry the record names ("" if none)
    kind: str = "experiment"  # what made the record: "experiment" or "analysis"
    # parameter -> {sample: value}: what each sample had where the samples differed (an analysis)
    by_sample: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    # an analysis result's name as parts ({} for any other name): see `analyses._title`
    name_parts: Mapping[str, object] = field(default_factory=dict)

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
            "experiment": plain_text(self.experiment),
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


def _recorded_name(made_by: object) -> str | Mapping[str, str]:
    """The experiment's name as the record has it: a text, or one text per language ("" if none)."""
    name = made_by.get("name") if isinstance(made_by, dict) else None
    if isinstance(name, Mapping):
        return {str(code): str(text) for code, text in name.items()}
    return "" if name is None else str(name)


def _summary(folder: Path, record: object) -> RunSummary:
    """Build a summary from a record; ValueError when it is not one."""
    found = read_record(record)  # ValueError if it is not a JSON object
    record = found.raw
    started = record.get("started")
    if not isinstance(started, str):
        raise ValueError("no start time")
    ended = record.get("ended")
    user = found.user
    parameters = tuple(
        (str(p["name"]), p.get("value"), p.get("unit") or None)
        for p in record.get("parameters") or ()
    )
    by_sample = {
        str(p["name"]): dict(p["by_sample"])
        for p in record.get("parameters") or ()
        if isinstance(p.get("by_sample"), Mapping) and p["by_sample"]
    }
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
        experiment=_recorded_name(found.made_by),
        parameters=parameters,
        state=str(record.get("state") or ""),
        started=started,
        ended=ended if isinstance(ended, str) else None,
        points=points,
        user=str(user.get("name") or "") if isinstance(user, dict) else "",
        project=str(record.get("project") or ""),
        simulated=found.simulated,
        no_limits=found.unlimited,
        safe=found.safe,
        not_safe=found.not_safe,
        in_name=_names(record.get("in_name")),
        duration=_seconds(started, ended),
        entry=_entry(found.made_by),
        kind=found.kind,
        by_sample=by_sample,
        name_parts=name_parts_of(record),
    )


def name_parts_of(record: Mapping) -> dict[str, object]:
    """The parts of an analysis result's name in `record` (``name_parts``), or {} when they are
    missing or not whole: the name is then the text recorded as ``name``."""
    found = record.get("name_parts")
    if (
        isinstance(found, Mapping)
        and isinstance(found.get("analysis"), str)
        and isinstance(found.get("name"), (str, Mapping))
        and isinstance(found.get("runs"), int)
        and not isinstance(found.get("runs"), bool)
    ):
        return dict(found)
    return {}


def _entry(experiment: object) -> str:
    ref = experiment.get("entry") if isinstance(experiment, dict) else None
    return ref if isinstance(ref, str) else ""


def _seconds(started: str, ended: object) -> float | None:
    """Seconds from ``started`` to ``ended``; None when either is missing or not a time."""
    if not isinstance(ended, str):
        return None
    try:
        span = datetime.fromisoformat(ended) - datetime.fromisoformat(started)
    except ValueError, TypeError:
        return None
    return max(0.0, span.total_seconds())


def _names(value: object) -> tuple[str, ...]:
    """The names in a list; () for anything else."""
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


class DataFolder:
    """The users, projects and runs under one data folder. Nothing is created unasked."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _load(self, folder: Path) -> User:
        path = folder / SETTINGS
        fallback = Settings(name=folder.name)
        try:
            data = read_json(path)
        except FileNotFoundError:
            return User(folder, fallback)
        except (OSError, ValueError) as error:  # includes JSONDecodeError
            log.warning("Settings %s unusable, defaults: %s", path, error)
            return User(folder, fallback)
        if not isinstance(data, dict):
            log.warning("Settings %s unusable, defaults: not a JSON object", path)
            return User(folder, fallback)
        return User(folder, Settings.from_json(data, name=folder.name))

    def users(self) -> list[User]:
        """Every folder of the data folder that is not hidden and not a run, by name.

        A folder without ``settings.json`` is a user with the folder's name, and nothing is
        written. A damaged settings falls back to defaults with a warning. A missing data
        folder gives an empty list and is not created.
        """
        users = [
            self._load(Path(entry.path))
            for entry in _subfolders(self.path)
            if not is_run(Path(entry.path))
        ]
        return sorted(users, key=lambda u: u.settings.name.casefold())

    def user(self, folder_name: str) -> User:
        """The user whose folder is ``folder_name``; LookupError when there is none."""
        folder = self.path / folder_name
        if (
            not folder_name
            or Path(folder_name).name != folder_name
            or folder_name.startswith(".")
            or not folder.is_dir()
            or is_run(folder)
        ):
            raise LookupError(f"No user {folder_name!r} in {self.path}")
        return self._load(folder)

    def create_user(self, name: str) -> User:
        """Make a user: a folder named from ``name`` (never one that exists) and its settings.

        The data folder is made if needed. The settings keeps ``name`` as typed.
        """
        self.path.mkdir(parents=True, exist_ok=True)
        folder = unique_folder(self.path, folder_name(name))
        settings = Settings(name=name)
        Store(folder / SETTINGS, None).write(settings.to_json())
        return User(folder, settings)

    def use(self, user: User) -> User:
        """Mark a first use: write the settings if the folder has none. Returns the user as stored."""
        if not (user.folder / SETTINGS).exists():
            Store(user.folder / SETTINGS, None).write(user.settings.to_json())
        return self._load(user.folder)

    def save_settings(self, user: User, settings: Settings) -> User:
        """Write ``settings`` into the user's folder and return the user with it.

        SettingsDamaged, with nothing written, when the folder already holds a ``settings.json``
        that cannot be read or is not an object. A missing one is written.
        """
        path = user.folder / SETTINGS
        try:
            current = read_json(path)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:  # includes JSONDecodeError
            raise SettingsDamaged(path, error) from error
        else:
            if not isinstance(current, dict):
                raise SettingsDamaged(path, "not a JSON object")
        Store(user.folder / SETTINGS, None).write(settings.to_json())
        return User(user.folder, settings)

    def projects(self, user: User) -> list[str]:
        """The projects of ``user``: its direct folders that are not runs, sorted.

        A project is one level: a folder deeper inside a project that is not a run is not a
        project and is not listed. Runs are never projects, and hidden folders are skipped.
        """
        found = [
            entry.name
            for entry in _subfolders(user.folder)
            if not is_run(Path(entry.path))
        ]
        return sorted(found, key=str.casefold)

    def project_folder(self, user: User, project: str) -> Path:
        """The folder of ``project`` in ``user``, made if missing.

        The name becomes a valid folder name. ValueError with a sentence when ``project`` is empty,
        ``.``, ``..``, absolute, a run, or has a slash: a project cannot hold another project.
        """
        folder = self._project_path(user, project)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def bench_path(self, user: User, project: str) -> Path:
        """The project's ``bench.toml``; nothing is made. ValueError as for ``project_folder``."""
        return self._project_path(user, project) / _BENCH_FILE

    def bench_candidates(self, user: User, project: str) -> list[Path]:
        """The benches a new project can start from: the user's last project's, when it is
        another project than ``project``.

        Paths only: they may not exist.
        """
        found: list[Path] = []
        target = self.bench_path(user, project)
        last = user.settings.last_project
        if last:
            try:
                path = self.bench_path(user, last)
            except ValueError:
                return found
            if path != target:
                found.append(path)
        return found

    def _project_path(self, user: User, project: str) -> Path:
        """The folder of ``project`` in ``user``; nothing made.

        The name becomes a valid folder name. ValueError with a sentence when ``project`` is
        empty, ``.``, ``..``, absolute, has a slash (a project cannot hold another project), or
        names a run.
        """
        if (
            PurePosixPath(project).is_absolute()
            or PureWindowsPath(project).is_absolute()
            or PureWindowsPath(project).drive
            or project in ("", ".", "..")
        ):
            raise ValueError(f"{project!r} is not a valid project name.")
        if "/" in project or "\\" in project:
            raise ValueError(
                f"{project!r} is not a valid project name: a project cannot hold another "
                "project, so its name has no slash."
            )
        folder = user.folder / folder_name(project)
        if is_run(folder):
            raise ValueError(f"{project!r} is a run, not a project.")
        return folder

    def runs(self, folder: Path, *, below: bool = True) -> list[RunSummary]:
        """Every run under ``folder``, newest first, read from ``run.json`` alone.

        A run folder is not searched further. A record that cannot be read is skipped
        with one warning naming it; this never raises.

        ``below=False`` lists only the runs directly in ``folder``, none of those in folders below it.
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

    def _scan(self, parent: Path) -> tuple[int, str | None]:
        """Count runs under ``parent`` by the rules of ``runs``, reading each record once.

        A run folder whose record cannot be read still counts (with no start time).
        """
        total: tuple[int, str | None] = (0, None)
        for entry in _subfolders(parent):
            path = Path(entry.path)
            try:
                record = read_json(path / RUN_FILE)
            except FileNotFoundError, NotADirectoryError, IsADirectoryError:
                total = _merge(total, self._scan(path))
                continue
            except (OSError, ValueError) as error:
                log.warning("Run %s skipped, record unreadable: %s", path, error)
                total = _merge(total, (1, None))  # still a folder: counts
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
        return RunStats(*self._scan(Path(folder)))

    def project_stats(self, user: User) -> dict[str, RunStats]:
        """``stats`` of each project of ``user``, keyed and ordered as ``projects`` returns them.

        A project counts the runs in it, at any depth. Each record is read once.
        """
        return {name: self.stats(user.folder / name) for name in self.projects(user)}

    def user_stats(self) -> dict[str, RunStats]:
        """``stats`` of each user's folder, keyed by the folder's name, for every user."""
        return {user.folder.name: self.stats(user.folder) for user in self.users()}


def last_parameters(project_folder: Path, experiment: str) -> Mapping | None:
    """What a form starts from: the newest run of `experiment` (not an analysis) directly in this project.

    `experiment` is the name the experiment declares. Folders below it are not looked at, nor are
    runs whose record cannot be read. Returns `{"parameters": {name: value}, "sample": text}`,
    or None when the project has no such run.
    """
    best: tuple[str, str, dict] | None = None
    for entry in _subfolders(Path(project_folder)):
        try:
            record = read_record(Path(entry.path)).raw
            started = record["started"]
            declared = record["made_by"]
            if (
                not isinstance(started, str)
                or declared.get("kind", "experiment") != "experiment"
                or plain_text(declared["name"]) != plain_text(experiment)
            ):
                continue
        except OSError, ValueError, KeyError, TypeError, AttributeError:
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
    try:
        check_format(record)
    except RecordFormatError as error:
        raise ValueError(f"{folder}: {error}") from None
    if record.get("state") == "running":  # not active, so left unfinished
        from nanoapp_core.table import open_run

        try:
            record = open_run(folder).record
        except (RecordFormatError, KeyError, TypeError, ValueError, OSError) as error:
            raise ValueError(
                f"{folder}: the run cannot be completed ({error})"
            ) from None
    record["notes"] = str(notes)
    Store(path, None).write(record)


def _resolved(folder: Path) -> Path:
    try:
        return folder.resolve()
    except OSError:
        return folder
