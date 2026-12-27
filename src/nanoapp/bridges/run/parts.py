"""What the parts of the Run bridge share."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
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
