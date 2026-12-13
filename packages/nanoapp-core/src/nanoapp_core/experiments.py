"""What can run on a bench: the experiments found in plugin folders, each with the first
thing in its way, and the check of a form's parameters. Manifests and the bench's view only:
nothing is imported, connected or started.
"""

from __future__ import annotations

import base64
import hashlib
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_sdk.declare.params import ParameterError, check_value, file_name_problem
from nanoapp_sdk.kinds import by_name
from nanoapp_sdk.tooling.manifest import KindSpec, ManifestError

from nanoapp_core import environments, plugins

from nanoapp_core.instruments import State
from nanoapp_core.live.views import BenchView
from nanoapp_core.numtext import parse_number
from nanoapp_core.plugins import PluginEntry
from nanoapp_sdk.problem import Problem

__all__ = [
    "Offer",
    "blockers",
    "check_parameter_specs",
    "check_parameters",
    "driver_kind_labels",
    "offers",
    "sdk_kind_label",
]

# the order the window shows reasons in: the first one of a list is the one it says
_ORDER = (
    "run-active",
    "not-safe",
    "preparing",
    "missing-role",
    "wrong-shape",
    "list-too-short",
    "list-too-long",
    "wrong-kind",
    "not-connected",
    "limits-incomplete",
    "no-limits",
    "kept",
    "output-not-zero",
    "bench-busy",
)


@dataclass(frozen=True)
class Offer:
    """One experiment a plugin offers, or a plugin that cannot be read (`problem`).

    `ref` is what `Runner.start` takes for it. With a `problem`, everything but the
    plugin's name, version and folder is empty. `blockers` empty: it can start.
    """

    ref: str
    name: (
        str | Mapping[str, str]
    )  # as the author wrote it: a text, or one text per language
    plugin: str
    version: str
    folder: Path
    roles: tuple[tuple[str, str], ...]
    parameters: tuple[Mapping, ...]
    columns: Mapping[str, str]
    plots: tuple
    in_name: tuple[str, ...]
    blockers: tuple[Problem, ...]
    problem: Problem | None = None
    # column name -> the label people read, as written (a text or one per language); only those
    # that have one
    column_labels: Mapping[str, str | Mapping[str, str]] = field(default_factory=dict)
    # kind name -> label a driver plugin gives it (a text or one per language); the
    # SDK's own kinds are not listed (`sdk_kind_label` has them)
    kind_labels: Mapping[str, str | Mapping[str, str]] = field(default_factory=dict)


def sdk_kind_label(name: str) -> str | dict | None:
    """The label of a kind the SDK ships (as written: text, or one text per
    language), else None."""
    try:
        return KindSpec.from_data(by_name(name).describe()).label
    except LookupError, ManifestError:
        return None


def driver_kind_labels(
    every: Iterable[plugins.Plugin],
) -> dict[str, str | dict]:
    """The label each kind a driver in `every` declares (by kind name; the first
    driver, in order, to give one wins)."""
    labels: dict[str, str | dict] = {}
    for plugin in every:
        for entry in plugin.entries:
            if entry.kind != "driver":
                continue
            for kind in entry.spec.kinds:
                if kind.label and kind.name not in labels:
                    labels[kind.name] = kind.label
    return labels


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
    every = plugins.find(plugin_folders)
    labels = driver_kind_labels(every)
    for plugin in every:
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
            spec = entry.spec
            found.append(
                Offer(
                    ref=f"{plugin.name}:{entry.ref}",
                    name=entry.name,
                    plugin=plugin.name,
                    version=plugin.version,
                    folder=plugin.folder,
                    roles=_roles(entry),
                    parameters=spec.parameters,
                    columns={c.name: c.unit for c in spec.columns},
                    plots=spec.plots,
                    in_name=spec.in_name,
                    blockers=blockers(entry, view, running=running, prepared=check),
                    column_labels={c.name: c.label for c in spec.columns if c.label},
                    kind_labels=labels,
                )
            )
    return found


def _is_ready(plugin: plugins.Plugin) -> Callable[[str], bool]:
    return lambda name: environments.is_ready(name, plugin.folder)


