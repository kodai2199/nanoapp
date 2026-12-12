"""What the runs modules share: the outcomes, the codes, the kinds an export takes."""

from __future__ import annotations

import logging
import re
from collections.abc import Collection
from pathlib import Path
from typing import Any

from nanoapp.bridges.context import AnyFolder, AppContext

log = logging.getLogger("nanoapp.runs")


def _nothing(*args: Any, **fields: Any) -> None:
    """What a released part calls in place of the bridge."""


# The states a record shows in the list as they are; any other counts as failed.
_OUTCOMES = ("done", "stopped", "failed", "interrupted", "running")


def outcome_of(state: str | None) -> str:
    """How a record's state shows in the list: its own word, or "failed" for one not known."""
    return state if state in _OUTCOMES else "failed"


EXPORT_KINDS = ("csv", "feather", "png")


LIST_KINDS = ("csv", "feather")


JOIN_WAIT = 5.0  # seconds a closing app waits for a job


LOG_TAIL = 5  # log lines the error's details end with


SCOPES = ("project", "all")


LATEST = 3  # the runs the Overview shows


# Words of the filter's haystack: split on spaces and on these.
_WORD = re.compile(r"[\s=,;:()\[\]]+")


# How the core's refusals of a change (`tidy.Refused.code`) are told here; any other code is kept.
_CODES = {
    "in-run": "in-run",
    "not-a-run": "not-found",
    "unreadable": "unreadable",
    "invalid-name": "invalid",
    "os": "os-error",
}


def _resolved(folder: Path) -> Path:
    try:
        return folder.resolve()
    except OSError:
        return folder


def _is_active(folder: Path, active: Collection[Path]) -> bool:
    return bool(active) and _resolved(folder) in active


def active_runs(context: AppContext) -> Collection[Path]:
    """The folders of the runs going now: a set, or `AnyFolder` when the app cannot tell which."""
    found = context.active_runs()
    if isinstance(found, AnyFolder):
        return found
    return {_resolved(Path(one)) for one in found}


def active_read(context: AppContext, going: set[Path]) -> Collection[Path]:
    """`active_runs` and what a read run said was going (`going`): a record read before the
    run ended still says so."""
    active = active_runs(context)
    if isinstance(active, AnyFolder) or not going:
        return active
    return {*active, *going}
