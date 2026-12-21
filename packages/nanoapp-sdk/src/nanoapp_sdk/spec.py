"""What a declaration is: one description of an experiment, an analysis or a driver.

One frozen class per thing a block declares (``ExperimentSpec``, ``AnalysisSpec``,
``DriverSpec``, ``KindSpec``, ``RoleSpec``, ``ChannelSpec``, ``ColumnSpec``,
``RunsSpec``, ``ParamSpec``), standard library only. The author's decorators build
them; the manifest holds their ``to_data`` and ``from_data`` reads it back (a damaged
block is refused with ``ManifestError`` naming the entry and the field), and the core
reads them there: a field added to a kind or a role is one edit here, plus its use.
What a parameter's value may be lives in ``nanoapp_sdk.values``.

A class writes itself with ``_dump`` (its fields in declared order, those still at
their default left out) and reads itself with a ``{field: reader}`` table: a field
added to a class is one line in its table, and a test fails when it is missing.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import MISSING, dataclass, field, fields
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

FORMAT = 4  # the format of the blocks written and the only one read
SHAPES = ("one", "optional", "list")
_AT_ENDS = ("zero", "keep")
_TYPES = ("float", "int", "bool", "str", "file", *values.LIST_OF)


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


# --- readers: each takes (value, what) and returns the value or raises ManifestError ---


def _word(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{what} must be text that is not empty")
    return value


def _text(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise ManifestError(f"{what} must be text")
    return value


def _label(value: object, what: str) -> str | dict:
    """A label as written: text, or one text per language."""
    if not isinstance(value, (str, dict)):
        raise ManifestError(f"{what} must be text or a table")
    return value


def _flag(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise ManifestError(f"{what} must be true or false")
    return value


def _number(value: object, what: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ManifestError(f"{what} must be a number")
    return value


def _count(value: object, what: str) -> int:
    if type(value) is not int or value < 0:
        raise ManifestError(f"{what} must be a whole number, 0 or more")
    return value


def _one_of(options: tuple[str, ...]) -> Callable:
    def read(value: object, what: str) -> str:
        if not isinstance(value, str) or value not in options:
            raise ManifestError(f"{what} {value!r} is not one of {list(options)}")
        return value

    return read


def _numbers(value: object, what: str) -> dict:
    table = _table(value, what)
    for key, item in table.items():
        _number(item, f"{what} {key!r}")
    return table


def _list(value: object, what: str) -> list | tuple:
    if not isinstance(value, (list, tuple)):
        raise ManifestError(f"{what} must be a list")
    return value


def _strings(value: object, what: str) -> tuple[str, ...]:
    if not all(isinstance(item, str) for item in _list(value, what)):
        raise ManifestError(f"{what} must list names")
    return tuple(value)


def _at_ends(value: object, what: str) -> tuple[str, ...]:
    ends = _strings(value, what)
    if any(end not in _AT_ENDS for end in ends):
        raise ManifestError(f'{what} may only list "zero" and "keep"')
    return ends


def _triple(value: object, what: str) -> tuple[str, str, str]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ManifestError(f"{what} must be (name, unit, method)")
    return (_text(value[0], what), _text(value[1], what), _text(value[2], what))


def _triples(value: object, what: str) -> tuple[tuple[str, str, str], ...]:
    return tuple(_triple(item, what) for item in _list(value, what))


def _table(value: object, what: str) -> dict:
    if not isinstance(value, Mapping):
        raise ManifestError(f"{what} must be a table")
    return copy.deepcopy(dict(value))


def _labels(value: object, what: str) -> dict:
    table = _table(value, what)
    if not all(isinstance(item, (str, dict)) for item in table.values()):
        raise ManifestError(f"{what} must hold text or tables")
    return table


def _tables(value: object, what: str) -> dict:
    return {key: _table(item, what) for key, item in _table(value, what).items()}


def _any(value: object, what: str) -> Any:
    return copy.deepcopy(value)


def _plots(value: object, what: str) -> tuple[Any, ...]:
    """Plots as written: a pair ``[x, y]``, or a table of options."""
    return copy.deepcopy(tuple(_list(value, what)))


def _optional(read: Callable) -> Callable:
    return lambda value, what: None if value is None else read(value, what)


def _one(cls: type) -> Callable:
    """A reader for one nested table, read by `cls.from_data`."""
    return lambda value, what: cls.from_data(value)


def _each(cls: type) -> Callable:
    """A reader for a list of `cls` tables whose names differ."""

    def read(value: object, what: str) -> tuple:
        items = _list(value, what)
        if not all(isinstance(item, Mapping) for item in items):
            raise ManifestError(f"{what} must list tables")
        found = tuple(cls.from_data(item) for item in items)
        names = [item.name for item in found]
        for name in names:
            if names.count(name) > 1:
                raise ManifestError(f"{cls._noun} {name} is declared twice")
        return found

    return read


# --- writing and reading a class as a table --------------------------------------------


def _plain(value: object) -> object:
    """`value` as the plain data a manifest holds: lists, tables, fresh copies."""
    if hasattr(value, "to_data"):
        return value.to_data()
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    return value


def _dump(obj: Any, always: Iterable[str] = ()) -> dict:
    """The table of a dataclass: its fields in declared order, each left out while it
    holds its default, except a field without one and those `always` names."""
    data: dict = {}
    for item in fields(obj):
        value = getattr(obj, item.name)
        if item.default is not MISSING:
            default = item.default
        elif item.default_factory is not MISSING:
            default = item.default_factory()
        else:
            default = MISSING
        if item.name in always or default is MISSING or value != default:
            data[item.name] = _plain(value)
    return data


class _Data:
    """The reading and writing of a spec as the table the manifest holds.

    A subclass sets `_noun` (named in errors), `_readers` (one reader per field) and
    `_must` (fields written even while at their default), `_needed` (fields a table must
    hold though the class has a default for them); `_check` refuses a table whose
    fields do not fit together.
    """

    _noun: ClassVar[str]
    _readers: ClassVar[dict[str, Callable]]
    _must: ClassVar[tuple[str, ...]] = ()
    _needed: ClassVar[tuple[str, ...]] = ()

    @classmethod
    def from_data(cls, data: object):
        """The spec a table holds, or `ManifestError` naming what is wrong."""
        if not isinstance(data, Mapping):
            raise ManifestError(f"a {cls._noun} must be a table")
        name = data.get("name")
        where = f"{cls._noun} {name}" if isinstance(name, str) and name else cls._noun
        found: dict = {}
        for item in fields(cls):
            if item.name in data:
                read = cls._readers[item.name]
                found[item.name] = read(data[item.name], f"{where} {item.name}")
            elif item.name in cls._needed or (
                item.default is MISSING and item.default_factory is MISSING
            ):
                raise ManifestError(f"{where} has no {item.name}")
        spec = cls(**found)
        spec._check()
        return spec

    def to_data(self) -> dict:
        return _dump(self, self._always())

    def _always(self) -> tuple[str, ...]:
        return self._must

    def _check(self) -> None:
        pass


def _role_name(value: object, what: str) -> str:
    name = _word(value, what)
    if "[" in name or "]" in name:
        raise ManifestError(
            f"{what} must not have [ or ] (they mark one channel of a list: x[0])"
        )
    return name


@dataclass(frozen=True)
class When(_Data):
    """A field that shows only while the field called `name` holds one of `values`."""

    name: str
    values: tuple

    _noun = "when"
    _readers = {"name": _word, "values": lambda value, what: tuple(_list(value, what))}


@dataclass(frozen=True)
class ParamSpec(_Data):
    """One parameter of an experiment, an analysis or a role's settings.

    `type` is "float", "int", "bool", "str", "file" or "list[str]" (also int, float: a
    multi-select, `min` and `max` count what is ticked). `slider` and `step` draw a
    number's slider and arrows. A file has `suffixes` and `max_kb` and no default; `optional` says the value may be None. `label`, `help` and
    `heading` are text, or one text per language. `to_data` is the table the manifest and
    the protocol hold; `from_data` reads it back.
    """

    name: str
    type: str
    suffixes: tuple[str, ...] | None = None  # a file's two come first in the table
    max_kb: int | None = None
    unit: str | None = None
    default: Any = None
    optional: bool = False
    min: float | None = None
    max: float | None = None
    slider: str | None = None  # "linear" or "log"; needs min and max
    step: float | None = None  # arrows move by it
    choices: tuple | None = None
    choice_labels: Mapping[str, Any] | None = None
    label: str | dict | None = None
    help: str | dict | None = None
    heading: str | dict | None = None
    folded: bool = False
    drawing: bool = False  # the heading has a drawing beside its fields
    from_file: str | None = None  # the file field that fills the heading's others
    line: int | None = None  # the number of the Line that holds the field
    when: When | None = None
    remember: str | None = None

    _noun = "parameter"
    _readers = {
        "name": _word,
        "type": _one_of(_TYPES),
        "suffixes": _strings,
        "max_kb": _count,
        "unit": _text,
        "default": _any,
        "optional": _flag,
        "min": _number,
        "max": _number,
        "slider": _one_of(("linear", "log")),
        "step": _number,
        "choices": lambda value, what: tuple(_any(_list(value, what), what)),
        "choice_labels": _table,
        "label": _label,
        "help": _label,
        "heading": _label,
        "folded": _flag,
        "drawing": _flag,
        "from_file": _text,
        "line": _count,
        "when": _one(When),
        "remember": _text,
    }

    def _check(self) -> None:
        if self.step is not None and self.step <= 0:
            raise ManifestError(f"parameter {self.name} step must be above 0")
        if self.slider and (self.min is None or self.max is None):
            raise ManifestError(f"parameter {self.name} slider needs min and max")
        if self.line == 0:
            raise ManifestError(f"parameter {self.name} line counts from 1")

    def convert(
        self, value: object, *, form: bool = False
    ) -> tuple[object, Problem | None]:
        """`(converted, problem)`, exactly one of them None; see `values.convert`."""
        return values.convert(self, value, form)


@dataclass(frozen=True)
class KindSpec(_Data):
    """A kind a driver declares: its methods, limits, readings and setting."""

    name: str
    label: str | dict | None = None
    # reading, limit or setting name -> label (text, or one text per language)
    field_labels: Mapping[str, Any] = field(default_factory=dict)
    methods: tuple[str, ...] = ()
    limits: tuple[str, ...] = ()
    limit_units: Mapping[str, str] = field(default_factory=dict)
    default_limits: Mapping[str, float] = field(default_factory=dict)
    optional_limits: tuple[str, ...] = ()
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
        """A walk may end at zero: the kind has a setting and does not only keep, or it only
        keeps but cannot be 0 (its `zero` is a floor, as the SINE OUT's 4 mV)."""
        keeps = bool(self.at_end) and "zero" not in self.at_end
        return self.setting is not None and (not keeps or self.zero != 0)

    _noun = "kind"
    _must = ("methods", "zero", "at_end")
    _needed = ("methods",)
    _readers = {
        "name": _word,
        "label": _label,
        "field_labels": _labels,
        "methods": _strings,
        "limits": _strings,
        "limit_units": _table,
        "default_limits": _numbers,
        "optional_limits": _strings,
        "readings": _triples,
        "setting": _triple,
        "level": _text,
        "bound": _text,
        "zero": _number,
        "safe": _text,
        "at_end": _at_ends,
        "whole_instrument": _flag,
        "by_methods": _flag,
    }


@dataclass(frozen=True)
class ChannelSpec(_Data):
    """A channel of a driver and the kinds it plays."""

    name: str
    kinds: tuple[str, ...] = ()

    _noun = "channel"
    _must = ("kinds",)
    _readers = {"name": _word, "kinds": _strings}


class _Block(_Data):
    """A block the manifest holds for one entry: its table starts with the entry, the
    `kind` of block and the `format`."""

    kind: ClassVar[str]

    def to_data(self) -> dict:
        data = super().to_data()
        return {"entry": data.pop("entry"), "kind": self.kind, "format": FORMAT, **data}


@dataclass(frozen=True)
class DriverSpec(_Block):
    """A driver entry: the kinds it declares, the channels that play them."""

    entry: str
    name: str | dict
    kinds: tuple[KindSpec, ...] = ()
    channels: tuple[ChannelSpec, ...] = ()
    simulated: bool = False  # the driver only pretends to be an instrument
    discover: bool = False  # the driver lists the instruments it finds
    # switch name -> {"label", "help"?, "default"}: what a channel's card can turn on
    switches: Mapping[str, Any] = field(default_factory=dict)

    kind = "driver"

    def kind_named(self, name: str) -> KindSpec | None:
        return next((k for k in self.kinds if k.name == name), None)

    def switch_values(
        self, chosen: Mapping[str, bool] | None = None
    ) -> dict[str, bool]:
        """Each declared switch's value: the driver's default, then what the file chose.

        The one merge the worker (``driver.switches``) and the core (the facts a form reads) share.
        """
        return {k: v["default"] for k, v in self.switches.items()} | dict(chosen or {})

    def switch_facts(self, chosen: Mapping[str, bool] | None = None) -> dict[str, dict]:
        """``{key: {"label": {"en", "it"}, "on": bool}}`` of the declared switches."""
        on = self.switch_values(chosen)
        facts = {}
        for key, item in self.switches.items():
            label = item["label"]
            label = label if isinstance(label, dict) else {"en": label}
            facts[key] = {
                "label": {"en": label["en"], "it": label.get("it", label["en"])},
                "on": on[key],
            }
        return facts

    def channel_kinds(self, channel: str) -> tuple[str, ...] | None:
        found = next((c for c in self.channels if c.name == channel), None)
        return None if found is None else found.kinds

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

    _noun = "driver"
    _must = ("kinds", "channels")
    _readers = {
        "entry": _word,
        "name": _label,
        "kinds": _each(KindSpec),
        "channels": _each(ChannelSpec),
        "simulated": _flag,
        "discover": _flag,
        "switches": _tables,
    }

    def _check(self) -> None:
        for channel in self.channels:
            for name in channel.kinds:
                if self.kind_named(name) is None:
                    raise ManifestError(
                        f"channel {channel.name} plays {name}, which is not among kinds"
                    )


@dataclass(frozen=True)
class RoleSpec(_Data):
    """An experiment role: an instrument of one kind the experiment asks for."""

    name: str
    kind: str
    methods: tuple[str, ...] = ()
    shape: str = "one"  # "one" | "optional" | "list"
    min: int = 0
    max: int | None = None
    at_end: tuple[str, ...] | None = None  # None: the kind's own
    settings: tuple[ParamSpec, ...] = ()
    label: str | dict | None = None
    help: str | dict | None = None

    _noun = "role"
    _must = ("methods",)
    _readers = {
        "name": _role_name,
        "kind": _word,
        "methods": _strings,
        "shape": _one_of(SHAPES),
        "min": _count,
        "max": _optional(_count),
        "at_end": _at_ends,
        "settings": _each(ParamSpec),
        "label": _label,
        "help": _label,
    }

    def _check(self) -> None:
        if self.max is not None and self.max < self.min:
            raise ManifestError(f"role {self.name} max must not be below min")


@dataclass(frozen=True)
class ColumnSpec(_Data):
    """One column a run, or an analysis, writes."""

    name: str
    unit: str = ""
    label: str | dict | None = None

    _noun = "column"
    _must = ("unit",)
    _readers = {"name": _word, "unit": _text, "label": _label}


class _Measured(_Block):
    """An experiment or an analysis: what they write and what they ask."""

    _shared = {
        "entry": _word,
        "name": _label,
        "columns": _each(ColumnSpec),
        "plots": _plots,
        "layout": _flag,
        "check": _flag,
        "in_name": _strings,
        "parameters": _each(ParamSpec),
    }

    @property
    def units(self) -> dict[str, str]:
        """Column name -> unit, in order (empty when `layout` decides)."""
        return {column.name: column.unit for column in self.columns}

    def _always(self) -> tuple[str, ...]:
        return self._must if self.layout else self._must + ("columns", "plots")


@dataclass(frozen=True)
class ExperimentSpec(_Measured):
    """An experiment entry. `columns` and `plots` are empty when `layout` decides
    them while the run goes."""

    entry: str
    name: str | dict
    roles: tuple[RoleSpec, ...] = ()
    columns: tuple[ColumnSpec, ...] = ()
    plots: tuple[Any, ...] = ()
    layout: bool = False
    check: bool = False
    confirm: bool = False
    plan: bool = False
    drawing: bool = False  # a drawing beside the fields with no heading
    in_name: tuple[str, ...] = ()
    analyses: tuple[str, ...] = ()
    parameters: tuple[ParamSpec, ...] = ()

    kind = "experiment"

    _noun = "experiment"
    _must = ("roles", "parameters")
    _readers = {
        **_Measured._shared,
        "roles": _each(RoleSpec),
        "confirm": _flag,
        "plan": _flag,
        "drawing": _flag,
        "analyses": _strings,
    }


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
    def from_data(cls, data: object) -> RunsSpec:
        if not isinstance(data, Mapping):
            raise ManifestError("runs must be a table")
        wanted = _table(data.get("columns"), "runs columns")
        units: dict[str, str] = {}
        optional: list[str] = []
        for column, unit in wanted.items():
            if isinstance(unit, dict):
                if unit.get("optional"):
                    optional.append(column)
                unit = unit.get("unit")
            units[column] = _text(unit, f"runs column {column} unit")
        low = _count(data.get("min", 1), "runs min")
        high = _optional(_count)(data.get("max"), "runs max")
        if high is not None and high < low:
            raise ManifestError("runs max must not be below min")
        return cls(
            _word(data.get("argument"), "runs argument"),
            low,
            high,
            units,
            tuple(optional),
        )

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
class AnalysisSpec(_Measured):
    """An analysis entry. An analysis has no roles and no instruments: it reads
    finished runs. `columns` and `plots` are empty when `layout` decides them."""

    entry: str
    name: str | dict
    runs: RunsSpec
    columns: tuple[ColumnSpec, ...] = ()
    plots: tuple[Any, ...] = ()
    layout: bool = False
    check: bool = False
    in_name: tuple[str, ...] = ()
    parameters: tuple[ParamSpec, ...] = ()

    kind = "analysis"
    roles: ClassVar[tuple[RoleSpec, ...]] = ()  # the engine and the form ask for them

    _noun = "analysis"
    _must = ("parameters",)
    _readers = {**_Measured._shared, "runs": _one(RunsSpec)}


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
        raise ManifestError("a generated block must be a table")
    entry = block.get("entry", "?")
    kind = block.get("kind")
    reader = _BY_KIND.get(kind) if isinstance(kind, str) else None
    try:
        if reader is None:
            raise ManifestError(f"kind {kind!r} is not experiment, driver or analysis")
        version = block.get("format")
        if type(version) is not int or version != FORMAT:
            raise ManifestError(
                f"out of date (it has format {version!r}, SDK writes {FORMAT})"
            )
        return reader.from_data(block)
    except ManifestError as error:
        raise ManifestError(f"{entry}: {error}") from None