def _roles(entry: PluginEntry) -> tuple[tuple[str, str], ...]:
    return tuple((role.name, role.kind) for role in entry.spec.roles)


def blockers(
    entry: PluginEntry,
    view: BenchView | None,
    *,
    running: str | None = None,
    prepared: Callable[[str], bool] | None = None,
    roles: Mapping[str, object] | None = None,
) -> tuple[Problem, ...]:
    """Everything in the way of starting `entry`, the first reason first.

    Every fact comes from a field of `view`. `prepared` None skips the environment check
    (a `PluginEntry` does not know its folder; `offers` supplies it). `roles` is the request's
    `roles` (role -> None, a pick or a tuple of picks, read by their `.channel`): a kept
    channel blocks unless the request would use it; `None`, or a role it does not name,
    means every bench channel of the role.
    """
    found: list[Problem] = []
    if running is not None or getattr(view, "lent", False):
        found.append(Problem("run-active", {"experiment": running or ""}))
    if view is not None:
        for item in view.zero.not_safe:
            found.append(
                Problem("not-safe", {"role": item.role, "channel": item.channel})
            )
    if prepared is not None and not prepared(entry.plugin):
        found.append(Problem("preparing", {"plugin": entry.plugin}))
    seen: dict[str, list] = {}
    for item in view.roles if view is not None else ():
        seen.setdefault(item.role or item.name, []).append(item)
    for wanted in entry.spec.roles:
        found.extend(_role_blockers(wanted, seen.get(wanted.name, []), view))
    if view is not None:
        used = _used_channels(entry, view, roles)
        for item in view.roles:
            if (
                item.kept is not None
                and not item.keep_only
                and item.channel is not None
                and item.channel not in used
            ):
                found.append(
                    Problem(
                        "kept",
                        {
                            "role": item.name,
                            "channel": item.channel,
                            "value": item.kept[0],
                            "unit": item.kept[1],
                        },
                    )
                )
    if view is not None and (
        view.zero.state == "running"
        or view.paused
        or any(role.walk is not None for role in view.roles)
    ):
        found.append(Problem("bench-busy"))
    return tuple(sorted(found, key=lambda item: _ORDER.index(item.code)))


def _used_channels(entry: PluginEntry, view: BenchView, roles) -> set[str]:
    """The bench channels a start of `entry` with these `roles` would use."""
    used: set[str] = set()
    for wanted in entry.spec.roles:
        given = roles[wanted.name] if roles and wanted.name in roles else ...
        if given is None:
            continue  # an optional role left out
        if given is ...:  # no pick: every channel the bench has for it
            used.update(
                item.channel
                for item in view.roles
                if (item.role or item.name) == wanted.name and item.channel is not None
            )
        else:
            picks = given if isinstance(given, (tuple, list)) else (given,)
            used.update(pick.channel for pick in picks)
    return used


def _role_blockers(wanted, views: list, view: BenchView | None) -> list[Problem]:
    """What stops one declared role: its shape against the bench's, then each pick."""
    name, kind = wanted.name, wanted.kind
    listed = [item for item in views if item.index is not None]
    single = [item for item in views if item.index is None]
    if wanted.shape == "list":
        if any(item.channel is not None or item.missing for item in single):
            return [Problem("wrong-shape", {"role": name, "shape": "list"})]
        picks = listed
        found = []
        if len(picks) < wanted.min:
            found.append(
                Problem(
                    "list-too-short",
                    {"role": name, "have": len(picks), "min": wanted.min},
                )
            )
        if wanted.max is not None and len(picks) > wanted.max:
            found.append(
                Problem(
                    "list-too-long",
                    {"role": name, "have": len(picks), "max": wanted.max},
                )
            )
    else:
        if listed:
            return [Problem("wrong-shape", {"role": name, "shape": wanted.shape})]
        picks = single
        found = []
        if not picks or picks[0].channel is None and picks[0].missing is None:
            # optional: left without a channel, it blocks nothing
            return (
                []
                if wanted.shape == "optional"
                else [Problem("missing-role", {"role": name, "kind": kind})]
            )
    for role in picks:
        found.extend(_pick_blockers(wanted, role, view))
    return found


