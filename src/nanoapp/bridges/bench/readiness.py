"""What the screen says about being ready: the roles needed, the steps, the first thing to do, what is not safe."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from nanoapp_core.live.views import BenchView, RoleView

from nanoapp_core.numbers import reading_parts
from nanoapp_core.problems import LANGUAGES, Problem
from nanoapp.bridges._text import in_language
from nanoapp.bridges.base import said

# a reason the bench is not ready, said as a few words for the header: the entry of each code
_WAITING = {
    "no-instrument": "waiting-no-instrument",
    "no-channel": "waiting-no-channel",
    "not-connected": "waiting-not-connected",
    "connecting": "waiting-connecting",
    "missing": "waiting-missing",
    "no-limits": "waiting-no-limits",
    "limits-incomplete": "waiting-limits-incomplete",
    "not-safe": "waiting-not-safe",
    "short": "waiting-short",
    "zeroing": "waiting-zeroing",
    "paused": "waiting-paused",
    "in-run": "waiting-in-run",
}


def _owner(role: RoleView) -> str:
    """The instrument a bound role's channel is on ("" when unbound)."""
    if role.channel is None:
        return ""
    return next(
        (c.instrument for c in role.choices if c.value == role.channel),
        role.channel.split(":")[0],
    )


def _can_zero(view: BenchView) -> bool:
    """Whether some bound channel is on an instrument connected (so zero can act); a keep-only
    kind is never zeroed, so it does not count."""
    connected = {i.name for i in view.instruments if i.state == "connected"}
    return any(
        _owner(role) in connected
        for role in view.roles
        if role.channel and not role.keep_only
    )


def _bound_ok(role: RoleView) -> bool:
    return role.channel is not None and role.missing is None


def _limits_ok(role: RoleView) -> bool:
    return role.accepted or role.limits_state in ("set", "not-needed")


def _needed(view: BenchView) -> tuple[RoleView, ...]:
    """The roles the next step looks at: those of the experiments with every role bound.

    A role only an unfinished experiment needs waits until that experiment is chosen; if no
    experiment is finished (or none declared) every role counts. A list role with no
    channel yet counts only when the experiments ask for one (its `min`)."""
    asks = {item.role: item.min for item in view.lists}
    roles = tuple(
        r
        for r in view.roles
        if not (r.index is None and r.channel is None and not asks.get(r.name, 1))
    )
    names = {name for role in roles for name in role.needed_by}
    done = {
        name
        for name in names
        if all(_bound_ok(r) for r in roles if name in r.needed_by)
    }
    if not done:
        return roles
    return tuple(r for r in roles if done.intersection(r.needed_by))


def _steps(view: BenchView) -> list[dict[str, Any]]:
    """The set-up in three steps, each done or not, from the view's facts."""
    used = [i for i in view.instruments if i.in_use]
    instruments = bool(view.instruments) and all(i.state == "connected" for i in used)
    needed = _needed(view)
    roles = bool(view.roles) and all(_bound_ok(r) for r in needed)
    limits = roles and all(_limits_ok(r) for r in needed)
    return [
        {"name": "instruments", "done": instruments},
        {"name": "roles", "done": roles},
        {"name": "limits", "done": limits},
    ]


def _todo(view: BenchView) -> dict[str, str]:
    """What to do next on the bench: a code, and the instrument or role it is about ("" when none)."""
    if not view.instruments:
        return {"code": "add-instrument", "name": ""}
    needed = _needed(view)
    for role in needed:
        if not _bound_ok(role):
            return {"code": "choose-channel", "name": role.name}
    if not view.roles:
        return {"code": "choose-channel", "name": ""}
    used = [i for i in view.instruments if i.in_use]
    if any(i.state in ("connecting", "preparing") for i in used):
        return {"code": "", "name": ""}
    for item in used:
        if item.state != "connected":
            return {"code": "connect", "name": item.name}
    for role in needed:
        if not _limits_ok(role):
            return {"code": "set-limits", "name": role.name}
    return {"code": "experiments" if view.ready else "", "name": ""}


