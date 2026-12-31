"""What the screen says about being ready: the roles needed, the steps, the first thing to do, what is not safe."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from nanoapp_core.live.views import InstrumentsView, RoleView

from nanoapp_core.numbers import reading_parts
from nanoapp_core.problems import LANGUAGES, Problem
from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import said

# a reason the instruments are not ready, said as a few words for the header: the entry of a code the header
# says otherwise than the code's own (the others are said as they are)
_WAITING = {
    "not-connected": "waiting-not-connected",
    "missing": "waiting-missing",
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


def _can_zero(view: InstrumentsView) -> bool:
    """Whether zero can act on some bound channel: its instrument is connected, or connecting (the
    zero waits for it). A keep-only kind counts only while it is above the floor it was set from."""
    states = ("connected", "connecting", "preparing")
    reached = {i.name for i in view.instruments if i.state in states}
    return any(
        _owner(role) in reached
        for role in view.roles
        if role.channel and (not role.keep_only or role.floored)
    )


def _waiting_now(view: InstrumentsView) -> list[Problem]:
    """What keeps the instruments from being ready: the instruments not connected, and what a zero or a run
    says. Roles belong to the experiments, so none is asked here."""
    skip = {"no-channel", "missing", "no-limits", "limits-incomplete"}
    skip |= {"not-connected", "connecting"}
    found = [w for w in view.waiting if w.code not in skip]
    for item in view.instruments:
        if item.state in ("connecting", "preparing"):
            found.append(Problem("connecting", {"instrument": item.name}))
        elif item.state != "connected":
            found.append(Problem("not-connected", {"instrument": item.name}))
    return found


def _todo(view: InstrumentsView) -> dict[str, str]:
    """What to do next on the instruments: a code, and the instrument it is about ("" when none)."""
    if not view.instruments:
        return {"code": "add-instrument", "name": ""}
    if any(i.state in ("connecting", "preparing") for i in view.instruments):
        return {"code": "", "name": ""}
    for item in view.instruments:
        if item.state != "connected":
            return {"code": "connect", "name": item.name}
    return {"code": "experiments" if not _waiting_now(view) else "", "name": ""}


def _role_names(view: InstrumentsView | None) -> Callable[[str], dict[str, str]]:
    """What the screen calls a role, in every language: its label ("Gate"), with the place of a
    list's channel ("Sources 2"); a list's own label; else the role's name, a place made readable."""
    roles = {r.name: r for r in view.roles} if view is not None else {}
    lists: dict[str, Any] = {}

    def named(role: str) -> dict[str, str]:
        names = {}
        for language in LANGUAGES:
            if role in roles:
                found = roles[role]
                label = say(found.label, language) or found.role or found.name
                names[language] = (
                    label if found.index is None else f"{label} {found.index + 1}"
                )
            elif role in lists:
                names[language] = say(lists[role].label, language) or role
            elif place := re.fullmatch(r"(.+)\[(\d+)\]", role):
                base = place[1][:1].upper() + place[1][1:]
                names[language] = f"{base} {int(place[2]) + 1}"
            else:
                names[language] = role
        return names

    return named


def _waiting(item: Problem, view: InstrumentsView | None) -> dict[str, Any]:
    """One reason the instruments are not ready, said for the header; its code and facts stay the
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
        shown["min"] = next((1 for one in () if one), 1)
    spoken = said(Problem(_WAITING.get(item.code, item.code), item.facts), **shown)
    return spoken | {"code": item.code}


def _back(role: str, view: InstrumentsView | None) -> bool:
    """Whether the instrument of `role`'s channel is connected again."""
    if not role or view is None:
        return False
    connected = {i.name for i in view.instruments if i.state == "connected"}
    return any(
        _owner(r) in connected for r in view.roles if r.name == role and r.channel
    )


def _unsafe(item: Any, view: InstrumentsView | None) -> Problem:
    """Why a channel could not be made safe, as the screen says it: with the channel's role
    and, for a lost instrument, where it was left."""
    reason = (
        item.reason
        if isinstance(item.reason, Problem)
        else Problem("error", {"detail": str(item.reason)})
    )
    if not item.role:
        return reason
    if reason.code == "lost" and item.value is None:  # no level to name
        facts = {"instrument": item.channel.split(":")[0], "role": item.role}
        reason = Problem("lost-unknown", facts)
    if reason.code == "lost-unknown":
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


def _not_safe(items: Any, view: InstrumentsView | None = None) -> list[dict[str, Any]]:
    """A channel could not be made safe; `value` is what it was left at, when known.

    `back`: the instrument is connected again (the view says), so a zero will clear it. An
    entry with no role ("close-still-running", "close-failed") is about the whole instruments.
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


def _told(problem: Problem, view: InstrumentsView | None) -> dict[str, Any]:
    """A refusal of the core as the instruments screen says it: a role in the screen's words, and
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


def _connected_entries(view: InstrumentsView | None) -> list[dict[str, Any]]:
    """An entry per channel of the connected instruments, for a close that could not say which
    it left: only their names are read."""
    return [
        {"role": "", "channel": f"{item.name}:{channel}"}
        for item in (view.instruments if view is not None else ())
        if item.state in ("connected", "not responding")
        for channel in item.channels
    ]


def _leave_said(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """What a leave that left channels unsafe tells: the channels, or, with none known, why."""
    channels = [
        f"{entry['role']} {entry['channel']}".strip()
        for entry in entries
        if entry["role"] or entry["channel"]
    ]
    if channels:
        return said(Problem("close-unconfirmed", {"channels": channels}))
    return entries[0]["problem"]
