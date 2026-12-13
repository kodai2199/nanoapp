"""One view of the core turned into the plain data QML reads (`convert`)."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from typing import Any

from nanoapp_core.live.limits import _MAX_STEP_DELAY as STEP_DELAY_MAX
from nanoapp_core.live.views import BenchView, KeptChannel, RoleView
from nanoapp_core.problems import Problem

from nanoapp.bridges._text import in_language
from nanoapp.bridges.base import said
from nanoapp.bridges.bench.readiness import (
    _role_names,
    _can_zero,
    _needed,
    _not_safe,
    _steps,
    _todo,
    _told,
    _waiting,
)
from nanoapp.bridges.bench.words import _needs, _seconds_left, short_number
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
        "steps": [],
        "waiting": [],
        "problems": [],
        "instruments": [],
        "roles": [],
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
        "lists": {},
        "kept": [],
    }


def _field_error(problem: Problem | None) -> dict[str, Any]:
    """The problem a limit or value field shows under it; none: an empty map."""
    return _told(problem, None) if problem is not None else {}


def _file_error(limit: Any) -> Problem | None:
    """Why the core refuses a limit the FILE holds (`fromFile`), as it would a typed one."""
    if not limit.error:
        return None
    return Problem("invalid", {"reason": limit.error, "max": STEP_DELAY_MAX})


def _missing(role: RoleView) -> dict[str, Any]:
    """Why a bound channel is not usable, said; none: an empty map."""
    if not role.missing:
        return {}
    code, instrument = role.missing
    return said(Problem(code, {"instrument": instrument}))


_CANNOT_SET = {
    "no-setting": "cannot-set-no-setting",
    "not-bound": "cannot-set-not-bound",
    "busy": "cannot-set-busy",
    "not-connected": "cannot-set-not-connected",
    "no-limits": "cannot-set-no-limits",
}


def _cannot_set(role: RoleView, view: BenchView) -> dict[str, Any]:
    """Why a channel cannot be set now, said as a few words; none: an empty map."""
    why = role.cannot_set_why
    if not why:
        return {}
    if why == "not-bound" and role.missing:
        return _missing(role)
    if why not in _CANNOT_SET:
        return said(Problem("error", {"detail": why}))
    facts = {"role": role.name, "instrument": (role.channel or "").split(":")[0]}
    return said(Problem(_CANNOT_SET[why], facts), role=_role_names(view)(role.name))


def _said_or_none(problem: Problem | None) -> dict[str, Any]:
    """A problem said; none: an empty map."""
    return said(problem) if problem is not None else {}


def _output(role: RoleView, unit: str) -> dict[str, str]:
    """What the bench last set by hand on the channel, shown like a reading; the unit is
    the declaration's (none shown for a kind that declares none)."""
    value, shown = reading_parts(role.output, unit)
    return {"value": value, "unit": shown}


def _kind_label(label: Any, name: str, language: str) -> str:
    """A kind's label in the app's language, else the kind's own name."""
    return in_language(label, language) or name


def _field_label(role: RoleView, name: str, language: str) -> str:
    """The label the role's kind gives a reading or a limit, in the app's language; "" when it
    gives none (QML then uses its own words, then the name)."""
    return in_language(role.field_labels.get(name), language)


def _kept(found: tuple[float | None, str] | None) -> dict[str, str] | None:
    """What a run left a channel at, shown like a reading; None when it is not kept."""
    if found is None:
        return None
    value, unit = reading_parts(found[0], found[1])
    return {"value": value, "unit": unit}


