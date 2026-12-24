"""One view of the core turned into the plain data QML reads (`convert`)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from nanoapp_core.live.limits import _MAX_STEP_DELAY
from nanoapp_core.live.views import InstrumentsView, KeptChannel, LimitView, RoleView
from nanoapp_core.problems import Problem

from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import said
from nanoapp.bridges.instruments.readiness import (
    _can_zero,
    _not_safe,
    _told,
    _waiting_now,
    _todo,
    _waiting,
)
from nanoapp.bridges.instruments.words import (
    _needs,
    _seconds_left,
    short_number,
    si_number,
    si_step,
    si_unit,
)
from nanoapp_core.numbers import reading_parts

_LOOK = {
    "connected": "ok",
    "preparing": "busy",
    "connecting": "busy",
    "not reachable": "bad",
    "not responding": "bad",
}


def _empty() -> dict[str, Any]:
    return {
        "ready": False,
        "todo": {"code": "", "name": ""},
        "waiting": [],
        "problems": [],
        "instruments": [],
        "statusItems": [],
        "searching": False,
        "found": [],
        "searched": [],
        "drivers": [],
        "zeroing": False,
        "zeroRemaining": -1,
        "notSafe": [],
        "canZero": False,
        "lent": False,
        "noLimits": {},
        "suggestions": [],
        "kept": [],
        "readings": {},
        "held": [],
    }


def _driver_said(problem: Problem | None) -> dict[str, Any]:
    """A driver's problem as the Instruments page says it: an old SDK is one short sentence,
    the lines to copy are in Settings > Plugins."""
    if problem is not None and problem.code == "sdk-old":
        problem = Problem("sdk-old-elsewhere")
    return said(problem)


def _kind_label(label: Any, name: str, language: str) -> str:
    """A kind's label in the app's language, else the kind's own name."""
    return say(label, language) or name


def convert(
    view: InstrumentsView,
    typed_limits: Mapping[tuple[str, str], tuple[str, Problem]],
    language: str = "en",
    kept: Sequence[KeptChannel] = (),
    typed_sets: Mapping[str, tuple[str, Problem]] | None = None,
) -> dict[str, Any]:
    """Everything QML reads, as plain data, from one view of the core (`kept`: the
    channels a run left on, from `LiveInstruments.kept()`; `typed_sets`: the values refused
    when set by hand, which their fields keep showing)."""
    known = {(i.driver, i.address) for i in view.instruments}
    waiting = _waiting_now(view)
    instruments = [
        {
            "name": i.name,
            "driverName": say(i.driver_name, language),
            "address": i.address,
            "simulated": i.simulated,
            "status": _LOOK.get(i.state, "idle"),
            "state": i.state,
            "reason": said(i.reason),
            "identity": i.identity or "",
            "channels": list(i.channels),
            "channelKinds": _channel_kinds(
                i, language, typed_limits, typed_sets or {}, view.lent
            ),
            "wiredTo": dict(i.wired_to),
            "limits": {k: dict(v) for k, v in i.limits},
            "inUse": i.in_use,
            "problem": _driver_said(i.problem),
            "needs": _needs(i.needs),
        }
        for i in view.instruments
    ]
    return {
        "ready": bool(view.instruments) and not waiting,
        "todo": _todo(view),
        "waiting": [_waiting(w, view) for w in waiting],
        "problems": [said(p) for p in view.problems],
        "instruments": instruments,
        "statusItems": [
            {
                "name": i["name"],
                "status": i["status"],
                "state": i["state"],
                "simulated": i["simulated"],
            }
            for i in instruments
            if i["inUse"]
        ],
        "searching": view.search.searching,
        "found": [
            {
                "driver": f.driver,
                "driverName": say(f.driver_name, language),
                "address": f.address,
                "description": f.description or "",
                "simulated": f.simulated,
                "known": (f.driver, f.address) in known,
            }
            for f in sorted(
                view.search.found,
                key=lambda f: (
                    say(f.driver_name, language).casefold(),
                    f.address,
                ),
            )
        ],
        "searched": [
            {
                "driver": s.driver,
                "driverName": say(s.driver_name, language),
                "outcome": s.outcome,
                "problem": said(s.detail),
            }
            for s in sorted(
                view.search.searched,
                key=lambda s: (
                    say(s.driver_name, language).casefold(),
                    s.driver,
                ),
            )
        ],
        "drivers": [
            {
                "driver": d.driver,
                "name": say(d.name, language),
                "simulated": d.simulated,
                "canSearch": d.can_search,
                "problem": _driver_said(d.problem),
                "needs": _needs(d.needs),
            }
            for d in view.drivers
        ],
        "zeroing": view.zero.state == "running",
        "zeroRemaining": _seconds_left(view.zero.remaining_seconds),
        "notSafe": _not_safe(view.zero.not_safe, view),
        "canZero": _can_zero(view),
        "lent": view.lent,
        "readings": {
            r.channel or r.name: _readings(r, language, view.lent) for r in view.roles
        },
        "held": [_held(r, view, language) for r in view.roles if r.channel],
        "noLimits": {
            r.name: {
                "accepted": r.accepted,
                "remaining": _seconds_left(r.warning_remaining),
            }
            for r in view.roles
            if r.limits_state in ("none", "incomplete")
        },
        "suggestions": list(view.suggestions),
        "kept": [_kept_channel(item) for item in kept],
    }


def _kept(found: tuple[float | None, str] | None) -> dict[str, str] | None:
    """What a run left a channel at, shown like a reading; None when it is not kept."""
    if found is None:
        return None
    value, unit = reading_parts(found[0], found[1])
    return {"value": value, "unit": unit}


