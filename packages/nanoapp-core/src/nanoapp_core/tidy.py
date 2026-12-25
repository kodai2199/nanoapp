"""Tidying runs after the fact: a run's details, moving runs, renaming a project (M6.1).

Every change writes the record first and renames a folder second: ``run.json`` gets an
entry in its trail ``changes`` (and the new details) with the atomic write, then the folder
is renamed inside the data folder. When the rename fails the record is written back as it
was and the change is refused, so a run is never left half changed (spec F4).

The record is what happened (Q3): ``user`` and ``project`` keep saying who measured and
where; where a run is now is its folder. One trail entry::

    {"when": "2026-12-01T15:02:13.512+00:00", "what": "details" | "moved" | "project-renamed",
     "from": {...}, "to": {...}}

``details`` holds the fields that changed (``name``, ``sample``, ``notes``) and, when the
folder was renamed, ``folder`` (its name); ``moved`` holds ``project`` and ``folder`` (names);
``project-renamed`` holds ``project`` (names).

Standard library, ``names``, ``record`` and ``datafolder`` only.
"""

from __future__ import annotations

import copy
import dataclasses
import logging
import os
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from nanoapp_core import names
from nanoapp_core.datafolder import (
    DataFolder,
    RunSummary,
    User,
    is_run,
)
from nanoapp_core.record import (
    RUN_FILE,
    RecordFormatError,
    check_format,
    is_going,
    read_record,
    recording_in,
)
from nanoapp_core.store import Store, read_json, rename, resolved

__all__ = [
    "NAME_LIMIT",
    "Refused",
    "edit_run",
    "move_runs",
    "rename_project",
    "trail",
    "user_runs",
]

NAME_LIMIT = 80  # characters of a run's name or sample, as in the form
log = logging.getLogger("nanoapp.core.tidy")


class Refused(ValueError):
    """A change that was not made; nothing on disk was changed.

    ``code`` is one of: ``in-run`` (a run going or being written), ``not-a-run``,
    ``unreadable`` (the record cannot be read), ``invalid-name`` (empty project name, a
    line break or control character, longer than ``NAME_LIMIT``, a slash in a project
    name), ``name-taken`` (a project of that name exists, ignoring case), ``project-open``,
    ``not-a-project``, ``same-project``, ``os`` (the system refused; ``message`` holds its
    reason). ``path`` is the run or project concerned, when there is one. ``moved`` are the new
    folders of the runs that ``move_runs`` had moved before, the first ones asked.
    """

    moved: tuple[Path, ...] = ()

    def __init__(self, code: str, message: str, path: Path | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.path = path


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(now: Callable[[], datetime]) -> str:
    return now().isoformat(timespec="milliseconds")


def _line(text: str, what: str) -> str:
    """``text`` stripped, or ``invalid-name`` for a control character or too long a text."""
    text = str(text).strip()
    if len(text) > NAME_LIMIT:
        raise Refused(
            "invalid-name", f"The {what} is longer than {NAME_LIMIT} characters."
        )
    # line breaks, tabs and control characters; format characters (ZWJ, ZWNJ) belong to scripts
    if any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in text):
        raise Refused(
            "invalid-name", f"The {what} must be one line, without control characters."
        )
    return text


def _folder_name_of(record: Mapping, name: str) -> str:
    """The folder name of a run as ``names.run_folder_name`` makes it, for ``name``."""
    made_by = read_record(record).made_by
    values = {
        str(item["name"]): item
        for item in record.get("parameters") or ()
        if isinstance(item, Mapping) and "name" in item
    }
    chosen = [
        (key, values[key].get("value"), values[key].get("unit") or None)
        for key in record.get("in_name") or ()
        if key in values
    ]
    started = (
        datetime.fromisoformat(record["started"]).astimezone().replace(tzinfo=None)
    )
    return names.run_folder_name(
        started,
        names.plain_text(made_by.get("name")) or str(made_by.get("plugin", "")),
        name,
        chosen,
    )


