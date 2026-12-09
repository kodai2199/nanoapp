"""The bench bridge: the live bench of the open project, shown to QML as plain lists and maps.

One `LiveBench` lives while a project is open. Everything that can wait (finding the plugins,
opening, closing) runs on a thread of this bridge; the core calls `on_change` from its own
threads, and that is forwarded to the GUI thread by a queued signal, where the view is read,
converted, compared with what QML holds and only what changed is announced. Numbers are
formatted here, by `format_reading` and `short_number`. A refusal of the core is the signal
`refused(action, code, detail)`, except those a field shows in place (`setLimit`, `setValue`).
"""

from __future__ import annotations

import functools
import math
import os
import re
import signal
import threading
import time
import weakref
from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from nanoapp_core import bench as bench_module
from nanoapp_core import plugins as plugins_module
from nanoapp_core.live import _MAX_STEP_DELAY as STEP_DELAY_MAX
from nanoapp_core.live import BenchView, HeldChannel, LiveBench, RoleView
from nanoapp_core.errors import BenchRefused
from nanoapp_core.settings import instruments_path, plugin_folders
from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges._text import in_language
from nanoapp.bridges._hub import RunHub
from nanoapp.bridges.base import Bridge, reason
from nanoapp.bridges.context import AppContext, _no_runs, log
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell

DASH = "–"
COUNTDOWN_MS = 250  # how often `warningRemaining` is read again while a warning is open
ZERO_POLL = 0.02  # how often the wait for a zero looks at the view
RUN_WAIT = 10.0  # longest quitting the app waits for a run still going (then it is abandoned by force)
REST_FROM = 0.02  # a refresh for a change of the core that takes longer (seconds) is followed by a rest
CLOSE_WAIT = 90.0  # how long a close, or quitting, waits for a job of this bridge (the core's own bound is 60)

_PREFIXES = {
    -15: "f",
    -12: "p",
    -9: "n",
    -6: "µ",
    -3: "m",
    0: "",
    3: "k",
    6: "M",
    9: "G",
}
_LOOK = {
    "connected": "ok",
    "preparing": "busy",
    "connecting": "busy",
    "not reachable": "bad",
    "not responding": "bad",
}
_BASE_UNITS = {"V", "A", "Ohm", "Ω", "W", "S", "Hz", "s", "F", "H", "C", "J"}
_WALL_CLOCK = (
    time.time
)  # the context's default clock; `_seconds` swaps it for the monotonic one


def _monotonic() -> float:
    return time.monotonic()


_URL_END = re.compile(r" \((\S+://\S+)\)$")
_ROLE_WAITS = ("no-limits", "limits-incomplete", "missing", "not-safe", "short")
_INSTRUMENT_WAITS = ("not-connected", "connecting")


def _finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _prefixed(unit: str) -> bool:
    """A unit that carries its SI prefix already ("mV", "nA"): it is not scaled again."""
    return len(unit) > 1 and unit[0] in "fpnµumkMG" and unit[1:] in _BASE_UNITS


def format_reading(
    value: float | None, unit: str, fixed_volts: bool = True
) -> tuple[str, str]:
    """``(number, unit)`` as a person reads a reading; the decimal mark is always a point.

    Volts are fixed, three decimals ("0.100"), unless `fixed_volts` is off (then they scale
    like anything else: "1.20 mV"); anything else is engineering notation with
    three significant digits and an SI prefix from f to G on the unit ("48.3", "nA"); an
    exact zero is "0". A missing or not finite value is a dash with the plain unit. A unit
    that has a prefix already ("mV") keeps it and the number is not scaled.
    """
    if not _finite(value):
        return DASH, unit
    assert value is not None
    if unit == "V" and fixed_volts:
        text = f"{value:.3f}"
        return ("0.000" if float(text) == 0 else text), unit
    if value == 0:
        return "0", unit
    number = Decimal(repr(float(value)))
    # round to three significant digits first, so 999.5e-9 becomes 1.00e-6, not "1000" n
    rounded = number.quantize(
        Decimal(1).scaleb(number.adjusted() - 2), rounding=ROUND_HALF_UP
    )
    if _prefixed(unit):
        return format(rounded, "f"), unit
    project = max(-15, min(9, rounded.adjusted() // 3 * 3)) if unit else 0
    scaled = rounded.scaleb(-project)
    text = format(scaled.quantize(Decimal(1).scaleb(scaled.adjusted() - 2)), "f")
    return text, _PREFIXES[project] + unit


def short_number(value: float | None) -> str:
    """The shortest text that reads back to the same number ("25", "0.01"); "" for none.

    No exponent between 1e-9 and 1e9 ("0.00001", not "1e-05").
    """
    if not _finite(value):
        return ""
    text = repr(float(value))  # type: ignore[arg-type]
    if "e" in text and 1e-9 <= abs(value) < 1e9:  # type: ignore[operator]
        text = format(Decimal(text), "f")
    return text[:-2] if text.endswith(".0") else text


def _detail(detail: object) -> str:
    if detail is None:
        return ""
    if isinstance(detail, float):
        return short_number(detail) or str(detail)
    if isinstance(detail, (tuple, list)):
        return " ".join(_detail(part) for part in detail)
    return str(detail)


def _held_parts(detail: object) -> list[Any]:
    """The detail of the refusal `held` as `[role, channel, value, unit]`: the screen words it."""
    role, channel, value, unit = (list(detail) + [None] * 4)[:4]  # type: ignore[call-overload]
    number = float(value) if _finite(value) else None
    return [str(role or ""), str(channel or ""), number, str(unit or "")]


def _needs(texts: Any) -> list[dict[str, str]]:
    """What a plugin says must be installed, as `{name, why, url}` maps.

    The core words each item "name: why (url)"; the parts are taken apart here, so that
    QML never parses words. A url is a parenthesised address with a scheme at the very end.
    """
    found = []
    for text in texts:
        url = _URL_END.search(text)
        if url is not None:
            text = text[: url.start()]
        name, _, why = text.partition(": ")
        found.append({"name": name, "why": why, "url": url.group(1) if url else ""})
    return found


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
        "held": [],
    }


def _output(role: RoleView, unit: str) -> dict[str, str]:
    """What the bench last set by hand on the channel, shown like a reading; the unit is
    the declaration's (none shown for a kind that declares none)."""
    value, shown = format_reading(role.output, unit)
    return {"value": value, "unit": shown}


def _kind_label(label: Any, name: str, language: str) -> str:
    """A kind's label in the app's language, else the kind's own name."""
    return in_language(label, language) or name


def _field_label(role: RoleView, name: str, language: str) -> str:
    """The label the role's kind gives a reading or a limit, in the app's language; "" when it
    gives none (QML then uses its own words, then the name)."""
    return in_language(role.field_labels.get(name), language)


def _held(found: tuple[float | None, str] | None) -> dict[str, str] | None:
    """What a run left a channel at, shown like a reading; None when it is not held."""
    if found is None:
        return None
    value, unit = format_reading(found[0], found[1])
    return {"value": value, "unit": unit}


def _seconds_left(seconds: float | None) -> int:
    """Whole seconds an estimate says are left, rounded up; -1 when there is none."""
    return -1 if seconds is None else max(0, math.ceil(seconds - 1e-9))


def _role(
    role: RoleView,
    typed_limits: dict[tuple[str, str], tuple[str, str]],
    typed_set: tuple[str, str] | None,
    simulated: frozenset[str] = frozenset(),
    language: str = "en",
) -> dict[str, Any]:
    unit = role.setting.unit if role.setting is not None else ""
    readings = []
    for item in role.readings:
        value, shown = format_reading(item.value, item.unit)
        is_set = role.setting is not None and item.name == role.setting.name
        readings.append(
            {"name": item.name, "value": value, "unit": shown, "set": is_set}
        )
    scaled = []
    for item in role.readings:
        value, shown = format_reading(item.value, item.unit, fixed_volts=False)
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
                "error": typed[1] if typed else ("invalid" if limit.error else ""),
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
        "missingCode": role.missing[0] if role.missing else "",
        "missingInstrument": role.missing[1] if role.missing else "",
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
        "setError": typed_set[1] if typed_set else "",
        "walking": role.walk is not None,
        "walkRemaining": _seconds_left(
            role.walk.remaining_seconds if role.walk else None
        ),
        "output": _output(role, unit),
        # a hold-only kind has no way back to zero: never away, as the core's check has it
        "away": (
            not role.hold_only and role.output is not None and role.output != role.zero
        ),
        "zero": role.zero,
        "held": _held(role.held),
        "holdOnly": role.hold_only,
        "endings": list(role.endings),
        "walkTarget": (short_number(role.walk.target) if role.walk is not None else ""),
    }


