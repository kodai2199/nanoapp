"""What the screen says about being ready: the roles needed, the steps, the first thing to do, what is not safe."""

from __future__ import annotations

from typing import Any

from nanoapp_core.live.views import BenchView, RoleView

from nanoapp.bridges.base import coded
from nanoapp_core.numbers import reading_parts

_ROLE_WAITS = ("no-limits", "limits-incomplete", "missing", "not-safe", "short")


_INSTRUMENT_WAITS = ("not-connected", "connecting")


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


def _waiting(item: Any) -> dict[str, str]:
    """One reason the bench is not ready: the role and the instrument it is about, if any."""
    role = item.detail if item.code in _ROLE_WAITS else ""
    instrument = item.instrument or (
        item.detail if item.code in _INSTRUMENT_WAITS else ""
    )
    return {"code": item.code, "role": role, "instrument": instrument}


def _back(role: str, view: BenchView | None) -> bool:
    """Whether the instrument of `role`'s channel is connected again."""
    if not role or view is None:
        return False
    connected = {i.name for i in view.instruments if i.state == "connected"}
    return any(
        _owner(r) in connected for r in view.roles if r.name == role and r.channel
    )


def _reason(text: object) -> dict[str, Any]:
    """`reason`, and its `reasonCode` and `reasonFacts` when the core coded it (a worker's)."""
    said = coded(text, "reason")
    return said if said["reasonCode"] else {"reason": said["reason"]}


def _not_safe(items: Any, view: BenchView | None = None) -> list[dict[str, Any]]:
    """A channel that could not be made safe; `value` is what it was left at, when known.

    `back`: its instrument is connected again (the view says), so a zero can clear it. An
    entry with no role ("close-still-running", "close-failed") is about the whole bench.
    """
    found = []
    for n in items:
        value, unit = ("", "") if n.value is None else reading_parts(n.value, n.unit)
        found.append(
            {
                "role": n.role,
                "channel": n.channel,
                **_reason(n.reason),
                "value": value,
                "unit": unit,
                "detail": "",
                "back": _back(n.role, view),
            }
        )
    return found


def _problem(code: str, detail: Any) -> dict[str, Any]:
    """A problem of the bench: its `code` and `detail` words; the last of them may carry a code
    of its own (`reasonCode`, `reasonFacts`: a worker's), for the screen to word."""
    detail = list(detail)
    found: dict[str, Any] = {"code": code, "detail": detail}
    said = _reason(detail[-1] if detail else "")
    found.update({k: v for k, v in said.items() if k != "reason"})
    return found


def _failed_entry(text: str, reason: str = "close-failed") -> dict[str, Any]:
    """The `notSafe` entry of a zero or close that raised or did not finish: nothing is known."""
    return {
        "role": "",
        "channel": "",
        **_reason(reason),
        "value": "",
        "unit": "",
        "detail": text,
        "back": False,
    }


def _channels_text(entries: list[dict[str, Any]]) -> str:
    """The channels (or, when none is known, the failure) of `notSafe` entries, as one text."""
    parts = []
    for entry in entries:
        if entry["role"]:
            parts.append(f"{entry['role']} {entry['channel']}".strip())
        elif entry["detail"]:
            parts.append(entry["detail"])
        else:
            parts.append(entry["reason"])  # "close-still-running": the screen words it
    return ", ".join(parts)
