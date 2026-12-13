"""The bridge kit: state properties, guarded actions, background launches, and the domain bridge.

A bridge says it did not do something with ``refusedProblem(action, problem)``: the problem as the
catalog says it, never a sentence built in the bridge. ``state`` makes a property that notifies by itself, ``action``
guards a slot and ``launch`` runs work off the GUI thread, the latest launch of a key winning.

A `Domain` is the one way state reaches the screen: ``snapshot`` (a versioned map built by one method and
diffed in Python), ``act(name, args)`` (one slot for every action, declared with ``@acts``) and ``events``
(each action's end, done or refused). Streaming feeds stay separate signals.
"""

from __future__ import annotations

import copy
import functools
import logging
import re
import threading
import time
import weakref
from collections.abc import Callable, Mapping
from typing import Any, NoReturn

from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.errors import ProblemError, Refused
from nanoapp_core.plugins import environment_problem
from nanoapp_core.problems import CODES as CATALOG
from nanoapp_core.problems import LANGUAGES, Problem, short, words
from nanoapp_core.sources import SourceError
from PySide6.QtCore import Property, QObject, Qt, Signal, Slot

from nanoapp.bridges.context import AppContext

CODES = (
    "empty-name",
    "exists",
    "not-found",
    "not-writable",
    "no-trash",
    "count-changed",
    "invalid",
    "separator",
    "os-error",
    "project-open",
    "in-run",
)


log = logging.getLogger(__name__)


def one_line(text: object) -> str:
    """``text`` on one line: runs of white space become one space."""
    return " ".join(str(text).split())


def coded(text: object, key: str = "problem") -> dict[str, Any]:
    """`{key, keyCode, keyFacts}` for a core sentence that may carry a stable code and its facts
    (`plugins.Coded`): the sentence stays for what reads text, the QML words the code in its own
    language and falls back to the sentence for a text without one."""
    facts = getattr(text, "facts", None)
    return {
        key: str(text or ""),
        f"{key}Code": getattr(text, "code", "") or "",
        f"{key}Facts": dict(facts) if isinstance(facts, dict) else {},
    }


def reason(error: OSError) -> str:
    """The system's reason for ``error``."""
    return error.strerror or str(error)


def said(problem: Problem, **shown: Any) -> dict[str, Any]:
    """A problem as QML reads it: ``{"code", "facts", "words", "short"}``, the words in every
    language (`problems.words`) and a few words of them for a card (`problems.short`). QML shows ``words[language]`` and never builds a sentence from the facts;
    the code and the facts are for its logic (which button, which field).

    ``shown`` replaces facts in the words only (the facts stay the core's): the name a screen
    gives a role, as ``{"en": ..., "it": ...}``, where the core knew only its binding name; a
    list role's ``name[0]`` is said as its place, "Name 1", where `shown` gives no other.
    """
    role = problem.facts.get("role")
    if "role" not in shown and isinstance(role, str):
        if place := re.fullmatch(r"(.+)\[(\d+)\]", role):
            # a list role's channel is its place, never brackets: "Sources 1"
            name = f"{place[1][:1].upper()}{place[1][1:]} {int(place[2]) + 1}"
            shown = {**shown, "role": dict.fromkeys(LANGUAGES, name)}
    spoken = Problem(problem.code, {**problem.facts, **shown}) if shown else problem
    return {
        "code": problem.code,
        "facts": {
            name: value.to_json() if isinstance(value, Problem) else value
            for name, value in problem.to_json()[
                "facts"
            ].items()  # plain maps and lists
        },
        "words": words(spoken),
        "short": short(spoken),
    }


def source_problem(error: SourceError) -> Problem:
    """What a plugin source that could not be added, updated or removed says in the catalog:
    its code and, where the sentence is about the plugin, which; else the core's detail."""
    if error.code in ("exists", "not-found"):
        return Problem(error.code, {"what": "plugin"})
    return Problem(error.code, {"detail": one_line(error.detail)})