def convert(
    view: BenchView,
    typed_limits: dict[tuple[str, str], tuple[str, str]],
    typed_sets: dict[str, tuple[str, str]],
    language: str = "en",
    held: Sequence[HeldChannel] = (),
) -> dict[str, Any]:
    """Everything QML reads, as plain data, from one view of the core (`held`: the
    channels a run left held, from `LiveBench.held()`)."""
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
            "reason": i.reason or "",
            "identity": i.identity or "",
            "channels": list(i.channels),
            "channelKinds": _channel_kinds(i, language),
            "inUse": i.in_use,
            "problem": i.problem or "",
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
        "waiting": [_waiting(w) for w in view.waiting],
        "problems": [{"code": p.code, "detail": list(p.detail)} for p in view.problems],
        "instruments": instruments,
        "roles": [
            _role(r, typed_limits, typed_sets.get(r.name), simulated, language)
            | {"onlyFor": list(r.needed_by) if r in optional else []}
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
                "detail": s.detail,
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
                "problem": d.problem or "",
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
        "held": [_held_channel(item) for item in held],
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


def _held_channel(item: HeldChannel) -> dict[str, str]:
    """One channel a run left held, for the question asked when leaving."""
    value, unit = format_reading(item.value, item.unit)
    return {
        "instrument": item.instrument,
        "channel": item.channel or "",
        "role": item.role,
        "value": value,
        "unit": unit,
        "run": item.run,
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
    """Whether some bound channel is on an instrument connected (so zero can act); a hold-only
    kind is never zeroed, so it does not count."""
    connected = {i.name for i in view.instruments if i.state == "connected"}
    return any(
        _owner(role) in connected
        for role in view.roles
        if role.channel and not role.hold_only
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


def _not_safe(items: Any, view: BenchView | None = None) -> list[dict[str, Any]]:
    """A channel that could not be made safe; `value` is what it was left at, when known.

    `back`: its instrument is connected again (the view says), so a zero can clear it. An
    entry with no role ("close-still-running", "close-failed") is about the whole bench.
    """
    found = []
    for n in items:
        value, unit = ("", "") if n.value is None else format_reading(n.value, n.unit)
        found.append(
            {
                "role": n.role,
                "channel": n.channel,
                "reason": n.reason,
                "value": value,
                "unit": unit,
                "detail": "",
                "back": _back(n.role, view),
            }
        )
    return found


def _failed_entry(text: str, reason: str = "close-failed") -> dict[str, Any]:
    """The `notSafe` entry of a zero or close that raised or did not finish: nothing is known."""
    return {
        "role": "",
        "channel": "",
        "reason": reason,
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


def _file_names(path: Any) -> set[str]:
    """Every name and alias in this PC's instruments file, lower-cased (nothing on any failure)."""
    try:
        items = bench_module.load_instruments(path)
    except OSError, bench_module.BenchError:
        return set()
    names = set()
    for name, item in items.items():
        names.add(name.casefold())
        names.update(alias.casefold() for alias in item.aliases)
    return names


def _safely(nothing: Any = None) -> Callable:
    """Wrap a slot so nothing unexpected leaves it: it is logged, shown in `problems`, and
    the slot returns ``nothing``."""

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Bench, *args: Any) -> Any:
            try:
                return slot(self, *args)
            except Exception as error:
                self._internal_error(slot.__name__, error)
            return nothing

        return run

    return wrap


def _end_workers(live: Any) -> None:
    """Last resort: end the worker processes `live` reports (the app is quitting)."""
    try:
        pids = list(live.pids())
    except Exception:
        return
    for pid in pids:
        try:
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
    log.warning("Bench workers ended by pid at quit: %s", pids)


class _Job:
    """One thing the bridge does off the GUI thread: opening or closing a live bench.

    A job can be abandoned while it runs (a person left before the open ended): its result is
    then not delivered and a bench it opened is closed by its own thread.
    """

    def __init__(
        self, kind: str, key: tuple | None, work: Callable[[_Job], Any]
    ) -> None:
        self.kind = kind
        self.key = key
        self.work = work
        self.gen = 0
        self.live: Any = None  # the live bench, as soon as there is one
        self.names: set[str] = set()  # the names of this PC's instruments file
        self.outcome: Any = None
        self.error: BaseException | None = None
        self.lock = threading.Lock()
        self.done = False
        self.abandoned = False
        self.thread = threading.Thread(
            target=self.run, name=f"nanoapp-bench-{kind}", daemon=True
        )
        self.on_done: Callable[[_Job], None] = lambda job: None

    def run(self) -> None:
        try:
            self.outcome = self.work(self)
        except BaseException as error:  # reported on the GUI thread
            self.error = error
        finally:
            self.work = (
                _nothing  # the thread must not be what keeps the work's captures alive
            )
        with self.lock:
            self.done = True
            abandoned = self.abandoned
        on_done, self.on_done = self.on_done, _nothing
        if not abandoned:
            on_done(self)
        elif self.kind == "open" and self.error is None and self.outcome is not None:
            try:
                self.outcome.close()
            except Exception:
                log.exception("An abandoned bench did not close")

    def abandon(self) -> bool:
        """Give the job up; False when it has ended already (its result is on its way)."""
        with self.lock:
            if self.done:
                return False
            self.abandoned = True
            return True


def _nothing(*args: Any) -> None:
    """What a job holds once it has ended: no closure, no bridge."""


class _Notifier:
    """What the threads of the core and of the jobs hold: a way to the GUI thread, never the bridge.

    A PySide wrapper is destroyed on the thread that drops its last reference, and a QObject must go on the
    GUI thread. So nothing a worker thread holds may own the bridge: this holds the relay, which the bridge
    parents (the bridge's children are kept by C++, so a reference taken for an instant here is never the
    last one), and only weakly.
    """

    def __init__(self, relay: _Relay) -> None:
        self._relay = weakref.ref(relay)

    def core_changed(self, gen: int) -> None:
        relay = self._relay()
        if relay is None:
            return
        try:
            relay.want_core(gen)
        except RuntimeError:  # the bridge is gone
            pass

    def job_finished(self, job: Any) -> None:
        relay = self._relay()
        if relay is None:
            return
        try:
            relay.job_finished.emit(job)
        except RuntimeError:  # the bridge is gone
            pass


class _Relay(QObject):
    """Carries what happens on other threads to the GUI thread (a queued signal each)."""

    core_changed = Signal(int)
    job_finished = Signal(object)

    def __init__(
        self,
        on_core: Callable[[int], None],
        on_job: Callable[[Any], None],
        parent: QObject,
    ) -> None:
        super().__init__(parent)
        self._on_core = on_core
        self._on_job = on_job
        self._wanted_lock = threading.Lock()
        self._wanted: int | None = None  # the newest generation told and not yet taken
        queued = Qt.ConnectionType.QueuedConnection
        self.core_changed.connect(self._core, queued)
        self.job_finished.connect(self._job, queued)

    def want_core(self, gen: int) -> None:
        """From any thread: the core changed. Changes told before the GUI thread takes one
        are one delivery (the newest generation): a refresh can take longer than the gap
        between two changes, and a queue of them would keep the event loop on old news."""
        with self._wanted_lock:
            first = self._wanted is None
            self._wanted = gen
        if first:
            self.core_changed.emit(gen)

    @Slot(int)
    def _core(self, gen: int) -> None:
        with self._wanted_lock:
            newest, self._wanted = self._wanted, None
        if newest is not None:
            self._on_core(newest)

    @Slot(object)
    def _job(self, job: Any) -> None:
        self._on_job(job)


class Bench(Bridge):
    """The live bench of the project that is open.

    It is also the gate of the project: every way out of it (the Shell's, the Finder's, removing
    the user or project, moving the data, switching the simulated instruments) asks `request`
    first. While a bench is there, the way out is kept as the pending change and the bench is
    left in two phases (`closing` is true during both): the outputs are brought to zero (the
    live bench's `zero()`, waited for through its view), and only when nothing is left unsafe
    the bench is closed and the change made. If the zero failed or something is not safe, the
    way out is STUCK with the bench still open and connected: `notSafe` says why, `stuck` is
    true and `leaveStuck` is emitted, the change stays pending. `leave()` (or asking the same
    way again) tries the zero once more; `cancelLeave()` drops the change and goes back to the
    open bench; `leaveAnyway()` closes it (each driver makes its own last attempt at zero) and
    makes the change. A close that then reports channels, or raises, is said once, after the
    change, as `refused("leave", "close-failed", detail)`.
    """

    activeChanged = Signal()
    openingChanged = Signal()
    closingChanged = Signal()
    readyChanged = Signal()
    waitingChanged = Signal()
    todoChanged = Signal()
    stepsChanged = Signal()
    problemsChanged = Signal()
    instrumentsChanged = Signal()
    rolesChanged = Signal()
    statusItemsChanged = Signal()
    searchingChanged = Signal()
    foundChanged = Signal()
    searchedChanged = Signal()
    driversChanged = Signal()
    zeroingChanged = Signal()
    notSafeChanged = Signal()
    canZeroChanged = Signal()
    lentChanged = Signal()
    listsChanged = Signal()
    heldChanged = Signal()
    zeroRemainingChanged = Signal()
    # An action the core did; `refused` is one it did not. The screen drops a refusal's banner on it.
    done = Signal(str)
    # action, code, detail (text; a list for `held`: role, channel, value or None, unit)
    refused = Signal(str, str, "QVariant")
    left = Signal()
    leaveStuck = Signal()
    stuckChanged = Signal()

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        settings: Settings,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._data = _empty()
        self._view: BenchView | None = None
        self._active = False
        self._opening = False
        self._closing = False
        self._live: Any = None
        self._live_key: tuple | None = None
        self._live_gen = 0
        self._gen = 0
        self._job: _Job | None = None
        self._parked: tuple | None = None  # a key whose open failed: not tried again
        self._pending: Callable[[], None] | None = (
            None  # the way out waiting for the close
        )
        self._pending_hold = (
            False  # the pending change is one after which no bench opens
        )
        self._hold = (
            False  # no bench opens (the window is closing) until the project moves
        )
        self._phase = ""  # "zero" or "close" while the bench is being left
        self._stuck: list[
            dict[str, Any]
        ] = []  # the zero left these: the bench stays open
        self._open_error = ""
        self._internal_slot = (
            ""  # an unexpected failure of a slot, until the bench changes
        )
        self._internal_view = ""  # one of the conversion, until the next that works
        self._known_names: set[str] = (
            set()
        )  # names this PC's instruments have had, lower-cased
        self._typed_limits: dict[tuple[str, str], tuple[str, str]] = {}
        self._typed_sets: dict[str, tuple[str, str]] = {}
        self._error_details: dict[tuple[str, str], str] = {}  # (role, limit | "")
        self._since: dict[str, tuple[str, float]] = {}  # instrument: (state, when seen)
        self._shut = False
        self._last_project = shell.project
        self._timer = QTimer(self)
        self._timer.setInterval(COUNTDOWN_MS)
        self._timer.timeout.connect(self._refresh)
        self._close_timer = QTimer(self)
        self._close_timer.setSingleShot(True)
        self._close_timer.timeout.connect(self._close_timed_out)
        self._spared_until = 0.0  # a costly refresh is followed by a rest (monotonic)
        self._rest_timer = QTimer(self)
        self._rest_timer.setSingleShot(True)
        self._rest_timer.timeout.connect(self._rested)
        self._relay = _Relay(self._on_core_changed, self._on_job, self)
        self._notifier = _Notifier(self._relay)
        # The run control of the open project lives as long as the live bench: made right after it
        # opened, closed before it closes.
        self.hub = RunHub(context, shell)
        if context.active_runs is _no_runs:
            context.active_runs = self.hub.active_runs
        shell.gate = self.request
        settings.report = self.refused.emit
        shell.projectChanged.connect(self._project_moved)
        shell.userChanged.connect(self._sync)
        settings.showSimulatedChanged.connect(self._sync)

    # Properties.

    active = Property(bool, lambda self: self._active, notify=activeChanged)
    opening = Property(bool, lambda self: self._opening, notify=openingChanged)
    closing = Property(bool, lambda self: self._closing, notify=closingChanged)
    stuck = Property(bool, lambda self: bool(self._stuck), notify=stuckChanged)
    ready = Property(bool, lambda self: self._data["ready"], notify=readyChanged)
    todo = Property("QVariantMap", lambda self: self._data["todo"], notify=todoChanged)
    steps = Property(
        "QVariantList", lambda self: self._data["steps"], notify=stepsChanged
    )
    waiting = Property(
        "QVariantList", lambda self: self._data["waiting"], notify=waitingChanged
    )
    problems = Property(
        "QVariantList", lambda self: self._problems(), notify=problemsChanged
    )
    instruments = Property(
        "QVariantList",
        lambda self: self._data["instruments"],
        notify=instrumentsChanged,
    )
    roles = Property(
        "QVariantList", lambda self: self._data["roles"], notify=rolesChanged
    )
    statusItems = Property(
        "QVariantList",
        lambda self: self._data["statusItems"],
        notify=statusItemsChanged,
    )
    searching = Property(
        bool, lambda self: self._data["searching"], notify=searchingChanged
    )
    found = Property(
        "QVariantList", lambda self: self._data["found"], notify=foundChanged
    )
    searched = Property(
        "QVariantList", lambda self: self._data["searched"], notify=searchedChanged
    )
    drivers = Property(
        "QVariantList", lambda self: self._data["drivers"], notify=driversChanged
    )
    zeroing = Property(bool, lambda self: self._data["zeroing"], notify=zeroingChanged)
    canZero = Property(bool, lambda self: self._data["canZero"], notify=canZeroChanged)
    # The instruments are on loan to a run (the core view's `lent`): the screen shows what the
    # core would refuse "in-run" as disabled.
    lent = Property(bool, lambda self: self._data["lent"], notify=lentChanged)
    # The list roles, by role name: {kind, kindLabel, min, max (-1: no limit), neededBy, count, order
    # (from 0: the place the experiments' declaration gives it), choices: the channels the list may still take};
    # its channels are the `roles` entries
    # with that `role` and an `index` from 0.
    lists = Property(
        "QVariantMap", lambda self: self._data["lists"], notify=listsChanged
    )
    # The channels a run left held and the bench has not taken back, for the question asked
    # when leaving: [{instrument, channel, role, value, unit, run}].
    held = Property("QVariantList", lambda self: self._data["held"], notify=heldChanged)
    # About how many seconds the zero in progress still takes, at most; -1 when none runs.
    zeroRemaining = Property(
        int, lambda self: self._data["zeroRemaining"], notify=zeroRemainingChanged
    )
    notSafe = Property(
        "QVariantList", lambda self: self._not_safe_now(), notify=notSafeChanged
    )

    # Where plugins are looked for (also folders that are not there yet), for the empty state.
    pluginFolders = Property(
        "QVariantList", lambda self: self._plugin_places(), constant=True
    )

    def _plugin_places(self) -> list[str]:
        places = [self._context.folders.settings / "plugins"]
        if self._context.app_root is not None:
            places.insert(0, self._context.app_root / "plugins")
        return [str(place) for place in places]

    def _problems(self) -> list[dict[str, Any]]:
        extra = []
        if self._open_error:
            extra.append({"code": "open-failed", "detail": [self._open_error]})
        internal = self._internal_slot or self._internal_view
        if internal:
            extra.append({"code": "internal", "detail": [internal]})
        return extra + self._data["problems"]

    def _not_safe_now(self) -> list[dict[str, Any]]:
        return self._stuck or self._data["notSafe"]

    def _set_flag(self, name: str, value: bool) -> None:
        if getattr(self, f"_{name}") != value:
            setattr(self, f"_{name}", value)
            getattr(self, f"{name}Changed").emit()

    def _internal_error(
        self, where: str, error: BaseException, view: bool = False
    ) -> None:
        """An unexpected failure: written to the log with its traceback, shown as a problem;
        the bridge goes on with what it showed last."""
        log.error("Bench %s failed: %s", where, error, exc_info=error)
        text = f"{type(error).__name__}: {error}"
        before = self._problems()
        if view:
            self._internal_view = text
        else:
            self._internal_slot = text
        if self._problems() != before:
            self.problemsChanged.emit()

    # Life.

    def _desired(self) -> tuple | None:
        """The bench wanted now: ``(user, project, simulated)``, or None for none."""
        user = self._shell.current_user()
        if user is None or not self._shell.project:
            return None
        return (
            user.folder.name,
            self._shell.project,
            bool(self._context.settings.simulated),
        )

    def _project_moved(self) -> None:
        self._hold = False
        project, self._last_project = self._last_project, self._shell.project
        if project and project != self._last_project:
            self.left.emit()
        self._sync()

    def _sync(self) -> None:
        """Bring the live bench to what the Shell and the settings ask, one step at a time."""
        if self._shut or self._hold or self._job is not None or self._stuck:
            return
        want = self._desired()
        if self._live is not None:
            if want != self._live_key:  # a way out that did not ask the gate
                self._start_zero(self._live)
            return
        if self._parked is not None:
            if want == self._parked:
                return
            self._parked = None
            if self._open_error:
                self._open_error = ""
                self.problemsChanged.emit()
        if want is not None:
            self._start_open(want)

    def _start(self, job: _Job) -> None:
        self._job = job
        job.on_done = self._notifier.job_finished
        job.thread.start()

    def _start_open(self, key: tuple) -> None:
        user = self._shell.current_user()
        assert user is not None
        try:
            data_folder = self._context.data_folder
            bench_path = data_folder.bench_path(user, key[1])
            earlier = replace(
                user,
                settings=replace(
                    user.settings, last_project=self._shell.previous_project or None
                ),
            )
            seed = data_folder.bench_candidates(earlier, key[1])
        except ValueError as error:
            self._open_failed(key, error)
            return
        self._gen += 1
        gen = self._gen
        context = self._context
        factory = context.live_factory or LiveBench
        names_path = instruments_path(context.folders.settings)
        notifier = self._notifier  # not `self`: the core's threads hold this closure

        def work(job: _Job) -> Any:
            job.names = _file_names(names_path)
            found = plugins_module.find(
                plugin_folders(
                    context.folders.settings,
                    context.app_root,
                    shipped=shipped_plugins(),
                )
            )
            live = factory(
                instruments_path=names_path,
                bench_path=bench_path,
                plugins=found,
                simulated=key[2],
                on_change=lambda parts: notifier.core_changed(gen),
                seed=seed,
            )
            job.live = live
            try:
                live.open()
            except BaseException:
                try:
                    live.close()
                except Exception:
                    log.exception("A bench that failed to open did not close")
                raise
            return live

        job = _Job("open", key, work)
        job.gen = gen
        self._set_flag("opening", True)
        self._start(job)

    def _start_zero(self, live: Any) -> None:
        """First phase of leaving: every output to zero. The wait is a job; it asks the view."""

        def work(job: _Job) -> Any:
            live.zero()
            while not job.abandoned:
                zero = live.view().zero
                if zero.state != "running":
                    if zero.state == "failed" and not zero.not_safe:
                        raise RuntimeError("the zero failed")
                    return zero.not_safe
                time.sleep(ZERO_POLL)
            return ()

        job = _Job("zero", self._live_key, work)
        job.live = live
        self._phase = "zero"
        self._set_flag("closing", True)
        self._start(job)
        self._close_timer.start(int(CLOSE_WAIT * 1000))

    def _start_close(self, live: Any) -> None:
        """Second phase: close the bench (the core zeroes by itself and lets everything go)."""
        ended = self.hub.closing()  # a going run ends first, on the closing thread

        def close(job: _Job) -> Any:
            ended()
            return live.close()

        job = _Job("close", self._live_key, close)
        job.live = live
        self._phase = "close"
        self._set_flag("closing", True)
        self._start(job)
        self._close_timer.start(int(CLOSE_WAIT * 1000))

    def _on_core_changed(self, gen: int) -> None:
        if self._live is None or gen != self._live_gen or self._phase == "close":
            return
        wait = self._spared_until - time.monotonic()
        # the last refresh was costly: the changes since are one, a little later
        if wait > 0:
            if not self._rest_timer.isActive():
                self._rest_timer.start(int(wait * 1000) + 1)
            return
        self._refresh_spared()

    def _rested(self) -> None:
        if self._live is not None and self._phase != "close" and not self._shut:
            self._refresh_spared()

    def _refresh_spared(self) -> None:
        """Refresh for a change of the core. While a run goes the readings change twenty times a
        second, and QML takes tens of milliseconds to take each one in: refreshing for each would
        leave no time for keys, timers or the other bridges. After a costly refresh the next one waits
        for twice as long as the costly one took."""
        began = time.monotonic()
        self._refresh()
        took = time.monotonic() - began
        self._spared_until = time.monotonic() + 2 * took if took > REST_FROM else 0.0

    def _on_job(self, job: _Job) -> None:
        if job is not self._job or self._shut:
            return
        self._job = None
        job.thread.join()
        if job.kind == "open":
            self._opened(job)
            return
        self._close_timer.stop()
        reason = "zero-failed" if job.kind == "zero" else "close-failed"
        if job.error is not None:
            log.error("Bench %s failed: %s", job.kind, job.error, exc_info=job.error)
            entries = [
                _failed_entry(f"{type(job.error).__name__}: {job.error}", reason)
            ]
        else:
            entries = _not_safe(job.outcome or (), self._view)
        if job.kind == "zero":
            self._zero_ended(job.live, entries)
        else:
            self._close_ended(job.live, entries)

    def _close_timed_out(self) -> None:
        job = self._job
        if job is None or job.kind == "open" or not job.abandon():
            return
        self._job = None
        log.error("The bench did not %s in %s seconds", job.kind, CLOSE_WAIT)
        if job.kind == "zero":
            entry = _failed_entry("did not finish in time", "zero-failed")
            self._zero_ended(job.live, [entry])
        else:
            self._close_ended(job.live, [_failed_entry("did not finish in time")])

    def _open_failed(self, key: tuple, error: BaseException) -> None:
        log.error("Bench not opened: %s", error, exc_info=error)
        self._parked = key
        self._open_error = str(error) or type(error).__name__
        self.problemsChanged.emit()
        self.refused.emit("open", "internal", self._open_error)

    def _opened(self, job: _Job) -> None:
        self._set_flag("opening", False)
        self._known_names |= job.names
        if job.error is not None:
            self._open_failed(job.key, job.error)
            if self._pending is not None:
                self._run_pending()
            else:
                self._sync()
            return
        self._live = job.outcome
        self._live_key = job.key
        self._live_gen = job.gen
        self.hub.opened(self._live)
        if self._pending is not None:  # asked to go while the open ended: leave at once
            self._start_zero(self._live)
            return
        self._set_flag("active", True)
        self._refresh()
        self._sync()

    def _close_ended(self, live: Any, entries: list[dict[str, Any]]) -> None:
        """The close is over: the bench is gone, the pending change is made, and a close that
        left channels unsafe (or failed) is said once, afterwards."""
        self._live = None
        self._live_key = None
        self._phase = ""
        self._set_flag("closing", False)
        self._set_flag("active", False)
        self._reset()
        self._run_pending()
        if entries:
            self.refused.emit("leave", "close-failed", _channels_text(entries))

    def _zero_ended(self, live: Any, entries: list[dict[str, Any]]) -> None:
        """The zero is over: clean, the bench is closed; otherwise it stays open and connected
        and the way out is stuck."""
        if not entries:
            self._start_close(live)
            return
        self._phase = ""
        self._set_flag("closing", False)
        self._set_stuck(entries)
        self.leaveStuck.emit()
        self._refresh()

    def _set_stuck(self, entries: list[dict[str, Any]]) -> None:
        was = bool(self._stuck)
        self._stuck = entries
        self.notSafeChanged.emit()
        if was != bool(entries):
            self.stuckChanged.emit()

    def _run_pending(self) -> None:
        """Nothing open any more: make the pending change (if any), then look again."""
        change, self._pending = self._pending, None
        self._hold, self._pending_hold = self._pending_hold, False
        if self._stuck:
            self._set_stuck([])
        if change is not None:
            try:
                change()
            except Exception as error:
                self._internal_error("change", error)
        self._sync()

    def _reset(self) -> None:
        """Nothing is shown any more: what QML holds goes back to empty."""
        self._timer.stop()
        self._view = None
        self._typed_limits.clear()
        self._typed_sets.clear()
        self._error_details.clear()
        self._since.clear()
        self._internal_view = ""
        self._internal_slot = ""
        self._known_names.clear()
        self._publish(_empty())

    def request(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of the project. True: a bench is there, `change` is kept (it replaces any
        other) and made when the bench has been left (zeroed, then closed); False: nothing is
        open and the caller makes the change itself. Asked while stuck, it tries the zero
        again. `hold`: no bench opens after it (a closing window) until the project moves."""
        if self._shut:
            return False
        job = self._job
        if self._live is None and job is None:
            return False
        self._pending, self._pending_hold = change, hold
        if job is not None:
            if job.kind == "open" and job.abandon():  # nothing set yet: go now
                self._job = None
                self._set_flag("opening", False)
                self._run_pending()
            return True  # a zero or close on its way, or the open's end will start it
        self._set_stuck([])
        self._start_zero(self._live)
        return True

    @Slot()
    @_safely()
    def leave(self) -> None:
        """Leave the project: the outputs are zeroed, then the bench is closed. Asked again
        while stuck (after `leaveStuck`), it tries the zero once more."""
        if self._stuck and self._live is not None and self._job is None:
            self._set_stuck([])  # the same change stays pending
            self._start_zero(self._live)
            return
        self._shell.leaveProject()

    @Slot()
    @_safely()
    def leaveAnyway(self) -> None:
        """While stuck, or while the outputs are on their way to zero: stop waiting, close the
        bench (the core lets the instruments go; each driver makes its own last attempt at zero)
        and make the pending change. Without a way out on its way it does nothing, so a late
        second call cannot leave the project."""
        if self._stuck and self._live is not None and self._job is None:
            self._set_stuck([])
            self._start_close(self._live)
        elif self._zero_job() is not None:  # the zero is slow: stop waiting and close
            self._job = None
            self._close_timer.stop()
            self._start_close(self._live)

    def _zero_job(self) -> _Job | None:
        """The zero the way out waits for, taken off the bridge (its end is not heard, also when
        it ended this very moment and its result is on its way); the core's zero itself goes
        on. None when no zero is being waited for."""
        job = self._job
        if self._live is None or job is None or job.kind != "zero":
            return None
        job.abandon()
        return job

    @Slot()
    @_safely()
    def cancelLeave(self) -> None:
        """While stuck, or while the outputs are on their way to zero: drop the pending change
        and go back to the open bench, as it was (a zero in progress goes on there). Once the
        bench is closing it is too late: nothing happens."""
        if self._stuck:
            self._pending, self._pending_hold = None, False
            self._set_stuck([])
            self._refresh()
            self.hub.renew()  # an abandoned run control is closed for good
        elif self._zero_job() is not None:
            self._pending, self._pending_hold = None, False
            self._job = None
            self._close_timer.stop()
            self._phase = ""
            self._set_flag("closing", False)
            self._refresh()
            self.hub.renew()  # an abandoned run control is closed for good

    def held_now(self) -> list[dict[str, str]]:
        """The channels a run left held, as `held` shows them ([] with no bench open)."""
        return list(self._data["held"])

    def leaving_asks(self) -> bool:
        """Whether leaving the project must ask first because of the bench: a channel a run
        left held would be brought to zero (the window's leaving question reads this next
        to a run going or a queue on)."""
        return bool(self._data["held"])

    def way_out(self) -> bool:
        """A way out is under way: the bench zeroes or closes, or a change waits for that.
        Nothing may start a run from here on (the run bridge and the queue ask)."""
        return bool(self._closing or self._pending is not None)

    def _in_run(self) -> bool:
        """A run goes or the queue is on (the run bridge's gate asks about those)."""
        try:
            control, queue = self.hub.control, self.hub.queue
            if control is not None and control.view().busy:
                return True
            return queue is not None and bool(queue.view().on)
        except Exception:
            log.exception("The run was not read for reloading")
            return True  # unknown: not now

    @Slot()
    @_safely()
    def reload(self) -> None:
        """Read the plugin folders again: the bench is reopened through the usual gate
        (outputs zeroed first). Nothing happens while a way out is waiting, the bench closes or a job
        (an open, say) is running: pressed twice, it reloads once.
        A run going or the queue on: refused `in-run`."""
        if (
            self._shut
            or self._closing
            or self._stuck
            or self._pending is not None
            or self._job is not None
        ):
            return
        if self._in_run():  # not a way out the run gate would ask about: refused
            self.refused.emit("reload", "in-run", "")
            return
        self._parked = None
        if self._open_error:
            self._open_error = ""
            self.problemsChanged.emit()
        if not self.request(lambda: None):
            self._sync()

    @Slot(result=float)
    @_safely(0.0)
    def now(self) -> float:
        """The bridge's own clock, in monotonic seconds: what `instruments[i].since` is measured on."""
        return self._seconds()

    def _seconds(self) -> float:
        """Monotonic seconds: only differences are shown, and a change of the wall clock must not move them.
        A clock injected into the context (tests) is used as it is; the context's default, the wall
        clock, is replaced by the monotonic one."""
        clock = self._context.clock
        return float(_monotonic() if clock is _WALL_CLOCK else clock())

    def shutdown(self, run_wait: float = RUN_WAIT) -> None:
        """Close the bench and wait for it (the app is quitting); safe twice. A run that is going is
        ended first, for about `run_wait` seconds at most."""
        self._shut = True
        self.hub.shutdown(run_wait)
        self._timer.stop()
        self._close_timer.stop()
        job, self._job = self._job, None
        live, self._live = self._live, None
        if job is not None:
            job.thread.join(CLOSE_WAIT)
            if job.thread.is_alive() and job.abandon():
                log.error("A bench job did not end in %s seconds", CLOSE_WAIT)
                if job.live is not None:
                    _end_workers(job.live)
                return
            if job.kind == "open" and job.error is None and job.outcome is not None:
                live = job.outcome
            elif job.kind == "close":
                live = None
        if live is not None:
            try:
                live.close()
            except Exception:
                log.exception("The bench did not close")

    def release(self) -> None:
        """Cut the references this bridge keeps to itself, after `shutdown()`: the relay's callbacks, the
        job and the live bench (the shell's `gate` and the settings' `report`, which point at this bridge,
        are cut by the app: see `Running.close()`). The bridge then dies when the last name of it goes, by
        reference counting, on the thread that calls this, instead of waiting for a cyclic collection on
        whichever thread runs it (a QObject with children must be deleted on the GUI thread)."""
        self._shut = True
        self._timer.stop()
        self._close_timer.stop()
        self._rest_timer.stop()
        self._relay._on_core = _nothing
        self._relay._on_job = _nothing
        self._job = None
        self._live = None
        self._view = None
        self._pending = None
        self.hub.release()
        if self._context.active_runs == self.hub.active_runs:
            self._context.active_runs = _no_runs

    # The view.

    def relabel(self) -> None:
        """The app's language changed: the view again, its texts in it."""
        self._refresh()

    def _refresh(self) -> None:
        live = self._live
        if live is None or self._phase == "close":
            return
        try:
            view = live.view()
            data = convert(
                view,
                self._typed_limits,
                self._typed_sets,
                self._context.language,
                live.held(),
            )
        except Exception as error:
            self._internal_error("view", error, view=True)
            return
        if self._internal_view:
            self._internal_view = ""
            self.problemsChanged.emit()
        self._view = view
        fresh = [{**e, "back": _back(e["role"], view)} for e in self._stuck]
        moved = (
            fresh != self._stuck
        )  # a stuck bench is still open: its instruments may return
        self._stuck = fresh
        self._date(data["instruments"])
        self._known_names |= {i["name"].casefold() for i in data["instruments"]}
        if "notSafe" not in self._publish(data) and moved:
            self.notSafeChanged.emit()
        # the countdown of a warning and the estimate of a walk or a zero age with the clock
        timed = (
            any(r.warning_remaining is not None for r in view.roles)
            or view.zero.state == "running"
            or any(r.walk is not None for r in view.roles)
        )
        if timed != self._timer.isActive():
            self._timer.start() if timed else self._timer.stop()

    def _date(self, instruments: list[dict[str, Any]]) -> None:
        """Give each instrument `since`: when this bridge first saw it in its present state."""
        now = self._seconds()
        seen: dict[str, tuple[str, float]] = {}
        for item in instruments:
            state, when = self._since.get(item["name"], (None, now))
            if state != item["state"]:
                when = now
            seen[item["name"]] = (item["state"], when)
            item["since"] = when
        self._since = seen

    def _publish(self, new: dict[str, Any]) -> list[str]:
        """Keep `new`, and say only what is different from what QML holds; returns the names."""
        changed = [k for k, value in new.items() if self._data[k] != value]
        self._data.update(new)
        for key in changed:
            getattr(self, f"{key}Changed").emit()
        return changed

    # Slots: each returns at once.

    def _try(self, method: str, *args: Any) -> tuple[str, str | list[Any]] | None:
        """Call the core; None when it worked, else ``(code, detail)`` of why not (the detail
        is text; for `held` a list, see `_held_parts`)."""
        live = self._live
        if live is None or self._closing:
            return "closed", ""
        try:
            getattr(live, method)(*args)
        except BenchRefused as error:
            if error.code == "held" and isinstance(error.detail, (tuple, list)):
                return error.code, _held_parts(error.detail)
            return error.code, _detail(error.detail)
        except OSError as error:
            log.warning("Bench %s failed: %s", method, error, exc_info=error)
            return "os-error", reason(error)
        except Exception as error:
            self._internal_error(method, error)
            return "internal", f"{type(error).__name__}: {error}"
        return None

    def _act(
        self,
        action: str,
        method: str,
        *args: Any,
        done: Callable[[], None] | None = None,
    ) -> bool:
        """Call the core for a slot; a refusal is `refused`. True when it worked."""
        failure = self._try(method, *args)
        if failure is not None:
            self.refused.emit(action, *failure)
        else:
            if done is not None:
                done()
            self.done.emit(action)
        self._refresh()
        return failure is None

    def _clear_set(self, role: str | None = None) -> None:
        """Forget the text a refused `setValue` left (of `role`, or of every role)."""
        for name in [role] if role is not None else list(self._typed_sets):
            self._typed_sets.pop(name, None)
            self._error_details.pop((name, ""), None)

    @Slot(str, str, str)
    @_safely()
    def addInstrument(self, name: str, driver: str, address: str) -> None:
        self._act("addInstrument", "add_instrument", name, driver, address)

    @Slot(str, str)
    @_safely()
    def renameInstrument(self, name: str, newName: str) -> None:
        if self._act("renameInstrument", "rename_instrument", name, newName):
            self._known_names.add(name.casefold())  # it stays an alias

    @Slot(str, str)
    @_safely()
    def setAddress(self, name: str, address: str) -> None:
        self._act("setAddress", "set_address", name, address)

    @Slot(str)
    @_safely()
    def removeInstrument(self, name: str) -> None:
        self._act("removeInstrument", "remove_instrument", name)

    @Slot(str)
    @_safely()
    def connectInstrument(self, name: str) -> None:
        self._act("connectInstrument", "connect", name)

    @Slot(str)
    @_safely()
    def disconnectInstrument(self, name: str) -> None:
        self._act("disconnectInstrument", "disconnect", name)

    @Slot()
    @_safely()
    def connectAll(self) -> None:
        self._act("connectAll", "connect", None)

    @Slot()
    @_safely()
    def disconnectAll(self) -> None:
        self._act("disconnectAll", "disconnect", None)

    @Slot(str, result=str)
    @_safely("")
    def suggestName(self, driver: str) -> str:
        """The first free name for an instrument of `driver`: smu1, smu2, ... or instrument1.

        Free means no instrument of this PC has it or has had it as an alias, those hidden
        because they are simulated included (read when the bench opened).
        """
        view = self._view
        taken = self._known_names | {
            i["name"].casefold() for i in self._data["instruments"]
        }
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

    @Slot()
    @_safely()
    def search(self) -> None:
        self._act("search", "search")

    @Slot()
    @_safely()
    def cancelSearch(self) -> None:
        self._act("cancelSearch", "cancel_search")

    @Slot(str, str)
    @_safely()
    def bind(self, role: str, channel: str) -> None:
        self._act(
            "bind", "bind", role, channel or None, done=lambda: self._clear_set(role)
        )

    @Slot(str, str)
    @_safely()
    def addChannel(self, role: str, channel: str) -> None:
        """Add a channel ("instrument:channel") to the end of a list role."""
        self._act(
            "addChannel",
            "add_channel",
            role,
            channel,
            done=lambda: self._clear_list(role),
        )

    @Slot(str, int)
    @_safely()
    def removeChannel(self, role: str, index: int) -> None:
        """Remove the channel at `index` of a list role; the later ones move up."""
        self._act(
            "removeChannel",
            "remove_channel",
            role,
            index,
            done=lambda: self._clear_list(role),
        )

    @Slot(str, int, int)
    @_safely()
    def moveChannel(self, role: str, source: int, target: int) -> None:
        """Move the channel at `source` of a list role to place `target`."""
        self._act(
            "moveChannel",
            "move_channel",
            role,
            source,
            target,
            done=lambda: self._clear_list(role),
        )

    def _clear_list(self, role: str) -> None:
        """The places of a list's channels moved: what was typed and refused under their
        old names is forgotten (the fields show the saved values again)."""
        mine = f"{role}["
        for key in [k for k in self._typed_limits if k[0].startswith(mine)]:
            del self._typed_limits[key]
        for key in [k for k in self._error_details if k[0].startswith(mine)]:
            del self._error_details[key]
        for name in [n for n in self._typed_sets if n.startswith(mine)]:
            del self._typed_sets[name]

    @Slot(str, str, str)
    @_safely()
    def setLimit(self, role: str, limit: str, text: str) -> None:
        failure = self._try("set_limit", role, limit, text)
        if failure is None:
            self._typed_limits.pop((role, limit), None)
            self._error_details.pop((role, limit), None)
            self.done.emit("setLimit")
        else:
            self._typed_limits[(role, limit)] = (text, failure[0])
            self._error_details[(role, limit)] = _detail(failure[1])
        self._refresh()

    @Slot(str)
    @_safely()
    def warn(self, role: str) -> None:
        self._act("warn", "warn", role)

    @Slot(str)
    @_safely()
    def acceptNoLimits(self, role: str) -> None:
        self._act("acceptNoLimits", "accept", role)

    @Slot(str)
    @_safely()
    def cancelWarning(self, role: str) -> None:
        self._act("cancelWarning", "cancel_warning", role)

    @Slot(str, str)
    @_safely()
    def setValue(self, role: str, text: str) -> None:
        failure = self._try("set", role, text)
        if failure is None:
            self._clear_set(role)
            self.done.emit("setValue")
        else:
            self._typed_sets[role] = (text, failure[0])
            self._error_details[(role, "")] = _detail(failure[1])
        self._refresh()

    @Slot(str, str, result=str)
    @_safely("")
    def errorDetail(self, role: str, limit: str) -> str:
        """What goes with the code of a refused limit (or, with `limit` empty, a refused
        "Set to"): the reason of "invalid", the value of "below-output"; "" if none. For a value
        the FILE holds and the core refuses (the limit's `fromFile`) it is the reason and the
        bound as text: "too-large 60", for "At most 60 s." """
        typed = self._error_details.get((role, limit))
        if typed is not None or self._view is None:
            return typed or ""
        for entry in self._view.roles:
            for held in entry.limits if entry.name == role else ():
                if held.name == limit and held.error:  # the file holds it, refused
                    return _detail((held.error, STEP_DELAY_MAX))
        return ""

    @Slot(str, str)
    @_safely()
    def discardLimit(self, role: str, limit: str) -> None:
        """Forget the text (and the refusal) a refused `setLimit` left; asks the bench nothing."""
        self._typed_limits.pop((role, limit), None)
        self._error_details.pop((role, limit), None)
        self._refresh()

    @Slot(str)
    @_safely()
    def discardSet(self, role: str) -> None:
        """Forget the text (and the refusal) a refused `setValue` left; asks the bench nothing."""
        self._clear_set(role)
        self._refresh()

    @Slot(str)
    @_safely()
    def stop(self, role: str) -> None:
        self._act("stop", "stop", role, done=lambda: self._clear_set(role))

    @Slot()
    @_safely()
    def zero(self) -> None:
        self._act("zero", "zero", done=self._clear_set)
