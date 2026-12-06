"""What an experiment's form says before a start: the request's picks, and the worker's check.

`Pick` is one chosen channel with the role's settings and ending. `check_roles` turns a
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
from types import SimpleNamespace

from nanoapp_sdk._form import _check_each
from nanoapp_sdk._protocol import RemoteError

from nanoapp_core import environments, experiments, plugins
from nanoapp_core.declared import RoleDecl, role_decls
from nanoapp_core.worker import (
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    worker_command,
)

__all__ = [
    "ConfirmResult",
    "FormCheck",
    "FormResult",
    "Pick",
    "check_roles",
    "roles_payload",
]

_CALL_TIMEOUT = (
    8.0  # longest one `form` or `confirm` waits (the SDK's own limit is 5 s)
)
_HELLO_TIMEOUT = 20.0
_ENDINGS = ("zero", "hold")


@dataclass(frozen=True)
class Pick:
    """One channel chosen for a role.

    `channel` is "instrument:channel", or "instrument" for a whole-instrument role, as the
    bench names it. `settings` are the role's settings by name; `at_end` is "zero", "hold" or
    None (the role's default ending).
    """

    channel: str
    settings: Mapping[str, object] = field(default_factory=dict)
    at_end: str | None = None


@dataclass(frozen=True)
class Chosen:
    """A pick as the run uses it: its binding name, and settings and ending checked."""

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


def _flaw(field_name: str, message: str, code: str = "") -> dict:
    return {"field": field_name, "message": message, "code": code}


def check_roles(
    decls: Sequence[RoleDecl],
    offered: Mapping[str, Sequence[str]],
    roles: Mapping[str, object],
    *,
    endings: Callable[[RoleDecl, str], Sequence[str]] | None = None,
) -> tuple[list[Chosen], list[dict]]:
    """`(chosen, problems)`: the request's `roles` against what the bench offers.

    `offered` is each role's bench channels (texts), in bench order; `endings(role, channel)`
    gives the endings the bound driver's kind allows when the role names none (None: not
    checked here). A single role omitted takes the bench channel with defaults, an optional
    one too; a list role omitted takes every bench channel. `problems` is a list of
    `{"field", "message", "code"}`, each on the field the SDK names; `chosen` is every pick
    that fits. A role's `code`: `unknown-role`, `not-a-pick`, `not-on-bench`, `used-twice`,
    `bad-ending`, `too-few`, `too-many`, `not-a-list`, `not-one`, `not-picked`,
    `no-bench-channel`; a setting's: `bad-settings` (not an object), `no-settings`,
    `unknown-setting`, and the parameter code of the fault (`not-a-number`, `below-min`, ...)
    or `bad-setting`.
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
                )
            )
    taken: dict[str, str] = {}  # channel -> the field that holds it

    def one(role: RoleDecl, index: int | None, pick: object) -> None:
        label = _label(role.name, index)
        if not isinstance(pick, Pick):
            problems.append(
                _flaw(label, f"'{label}' must be a pick; got {pick!r}", "not-a-pick")
            )
            return
        here = list(offered.get(role.name, ()))
        if pick.channel not in here:
            problems.append(
                _flaw(
                    label,
                    f"'{label}': {pick.channel} is not one of this instrument's bench "
                    f"channels ({', '.join(here) or 'none'})",
                    "not-on-bench",
                )
            )
            return
        if holder := _holder(taken, pick.channel):
            problems.append(
                _flaw(
                    label,
                    f"'{label}': {pick.channel} is already picked for '{holder}'",
                    "used-twice",
                )
            )
            return
        bad = False
        ending = pick.at_end
        if ending is not None:
            allowed = tuple(role.at_end) if role.at_end is not None else None
            if endings is not None:  # the driver's kind has its say too
                kind = tuple(endings(role, pick.channel))
                allowed = (
                    kind
                    if allowed is None
                    else tuple(item for item in allowed if item in kind)
                )
            if ending not in _ENDINGS or (
                allowed is not None and ending not in allowed
            ):
                problems.append(
                    _flaw(
                        label,
                        f"'{label}': cannot end {ending!r}; endings are: "
                        f"{', '.join(allowed if allowed is not None else _ENDINGS) or 'none'}",
                        "bad-ending",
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
                    )
                )
                continue
            if len(given) < role.min:
                problems.append(
                    _flaw(
                        role.name,
                        f"'{role.name}': {len(given)} picked; it needs at least {role.min}",
                        "too-few",
                    )
                )
            if role.max is not None and len(given) > role.max:
                problems.append(
                    _flaw(
                        role.name,
                        f"'{role.name}': {len(given)} picked; it takes at most {role.max}",
                        "too-many",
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
                            f"instrument '{role.name}' has no bench channel; "
                            f"pick a channel for it",
                            "no-bench-channel",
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
                    )
                )
            continue
        if isinstance(given, (tuple, list)):
            problems.append(
                _flaw(
                    role.name,
                    f"'{role.name}' takes one instrument, not a list",
                    "not-one",
                )
            )
            continue
        one(role, None, given)
    order = {role.name: n for n, role in enumerate(decls)}
    chosen.sort(key=lambda c: (order[c.role], -1 if c.index is None else c.index))
    return chosen, problems


