"""What can run on a set of instruments: the experiments found in plugin folders, each with the first
thing in its way, and the check of a form's parameters. Manifests and the instruments' view only:
nothing is imported, connected or started.
"""

from __future__ import annotations

import base64
import dataclasses
import logging
from types import SimpleNamespace
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_sdk.spec import ParamSpec
from nanoapp_sdk.file import File
from nanoapp_sdk.values import convert_values
from nanoapp_sdk.kinds import by_name

from nanoapp_core import environments, plugins

from nanoapp_core.instruments import State
from nanoapp_core.live.views import InstrumentsView
from nanoapp_core.plugins import PluginEntry
from nanoapp_sdk.problem import Problem

log = logging.getLogger(__name__)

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
    "plugin-reading",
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
    "instruments-busy",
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
    parameters: tuple[ParamSpec, ...]
    columns: Mapping[str, str]
    plots: tuple
    in_name: tuple[str, ...]
    blockers: tuple[Problem, ...]
    problem: Problem | None = None
    copy: Path | None = None  # of an author's plugin: what a request for it carries
    newer: Problem | None = None  # also in `blockers`: the newest save is not shown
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
        return by_name(name).spec().label
    except LookupError:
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
    view: InstrumentsView | None,
    *,
    running: str | None = None,
    prepared: Callable[[str], bool] | None = None,
    trial: Callable[[str, Sequence[object]], InstrumentsView] | None = None,
) -> list[Offer]:
    """The experiments in the plugin folders, in the order of `plugins.find`.

    A plugin that cannot be read is an `Offer` with its `problem` and nothing else.
    `view` None means there is no instruments; `running` names the experiment going now;
    `prepared(plugin)` says whether a plugin's environment is built (default: look at
    the plugin's folder with `environments.is_ready`). `trial(scope, roles)` is the instruments as
    it would read with that experiment's roles bound: used for an experiment no scope binds
    now, so its blockers do not wait for its page to open.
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
        # a driver's newer save waits for the instruments, and their banner says so
        drives = any(entry.kind == "driver" for entry in plugin.entries)
        newer = () if plugin.newer is None or drives else (plugin.newer,)
        for entry in plugin.entries:
            if entry.kind != "experiment":
                continue
            spec = entry.spec
            try:
                blocked = blockers(
                    entry,
                    _seen_for(entry, view, trial),
                    running=running,
                    prepared=check,
                )
            except Exception as error:  # one bad offer never hides the others
                log.exception("%s:%s cannot be read", plugin.name, entry.ref)
                facts = {"type": type(error).__name__, "detail": str(error)}
                blocked = (Problem("unexpected", facts),)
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
                    blockers=(*newer, *blocked),
                    newer=newer[0] if newer else None,
                    copy=plugin.folder if plugin.code else None,
                    column_labels={c.name: c.label for c in spec.columns if c.label},
                    kind_labels=labels,
                )
            )
    return found


def _seen_for(
    entry: PluginEntry, view: InstrumentsView | None, trial
) -> InstrumentsView | None:
    """`view`, or what `trial` makes of it when no scope binds `entry`'s experiment."""
    scope = f"{entry.plugin}:{entry.ref}"
    if trial is None or view is None or scoped_roles(view, scope):
        return view
    return trial(scope, entry.spec.roles)


def _is_ready(plugin: plugins.Plugin) -> Callable[[str], bool]:
    return lambda name: environments.is_ready(name, plugin.folder)


def _roles(entry: PluginEntry) -> tuple[tuple[str, str], ...]:
    return tuple((role.name, role.kind) for role in entry.spec.roles)


