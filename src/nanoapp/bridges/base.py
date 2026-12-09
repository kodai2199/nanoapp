"""The bridge kit: state properties, guarded actions, background launches, one `refused` signal.

A bridge says it did not do something with ``refused(action, code, detail)``: a code and a
detail, never a sentence. ``state`` makes a property that notifies by itself, ``action``
guards a slot and ``launch`` runs work off the GUI thread, the latest launch of a key winning.
"""

from __future__ import annotations

import copy
import functools
import logging
import threading
import time
import weakref
from collections.abc import Callable
from typing import Any, NoReturn

from nanoapp_core.datafolder import SettingsDamaged
from nanoapp_core.errors import Refused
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
    "damaged-user-settings",
)


log = logging.getLogger(__name__)


def one_line(text: object) -> str:
    """``text`` on one line: runs of white space become one space."""
    return " ".join(str(text).split())


def reason(error: OSError) -> str:
    """The system's reason for ``error``."""
    return error.strerror or str(error)


def guarded(nothing: Any = None) -> Callable:
    """Wrap a slot so no exception leaves it: it fails once and returns ``nothing``.

    A ``ValueError`` (a NUL in a path, say) is ``invalid``; the detail is the first text
    argument. An OSError is ``not-writable`` or ``os-error``; a damaged settings is that.
    """

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Bridge, *args: Any) -> Any:
            try:
                return slot(self, *args)
            except SettingsDamaged as error:
                self._fail("damaged-user-settings", str(error.path))
            except OSError as error:
                self._os_failed(error)
            except ValueError:
                first = args[0] if args and isinstance(args[0], str) else ""
                self._fail("invalid", first)
            return nothing

        return run

    return wrap


def refusal(
    error: BaseException, args: tuple = (), action: str = ""
) -> tuple[str, str]:
    """The ``(code, detail)`` an exception is told as; the one place it is decided.

    A ``Refused`` with a code keeps it; a damaged settings, a refusal of the system
    (``not-writable``), another OSError (``os-error``) and a ``ValueError`` (``invalid``, the
    first text argument as detail) have theirs; any other exception that carries a text ``code``
    and a ``detail`` (a core's ``SourceError``, ``UpdateError``) keeps them; anything else is
    ``internal`` and logged.
    """
    if isinstance(error, Refused) and error.code:
        detail = error.detail
        return error.code, detail if isinstance(detail, str) else one_line(detail)
    if isinstance(error, SettingsDamaged):
        return "damaged-user-settings", str(error.path)
    if isinstance(error, OSError):
        code = "not-writable" if isinstance(error, PermissionError) else "os-error"
        return code, reason(error)
    code = getattr(error, "code", None)
    if isinstance(code, str) and code and not isinstance(error, ValueError):
        return code, one_line(getattr(error, "detail", ""))
    if isinstance(error, ValueError):
        return "invalid", args[0] if args and isinstance(args[0], str) else ""
    log.error("Bridge %s failed: %s", action, error, exc_info=error)
    return "internal", one_line(error)


def refuse(code: str, detail: str = "") -> NoReturn:
    """Say, from inside an action, that it did not work: ``refused(action, code, detail)``."""
    raise Refused(code, code, detail)


def action(
    name: str, *types: Any, result: Any = None, nothing: Any = None
) -> Callable[[Callable], Callable]:
    """A slot for QML whose exception becomes ``refused(name, code, detail)``.

    ``types`` and ``result`` are the slot's signature; ``nothing`` is what a refused call
    returns. The one guard of the bridges: no exception leaves an action.
    """

    def wrap(method: Callable) -> Callable:
        @functools.wraps(method)
        def run(self: Bridge, *args: Any) -> Any:
            try:
                return method(self, *args)
            except Exception as error:
                self.refused.emit(name, *refusal(error, args, name))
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
    """Turns each ``state(...)`` of a class into a Qt Property and its notify signal."""

    def __new__(mcs, name: str, bases: tuple, space: dict, **options: Any) -> type:
        states = {}
        for base in bases:
            states.update(getattr(base, "_states", {}))
        for key, value in list(space.items()):
            if isinstance(value, _State):
                states[key] = value
                notify = space[f"{key}Changed"] = Signal()
                space[key] = _state_property(key, value, notify)
        space["_states"] = states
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

    ``refused(action, code, detail)`` is how an action says it did not work.
    """

    refused = Signal(str, str, str)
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

    def __setattr__(self, name: str, value: Any) -> None:
        if name in self._states:
            self.update(**{name: value})
        else:
            super().__setattr__(name, value)

    def update(self, **changes: Any) -> None:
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
        ``failed`` an error is told as ``refused(key, code, detail)``.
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
            self.refused.emit(job.key, *refusal(error, (), job.key))

    def _fail(self, code: str, detail: str = "") -> None:
        self.refused.emit("", code, detail)

    def _os_failed(self, error: OSError) -> None:
        """Report an OSError: ``not-writable`` for a refusal of the system, else ``os-error``."""
        code = "not-writable" if isinstance(error, PermissionError) else "os-error"
        self._fail(code, reason(error))