def _pick_blockers(wanted, role, view: BenchView | None) -> list[Problem]:
    """What stops one channel playing a role: kind, methods, connection, limits, output."""
    name, kind = role.name, wanted.kind
    if role.channel is None:
        return [Problem("missing-role", {"role": name, "kind": kind})]
    if role.kind != kind:
        return [Problem("wrong-kind", {"role": name, "kind": kind, "bound": role.kind})]
    lacking = (
        ()
        if role.kind_methods is None
        else tuple(m for m in wanted.methods if m not in role.kind_methods)
    )
    if lacking:
        return [
            Problem(
                "wrong-kind",
                {"role": name, "kind": kind, "bound": role.kind, "lacking": lacking},
            )
        ]
    found = []
    instrument = _instrument_of(role)
    if role.missing is not None:
        found.append(
            Problem("not-connected", {"role": name, "instrument": role.missing[1]})
        )
    elif _state_of(view, instrument) != State.CONNECTED.value:
        found.append(Problem("not-connected", {"role": name, "instrument": instrument}))
    if not role.accepted:
        if role.limits_state == "incomplete":
            found.append(Problem("limits-incomplete", {"role": name}))
        elif role.limits_state == "none":
            found.append(Problem("no-limits", {"role": name}))
    taken = role.kept is not None or role.keep_only  # a kept channel is taken over
    if role.output is not None and role.output != role.zero and not taken:
        found.append(Problem("output-not-zero", {"role": name, "value": role.output}))
    return found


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


# the form's parameters

_FILE_KB = 512  # the largest a file parameter takes unless it says otherwise
_FILE_CEILING_KB = 1024  # the hard ceiling for any file
_WHOLE = re.compile(r"[+-]?[0-9]+")


def check_parameters(
    entry: PluginEntry, values: Mapping[str, object]
) -> tuple[dict[str, object], dict[str, Problem]]:
    """Convert and check what a form holds: `(converted, problems)`.

    `converted` has every parameter without a problem, as `Runner.start` must be given
    it (float for a float, int for an int, bool, str; a parameter left out is its declared
    default). `problems` is `name -> Problem`, `{}` when all is good: `empty`,
    `not-a-number` (the text is no number, or the number is not finite),
    `not-an-integer`, `below-min` (`min`, `unit`), `above-max` (`max`, `unit`),
    `not-a-choice` (`choices`), `wrong-type` (`type`: what was wanted),
    `unknown-parameter`, and for a file (`{"name", "data", "sha256"}`, see `_file`)
    `missing-file`, `bad-file-name` (`name`: reserved, a forbidden character, a trailing
    dot or space), `wrong-suffix` (`suffixes`), `too-large` (`max_kb`) and `changed`
    (the sha256 no longer matches the data). Text in a number field is
    read by `numtext.parse_number`; an int takes "3" but not "3.0", and a whole float
    (3.0, not text) is taken as 3. A parameter hidden by its `when` is neither checked nor
    required, as in the SDK. `problems == {}` exactly when the SDK's `check_values`
    accepts `converted`.
    """
    return check_parameter_specs(entry.spec.parameters, values)


def check_parameter_specs(
    parameters: Iterable[Mapping], values: Mapping[str, object]
) -> tuple[dict[str, object], dict[str, Problem]]:
    """`check_parameters` for parameter declarations that belong to no entry (a role's
    settings)."""
    specs = list(parameters)
    names = {spec["name"] for spec in specs}
    problems: dict[str, Problem] = {
        str(key): Problem("unknown-parameter") for key in values if key not in names
    }
    converted: dict[str, object] = {}
    by_name = {spec["name"]: spec for spec in specs}
    seen: dict[str, tuple[bool, object, Problem | None]] = {}

    def resolve(spec: Mapping, trail: tuple = ()):
        """`(shown, value, problem)`; a parameter its `when` hides is not checked."""
        name = spec["name"]
        if name in seen:
            return seen[name]
        when = spec.get("when")
        other = by_name.get(when["name"]) if when and name not in trail else None
        if other is not None:
            shown, value, problem = resolve(other, (*trail, name))
            if problem is None and not (shown and _matches(value, when["values"])):
                seen[name] = (False, None, None)
                return seen[name]
        if name not in values:
            if spec["type"] == "file":  # a file has no default: one must be chosen
                seen[name] = (True, None, Problem("missing-file"))
            else:
                seen[name] = (True, spec["default"], None)
        else:
            seen[name] = (True, *_convert(spec, values[name]))
        return seen[name]

    for spec in specs:
        shown, value, problem = resolve(spec)
        if not shown:
            continue
        if problem is None:
            converted[spec["name"]] = value
        else:
            problems[spec["name"]] = problem
    return converted, problems


