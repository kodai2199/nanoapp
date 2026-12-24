"""What an experiment's form says before a start: the request's picks, and the worker's check.

`Pick` is one chosen channel with the role's settings and at_end. `check_roles` turns a
request's picks into the bindings a run uses, or problems on the fields the SDK names
(`"sources[1]"`, `"sources[1].start"`, `"gate"`). `FormCheck` keeps one long-lived worker per
experiment entry and asks it `form` (the author's `check` and `layout`) and `confirm`; the core's own
problems (parameters, picks, files) come first and the worker is asked only when there are none.
Standard library and `nanoapp_sdk` only; no Qt, and no plugin code is imported.
"""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nanoapp_sdk.values import convert_values, sentences, shown_values
from nanoapp_sdk.wire import Confirm, FileFields, Form, Plan, RemoteError
from nanoapp_sdk.spec import RoleSpec

from nanoapp_core import environments, experiments, plugins
from nanoapp_core.plugins import PluginEntry
from nanoapp_core.problems import sentence
from nanoapp_core.worker import (
    HELLO_TIMEOUT,
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    worker_command,
)
from nanoapp_sdk.problem import Problem

__all__ = [
    "ConfirmResult",
    "FormCheck",
    "FormResult",
    "Pick",
    "PlanResult",
    "check_roles",
    "roles_payload",
]

_CALL_TIMEOUT = (
    8.0  # longest one `form` or `confirm` waits (the SDK's own limit is 5 s)
)
_CLOSED = Problem("form-check-closed")
_AT_ENDS = ("zero", "keep")


@dataclass(frozen=True)
class Pick:
    """One channel chosen for a role.

    `channel` is "instrument:channel", or "instrument" for a whole-instrument role, as the
    instruments names it. `settings` are the role's settings by name; `at_end` is "zero", "keep" or
    None (the role's default at_end).
    """

    channel: str
    settings: Mapping[str, object] = field(default_factory=dict)
    at_end: str | None = None


@dataclass(frozen=True)
class Chosen:
    """A pick as the run uses it: its binding name, and settings and at_end checked."""

    binding: str
    role: str
    index: int | None
    channel: str
    settings: Mapping[str, object]
    at_end: str | None


def _label(name: str, index: int | None) -> str:
    return name if index is None else f"{name}[{index}]"


def _holder(taken: Mapping[str, str], channel: str) -> str | None:
    """The field that already holds `channel`, or the instrument it is a part of (or a
    channel of): one instrument is not a whole ("i") and a channel ("i:a") in one run."""
    if channel in taken:
        return taken[channel]
    instrument, colon, _ = channel.partition(":")
    for other, field_name in taken.items():
        name, other_colon, _ = other.partition(":")
        if name == instrument and (not colon or not other_colon):
            return field_name
    return None


def _flaw(field_name: str, message: str, code: str = "", **facts: object) -> dict:
    """One flaw: its words for a log or the command line (`message`) and, for a window,
    its `code` and the named `facts` the catalog says it from."""
    return {"field": field_name, "message": message, "code": code, "facts": facts}