_OMITTED = object()


def _settings(role: RoleDecl, label: str, given: object) -> tuple[dict, list[dict]]:
    """`(values, problems)` for one pick's settings: every fault, each on its field."""
    if given is None:
        given = {}
    if not isinstance(given, Mapping):
        return {}, [
            _flaw(
                label,
                f"'{label}': settings must be an object; got {given!r}",
                "bad-settings",
            )
        ]
    names = [spec["name"] for spec in role.settings]
    if not role.settings:
        if given:
            return {}, [
                _flaw(
                    label,
                    f"'{label}': instrument takes no settings; got {', '.join(map(str, given))}",
                    "no-settings",
                )
            ]
        return {}, []
    # settings are read as parameters are: text "1.5" or a whole float for an int is taken
    converted, codes = experiments.check_parameters(
        SimpleNamespace(declared={"parameters": role.settings}), dict(given)
    )
    values, found = _check_each(role.settings, {**given, **converted})
    return dict(values), [
        _flaw(
            label if name not in names else f"{label}.{name}",
            f"'{label}': {message}",
            codes.get(name, ("bad-setting",))[0]
            if name in names
            else "unknown-setting",
        )
        for name, message in found
    ]


def roles_payload(
    decls: Sequence[RoleDecl],
    chosen: Sequence[Chosen],
    *,
    bindings: bool = False,
    endings: Mapping[str, str | None] | None = None,
) -> dict:
    """The `roles` the worker's `form`, `confirm` and `start` take, in plain data.

    `bindings` adds each pick's binding name (for `start`); `endings` gives each binding's
    resolved ending where the pick has none of its own (sent only for `start`).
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
            ending = item.at_end
            if ending is None and endings is not None:
                ending = endings.get(item.binding)
            if ending is not None:
                pick["at_end"] = ending
            if bindings:
                pick["binding"] = item.binding
            picks.append(pick)
        sent[role.name] = (
            picks if role.shape == "list" else (picks[0] if picks else None)
        )
    return sent


@dataclass(frozen=True)
class FormResult:
    """What the form shows: `problems` (`{"field", "message"}`; the core's first, then the
    worker's; a message is text or one text per language; a parameter problem of the core
    also carries its `code` and `detail`, as `experiments.check_parameters` gives them), the `layout` ({"columns", "plots"})
    or None, and `error` (the plugin's `{"type", "message", "file", "line"}`, or the worker's
    failure) when the check could not be made: Start stays off then as with a problem. While
    problems exist the `layout` is the last the worker gave for the experiment, else its fixed
    one, else None. `request` is the one this answers (a bridge drops a stale answer)."""

    problems: tuple[Mapping, ...] = ()
    layout: Mapping | None = None
    error: Mapping | None = None
    request: object | None = None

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


def _sentence(code: str, detail: tuple) -> str:
    """One plain sentence for a parameter problem code (the bridges may say it better)."""
    if code == "wrong-suffix":
        return f"the file must be {' or '.join(map(str, detail))}"
    if code == "too-large":
        return f"the file is too large (at most {detail[0]} kB)"
    if code == "changed":
        return "the file changed since it was read"
    if code == "missing-file":
        return "a file is needed"
    return code.replace("-", " ") + (
        f": {', '.join(map(str, detail))}" if detail else ""
    )


@dataclass
class _Held:
    worker: WorkerProcess
    protocol: int
    stamp: str | None
    lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass
class _Slot:
    """One experiment entry: its `lock` is held while a worker starts or is replaced (and
    only by calls for this entry); `held` and `starting` are changed under `FormCheck._small`."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    held: _Held | None = None
    starting: WorkerProcess | None = None
    layout: Mapping | None = None  # the last the worker gave


