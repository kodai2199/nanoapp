"""Binding channels on a real instruments and reading what it holds, for bridge tests: the instruments
bridge shows neither roles nor readings any more, so these go to the core's own view."""

from __future__ import annotations

from typing import Any

from nanoapp_core.live.views import ReadingView, RoleView
from nanoapp_core.problems import Problem
from nanoapp_sdk.spec import RoleSpec


def bind(bridge: Any, role: str, channel: str) -> None:
    """Bind `channel` ("instrument:channel") to `role` for every experiment; the instruments
    then names it by its text."""
    held = bridge.__dict__.setdefault("_held_in_tests", {})
    held[role] = channel
    decls = [RoleSpec(name, "SourceMeter", ()) for name in held]
    failure = bridge.attempt("channels.bind_scope", "", dict(held), decls)
    assert failure is None, failure


def held(bridge: Any, channel: str) -> RoleView:
    """What the core's view says of the bound `channel`."""
    (found,) = [r for r in bridge._feed.view.roles if r.name == channel]
    return found


def reading(bridge: Any, channel: str, which: str = "voltage") -> ReadingView:
    (found,) = [r for r in held(bridge, channel).readings if r.name == which]
    return found


def refusal(bridge: Any, method: str, *args: Any) -> Problem | None:
    """Ask the core directly: None when it did it, else what it said."""
    return bridge.attempt(method, *args)