def check_roles(
    decls: Sequence[RoleSpec],
    offered: Mapping[str, Sequence[str]],
    roles: Mapping[str, object],
    *,
    at_ends: Callable[[RoleSpec, str], Sequence[str]] | None = None,
) -> tuple[list[Chosen], list[dict]]:
    """`(chosen, problems)`: the request's `roles` against what the instruments offer.

    `offered` is each role's instruments channels (texts), in instruments order; `at_ends(role, channel)`
    gives the at_end values the bound driver's kind allows when the role names none (None: not
    checked here). A single role omitted takes the instruments channel with defaults, an optional
    one too; a list role omitted takes every instruments channel. `problems` is a list of
    `{"field", "message", "code"}`, each on the field the SDK names; `chosen` is every pick
    that fits. A role's `code`: `unknown-role`, `not-a-pick`, `not-on-instruments`, `used-twice`,
    `bad-at-end`, `too-few`, `too-many`, `not-a-list`, `not-one`, `not-picked`,
    `not-picked`; a setting's: `bad-settings` (not an object), `no-settings`,
    `unknown-setting`, and the parameter code of the fault (`not-a-number`, `below-min`, ...).
    """
    chosen: list[Chosen] = []
    problems: list[dict] = []
    names = [role.name for role in decls]
    for key in roles:
        if key not in names:
            problems.append(
                _flaw(
                    str(key),
                    f"'{key}' is not an instrument of this experiment; "
                    f"its instruments are: {', '.join(names) or 'none'}",
                    "unknown-role",
                    role=str(key),
                    roles=names,
                )
            )
    taken: dict[str, str] = {}  # channel -> the field that holds it

    def one(role: RoleSpec, index: int | None, pick: object) -> None:
        label = _label(role.name, index)
        if not isinstance(pick, Pick):
            problems.append(
                _flaw(
                    label,
                    f"'{label}' must be a pick; got {pick!r}",
                    "not-a-pick",
                    got=type(pick).__name__,
                )
            )
            return
        here = list(offered.get(role.name, ()))
        if pick.channel not in here:
            problems.append(
                _flaw(
                    label,
                    f"'{label}': {pick.channel} is not one of this instrument's instruments "
                    f"channels ({', '.join(here) or 'none'})",
                    "not-on-instruments",
                    channels=[pick.channel],
                )
            )
            return
        if holder := _holder(taken, pick.channel):
            problems.append(
                _flaw(
                    label,
                    f"'{label}': {pick.channel} is already picked for '{holder}'",
                    "used-twice",
                    channel=pick.channel,
                    holder=holder,
                )
            )
            return
        bad = False
        at_end = pick.at_end
        if at_end is not None:
            allowed = tuple(role.at_end) if role.at_end is not None else None
            if at_ends is not None:  # the driver's kind has its say too
                kind = tuple(at_ends(role, pick.channel))
                allowed = (
                    kind
                    if allowed is None
                    else tuple(item for item in allowed if item in kind)
                )
            if at_end not in _AT_ENDS or (
                allowed is not None and at_end not in allowed
            ):
                problems.append(
                    _flaw(
                        label,
                        f"'{label}': cannot end {at_end!r}; choose from: "
                        f"{', '.join(allowed if allowed is not None else _AT_ENDS) or 'none'}",
                        "bad-at-end",
                        value=at_end,
                        allowed=list(allowed if allowed is not None else _AT_ENDS),
                    )
                )
                bad = True
        settings, found = _settings(role, label, pick.settings)
        problems.extend(found)
        if bad or found:
            return
        taken[pick.channel] = label
        chosen.append(
            Chosen(label, role.name, index, pick.channel, settings, pick.at_end)
        )

    for role in decls:
        here = list(offered.get(role.name, ()))
        given = roles.get(role.name, _OMITTED)
        if role.shape == "list":
            if given is _OMITTED:
                given = tuple(Pick(channel) for channel in here)
            if given is None:
                given = ()
            if not isinstance(given, (tuple, list)):
                problems.append(
                    _flaw(
                        role.name,
                        f"'{role.name}' takes a list of picks; got {type(given).__name__}",
                        "not-a-list",
                        got=type(given).__name__,
                    )
                )
                continue
            if len(given) < role.min:
                problems.append(
                    _flaw(
                        role.name,
                        f"'{role.name}': {len(given)} picked; it needs at least {role.min}",
                        "too-few",
                        have=len(given),
                        min=role.min,
                    )
                )
            if role.max is not None and len(given) > role.max:
                problems.append(
                    _flaw(
                        role.name,
                        f"'{role.name}': {len(given)} picked; it takes at most {role.max}",
                        "too-many",
                        have=len(given),
                        max=role.max,
                    )
                )
            for index, pick in enumerate(given):
                one(role, index, pick)
            continue
        if given is _OMITTED:
            if not here:
                if role.shape != "optional":
                    problems.append(
                        _flaw(
                            role.name,
                            f"instrument '{role.name}' has no instruments channel; "
                            f"pick a channel for it",
                            "not-picked",
                            role=role.name,
                        )
                    )
                continue
            given = Pick(here[0])
        if given is None:
            if role.shape != "optional":
                problems.append(
                    _flaw(
                        role.name,
                        f"instrument '{role.name}' is not picked; pick a channel for it",
                        "not-picked",
                        role=role.name,
                    )
                )
            continue
        if isinstance(given, (tuple, list)):
            problems.append(
                _flaw(
                    role.name,
                    f"'{role.name}' takes one instrument, not a list",
                    "not-one",
                    role=role.name,
                )
            )
            continue
        one(role, None, given)
    order = {role.name: n for n, role in enumerate(decls)}
    chosen.sort(key=lambda c: (order[c.role], -1 if c.index is None else c.index))
    return chosen, problems