class FormCheck:
    """One long-lived experiment worker per entry, for `form` and `confirm`.

    `folders` are the plugin folders; `offered()` gives each role's bench channels
    (`{role: [channel text, ...]}`) for the picks' check; `endings(role, channel)` the endings
    the bound driver's kind allows. Workers start on first use, are reused, and are killed by
    `close()` and when the plugin's environment changes. A call may block up to `timeout`
    seconds (the SDK's own limit for the author's check is 5 s): call it off the GUI thread.
    """

    def __init__(
        self,
        folders: Sequence[Path],
        *,
        offered: Callable[[], Mapping[str, Sequence[str]]] | None = None,
        endings: Callable[[RoleDecl, str], Sequence[str]] | None = None,
        env: Mapping[str, object] | None = None,
        timeout: float = _CALL_TIMEOUT,
        hello_timeout: float = _HELLO_TIMEOUT,
    ) -> None:
        self._folders = list(folders)
        self._offered = offered
        self._endings = endings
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

    def form(self, request) -> FormResult:
        found = self._find(request.experiment)
        if found is None:
            return FormResult(
                (_flaw("", f"unknown experiment {request.experiment}", "unknown"),),
                request=request,
            )
        plugin, entry = found
        key = f"{plugin.name}:{entry.ref}"
        chosen, problems = self._core(entry, request)
        if problems:
            return FormResult(tuple(problems), self._kept(key, entry), request=request)
        answer, error = self._ask(plugin, entry, "form", request, chosen)
        if error is not None:
            return FormResult((), self._kept(key, entry), error, request)
        layout = answer.get("layout")
        if layout is not None:
            self._keep(key, layout)
        found_problems = self._without_unbound(
            request, entry, chosen, tuple(answer.get("problems") or ())
        )
        if layout is None and (found_problems or answer.get("error")):
            layout = self._kept(key, entry)
        return FormResult(found_problems, layout, answer.get("error"), request)

    def confirm(self, request) -> ConfirmResult:
        found = self._find(request.experiment)
        if found is None:
            return ConfirmResult(
                (),
                (_flaw("", f"unknown experiment {request.experiment}", "unknown"),),
                request=request,
            )
        plugin, entry = found
        chosen, problems = self._core(entry, request)
        if problems:
            return ConfirmResult((), tuple(problems), request=request)
        answer, error = self._ask(plugin, entry, "confirm", request, chosen)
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
        asked for: the bench leaves it unbound, and the bench's blocker tells, not a flaw
        the worker would name."""
        if getattr(request, "roles", None) is not None:
            return problems
        bound = {c.role for c in chosen}
        unbound = {r.name for r in role_decls(entry.declared)} - bound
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
            workers = []
            for slot in self._slots.values():
                if slot.held is not None:
                    workers.append(slot.held.worker)
                if slot.starting is not None:
                    workers.append(slot.starting)
                slot.held = slot.starting = None
        for worker in workers:
            _stop(worker)

    def pids(self) -> list[int]:
        """The pids of the workers alive now, one that is still starting included (it
        is a process to be waited for or ended all the same)."""
        with self._small:
            workers = []
            for slot in self._slots.values():
                if slot.held is not None:
                    workers.append(slot.held.worker)
                if slot.starting is not None:
                    workers.append(slot.starting)
            return [
                worker.pid
                for worker in workers
                if worker.alive and worker.pid is not None
            ]

    # inside

    def _find(self, ref: str):
        for plugin in plugins.find(self._folders):
            if plugin.problem is not None:
                continue
            for entry in plugin.entries:
                if entry.kind == "experiment" and f"{plugin.name}:{entry.ref}" == ref:
                    return plugin, entry
        return None

    def _core(self, entry, request) -> tuple[list[Chosen], list[dict]]:
        """The core's own check: `(chosen picks, problems)`; parameters and files first."""
        _, found = experiments.check_parameters(entry, request.values)
        parameters = [
            {
                "field": name,
                "message": _sentence(code, detail),
                "code": code,
                "detail": detail,
            }
            for name, (code, detail) in found.items()
        ]
        roles = getattr(request, "roles", None)
        decls = role_decls(entry.declared)
        if roles is None:
            offered = self._offered() if self._offered is not None else {}
            # no picks asked for: every bench channel, and the bench's blockers speak
            chosen, _ = check_roles(decls, offered, {}, endings=self._endings)
            problems = []
        else:
            offered = self._offered() if self._offered is not None else None
            if offered is None:
                offered = {
                    name: [p.channel for p in _flat(value)]
                    for name, value in roles.items()
                }
            chosen, problems = check_roles(decls, offered, roles, endings=self._endings)
        return chosen, parameters + problems

    def _ask(
        self, plugin, entry, method: str, request, chosen
    ) -> tuple[dict, dict | None]:
        """`(answer, error)`: the worker's reply, or the error that kept one from coming."""
        key = f"{plugin.name}:{entry.ref}"
        converted, _ = experiments.check_parameters(entry, request.values)
        decls = role_decls(entry.declared)
        params = _wire(converted)
        roles = roles_payload(decls, chosen)
        try:
            held = self._worker(key, plugin, entry)
        except (
            WorkerDied,
            WorkerTimeout,
            WorkerRefused,
            environments.EnvironmentProblem,
        ) as exc:
            return {}, {"type": type(exc).__name__, "message": str(exc)}
        if held.protocol < 3:  # a protocol 2 worker has no form or confirm
            return (
                {"problems": [], "layout": _fixed_layout(entry)}
                if method == "form"
                else {"lines": []}
            ), None
        with held.lock:
            try:
                answer = held.worker.request(
                    method, timeout=self._timeout, params=params, roles=roles
                )
            except RemoteError as exc:
                return {}, {"type": exc.type, "message": exc.message}
            except (WorkerTimeout, WorkerDied) as exc:
                self._drop(key, held)  # restarted by the next call
                return {}, {"type": type(exc).__name__, "message": str(exc)}
            error = answer.get("error") if isinstance(answer, dict) else None
            if isinstance(error, dict) and error.get("type") in ("Timeout", "Busy"):
                self._drop(key, held)  # the SDK gave up on a check still running in it
        return (answer if isinstance(answer, dict) else {}), None

    def _worker(self, key: str, plugin, entry) -> _Held:
        with self._small:
            if self._closed:
                raise WorkerDied("the form check is closed")
            slot = self._slots.setdefault(key, _Slot())
        with slot.lock:  # this entry only: another entry's start does not wait for it
            if self._closed:  # closed while this call waited for the entry
                raise WorkerDied("the form check is closed")
            stamp = _stamp(plugin.folder)
            held = slot.held
            if held is not None and held.worker.alive and held.stamp == stamp:
                return held
            if held is not None:  # dead, or its environment changed: a call in flight
                with self._small:  # gets an error and the next call starts anew
                    slot.held = None
                _stop(held.worker)
            with self._build_lock(plugin.folder):  # one uv sync per folder at a time
                if self._closed:  # closed while this call waited its turn
                    raise WorkerDied("the form check is closed")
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
                    raise WorkerDied("the form check is closed")
                slot.starting = worker  # `close` kills it without waiting
            try:
                hello = worker.start(self._hello_timeout)
                worker.check_declared(entry.declared, timeout=self._hello_timeout)
            except BaseException:
                _stop(worker)
                raise
            finally:
                with self._small:
                    if slot.starting is worker:
                        slot.starting = None
            held = _Held(worker, hello.protocol, stamp)
            with self._small:
                closed = self._closed
                if not closed:
                    slot.held = held
            if closed:  # closed while it started: it is nobody's worker now
                _stop(worker)
                raise WorkerDied("the form check is closed")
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

    def _keep(self, key: str, layout: Mapping) -> None:
        with self._small:
            self._slots.setdefault(key, _Slot()).layout = layout

    def _kept(self, key: str, entry) -> Mapping | None:
        """The layout to show while there are problems: the last the worker gave, else the
        manifest's fixed one, else None."""
        with self._small:
            slot = self._slots.get(key)
            kept = slot.layout if slot is not None else None
        return kept if kept is not None else _fixed_layout(entry)


def _stamp(folder: Path) -> str | None:
    """What a form worker was started on: the environment's fingerprint (which holds the
    manifest, in pyproject.toml) and the plugin's own `.py` files, so that an edited
    check, layout or confirm is used by the next call and not after an app restart."""
    base = environments._fingerprint(folder)
    if base is None:
        return None
    digest = hashlib.sha256(base.encode())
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


def _wire(converted: Mapping[str, object]) -> dict:
    """The converted parameters as the worker takes them (files are base64 text already)."""
    return dict(converted)


def _fixed_layout(entry) -> Mapping | None:
    declared = entry.declared
    if "columns" not in declared:
        return None
    return {
        "columns": list(declared.get("columns", ())),
        "plots": list(declared.get("plots", ())),
    }
