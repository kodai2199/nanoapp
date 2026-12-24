"""What the runs modules share: the outcomes, the codes."""

from __future__ import annotations

import logging
import re
from collections.abc import Collection
from pathlib import Path
from typing import Any

from nanoapp_core.record import is_recording
from nanoapp_core.store import resolved

from nanoapp.bridges.context import AnyFolder, AppContext

log = logging.getLogger("nanoapp.runs")


def _nothing(*args: Any, **fields: Any) -> None:
    """What a released part calls in place of the bridge."""


# The states a record shows in the list as they are; any other counts as failed.
_OUTCOMES = ("done", "stopped", "failed", "interrupted", "running")


def outcome_of(state: str | None) -> str:
    """How a record's state shows in the list: its own word, or "failed" for one not known."""
    return state if state in _OUTCOMES else "failed"


JOIN_WAIT = 5.0  # seconds a closing app waits for a job


LOG_TAIL = 5  # log lines the error's details end with


SCOPES = ("project", "all")


LATEST = 3  # the runs the Overview shows


# Words of the filter's haystack: split on spaces and on these.
_WORD = re.compile(r"[\s=,;:()\[\]]+")


def _is_active(folder: Path, active: Collection[Path]) -> bool:
    """Whether a run is going in `folder`: one of ours, or one another process records."""
    return (bool(active) and resolved(folder) in active) or is_recording(folder)


def active_runs(context: AppContext) -> Collection[Path]:
    """The folders of the runs going now: a set, or `AnyFolder` when the app cannot tell which."""
    found = context.active_runs()
    if isinstance(found, AnyFolder):
        return found
    return {resolved(Path(one)) for one in found}


def active_read(context: AppContext, going: set[Path]) -> Collection[Path]:
    """`active_runs` and what a read run said was going (`going`): a record read before the
    run ended still says so."""
    active = active_runs(context)
    if isinstance(active, AnyFolder) or not going:
        return active
    return {*active, *going}