_OMITTED = object()


def _settings(role: RoleSpec, label: str, given: object) -> tuple[dict, list[dict]]:
    """`(values, problems)` for one pick's settings: every fault, each on its field."""
    if given is None:
        given = {}
    if not isinstance(given, Mapping):
        return {}, [
            _flaw(
                label,
                f"'{label}': settings must be an object; got {given!r}",
                "bad-settings",
                got=type(given).__name__,
            )
        ]
    names = [spec.name for spec in role.settings]
    if not role.settings:
        if given:
            return {}, [
                _flaw(
                    label,
                    f"'{label}': instrument takes no settings; got {', '.join(map(str, given))}",
                    "no-settings",
                    names=[str(name) for name in given],
                )
            ]
        return {}, []
    # settings are read as parameters are: text "1.5" or a whole float for an int is taken
    converted, problems = convert_values(role.settings, dict(given))
    values = shown_values(role.settings, {**given, **converted}, form=False)
    flaws = []
    for name, message in sentences(role.settings, given, problems):
        if name in names:
            flaws.append(
                _flaw(
                    f"{label}.{name}",
                    f"'{label}': {message}",
                    problems[name].code,
                    **problems[name].facts,
                )
            )
        else:
            flaws.append(
                _flaw(label, f"'{label}': {message}", "unknown-setting", setting=name)
            )
    return values, flaws


def roles_payload(
    decls: Sequence[RoleSpec],
    chosen: Sequence[Chosen],
    *,
    bindings: bool = False,
    at_ends: Mapping[str, str | None] | None = None,
    facts: Callable[[str], Mapping[str, object]] | None = None,
) -> dict:
    """The `roles` the worker's `form`, `confirm` and `start` take, in plain data.

    `bindings` adds each pick's binding name (for `start`); `at_ends` gives each binding's
    resolved at_end where the pick has none of its own (sent only for `start`).
    """
    sent: dict = {}
    for role in decls:
        picks = []
        for item in chosen:
            if item.role != role.name:
                continue
            pick: dict = {
                "channel": item.channel,
                "kind": role.kind,
                "settings": dict(item.settings),
            }
            at_end = item.at_end
            if at_end is None and at_ends is not None:
                at_end = at_ends.get(item.binding)
            if at_end is not None:
                pick["at_end"] = at_end
            if bindings:
                pick["binding"] = item.binding
            if facts is not None:
                pick.update(facts(item.channel))
            picks.append(pick)
        sent[role.name] = (
            picks if role.shape == "list" else (picks[0] if picks else None)
        )
    return sent


def _notes_after(error: Mapping | None) -> dict | None:
    """The notes of a check that failed: none, except while it is Busy (None: keep the last)."""
    return None if error and error.get("type") == "Busy" else {}


@dataclass(frozen=True)
class FormResult:
    """What the form shows: `problems` (`{"field", "message"}`; the core's first, then the
    worker's; a message is text or one text per language; a parameter problem of the core
    also carries its `code` and `detail`, as `experiments.check_parameters` gives them), the `layout` ({"columns", "plots"})
    or None, and `error` (the plugin's `{"type", "message", "file", "line"}`, or the worker's
    failure) when the check could not be made: Start stays off then as with a problem. While
    problems exist the `layout` is the last the worker gave for the experiment, else its fixed
    one, else None. `notes` ({field: text or one text per language}) are what the check
    said under fields; {} when it did not run or failed, None only while it is Busy (the last stay). `request` is
    the one this answers (a bridge drops a stale answer)."""

    problems: tuple[Mapping, ...] = ()
    layout: Mapping | None = None
    error: Mapping | None = None
    request: object | None = None
    notes: Mapping | None = None

    @property
    def ok(self) -> bool:
        return not self.problems and self.error is None


