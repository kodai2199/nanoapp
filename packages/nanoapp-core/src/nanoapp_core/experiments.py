"""What can run on a bench: the experiments found in plugin folders, each with the first
thing in its way, and the check of a form's values. Manifests and the bench's view only:
nothing is imported, connected or started.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from nanoapp_sdk.params import ParameterError, check_value

from nanoapp_core import environments, plugins
from nanoapp_core.plugins import Entry

if TYPE_CHECKING:
    from nanoapp_core.live import BenchView

__all__ = ["Blocker", "Offer", "blockers", "check_parameters", "offers"]

# the order the window shows reasons in: the first one of a list is the one it says
_ORDER = (
    "run-active",
    "not-safe",
    "preparing",
    "missing-role",
    "wrong-kind",
    "not-connected",
    "limits-incomplete",
    "no-limits",
    "output-not-zero",
    "bench-busy",
)


@dataclass(frozen=True)
class Blocker:
    """Why an experiment cannot start; the window turns the code into words.

    `detail` by code: run-active (experiment name), not-safe (role, channel),
    preparing (plugin), missing-role (role, kind), wrong-kind (role, kind wanted, kind
    bound), not-connected (role, instrument), limits-incomplete (role), no-limits (role),
    output-not-zero (role, value), bench-busy ().
    """

    code: str
    detail: tuple = ()


@dataclass(frozen=True)
class Offer:
    """One experiment a plugin offers, or a plugin that cannot be read (`problem`).

    `ref` is what `Session.start` takes for it. With a `problem`, everything but the
    plugin's name, version and folder is empty. `blockers` empty: it can start.
    """

    ref: str
    name: str
    plugin: str
    version: str
    folder: Path
    roles: tuple[tuple[str, str], ...]
    parameters: tuple[Mapping, ...]
    columns: Mapping[str, str]
    plots: tuple
    in_name: tuple[str, ...]
    blockers: tuple[Blocker, ...]
    problem: str | None = None


def offers(
    plugin_folders: Iterable[Path],
    view: BenchView | None,
    *,
    running: str | None = None,
    prepared: Callable[[str], bool] | None = None,
) -> list[Offer]:
    """The experiments in the plugin folders, in the order of `plugins.find`.

    A plugin that cannot be read is an `Offer` with its `problem` and nothing else.
    `view` None means there is no bench; `running` names the experiment going now;
    `prepared(plugin)` says whether a plugin's environment is built (default: look at
    the plugin's folder with `environments.is_ready`).
    """
    found: list[Offer] = []
    for plugin in plugins.find(plugin_folders):
        if plugin.problem is not None:
            found.append(
                Offer(
                    plugin.name,
                    plugin.name,
                    plugin.name,
                    plugin.version,
                    plugin.folder,
                    (),
                    (),
                    {},
                    (),
                    (),
                    (),
                    plugin.problem,
                )
            )
            continue
        check = prepared or _is_ready(plugin)
        for entry in plugin.entries:
            if entry.kind != "experiment":
                continue
            declared = entry.declared
            found.append(
                Offer(
                    ref=f"{plugin.name}:{entry.ref}",
                    name=entry.name,
                    plugin=plugin.name,
                    version=plugin.version,
                    folder=plugin.folder,
                    roles=_roles(entry),
                    parameters=tuple(declared.get("parameters", ())),
                    columns={
                        str(c["name"]): str(c.get("unit") or "")
                        for c in declared.get("columns", ())
                    },
                    plots=tuple(declared.get("plots", ())),
                    in_name=tuple(declared.get("in_name", ())),
                    blockers=blockers(entry, view, running=running, prepared=check),
                )
            )
    return found


def _is_ready(plugin: plugins.Plugin) -> Callable[[str], bool]:
    return lambda name: environments.is_ready(name, plugin.folder)


def _roles(entry: Entry) -> tuple[tuple[str, str], ...]:
    return tuple((str(r["name"]), str(r["role"])) for r in entry.declared["roles"])


def blockers(
    entry: Entry,
    view: BenchView | None,
    *,
    running: str | None = None,
    prepared: Callable[[str], bool] | None = None,
) -> tuple[Blocker, ...]:
    """Everything in the way of starting `entry`, the first reason first.

    Every fact comes from a field of `view`. `prepared` None skips the environment check
    (an `Entry` does not know its folder; `offers` supplies it).
    """
    found: list[Blocker] = []
    if running is not None:
        found.append(Blocker("run-active", (running,)))
    if view is not None:
        for item in view.zero.not_safe:
            found.append(Blocker("not-safe", (item.role, item.channel)))
    if prepared is not None and not prepared(entry.plugin):
        found.append(Blocker("preparing", (entry.plugin,)))
    roles = {role.name: role for role in view.roles} if view is not None else {}
    for name, kind in _roles(entry):
        role = roles.get(name)
        if role is None or role.channel is None:
            found.append(Blocker("missing-role", (name, kind)))
            continue
        if role.kind != kind:
            found.append(Blocker("wrong-kind", (name, kind, role.kind)))
            continue
        instrument = _instrument_of(role)
        if role.missing is not None:
            found.append(Blocker("not-connected", (name, role.missing[1])))
        elif _state_of(view, instrument) != "connected":
            found.append(Blocker("not-connected", (name, instrument)))
        if not role.accepted:
            if role.limits_state == "incomplete":
                found.append(Blocker("limits-incomplete", (name,)))
            elif role.limits_state == "none":
                found.append(Blocker("no-limits", (name,)))
        if role.output is not None and role.output != 0.0:
            found.append(Blocker("output-not-zero", (name, role.output)))
    if view is not None and (
        view.zero.state == "running"
        or view.paused
        or any(role.walk is not None for role in view.roles)
    ):
        found.append(Blocker("bench-busy"))
    return tuple(sorted(found, key=lambda item: _ORDER.index(item.code)))


def _instrument_of(role) -> str:
    for choice in role.choices:
        if choice.value == role.channel:
            return choice.instrument
    return str(role.channel).partition(":")[0]


def _state_of(view: BenchView, name: str) -> str | None:
    for item in view.instruments:
        if item.name == name:
            return item.state
    return None


# the form's values


def check_parameters(entry: Entry, values: Mapping[str, object]) -> dict[str, tuple]:
    """What is wrong with the values, by parameter: `name -> (code, detail)`; `{}` if all good.

    Codes: `not-a-number` (a number field holds text, or a number that is not finite),
    `below-min` (min, unit), `above-max` (max, unit), `not-a-choice` (choices),
    `wrong-type` (the type wanted), `unknown-parameter`. A parameter left out is fine (its
    default stands). Text in a number field is read as a number ("0,5" is 0.5) and
    checked as one.
    """
    specs = list(entry.declared.get("parameters", ()))
    names = {spec["name"] for spec in specs}
    wrong: dict[str, tuple] = {}
    for key in values:
        if key not in names:
            wrong[str(key)] = ("unknown-parameter", ())
    for spec in specs:
        name = spec["name"]
        if name in values:
            problem = _problem(spec, values[name])
            if problem is not None:
                wrong[name] = problem
    return wrong


def _problem(spec: Mapping, value: object) -> tuple | None:
    kind = spec["type"]
    if kind in ("int", "float"):
        if isinstance(value, str):
            value = _number(value)
            if value is None:
                return "not-a-number", ()
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "wrong-type", (kind,)
        if isinstance(value, float) and not math.isfinite(value):
            return "not-a-number", ()
        if kind == "int" and isinstance(value, float):
            if value != int(value):
                return "wrong-type", (kind,)
            value = int(value)
        unit = spec.get("unit") or ""
        low, high = spec.get("min"), spec.get("max")
        if low is not None and value < low:
            return "below-min", (low, unit)
        if high is not None and value > high:
            return "above-max", (high, unit)
    elif kind == "bool":
        if not isinstance(value, bool):
            return "wrong-type", (kind,)
    elif not isinstance(value, str):
        return "wrong-type", (kind,)
    choices = spec.get("choices")
    if choices is not None and value not in choices:
        return "not-a-choice", (tuple(choices),)
    try:
        check_value(dict(spec), value)
    except ParameterError as error:  # something the SDK knows and this does not
        return "wrong-type", (str(error),)
    return None


def _number(text: str) -> float | None:
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) else None
