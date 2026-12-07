"""The Run bridge: the form of the experiment opened, and the run that goes (or went last).

The form is kept per experiment while the project is open. The run comes from the control's
`RunView`, read on the window's thread whenever the control says it changed (through a feed:
never touched from a core thread). Every refusal of the core is `refused(action, code, detail)`;
a blocker's detail is JSON text (a list), a form field's is its name.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import math
import os
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from nanoapp_core.declared import RoleDecl, role_decls
from nanoapp_core.experiments import (
    _FILE_CEILING_KB,
    _FILE_KB,
    Offer,
    check_parameters,
)
from nanoapp_core.formcheck import FormResult, Pick
from nanoapp_core.runcontrol import LeftBehind, Request, RunRefused
from nanoapp_core.runner import Refused
from nanoapp_core.datafolder import last_values
from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication

from nanoapp.bridges._text import column_label, in_language
from nanoapp.bridges._hub import Feed, Job, launch, release_feed
from nanoapp.bridges.base import Bridge, reason
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments, _plain, blocker_detail
from nanoapp.bridges.runs import (
    EXPORT_KINDS,
    Runs,
    _one_line,
    _write_code,
    _write_export,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder
from nanoapp.plot import BuiltPlot, MapSpec, plot_spec, title_ids

log = logging.getLogger("nanoapp.run")

JOIN_WAIT = 5.0
GREW_MS = 100  # new curves are told to QML at most ten times a second
LOG_CAP = 50_000  # lines the log model keeps (the file keeps all)
FINAL = ("done", "aborted", "failed")
OLDER_LINES = "Older lines are in the log file only."
LEAVE_FORCE_AFTER = 10.0  # seconds in "stopping" before "Leave anyway" is offered
ABANDON_REASON = "The project was left while the run was still going: it was abandoned."


def copy_text(text: str) -> None:
    """Put `text` on the clipboard. Tests replace this."""
    QGuiApplication.clipboard().setText(text)


def _text(value: object) -> str:
    """A number as a person would type it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isfinite(value) and value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return "" if value is None else str(value)


def _kind(spec: Mapping[str, Any]) -> str:
    if spec.get("type") == "file":
        return "file"
    if spec.get("choices"):
        return "choice"
    return {"float": "number", "int": "integer", "bool": "switch"}.get(
        str(spec.get("type")), "text"
    )


def _typed(spec: Mapping[str, Any], value: object) -> object:
    """What a field holds for `value`: a bool for a switch, else text."""
    if _kind(spec) == "file":  # a read file's value, or none: never text
        return dict(value) if _is_file(value) else None
    if _kind(spec) == "switch":
        return bool(value)
    return value if isinstance(value, str) else _text(value)


def _group_name(group: object) -> str:
    """A group's name: its text, or (one text per language) the English one."""
    if isinstance(group, Mapping):
        return str(group.get("en") or next(iter(group.values()), ""))
    return "" if group is None else str(group)


def _choice_labels(spec: Mapping[str, Any], language: str) -> list[str]:
    """The labels of a choice's values in the app's language, aligned with `choices`; a value
    with no label shows its text."""
    given = spec.get("choice_labels") or {}
    return [
        in_language(given.get(_text(c)), language) or _text(c)
        for c in spec.get("choices") or []
    ]


def _parameter(spec: Mapping[str, Any], language: str) -> dict[str, Any]:
    found: dict[str, Any] = {
        "name": str(spec["name"]),
        "label": in_language(spec.get("label"), language) or str(spec["name"]),
        "help": in_language(spec.get("help"), language),
        "kind": _kind(spec),
        "unit": str(spec.get("unit") or ""),
        "min": spec.get("min"),
        "max": spec.get("max"),
        "choices": [_text(c) for c in spec.get("choices") or []],
        "choiceLabels": _choice_labels(spec, language),
        "default": _typed(spec, spec.get("default")),
        "group": _group_name(spec.get("group")),
        "when": _when(spec.get("when")),
    }
    if found["kind"] == "file":
        found["suffixes"] = list(spec.get("suffixes") or [])
        found["maxKb"] = spec.get("max_kb")
    return found


def _when(when: object) -> dict[str, Any] | None:
    if not isinstance(when, Mapping):
        return None
    return {"name": str(when["name"]), "values": list(when.get("values") or [])}


def _decls(offer: Offer, declared: Mapping | None) -> tuple[RoleDecl, ...]:
    """The roles of `offer` as its manifest declares them; the offer's (name, kind) when the
    manifest is not at hand."""
    if declared is not None:
        try:
            return role_decls(dict(declared))
        except ValueError:
            pass
    return tuple(RoleDecl(name, kind, ()) for name, kind in offer.roles)


def _base(name: str) -> str:
    return name.partition("[")[0]


def _channels(bench: Sequence[Mapping[str, Any]], role: str) -> list[dict[str, Any]]:
    """The channels the bench has for `role`, in bench order: bound and usable ones only (the form
    never offers a channel the bench has not limited or cannot reach)."""
    return [
        {
            "channel": str(entry["channel"]),
            "hold_only": bool(entry.get("holdOnly")),
            "endings": tuple(str(e) for e in entry.get("endings") or ()),
        }
        for entry in bench
        if (entry.get("role") or _base(str(entry.get("name")))) == role
        and entry.get("channel")
        and not entry.get("missingCode")
    ]


def _endings(
    decl: RoleDecl, hold_only: bool, kind_endings: Sequence[str] = ()
) -> list[str]:
    """The endings the role allows that the bench's kind allows; the first is the default."""
    if decl.at_end is not None:
        base = decl.at_end
    else:
        base = tuple(kind_endings) or ("zero", "hold")
    return [e for e in base if e == "hold" or not hold_only]


