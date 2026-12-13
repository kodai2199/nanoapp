"""What a declaration is: one description of an experiment, an analysis or a driver.

One frozen class per thing a block declares (``ExperimentSpec``, ``AnalysisSpec``,
``DriverSpec``, ``KindSpec``, ``RoleSpec``, ``ChannelSpec``, ``ColumnSpec``,
``RunsSpec``, ``ParamSpec``), standard library only. The author's decorators build
them; the manifest holds their ``to_data`` and ``from_data`` reads it back (a damaged
block is refused with ``ManifestError`` naming the entry and the field), and the core
reads them there: a field added to a kind or a role is one edit here, plus its use.
What a parameter's value may be lives in ``nanoapp_sdk.values``.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from nanoapp_sdk import values
from nanoapp_sdk.problem import Problem

__all__ = [
    "AnalysisSpec",
    "ChannelSpec",
    "ColumnSpec",
    "DriverSpec",
    "ExperimentSpec",
    "FORMAT",
    "KindSpec",
    "ManifestError",
    "ParamSpec",
    "RoleSpec",
    "RunsSpec",
    "Spec",
    "When",
    "spec_from_data",
]

FORMAT = 2  # the format of the blocks written and the only one read
SHAPES = ("one", "optional", "list")
_AT_ENDS = ("zero", "keep")


class ManifestError(ValueError):
    """A manifest cannot be used. The message names the file and the key.

    Example:

        >>> from nanoapp_sdk.tooling import manifest
        >>> try:
        ...     manifest.Manifest.read("/no/such/plugin/folder")
        ... except manifest.ManifestError as error:
        ...     print("does not exist" in str(error))
        True
    """


def _fail(message: str) -> ManifestError:
    return ManifestError(message)


def _strings(value: object, what: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not all(
        isinstance(item, str) for item in value
    ):
        raise _fail(f"{what} must be a list of names")
    return tuple(value)


def _at_ends(value: object, where: str) -> tuple[str, ...]:
    ends = _strings(value, f"{where} at_end")
    if any(end not in _AT_ENDS for end in ends):
        raise _fail(f'{where} at_end may only list "zero" and "keep"')
    return ends


def _text(value: object, what: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise _fail(f"{what} must be text")
    return value


def _label(value: object, what: str) -> str | dict | None:
    """A label as written: text, or one text per language."""
    if value is not None and not isinstance(value, (str, dict)):
        raise _fail(f"{what} must be text or a table")
    return value


def _tables(value: object, what: str) -> tuple[dict, ...]:
    if not isinstance(value, (list, tuple)) or not all(
        isinstance(item, dict) for item in value
    ):
        raise _fail(f"{what} must be a list of tables")
    return tuple(value)


def _params(value: object, what: str) -> tuple[ParamSpec, ...]:
    return tuple(ParamSpec.from_data(table) for table in _tables(value, what))


def _flag(data: dict, key: str, where: str) -> bool:
    value = data.get(key, False)
    if not isinstance(value, bool):
        raise _fail(f"{where} {key} must be true or false")
    return value


def _triple(value: object, what: str) -> tuple[str, str, str]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 3
        or not all(isinstance(item, str) for item in value)
    ):
        raise _fail(f"{what} must be (name, unit, method)")
    return (value[0], value[1], value[2])


@dataclass(frozen=True)
class KindSpec:
    """A kind a driver declares: its methods, limits, readings and setting."""

    name: str
    label: str | dict | None = None
    # reading, limit or setting name -> label (text, or one text per language)
    field_labels: Mapping[str, Any] = field(default_factory=dict)
    methods: tuple[str, ...] = ()
    limits: tuple[str, ...] = ()
    limit_units: Mapping[str, str] = field(default_factory=dict)
    readings: tuple[tuple[str, str, str], ...] = ()
    setting: tuple[str, str, str] | None = None
    level: str | None = None
    bound: str | None = None
    zero: float = 0.0
    safe: str | None = None
    at_end: tuple[str, ...] = ()
    whole_instrument: bool = False
    by_methods: bool = False

    @property
    def limit_pairs(self) -> tuple[tuple[str, str], ...]:
        """``(limit, unit)`` in declaration order; no unit is ``""``."""
        return tuple((limit, self.limit_units.get(limit, "")) for limit in self.limits)

    @property
    def zeroable(self) -> bool:
        """A walk may end at zero: the kind has a setting and does not only keep."""
        return self.setting is not None and not (
            self.at_end and "zero" not in self.at_end
        )

    @classmethod
    def from_data(cls, data: object) -> KindSpec:
        if not isinstance(data, dict):
            raise _fail("each kinds item must be a table")
        name = data.get("name")
        if not isinstance(name, str) or not name:
            raise _fail("kind has no name")
        where = f"kind {name}"
        labels = data.get("field_labels", {})
        if not isinstance(labels, dict) or not all(
            isinstance(v, (str, dict)) for v in labels.values()
        ):
            raise _fail(f"{where} field_labels must be a table of text or tables")
        units = data.get("limit_units", {})
        if not isinstance(units, dict):
            raise _fail(f"{where} limit_units must be a table")
        readings = data.get("readings", ())
        if not isinstance(readings, (list, tuple)):
            raise _fail(f"{where} readings must be a list")
        setting = data.get("setting")
        if "methods" not in data:
            raise _fail(f"{where} has no methods")
        zero = data.get("zero", 0.0)
        if (
            isinstance(zero, bool)
            or not isinstance(zero, (int, float))
            or not math.isfinite(zero)
        ):
            raise _fail(f"{where} zero must be a number")
        return cls(
            name=name,
            label=_label(data.get("label"), f"{where} label"),
            field_labels=dict(labels),
            methods=_strings(data["methods"], f"{where} methods"),
            limits=_strings(data.get("limits", ()), f"{where} limits"),
            limit_units=dict(units),
            readings=tuple(_triple(r, f"{where} readings") for r in readings),
            setting=None if setting is None else _triple(setting, f"{where} setting"),
            level=_text(data.get("level"), f"{where} level"),
            bound=_text(data.get("bound"), f"{where} bound"),
            zero=float(zero),
            safe=_text(data.get("safe"), f"{where} safe"),
            at_end=_at_ends(data.get("at_end", ()), where),
            whole_instrument=_flag(data, "whole_instrument", where),
            by_methods=_flag(data, "by_methods", where),
        )

    def to_data(self) -> dict:
        """The block as written: empty keys left out, except name, methods, zero and
        at_end."""
        data: dict = {"name": self.name}
        for key, value in (
            ("label", self.label),
            ("field_labels", dict(self.field_labels)),
            ("methods", list(self.methods)),
            ("limits", list(self.limits)),
            ("limit_units", dict(self.limit_units)),
            ("readings", [list(r) for r in self.readings]),
            ("setting", None if self.setting is None else list(self.setting)),
            ("level", self.level),
            ("bound", self.bound),
            ("zero", float(self.zero)),
            ("safe", self.safe),
            ("at_end", list(self.at_end)),
            ("whole_instrument", self.whole_instrument),
            ("by_methods", self.by_methods),
        ):
            if key in ("name", "methods", "zero", "at_end") or value:
                data[key] = value
        return data


@dataclass(frozen=True)
class ChannelSpec:
    """A channel of a driver and the kinds it plays."""

    name: str
    kinds: tuple[str, ...] = ()


@dataclass(frozen=True)
class DriverSpec:
    """A driver entry: the kinds it declares, the channels that play them."""

    entry: str
    name: str | dict
    kinds: tuple[KindSpec, ...] = ()
    channels: tuple[ChannelSpec, ...] = ()
    simulated: bool = False  # the driver only pretends to be an instrument
    discover: bool = False  # the driver lists the instruments it finds

    kind = "driver"

    def kind_named(self, name: str) -> KindSpec | None:
        return next((k for k in self.kinds if k.name == name), None)

    def channel_kinds(self, channel: str) -> tuple[str, ...] | None:
        found = next((c for c in self.channels if c.name == channel), None)
        return None if found is None else found.kinds

    def offered(self, channel: str | None = None) -> tuple[str, ...]:
        """The kind names `channel` plays; no channel (or an unknown one), every kind
        the driver has."""
        played = None if channel is None else self.channel_kinds(channel)
        return tuple(k.name for k in self.kinds) if played is None else played

    def plays(
        self, channel: str | None, kind: str, methods: Iterable[str]
    ) -> Problem | None:
        """None when `channel` plays `kind` with every one of `methods`, else why not: a
        `Problem` (`wrong-kind`: `kinds`, `unknown-channel`: `channels`, `missing-methods`:
        `lacking`).

        No channel means the whole instrument: it plays a kind some channel does (or,
        when the driver has no channels, when the driver has the kind).
        """
        spec = self.kind_named(kind)
        every = tuple(k.name for k in self.kinds)
        if spec is None:
            return Problem("wrong-kind", {"kinds": list(every)})
        if channel is not None:
            played = self.channel_kinds(channel)
            if played is None:
                return Problem(
                    "unknown-channel", {"channels": [c.name for c in self.channels]}
                )
            if kind not in played:
                return Problem("wrong-kind", {"kinds": list(played)})
        elif self.channels and not any(kind in c.kinds for c in self.channels):
            return Problem("wrong-kind", {"kinds": list(every)})
        lacking = tuple(m for m in methods if m not in spec.methods)
        if lacking and (spec.methods or spec != KindSpec(kind)):
            return Problem("missing-methods", {"lacking": list(lacking)})
        return None

    @classmethod
    def from_data(cls, block: dict) -> DriverSpec:
        raw_kinds = block.get("kinds", ())
        raw_channels = block.get("channels", ())
        if not isinstance(raw_kinds, (list, tuple)):
            raise _fail("kinds must be a list")
        if not isinstance(raw_channels, (list, tuple)):
            raise _fail("channels must be a list")
        kinds: list[KindSpec] = []
        for data in raw_kinds:
            if isinstance(data, str):
                raise _fail("kinds must be tables, not names")
            kind = KindSpec.from_data(data)
            if any(kind.name == other.name for other in kinds):
                raise _fail(f"kind {kind.name} is declared twice")
            kinds.append(kind)
        channels: list[ChannelSpec] = []
        for item in raw_channels:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not item["name"]
            ):
                raise _fail("a channel in channels has no name")
            name = item["name"]
            if any(name == other.name for other in channels):
                raise _fail(f"channel {name} is declared twice")
            played = _strings(item.get("kinds", ()), f"channel {name} kinds")
            for kind_name in played:
                if not any(kind_name == k.name for k in kinds):
                    raise _fail(
                        f"channel {name} plays {kind_name}, which is not among kinds"
                    )
            channels.append(ChannelSpec(name, played))
        return cls(
            entry=_entry(block),
            name=_title(block),
            kinds=tuple(kinds),
            channels=tuple(channels),
            simulated=_flag(block, "simulated", "driver"),
            discover=_flag(block, "discover", "driver"),
        )

    def to_data(self) -> dict:
        data: dict = {
            "entry": self.entry,
            "kind": "driver",
            "format": FORMAT,
            "name": self.name,
            "kinds": [k.to_data() for k in self.kinds],
            "channels": [
                {"name": c.name, "kinds": list(c.kinds)} for c in self.channels
            ],
        }
        if self.simulated:
            data["simulated"] = True
        if self.discover:
            data["discover"] = True
        return data


@dataclass(frozen=True)
class RoleSpec:
    """An experiment role: an instrument of one kind the experiment asks for."""

    name: str
    kind: str
    methods: tuple[str, ...]
    shape: str = "one"  # "one" | "optional" | "list"
    min: int = 0
    max: int | None = None
    at_end: tuple[str, ...] | None = None  # None: the kind's own
    settings: tuple[ParamSpec, ...] = ()
    label: str | dict | None = None
    help: str | dict | None = None

    @classmethod
    def from_data(cls, item: object) -> RoleSpec:
        if not isinstance(item, dict):
            raise _fail("each roles item must be a table")
        name, kind = item.get("name"), item.get("kind")
        if not isinstance(name, str) or not name:
            raise _fail("a role has no name")
        where = f"role {name}"
        if "[" in name or "]" in name:
            raise _fail(
                f"{where} name must not have [ or ] "
                f"(they mark one channel of a list: x[0])"
            )
        if not isinstance(kind, str) or not kind:
            raise _fail(f"{where} has no kind")
        shape = item.get("shape", "one")
        if not isinstance(shape, str) or shape not in SHAPES:
            raise _fail(f"{where} shape {shape!r} is not one of {list(SHAPES)}")
        low, high = item.get("min", 0), item.get("max")
        if type(low) is not int:
            raise _fail(f"{where} min must be a whole number")
        if high is not None and type(high) is not int:
            raise _fail(f"{where} max must be a whole number")
        if low < 0:
            raise _fail(f"{where} min must not be negative")
        if high is not None and high < low:
            raise _fail(f"{where} max must not be below min")
        at_end = item.get("at_end")
        return cls(
            name=name,
            kind=kind,
            methods=_strings(item.get("methods", ()), f"{where} methods"),
            shape=shape,
            min=low,
            max=high,
            at_end=None if at_end is None else _at_ends(at_end, where),
            settings=_params(item.get("settings", ()), f"{where} settings"),
            label=item.get("label"),
            help=item.get("help"),
        )

    def to_data(self) -> dict:
        data: dict = {
            "name": self.name,
            "kind": self.kind,
            "methods": list(self.methods),
        }
        if self.shape != "one":
            data["shape"] = self.shape
        if self.min:
            data["min"] = self.min
        if self.max is not None:
            data["max"] = self.max
        if self.at_end is not None:
            data["at_end"] = list(self.at_end)
        if self.settings:
            data["settings"] = [s.to_data() for s in self.settings]
        for key in ("label", "help"):
            if getattr(self, key) is not None:
                data[key] = getattr(self, key)
        return data


@dataclass(frozen=True)
class ColumnSpec:
    """One column a run, or an analysis, writes."""

    name: str
    unit: str
    label: str | dict | None = None

    @classmethod
    def from_data(cls, item: object) -> ColumnSpec:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise _fail("columns must list tables with a name")
        return cls(str(item["name"]), str(item.get("unit", "")), item.get("label"))

    def to_data(self) -> dict:
        data: dict = {"name": self.name, "unit": self.unit}
        if self.label is not None:
            data["label"] = self.label
        return data


def _columns(block: dict) -> tuple[ColumnSpec, ...]:
    raw = block.get("columns", ())
    if not isinstance(raw, (list, tuple)):
        raise _fail("columns must list tables with a name")
    return tuple(ColumnSpec.from_data(item) for item in raw)


def _plots(block: dict) -> tuple[Any, ...]:
    """Plots as written: a pair ``[x, y]``, or a table of options."""
    plots = block.get("plots", ())
    if not isinstance(plots, (list, tuple)):
        raise _fail("plots must be a list")
    return tuple(plots)


def _entry(block: dict) -> str:
    entry = block.get("entry")
    if not isinstance(entry, str) or not entry:
        raise _fail("a generated block has no entry")
    return entry


def _title(block: dict) -> str | dict:
    name = block.get("name")
    if not isinstance(name, (str, dict)):
        raise _fail("it has no name")
    return name


@dataclass(frozen=True)
class ExperimentSpec:
    """An experiment entry. `columns` and `plots` are empty when `layout` decides
    them while the run goes."""

    entry: str
    name: str | dict
    roles: tuple[RoleSpec, ...] = ()
    columns: tuple[ColumnSpec, ...] = ()
    plots: tuple[Any, ...] = ()
    parameters: tuple[ParamSpec, ...] = ()
    layout: bool = False
    check: bool = False
    confirm: bool = False
    in_name: tuple[str, ...] = ()
    analyses: tuple[str, ...] = ()

    kind = "experiment"

    @property
    def units(self) -> dict[str, str]:
        """Column name -> unit, in order (empty when `layout` decides)."""
        return {column.name: column.unit for column in self.columns}

    @classmethod
    def from_data(cls, block: dict) -> ExperimentSpec:
        roles = block.get("roles", ())
        if not isinstance(roles, (list, tuple)):
            raise _fail("roles must be a list")
        found: list[RoleSpec] = []
        for item in roles:
            role = RoleSpec.from_data(item)
            if any(role.name == other.name for other in found):
                raise _fail(f"role {role.name} declared twice")
            found.append(role)
        return cls(
            entry=_entry(block),
            name=_title(block),
            roles=tuple(found),
            columns=_columns(block),
            plots=_plots(block),
            parameters=_params(block.get("parameters", ()), "parameters"),
            layout=bool(block.get("layout", False)),
            check=bool(block.get("check", False)),
            confirm=bool(block.get("confirm", False)),
            in_name=_strings(block.get("in_name", ()), "in_name"),
            analyses=_strings(block.get("analyses", ()), "analyses"),
        )

    def to_data(self) -> dict:
        data: dict = {
            "entry": self.entry,
            "kind": "experiment",
            "format": FORMAT,
            "name": self.name,
            "roles": [r.to_data() for r in self.roles],
        }
        if not self.layout:
            data["columns"] = [c.to_data() for c in self.columns]
            data["plots"] = [_plot_data(p) for p in self.plots]
        for key in ("layout", "check", "confirm"):
            if getattr(self, key):
                data[key] = True
        if self.in_name:
            data["in_name"] = list(self.in_name)
        if self.analyses:
            data["analyses"] = list(self.analyses)
        data["parameters"] = [p.to_data() for p in self.parameters]
        return data


def _plot_data(plot: Any) -> Any:
    return dict(plot) if isinstance(plot, dict) else list(plot)


@dataclass(frozen=True)
class RunsSpec:
    """The runs an analysis reads: the argument that receives them, how many, and the
    columns it asks of each (name -> SI unit), some of which a run may lack."""

    argument: str
    min: int = 1
    max: int | None = None
    columns: Mapping[str, str] = field(default_factory=dict)
    optional: tuple[str, ...] = ()

    @classmethod
    def from_data(cls, runs: object) -> RunsSpec:
        if not isinstance(runs, dict):
            raise _fail("runs must be a table")
        argument = runs.get("argument")
        if not isinstance(argument, str) or not argument:
            raise _fail("runs has no argument")
        low, high = runs.get("min", 1), runs.get("max")
        if type(low) is not int or low < 0:
            raise _fail("runs min must be a whole number")
        if high is not None and (type(high) is not int or high < low):
            raise _fail("runs max must be a whole number, not below min")
        wanted = runs.get("columns")
        if not isinstance(wanted, dict):
            raise _fail("runs columns must be a table")
        units: dict[str, str] = {}
        optional: list[str] = []
        for column, unit in wanted.items():
            if isinstance(unit, dict):
                if unit.get("optional"):
                    optional.append(column)
                unit = unit.get("unit")
            if not isinstance(unit, str):
                raise _fail(f"runs column {column} has no unit")
            units[column] = unit
        return cls(argument, low, high, units, tuple(optional))

    def to_data(self) -> dict:
        data: dict = {"argument": self.argument, "min": self.min}
        if self.max is not None:
            data["max"] = self.max
        data["columns"] = {
            name: {"unit": unit, "optional": True} if name in self.optional else unit
            for name, unit in self.columns.items()
        }
        return data


@dataclass(frozen=True)
class AnalysisSpec:
    """An analysis entry. An analysis has no roles and no instruments: it reads
    finished runs. `columns` and `plots` are empty when `layout` decides them."""

    entry: str
    name: str | dict
    runs: RunsSpec
    columns: tuple[ColumnSpec, ...] = ()
    plots: tuple[Any, ...] = ()
    parameters: tuple[ParamSpec, ...] = ()
    layout: bool = False
    check: bool = False
    in_name: tuple[str, ...] = ()

    kind = "analysis"
    roles: ClassVar[tuple[RoleSpec, ...]] = ()  # the engine and the form ask for them

    @property
    def units(self) -> dict[str, str]:
        """Column name -> unit, in order (empty when `layout` decides)."""
        return {column.name: column.unit for column in self.columns}

    @classmethod
    def from_data(cls, block: dict) -> AnalysisSpec:
        return cls(
            entry=_entry(block),
            name=_title(block),
            runs=RunsSpec.from_data(block.get("runs")),
            columns=_columns(block),
            plots=_plots(block),
            parameters=_params(block.get("parameters", ()), "parameters"),
            layout=bool(block.get("layout", False)),
            check=bool(block.get("check", False)),
            in_name=_strings(block.get("in_name", ()), "in_name"),
        )

    def to_data(self) -> dict:
        data: dict = {
            "entry": self.entry,
            "kind": "analysis",
            "format": FORMAT,
            "name": self.name,
            "runs": self.runs.to_data(),
        }
        if not self.layout:
            data["columns"] = [c.to_data() for c in self.columns]
            data["plots"] = [_plot_data(p) for p in self.plots]
        for key in ("layout", "check"):
            if getattr(self, key):
                data[key] = True
        if self.in_name:
            data["in_name"] = list(self.in_name)
        data["parameters"] = [p.to_data() for p in self.parameters]
        return data


Spec = ExperimentSpec | DriverSpec | AnalysisSpec
_BY_KIND = {
    "experiment": ExperimentSpec,
    "driver": DriverSpec,
    "analysis": AnalysisSpec,
}


def spec_from_data(block: object) -> Spec:
    """Read one generated block: the right spec for its ``kind``, or ``ManifestError``
    naming the entry and the field that is wrong."""
    if not isinstance(block, dict):
        raise _fail("a generated block must be a table")
    entry = block.get("entry", "?")
    reader = _BY_KIND.get(block.get("kind"))
    try:
        if reader is None:
            raise _fail(
                f"kind {block.get('kind')!r} is not experiment, driver or analysis"
            )
        version = block.get("format")
        if type(version) is not int or version != FORMAT:
            raise _fail(f"out of date (it has format {version!r}, SDK writes {FORMAT})")
        return reader.from_data(block)
    except ManifestError as error:
        raise ManifestError(f"{entry}: {error}") from None


@dataclass(frozen=True)
class When:
    """A field that shows only while the field called `name` holds one of `values`."""

    name: str
    values: tuple

    def to_data(self) -> dict:
        return {"name": self.name, "values": list(self.values)}


@dataclass(frozen=True)
class ParamSpec:
    """One parameter of an experiment, an analysis or a role's settings.

    `type` is "float", "int", "bool", "str" or "file". A file has `suffixes` and
    `max_kb` and no default; `optional` says the value may be None. `label`, `help` and
    `group` are text, or one text per language. `to_data` is the table the manifest and
    the protocol hold; `from_data` reads it back.

    """

    name: str
    type: str
    unit: str | None = None
    default: Any = None
    optional: bool = False
    min: float | None = None
    max: float | None = None
    choices: tuple | None = None
    choice_labels: Mapping[str, Any] | None = None
    label: str | dict | None = None
    help: str | dict | None = None
    group: str | dict | None = None
    folded: bool = False
    when: When | None = None
    remember: str | None = None
    suffixes: tuple[str, ...] | None = None
    max_kb: int | None = None

    def to_data(self) -> dict:
        """The table the manifest and the protocol hold: only what is set, in order."""
        data: dict = {"name": self.name, "type": self.type}
        if self.type == "file":
            order = ("suffixes", "max_kb")
        else:
            order = (
                "unit",
                "default",
                "optional",
                "min",
                "max",
                "choices",
                "choice_labels",
            )
        for key in order:
            value = getattr(self, key)
            if value is None or (key == "optional" and not value):
                continue
            data[key] = list(value) if key in ("suffixes", "choices") else value
        for key in ("label", "help", "group"):
            if getattr(self, key) is not None:
                data[key] = getattr(self, key)
        if self.folded:
            data["folded"] = True
        if self.when is not None:
            data["when"] = self.when.to_data()
        if self.remember is not None:
            data["remember"] = self.remember
        return copy.deepcopy(data)

    @classmethod
    def from_data(cls, data: object) -> ParamSpec:
        """The parameter a table holds, or `ManifestError` naming what is wrong."""
        if not isinstance(data, Mapping):
            raise ManifestError("each parameters item must be a table")
        name, kind = data.get("name"), data.get("type")
        if not isinstance(name, str) or not name:
            raise ManifestError("a parameter has no name")
        if kind not in ("float", "int", "bool", "str", "file"):
            raise ManifestError(f"parameter {name} has the type {kind!r}")
        fields = {key: data[key] for key in cls.__dataclass_fields__ if key in data}
        when = fields.pop("when", None)
        if when is not None:
            if not isinstance(when, Mapping) or not isinstance(when.get("name"), str):
                raise ManifestError(f"parameter {name} when must name a field")
            fields["when"] = When(when["name"], tuple(when.get("values", ())))
        for key in ("choices", "suffixes"):
            if fields.get(key) is not None:
                fields[key] = tuple(fields[key])
        return cls(**copy.deepcopy(fields))

    def convert(
        self, value: object, *, form: bool = False
    ) -> tuple[object, Problem | None]:
        """`(converted, problem)`, exactly one of them None; see `values.convert`."""
        return values.convert(self, value, form)