def _read_record(folder: Path) -> dict:
    """The record of a run folder; ``not-a-run`` or ``unreadable`` when it cannot be had."""
    try:
        record = read_json(folder / RUN_FILE)
    except FileNotFoundError, NotADirectoryError:
        raise Refused(
            "not-a-run", f"{folder} is not a run: it has no {RUN_FILE}.", folder
        ) from None
    except (OSError, ValueError) as error:
        raise Refused(
            "unreadable", f"{folder}: the record cannot be read ({error}).", folder
        ) from None
    if not isinstance(record, dict):
        raise Refused(
            "unreadable", f"{folder}: the record is not a JSON object.", folder
        )
    try:
        check_format(record)
    except RecordFormatError as error:
        raise Refused("unreadable", f"{folder}: {error}", folder) from None
    return record


def _write_record(folder: Path, record: Mapping) -> None:
    try:
        Store(folder / RUN_FILE, None).write(record)
    except OSError as error:
        raise Refused(
            "os",
            f"{folder}: the record cannot be written ({error.strerror or error}).",
            folder,
        ) from None


def _restore(folder: Path, record: Mapping) -> None:
    try:
        Store(folder / RUN_FILE, None).write(record)
    except OSError as error:
        log.error("Record of %s could not be put back: %s", folder, error)


def _with_entry(record: dict, entry: dict) -> dict:
    """A copy of ``record`` with ``entry`` appended to its trail."""
    changed = copy.deepcopy(record)
    old = record.get("changes")
    changed["changes"] = [*old, entry] if isinstance(old, list) else [entry]
    return changed


def _rename(old: Path, new: Path, what: str) -> None:
    """Rename a folder; ``Refused('os')`` with the system's reason when it cannot be."""
    try:
        rename(old, new)
    except OSError as error:
        raise Refused("os", f"{what}: {error.strerror or error}", old) from None
    log.info("Renamed %s to %s", old, new)


def trail(record: Mapping) -> list[dict]:
    """The record's trail, oldest first; ``[]`` when it has none or it is not a list.

    Entries that are not objects are skipped.
    """
    changes = record.get("changes")
    if not isinstance(changes, list):
        return []
    return [entry for entry in changes if isinstance(entry, dict)]


def edit_run(
    run_folder: Path,
    *,
    name: str | None = None,
    sample: str | None = None,
    notes: str | None = None,
    active: Collection[Path] = (),
    now: Callable[[], datetime] = _now,
) -> Path:
    """Change an ended run's name, sample and notes, those given (None: as the record has it);
    return its folder (new when renamed).

    Name and sample are one line of at most ``NAME_LIMIT`` characters (``invalid-name``
    otherwise); leading and trailing spaces are dropped; any other character is allowed
    and the folder name makes it valid as M6 does. Nothing is written when nothing
    changed. A new name renames the folder to ``names.run_folder_name`` of the record's
    start (local time), the experiment's name, the new name and the parameters listed in
    ``in_name``; a folder of that name already there (ignoring case) gives the next free
    `` (2)``, `` (3)``. Notes or sample alone write only ``run.json``.

    Refused: ``in-run`` for a folder in ``active``; ``not-a-run``; ``unreadable``; a run
    left ``running`` and not active is completed first, as ``set_notes`` does.
    """
    folder = Path(run_folder)
    if is_going(folder, {resolved(Path(one)) for one in active}):
        raise Refused("in-run", f"{folder} is a run going now.", folder)
    record = _read_record(folder)
    new = {}
    if name is not None:
        new["name"] = _line(name, "name")
    if sample is not None:
        new["sample"] = _line(sample, "sample")
    if notes is not None:
        new["notes"] = str(notes)
    if record.get("state") == "running":  # not active, so left unfinished
        from nanoapp_core.table import open_run

        try:
            record = open_run(folder).record
        except (RecordFormatError, KeyError, TypeError, ValueError, OSError) as error:
            raise Refused(
                "unreadable",
                f"{folder}: the run cannot be completed ({error}).",
                folder,
            ) from None
    old = {key: str(record.get(key) or "") for key in new}
    before: dict = {}
    after: dict = {}
    for key in new:
        if new[key] != old[key]:
            before[key], after[key] = old[key], new[key]
    if not before:
        return folder
    target = folder
    if "name" in after:
        try:
            wanted = _folder_name_of(record, new["name"])
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise Refused(
                "unreadable", f"{folder}: no usable start time ({error}).", folder
            ) from None
        try:
            free = names.free_name(folder.parent, wanted, own=folder)
        except OSError as error:
            raise Refused(
                "os", f"{folder.parent}: {error.strerror or error}", folder
            ) from None
        target = folder.parent / free
        if target.name != folder.name:
            before["folder"], after["folder"] = folder.name, target.name
    entry = {"when": _stamp(now), "what": "details", "from": before, "to": after}
    changed = _with_entry(record, entry)
    changed.update({k: v for k, v in after.items() if k != "folder"})
    if "name" in after:  # a name typed is no longer the generated one the app words
        changed.pop("name_parts", None)
    _write_record(folder, changed)
    if target != folder:
        try:
            _rename(folder, target, f"The folder of {folder.name} cannot be renamed")
        except Refused:
            _restore(folder, record)
            raise
    log.info("Details of %s changed (%s); now %s", folder, ", ".join(after), target)
    return target


