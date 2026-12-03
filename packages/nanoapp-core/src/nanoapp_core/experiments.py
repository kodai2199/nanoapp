"""What can run on a bench: the experiments found in plugin folders, each with the first
thing in its way, and the check of a form's values. Manifests and the bench's view only:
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
from typing import TYPE_CHECKING

from nanoapp_sdk.params import ParameterError, check_value

from nanoapp_core import environments, plugins
from nanoapp_core.declared import role_decls
from nanoapp_core.instruments import State
from nanoapp_core.numtext import parse_number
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
    "wrong-shape",
    "list-too-short",
    "list-too-long",
    "wrong-kind",
    "not-connected",
    "limits-incomplete",
    "no-limits",
    "held",
    "output-not-zero",
    "bench-busy",
)


@dataclass(frozen=True)
class Blocker:
    """Why an experiment cannot start; the window turns the code into words.

    `detail` by code: run-active (experiment name, "" when the bench is lent and none is given),
    not-safe (role, channel), preparing (plugin), missing-role (role, kind), wrong-kind (role,
    kind wanted, kind bound; a fourth item, the methods the bound driver's kind lacks, when the
    kind is the right one), not-connected (role, instrument), limits-incomplete (role),
    no-limits (role), held (role, channel, value, unit: a run left it held and this
    experiment does not use it; role is the bench's name for it, "sources[2]" in a list),
    output-not-zero (role, value), bench-busy (), wrong-shape (role, shape
    the experiment wants: the bench gave a channel for a list or a list for a single role),
    list-too-short (role, have, min), list-too-long (role, have, max). A list role's
    channels are named "role[i]" in the others; an optional role with no channel blocks
    nothing.
    """

    code: str
    detail: tuple = ()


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
    blockers: tuple[Blocker, ...]
    problem: str | None = None
    # column name -> the label people read, as written (a text or one per language); only those
    # that have one
    column_labels: Mapping[str, str | Mapping[str, str]] = field(default_factory=dict)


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
                    column_labels={
                        str(c["name"]): c["label"]
                        for c in declared.get("columns", ())
                        if c.get("label")
                    },
                )
            )
    return found


def _is_ready(plugin: plugins.Plugin) -> Callable[[str], bool]:
    return lambda name: environments.is_ready(name, plugin.folder)


def _roles(entry: Entry) -> tuple[tuple[str, str], ...]:
    return tuple((role.name, role.kind) for role in role_decls(entry.declared))


def blockers(
    entry: Entry,
    view: BenchView | None,
    *,
    running: str | None = None,
    prepared: Callable[[str], bool] | None = None,
    roles: Mapping[str, object] | None = None,
) -> tuple[Blocker, ...]:
    """Everything in the way of starting `entry`, the first reason first.

    Every fact comes from a field of `view`. `prepared` None skips the environment check
    (an `Entry` does not know its folder; `offers` supplies it). `roles` is the request's
    `roles` (role -> None, a pick or a tuple of picks, read by their `.channel`): a held
    channel blocks unless the request would use it; `None`, or a role it does not name,
    means every bench channel of the role.
    """
    found: list[Blocker] = []
    if running is not None or getattr(view, "lent", False):
        found.append(Blocker("run-active", (running or "",)))
    if view is not None:
        for item in view.zero.not_safe:
            found.append(Blocker("not-safe", (item.role, item.channel)))
    if prepared is not None and not prepared(entry.plugin):
        found.append(Blocker("preparing", (entry.plugin,)))
    seen: dict[str, list] = {}
    for item in view.roles if view is not None else ():
        seen.setdefault(item.role or item.name, []).append(item)
    for wanted in role_decls(entry.declared):
        found.extend(_role_blockers(wanted, seen.get(wanted.name, []), view))
    if view is not None:
        used = _used_channels(entry, view, roles)
        for item in view.roles:
            if (
                item.held is not None
                and not item.hold_only
                and item.channel is not None
                and item.channel not in used
            ):
                found.append(Blocker("held", (item.name, item.channel, *item.held)))
    if view is not None and (
        view.zero.state == "running"
        or view.paused
        or any(role.walk is not None for role in view.roles)
    ):
        found.append(Blocker("bench-busy"))
    return tuple(sorted(found, key=lambda item: _ORDER.index(item.code)))


def _used_channels(entry: Entry, view: BenchView, roles) -> set[str]:
    """The bench channels a start of `entry` with these `roles` would use."""
    used: set[str] = set()
    for wanted in role_decls(entry.declared):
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


def _role_blockers(wanted, views: list, view: BenchView | None) -> list[Blocker]:
    """What stops one declared role: its shape against the bench's, then each pick."""
    name, kind = wanted.name, wanted.kind
    listed = [item for item in views if item.index is not None]
    single = [item for item in views if item.index is None]
    if wanted.shape == "list":
        if any(item.channel is not None or item.missing for item in single):
            return [Blocker("wrong-shape", (name, "list"))]
        picks = listed
        found = []
        if len(picks) < wanted.min:
            found.append(Blocker("list-too-short", (name, len(picks), wanted.min)))
        if wanted.max is not None and len(picks) > wanted.max:
            found.append(Blocker("list-too-long", (name, len(picks), wanted.max)))
    else:
        if listed:
            return [Blocker("wrong-shape", (name, wanted.shape))]
        picks = single
        found = []
        if not picks or picks[0].channel is None and picks[0].missing is None:
            # optional: left without a channel, it blocks nothing
            return (
                []
                if wanted.shape == "optional"
                else [Blocker("missing-role", (name, kind))]
            )
    for role in picks:
        found.extend(_pick_blockers(wanted, role, view))
    return found


def _pick_blockers(wanted, role, view: BenchView | None) -> list[Blocker]:
    """What stops one channel playing a role: kind, methods, connection, limits, output."""
    name, kind = role.name, wanted.kind
    if role.channel is None:
        return [Blocker("missing-role", (name, kind))]
    if role.kind != kind:
        return [Blocker("wrong-kind", (name, kind, role.kind))]
    lacking = (
        ()
        if role.kind_methods is None
        else tuple(m for m in wanted.methods if m not in role.kind_methods)
    )
    if lacking:
        return [Blocker("wrong-kind", (name, kind, role.kind, lacking))]
    found = []
    instrument = _instrument_of(role)
    if role.missing is not None:
        found.append(Blocker("not-connected", (name, role.missing[1])))
    elif _state_of(view, instrument) != State.CONNECTED.value:
        found.append(Blocker("not-connected", (name, instrument)))
    if not role.accepted:
        if role.limits_state == "incomplete":
            found.append(Blocker("limits-incomplete", (name,)))
        elif role.limits_state == "none":
            found.append(Blocker("no-limits", (name,)))
    taken = role.held is not None or role.hold_only  # a held channel is taken over
    if role.output is not None and role.output != 0.0 and not taken:
        found.append(Blocker("output-not-zero", (name, role.output)))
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


# the form's values

_FILE_KB = 512  # the largest a file parameter takes unless it says otherwise
_FILE_CEILING_KB = 1024  # the hard ceiling for any file
_WHOLE = re.compile(r"[+-]?[0-9]+")


def check_parameters(
    entry: Entry, values: Mapping[str, object]
) -> tuple[dict[str, object], dict[str, tuple]]:
    """Convert and check what a form holds: `(converted, problems)`.

    `converted` has every parameter without a problem, as `Runner.start` must be given
    it (float for a float, int for an int, bool, str; a parameter left out is its declared
    default). `problems` is `name -> (code, detail)`, `{}` when all is good: `empty`,
    `not-a-number` (text that is no number, or a number that is not finite),
    `not-an-integer`, `below-min` (min, unit), `above-max` (max, unit), `not-a-choice`
    (choices), `wrong-type` (type wanted), `unknown-parameter`, and for a file (`{"name",
    "data", "sha256"}`, see `_file`) `missing-file`, `bad-name` (the name: reserved, a forbidden character, a trailing
    dot or space), `wrong-suffix` (suffixes), `too-large` (max
    kB) and `changed` (the sha256 no longer matches the data). Text in a number field is
    read by `numtext.parse_number`; an int takes "3" but not "3.0", and a whole float
    (3.0, not text) is taken as 3. A parameter hidden by its `when` is neither checked nor
    required, as in the SDK. `problems == {}` exactly when the SDK's `check_values`
    accepts `converted`.
    """
    specs = list(entry.declared.get("parameters", ()))
    names = {spec["name"] for spec in specs}
    problems: dict[str, tuple] = {
        str(key): ("unknown-parameter", ()) for key in values if key not in names
    }
    converted: dict[str, object] = {}
    by_name = {spec["name"]: spec for spec in specs}
    seen: dict[str, tuple[bool, object, tuple | None]] = {}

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
                seen[name] = (True, None, ("missing-file", ()))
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


def _convert(spec: Mapping, value: object) -> tuple[object, tuple | None]:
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
            return None, ("below-min", (low, unit))
        if high is not None and value > high:
            return None, ("above-max", (high, unit))
    elif kind == "bool":
        if not isinstance(value, bool):
            return None, ("wrong-type", (kind,))
    elif not isinstance(value, str):
        return None, ("wrong-type", (kind,))
    choices = spec.get("choices")
    if choices is not None and value not in choices:
        return None, ("not-a-choice", (tuple(choices),))
    try:
        check_value(dict(spec), value)
    except ParameterError as error:  # something the SDK knows and this does not
        return None, ("wrong-type", (str(error),))
    return value, None


_RESERVED = re.compile(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])", re.IGNORECASE)