def _role_names(view: BenchView | None) -> Callable[[str], dict[str, str]]:
    """What the screen calls a role, in every language: its label ("Gate"), with the place of a
    list's channel ("Sources 2"); a list's own label; else the role's name, a place made readable."""
    roles = {r.name: r for r in view.roles} if view is not None else {}
    lists = {item.role: item for item in view.lists} if view is not None else {}

    def named(role: str) -> dict[str, str]:
        names = {}
        for language in LANGUAGES:
            if role in roles:
                found = roles[role]
                label = in_language(found.label, language) or found.role or found.name
                names[language] = (
                    label if found.index is None else f"{label} {found.index + 1}"
                )
            elif role in lists:
                names[language] = in_language(lists[role].label, language) or role
            elif place := re.fullmatch(r"(.+)\[(\d+)\]", role):
                base = place[1][:1].upper() + place[1][1:]
                names[language] = f"{base} {int(place[2]) + 1}"
            else:
                names[language] = role
        return names

    return named


def _waiting(item: Problem, view: BenchView | None) -> dict[str, Any]:
    """One reason the bench is not ready, said for the header; its code and facts stay the
    core's, for the logic of the header."""
    named = _role_names(view)
    shown: dict[str, Any] = {}
    if "role" in item.facts:
        shown["role"] = named(item.facts["role"])
    if item.code == "missing":
        role = next(
            (r for r in view.roles if r.name == item.facts["role"]) if view else (),
            None,
        )
        kind, instrument = (
            role.missing
            if role is not None and role.missing
            else ("not-on-this-pc", item.facts["instrument"])
        )
        shown["why"] = Problem(kind, {"instrument": instrument}).to_json()
    if item.code == "short" and view is not None:
        shown["min"] = next(
            (one.min for one in view.lists if one.role == item.facts["role"]), 1
        )
    spoken = said(Problem(_WAITING[item.code], item.facts), **shown)
    return spoken | {"code": item.code}


def _back(role: str, view: BenchView | None) -> bool:
    """Whether the instrument of `role`'s channel is connected again."""
    if not role or view is None:
        return False
    connected = {i.name for i in view.instruments if i.state == "connected"}
    return any(
        _owner(r) in connected for r in view.roles if r.name == role and r.channel
    )


def _unsafe(item: Any, view: BenchView | None) -> Problem:
    """Why a channel could not be made safe, as the screen says it: with the channel's role
    and, for a lost instrument, where it was left."""
    reason = (
        item.reason
        if isinstance(item.reason, Problem)
        else Problem("error", {"detail": str(item.reason)})
    )
    if not item.role:
        return reason
    if reason.code == "lost":
        value, unit = (
            ("", "") if item.value is None else reading_parts(item.value, item.unit)
        )
        return Problem(
            "lost-at",
            {
                "instrument": item.channel.split(":")[0],
                "role": item.role,
                "value": value,
                "unit": unit,
            },
        )
    if reason.code == "zero-late":
        return Problem("zero-late", {"role": item.role})
    return Problem(
        "not-brought-to-zero", {"role": item.role, "reason": reason.to_json()}
    )


def _not_safe(items: Any, view: BenchView | None = None) -> list[dict[str, Any]]:
    """A channel could not be made safe; `value` is what it was left at, when known.

    `back`: the instrument is connected again (the view says), so a zero will clear it. An
    entry with no role ("close-still-running", "close-failed") is about the whole bench.
    """
    named = _role_names(view)
    found = []
    for n in items:
        value, unit = ("", "") if n.value is None else reading_parts(n.value, n.unit)
        found.append(
            {
                "role": n.role,
                "channel": n.channel,
                "problem": said(
                    _unsafe(n, view), **({"role": named(n.role)} if n.role else {})
                ),
                "value": value,
                "unit": unit,
                "back": _back(n.role, view),
            }
        )
    return found


def _told(problem: Problem, view: BenchView | None) -> dict[str, Any]:
    """A refusal of the core as the bench screen says it: a role in the screen's words, and
    "bring outputs to zero first" without the value (the field beside it has that)."""
    shown: dict[str, Any] = {}
    if isinstance(problem.facts.get("role"), str):
        shown["role"] = _role_names(view)(problem.facts["role"])
    if problem.code == "output-not-zero":
        shown["value"] = None
    return said(problem, **shown)


def _failed_entry(problem: Problem) -> dict[str, Any]:
    """The `notSafe` entry of a zero or close that raised or did not finish: nothing is known."""
    return {
        "role": "",
        "channel": "",
        "problem": said(problem),
        "value": "",
        "unit": "",
        "back": False,
    }


def _leave_said(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """What a leave that left channels unsafe tells: the channels, or, with none known, why."""
    channels = [
        f"{entry['role']} {entry['channel']}".strip()
        for entry in entries
        if entry["role"]
    ]
    if channels:
        return said(Problem("close-unconfirmed", {"channels": channels}))
    return entries[0]["problem"]