@dataclass(frozen=True)
class ConfirmResult:
    """The lines of the Before-this-run dialog (text or one text per language), or why not."""

    lines: tuple = ()
    problems: tuple[Mapping, ...] = ()
    error: Mapping | None = None
    request: object | None = None


@dataclass(frozen=True)
class PlanResult:
    """What the run will set, for the form's preview: the `levels` of each pick ("sine",
    "aux[1]") or parameter in the order the run sets them (thinned by the worker to 20,000
    numbers), the full `counts` of them, and the `seconds` the run is expected to take and the
    `points` it measures (None when the plan does not say; the longest count is the page's guess
    then), and the author's `drawings` as the worker sent them: heading text (or "" for the
    fields with no heading) to paths. No levels, with `problems` or an `error`, when the form
    does not fit or the plan failed."""

    levels: Mapping[str, tuple] = field(default_factory=dict)
    counts: Mapping[str, int] = field(default_factory=dict)
    seconds: float | None = None
    points: int | None = None
    rows: int | None = None
    drawings: Mapping[str, list] = field(default_factory=dict)
    problems: tuple[Mapping, ...] = ()
    error: Mapping | None = None
    request: object | None = None


@dataclass(frozen=True)
class FileFieldsResult:
    """What a file fills in its heading's other fields: `fields` ({name: {"choices", "value",
    "shown"}}, as the worker sent them) and `notes` ({field: text}, under any field), or
    `problems` (on the file field) or an `error`."""

    fields: Mapping[str, Mapping] = field(default_factory=dict)
    problems: tuple[Mapping, ...] = ()
    error: Mapping | None = None
    request: object | None = None
    notes: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class _Held:
    worker: WorkerProcess
    stamp: tuple[Path, str | None]
    lock: threading.Lock = field(default_factory=threading.Lock)
    replaced: bool = False  # under `lock`: ask the slot for the new one