def _role(
    role: RoleView,
    typed_limits: Mapping[tuple[str, str], tuple[str, Problem]],
    typed_set: tuple[str, Problem] | None,
    simulated: frozenset[str] = frozenset(),
    language: str = "en",
    lent: bool = False,
) -> dict[str, Any]:
    unit = role.setting.unit if role.setting is not None else ""

    def shown_value(item: Any) -> Any:
        # While a run has the bench its readings stop; what it last set (`output`, the one
        # value every surface tells) stands for the set reading
        if lent and role.output is not None and role.setting is not None:
            if item.name == role.setting.name:
                return role.output
        return item.value

    readings = []
    for item in role.readings:
        value, shown = reading_parts(shown_value(item), item.unit)
        is_set = role.setting is not None and item.name == role.setting.name
        readings.append(
            {"name": item.name, "value": value, "unit": shown, "set": is_set}
        )
    scaled = []
    for item in role.readings:
        # a channel with a setting says volts as the headline does ("0.207 V"); one with
        # nothing to set (a lock-in's reading) scales ("1.20 mV")
        value, shown = reading_parts(
            shown_value(item), item.unit, fixed_volts=role.setting is not None
        )
        scaled.append(
            {
                "name": item.name,
                "value": value,
                "unit": shown,
                "label": _field_label(role, item.name, language),
            }
        )
    stamps = [r.at for r in role.readings if r.at is not None and r.value is not None]
    limits = []
    for limit in role.limits:
        typed = typed_limits.get((role.name, limit.name))
        limits.append(
            {
                "name": limit.name,
                "unit": limit.unit,
                "label": _field_label(role, limit.name, language),
                "text": typed[0] if typed else short_number(limit.value),
                "error": _field_error(typed[1] if typed else _file_error(limit)),
                # what the core holds, which Esc brings back; a value the FILE holds that
                # the core refuses (`error` "invalid", `errorDetail` says why) is shown with
                # its error, and is not what was typed
                "good": short_number(limit.value),
                "fromFile": not typed and bool(limit.error),
            }
        )
    remaining = role.warning_remaining
    return {
        "name": role.name,
        "role": role.role or role.name,
        "index": -1 if role.index is None else role.index,
        "label": in_language(role.label, language) or role.role or role.name,
        "kind": role.kind,
        "kindLabel": _kind_label(role.kind_label, role.kind, language),
        "neededBy": list(role.needed_by),
        "channel": role.channel or "",
        "choices": [
            {
                "value": c.value,
                "instrument": c.instrument,
                "channel": c.channel or "",
                "takenBy": c.taken_by or "",
                "simulated": c.instrument in simulated,
            }
            for c in role.choices
        ],
        "missing": _missing(role),
        "limits": limits,
        "limitsState": role.limits_state,
        "accepted": role.accepted,
        "warningRemaining": -1 if remaining is None else max(0, math.ceil(remaining)),
        "readings": readings,
        "readingsSi": scaled,
        "readAt": (
            time.strftime("%H:%M:%S", time.localtime(max(stamps))) if stamps else ""
        ),
        "canSet": role.can_set,
        "cannotSetWhy": role.cannot_set_why or "",
        "setText": typed_set[0] if typed_set else "",
        "setError": _field_error(typed_set[1] if typed_set else None),
        "walking": role.walk is not None,
        "walkRemaining": _seconds_left(
            role.walk.remaining_seconds if role.walk else None
        ),
        "output": _output(role, unit),
        # a keep-only kind has no way back to zero: never away, as the core's check has it
        "away": (
            not role.keep_only and role.output is not None and role.output != role.zero
        ),
        "zero": role.zero,
        "kept": _kept(role.kept),
        "keepOnly": role.keep_only,
        "atEnds": list(role.at_ends),
        "walkTarget": (short_number(role.walk.target) if role.walk is not None else ""),
    }


