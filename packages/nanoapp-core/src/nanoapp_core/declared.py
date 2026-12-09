"""One shape for a plugin's generated block, plain data.

The block is what the SDK writes into a plugin's manifest (`PluginEntry.declared`). It
describes a driver's kinds (with their data) and the kinds each channel plays, an
experiment's roles, and an analysis's input runs, columns, plots and parameters.
The functions here read it into frozen records, and refuse a malformed block with a
`ValueError` naming the entry and the field. They never change the block:
`worker.check_declared` compares the raw one.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from nanoapp_sdk.kinds import by_name

_SHAPES = ("one", "optional", "list")


class _HasEntries(Protocol):
    """What the label functions read of a `plugins.Plugin` (declared sits below plugins)."""

    @property
    def entries(self) -> Iterable[Any]: ...


@dataclass(frozen=True)
class KindDecl:
    """A kind a driver declares."""

    name: str
    label: str | dict | None = None
    methods: tuple[str, ...] = ()
    limits: tuple[str, ...] = ()
    limit_units: dict = field(default_factory=dict)
    readings: tuple[tuple[str, str, str], ...] = ()
    setting: tuple[str, str, str] | None = None
    level: str | None = None
    bound: str | None = None
    zero: float = 0.0
    safe: str | None = None
    at_end: tuple[str, ...] = ()
    whole_instrument: bool = False
    by_methods: bool = False
    # a reading, limit or setting name -> its label (text, or one text per language)
    field_labels: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def named(cls, name: str) -> KindDecl:
        """A kind known only by its name."""
        return cls(name)


@dataclass(frozen=True)
class Mismatch:
    """Why a channel does not play a role: `code`, and `detail` (names the code is about)."""

    code: str  # "unknown-channel" | "wrong-kind" | "missing-methods"
    detail: tuple[str, ...]


@dataclass(frozen=True)
class DriverDecl:
    kinds: dict[str, KindDecl]  # in declaration order
    channels: dict[str, tuple[str, ...]]  # channel -> names of the kinds it plays

    def offered(self, channel: str | None = None) -> tuple[str, ...]:
        """The kind names `channel` plays; with no channel, every kind the driver has."""
        if channel is not None and channel in self.channels:
            return self.channels[channel]
        return tuple(self.kinds)

    def plays(
        self, channel: str | None, kind: str, methods: Iterable[str]
    ) -> Mismatch | None:
        """None when `channel` plays `kind` with every one of `methods`, else why not.

        No channel means the whole instrument: it plays a kind when some channel does (or when
        the driver has no channels, when the driver has the kind).
        """
        if kind not in self.kinds:
            return Mismatch("wrong-kind", tuple(self.kinds))
        if channel is not None:
            if channel not in self.channels:
                return Mismatch("unknown-channel", tuple(self.channels))
            if kind not in self.channels[channel]:
                return Mismatch("wrong-kind", self.channels[channel])
        elif self.channels and not any(kind in k for k in self.channels.values()):
            return Mismatch("wrong-kind", tuple(self.kinds))
        have = self.kinds[kind].methods
        lacking = tuple(m for m in methods if m not in have)
        if lacking and (have or self.kinds[kind] != KindDecl.named(kind)):
            return Mismatch("missing-methods", lacking)
        return None


@dataclass(frozen=True)
class RoleDecl:
    """An experiment role entry, defaults filled."""

    name: str
    kind: str
    methods: tuple[str, ...]
    shape: str = "one"  # "one" | "optional" | "list"
    min: int = 0
    max: int | None = None
    at_end: tuple[str, ...] | None = None
    settings: tuple[dict, ...] = ()
    label: str | dict | None = None
    help: str | dict | None = None


def _where(block: dict) -> str:
    return f"{block.get('entry', '?')}"


def _strings(block: dict, where: str, value: object, what: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not all(
        isinstance(item, str) for item in value
    ):
        raise ValueError(f"{_where(block)}: {where} {what} must be a list of names")
    return tuple(value)


def _endings(block: dict, where: str, value: object) -> tuple[str, ...]:
    ends = _strings(block, where, value, "at_end")
    if any(end not in ("zero", "keep") for end in ends):
        raise ValueError(
            f'{_where(block)}: {where} at_end may only list "zero" and "keep"'
        )
    return ends


def _number(block: dict, where: str, value: object, what: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{_where(block)}: {where} {what} must be a number")
    return float(value)


def _triple(block: dict, where: str, value: object, what: str) -> tuple[str, str, str]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 3
        or not all(isinstance(item, str) for item in value)
    ):
        raise ValueError(
            f"{_where(block)}: {where} {what} must be (name, unit, method)"
        )
    return (value[0], value[1], value[2])


def _optional_text(block: dict, where: str, value: object, what: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{_where(block)}: {where} {what} must be text")
    return value


def _flag(block: dict, where: str, data: dict, what: str) -> bool:
    value = data.get(what, False)
    if not isinstance(value, bool):
        raise ValueError(f"{_where(block)}: {where} {what} must be true or false")
    return value


def _kind_decl(block: dict, data: object) -> KindDecl:
    """A `Kind.describe()` dict."""
    if not isinstance(data, dict):
        raise ValueError(f"{_where(block)}: each of kinds must be a table")
    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError(f"{_where(block)}: a kind has no name")
    where = f"kind {name}"
    label = data.get("label")
    if label is not None and not isinstance(label, (str, dict)):
        raise ValueError(f"{_where(block)}: {where} label must be text or a table")
    field_labels = data.get("field_labels", {})
    if not isinstance(field_labels, dict) or not all(
        isinstance(v, (str, dict)) for v in field_labels.values()
    ):
        raise ValueError(
            f"{_where(block)}: {where} field_labels must be a table of text or tables"
        )
    units = data.get("limit_units", {})
    if not isinstance(units, dict):
        raise ValueError(f"{_where(block)}: {where} limit_units must be a table")
    readings = data.get("readings", ())
    if not isinstance(readings, (list, tuple)):
        raise ValueError(f"{_where(block)}: {where} readings must be a list")
    setting = data.get("setting")
    if "methods" not in data:
        raise ValueError(f"{_where(block)}: {where} has no methods")
    return KindDecl(
        name=name,
        label=label,
        methods=_strings(block, where, data.get("methods", ()), "methods"),
        limits=_strings(block, where, data.get("limits", ()), "limits"),
        limit_units=dict(units),
        readings=tuple(_triple(block, where, r, "readings") for r in readings),
        setting=None if setting is None else _triple(block, where, setting, "setting"),
        level=_optional_text(block, where, data.get("level"), "level"),
        bound=_optional_text(block, where, data.get("bound"), "bound"),
        zero=_number(block, where, data.get("zero", 0.0), "zero"),
        safe=_optional_text(block, where, data.get("safe"), "safe"),
        at_end=_endings(block, where, data.get("at_end", ())),
        whole_instrument=_flag(block, where, data, "whole_instrument"),
        by_methods=_flag(block, where, data, "by_methods"),
        field_labels=dict(field_labels),
    )


def sdk_kind_label(name: str) -> str | dict | None:
    """The label of a kind the SDK ships (as written: text or one text per language),
    else None."""
    try:
        return _kind_decl({}, by_name(name).describe()).label
    except LookupError, ValueError:
        return None


def driver_kind_labels(plugins: Iterable[_HasEntries]) -> dict[str, str | dict]:
    """The label each kind a found driver declares has, by kind name (the first
    driver, in the order of `plugins`, that gives one wins); damaged blocks add none."""
    labels: dict[str, str | dict] = {}
    for plugin in plugins:
        for entry in plugin.entries:
            if entry.kind != "driver":
                continue
            try:
                kinds = driver_decl(entry.declared).kinds
            except ValueError:
                continue
            for name, decl in kinds.items():
                if decl.label and name not in labels:
                    labels[name] = decl.label
    return labels


def kind_label(name: str, plugins: Iterable[_HasEntries]) -> str | dict | None:
    """The label of kind `name`: the SDK's for a kind it ships, else the one a driver
    in `plugins` declares for it, else None (the caller shows the name)."""
    return sdk_kind_label(name) or driver_kind_labels(plugins).get(name)


def driver_decl(block: dict) -> DriverDecl:
    """The kinds a driver block declares and which of them each channel plays."""
    return _read_driver(block)


def _read_driver(block: dict) -> DriverDecl:
    raw_kinds = block.get("kinds", ())
    raw_channels = block.get("channels", ())
    if not isinstance(raw_kinds, (list, tuple)):
        raise ValueError(f"{_where(block)}: kinds must be a list")
    if not isinstance(raw_channels, (list, tuple)):
        raise ValueError(f"{_where(block)}: channels must be a list")
    kinds = {}
    for data in raw_kinds:
        if isinstance(data, str):
            raise ValueError(f"{_where(block)}: kinds must be tables, not names")
        decl = _kind_decl(block, data)
        if decl.name in kinds:
            raise ValueError(f"{_where(block)}: kind {decl.name} is declared twice")
        kinds[decl.name] = decl
    channels: dict[str, tuple[str, ...]] = {}
    for item in raw_channels:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not item["name"]
        ):
            raise ValueError(f"{_where(block)}: a channel in channels has no name")
        if item["name"] in channels:
            raise ValueError(
                f"{_where(block)}: channel {item['name']} is declared twice"
            )
        played = _strings(
            block, f"channel {item['name']}", item.get("kinds", ()), "kinds"
        )
        for name in played:
            if name not in kinds:
                raise ValueError(
                    f"{_where(block)}: channel {item['name']} plays {name}, "
                    f"which is not among the kinds"
                )
        channels[item["name"]] = played
    return DriverDecl(kinds, channels)


def role_decls(block: dict) -> tuple[RoleDecl, ...]:
    """The roles an experiment block asks for, in order, with defaults filled."""
    return _read_roles(block)


def _read_roles(block: dict) -> tuple[RoleDecl, ...]:
    roles = block.get("roles", ())
    if not isinstance(roles, (list, tuple)):
        raise ValueError(f"{_where(block)}: roles must be a list")
    found = []
    for item in roles:
        if not isinstance(item, dict):
            raise ValueError(f"{_where(block)}: each of roles must be a table")
        name, kind = item.get("name"), item.get("kind")
        if not isinstance(name, str) or not name:
            raise ValueError(f"{_where(block)}: a role has no name")
        where = f"role {name}"
        if "[" in name or "]" in name:
            raise ValueError(
                f"{_where(block)}: {where} name must not have [ or ] "
                f"(they mark one channel of a list: x[0])"
            )
        if any(found_role.name == name for found_role in found):
            raise ValueError(f"{_where(block)}: {where} is declared twice")
        if not isinstance(kind, str) or not kind:
            raise ValueError(f"{_where(block)}: {where} has no kind")
        methods = _strings(block, where, item.get("methods", ()), "methods")
        shape = item.get("shape", "one")
        if not isinstance(shape, str) or shape not in _SHAPES:
            raise ValueError(
                f"{_where(block)}: {where} shape {shape!r} is not one of {list(_SHAPES)}"
            )
        low, high = item.get("min", 0), item.get("max")
        if type(low) is not int:
            raise ValueError(f"{_where(block)}: {where} min must be a whole number")
        if high is not None and type(high) is not int:
            raise ValueError(f"{_where(block)}: {where} max must be a whole number")
        if low < 0:
            raise ValueError(f"{_where(block)}: {where} min must not be negative")
        if high is not None and high < low:
            raise ValueError(f"{_where(block)}: {where} max must not be below min")
        at_end = item.get("at_end")
        settings = item.get("settings", ())
        if not isinstance(settings, (list, tuple)) or not all(
            isinstance(s, dict) for s in settings
        ):
            raise ValueError(
                f"{_where(block)}: {where} settings must be a list of tables"
            )
        found.append(
            RoleDecl(
                name=name,
                kind=kind,
                methods=methods,
                shape=shape,
                min=low,
                max=high,
                at_end=None if at_end is None else _endings(block, where, at_end),
                settings=tuple(settings),
                label=item.get("label"),
                help=item.get("help"),
            )
        )
    return tuple(found)


@dataclass(frozen=True)
class RunsDecl:
    """The runs an analysis reads: the argument that receives them, how many, and the
    columns it asks of each (name -> SI unit), some of which a run may lack."""

    argument: str
    min: int
    max: int | None
    columns: Mapping[str, str]
    optional: tuple[str, ...] = ()


@dataclass(frozen=True)
class ColumnDecl:
    """One column an analysis writes."""

    name: str
    unit: str
    label: str | dict | None = None


@dataclass(frozen=True)
class AnalysisDecl:
    """An analysis entry as its manifest block says it. An analysis has no roles and
    no instruments: it reads finished runs. `columns` and `plots` are empty when a
    `layout` function decides them while it runs."""

    ref: str
    name: str | dict
    runs: RunsDecl
    columns: tuple[ColumnDecl, ...] = ()
    plots: tuple[Any, ...] = ()
    parameters: tuple[dict, ...] = ()
    layout: bool = False
    check: bool = False
    in_name: tuple[str, ...] = ()


def analysis_decl(block: dict) -> AnalysisDecl:
    """What an analysis block declares, defaults filled."""
    name = block.get("name")
    if not isinstance(name, (str, dict)):
        raise ValueError(f"{_where(block)}: the analysis has no name")
    runs = block.get("runs")
    if not isinstance(runs, dict):
        raise ValueError(f"{_where(block)}: runs must be a table")
    argument = runs.get("argument")
    if not isinstance(argument, str) or not argument:
        raise ValueError(f"{_where(block)}: runs has no argument")
    low, high = runs.get("min", 1), runs.get("max")
    if type(low) is not int or low < 0:
        raise ValueError(f"{_where(block)}: runs min must be a whole number")
    if high is not None and (type(high) is not int or high < low):
        raise ValueError(
            f"{_where(block)}: runs max must be a whole number, not below min"
        )
    wanted = runs.get("columns")
    if not isinstance(wanted, dict):
        raise ValueError(f"{_where(block)}: runs columns must be a table")
    units: dict[str, str] = {}
    optional = []
    for column, unit in wanted.items():
        if isinstance(unit, dict):
            if unit.get("optional"):
                optional.append(column)
            unit = unit.get("unit")
        if not isinstance(unit, str):
            raise ValueError(f"{_where(block)}: runs column {column} has no unit")
        units[column] = unit
    columns = block.get("columns", ())
    if not isinstance(columns, (list, tuple)) or not all(
        isinstance(c, dict) and isinstance(c.get("name"), str) for c in columns
    ):
        raise ValueError(f"{_where(block)}: columns must list tables with a name")
    plots = block.get("plots", ())
    if not isinstance(plots, (list, tuple)):
        raise ValueError(f"{_where(block)}: plots must be a list")
    parameters = block.get("parameters", ())
    if not isinstance(parameters, (list, tuple)) or not all(
        isinstance(p, dict) for p in parameters
    ):
        raise ValueError(f"{_where(block)}: parameters must list tables")
    return AnalysisDecl(
        ref=str(block.get("entry", "")),
        name=name,
        runs=RunsDecl(argument, low, high, units, tuple(optional)),
        columns=tuple(
            ColumnDecl(str(c["name"]), str(c.get("unit", "")), c.get("label"))
            for c in columns
        ),
        plots=tuple(plots),
        parameters=tuple(parameters),
        layout=bool(block.get("layout", False)),
        check=bool(block.get("check", False)),
        in_name=_strings(block, "", block.get("in_name", ()), "in_name"),
    )