@dataclass
class _Slot:
    """One experiment entry: its `lock` is held while a worker starts or is replaced (and
    only by calls for this entry); `held` and `starting` are changed under `FormCheck._small`."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    held: _Held | None = None
    starting: WorkerProcess | None = None
    layout: tuple[Path, Mapping] | None = None  # the last the worker gave


class FormCheck:
    """One long-lived experiment worker per entry, for `form` and `confirm`.

    `folders` are the plugin folders; `offered(entry)` gives each of its roles' instruments channels
    (`{role: [channel text, ...]}`) for the picks' check; `at_ends(role, channel)` the at_end values
    the bound driver's kind allows. Workers start on first use, are reused, and are killed by
    `close()` and when the plugin's environment changes. A call may block up to `timeout`
    seconds (the SDK's own limit for the author's check is 5 s): call it off the GUI thread.
    """

    def __init__(
        self,
        folders: Sequence[Path],
        *,
        offered: Callable[[PluginEntry], Mapping[str, Sequence[str]]] | None = None,
        at_ends: Callable[[RoleSpec, str], Sequence[str]] | None = None,
        facts: Callable[[str], Mapping[str, object]] | None = None,
        env: Mapping[str, object] | None = None,
        timeout: float = _CALL_TIMEOUT,
        hello_timeout: float = HELLO_TIMEOUT,
    ) -> None:
        self._folders = list(folders)
        self._offered = offered
        self._at_ends = at_ends
        self._facts = facts
        self._env = dict(env or {})
        self._timeout = timeout
        self._hello_timeout = hello_timeout
        self._small = (
            threading.Lock()
        )  # guards `_slots` and what is in them, never held long
        self._slots: dict[str, _Slot] = {}
        self._closed = False
        self._stop_event = threading.Event()  # set by `close`: ends a build in progress
        self._builds: dict[Path, threading.Lock] = {}  # plugin folder -> its uv sync

    # the calls

    def _enter(self, request) -> tuple:
        """`(plugin, entry, chosen, problems)` for a request; the core's own problems, or an
        unknown experiment's (plugin and entry None), come first and the worker is not asked."""
        found = plugins.find_experiment(self._folders, request.experiment, request.copy)
        if found is None:
            name = request.experiment
            problem = _flaw(
                "", f"unknown experiment {name}", "unknown-experiment", experiment=name
            )
            return None, None, [], [problem]
        return (*found, *self._core(found[1], request))

    def form(self, request) -> FormResult:
        plugin, entry, chosen, problems = self._enter(request)
        key = f"{plugin.name}:{entry.ref}" if entry else ""
        if problems:
            kept = self._kept(key, plugin, entry) if entry else None
            return FormResult(tuple(problems), kept, request=request, notes={})
        answer, error = self._ask(plugin, entry, Form, request, chosen)
        if error is not None:
            return FormResult(
                (), self._kept(key, plugin, entry), error, request, _notes_after(error)
            )
        layout = answer.get("layout")
        if layout is not None:
            self._keep(key, plugin, layout)
        found_problems = self._without_unbound(
            request, entry, chosen, tuple(answer.get("problems") or ())
        )
        if layout is None and (found_problems or answer.get("error")):
            layout = self._kept(key, plugin, entry)
        return FormResult(
            found_problems,
            layout,
            answer.get("error"),
            request,
            _notes_after(answer.get("error"))
            if answer.get("error")
            else dict(answer.get("notes") or {}),
        )

    def confirm(self, request) -> ConfirmResult:
        plugin, entry, chosen, problems = self._enter(request)
        if problems:
            return ConfirmResult((), tuple(problems), request=request)
        answer, error = self._ask(plugin, entry, Confirm, request, chosen)
        if error is not None:
            return ConfirmResult((), (), error, request)
        return ConfirmResult(
            tuple(answer.get("lines") or ()),
            self._without_unbound(
                request, entry, chosen, tuple(answer.get("problems") or ())
            ),
            answer.get("error"),
            request,
        )

    @staticmethod
    def _without_unbound(request, entry, chosen, problems: tuple) -> tuple:
        """The worker's problems, less those on a role nobody picked when no picks were
        asked for: the instruments leave it unbound, and the instruments' blocker tells, not a flaw
        the worker would name."""
        if getattr(request, "roles", None) is not None:
            return problems
        bound = {c.role for c in chosen}
        unbound = {r.name for r in entry.spec.roles} - bound
        return tuple(
            p
            for p in problems
            if str(p.get("field", "")).partition("[")[0] not in unbound
        )

    def close(self) -> None:
        """Kill every worker, those starting too, without waiting for a start in progress
        (it kills its own worker when it ends); later calls are refused with an error."""
        with self._small:
            self._closed = True
            self._stop_event.set()
            workers = self._workers()
            for slot in self._slots.values():
                slot.held = slot.starting = None
        for worker in workers:
            _stop(worker)

    def pids(self) -> list[int]:
        """The pids of the workers alive now, one that is still starting included (it
        is a process to be waited for or ended all the same)."""
        with self._small:
            return [
                worker.pid
                for worker in self._workers()
                if worker.alive and worker.pid is not None
            ]

    # inside

    def _workers(self) -> list:
        """Every held worker and every one still starting; call with `_small` held."""
        workers = []
        for slot in self._slots.values():
            if slot.held is not None:
                workers.append(slot.held.worker)
            if slot.starting is not None:
                workers.append(slot.starting)
        return workers

    def _core(self, entry, request) -> tuple[list[Chosen], list[dict]]:
        """The core's own check: `(chosen picks, problems)`; parameters and files first."""
        _, found = experiments.check_parameters(entry, request.values)
        parameters = [
            {
                "field": name,
                "message": sentence(problem),
                "code": problem.code,
                "facts": dict(problem.facts),
            }
            for name, problem in found.items()
        ]
        roles = getattr(request, "roles", None)
        decls = entry.spec.roles
        if roles is None:
            offered = self._offered(entry) if self._offered is not None else {}
            # no picks asked for: every instruments channel, and the instruments' blockers speak
            chosen, _ = check_roles(decls, offered, {}, at_ends=self._at_ends)
            problems = []
        else:
            offered = self._offered(entry) if self._offered is not None else None
            if offered is None:
                offered = {
                    name: [p.channel for p in _flat(value)]
                    for name, value in roles.items()
                }
            chosen, problems = check_roles(decls, offered, roles, at_ends=self._at_ends)
        return chosen, parameters + problems

    def plan(self, request) -> PlanResult:
        """The levels the run would set for `request`, asked of the experiment's worker like
        `confirm`; the same problems and errors, and none for an experiment without a plan."""
        plugin, entry, chosen, problems = self._enter(request)
        if problems:
            return PlanResult(problems=tuple(problems), request=request)
        answer, error = self._ask(plugin, entry, Plan, request, chosen)
        if error is not None:
            return PlanResult(error=error, request=request)
        return PlanResult(
            {role: tuple(each) for role, each in (answer.get("levels") or {}).items()},
            dict(answer.get("counts") or {}),
            answer.get("seconds"),
            answer.get("points"),
            answer.get("rows"),
            dict(answer.get("drawings") or {}),
            self._without_unbound(
                request, entry, chosen, tuple(answer.get("problems") or ())
            ),
            answer.get("error"),
            request,
        )

    def file_fields(self, request, file: str, new: bool = False) -> FileFieldsResult:
        """The fields the `from_file` hook of the heading of file field `file` fills in for
        `request` (`new`: the file was not seen before). Saved values are the run's: start
        never asks."""
        plugin, entry, chosen, problems = self._enter(request)
        if problems:
            return FileFieldsResult(problems=tuple(problems), request=request)
        answer, error = self._ask(
            plugin, entry, FileFields, request, chosen, new=new, file=file
        )
        if error is not None:
            return FileFieldsResult(error=error, request=request)
        return FileFieldsResult(
            dict(answer.get("fields") or {}),
            tuple(answer.get("problems") or ()),
            answer.get("error"),
            request,
            dict(answer.get("notes") or {}),
        )

    def _ask(
        self,
        plugin,
        entry,
        message: type[Form | Confirm | Plan | FileFields],
        request,
        chosen,
        **more,
    ) -> tuple[dict, dict | None]:
        """`(answer, error)`: the worker's reply, or the error that kept one from coming."""
        key = f"{plugin.name}:{entry.ref}"
        converted, _ = experiments.check_parameters(entry, request.values)
        decls = entry.spec.roles
        params = dict(converted)
        roles = roles_payload(decls, chosen, facts=self._facts)
        while True:
            try:
                held = self._worker(key, plugin, entry)
            except (
                WorkerDied,
                WorkerTimeout,
                WorkerRefused,
                environments.EnvironmentProblem,
            ) as exc:
                return {}, {"type": type(exc).__name__, "message": str(exc)}
            with held.lock:
                if held.replaced:  # for another copy, before this call got its turn
                    continue
                try:
                    answer = held.worker.ask(
                        message(params=params, roles=roles, **more),
                        timeout=self._timeout,
                    )
                except RemoteError as exc:
                    return {}, {"type": exc.type, "message": exc.message}
                except (WorkerTimeout, WorkerDied) as exc:
                    self._drop(key, held)  # restarted by the next call
                    return {}, {"type": type(exc).__name__, "message": str(exc)}
                error = answer.get("error") if isinstance(answer, dict) else None
                if isinstance(error, dict) and error.get("type") in ("Timeout", "Busy"):
                    self._drop(key, held)  # the SDK gave up on a check still running
            return (answer if isinstance(answer, dict) else {}), None

    def _worker(self, key: str, plugin, entry) -> _Held:
        with self._small:
            if self._closed:
                raise WorkerDied(_CLOSED)
            slot = self._slots.setdefault(key, _Slot())
        with slot.lock:  # this entry only: another entry's start does not wait for it
            if self._closed:  # closed while this call waited for the entry
                raise WorkerDied(_CLOSED)
            stamp = (plugin.folder, _stamp(plugin.folder))
            held = slot.held
            if held is not None and held.worker.alive and held.stamp == stamp:
                return held
            if held is not None:  # dead, or its environment changed: a call in flight
                if (
                    held.stamp[0] == plugin.folder
                ):  # gets an error, the next starts anew
                    with self._small:
                        slot.held = None
                    _stop(held.worker)
                else:  # another copy: the queue's call on the old one is not cut off,
                    with held.lock:  # and `close` still finds its worker meanwhile
                        held.replaced = True
                        _stop(held.worker)
                    with self._small:
                        slot.held = None
            with self._build_lock(plugin.folder):  # one uv sync per folder at a time
                if self._closed:  # closed while this call waited its turn
                    raise WorkerDied(_CLOSED)
                python = environments.ensure(
                    plugin.name,
                    plugin.folder,
                    **{**self._env, "stop": self._stop_event},
                )
            worker = WorkerProcess(
                "form-check",
                worker_command(python, entry.ref),
                plugin.folder,
            )
            with self._small:
                if self._closed:
                    raise WorkerDied(_CLOSED)
                slot.starting = worker  # `close` kills it without waiting
            try:
                worker.start(self._hello_timeout)
                worker.check_declared(entry.spec, timeout=self._hello_timeout)
            except BaseException:
                _stop(worker)
                raise
            finally:
                with self._small:
                    if slot.starting is worker:
                        slot.starting = None
            held = _Held(worker, stamp)
            with self._small:
                closed = self._closed
                if not closed:
                    slot.held = held
            if closed:  # closed while it started: it is nobody's worker now
                _stop(worker)
                raise WorkerDied(_CLOSED)
            return held

    def _build_lock(self, folder: Path) -> threading.Lock:
        with self._small:
            return self._builds.setdefault(folder, threading.Lock())

    def _drop(self, key: str, held: _Held) -> None:
        with self._small:
            slot = self._slots.get(key)
            if slot is not None and slot.held is held:
                slot.held = None
        _stop(held.worker)

    def _keep(self, key: str, plugin, layout: Mapping) -> None:
        with self._small:
            self._slots.setdefault(key, _Slot()).layout = (plugin.folder, layout)

    def _kept(self, key: str, plugin, entry) -> Mapping | None:
        """The layout to show while there are problems: the last the worker gave, else the
        manifest's fixed one, else None."""
        with self._small:
            slot = self._slots.get(key)
            folder, kept = (slot and slot.layout) or (None, None)
        if folder != plugin.folder:  # another copy's layout is not this one's
            kept = None
        return kept if kept is not None else _fixed_layout(entry)