def _matches(value: object, values: Iterable) -> bool:
    """`value` is one of `values`, the type as well (the SDK's rule: `True` is not `1`,
    `"1"` is not `1`; an int matches an equal float)."""

    def family(item):
        if isinstance(item, bool):
            return "bool"
        return "text" if isinstance(item, str) else "number"

    return any(family(item) == family(value) and item == value for item in values)


def _convert(spec: Mapping, value: object) -> tuple[object, Problem | None]:
    kind = spec["type"]
    if kind == "file":
        return _file(spec, value)
    if kind in ("int", "float"):
        value, problem = _as_number(kind, value)
        if problem is not None:
            return None, problem
        unit = spec.get("unit") or ""
        low, high = spec.get("min"), spec.get("max")
        if low is not None and value < low:
            return None, Problem("below-min", {"min": low, "unit": unit})
        if high is not None and value > high:
            return None, Problem("above-max", {"max": high, "unit": unit})
    elif kind == "bool":
        if not isinstance(value, bool):
            return None, Problem("wrong-type", {"type": kind})
    elif not isinstance(value, str):
        return None, Problem("wrong-type", {"type": kind})
    choices = spec.get("choices")
    if choices is not None and value not in choices:
        return None, Problem("not-a-choice", {"choices": list(choices)})
    try:
        check_value(dict(spec), value)
    except ParameterError as error:  # something the SDK knows and this does not
        return None, Problem("wrong-type", {"type": str(error)})
    return value, None


def _file(spec: Mapping, value: object) -> tuple[object, Problem | None]:
    """A file parameter's value `{"name", "data", "sha256"}` (a `path` may come with it
    and is ignored): the converted value carries `data` as base64 text, as the worker takes it."""
    if value is None:
        return None, Problem("missing-file")
    if (
        not isinstance(value, Mapping)
        or not isinstance(value.get("name"), str)
        or not isinstance(value.get("data"), (bytes, bytearray))
    ):
        return None, Problem("wrong-type", {"type": "file"})
    name, data = value["name"], bytes(value["data"])
    if file_name_problem(name) is not None:
        return None, Problem("bad-file-name", {"name": name})
    suffixes = tuple(spec.get("suffixes") or ())
    if suffixes and not name.lower().endswith(tuple(s.lower() for s in suffixes)):
        return None, Problem("wrong-suffix", {"suffixes": list(suffixes)})
    limit = min(int(spec.get("max_kb", _FILE_KB)), _FILE_CEILING_KB)
    if len(data) > limit * 1024:
        return None, Problem("too-large", {"max_kb": limit})
    given = value.get("sha256")
    digest = hashlib.sha256(data).hexdigest()
    if given is not None and (not isinstance(given, str) or given.lower() != digest):
        return None, Problem("changed")
    return {
        "name": name,
        "data": base64.b64encode(data).decode("ascii"),
        "sha256": digest,
    }, None


def _as_number(kind: str, value: object) -> tuple[object, Problem | None]:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, Problem("empty")
        number = parse_number(text)
        if number is None:
            return None, Problem("not-a-number")
        if kind == "int":
            if not _WHOLE.fullmatch(text):
                return None, Problem("not-an-integer")
            return int(text), None
        return number, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, Problem("wrong-type", {"type": kind})
    if isinstance(value, float) and not math.isfinite(value):
        return None, Problem("not-a-number")
    if kind == "int":
        if isinstance(value, float):
            if value != int(value):
                return None, Problem("not-an-integer")
            return int(value), None
        return value, None
    try:
        return float(value), None
    except OverflowError:  # an int too large for a float
        return None, Problem("not-a-number")