def blockers(
    entry: PluginEntry,
    view: InstrumentsView | None,
    *,
    running: str | None = None,
    prepared: Callable[[str], bool] | None = None,
    roles: Mapping[str, object] | None = None,
    scope: str | None = None,
) -> tuple[Problem, ...]:
    """Everything in the way of starting `entry`, the first reason first.

    Every fact comes from a field of `view`. `prepared` None skips the environment check
    (a `PluginEntry` does not know its folder; `offers` supplies it). `roles` is the request's
    `roles` (role -> None, a pick or a tuple of picks, read by their `.channel`): a kept
    channel blocks unless the request would use it; `None`, or a role it does not name,
    means every instruments channel of the role. `scope` is whose bindings are read
    (default: the experiment's page).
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
    scope = scope or f"{entry.plugin}:{entry.ref}"
    seen: dict[str, list] = {}
    for item in scoped_roles(view, scope):
        seen.setdefault(item.role, []).append(item)
    for wanted in entry.spec.roles:
        found.extend(_role_blockers(wanted, seen.get(wanted.name, []), view))
    if view is not None:
        used = _used_channels(entry, view, roles, scope)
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
        found.append(Problem("instruments-busy"))
    return tuple(sorted(found, key=lambda item: _ORDER.index(item.code)))


def scoped_roles(view: InstrumentsView | None, scope: str) -> list:
    """The instruments' channels as the roles `scope` (an experiment id) binds them to: one view
    per use, its `role` and `index` the experiment's own. A use bound for scope "" is
    every experiment's."""
    return [
        dataclasses.replace(item, role=role, index=place)
        if dataclasses.is_dataclass(item)
        else SimpleNamespace(**{**vars(item), "role": role, "index": place})
        for item in (view.roles if view is not None else ())
        for use, role, place in item.uses
        # a run's scope holds all it uses
        if use == scope or (use == "" and not scope.endswith("#run"))
    ]


def _used_channels(
    entry: PluginEntry, view: InstrumentsView, roles, scope: str
) -> set[str]:
    """The instruments channels a start of `entry` with these `roles` would use."""
    used: set[str] = set()
    for wanted in entry.spec.roles:
        given = roles[wanted.name] if roles and wanted.name in roles else ...
        if given is None:
            continue  # an optional role left out
        if given is ...:  # no pick: every channel the instruments have for it
            used.update(
                item.channel
                for item in scoped_roles(view, scope)
                if item.role == wanted.name and item.channel is not None
            )
        else:
            picks = given if isinstance(given, (tuple, list)) else (given,)
            used.update(pick.channel for pick in picks)
    return used


def _role_blockers(wanted, views: list, view: InstrumentsView | None) -> list[Problem]:
    """What stops one declared role: its shape against the instruments', then each pick."""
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


def _pick_blockers(wanted, role, view: InstrumentsView | None) -> list[Problem]:
    """What stops one channel playing a role: kind, methods, connection, limits, output."""
    name, kind = wanted.name, wanted.kind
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


def _state_of(view: InstrumentsView, name: str) -> str | None:
    for item in view.instruments:
        if item.name == name:
            return item.state
    return None


# the form's parameters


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
    `unknown-parameter`, and for a file (`{"name", "data", "sha256"}` or a `File`; it comes back as the first)
    `missing-file`, `bad-file-name` (`name`: reserved, a forbidden character, a trailing
    dot or space), `wrong-suffix` (`suffixes`), `too-large` (`max_kb`) and `changed`
    (the sha256 no longer matches the data). Text in a number field is
    read by the SDK's `parse_number`; an int takes "3" but not "3.0", and a whole float
    (3.0, not text) is taken as 3. A parameter hidden by its `when` is neither checked nor
    required, as in the SDK. `problems == {}` exactly when the SDK's `fill_values`
    accepts `converted`.
    """
    return check_parameter_specs(entry.spec.parameters, values)


def keep_typed(
    old: Sequence[ParamSpec], new: Sequence[ParamSpec], values: Mapping
) -> dict:
    """The `values` that may stay when `old` becomes `new`: name, type and unit match. A number
    is never converted: anything else takes the new default."""
    was = {s.name: (s.type, s.unit or "") for s in old}
    now = {s.name: (s.type, s.unit or "") for s in new}
    return {n: v for n, v in values.items() if n in now and was.get(n) == now[n]}


def check_parameter_specs(
    parameters: Iterable[ParamSpec], values: Mapping[str, object]
) -> tuple[dict[str, object], dict[str, Problem]]:
    """`check_parameters` for declarations that belong to no entry (a role's
    settings): the SDK's `convert_values`, with a file as the worker takes it."""
    converted, problems = convert_values(parameters, values)
    return wire(converted), dict(problems)


def wire(values: Mapping[str, object]) -> dict[str, object]:
    """The parameters as `start` carries them: a file is `{"name", "data", "sha256"}`,
    its data as base64 text."""
    return {
        name: (
            {
                "name": value.name,
                "data": base64.b64encode(value.data).decode("ascii"),
                "sha256": value.sha256,
            }
            if isinstance(value, File)
            else value
        )
        for name, value in values.items()
    }