def convert(
    view: BenchView,
    typed_limits: Mapping[tuple[str, str], tuple[str, Problem]],
    typed_sets: Mapping[str, tuple[str, Problem]],
    language: str = "en",
    kept: Sequence[KeptChannel] = (),
) -> dict[str, Any]:
    """Everything QML reads, as plain data, from one view of the core (`kept`: the
    channels a run left on, from `LiveBench.kept()`)."""
    known = {(i.driver, i.address) for i in view.instruments}
    simulated = frozenset(i.name for i in view.instruments if i.simulated)
    instruments = [
        {
            "name": i.name,
            "driverName": in_language(i.driver_name, language),
            "address": i.address,
            "simulated": i.simulated,
            "status": _LOOK.get(i.state, "idle"),
            "state": i.state,
            "reason": _said_or_none(i.reason),
            "identity": i.identity or "",
            "channels": list(i.channels),
            "channelKinds": _channel_kinds(i, language),
            "inUse": i.in_use,
            "problem": _said_or_none(i.problem),
            "needs": _needs(i.needs),
        }
        for i in view.instruments
    ]
    needed = _needed(view)
    optional = [r for r in view.roles if r not in needed and r.channel is None]
    return {
        "ready": view.ready,
        "todo": _todo(view),
        "steps": _steps(view),
        "waiting": [_waiting(w, view) for w in view.waiting],
        "problems": [said(p) for p in view.problems],
        "instruments": instruments,
        "roles": [
            _role(
                r, typed_limits, typed_sets.get(r.name), simulated, language, view.lent
            )
            | {
                "onlyFor": list(r.needed_by) if r in optional else [],
                "cannotSet": _cannot_set(r, view),
            }
            for r in view.roles
        ],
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
                "driverName": in_language(f.driver_name, language),
                "address": f.address,
                "description": f.description or "",
                "simulated": f.simulated,
                "known": (f.driver, f.address) in known,
            }
            for f in sorted(
                view.search.found,
                key=lambda f: (
                    in_language(f.driver_name, language).casefold(),
                    f.address,
                ),
            )
        ],
        "searched": [
            {
                "driverName": in_language(s.driver_name, language),
                "outcome": s.outcome,
                "problem": _said_or_none(s.detail),
            }
            for s in sorted(
                view.search.searched,
                key=lambda s: (
                    in_language(s.driver_name, language).casefold(),
                    s.driver,
                ),
            )
        ],
        "drivers": [
            {
                "driver": d.driver,
                "name": in_language(d.name, language),
                "simulated": d.simulated,
                "canSearch": d.can_search,
                "problem": _said_or_none(d.problem),
                "needs": _needs(d.needs),
            }
            for d in view.drivers
        ],
        "zeroing": view.zero.state == "running",
        "zeroRemaining": _seconds_left(view.zero.remaining_seconds),
        "notSafe": _not_safe(view.zero.not_safe, view),
        "canZero": _can_zero(view),
        "lent": view.lent,
        "lists": {
            item.role: _list(item, view, language) | {"order": place}
            for place, item in enumerate(view.lists)
        },
        "kept": [_kept_channel(item) for item in kept],
    }


def _channel_kinds(item: Any, language: str) -> list[dict[str, Any]]:
    """The instrument's channels, each with the kinds its driver says it plays."""
    labels = dict(item.kind_labels)
    return [
        {
            "name": name,
            "kinds": [
                {"name": kind, "label": _kind_label(labels.get(kind), kind, language)}
                for kind in kinds
            ],
        }
        for name, kinds in item.channel_kinds
    ]


def _list(item: Any, view: BenchView, language: str) -> dict[str, Any]:
    """One list role, shown as one block: its kind, how many channels the experiments ask
    for (`max` -1: no limit) and it has, and the channels it may still take."""
    used = {r.channel for r in view.roles if r.channel is not None}
    choices = []
    for instrument in view.instruments:
        for name, kinds in instrument.channel_kinds:
            value = f"{instrument.name}:{name}"
            if item.kind in kinds and value not in used:
                choices.append(
                    {
                        "value": value,
                        "instrument": instrument.name,
                        "channel": name,
                        "simulated": instrument.simulated,
                    }
                )
    for instrument in view.instruments:  # a whole instrument plays the kind itself
        if instrument.name in item.whole and instrument.name not in used:
            choices.append(
                {
                    "value": instrument.name,
                    "instrument": instrument.name,
                    "channel": "",
                    "simulated": instrument.simulated,
                }
            )
    return {
        "kind": item.kind,
        "kindLabel": _kind_label(item.kind_label, item.kind, language),
        "label": in_language(item.label, language) or item.role,
        "min": item.min,
        "max": -1 if item.max is None else item.max,
        "neededBy": list(item.needed_by),
        "count": item.count,
        "choices": choices,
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