def _held(role: RoleView, view: InstrumentsView, language: str) -> dict[str, Any]:
    """A channel the instruments hold: the label it is wired to ("" none), whether the instruments set it
    away from zero (a keep-only kind has no way back, so never away) and the level it set."""
    label = next(
        (
            wired
            for i in view.instruments
            for channel, wired in i.wired_to
            if channel and f"{i.name}:{channel}" == role.channel
        ),
        "",
    )
    unit = role.setting.unit if role.setting is not None else ""
    value, shown = reading_parts(role.output, unit)
    return {
        "channel": role.channel,
        "label": label,
        "away": not role.keep_only
        and role.output is not None
        and role.output != role.zero,
        "output": {"value": value, "unit": shown},
        "accepted": role.accepted,
        "kept": _kept(role.kept),
        "keepOnly": role.keep_only,
        "zeroFloor": _floor(role),
        "walking": role.walk is not None,
        "walkTarget": short_number(role.walk.target) if role.walk is not None else "",
        "walkRemaining": _seconds_left(
            role.walk.remaining_seconds if role.walk else None
        ),
    }


def _floor(role: RoleView) -> dict[str, str]:
    """Where "All outputs to 0 V" stops a channel that only keeps and cannot be 0 (the SINE OUT's
    4 mV, its kind's zero), as `{value, unit}`; empty for any other channel."""
    if not role.keep_only or role.zero == 0 or role.setting is None:
        return {}
    step = si_step(role.zero, None, role.setting.unit)
    return {
        "value": si_number(role.zero, step),
        "unit": si_unit(role.setting.unit, step),
    }


def _readings(role: RoleView, language: str, lent: bool) -> list[dict[str, Any]]:
    """What a channel reads now, for the page of a run: the kind's word for each reading
    (`label`, "" for none), its number and unit, and whether it is the one set. While a run has
    the instruments its readings stop and the last level it set stands for the set one."""
    found = []
    for item in role.readings:
        is_set = role.setting is not None and item.name == role.setting.name
        shown = (
            role.output if lent and is_set and role.output is not None else item.value
        )
        value, unit = reading_parts(shown, item.unit, fixed_volts=is_set)
        label = say(role.field_labels.get(item.name), language)
        found.append({"label": label, "value": value, "unit": unit, "set": is_set})
    return found


def _channel_kinds(
    item: Any,
    language: str,
    typed: Mapping[tuple[str, str], tuple[str, Problem]],
    typed_sets: Mapping[str, tuple[str, Problem]],
    lent: bool,
) -> list[dict[str, Any]]:
    """The instrument's channels: the kinds its driver says each plays, what it is wired to
    and the limits it may carry (`typed`: a refused text, which its field keeps showing)."""
    labels = dict(item.kind_labels)
    wired = dict(item.wired_to)
    declared = dict(item.channel_limits)
    units = dict(item.channel_settings)
    return [
        {
            "name": name,
            **_settable(item, name, units, typed_sets, lent),
            "kinds": [
                {"name": kind, "label": _kind_label(labels.get(kind), kind, language)}
                for kind in kinds
            ],
            "wiredTo": wired.get(name, ""),
            "limits": [
                _limit(f"{item.name}:{name}", limit, typed, language)
                for limit in declared.get(name, ())
            ],
            "switches": [
                {
                    "name": one.name,
                    "label": say(one.label, language),
                    "help": say(one.help, language),
                    "on": one.value,
                }
                for one in item.switches
                if one.channel == name
            ],
        }
        for name, kinds in item.channel_kinds
    ]


def _settable(
    item: Any,
    name: str,
    units: Mapping[str, str],
    typed: Mapping[str, tuple[str, Problem]],
    lent: bool,
) -> dict[str, Any]:
    """What a channel's row needs to set it by hand: whether it can be (`settable`) and the
    unit of its value, the refused text and why it was refused, and why the controls are off
    now (a run has the instruments, or the instrument is not connected)."""
    refused = typed.get(f"{item.name}:{name}")
    why = (
        Problem("in-run")
        if lent
        else Problem("not-connected", {"instrument": item.name})
        if item.state != "connected"
        else None
    )
    return {
        "settable": name in units,
        "setUnit": units.get(name, ""),
        "setText": refused[0] if refused else "",
        "setError": _told(refused[1], None) if refused else {},
        "cannotSet": said(why) if why else {},
    }


def _limit(
    key: str,
    limit: LimitView,
    typed: Mapping[tuple[str, str], tuple[str, Problem]],
    language: str,
) -> dict[str, Any]:
    """One limit field of a channel: its value, what is used when empty, and why a text was
    refused. Number and unit carry an SI prefix when small ("1" with "µA", not "0.000001" "A")."""
    step = si_step(limit.value, limit.default, limit.unit)
    refused = typed.get((key, limit.name))
    problem = refused[1] if refused else None
    if problem is None and limit.error:
        problem = Problem("invalid", {"reason": limit.error, "max": _MAX_STEP_DELAY})
    return {
        "name": limit.name,
        "unit": si_unit(limit.unit, step),
        "label": say(limit.label, language),
        "text": refused[0] if refused else si_number(limit.value, step),
        "defaultText": si_number(limit.default, step),
        "good": si_number(limit.value, step),
        "error": _told(problem, None) if problem is not None else {},
        "hint": _told(Problem("no-direct-edges"), None)
        if limit.name == "max_edge" and limit.value is None
        else {},
        "fromFile": not refused and bool(limit.error),
    }


def _kept_channel(item: KeptChannel) -> dict[str, str]:
    """One channel a run left on, for the question asked when leaving."""
    value, unit = reading_parts(item.value, item.unit)
    return {
        "instrument": item.instrument,
        "channel": item.channel or "",
        "role": item.role,
        "value": value,
        "unit": unit,
        "run": item.run,
    }