def _offered(
    decl: RoleDecl, bench: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    return [
        {
            "channel": found["channel"],
            "instrument": found["channel"].partition(":")[0],
            "label": found["channel"],
            "endings": _endings(decl, found["hold_only"], found["endings"]),
        }
        for found in _channels(bench, decl.name)
    ]


def _role_map(
    decl: RoleDecl, bench: Sequence[Mapping[str, Any]], language: str
) -> dict[str, Any]:
    offered = _offered(decl, bench)
    base = decl.at_end if decl.at_end is not None else ("zero", "hold")
    endings = (
        list(dict.fromkeys(e for o in offered for e in o["endings"]))
        if offered
        else list(base)
    )
    low, high = {"one": (1, 1), "optional": (0, 1)}.get(
        decl.shape, (decl.min, decl.max)
    )
    entry = next((e for e in bench if _base(str(e.get("name"))) == decl.name), {})
    return {
        "name": decl.name,
        "label": in_language(decl.label, language) or decl.name,
        "kind": decl.kind,
        "kindLabel": in_language(entry.get("kindLabel"), language) or decl.kind,
        "shape": decl.shape,
        "min": low,
        "max": high,
        "endings": endings,
        "settings": [_parameter(spec, language) for spec in decl.settings],
        "offered": offered,
    }


def _groups(
    parameters: Sequence[Mapping[str, Any]],
    decls: Sequence[RoleDecl],
    language: str,
) -> list[dict[str, Any]]:
    """The groups of the form in declared order (parameters first); a group starts open
    unless the author's specs flag it `"folded": true`."""
    found: dict[str, Any] = {}
    folded: dict[str, bool] = {}
    for spec in (*parameters, *(s for decl in decls for s in decl.settings)):
        name = _group_name(spec.get("group"))
        if name and name not in found:
            found[name] = in_language(spec.get("group"), language) or name
        if name and spec.get("folded") is True:
            folded[name] = True
    return [
        {"name": name, "label": label, "folded": folded.get(name, False)}
        for name, label in found.items()
    ]


def _experiment_map(
    offer: Offer,
    language: str,
    declared: Mapping | None = None,
    bench: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    plots: list[dict[str, Any]] = []
    names: dict[str, None] = {}
    for plot in offer.plots:
        spec = plot_spec(plot)
        if spec is None:
            continue
        ids = title_ids(spec)
        if isinstance(spec, MapSpec):
            ys, by, z, log_x, log_y = [spec.y], None, spec.z, False, False
        else:
            ys, by, z, log_x, log_y = spec.ys, spec.by, None, spec.log_x, spec.log_y
        plots.append(
            {
                "kind": "map" if isinstance(spec, MapSpec) else "lines",
                "x": spec.x,
                "y": ys[0],  # the first y: what the idle placeholder reads
                "ys": list(ys),
                "by": by,
                "z": z,
                "logX": log_x,
                "logY": log_y,
                "titleIds": ids,
                "titleLabels": {
                    "x": column_label(offer.column_labels, ids["x"], language),
                    "ys": [
                        column_label(offer.column_labels, n, language)
                        for n in ids["ys"]
                    ],
                },
            }
        )
        names.update(
            dict.fromkeys([spec.x, *ys, *([by] if by else []), *([z] if z else [])])
        )
    decls = _decls(offer, declared)
    return {
        "ref": offer.ref,
        "name": in_language(offer.name, language),
        "plugin": offer.plugin,
        "parameters": [_parameter(spec, language) for spec in offer.parameters],
        "roles": [_role_map(decl, bench, language) for decl in decls],
        "confirms": bool(declared and declared.get("confirm")),
        "groups": _groups(offer.parameters, decls, language),
        "plots": plots,
        # the plots' columns by id, named in the language (the plugin gives no label)
        "columns": {
            name: column_label(offer.column_labels, name, language) for name in names
        },
    }


def _defaults(offer: Offer) -> dict[str, object]:
    return {str(s["name"]): _typed(s, s.get("default")) for s in offer.parameters}


def _read_start(
    data_folder: Any, folder: Path | None, name: str
) -> tuple[Mapping | None, str]:
    """What a new form starts from: the last values of the experiment in the project, and the
    sample of the project's newest run."""
    if folder is None:
        return None, ""
    values = last_values(folder, name)
    runs = data_folder.runs(folder, below=False)
    sample = ""
    if runs:
        sample = max(runs, key=lambda run: (run.started, run.folder.name)).sample
    return values, sample


def _detail_text(detail: object) -> str:
    if isinstance(detail, Mapping):
        return "\n".join(str(value) for value in detail.values() if value)
    return "" if detail is None else str(detail)


# What a failure's detail carries, in the order the page shows it; the traceback only goes
# into the copied text.
_FACT_ORDER = ("type", "message", "file", "line", "exit_code")
# the bench role's fields the core's check reads (channel, limits, output, walk); the rest
# (readings and their time, countdowns, the typed value to set) moves with every reading
_CHECKED_ROLE_KEYS = (
    "name",
    "role",
    "index",
    "kind",
    "kindLabel",
    "holdOnly",
    "endings",
    "held",
    "channel",
    "choices",
    "missingCode",
    "missingInstrument",
    "limits",
    "limitsState",
    "accepted",
    "output",
    "zero",
    "away",
    "walking",
)


def _detail_facts(detail: object) -> list[dict[str, str]]:
    """The failure's detail as `{code, value}` lines, one per fact, in order."""
    if not isinstance(detail, Mapping):
        return []
    codes = [c for c in _FACT_ORDER if c in detail]
    codes += [c for c in detail if c not in _FACT_ORDER and c != "traceback"]
    return [
        {"code": str(code), "value": str(detail[code])}
        for code in codes
        if detail[code] not in (None, "")
    ]


@dataclass
class _Form:
    """What is typed for one experiment."""

    values: dict[str, object]
    name: str = ""
    sample: str = ""
    notes: str = ""
    touched: bool = (
        False  # a person changed something: the last values no longer replace it
    )
    read: bool = False  # the last values were asked for
    # the picks of the instrument roles (None: not made yet), whether a person made one, the
    # channels a request put back named that the bench no longer has, and what the last check said
    # of the layout and of the plugin
    picks: dict[str, list[_Pick]] | None = None
    picked: bool = False
    dropped: dict[str, list[str]] = field(default_factory=dict)
    columns: list[dict[str, str]] = field(default_factory=list)
    error: dict[str, Any] | None = None
    # file parameters (F7): what the disk said when each was read (mtime_ns, size), the ones it
    # has changed since, and why the last pick of one was refused (`{code, detail}`)
    disk: dict[str, tuple[int, int]] = field(default_factory=dict)
    changed: set[str] = field(default_factory=set)
    file_problems: dict[str, dict[str, Any]] = field(default_factory=dict)

    def forget_files(self) -> None:
        self.disk.clear()
        self.changed.clear()
        self.file_problems.clear()


@dataclass
class _Pick:
    """One channel picked for a role: its settings as typed, and its ending."""

    channel: str
    settings: dict[str, object]
    at_end: str | None  # None: the core chooses, until the person picks an ending

    def shown(self, default: str = "zero") -> dict[str, Any]:
        """`default` is the ending the core would use for it (`endingDefault`)."""
        return {
            "channel": self.channel,
            "settings": dict(self.settings),
            "atEnd": self.at_end,
            "endingDefault": default,
        }


def _ending_default(decl: RoleDecl | None, offered: Mapping[str, Any] | None) -> str:
    """The ending the core uses for a pick that names none: the role's first declared one, else
    the kind's (the first the channel allows), else "zero"."""
    endings = offered["endings"] if offered is not None else ()
    if endings:
        return str(endings[0])
    return str(decl.at_end[0]) if decl is not None and decl.at_end else "zero"


def _defaults_of(specs: Sequence[Mapping[str, Any]]) -> dict[str, object]:
    return {str(s["name"]): _typed(s, s.get("default")) for s in specs}


def _hidden_in(
    specs: Sequence[Mapping[str, Any]], values: Mapping[str, object]
) -> tuple[dict[str, object], dict[str, tuple], list[str]]:
    """`(converted, problems, hidden names)` of `values` against `specs` by the core's own rule: a
    field its `when` hides is neither converted nor checked."""
    converted, problems = check_parameters(
        SimpleNamespace(declared={"parameters": list(specs)}), dict(values)
    )
    hidden = [
        str(s["name"])
        for s in specs
        if s["name"] not in converted and s["name"] not in problems
    ]
    return converted, problems, hidden


def _field(decl: RoleDecl, index: int) -> str:
    """What the SDK calls a pick: `sources[1]`, or `gate` for a role of one."""
    return f"{decl.name}[{index}]" if decl.shape == "list" else decl.name


def _native(decl: RoleDecl, pick: _Pick) -> Pick:
    """The core's pick: settings its `when` hides left out, numbers as numbers; a text that is no
    number goes on as typed, for the core to say so on its field."""
    converted, problems, _ = _hidden_in(decl.settings, pick.settings)
    settings = dict(converted)
    for name in problems:
        if name in pick.settings:
            settings[name] = pick.settings[name]
    return Pick(pick.channel, settings, pick.at_end or None)


def _flaws(problems: Mapping[str, tuple], request: object) -> FormResult:
    """A `FormResult` of the `check`'s parameter problems (a control without `form`)."""
    return FormResult(
        tuple(
            {"field": name, "message": code, "code": code, "detail": detail}
            for name, (code, detail) in problems.items()
        ),
        request=request,
    )


FILE_CODES = ("bad-suffix", "too-big", "unreadable", "not-local")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+://")  # a scheme, not a drive letter
WATCH_EVERY = 2000  # ms between looks at the files a form holds (see `_watch_files`)


class _FileRefused(Exception):
    """A picked file the form will not take: `code` is one of `FILE_CODES`."""

    def __init__(self, code: str, detail: list[Any]) -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


def _is_file(value: object) -> bool:
    """A file parameter's value as the core takes it: has the bytes."""
    return isinstance(value, Mapping) and isinstance(
        value.get("data"), (bytes, bytearray)
    )


def _file_entry(value: Mapping[str, Any], changed: bool) -> dict[str, Any]:
    """What the form shows of a read file: never its bytes."""
    data = bytes(value["data"])
    return {
        "name": str(value.get("name") or ""),
        "path": str(value.get("path") or ""),
        "size": len(data),
        "sha256": str(value.get("sha256") or hashlib.sha256(data).hexdigest()),
        "changed": changed,
    }


def _local_path(text: str) -> str:
    """A path or a `file:` URL (what a dialog gives) as a local path; "" for a URL that names no
    local file."""
    if text.startswith("file:"):
        local = QUrl(text).toLocalFile()  # Qt gives "C:/x" on Windows
        return str(Path(local)) if local else ""
    return "" if _URL.match(text) else text


def _read_file(path: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    """Read `path` for the file parameter `spec`, off the window's thread: `{"value": {name, data,
    sha256, path}, "disk": (mtime_ns, size)}`, or `_FileRefused` (bad-suffix: [suffixes],
    too-big: [kB], unreadable: [why])."""
    name = Path(path).name
    suffixes = [str(s) for s in spec.get("suffixes") or ()]
    if suffixes and not name.lower().endswith(tuple(s.lower() for s in suffixes)):
        raise _FileRefused("bad-suffix", suffixes)
    limit = min(int(spec.get("max_kb") or _FILE_KB), _FILE_CEILING_KB)
    try:
        with open(path, "rb") as handle:
            found = os.fstat(handle.fileno())
            if found.st_size > limit * 1024:
                raise _FileRefused("too-big", [limit])
            data = handle.read(limit * 1024 + 1)
    except OSError as error:
        raise _FileRefused("unreadable", [error.strerror or str(error)]) from error
    if len(data) > limit * 1024:
        raise _FileRefused("too-big", [limit])
    value = {
        "name": name,
        "data": data,
        "sha256": hashlib.sha256(data).hexdigest(),
        "path": str(path),
    }
    return {"value": value, "disk": (found.st_mtime_ns, found.st_size)}


def _changed_on_disk(
    entries: Sequence[tuple[str, str, tuple[int, int]]],
) -> list[tuple[str, tuple[int, int]]]:
    """The `(name, disk)` of the files whose time or size is no longer what was read, or that
    are gone (off the window's thread)."""
    found = []
    for name, path, disk in entries:
        try:
            now = os.stat(path)
            same = (now.st_mtime_ns, now.st_size) == disk
        except OSError:
            same = False
        if not same:
            found.append((name, disk))
    return found


class _Ends:
    """What a control's ending listener hands over: the (run id, state) of each run that ended.
    Plain data behind a lock; the listener runs on a core thread, the window takes it later."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: list[tuple[str, str]] = []

    def add(self, result: Any) -> None:
        run = getattr(result, "run", "")
        if not run:  # nothing began (a result with no run id cannot be told apart)
            return
        state = getattr(result.state, "value", result.state)
        with self._lock:
            self._items.append((str(run), str(state)))

    def take(self) -> list[tuple[str, str]]:
        with self._lock:
            items, self._items = self._items, []
        return items


@dataclass
class _Shown:
    """The run on show, as the last view told it."""

    started: float | None = None
    run: str = ""
    busy: bool = False
    base: float = (
        0.0  # the view's elapsed and remaining, and when (our clock) it was read
    )
    remaining: float | None = None
    at: float = 0.0
    ended: bool = False
    extra: list[Path] = field(default_factory=list)  # exports asked for after the run


class LogModel(QAbstractListModel):
    """The run's log lines: roles `time`, `level`, `source`, `text`. Appended in batches; at
    `LOG_CAP` the oldest go and the first line says so."""

    TIME, LEVEL, SOURCE, TEXT = (Qt.ItemDataRole.UserRole + n for n in range(1, 5))

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, str]] = []
        self._dropped = False

    def roleNames(self) -> dict:  # noqa: N802
        return {
            self.TIME: b"time",
            self.LEVEL: b"level",
            self.SOURCE: b"source",
            self.TEXT: b"text",
        }

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()
    ) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        names = {
            self.TIME: "time",
            self.LEVEL: "level",
            self.SOURCE: "source",
            self.TEXT: "text",
        }
        key = names.get(role)  # type: ignore[call-overload]
        return self._rows[index.row()][key] if key else None

    def clear(self) -> None:
        if self._rows:
            self.beginResetModel()
            self._rows, self._dropped = [], False
            self.endResetModel()

    def append(self, lines: list[dict[str, str]]) -> None:
        if not lines:
            return
        if len(lines) > LOG_CAP:  # one batch over the cap: only its end stays
            lines = lines[-LOG_CAP:]
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(lines) - 1)
        self._rows.extend(lines)
        self.endInsertRows()
        excess = len(self._rows) - LOG_CAP - (1 if self._dropped else 0)
        if excess > 0:
            first = 1 if self._dropped else 0
            self.beginRemoveRows(QModelIndex(), first, first + excess - 1)
            del self._rows[first : first + excess]
            self.endRemoveRows()
            if not self._dropped:
                self._dropped = True
                self.beginInsertRows(QModelIndex(), 0, 0)
                self._rows.insert(
                    0,
                    {
                        "time": "",
                        "level": "info",
                        "source": "nanoapp",
                        "text": OLDER_LINES,
                    },
                )
                self.endInsertRows()


def _picks_asked(roles: Mapping[str, Any]) -> dict[str, tuple[Pick, ...]]:
    """A record's roles as the form's picks shape (role -> [{channel, settings, atEnd}])
    come, as the request's picks `_put_back` takes."""
    found: dict[str, tuple[Pick, ...]] = {}
    for role, items in roles.items():
        found[str(role)] = tuple(
            Pick(
                str(item["channel"]),
                dict(item.get("settings") or {}),
                item.get("atEnd") or None,
            )
            for item in items or ()
            if isinstance(item, Mapping) and "channel" in item
        )
    return found


def _safely(action: str) -> Callable:
    """Wrap a slot so nothing leaves it: a failure is `refused(action, code, detail)`."""

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Run, *args: Any) -> Any:
            try:
                return slot(self, *args)
            except PermissionError as error:
                self.refused.emit(action, "not-writable", reason(error))
            except OSError as error:
                self.refused.emit(action, "os-error", reason(error))
            except Exception as error:
                log.exception("Run.%s failed", action)
                self.refused.emit(action, "internal", _one_line(error))
            return None

        return run

    return wrap


def _check_form(control: Any, request: Request) -> tuple[FormResult, tuple, str]:
    """The control's check (the blockers) and its form (the problems, the layout, the plugin's
    own answer), and the folder's name: files are read and the plugin asked here, off the
    window's thread."""
    _converted, problems, blockers = control.check(request)
    form = getattr(control, "form", None)
    result = form(request) if form is not None else _flaws(problems, request)
    return result, blockers, control.folder_name(request)


class Run(Bridge):
    """The form of the opened experiment and the run that goes or went last.

    Form: `experiment`, `values`, `problems` (name -> {code, detail}), `name`, `sample`, `notes`,
    `folderName`, `canStart`, `blocker` ({code, detail}: a wrong field is code "field", detail [name],
    before a bench blocker), `locked`. Run: `state`, `busy`, `runTitle`, `runName`, `points`,
    `doneCount`, `total`, `progress`, `elapsed`, `remaining`, `started`, `folder`, `result`,
    `awakeProblem`, `noLimits`, `simulated`, `usedRoles`, `plots`, `plot`, `log`.
    `refused(action, code, detail)`: `locked`, `not-found`, `no-experiment`, `no-bench`, `field`,
    `no-run`, `not-saved`, `invalid`, `refused` (the runner's), a blocker's code (detail: JSON list)
    and the usual `not-writable`, `os-error`, `internal`; `done(action, detail)`; `ended(state)`.
    """

    experimentChanged = Signal()
    valuesChanged = Signal()
    problemsChanged = Signal()
    picksChanged = Signal()
    hiddenChanged = Signal()
    pluginErrorChanged = Signal()
    columnsChanged = Signal()
    nameChanged = Signal()
    sampleChanged = Signal()
    notesChanged = Signal()
    folderNameChanged = Signal()
    canStartChanged = Signal()
    blockerChanged = Signal()
    unavailableChanged = Signal()
    lockedChanged = Signal()
    stateChanged = Signal()
    busyChanged = Signal()
    runTitleChanged = Signal()
    runNameChanged = Signal()
    pointsChanged = Signal()
    progressChanged = Signal()
    elapsedChanged = Signal()
    remainingChanged = Signal()
    startedChanged = Signal()
    folderChanged = Signal()
    resultChanged = Signal()
    awakeProblemChanged = Signal()
    noLimitsChanged = Signal()
    simulatedChanged = Signal()
    usedRolesChanged = Signal()
    plotsChanged = Signal()
    plotChanged = Signal()
    refused = Signal(
        str, str, "QVariant"
    )  # action, code, detail (text, or a list for a blocker)
    done = Signal(str, str)  # action, detail
    ended = Signal(str)  # state
    leavingChanged = Signal()
    leaveFactsChanged = Signal()
    leaveCanForceChanged = Signal()
    leaveReasonChanged = Signal()
    confirmingChanged = Signal()
    confirmationChanged = Signal()
    confirmReadyChanged = Signal()
    filesChanged = Signal()

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        bench: Bench,
        experiments: Experiments,
        runs: Runs,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._bench: Any = bench
        self._hub = bench.hub
        self._experiments = experiments
        self._runs = runs
        self.queue_on: Callable[[], bool] = (
            _never  # the Queue bridge says when it feeds
        )
        self.clock: Callable[[], float] = time.monotonic  # the elapsed time's own clock
        self._forms: dict[str, _Form] = {}
        self._offer: Offer | None = None
        self._wanted: tuple[str, Mapping, str, Mapping | None] | None = None
        self._d: dict[str, Any] = {
            "experiment": {},
            "values": {},
            "problems": {},
            "picks": {},
            "hidden": [],
            "pluginError": None,
            "columns": [],
            "name": "",
            "sample": "",
            "notes": "",
            "folderName": "",
            "canStart": False,
            "blocker": {},
            "unavailable": "",
            "locked": False,
            "state": "idle",
            "busy": False,
            "runTitle": "",
            "runName": "",
            "points": 0,
            "doneCount": 0,
            "total": 0,
            "progress": -1.0,
            "elapsed": -1.0,
            "remaining": -1.0,
            "started": 0.0,
            "folder": "",
            "result": {},
            "awakeProblem": "",
            "noLimits": [],
            "simulated": False,
            "usedRoles": [],
            "plots": [],
            "plot": 0,
            "leaving": "",
            "leaveFacts": {},
            "leaveCanForce": False,
            "leaveReason": "",
            "confirming": False,
            "confirmation": [],
            "confirmReady": False,
            "files": {},
        }
        self._form_ok = (
            False  # the form's last check said yes (`canStart` adds the rest)
        )
        self._kept: tuple[Callable[[], None], bool] | None = None  # the way out asked
        self._leave_since = 0.0
        self._abandoning = False
        self._shown = _Shown()
        self._told: set[str] = set()  # runs whose ending `ended` said
        self._ends = _Ends()
        self._unlisten: Callable[[], None] | None = None
        self._starting = False
        # Before this run (F9): the form that was asked about, the lines the core gave (as
        # given: they go into the record), whether they came, and which ask is the current one
        self._confirmed: Request | None = None
        self._confirm_lines: tuple = ()
        self._confirm_ready = False
        self._confirm_seq = 0
        # the reads that read a loaded file again
        self._file_again: set[tuple[str, str, int]] = set()
        self._file_seq: dict[tuple[str, str], int] = {}  # newest read of a file field
        self._watching = False  # a look at the files is out
        self._checking = False  # a check job is out
        self._epoch = 0  # grows when a run's end makes the checks in flight stale
        self._sent_epoch = 0  # the epoch the check job out was sent in
        self._last_bench_key: object = (
            None  # what the last bench change left that matters
        )
        self._check_again = False  # the form changed while it was
        self._since_run = (
            False  # the form is as the last run left it: notes go to its record
        )
        self._plot_built: list[BuiltPlot] = []
        self._plot_layout: tuple[str, Mapping[str, Any]] | None = None  # (ref, layout)
        self._run_layout: tuple[str, Mapping[str, Any]] | None = (
            None  # the run's own, kept apart from the form's
        )
        self._grew_pending = False  # a curve came while the last plots signal was young
        self._plot_ref = ""  # the experiment the plots belong to
        self._plot_points = 0  # points the plots took: the layout cannot change after
        self._pending_lines: list[dict[str, str]] = []
        self._jobs: set[Job] = set()
        self._token = 0
        self._shut = False
        self._log = LogModel(self)
        self._feed = Feed(self._on_job, self)
        self._hub.pipe.add(self._feed)
        queued = Qt.ConnectionType.QueuedConnection
        self._feed.changed.connect(self._on_changed, queued)
        self._feed.points.connect(self._on_points, queued)
        self._feed.lines.connect(self._on_lines, queued)
        self._feed.layout.connect(self._on_layout, queued)
        self._feed.queue.connect(self._leave_refresh, queued)
        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(0)
        self._check_timer.timeout.connect(self._recheck)
        self._slow_timer = QTimer(self)
        self._slow_timer.setSingleShot(True)
        self._slow_timer.setInterval(300)
        self._slow_timer.timeout.connect(self._recheck)
        self._grew_timer = QTimer(self)
        self._grew_timer.setSingleShot(True)
        self._grew_timer.setInterval(GREW_MS)
        self._grew_timer.timeout.connect(self._grew_due)
        self._lines_timer = QTimer(self)
        self._lines_timer.setSingleShot(True)
        self._lines_timer.setInterval(0)
        self._lines_timer.timeout.connect(self._flush_lines)
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._tick)
        self._leave_timer = QTimer(self)
        self._leave_timer.setInterval(1000)
        self._leave_timer.timeout.connect(self._leave_tick)
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(WATCH_EVERY)
        self._watch_timer.timeout.connect(self._watch_files)
        self._watch_timer.start()
        shell.gate = (
            self.gate
        )  # every way out of a project asks here first, then the bench
        experiments.on_open = self._open
        experiments.on_listed = self._resolve_wanted
        experiments.offersChanged.connect(self._offers_changed)
        experiments.loadingChanged.connect(self._loading_moved)
        runs.valuesWantedWithRoles.connect(self.useValuesWithRoles)
        self._hub.subscribe(self._control_moved)
        self._hub.on_changing = self._leave_refresh
        closing = getattr(bench, "closingChanged", None)
        if closing is not None:  # the bench zeroing or closing: nothing may start
            closing.connect(self._sync_can_start)
        shell.projectChanged.connect(self._project_moved)
        shell.userChanged.connect(self._project_moved)
        for signal in (
            bench.rolesChanged,
            bench.instrumentsChanged,
            bench.zeroingChanged,
            bench.notSafeChanged,
            bench.readyChanged,
        ):
            signal.connect(self._bench_moved)

    # Properties.

    experiment = Property(
        "QVariantMap", lambda s: s._d["experiment"], notify=experimentChanged
    )
    values = Property("QVariantMap", lambda s: s._d["values"], notify=valuesChanged)
    problems = Property(
        "QVariantMap", lambda s: s._d["problems"], notify=problemsChanged
    )
    picks = Property("QVariantMap", lambda s: s._d["picks"], notify=picksChanged)
    hidden = Property("QVariantList", lambda s: s._d["hidden"], notify=hiddenChanged)
    pluginError = Property(
        "QVariant", lambda s: s._d["pluginError"], notify=pluginErrorChanged
    )
    columns = Property("QVariantList", lambda s: s._d["columns"], notify=columnsChanged)
    name = Property(str, lambda s: s._d["name"], notify=nameChanged)
    sample = Property(str, lambda s: s._d["sample"], notify=sampleChanged)
    notes = Property(str, lambda s: s._d["notes"], notify=notesChanged)
    folderName = Property(str, lambda s: s._d["folderName"], notify=folderNameChanged)
    canStart = Property(bool, lambda s: s._d["canStart"], notify=canStartChanged)
    unavailable = Property(
        str, lambda s: s._d["unavailable"], notify=unavailableChanged
    )
    blocker = Property("QVariantMap", lambda s: s._d["blocker"], notify=blockerChanged)
    locked = Property(bool, lambda s: s._d["locked"], notify=lockedChanged)
    state = Property(str, lambda s: s._d["state"], notify=stateChanged)
    busy = Property(bool, lambda s: s._d["busy"], notify=busyChanged)
    runTitle = Property(str, lambda s: s._d["runTitle"], notify=runTitleChanged)
    runName = Property(str, lambda s: s._d["runName"], notify=runNameChanged)
    points = Property(int, lambda s: s._d["points"], notify=pointsChanged)
    doneCount = Property(int, lambda s: s._d["doneCount"], notify=progressChanged)
    total = Property(int, lambda s: s._d["total"], notify=progressChanged)
    progress = Property(float, lambda s: s._d["progress"], notify=progressChanged)
    elapsed = Property(float, lambda s: s._d["elapsed"], notify=elapsedChanged)
    remaining = Property(float, lambda s: s._d["remaining"], notify=remainingChanged)
    started = Property(float, lambda s: s._d["started"], notify=startedChanged)
    folder = Property(str, lambda s: s._d["folder"], notify=folderChanged)
    result = Property("QVariantMap", lambda s: s._d["result"], notify=resultChanged)
    awakeProblem = Property(
        str, lambda s: s._d["awakeProblem"], notify=awakeProblemChanged
    )
    noLimits = Property(
        "QVariantList", lambda s: s._d["noLimits"], notify=noLimitsChanged
    )
    simulated = Property(bool, lambda s: s._d["simulated"], notify=simulatedChanged)
    usedRoles = Property(
        "QVariantList", lambda s: s._d["usedRoles"], notify=usedRolesChanged
    )
    plots = Property("QVariantList", lambda s: s._plots(), notify=plotsChanged)
    plot = Property(int, lambda s: s._d["plot"], notify=plotChanged)
    leaving = Property(str, lambda s: s._d["leaving"], notify=leavingChanged)
    leaveFacts = Property(
        "QVariantMap", lambda s: s._d["leaveFacts"], notify=leaveFactsChanged
    )
    leaveCanForce = Property(
        bool, lambda s: s._d["leaveCanForce"], notify=leaveCanForceChanged
    )
    leaveReason = Property(
        str, lambda s: s._d["leaveReason"], notify=leaveReasonChanged
    )
    confirming = Property(bool, lambda s: s._d["confirming"], notify=confirmingChanged)
    confirmation = Property(
        "QVariantList", lambda s: s._d["confirmation"], notify=confirmationChanged
    )
    confirmReady = Property(
        bool, lambda s: s._d["confirmReady"], notify=confirmReadyChanged
    )
    files = Property("QVariantMap", lambda s: s._d["files"], notify=filesChanged)
    log = Property(QObject, lambda s: s._log, constant=True)

    def _plots(self) -> list[dict[str, Any]]:
        return self._d["plots"]

    def _set(self, **changes: Any) -> None:
        """Change what differs, then tell it (a name's `<name>Changed`; progress ones
        share one): every value is in place before the first signal, so a slot
        reading several properties never sees a half-changed view."""
        form = self._form
        if form is not None and "values" in changes:  # a file shows as what was read
            changes["values"] = {
                key: _file_entry(value, key in form.changed)
                if _is_file(value)
                else value
                for key, value in changes["values"].items()
            }
        if form is not None and form.file_problems and "problems" in changes:
            changes["problems"] = {**changes["problems"], **form.file_problems}
        told: dict[str, None] = {}
        for key, value in changes.items():
            if self._d[key] == value and type(self._d[key]) is type(value):
                continue
            self._d[key] = value
            told[
                "progressChanged"
                if key in ("doneCount", "total", "progress")
                else f"{key}Changed"
            ] = None
        for signal in told:
            getattr(self, signal).emit()
        if "canStart" not in changes:
            self._sync_can_start()

    def _sync_can_start(self) -> None:
        """`canStart` from what the window sees: the form's check says yes, and nothing goes
        (`busy`, `locked`, a start under way), the queue is off, no way out is under way and the
        control is there. Computed from the views, so a start the queue made clears it too."""
        d = self._d
        can = (
            self._form_ok
            and not (d["busy"] or d["locked"] or d["confirming"] or self._starting)
            and not (d["leaving"] or d["unavailable"] or self.is_leaving())
            and not self.queue_on()
        )
        self._set(canStart=can)

    def queue_moved(self) -> None:
        """The queue bridge says it went on or off: `canStart` follows."""
        if not self._shut:
            self._sync_can_start()

    # The form.

    @property
    def _form(self) -> _Form | None:
        offer = self._offer
        return self._forms.get(offer.ref) if offer is not None else None

    def _open(self, offer: Offer) -> None:
        """Show the form of `offer`: the one kept for it, or a new one (declared defaults first,
        then the last values of the project, read in a job)."""
        self._offer = offer
        form = self._forms.get(offer.ref)
        if form is None:
            form = _Form(_defaults(offer))
            self._forms[offer.ref] = form
            self._read_last(offer, form)
        self._show_form()

    def _read_last(self, offer: Offer, form: _Form) -> None:
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        data_folder = self._context.data_folder
        name = offer.name
        form.read = True
        self._jobs.add(
            launch(
                self._feed,
                "last",
                (offer.ref, self._token),
                lambda: _read_start(data_folder, folder, name),
            )
        )

    def _show_form(self) -> None:
        offer, form = self._offer, self._form
        self._drop_confirm()  # a dialog asked about another form
        if offer is None or form is None:
            self._set(
                experiment={},
                files={},
                values={},
                name="",
                sample="",
                notes="",
                picks={},
                hidden=[],
                pluginError=None,
                columns=[],
            )
            return
        self._fit_picks(form)
        self._set(
            experiment=self._map(offer),
            values=dict(form.values),
            files=self._files_of(form),
            name=form.name,
            sample=form.sample,
            notes=form.notes,
            usedRoles=self._used_roles(),
            picks=self._picks_map(form),
            hidden=self._hidden(offer, form),
            pluginError=form.error,
            columns=form.columns,
        )
        self._schedule()

    # The roles and their picks.

    def _bench_roles(self) -> list[Mapping[str, Any]]:
        """The Bench bridge's `roles` entries (one per role, `role[i]` per place of a list)."""
        return list(getattr(self._bench, "roles", ()))

    def _declared(self, offer: Offer | None) -> Mapping | None:
        return self._experiments.declared(offer.ref) if offer is not None else None

    def _role_decls(self) -> tuple[RoleDecl, ...]:
        offer = self._offer
        return _decls(offer, self._declared(offer)) if offer is not None else ()

    def _map(self, offer: Offer) -> dict[str, Any]:
        return _experiment_map(
            offer, self._context.language, self._declared(offer), self._bench_roles()
        )

    def _offered(self, decl: RoleDecl) -> list[dict[str, Any]]:
        return _offered(decl, self._bench_roles())

    def _new_pick(self, decl: RoleDecl, channel: dict[str, Any]) -> _Pick:
        return _Pick(channel["channel"], _defaults_of(decl.settings), None)

    def _initial(self, decl: RoleDecl) -> list[_Pick]:
        """The picks a form starts with: the bench's channel of a role of one (or an optional
        one), every bench channel of a list up to its largest."""
        offered = self._offered(decl)
        if decl.shape == "list":
            offered = offered[: decl.max] if decl.max is not None else offered
        else:
            offered = offered[:1]
        return [self._new_pick(decl, channel) for channel in offered]

    def _fit_picks(self, form: _Form) -> None:
        """Make the form's picks fit the bench: made anew while nobody chose, else a pick whose
        channel the bench no longer has stays (the check says `not-on-bench`) and a role never seen
        starts."""
        decls = self._role_decls()
        old = form.picks
        if old is None or not form.picked:
            form.picks = {decl.name: self._initial(decl) for decl in decls}
            return
        fitted: dict[str, list[_Pick]] = {}
        for decl in decls:
            offered = {o["channel"]: o for o in self._offered(decl)}
            if decl.name not in old:
                fitted[decl.name] = self._initial(decl)
                continue
            fitted[decl.name] = list(old[decl.name])
            for pick in fitted[decl.name]:
                found = offered.get(pick.channel)
                if (
                    found is not None
                    and pick.at_end is not None
                    and pick.at_end not in found["endings"]
                ):
                    # the channel does not allow it: the core chooses
                    pick.at_end = None
        form.picks = fitted

    def _off_bench(self, form: _Form) -> dict[str, list[str]]:
        """The channels picked that the bench does not offer now, by role."""
        found: dict[str, list[str]] = {}
        for decl in self._role_decls():
            offered = {o["channel"] for o in self._offered(decl)}
            gone = [
                p.channel
                for p in (form.picks or {}).get(decl.name, ())
                if p.channel not in offered
            ]
            if gone:
                found[decl.name] = gone
        return found

    def _picks_map(self, form: _Form) -> dict[str, list[dict[str, Any]]]:
        decls = {decl.name: decl for decl in self._role_decls()}
        found: dict[str, list[dict[str, Any]]] = {}
        for name, picks in (form.picks or {}).items():
            decl = decls.get(name)
            offered = {o["channel"]: o for o in self._offered(decl)} if decl else {}
            found[name] = [
                pick.shown(_ending_default(decl, offered.get(pick.channel)))
                for pick in picks
            ]
        return found

    def _hidden(self, offer: Offer, form: _Form) -> list[str]:
        """The fields `when` hides now: parameters, and settings of picks (`sources[1].start`)."""
        _, _, hidden = _hidden_in(offer.parameters, form.values)
        for decl in self._role_decls():
            for index, pick in enumerate((form.picks or {}).get(decl.name, ())):
                _, _, names = _hidden_in(decl.settings, pick.settings)
                hidden += [f"{_field(decl, index)}.{name}" for name in names]
        return hidden

    def _roles_of(self, form: _Form) -> dict[str, Any] | None:
        """The request's picks: a role of one or an optional one gives its pick (an optional one the
        person left out, None); a list its picks in run order, as many as chosen. None when no role
        asks for an instrument."""
        decls = self._role_decls()
        roles: dict[str, Any] = {}
        for decl in decls:
            offered = {o["channel"] for o in self._offered(decl)}
            # a pick off the bench stays in the form, unsent: Start is blocked
            picks = [
                _native(decl, p)
                for p in (form.picks or {}).get(decl.name, ())
                if p.channel in offered
            ]
            if decl.shape == "list":
                roles[decl.name] = tuple(picks)
            elif picks:
                roles[decl.name] = picks[0]
            elif decl.shape == "optional" and self._offered(decl):
                roles[decl.name] = None
        return roles or None

    def _picks_changed(self, form: _Form, role: str | None = None) -> None:
        form.picked = True
        if role is not None:
            form.dropped.pop(role, None)
        self._touch()
        offer = self._offer
        self._set(
            picks=self._picks_map(form),
            hidden=self._hidden(offer, form) if offer is not None else [],
        )
        self._schedule()

    def _on_role(self, action: str, role: str) -> tuple[_Form, RoleDecl] | None:
        """The form and the declaration of `role` for a slot, or None after telling why not."""
        form = self._form
        if form is None or self._offer is None:
            self.refused.emit(action, "no-experiment", role)
            return None
        decl = next((d for d in self._role_decls() if d.name == role), None)
        if decl is None:
            self.refused.emit(action, "not-found", role)
            return None
        if self._locked(action):
            return None
        if form.picks is None:
            self._fit_picks(form)
        return form, decl

    @Slot(str, str)
    @_safely("addPick")
    def addPick(self, role: str, channel: str) -> None:
        """Pick one more bench channel for `role`: at the end of a list, or the only place of an
        optional role left empty. The check says when it is too many, or one channel twice."""
        found = self._on_role("addPick", role)
        if found is None:
            return
        form, decl = found
        offered = {o["channel"]: o for o in self._offered(decl)}
        if channel not in offered:
            self.refused.emit("addPick", "not-on-bench", channel)
            return
        picks = form.picks[role]  # type: ignore[index]
        if decl.shape != "list" and picks:
            self.refused.emit("addPick", "full", role)
            return
        picks.append(self._new_pick(decl, offered[channel]))
        self._picks_changed(form, role)

    @Slot(str, int)
    @_safely("removePick")
    def removePick(self, role: str, index: int) -> None:
        found = self._on_role("removePick", role)
        if found is None:
            return
        form, _ = found
        picks = form.picks[role]  # type: ignore[index]
        if not 0 <= index < len(picks):
            self.refused.emit("removePick", "not-found", role)
            return
        del picks[index]
        self._picks_changed(form, role)

    @Slot(str, int, int)
    @_safely("movePick")
    def movePick(self, role: str, source: int, target: int) -> None:
        """Move a pick of `role` from place `source` to place `target` (the run order)."""
        found = self._on_role("movePick", role)
        if found is None:
            return
        form, _ = found
        picks = form.picks[role]  # type: ignore[index]
        if not (0 <= source < len(picks) and 0 <= target < len(picks)):
            self.refused.emit("movePick", "not-found", role)
            return
        picks.insert(target, picks.pop(source))
        self._picks_changed(form, role)

    @Slot(str, int, str)
    @_safely("setPickChannel")
    def setPickChannel(self, role: str, index: int, channel: str) -> None:
        """Pick another channel at place `index`; for an optional role "" leaves it out (None).
        A place just past the end adds the pick of a role that has none."""
        found = self._on_role("setPickChannel", role)
        if found is None:
            return
        form, decl = found
        picks = form.picks[role]  # type: ignore[index]
        if not 0 <= index <= len(picks):
            self.refused.emit("setPickChannel", "not-found", role)
            return
        if index == len(picks) and decl.shape != "list" and picks:
            self.refused.emit("setPickChannel", "full", role)
            return
        if not channel:
            if decl.shape != "optional" or index >= len(picks):
                self.refused.emit("setPickChannel", "not-optional", role)
                return
            del picks[index]
            self._picks_changed(form, role)
            return
        offered = {o["channel"]: o for o in self._offered(decl)}
        if channel not in offered:
            self.refused.emit("setPickChannel", "not-on-bench", channel)
            return
        if index == len(picks):
            picks.append(self._new_pick(decl, offered[channel]))
        else:
            picks[index].channel = channel
            if picks[index].at_end not in (None, *offered[channel]["endings"]):
                picks[index].at_end = None
        self._picks_changed(form, role)

    @Slot(str, int, str, "QVariant")
    @_safely("setPickSetting")
    def setPickSetting(self, role: str, index: int, name: str, value: Any) -> None:
        """Set one setting of the pick at `index` to what was typed (text, or a bool for a switch)."""
        found = self._on_role("setPickSetting", role)
        if found is None:
            return
        form, decl = found
        spec = next((s for s in decl.settings if s["name"] == name), None)
        picks = form.picks[role]  # type: ignore[index]
        if spec is None or not 0 <= index < len(picks):
            self.refused.emit("setPickSetting", "not-found", name)
            return
        picks[index].settings[name] = _typed(spec, value)
        self._picks_changed(form, role)

    @Slot(str, int, str)
    @_safely("setPickEnding")
    def setPickEnding(self, role: str, index: int, ending: str) -> None:
        """Say how the pick at `index` ends: one of its channel's endings ("zero" or "hold")."""
        found = self._on_role("setPickEnding", role)
        if found is None:
            return
        form, decl = found
        picks = form.picks[role]  # type: ignore[index]
        if not 0 <= index < len(picks):
            self.refused.emit("setPickEnding", "not-found", role)
            return
        offered = next(
            (o for o in self._offered(decl) if o["channel"] == picks[index].channel),
            None,
        )
        if offered is None or ending not in offered["endings"]:
            self.refused.emit("setPickEnding", "bad-ending", ending)
            return
        picks[index].at_end = ending
        self._picks_changed(form, role)

    def _used_roles(self) -> list[str]:
        view = self._view()
        offer = self._offer
        if view is not None and view.busy and view.experiment:
            found = self._experiments.offer(view.experiment)
            offer = found or offer
        return [name for name, _kind in offer.roles] if offer is not None else []

    def _view(self) -> Any:
        control = self._hub.control
        return control.view() if control is not None else None

    def _touch(self) -> None:
        form = self._form
        if form is not None:
            form.touched = True
        self._since_run = False

    def _locked(self, action: str) -> bool:
        if self._d["locked"]:
            self.refused.emit(action, "locked", "")
            return True
        return False

    @Slot(str, "QVariant")
    @_safely("setValue")
    def setValue(self, name: str, value: Any) -> None:
        """Set a field of the form to what was typed (text, or a bool for a switch)."""
        form, offer = self._form, self._offer
        if form is None or offer is None:
            self.refused.emit("setValue", "no-experiment", name)
            return
        spec = next((s for s in offer.parameters if s["name"] == name), None)
        if spec is None:
            self.refused.emit("setValue", "not-found", name)
            return
        if self._locked("setValue"):
            return
        if _kind(spec) == "file":
            # a file is chosen with `chooseFile`; here it is only cleared
            if value not in (None, ""):
                self.refused.emit("setValue", "invalid", name)
                return
            self._drop_file(form, name)
            self._touch()
            self._files_moved(form)
            return
        form.values[name] = _typed(spec, value)
        self._touch()
        self._set(values=dict(form.values), hidden=self._hidden(offer, form))
        self._schedule()

    @Slot(str)
    @_safely("setName")
    def setName(self, text: str) -> None:
        form = self._form
        if form is None or self._locked("setName"):
            return
        form.name = text
        self._touch()
        self._set(name=text)
        self._schedule()

    @Slot(str)
    @_safely("setSample")
    def setSample(self, text: str) -> None:
        form = self._form
        if form is None or self._locked("setSample"):
            return
        form.sample = text
        self._touch()
        self._set(sample=text)
        self._schedule()

    @Slot(str)
    @_safely("setNotes")
    def setNotes(self, text: str) -> None:
        """Set the notes: of the form, and, while a run goes or when the form is as the last run left
        it, of that run's record (through the control)."""
        form = self._form
        if form is None:
            return
        form.notes = text
        self._set(notes=text)
        control = self._hub.control
        if control is None or not (
            self._d["locked"] or (self._since_run and self._shown.ended)
        ):
            return
        try:
            control.set_notes(text)
        except ValueError as error:
            self.refused.emit("setNotes", "not-saved", _one_line(error))
        except Exception as error:
            self.refused.emit("setNotes", "refused", _one_line(error))

    @Slot()
    @_safely("defaults")
    def defaults(self) -> None:
        """Put the declared defaults in every field."""
        form, offer = self._form, self._offer
        if form is None or offer is None or self._locked("defaults"):
            return
        form.values = _defaults(offer)
        form.forget_files()
        self._stale_reads(offer.ref)
        self._touch()
        self._set(
            values=dict(form.values),
            hidden=self._hidden(offer, form),
            files={},
            problems={},
        )
        self._schedule()

    @Slot(str, "QVariantMap", str)
    @_safely("useValues")
    def useValues(self, ref: str, values: Mapping, sample: str) -> None:
        """Open the experiment `ref` with these values and sample (what a past run used)."""
        self.useValuesWithRoles(ref, values, sample, None)

    @Slot(str, "QVariantMap", str, "QVariantMap")
    @_safely("useValues")
    def useValuesWithRoles(
        self, ref: str, values: Mapping, sample: str, roles: Mapping | None
    ) -> None:
        """`useValues`, and the picks of that run too: role -> [{channel, settings, atEnd}]
        (the form's `picks` shape). A channel the bench no longer has is dropped and the form
        says `not-on-bench`. None or empty leaves the picks as they are."""
        offer = self._experiments.offer(ref)
        if offer is None:
            if self._experiments.loading or not self._experiments.offers:
                self._wanted = (
                    ref,
                    dict(values),
                    sample,
                    dict(roles) if roles else None,
                )  # the offers are not read yet
            else:
                self.refused.emit("useValues", "not-found", ref)
            return
        self._wanted = None
        self._use(offer, values, sample, roles)

    def _use(
        self,
        offer: Offer,
        values: Mapping,
        sample: str,
        roles: Mapping | None = None,
    ) -> None:
        if self._locked("useValues"):
            return
        form = self._forms.get(offer.ref) or _Form(_defaults(offer))
        form.read = True
        form.touched = True
        known = {str(s["name"]): s for s in offer.parameters}
        for name, value in values.items():
            # a past run's file comes without its bytes: keep the file the form has
            if (
                name in known
                and value is not None
                and known[name].get("type") != "file"
            ):
                form.values[name] = _typed(known[name], value)
        form.sample = sample
        self._forms[offer.ref] = form
        self._offer = offer
        if roles:  # the old run's picks, put back as a request's are
            asked = _picks_asked(roles)
            for decl in _decls(offer, self._declared(offer)):
                if (
                    decl.shape == "optional"
                ):  # the old run left it out: so does this one
                    asked.setdefault(decl.name, ())
            self._put_back(offer, form, asked)
        self._since_run = False
        self._show_form()
        self._shell.setSection("experiments")

    def relabel(self) -> None:
        """The app's language changed: the shown experiment again, its texts in it."""
        if self._plot_built:
            for built in self._plot_built:
                built.relabel(self._context.language)
            self._set(plots=self._plot_entries())
        if self._offer is not None:
            self._set(experiment=self._map(self._offer))
        if self._d["confirming"]:
            self._set(confirmation=self._confirm_text())

    def _offers_changed(self) -> None:
        offer = self._offer
        if offer is not None:
            fresh = self._experiments.offer(offer.ref)
            if fresh is not None:  # its manifest may have moved with the offer not
                self._offer = fresh
                self._refresh_roles()
        self._resolve_wanted()
        self._schedule()

    def _loading_moved(self) -> None:
        self._resolve_wanted()

    def _resolve_wanted(self) -> None:
        """The first finished load of the offers settles a `useValues` that waited for it: the
        experiment is there and the values go in, or it is not and the wish is dropped."""
        wanted = self._wanted
        if wanted is None or self._experiments.loading:
            return
        self._wanted = None
        if self._experiments.offer(wanted[0]) is None:
            self.refused.emit("useValues", "not-found", wanted[0])
            return
        self.useValuesWithRoles(*wanted)

    # The check.

    def _request(self, confirmation: Sequence[str] = ()) -> Request | None:
        """The form as a request: what `when` hides is left out; `confirmation` is the lines the
        person confirmed (the start gives them)."""
        form, offer = self._form, self._offer
        if form is None or offer is None:
            return None
        hidden = set(self._hidden(offer, form))
        values = {k: v for k, v in form.values.items() if k not in hidden}
        return Request(
            offer.ref,
            values,
            form.name,
            form.sample,
            form.notes,
            roles=self._roles_of(form),
            confirmation=tuple(confirmation),
        )

    def _schedule(self) -> None:
        if not self._shut and not self._check_timer.isActive():
            self._check_timer.start()

    def _bench_key(self) -> object:
        """What of the bench the core's check reads: a reading is not in it, so a bench that
        only measures leaves the key, and the form's check (and its folder name), alone."""
        bench = self._bench
        roles = [
            {key: role.get(key) for key in _CHECKED_ROLE_KEYS}
            for role in self._bench_roles()
        ]
        return (
            roles,
            getattr(bench, "instruments", None),
            getattr(bench, "zeroing", None),
            getattr(bench, "notSafe", None),
            getattr(bench, "ready", None),
        )

    def _refresh_roles(self) -> None:
        """The offer or the bench changed: the roles' channels and the picks again."""
        offer, form = self._offer, self._form
        if offer is None or form is None:
            return
        self._fit_picks(form)
        self._set(
            experiment=self._map(offer),
            picks=self._picks_map(form),
            hidden=self._hidden(offer, form),
        )

    def _bench_moved(self) -> None:
        key = self._bench_key()
        if key == self._last_bench_key:
            return
        self._last_bench_key = key
        if not self._shut:
            self._refresh_roles()
        if (
            not self._shut
            and self._offer is not None
            and not self._slow_timer.isActive()
        ):
            self._slow_timer.start()

    def _recheck(self) -> None:
        """Check the form, in a job (the core reads the plugins' files); changes made while one is
        out are checked in one more, so typing never waits for a file. The control's check is the rule."""
        request = self._request()
        control = self._hub.control
        if self._d["unavailable"]:
            self._form_ok = False
            self._set(problems={}, blocker=self._unavailable_blocker())
            return
        if request is None or control is None:
            self._form_ok = False
            self._set(problems={}, blocker={}, folderName="")
            return
        if self._checking:
            self._check_again = True
            return
        self._checking = True
        self._hub.checking = request  # a plugin is not changed meanwhile
        self._sent_epoch = self._epoch
        self._jobs.add(
            launch(
                self._feed,
                "check",
                (self._token, request.experiment),
                lambda: _check_form(control, request),
            )
        )

    def _checked(self, job: Job) -> None:
        self._checking = False
        self._hub.checking = None
        again, self._check_again = self._check_again, False
        offer = self._offer
        if self._sent_epoch != self._epoch:
            again = True  # asked before the run ended: its answer is stale, ask again
        elif (
            job.key == (self._token, offer.ref if offer is not None else None)
            and self._hub.control is not None
        ):
            self._show_check(job)
        if again:
            self._recheck()
        self._hub.idle()  # a plugin folders change may have waited on this check

    def _unavailable_blocker(self) -> dict[str, Any]:
        return {"code": "unavailable", "detail": [self._d["unavailable"]]}

    def _problem_map(
        self, found: Sequence[Mapping[str, Any]], form: _Form
    ) -> dict[str, dict[str, Any]]:
        """The check's problems by field: the core's as `{code, detail}` (their detail as the
        core gives it), the plugin's own as `{code: "plugin", detail: [message in the language]}`;
        the first on a field says it. Then the channels a request put back named and the bench has
        not."""
        language = self._context.language
        mine: dict[str, dict[str, Any]] = {}
        for item in found:
            name = str(item.get("field", ""))
            code = str(item.get("code") or "plugin")
            if code == "plugin":
                detail: Any = [in_language(item.get("message"), language)]
            else:
                detail = _plain(item.get("detail", []))
            mine.setdefault(name, {"code": code, "detail": detail})
        # picked, and gone from the bench
        for role, channels in self._off_bench(form).items():
            mine[role] = {"code": "not-on-bench", "detail": list(channels)}
        for role, channels in form.dropped.items():
            mine.setdefault(role, {"code": "not-on-bench", "detail": list(channels)})
        # a refused file: its own words, and Start waits
        mine.update(form.file_problems)
        return mine

    def _show_check(self, job: Job) -> None:
        if job.error is not None:
            log.error("The form was not checked: %s", job.error)
            self._form_ok = False
            self._set(
                problems={},
                blocker={"code": "internal", "detail": [_one_line(job.error)]},
            )
            return
        if self._d["unavailable"]:
            return
        result, blockers, folder_name = job.outcome
        form = self._form
        if form is None:
            return
        if result.request is not None and result.request != self._request():
            return  # the form went on while the answer came: the check after it is the one to show
        mine = self._problem_map(result.problems, form)
        order = [
            str(s["name"]) for s in (self._offer.parameters if self._offer else ())
        ]
        first = next((n for n in order if n in mine), next(iter(mine), None))
        if first is not None:
            blocker: dict[str, Any] = {"code": "field", "detail": [first]}
        elif blockers:
            blocker = {
                "code": blockers[0].code,
                "detail": blocker_detail(
                    blockers[0],
                    self._context.language,
                    self._offer.kind_labels if self._offer else None,
                ),
            }
        else:
            blocker = {}
        error = result.error
        form.error = (
            None
            if error is None
            else {
                "type": str(error.get("type") or ""),
                "message": str(error.get("message") or ""),
                "file": str(error.get("file") or ""),
                "line": int(error.get("line") or 0),
            }
        )
        form.columns = self._columns_of(result.layout)
        self._form_ok = not blocker and form.error is None and not form.file_problems
        self._set(
            problems=mine,
            blocker=blocker,
            folderName=folder_name,
            pluginError=form.error,
            columns=form.columns,
        )
        # the form's layout is kept for the next run; a run that is shown keeps its own plots
        # (`apply_layout` only rebuilds those of a shown run, so it is not called here)
        if self._offer is not None:
            self.use_layout(self._offer.ref, result.layout)

    def _columns_of(self, layout: Mapping | None) -> list[dict[str, str]]:
        """The columns a run writes, from the layout: name, label in the language, unit."""
        language = self._context.language
        found = []
        for column in (layout or {}).get("columns", ()):
            item = column if isinstance(column, Mapping) else {"name": column}
            name = str(item.get("name", ""))
            found.append(
                {
                    "name": name,
                    "label": in_language(item.get("label"), language) or name,
                    "unit": str(item.get("unit") or ""),
                }
            )
        return found

    # Starting.

    def _preflight(self, action: str) -> tuple[Request, Any] | None:
        """The form's request and the control, when a run may start now; else the refusal
        (`action`'s) is told and None answers."""
        request = self._request()
        control = self._hub.control
        if request is None:
            self.refused.emit(action, "no-experiment", "")
            return None
        if control is None:
            unavailable = self._d["unavailable"]
            if unavailable:
                self.refused.emit(action, "unavailable", [unavailable])
            else:
                self.refused.emit(action, "no-bench", "")
            return None
        if self.is_leaving():
            self.refused.emit(action, "leaving", "")
            return None
        if self.queue_on():
            self.refused.emit(action, "queue-on", "")
            return None
        if self._starting:
            self.refused.emit(action, "run-active", [""])
            return None
        changing = self._hub.changing_for(request)
        if changing:
            self.refused.emit(action, "plugin-changing", [changing])
            return None
        return request, control

    @Slot()
    @_safely("start")
    def start(self) -> None:
        """Start a run from the form. The control's check is the rule: a refusal says why. An
        experiment that declares `confirm` is asked first: `confirming` turns true, then
        `confirmation` holds the lines (`confirmReady` once they are in, even if there are none),
        and `confirmStart()` starts the run."""
        if self._d["confirming"]:
            self.refused.emit("start", "confirming", "")
            return
        ready = self._preflight("start")
        if ready is None:
            return
        request, control = ready
        declared = self._declared(self._offer)
        if declared and declared.get("confirm") and getattr(control, "confirm", None):
            self._ask_confirm(control, request)
            return
        self._begin(control, request)

    def _ask_confirm(self, control: Any, request: Request) -> None:
        self._confirm_seq += 1
        seq = self._confirm_seq
        self._confirmed, self._confirm_lines, self._confirm_ready = request, (), False
        self._set(confirming=True, confirmation=[], confirmReady=False)
        self._jobs.add(
            launch(
                self._feed,
                "confirm",
                (self._token, seq),
                lambda: control.confirm(request),
            )
        )

    @property
    def _confirm_busy(self) -> bool:
        return any(job.kind == "confirm" for job in self._jobs)

    def _drop_confirm(self) -> None:
        """No dialog: an answer still to come is stale."""
        self._confirm_seq += 1
        self._confirmed, self._confirm_lines, self._confirm_ready = None, (), False
        self._set(confirming=False, confirmation=[], confirmReady=False)

    def _confirm_text(self) -> list[str]:
        language = self._context.language
        return [in_language(line, language) for line in self._confirm_lines]

    def _confirm_answered(self, job: Job) -> None:
        token, seq = job.key  # type: ignore[misc]
        if token != self._token or seq != self._confirm_seq:
            return  # cancelled, or asked again, meanwhile
        if self._confirmed is None or self._request() != self._confirmed:
            self._drop_confirm()  # the form went on while the answer came
            self.refused.emit("start", "stale", "")
            return
        error, result = job.error, job.outcome
        if error is None and getattr(result, "error", None):
            failure = result.error
            kind, text = failure.get("type") or "", failure.get("message") or ""
            code, detail = "confirm-error", [str(kind), str(text)]
        elif error is None and getattr(result, "problems", None):
            code, detail = "confirm-problem", self._confirm_problems(result.problems)
        elif error is not None:
            code, detail = "confirm-failed", [str(error)]
        else:
            self._confirm_lines, self._confirm_ready = tuple(result.lines), True
            self._set(confirmation=self._confirm_text(), confirmReady=True)
            return
        self._drop_confirm()
        self.refused.emit("start", code, detail)

    def _confirm_problems(
        self, problems: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        """The summary's problems as `[{field, messages}]`, in the app's language."""
        language = self._context.language
        found: dict[str, list[str]] = {}
        for item in problems:
            found.setdefault(str(item.get("field") or ""), []).append(
                in_language(item.get("message"), language)
            )
        return [{"field": name, "messages": texts} for name, texts in found.items()]

    @Slot()
    @_safely("confirmStart")
    def confirmStart(self) -> None:
        """Start the run with the lines on show (Ctrl+Enter, or the button). The form must be
        what was confirmed: `stale` otherwise, and the dialog goes."""
        if not self._d["confirming"] or not self._confirm_ready:
            self.refused.emit("confirmStart", "no-confirmation", "")
            return
        lines = self._confirm_lines
        if self._request() != self._confirmed:
            self._drop_confirm()
            self.refused.emit("confirmStart", "stale", "")
            return
        self._drop_confirm()
        ready = self._preflight("confirmStart")
        if ready is None:
            return
        request, control = ready
        self._begin(control, replace(request, confirmation=lines))

    @Slot()
    @_safely("cancelConfirm")
    def cancelConfirm(self) -> None:
        """Close Before this run: nothing starts."""
        self._drop_confirm()
        self._sync_can_start()

    # File parameters (F7).

    def _files_of(self, form: _Form) -> dict[str, dict[str, Any]]:
        return {
            name: _file_entry(value, name in form.changed)
            for name, value in form.values.items()
            if _is_file(value)
        }

    def _files_moved(self, form: _Form) -> None:
        """A file field changed: values, files and problems shown again, and checked."""
        if self._form is not form or self._offer is None:
            return
        self._set(
            values=dict(form.values),
            files=self._files_of(form),
            hidden=self._hidden(self._offer, form),
        )
        self._schedule()

    def _stale_reads(self, ref: str, name: str | None = None) -> None:
        """The reads of file fields in flight (of `name`, else all of experiment `ref`) are stale:
        what they bring is not taken in."""
        for key in [k for k in self._file_seq if k[0] == ref and name in (None, k[1])]:
            self._file_seq[key] += 1

    def _ref_of(self, form: _Form) -> str | None:
        return next((ref for ref, found in self._forms.items() if found is form), None)

    def _drop_file(self, form: _Form, name: str) -> None:
        ref = self._ref_of(form)
        if ref is not None:
            self._stale_reads(ref, name)
        form.values[name] = None
        form.disk.pop(name, None)
        form.changed.discard(name)
        form.file_problems.pop(name, None)
        self._clear_file_problem(form, name)

    def _clear_file_problem(self, form: _Form, name: str) -> None:
        """The shown problem of file field `name`, when it is a file's own, goes."""
        shown = self._d["problems"]
        if self._form is form and shown.get(name, {}).get("code") in FILE_CODES:
            self._set(problems={k: v for k, v in shown.items() if k != name})

    def _file_spec(self, action: str, name: str) -> tuple[_Form, Offer, Mapping] | None:
        form, offer = self._form, self._offer
        if form is None or offer is None:
            self.refused.emit(action, "no-experiment", name)
            return None
        spec = next((s for s in offer.parameters if s["name"] == name), None)
        if spec is None:
            self.refused.emit(action, "not-found", name)
            return None
        if _kind(spec) != "file":
            self.refused.emit(action, "not-a-file", name)
            return None
        if self._locked(action):
            return None
        return form, offer, spec

    def _read(
        self, offer: Offer, spec: Mapping, path: str, again: bool = False
    ) -> None:
        key = (offer.ref, str(spec["name"]))
        self._file_seq[key] = seq = self._file_seq.get(key, 0) + 1
        if again:  # a failed re-read leaves the file that was loaded
            self._file_again.add((*key, seq))
        self._jobs.add(
            launch(
                self._feed,
                "file",
                (self._token, *key, seq),
                lambda: _read_file(path, spec),
            )
        )

    @Slot(str, str)
    @_safely("chooseFile")
    def chooseFile(self, name: str, path: str) -> None:
        """Read the file at `path` (a local path or a `file:` URL, what the dialog gives) for the
        file field `name`; `files` and `values` show it, or `problems[name]` says why not
        (`bad-suffix` [suffixes], `too-big` [kB], `unreadable` [why], `not-local` [the text]).
        An empty path (a dialog cancelled) does nothing."""
        if not path:
            return
        found = self._file_spec("chooseFile", name)
        if found is None:
            return
        local = _local_path(path)
        if not local:  # a URL that is no local file: the file loaded stays
            found[0].file_problems[name] = {"code": "not-local", "detail": [path]}
            self._file_refused(found[0])
            return
        self._read(found[1], found[2], local)

    def _file_refused(self, form: _Form) -> None:
        """A file problem was set: shown, Start waits, and the form is checked."""
        if self._form is form:
            self._form_ok = False
            self._set(problems=dict(self._d["problems"]))
            self._schedule()

    @Slot(str)
    @_safely("readFileAgain")
    def readFileAgain(self, name: str) -> None:
        """Read the file of the field `name` again, from where it was picked (after it changed
        on disk: `files[name].changed`). Nothing else changes before."""
        found = self._file_spec("readFileAgain", name)
        if found is None:
            return
        form, offer, spec = found
        value = form.values.get(name)
        if not _is_file(value) or not value.get("path"):
            self.refused.emit("readFileAgain", "no-file", name)
            return
        self._read(offer, spec, str(value["path"]), again=True)

    def _file_read(self, job: Job) -> None:
        token, ref, name, seq = job.key  # type: ignore[misc]
        form = self._forms.get(ref)
        stale = self._file_seq.get((ref, name)) != seq
        again = (ref, name, seq) in self._file_again
        self._file_again.discard((ref, name, seq))
        if token != self._token or form is None or stale or self._d["locked"]:
            return
        error = job.error
        if error is None:
            form.values[name] = job.outcome["value"]
            form.disk[name] = job.outcome["disk"]
            form.changed.discard(name)
            form.file_problems.pop(name, None)
            self._clear_file_problem(form, name)
        elif isinstance(error, _FileRefused):
            if not again:  # a file read again that fails stays as it was
                self._drop_file(form, name)
            form.file_problems[name] = {"code": error.code, "detail": error.detail}
            if self._form is form:
                self._form_ok = False
        else:
            log.error("A file was not read: %s", error, exc_info=error)
            self.refused.emit("chooseFile", "internal", _one_line(error))
            return
        form.touched = True
        if self._form is form:
            self._touch()
            self._set(problems=dict(self._d["problems"]))  # file problems show now
            self._files_moved(form)

    def _watch_files(self) -> None:
        """Look at the files of the form on show: whether the disk still holds what was read
        (time and size, one `stat` each; a job, a network drive may be slow). A changed one is
        told in `files[name].changed` and nothing else moves until `readFileAgain`. Run by a
        timer."""
        form, offer = self._form, self._offer
        if self._shut or self._watching or form is None or offer is None:
            return
        entries = [
            (name, str(value.get("path") or ""), disk)
            for name, disk in form.disk.items()
            if name not in form.changed
            and _is_file(value := form.values.get(name))
            and value.get("path")
        ]
        if not entries:
            return
        self._watching = True
        self._jobs.add(
            launch(
                self._feed,
                "watch",
                (self._token, offer.ref),
                lambda: _changed_on_disk(entries),
            )
        )

    def _watched(self, job: Job) -> None:
        self._watching = False
        token, ref = job.key  # type: ignore[misc]
        form = self._forms.get(ref)
        if job.error is not None or token != self._token or form is None:
            return
        moved = False
        for name, disk in job.outcome:
            if form.disk.get(name) == disk:  # not read again meanwhile
                form.changed.add(name)
                moved = True
        if moved and self._form is form and self._offer is not None:
            self._set(values=dict(form.values), files=self._files_of(form))

    def present_request(self) -> Request | None:
        """The form as a request (what the queue adds), or None with no experiment open."""
        return self._request()

    def fill_form(self, request: Request) -> str:
        """Give the form a request taken back from the queue and show its experiment.
        Answers "" when done, else the code that refused (`locked`, `not-found`)."""
        if self._d["locked"]:
            return (
                "locked"  # a run of this project goes: its form is not ours to change
            )
        offer = self._experiments.offer(request.experiment)
        if offer is None:
            return "not-found"
        form = self._forms.get(offer.ref) or _Form(_defaults(offer))
        known = {str(s["name"]): s for s in offer.parameters}
        form.values = {
            **form.values,
            **{
                name: _typed(known[name], value) if name in known else value
                for name, value in request.values.items()
            },
        }
        for name, value in request.values.items():
            if known.get(name, {}).get("type") == "file":
                self._stale_reads(offer.ref, name)  # a read in flight is not this value
            if _is_file(value):  # taken back: read before, so not watched
                form.disk.pop(name, None)
                form.changed.discard(name)
                form.file_problems.pop(name, None)
        form.name, form.sample, form.notes = request.name, request.sample, request.notes
        form.touched = form.read = True
        self._forms[offer.ref] = form
        self._offer = offer
        self._put_back(offer, form, request.roles)
        self._since_run = False
        self._show_form()
        self._shell.setSection("experiments")
        return ""

    def _put_back(
        self, offer: Offer, form: _Form, roles: Mapping[str, Any] | None
    ) -> None:
        """The picks of a request in the form: their settings and endings as given. A channel the
        bench no longer has is dropped, and the form says so (`problems`) until the person picks."""
        form.dropped = {}
        form.error, form.columns = None, []
        if roles is None:  # no picks asked: the bench's
            form.picks, form.picked = None, False
            return
        picks: dict[str, list[_Pick]] = {}
        for decl in _decls(offer, self._declared(offer)):
            offered = {o["channel"]: o for o in _offered(decl, self._bench_roles())}
            if decl.name not in roles:
                picks[decl.name] = self._initial(decl)
                continue
            given = roles[decl.name]
            given = [] if given is None else given
            items = list(given) if isinstance(given, (tuple, list)) else [given]
            kept: list[_Pick] = []
            for item in items:
                if item.channel not in offered:
                    form.dropped.setdefault(decl.name, []).append(item.channel)
                    continue
                settings = _defaults_of(decl.settings)
                known = {str(s["name"]): s for s in decl.settings}
                for name, value in (item.settings or {}).items():
                    if name in known and value is not None:
                        settings[name] = _typed(known[name], value)
                kept.append(
                    _Pick(
                        item.channel,
                        settings,
                        item.at_end or None,
                    )
                )
            picks[decl.name] = kept
        form.picks, form.picked = picks, True

    def _begin(self, control: Any, request: Request) -> None:
        self._starting = True
        self._since_run = True
        self._set(busy=True, locked=True)
        self._jobs.add(
            launch(self._feed, "start", None, lambda: control.start(request))
        )

    def _on_job(self, job: Job) -> None:
        self._jobs.discard(job)
        if self._shut:
            return
        try:
            self._job_done(job)
        except (
            Exception
        ) as error:  # a slot's exception is only printed: tell the window
            log.exception("Run job %s failed", job.kind)
            self.refused.emit(job.kind, "internal", _one_line(error))

    def _job_done(self, job: Job) -> None:
        if job.kind == "last":
            self._last_read(job)
        elif job.kind == "check":
            self._checked(job)
        elif job.kind == "export":
            self._exported(job)
        elif job.kind == "abandon":
            self._abandoned(job)
        elif job.kind == "forced":
            self._forced(job)
        elif job.kind == "confirm":
            self._confirm_answered(job)
        elif job.kind == "file":
            self._file_read(job)
        elif job.kind == "watch":
            self._watched(job)
        else:
            self._start_ended(job)

    def _last_read(self, job: Job) -> None:
        ref, token = job.key  # type: ignore[misc]
        form = self._forms.get(ref)
        if (
            job.error is not None
            or form is None
            or token != self._token
            or form.touched
        ):
            return
        values, sample = job.outcome
        offer = self._experiments.offer(ref) or self._offer
        known = {str(s["name"]): s for s in (offer.parameters if offer else ())}
        if values:
            for name, value in (values.get("parameters") or {}).items():
                # a past run's file comes without its bytes: keep the file the form has
                if (
                    name in known
                    and value is not None
                    and known[name].get("type") != "file"
                ):
                    form.values[name] = _typed(known[name], value)
        if sample and not form.sample:
            form.sample = sample
        if self._form is form:
            self._set(values=dict(form.values), sample=form.sample)
            self._schedule()

    def _start_ended(self, job: Job) -> None:
        self._starting = False
        self._sync_can_start()
        error = job.error
        self._on_changed()  # the view is what says busy
        if error is None:
            return
        if isinstance(error, RunRefused):
            blocker = error.blockers[0] if error.blockers else None
            if blocker is not None:
                self.refused.emit(
                    "start",
                    blocker.code,
                    blocker_detail(
                        blocker,
                        self._context.language,
                        self._offer.kind_labels if self._offer else None,
                    ),
                )
            elif error.problems:
                self.refused.emit("start", "field", [next(iter(error.problems))])
            else:
                self.refused.emit("start", "refused", _one_line(error))
        elif isinstance(error, Refused):
            self.refused.emit("start", "refused", _one_line(error))
        else:
            log.error("The run did not start: %s", error, exc_info=error)
            self.refused.emit("start", "internal", _one_line(error))
        self._schedule()

    # Leaving the project (or the app) while a run goes or runs wait.

    def is_leaving(self) -> bool:
        """True while the way out is being asked or made, the bench's own included (it
        zeroes, closes or holds a change): no run starts, the queue refuses to feed."""
        if self._d["leaving"]:
            return True
        way_out = getattr(self._bench, "way_out", None)
        try:
            return bool(way_out is not None and way_out())
        except Exception:
            log.exception("The bench was not asked about the way out")
            return False

    def gate(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of every way out (the shell's, the window's close). Nothing going and nothing
        waiting: the bench's own (`Bench.request`: zero, close, then `change`). Else `change` is
        kept and `leaving` becomes "asking" (a second way out replaces it). True: `change` will be
        made later; False: nothing open, the caller makes it."""
        if self._shut:
            return False
        if self._bench is None and not (hold and self._hub.changing_names()):
            return False  # nothing open to leave; a quit still asks about a plugin job
        if self._d["leaving"]:
            self._kept = (change, hold)
            return True
        facts = self._leave_facts(hold)
        if facts is None:
            return bool(self._bench.request(change, hold))
        self._kept = (change, hold)
        self._set(
            leaveFacts=facts, leaving="asking", leaveCanForce=False, leaveReason=""
        )
        return True

    def _leave_facts(self, quitting: bool = False) -> dict[str, Any] | None:
        """`{running, title, waiting, queueOn}` (and `held`, the bench's held channels, only
        while some are), or None when nothing goes, nothing waits, nothing is held and the
        queue is off (on between two runs it still feeds: it is asked about)."""
        control = self._hub.control
        changing = self._hub.changing_names() if quitting else []
        if control is None and not changing:
            return None
        running, title, waiting = bool(self._d["busy"]), self._d["runTitle"], 0
        queue_on = False
        try:
            if control is not None:
                view = control.view()
                running, title = running or bool(view.busy), title or view.title or ""
                queue = self._hub.queue
                if queue is not None:
                    queue_view = queue.view()
                    waiting, queue_on = len(queue_view.entries), bool(queue_view.on)
        except Exception:
            log.exception("The run was not read for leaving")
        held = self._held_channels()
        if not running and not waiting and not queue_on and not held and not changing:
            return None
        facts: dict[str, Any] = {
            "running": running,
            "title": title if running else "",
            "waiting": waiting,
            "queueOn": queue_on,
        }
        if held:
            facts["held"] = held
        if changing:
            facts["changing"] = changing[
                0
            ]  # a plugin a Git job is changing: quitting asks
        return facts

    def _held_channels(self) -> list[dict[str, str]]:
        """The channels a run left held (the bench's `held_now`): leaving brings them to zero."""
        held_now = getattr(self._bench, "held_now", None)
        try:
            return list(held_now()) if held_now is not None else []
        except Exception:
            log.exception("The held channels were not read for leaving")
            return []

    @Slot()
    def leaveStay(self) -> None:
        """Drop the way out that was asked: the project stays as it is."""
        if self._d["leaving"] != "asking":
            self.refused.emit("leaveStay", "not-asking", "")
            return
        self._kept = None
        self._set(leaving="", leaveFacts={})

    @Slot()
    @_safely("leaveConfirm")
    def leaveConfirm(self) -> None:
        """Leave: the queue is switched off and cleared, a going run is asked to end (the window's
        thread never waits for it); the way out goes on through the bench once nothing is busy."""
        if self._d["leaving"] != "asking":
            self.refused.emit("leaveConfirm", "not-asking", "")
            return
        core_queue = self._hub.queue  # (named so: not a call on the Queue bridge)
        if core_queue is not None:
            try:
                core_queue.clear()
            except Exception:
                log.exception("The queue was not cleared")
        control = self._hub.control
        if control is not None:
            try:  # a stop, never `begin_close`: the project may stay (a cancel at the zero sheet)
                control.stop()
            except Exception:
                log.exception("The run was not asked to end")
            try:  # not `_on_changed`: the question's numbers stay what was asked about
                self._apply(control.view())
            except Exception:
                log.exception("The run view was not read")
        if control is None or not (self._d["busy"] or self._queue_starting()):
            self._hand_over()
            return
        self._leave_since = self.clock()
        self._set(leaving="stopping")
        self._leave_timer.start()

    def _queue_starting(self) -> bool:
        """The queue is checking or starting an entry (popped, `busy` not yet true): the
        bench is not asked to zero before that has returned (it is dropped, or stopped)."""
        queue = self._hub.queue
        try:
            return bool(queue is not None and getattr(queue, "starting", False))
        except Exception:
            log.exception("The queue was not read for leaving")
            return False

    def _leave_check(self) -> None:
        if (
            self._d["leaving"] == "stopping"
            and not self._d["busy"]
            and not self._queue_starting()
        ):
            self._hand_over()

    def _leave_tick(self) -> None:
        """Once a second while stopping: after `LEAVE_FORCE_AFTER` s "Leave anyway" is offered."""
        if (
            self._d["leaving"] == "stopping"
            and self.clock() - self._leave_since >= LEAVE_FORCE_AFTER
        ):
            self._set(leaveCanForce=True)
            self._leave_timer.stop()

    def _leave_ended(self) -> tuple[Callable[[], None], bool] | None:
        kept, self._kept = self._kept, None
        self._leave_timer.stop()
        self._set(leaving="", leaveFacts={}, leaveCanForce=False, leaveReason="")
        return kept

    def _hand_over(self) -> None:
        """Nothing is busy any more: the way out goes through the bench (M5's zero and close)."""
        kept = self._leave_ended()
        if kept is None:
            return
        change, hold = kept
        try:
            if self._bench is None or not self._bench.request(change, hold):
                change()
        except Exception:
            log.exception("The way out failed")

    @Slot()
    @_safely("leaveAnyway")
    def leaveAnyway(self) -> None:
        """A run that will not end: stop waiting. First time the control `abandon`s it (off the
        window's thread); if that cannot, `leaving` is "stuck" and a second time closes the project
        regardless through the bench's own "Leave anyway", saying what was left behind."""
        state = self._d["leaving"]
        if state not in ("stopping", "stuck"):
            self.refused.emit("leaveAnyway", "not-leaving", "")
            return
        if not self._d["leaveCanForce"]:
            self.refused.emit("leaveAnyway", "too-early", "")
            return
        if state == "stuck":
            self._force_abandon()
            return
        if self._abandoning:
            return
        control = self._hub.control
        if control is None:
            self._hand_over()
            return
        self._abandoning = True
        self._jobs.add(
            launch(
                self._feed, "abandon", control, lambda: control.abandon(ABANDON_REASON)
            )
        )

    def _force_abandon(self) -> None:
        """The second "Leave anyway", after an `abandon` that could not finish: the control is
        told to reclaim regardless (off the window's thread, bounded by the core), then the way
        out goes on through the bench's own "Leave anyway" (the hub knows the control is gone:
        its close waits for nothing)."""
        if self._abandoning:
            return
        control, title = self._hub.control, self._d["runTitle"]
        if control is None:
            self._go_through(title, LeftBehind())
            return
        self._abandoning = True

        def work() -> tuple[bool, LeftBehind]:
            done = control.abandon(ABANDON_REASON, force=True)
            return done, control.left_behind()

        self._jobs.add(launch(self._feed, "forced", (control, title), work))

    def _forced(self, job: Job) -> None:
        self._abandoning = False
        if self._d["leaving"] != "stuck":
            return
        control, title = job.key  # type: ignore[misc]
        if job.error is not None or not job.outcome or not job.outcome[0]:
            log.error("The run was not abandoned by force: %s", job.error)
            self._set(leaving="stuck", leaveReason="abandon-failed")
            return
        self._hub.abandoned(control)
        self._go_through(title, job.outcome[1])

    def _go_through(self, title: str, left: LeftBehind) -> None:
        """Close the project through the bench regardless, and say what was left behind."""
        kept = self._leave_ended()
        if kept is not None:
            change, hold = kept
            if self._bench.request(change, hold):
                self._bench.leaveAnyway()
            else:
                change()
        self.refused.emit(
            "leaveAnyway",
            "abandoned",
            {
                "title": title,
                "workers": list(left.workers),
                "instruments": list(left.instruments),
                "notSafe": list(left.not_safe),
            },
        )

    def _abandoned(self, job: Job) -> None:
        self._abandoning = False
        if self._d["leaving"] != "stopping":
            return
        if job.error is None and job.outcome is True:
            self._hub.abandoned(job.key)
            self._on_changed()
            self._hand_over()
            return
        if job.error is not None:
            log.error("The run was not abandoned: %s", job.error, exc_info=job.error)
        self._set(leaving="stuck", leaveReason="abandon-failed")

    # The run.

    def _on_changed(self) -> None:
        control = self._hub.control
        if control is None or self._shut:
            return
        try:
            view = control.view()
        except Exception:
            log.exception("The run view was not read")
            return
        self._apply(view)
        if self._release_awaited():
            self._schedule()  # the core says so once it lets the control go: check again
        self._tell_ends()
        self._leave_check()
        self._leave_refresh()
        self._hub.idle()

    def _release_awaited(self) -> bool:
        """The last check named a run still holding the control, and the view says it is over:
        the core lets the control go next and sends a notice, which is the one to check again
        on. A `run-active` with no run named (the bench lent to someone else) is not waiting
        for this run's ending: no notice of ours ends it."""
        blocker = self._d["blocker"]
        detail = blocker.get("detail") or [""]
        return (
            blocker.get("code") == "run-active"
            and bool(detail[0])
            and not self._d["busy"]
        )

    def _leave_refresh(self) -> None:
        """While the question is open, its numbers follow the run and the queue; when nothing
        goes and nothing waits any more there is nothing to lose and the way out goes on."""
        if self._shut:
            return
        if self._d["leaving"] == "stopping":  # a start the queue had in hand returned
            self._leave_check()
            return
        if self._d["leaving"] != "asking":
            return
        facts = self._leave_facts(bool(self._kept and self._kept[1]))
        if facts is None:
            self._hand_over()
        else:
            self._set(leaveFacts=facts)

    def _apply(self, view: Any, exporting: bool | None = None) -> None:
        shown = self._shown
        if view.started is not None and view.started != shown.started:
            self._new_run(view)
        if view.state == "idle" and view.started is None and shown.started is None:
            busy = self._starting
            self._let_go(busy)
            self._set(busy=busy, locked=busy)
            return
        now = self.clock()
        final = view.state in FINAL
        shown.run = view.run or shown.run
        shown.base, shown.at = view.elapsed, now
        shown.remaining = view.remaining
        request = view.request
        done = view.done or 0
        total = view.total or 0
        busy = bool(view.busy) or self._starting
        self._let_go(busy)
        self._set(
            state=view.state,
            busy=busy,
            locked=busy,
            runTitle=view.title or "",
            runName=request.name if request is not None else "",
            points=view.points,
            doneCount=done,
            total=total,
            progress=(min(done / total, 1.0) if total else -1.0),
            started=float(view.started or 0.0),
            folder=str(view.folder) if view.folder is not None else "",
            awakeProblem=view.awake or "",
            noLimits=list(view.no_limits),
            simulated=bool(view.simulated),
            usedRoles=self._used_roles(),
        )
        self._set(
            elapsed=float(view.elapsed),
            remaining=-1.0 if view.remaining is None else float(view.remaining),
        )
        if final:
            self._set(result=self._result(view, exporting))
        running = busy and not final
        if running != self._tick_timer.isActive():
            self._tick_timer.start() if running else self._tick_timer.stop()
        exporting = bool(view.exporting) if exporting is None else exporting
        working = busy or exporting  # the run is over once its exports are
        if working != shown.busy:
            shown.busy = working
            self._experiments.refresh()
            if not working and view.started is not None:
                shown.ended = True
                self._since_run = True
                self._runs.reload()
                self._schedule()
                key = shown.run or str(shown.started)
                if key not in self._told:
                    self._told.add(key)
                    self.ended.emit(view.state)

    def _let_go(self, busy: bool) -> None:
        """A run (or a start) is over: the check from before it is stale, and the core can
        still hold the control for the ending's listeners. Start waits for a fresh check
        rather than coming on for a moment and being refused `run-active`."""
        if self._d["busy"] and not busy:
            self._form_ok = False
            self._epoch += 1  # a check already out was asked before the end
            self._schedule()

    def _new_run(self, view: Any) -> None:
        """A run began: what the last one left is cleared (plots, log, result)."""
        shown = self._shown
        shown.started, shown.run, shown.ended, shown.extra = view.started, "", False, []
        self._set(result={}, plot=0)
        self._clear_plots()
        self._pending_lines.clear()
        self._log.clear()
        offer = self._experiments.offer(view.experiment) if view.experiment else None
        self._plot_ref = view.experiment or ""
        layout = getattr(view, "layout", None)
        self._run_layout = (  # the run's own, if already announced; an earlier run's is gone
            (view.experiment, layout)
            if layout is not None and view.experiment
            else None
        )
        self._build_plots(offer)

    def use_layout(self, ref: str, layout: Mapping[str, Any] | None) -> None:
        """The layout (`{"columns", "plots"}`) the form's last check gave experiment `ref`: a
        run of that experiment draws its plots and names its columns from it, not from the
        manifest's, until the run announces its own. None forgets it."""
        self._plot_layout = None if layout is None else (ref, layout)

    def apply_layout(self) -> None:
        """A run is shown and no point has come: build its plots again from the layout."""
        if self._shown.started is None or self._plot_points:
            return
        offer = self._experiments.offer(self._plot_ref) if self._plot_ref else None
        self._clear_plots()
        self._build_plots(offer)

    def _build_plots(self, offer: Offer | None) -> None:
        """The run's plots: the layout's when it has one for this experiment, else the offer's."""
        layout = None
        for kept in (self._run_layout, self._plot_layout):  # the run's own comes first
            if kept is not None and kept[0] == self._plot_ref:
                layout = kept[1]
                break
        labels: Mapping[str, object] = {}
        units: dict[str, str] = {}
        declared: Any = ()
        if layout is not None:
            declared = layout.get("plots") or ()
            columns = [
                c
                for c in layout.get("columns") or ()
                if isinstance(c, Mapping) and "name" in c
            ]
            units = {str(c["name"]): str(c.get("unit") or "") for c in columns}
            labels = {str(c["name"]): c["label"] for c in columns if c.get("label")}
        elif offer is not None:
            declared, units, labels = (
                offer.plots,
                dict(offer.columns),
                offer.column_labels,
            )
        language = self._context.language
        built = []
        for plot in declared:
            spec = plot_spec(plot)
            if spec is not None:
                built.append(
                    BuiltPlot(spec, labels, units, language, self, self._plots_grew)
                )
        self._plot_built = built
        self._plot_points = 0
        self._grew_timer.stop()
        self._grew_pending = False
        self._set(plots=self._plot_entries())
        if self._d["plot"] >= len(built):  # the plot shown is one of the new ones
            self._set(plot=max(len(built) - 1, 0))

    def _plot_entries(self) -> list[dict[str, Any]]:
        return [built.entry() for built in self._plot_built]

    def _plots_grew(self) -> None:
        """A family got a curve: the plots' series are told again, the first time at once, then
        at most ten times a second, and the last state always goes out."""
        if self._grew_timer.isActive():
            self._grew_pending = True
            return
        self._set(plots=self._plot_entries())
        self._grew_timer.start()

    def _grew_due(self) -> None:
        if self._grew_pending:
            self._grew_pending = False
            self._set(plots=self._plot_entries())
            self._grew_timer.start()

    def _clear_plots(self) -> None:
        for built in self._plot_built:
            built.delete()
        self._plot_built = []
        self._set(plots=[])

    def _result(self, view: Any, exporting: bool | None = None) -> dict[str, Any]:
        paths = [Path(p) for p in view.exported]
        for extra in self._shown.extra:
            if extra not in paths:
                paths.append(extra)
        return {
            "state": view.state,
            "points": view.points,
            "duration": float(view.elapsed),
            "safe": view.safe,
            "notSafe": list(view.not_safe),
            "error": view.error or "",
            "errorDetail": _detail_text(view.error_detail),
            "errorFacts": _detail_facts(view.error_detail),
            "exported": [
                {"kind": p.suffix.lstrip("."), "name": p.name, "path": str(p)}
                for p in paths
            ],
            "exportProblems": list(view.export_problems),
            "held": [
                {"role": str(r), "channel": str(c), "value": v, "unit": str(u)}
                for r, c, v, u in getattr(view, "held", ())
            ],
            "exporting": bool(view.exporting) if exporting is None else exporting,
        }

    def _tick(self) -> None:
        """Once a second while a run goes: elapsed and remaining from the bridge's own clock."""
        shown = self._shown
        gone = self.clock() - shown.at
        self._set(elapsed=shown.base + gone)
        if shown.remaining is not None:
            self._set(remaining=max(shown.remaining - gone, 0.0))

    def _on_points(self, run: str, points: list) -> None:
        shown = self._shown
        if run and shown.run and run != shown.run:
            return  # a late batch of an earlier run
        if run and not shown.run:
            shown.run = run
        self._plot_points += len(points)
        for built in self._plot_built:
            built.append_rows(points)

    def _on_layout(self, run: str, layout: Mapping[str, Any]) -> None:
        """The running experiment's own layout came: its plots follow it, until the first
        point. A layout of an earlier run is ignored; one that comes before the view says the
        run began is read from the view then (`_new_run`)."""
        shown = self._shown
        if shown.started is None or (run and shown.run and run != shown.run):
            return
        if not self._plot_ref:
            return
        self._run_layout = (self._plot_ref, layout)
        self.apply_layout()

    def _on_lines(self, run: str, line: dict) -> None:
        self._pending_lines.append(
            {k: str(line.get(k, "")) for k in ("time", "level", "source", "text")}
        )
        if not self._lines_timer.isActive():
            self._lines_timer.start()

    def _flush_lines(self) -> None:
        lines, self._pending_lines = self._pending_lines, []
        self._log.append(lines)

    @Slot(int)
    def setPlot(self, index: int) -> None:
        """Show plot number `index` (a wrong one changes nothing)."""
        if 0 <= index < len(self._d["plots"]):
            self._set(plot=index)

    # What a person asks of the run.

    def _ask(self, action: str, call: Callable[[Any], Any]) -> bool:
        control = self._hub.control
        if control is None:
            self.refused.emit(action, "no-run", "")
            return False
        try:
            call(control)
        except Exception as error:
            code = "refused" if isinstance(error, Refused) else "internal"
            if code == "internal":
                log.exception("Run.%s failed", action)
            self.refused.emit(action, code, _one_line(error))
            return False
        return True

    @Slot()
    def pause(self) -> None:
        self._ask("pause", lambda control: control.pause())

    @Slot()
    def resume(self) -> None:
        self._ask("resume", lambda control: control.resume())

    @Slot()
    def stop(self) -> None:
        """Ask the run to stop (never lost, even while it starts)."""
        control = self._hub.control
        if control is None:
            self.refused.emit("stop", "no-run", "")
            return
        try:
            asked = control.stop()
        except Exception as error:
            self.refused.emit("stop", "internal", _one_line(error))
            return
        if not asked and not self._stop_queue():
            self.refused.emit("stop", "no-run", "")

    def _stop_queue(self) -> bool:
        """A Stop with no run to stop: in the gap between two runs of a queue that is on,
        the queue holds as "stopped" instead (True)."""
        queue = self._hub.queue
        if queue is None:
            return False
        try:
            return bool(queue.stop())
        except Exception:
            log.exception("The queue was not stopped")
            return False

    def _folder(self, action: str) -> Path | None:
        folder = self._d["folder"]
        if not folder:
            self.refused.emit(action, "no-run", "")
            return None
        return Path(folder)

    @Slot()
    @_safely("showFolder")
    def showFolder(self) -> None:
        """Show the run's folder in the file manager."""
        folder = self._folder("showFolder")
        if folder is None:
            return
        shown = show_folder(folder, self._context.data_folder.path)
        if shown is None:
            self.refused.emit("showFolder", "not-found", str(folder))
        elif not shown:
            self.refused.emit("showFolder", "os-error", str(folder))
        else:
            self.done.emit("showFolder", str(folder))

    @Slot(str)
    @_safely("export")
    def export(self, kind: str) -> None:
        """Write the finished run as `csv`, `feather` or `png` into its `exports/` folder."""
        if kind not in EXPORT_KINDS:
            self.refused.emit("export", "invalid", kind)
            return
        folder = self._folder("export")
        if folder is None:
            return
        if self._d["busy"]:
            self.refused.emit("export", "in-run", str(folder))
            return
        self._jobs.add(
            launch(self._feed, "export", None, lambda: _write_export(folder, kind))
        )

    def _exported(self, job: Job) -> None:
        if job.error is not None:
            self.refused.emit("export", _write_code(job.error), _one_line(job.error))
            return
        paths: list[str] = job.outcome
        self._shown.extra.extend(Path(p) for p in paths)
        view = self._view()
        if view is not None and view.state in FINAL:
            self._set(result=self._result(view))
        shown = (
            paths[0] if len(paths) == 1 else str(Path(paths[0]).parent) if paths else ""
        )
        self.done.emit("export", shown)

    @Slot()
    @_safely("copyDetails")
    def copyDetails(self) -> None:
        """Put the failure's details on the clipboard."""
        result = self._d["result"]
        if not result:
            self.refused.emit("copyDetails", "no-run", "")
            return
        copy_text("\n".join(t for t in (result["error"], result["errorDetail"]) if t))
        self.done.emit("copyDetails", "")

    # Following the hub and the shell.

    def _listen(self, now: Any) -> None:
        """Hear the endings of the control's runs (from the core), not only the view's: a queue
        chain starts the next run before the window read the ending of the one before."""
        if self._unlisten is not None:
            self._unlisten()
            self._unlisten = None
        self._ends = ends = _Ends()
        if now is None:
            return
        changed = self._hub.pipe.changed

        def heard(result: Any) -> None:  # a core thread: plain data and the pipe only
            ends.add(result)
            changed()

        try:
            self._unlisten = now.on_ended(heard)
        except Exception:
            log.exception("The run control's endings were not listened to")

    def _tell_ends(self) -> None:
        for run, state in self._ends.take():
            if run not in self._told:
                self._told.add(run)
                self.ended.emit(state)

    def _control_moved(self, now: Any, before: Any) -> None:
        self._listen(now)
        self._set(unavailable=self._hub.unavailable)
        if self._d["unavailable"]:
            self._form_ok = False
            self._set(problems={}, blocker=self._unavailable_blocker())
            if now is None:
                self._gone(before)
            else:
                self._on_changed()
            return
        if self._d["blocker"].get("code") == "unavailable":
            self._set(blocker={})
        if now is not None:
            self._on_changed()
            self._schedule()
        else:
            self._gone(before)

    def _last_view(self, before: Any) -> None:
        """The control that went tells no more: read its last view once, with exports that
        are still being written no longer awaited (it can say "exporting" for good)."""
        if before is None or self._shut:
            return
        try:
            view = before.view()
        except Exception:
            log.exception("The last run view was not read")
            return
        self._apply(view, exporting=False)
        self._tell_ends()

    def _gone(self, before: Any = None) -> None:
        """The control went (the bench is closing): nothing here is going or can start, whatever
        the last view said; the last result stays until the project moves."""
        self._last_view(before)
        self._tick_timer.stop()
        self._form_ok = False
        self._set(busy=False, locked=False)
        if self._d["state"] not in ("idle", "done", "aborted", "failed"):
            self._set(state="idle")

    def _project_moved(self) -> None:
        """Another project (or none), or another user: what was typed is dropped."""
        self._token += 1
        self._kept = None
        self._abandoning = False
        self._leave_timer.stop()
        self._set(leaving="", leaveFacts={}, leaveCanForce=False, leaveReason="")
        self._forms.clear()
        self._offer = None
        self._wanted = None
        self._shown = _Shown()
        self._told.clear()
        self._starting = False
        self._check_again = False
        self._since_run = False
        self._pending_lines.clear()
        self._log.clear()
        self._clear_plots()
        self._tick_timer.stop()
        self._show_form()
        self._form_ok = False
        self._set(
            problems={},
            blocker={},
            unavailable="",
            folderName="",
            locked=False,
            state="idle",
            busy=False,
            runTitle="",
            runName="",
            points=0,
            doneCount=0,
            total=0,
            progress=-1.0,
            elapsed=-1.0,
            remaining=-1.0,
            started=0.0,
            folder="",
            result={},
            awakeProblem="",
            noLimits=[],
            simulated=False,
            usedRoles=[],
            plot=0,
        )

    # The end.

    def shutdown(self) -> None:
        """Wait for the jobs (the app is quitting; a start ends when the control closed)."""
        self._shut = True
        self._hub.checking = None
        for timer in (
            self._check_timer,
            self._slow_timer,
            self._lines_timer,
            self._tick_timer,
            self._leave_timer,
            self._watch_timer,
        ):
            timer.stop()
        for job in list(self._jobs):
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error(
                    "A run job (%s) did not end in %s seconds", job.kind, JOIN_WAIT
                )
        self._jobs.clear()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        release_feed(self._feed)
        self._bench = None
        self._kept = None
        self._offer = None
        self._forms.clear()
        self._plot_built = []
        self._plot_layout = None
        self._d["plots"] = []
        self._wanted = None


def _never() -> bool:
    return False


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return math.nan
    return float(value)
