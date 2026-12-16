"""What the instruments say went wrong that the core's view does not: an open that failed and an
unexpected failure of the bridge itself, shown together with the view's own problems."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nanoapp_core.problems import Problem

from nanoapp.bridges.base import said
from nanoapp.bridges.instruments.relay import _nothing
from nanoapp.bridges.context import log


class Problems:
    """Owns the open failure, the unexpected failures (of a slot, until the instruments change, and
    of one conversion, until the next works) and the view's own problems; `show` is told the
    whole list when a part of it changes by itself."""

    def __init__(self, show: Callable[[list[dict[str, Any]]], None]) -> None:
        self._show = show
        self._open_error = ""
        self._internal_slot = (
            ""  # an unexpected failure of a slot, until the instruments change
        )
        self._internal_view = ""  # one conversion, until the next works
        self._view_problems: list[dict[str, Any]] = []  # the view's own, before ours

    def current(self) -> list[dict[str, Any]]:
        """Ours, then the view's."""
        extra = []
        if self._open_error:
            extra.append(said(Problem("open-failed", {"detail": self._open_error})))
        internal = self._internal_slot or self._internal_view
        if internal:
            extra.append(said(Problem("internal", {"detail": internal})))
        return extra + self._view_problems

    def of_view(self, problems: list[dict[str, Any]]) -> None:
        """The view's own problems (shown by the caller, with the rest)."""
        self._view_problems = problems

    def view_ok(self) -> None:
        """A conversion worked: its failure is over."""
        self._internal_view = ""

    def open_failed(self, text: str) -> None:
        self._open_error = text
        self._show(self.current())

    def clear_open(self) -> None:
        """A new try at opening: the old failure is not shown any more."""
        if self._open_error:
            self._open_error = ""
            self._show(self.current())

    def internal(self, where: str, error: BaseException, view: bool = False) -> None:
        """An unexpected failure: written to the log with its traceback, shown as a problem;
        the bridge goes on with what it showed last."""
        log.error("Instruments %s failed: %s", where, error, exc_info=error)
        text = f"{type(error).__name__}: {error}"
        if view:
            self._internal_view = text
        else:
            self._internal_slot = text
        self._show(self.current())

    def clear(self) -> None:
        """Nothing is shown any more: the unexpected failures are over."""
        self._internal_view = ""
        self._internal_slot = ""

    def release(self) -> None:
        """Cut the callback into the bridge."""
        self._show = _nothing