def move_runs(
    run_folders: Sequence[Path],
    project_folder: Path,
    *,
    active: Collection[Path] = (),
    now: Callable[[], datetime] = _now,
) -> list[Path]:
    """Move runs into another project of the same user; return their new folders, in order.

    ``project_folder`` must be an existing project folder of the same user folder as every
    run (``not-a-project`` otherwise; make a new project first with
    ``DataFolder.project_folder``). Each run keeps its folder name, or gets the next free
    `` (2)`` on a clash. All runs are checked before any moves: one in ``active``
    (``in-run``), not a run, unreadable, or already in that project (``same-project``)
    refuses the whole move. A run listed twice moves once. Runs are then moved one at a
    time; when one fails with ``os`` (record write, listing or rename) the ones already
    moved stay moved (each is whole) and ``Refused`` says how many moved in its message
    and has the failing run as ``path``.
    """
    runs: list[Path] = []
    seen: set[Path] = set()
    for one in run_folders:  # a run listed twice moves once
        run = Path(one)
        if resolved(run) not in seen:
            seen.add(resolved(run))
            runs.append(run)
    target = Path(project_folder)
    users = {resolved(run.parent.parent) for run in runs}
    try:
        not_a_project = (
            not target.is_dir()
            or is_run(target)
            or any(user != resolved(target.parent) for user in users)
        )
    except OSError as error:
        raise Refused("os", f"{target}: {error.strerror or error}", target) from None
    if not_a_project:
        raise Refused(
            "not-a-project",
            f"{target} is not a project of the same user as the runs.",
            target,
        )
    records: list[dict] = []
    for run in runs:
        if is_going(run, {resolved(Path(one)) for one in active}):
            raise Refused("in-run", f"{run} is a run going now.", run)
        records.append(_read_record(run))
        if resolved(run.parent) == resolved(target):
            raise Refused(
                "same-project", f"{run.name} is already in {target.name}.", run
            )
    moved: list[Path] = []
    for run, record in zip(runs, records):
        try:
            try:
                new = target / names.free_name(target, run.name)
            except OSError as error:
                raise Refused(
                    "os", f"{target}: {error.strerror or error}", run
                ) from None
            entry = {
                "when": _stamp(now),
                "what": "moved",
                "from": {"project": run.parent.name, "folder": run.name},
                "to": {"project": target.name, "folder": new.name},
            }
            _write_record(run, _with_entry(record, entry))
            try:
                _rename(run, new, f"{run.name} cannot be moved")
            except Refused:
                _restore(run, record)
                raise
        except Refused as error:
            failed = Refused(
                "os",
                f"{len(moved)} of {len(runs)} runs moved; {error}",
                run,
            )
            failed.moved = tuple(moved)
            raise failed from None
        moved.append(new)
    return moved


