"""The base of the bridges: one signal for failures, as a code and a detail, never a sentence."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

from nanoapp_core.datafolder import SettingsDamaged
from PySide6.QtCore import QObject, Signal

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


class Bridge(QObject):
    """A QObject the QML talks to. ``failed(code, detail)`` is how a slot says it did not work."""

    failed = Signal(str, str)

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._context = context

    def _fail(self, code: str, detail: str = "") -> None:
        self.failed.emit(code, detail)

    def _os_failed(self, error: OSError) -> None:
        """Report an OSError: ``not-writable`` for a refusal of the system, else ``os-error``."""
        code = "not-writable" if isinstance(error, PermissionError) else "os-error"
        self._fail(code, reason(error))