def _bad_name(name: str) -> bool:
    """A file name Windows or a folder path would not take as it stands: empty, a reserved
    device name (with or without a suffix), one of `<>:"/\\|?*`, a control character, or a
    trailing dot or space."""
    return (
        not name
        or any(
            char in '<>:"/\\|?*' or ord(char) < 32 or ord(char) == 127 for char in name
        )
        or name[-1] in ". "
        or _RESERVED.fullmatch(name.partition(".")[0].rstrip(" ")) is not None
    )


def _file(spec: Mapping, value: object) -> tuple[object, tuple | None]:
    """A file parameter's value `{"name", "data", "sha256"}` (a `path` may come with it
    and is ignored): the converted value carries `data` as base64 text, as the worker takes it."""
    if value is None:
        return None, ("missing-file", ())
    if (
        not isinstance(value, Mapping)
        or not isinstance(value.get("name"), str)
        or not isinstance(value.get("data"), (bytes, bytearray))
    ):
        return None, ("wrong-type", ("file",))
    name, data = value["name"], bytes(value["data"])
    if _bad_name(name):
        return None, ("bad-name", (name,))
    suffixes = tuple(spec.get("suffixes") or ())
    if suffixes and not name.lower().endswith(tuple(s.lower() for s in suffixes)):
        return None, ("wrong-suffix", suffixes)
    limit = min(int(spec.get("max_kb", _FILE_KB)), _FILE_CEILING_KB)
    if len(data) > limit * 1024:
        return None, ("too-large", (limit,))
    given = value.get("sha256")
    digest = hashlib.sha256(data).hexdigest()
    if given is not None and (not isinstance(given, str) or given.lower() != digest):
        return None, ("changed", ())
    return {
        "name": name,
        "data": base64.b64encode(data).decode("ascii"),
        "sha256": digest,
    }, None


def _as_number(kind: str, value: object) -> tuple[object, tuple | None]:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, ("empty", ())
        number = parse_number(text)
        if number is None:
            return None, ("not-a-number", ())
        if kind == "int":
            if not _WHOLE.fullmatch(text):
                return None, ("not-an-integer", ())
            return int(text), None
        return number, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, ("wrong-type", (kind,))
    if isinstance(value, float) and not math.isfinite(value):
        return None, ("not-a-number", ())
    if kind == "int":
        if isinstance(value, float):
            if value != int(value):
                return None, ("not-an-integer", ())
            return int(value), None
        return value, None
    try:
        return float(value), None
    except OverflowError:  # an int too large for a float
        return None, ("not-a-number", ())