def _stamp(folder: Path) -> str | None:
    """What a form worker was started on: what its environment needs, the manifest (in
    pyproject.toml) and the plugin's own `.py` files, so that an edited
    check, layout or confirm is used by the next call and not after an app restart."""
    base = environments.needs(folder)
    if base is None:
        return None
    digest = hashlib.sha256(base.encode())
    try:
        digest.update((folder / "pyproject.toml").read_bytes())
    except OSError:
        return None
    for top, dirs, files in os.walk(folder):
        dirs[:] = sorted(
            d for d in dirs if not d.startswith(".") and d != "__pycache__"
        )
        for name in sorted(files):
            if name.endswith(".py"):
                try:
                    info = (Path(top) / name).stat()
                except OSError:
                    continue
                digest.update(
                    f"{Path(top, name)}:{info.st_mtime_ns}:{info.st_size}".encode()
                )
    return digest.hexdigest()


def _stop(worker: WorkerProcess) -> None:
    try:
        worker.kill()
    except Exception:
        pass


def _flat(value: object) -> list[Pick]:
    if value is None:
        return []
    if isinstance(value, (tuple, list)):
        return [p for p in value if isinstance(p, Pick)]
    return [value] if isinstance(value, Pick) else []


def _fixed_layout(entry) -> Mapping | None:
    spec = entry.spec
    if spec.layout:
        return None
    return {
        "columns": [c.to_data() for c in spec.columns],
        "plots": list(spec.plots),
    }
