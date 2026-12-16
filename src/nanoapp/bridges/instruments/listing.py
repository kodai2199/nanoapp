"""The instruments of the instruments as the bridge keeps them: since when each is in its state, and
which names this PC's instruments have had (for the next free name)."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

from nanoapp_core.live.views import InstrumentsView

from nanoapp.bridges.context import AppContext

_WALL_CLOCK = (
    time.time
)  # the context's default clock; `seconds` swaps it for the monotonic one


def _monotonic() -> float:
    return time.monotonic()


class Listing:
    """Owns the instruments' `since` (instrument: (state, when seen)) and the names this PC's
    instruments had, lower-cased. `shown` reads the instruments QML holds."""

    def __init__(
        self, context: AppContext, shown: Callable[[], list[dict[str, Any]]]
    ) -> None:
        self._context = context
        self._shown = shown
        self._since: dict[str, tuple[str, float]] = {}
        self._known_names: set[str] = set()

    @property
    def since(self) -> Mapping[str, tuple[str, float]]:
        """Instrument: (state, when first seen in it), read-only."""
        return MappingProxyType(self._since)

    def seconds(self) -> float:
        """Monotonic seconds: only differences are shown, and a change of the wall clock must not move them.
        A clock injected into the context (tests) is used as it is; the context's default, the wall
        clock, is replaced by the monotonic one."""
        clock = self._context.clock
        return float(_monotonic() if clock is _WALL_CLOCK else clock())

    def see(self, instruments: list[dict[str, Any]]) -> None:
        """Give each instrument `since`: when this bridge first saw it in its present state
        (and remember its name)."""
        now = self.seconds()
        seen: dict[str, tuple[str, float]] = {}
        for item in instruments:
            state, when = self._since.get(item["name"], (None, now))
            if state != item["state"]:
                when = now
            seen[item["name"]] = (item["state"], when)
            item["since"] = when
        self._since = seen
        self._known_names |= {i["name"].casefold() for i in instruments}

    def learn(self, names: set[str]) -> None:
        """Names the instruments file of this PC has (read when the instruments open)."""
        self._known_names |= names

    def renamed(self, name: str) -> None:
        """`name` stays an alias."""
        self._known_names.add(name.casefold())

    def suggest(self, driver: str, view: InstrumentsView | None) -> str:
        """The first free name for an instrument of `driver`: smu1, smu2, ... or instrument1.

        Free means no instrument of this PC has it or has had it as an alias, those hidden
        because they are simulated included (read when the instruments opened).
        """
        taken = self._known_names | {i["name"].casefold() for i in self._shown()}
        source = False
        if view is not None:
            source = any(
                d.driver == driver and "SourceMeter" in d.kinds for d in view.drivers
            )
        stem = "smu" if source else "instrument"
        number = 1
        while f"{stem}{number}".casefold() in taken:
            number += 1
        return f"{stem}{number}"

    def clear(self) -> None:
        self._since.clear()
        self._known_names.clear()

    def release(self) -> None:
        """Cut the callback into the bridge."""
        self._shown = list