def rename_project(
    data: DataFolder,
    user: User,
    project: str,
    new_name: str,
    *,
    open_project: Path | None = None,
    active: Collection[Path] = (),
    now: Callable[[], datetime] = _now,
) -> tuple[User, Path]:
    """Rename a project of ``user``; return the user (settings updated) and the new folder.

    ``project`` is the folder name as listed by ``DataFolder.projects``. Refused:
    ``not-a-project``; ``project-open`` when ``open_project`` is that folder;
    ``in-run`` when any folder in ``active`` is inside it; ``invalid-name`` as
    ``DataFolder.project_folder`` refuses; ``name-taken`` when another project has the
    new name ignoring case (a change of case alone is allowed). Every run's record gets a
    ``project-renamed`` entry first, then the one folder rename; when the rename fails
    every record is written back. ``last_project`` follows when it named the project.
    Nothing changes when the name is the same.
    """
    try:
        listed = data.projects(user)
    except OSError as error:
        raise Refused("os", f"{user.folder}: {error.strerror or error}") from None
    if project not in listed:
        raise Refused("not-a-project", f"{project!r} is not a project of this user.")
    folder = user.folder / project
    new_name = _line(new_name, "project name")
    if new_name in ("", ".", "..") or "/" in new_name or "\\" in new_name:
        raise Refused(
            "invalid-name",
            f"{new_name!r} is not a valid project name: it is empty, or has a slash.",
        )
    new_folder_name = names.folder_name(new_name)
    if new_folder_name == project:
        return user, folder
    if open_project is not None and resolved(Path(open_project)) == resolved(folder):
        raise Refused("project-open", f"{project!r} is open: close it first.", folder)
    here = resolved(folder)
    if any(
        here == one or here in one.parents for one in map(resolved, map(Path, active))
    ) or recording_in(folder):
        raise Refused("in-run", f"A run is going in {project!r}.", folder)
    try:
        taken = any(
            entry.name != project
            and entry.name.casefold() == new_folder_name.casefold()
            for entry in user.folder.iterdir()
        )
    except OSError as error:
        raise Refused(
            "os", f"{user.folder}: {error.strerror or error}", folder
        ) from None
    if taken:
        raise Refused(
            "name-taken",
            f"There is already a project named {new_folder_name!r}.",
            folder,
        )
    target = user.folder / new_folder_name
    originals: list[tuple[Path, dict]] = []

    def put_back() -> None:
        for path, record in originals:
            _restore(path, record)

    for summary in data.runs(folder):
        try:
            record = read_json(summary.folder / RUN_FILE)
        except OSError, ValueError:
            continue
        if not isinstance(record, dict):
            continue
        entry = {
            "when": _stamp(now),
            "what": "project-renamed",
            "from": {"project": project},
            "to": {"project": new_folder_name},
        }
        try:
            _write_record(summary.folder, _with_entry(record, entry))
        except Refused:
            put_back()
            raise
        originals.append((summary.folder, record))
    what = f"The project {project!r} cannot be renamed"
    try:
        if (
            project != new_folder_name
            and project.casefold() == new_folder_name.casefold()
        ):
            # a change of case alone: through a name that is free on any file system
            # (visible, so a project left under it still shows in the list)
            try:
                free = names.free_name(user.folder, f"{new_folder_name} (renaming)")
            except OSError as error:
                raise Refused(
                    "os", f"{what}: {error.strerror or error}", folder
                ) from None
            temp = user.folder / free
            _rename(folder, temp, what)
            try:
                _rename(temp, target, what)
            except Refused:
                try:
                    os.rename(temp, folder)
                except OSError as error:
                    log.error("%s could not be put back: %s", folder, error)
                raise
        else:
            _rename(folder, target, what)
    except Refused as error:
        put_back()
        raise Refused("os", str(error), folder) from None
    if user.settings.last_project == project:
        settings = dataclasses.replace(user.settings, last_project=new_folder_name)
        try:
            user = data.save_settings(user, settings)
        except OSError as error:
            log.warning("last_project of %s not saved: %s", user.folder, error)
            user = dataclasses.replace(user, settings=settings)
    return user, target


def user_runs(data: DataFolder, user: User) -> list[tuple[str, RunSummary]]:
    """Every run of every project of ``user`` as ``(project, summary)``, newest first.

    Read with ``DataFolder.runs(folder, below=False)`` per project; never raises for an
    unreadable record (it is skipped, as there).
    """
    found = [
        (project, summary)
        for project in data.projects(user)
        for summary in data.runs(user.folder / project, below=False)
    ]
    found.sort(key=lambda one: (one[1].started, one[1].folder.as_posix()), reverse=True)
    return found
