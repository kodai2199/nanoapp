"""What the parts of the Run bridge share: a part that is released drops the callables it was given."""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from dataclasses import dataclass
from types import FunctionType, MethodType
from typing import Any

from nanoapp_core.runsnapshot import RunSnapshot

FINAL = ("done", "stopped", "failed")
# What the screen reads while no run is shown: an empty snapshot, with the keys `_shape` adds.
IDLE: dict[str, Any] = {
    **json.loads(RunSnapshot().to_json()),
    "name": "",
    "outcome": "",
    "errorFacts": [],
}


@dataclass(frozen=True)
class Face:
    """What the parts read of the bridge's own state, in one place: `publish(**changes)` sets
    state properties, `get(name)` reads one, `language()` is the app's, `clock()` the elapsed
    time's, `is_shut()` says the bridge was shut down. A part takes the ones it needs."""

    publish: Callable[..., None]
    get: Callable[[str], Any]
    language: Callable[[], str]
    clock: Callable[[], float]
    is_shut: Callable[[], bool]


def nothing(*args: Any, **kwargs: Any) -> None:
    """What a released part calls in place of the bridge's callables."""


def yes() -> bool:
    """What a released part's `is_shut` says."""
    return True


def drop_callbacks(part: object) -> None:
    """Replace the functions, bound methods and partials a part holds by `nothing` (its `is_shut`
    by `yes`), so that the bridge it was built with is freed by reference counting once released
    and the part does no more."""
    for name, value in list(vars(part).items()):
        if isinstance(value, (FunctionType, MethodType, functools.partial)):
            setattr(part, name, yes if name == "_is_shut" else nothing)


def cut(signal: Any, slot: Any = None) -> None:
    """Disconnect `slot` from `signal` (every slot when none is given); no error when it was not
    connected."""
    try:
        signal.disconnect() if slot is None else signal.disconnect(slot)
    except RuntimeError, TypeError:  # not connected
        pass