def told(code: str, facts: Mapping[str, Any]) -> dict[str, Any]:
    """A problem a record or a log line kept as `code` and `facts`, said as `said` does; `{}` for a
    code the catalog lacks (a record of another version), so the screen shows the sentence the
    record keeps beside it. A lost instrument's cause is kept as `reasonCode` and `reasonFacts`
    and said inside its sentence, in the language of the screen."""
    if code not in CATALOG:
        return {}
    facts = dict(facts)
    if code == "stopped-answering" and facts.get("reasonCode") in CATALOG:
        facts["reason"] = Problem(
            facts["reasonCode"], facts.get("reasonFacts") or {}
        ).to_json()
    return said(Problem(code, facts))


def told_line(key: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """The problem a log line carries, said (`told`): `{}` for a line that tells none."""
    if key == "run-error":
        return told(str(args.get("code") or ""), args.get("facts") or {})
    if key in ("stopped-answering", "not-declared"):
        return told(key, args)
    if key == "not-safe":
        return told(str(args.get("problemCode") or ""), args.get("problemFacts") or {})
    return {}


def problem_of(error: BaseException, args: tuple = (), action: str = "") -> Problem:
    """The `Problem` an exception is told as; the one place it is decided.

    A ``Refused`` or a core error that carries one keeps it; a refusal of the system
    (``not-writable``), another OSError (``os-error``) and a ``ValueError`` (``invalid``, the
    first text argument as ``value``) have theirs; a core error that still says a ``code`` and a
    ``detail`` (a ``SourceError``, ``UpdateError``, a tidy ``Refused``) keeps them; a ``Refused``
    that is only a sentence is that sentence (``error``); anything else is ``internal`` and
    logged.
    """
    if isinstance(error, (Refused, ProblemError)) and error.problem is not None:
        return error.problem
    if isinstance(error, EnvironmentProblem):
        return environment_problem(error)
    if isinstance(error, SourceError):
        return source_problem(error)
    if isinstance(error, Refused):
        return Problem("error", {"detail": one_line(error)})
    if isinstance(error, OSError):
        code = "not-writable" if isinstance(error, PermissionError) else "os-error"
        return Problem(code, {"reason": reason(error)})
    code = getattr(error, "code", None)
    if isinstance(code, str) and code and not isinstance(error, ValueError):
        return Problem(code, {"detail": one_line(getattr(error, "detail", ""))})
    if isinstance(error, ValueError):
        return Problem(
            "invalid-value",
            {"value": args[0] if args and isinstance(args[0], str) else ""},
        )
    log.error("Bridge %s failed: %s", action, error, exc_info=error)
    return Problem("internal", {"detail": one_line(error)})


def refuse(code: str, **facts: Any) -> NoReturn:
    """Say, from inside an action, that it did not work: `refusedProblem(action, said)` (the
    catalog says `code` with the named `facts`)."""
    raise Refused(Problem(code, facts))


def action(
    name: str, *types: Any, result: Any = None, nothing: Any = None
) -> Callable[[Callable], Callable]:
    """A slot for QML whose exception becomes ``refusedProblem(name, problem)``.

    ``types`` and ``result`` are the slot's signature; ``nothing`` is what a refused call
    returns. The one guard of the bridges: no exception leaves an action.
    """

    def wrap(method: Callable) -> Callable:
        @functools.wraps(method)
        def run(self: Bridge, *args: Any) -> Any:
            try:
                return method(self, *args)
            except Exception as error:
                self._tell_refused(name, said(problem_of(error, args, name)))
            return nothing

        slot = Slot(*types, result=result) if result is not None else Slot(*types)
        return slot(run)

    return wrap


class _State:
    """What ``state(type, default)`` returns until the class is made."""

    def __init__(self, kind: Any, default: Any) -> None:
        self.kind = kind
        self.default = default


def state(kind: Any, default: Any) -> Any:
    """A property QML reads that notifies (``<name>Changed``) when assigned a new value."""
    return _State(kind, default)


def _state_property(name: str, state_: _State, notify: Signal) -> Property:
    def read(self: Bridge) -> Any:
        return self._values[name]

    return Property(state_.kind, read, notify=notify)


class _Kit(type(QObject)):  # type: ignore[misc]
    """Turns each ``state(...)`` of a class into a Qt Property and its notify signal, and collects
    the methods marked ``@acts``."""

    def __new__(mcs, name: str, bases: tuple, space: dict, **options: Any) -> type:
        states = {}
        verbs = {}
        for base in bases:
            states.update(getattr(base, "_states", {}))
            verbs.update(getattr(base, "_acts", {}))
        for key, value in list(space.items()):
            if hasattr(value, "_act_name"):
                verbs[value._act_name] = value
            if isinstance(value, _State):
                states[key] = value
                notify = space[f"{key}Changed"] = Signal()
                space[key] = _state_property(key, value, notify)
        space["_states"] = states
        space["_acts"] = verbs
        return super().__new__(mcs, name, bases, space, **options)


class _Launch:
    """One piece of work off the GUI thread; its result is plain data."""

    def __init__(self, key: str, stamp: int, work: Callable[[], Any]) -> None:
        self.key = key
        self.stamp = stamp
        self.work: Callable[[], Any] = work
        self.outcome: Any = None
        self.error: BaseException | None = None
        self.thread: threading.Thread | None = None


def _nothing() -> None:
    return None


def _run_launch(relay: weakref.ref, job: _Launch) -> None:
    """The thread's body: the work, then the result to the GUI thread (never the bridge itself)."""
    try:
        job.outcome = job.work()
    except BaseException as error:  # told on the GUI thread
        job.error = error
    finally:
        job.work = _nothing  # the thread must not keep what the work captured alive
    bridge = relay()
    if bridge is not None:
        try:
            bridge._landed.emit(job)
        except RuntimeError:  # the bridge is gone
            pass


class Bridge(QObject, metaclass=_Kit):
    """A QObject the QML talks to.

    ``refusedProblem(action, problem)`` is how an action says it did not work: the problem said
    from the catalog (`said`).
    """

    refusedProblem = Signal(str, "QVariantMap")
    _landed = Signal(object)

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._values = {
            key: copy.copy(one.default) for key, one in self._states.items()
        }
        self._stamps: dict[str, int] = {}
        # a launch -> what lands it; held here, never by the thread, which must not keep the bridge
        self._flying: dict[_Launch, tuple[Any, Any]] = {}
        self._landed.connect(self._land, Qt.ConnectionType.QueuedConnection)
        self._ties: list[tuple[Any, str, Any]] = []

    def __setattr__(self, name: str, value: Any) -> None:
        if name in self._states:
            self.assign(**{name: value})
        else:
            super().__setattr__(name, value)

    def assign(self, **changes: Any) -> None:
        """Assign several states, each notifying once if it changed, after all are in place:
        a slot that reads several never sees half of a change."""
        changed = [key for key, value in changes.items() if self._values[key] != value]
        for key in changed:
            self._values[key] = changes[key]
        for key in changed:
            getattr(self, f"{key}Changed").emit()

    def renew(self, name: str, value: Any) -> None:
        """Assign a state and notify even if it compares equal: what it holds changed in place."""
        self._values[name] = value
        getattr(self, f"{name}Changed").emit()

    def launch(
        self,
        key: str,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        failed: Callable[[BaseException], None] | None = None,
    ) -> None:
        """Run ``work`` off the GUI thread; then ``done(outcome)`` or ``failed(error)`` on it.

        The latest launch of a ``key`` wins: an older one's result is dropped. Without
        ``failed`` an error is told as ``refusedProblem(key, problem)``.
        """
        stamp = self._stamps[key] = self._stamps.get(key, 0) + 1
        job = _Launch(key, stamp, work)
        self._flying[job] = (done, failed)
        job.thread = threading.Thread(
            target=_run_launch,
            args=(weakref.ref(self), job),
            name=f"nanoapp-run-{key}",
            daemon=True,
        )
        job.thread.start()

    def drop_launches(self, *keys: str) -> None:
        """Forget what is in flight under ``keys`` (any key if none): no result lands."""
        for key in keys or list(self._stamps):
            self._stamps[key] = self._stamps.get(key, 0) + 1

    def release_launches(self) -> None:
        """For a closing bridge: nothing in flight lands, and nothing it would call is held
        (the bridge then dies by reference counting, on the GUI thread)."""
        self.drop_launches()
        self._flying.clear()

    def tie(self, owner: Any, name: str, value: Any, released: Any) -> None:
        """Set ``owner.name`` to ``value`` now, and to ``released`` when the bridge is released."""
        setattr(owner, name, value)
        self._ties.append((owner, name, released))

    def release(self) -> None:
        """For a closing bridge: nothing in flight lands, and what `tie` set is set back."""
        self.release_launches()
        for owner, name, released in self._ties:
            setattr(owner, name, released)
        self._ties.clear()

    def _tell_refused(self, name: str, problem: dict[str, Any]) -> None:
        """Say an action did not work; a `Domain` says it on ``events`` instead."""
        self.refusedProblem.emit(name, problem)

    def launching(self, key: str | None = None) -> bool:
        """Whether a launch (of ``key``, or any) has not landed yet."""
        return any(key in (None, job.key) for job in self._flying)

    def join_launches(self, seconds: float) -> list[str]:
        """Wait up to ``seconds`` in all for what is in flight (a closing bridge); the keys
        still running after it."""
        end = time.monotonic() + seconds
        for job in list(self._flying):
            if job.thread is not None:
                job.thread.join(max(0.0, end - time.monotonic()))
                if not job.thread.is_alive():
                    self._flying.pop(
                        job, None
                    )  # over: its landing is no longer waited for
        return sorted(
            {job.key for job in self._flying if job.thread and job.thread.is_alive()}
        )

    @Slot(object)
    def _land(self, job: _Launch) -> None:
        done, failed = self._flying.pop(job, (None, None))
        if job.stamp != self._stamps.get(job.key):
            return
        try:
            if job.error is None:
                assert done is not None
                done(job.outcome)
            elif failed is not None:
                failed(job.error)
            else:
                raise job.error
        except (
            Exception
        ) as error:  # a slot's exception is only printed: tell the window
            self._tell_refused(job.key, said(problem_of(error, (), job.key)))


def acts(name: str) -> Callable[[Callable], Callable]:
    """Mark a `Domain` method as the action ``name`` for ``act``. It takes the QML map's keys as
    keywords, and returns a map for the event's ``detail`` (any other return stays with Python callers)."""

    def mark(method: Callable) -> Callable:
        method._act_name = name  # type: ignore[attr-defined]
        return method

    return mark


class Domain(Bridge):
    """A bridge QML reads as one ``snapshot`` and drives with ``act``.

    ``snapshot`` is a map of ``version`` and what `_build` returns; `publish` builds it again and
    changes it (version up, one ``snapshotChanged``) only when something differs. ``act(name, args)``
    runs the method marked ``@acts(name)`` with the args as keywords, publishes, and tells ``events``
    `{action, ok, detail}` or `{action, ok, problem}` (a problem said by the catalog); it
    returns that same event, for the caller that needs the answer in place. A subclass calls
    `publish` at the end of its ``__init__`` and whenever what it shows may have changed.
    """

    snapshotChanged = Signal()
    events = Signal("QVariantMap")

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(context, parent)
        self._shown: dict[str, Any] = {"version": 0}

    def _build(self) -> dict[str, Any]:
        raise NotImplementedError

    def _get_snapshot(self) -> dict[str, Any]:
        return self._shown

    snapshot = Property("QVariantMap", _get_snapshot, notify=snapshotChanged)

    def publish(self) -> None:
        """Build the snapshot again; tell QML only if it differs."""
        built = self._build()
        if built == {k: v for k, v in self._shown.items() if k != "version"}:
            return
        self._shown = {"version": self._shown["version"] + 1, **built}
        self.snapshotChanged.emit()

    @Slot(str, "QVariantMap", result="QVariantMap")
    def act(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        method = self._acts.get(name)
        try:
            if method is None:
                refuse("internal", detail=f"no action {name}")
            made = method(self, **args)
            event: dict[str, Any] = {
                "action": name,
                "ok": True,
                "detail": made if isinstance(made, dict) else {},
            }
        except Exception as error:
            event = {
                "action": name,
                "ok": False,
                "problem": said(problem_of(error, tuple(args.values()), name)),
            }
        self.publish()
        self.events.emit(event)
        return event

    def _tell_refused(self, name: str, problem: dict[str, Any]) -> None:
        self.events.emit({"action": name, "ok": False, "problem": problem})
