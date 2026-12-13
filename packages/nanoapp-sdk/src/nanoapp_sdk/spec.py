"""What a declaration is: the one description of an experiment, an analysis or a driver.

One frozen class per thing a block declares (``ExperimentSpec``, ``AnalysisSpec``,
``DriverSpec``, ``KindSpec``, ``RoleSpec``, ``ChannelSpec``, ``ColumnSpec``,
``RunsSpec``, ``ParamSpec``), standard library only. The author's decorators build
them, the manifest is their ``to_data`` and is read back with ``from_data`` (a damaged
block is refused with ``ManifestError`` naming the entry and the field), and the core
reads them from there: a field added to a kind or a role is one edit here, plus its use.

The rules on a parameter's value live here too: ``parse_number``, ``ParamSpec.convert``
(the one conversion), ``resolve`` (the one place a ``when`` is followed) and
``convert_values``, ``check_values`` and ``fill_values``. This is the public door: the
core imports declarations from here and from no private module of the SDK's.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import math
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.problem import Problem

__all__ = [
    "AnalysisSpec",
    "ChannelSpec",
    "ColumnSpec",
    "DriverSpec",
    "ExperimentSpec",
    "FORMAT",
    "File",
    "KindSpec",
    "ManifestError",
    "ParamSpec",
    "RoleSpec",
    "RunsSpec",
    "Spec",
    "When",
    "as_number",
    "check_value",
    "check_values",
    "convert_values",
    "file_name_problem",
    "fill_values",
    "parse_number",
    "resolve",
    "sentences",
    "shown_values",
    "spec_from_data",
]

DEFAULT_MAX_KB = 512  # what a file may weigh unless the author says otherwise
MAX_KB = 1024  # the hard ceiling for any file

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


# --- a file the operator chose ---------------------------------------------------------


class File:
    """A file chosen by the operator, as a parameter's value: its name and its bytes.

    ``File(name, data)``; ``name`` is a plain file name (no folders, no control
    characters, something before the suffix), else ``ParameterError``. ``.text`` is the content as UTF-8 text (a leading byte-order
    mark is dropped; anything else raises ``ParameterError``), ``.sha256`` the hex hash
    of the bytes and ``.size`` their number.

    Example:

        >>> from nanoapp_sdk import File
        >>> file = File("v.csv", b"1,2\\n")
        >>> file.text, file.size
        ('1,2\\n', 4)
        >>> file.sha256[:8]
        '52186c93'
    """

    __slots__ = ("name", "data")

    def __init__(self, name: str, data: bytes):
        if not isinstance(name, str) or not name:
            raise TypeError(f"a File needs a name, text; got {name!r}")
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError(
                f"a File needs its data as bytes; got {type(data).__name__}"
            )
        problem = file_name_problem(name)
        if problem:
            raise ParameterError(
                f"file name {name!r} {problem}; give the file's name, not its path, "
                "for example 'voltages.csv'"
            )
        self.name = name
        self.data = bytes(data)

    @property
    def text(self) -> str:
        try:
            return self.data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ParameterError(f"file '{self.name}' is not UTF-8 text") from None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def size(self) -> int:
        return len(self.data)

    def __eq__(self, other):
        if not isinstance(other, File):
            return NotImplemented
        return (self.name, self.data) == (other.name, other.data)

    def __hash__(self):
        return hash((self.name, self.data))

    def __repr__(self):
        return f"File({self.name!r}, {self.size} bytes)"


_FORBIDDEN = frozenset('<>:"|?*')
_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"{device}{n}" for device in ("COM", "LPT") for n in range(1, 10)]
)


def file_name_problem(name: str) -> str | None:
    """Why ``name`` is not a plain file name, or None when it is."""
    if not name:
        return "is empty"
    if "/" in name or "\\" in name:
        return "has a folder separator"
    if name in (".", ".."):
        return "is a folder reference"
    if len(name) > 1 and name[0].isascii() and name[0].isalpha() and name[1] == ":":
        return "starts with a drive letter"
    if any(unicodedata.category(char) == "Cc" for char in name):
        return "has a control character"
    if "." in name and not name[: name.rfind(".")]:
        return "has nothing before its suffix"
    if any(char in _FORBIDDEN for char in name):
        return 'has a character some systems cannot save (one of <>:"|?*)'
    if name[-1] in ". ":
        return "ends with a dot or a space"
    if name.split(".")[0].rstrip(" ").upper() in _RESERVED:
        return "is a name Windows keeps for devices"
    return None


def kind_of(value, kind: str):
    """``kind`` if ``value`` is acceptable for that type (floats must be finite), else None."""
    if kind == "bool":
        ok = isinstance(value, bool)
    elif kind == "int":
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif kind == "float":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        try:
            ok = ok and math.isfinite(value)
        except OverflowError:  # an int too large for a float
            ok = False
    else:
        ok = isinstance(value, str)
    return kind if ok else None


def describe_type(kind: str) -> str:
    return {
        "float": "finite number",
        "int": "whole number",
        "bool": "True or False",
        "str": "text",
    }[kind]


# --- the value of a parameter ---------------------------------------------------------

_TYPED = re.compile(r"[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?")
_WHOLE = re.compile(r"[+-]?[0-9]+")


def parse_number(text: str) -> float | None:
    """The number `text` holds, or None when it is not one (or not text).

    The one rule for a typed number, the live bench's and the experiments': an optional
    sign, ASCII digits with at most one decimal separator ("." or ","; a comma is never a
    thousands separator, so "1,000" is 1.0), an optional exponent, surrounding spaces
    allowed; nothing else ("1_0", "1 000", "1,0,0", other scripts' digits, "inf", "nan"
    and anything that does not fit a float are refused).

    >>> parse_number(" 1,5e3 "), parse_number("1 000"), parse_number("nan")
    (1500.0, None, None)
    """
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not _TYPED.fullmatch(cleaned):
        return None
    try:
        value = float(cleaned.replace(",", "."))
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value + 0.0  # -0 becomes 0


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

    >>> use = ParamSpec("use", "str", default="fixed")
    >>> value = ParamSpec("value", "float", default=1.0, when=When("use", ("fixed",)))
    >>> value.applies({"use": "fixed"}), value.applies({"use": "inner"})
    (True, False)
    >>> value.convert("2,5", form=True)
    (2.5, None)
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

    def applies(self, shown: Mapping[str, object]) -> bool:
        """True when there is no `when`, or it names a field in `shown`
        (name -> value of the fields shown so far) that holds one of its values."""
        when = self.when
        if when is None:
            return True
        return when.name in shown and _matches(shown[when.name], when.values)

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
        """`(converted, problem)`: the value a parameter takes, or what is wrong with `value`.

        Exactly one of them is None. A float comes back as a float, a file as a `File`.
        `form=True` is what a form or the command line gives: number text is read by
        `parse_number`, a whole float stands for an int; otherwise a value must already
        have the type (an int is no float's text, a float no int). Problems: `empty`,
        `not-a-number`, `not-an-integer`, `below-min` (`min`, `unit`), `above-max` (`max`,
        `unit`), `not-a-choice` (`choices`), `wrong-type` (`type`), and for a file
        `missing-file`, `bad-file-name` (`name`), `wrong-suffix` (`suffixes`), `too-large`
        (`max_kb`) and `changed` (the sha256 no longer matches the data).
        """
        if self.type == "file":
            return self._file(value)
        if value is None and self.optional:
            return None, None
        if self.type in ("int", "float"):
            value, problem = as_number(self.type, value, form)
            if problem is not None:
                return None, problem
            unit = self.unit or ""
            if self.min is not None and value < self.min:
                return None, Problem("below-min", {"min": self.min, "unit": unit})
            if self.max is not None and value > self.max:
                return None, Problem("above-max", {"max": self.max, "unit": unit})
        elif self.type == "bool":
            if not isinstance(value, bool):
                return None, Problem("wrong-type", {"type": self.type})
        elif not isinstance(value, str):
            return None, Problem("wrong-type", {"type": self.type})
        if self.choices is not None and value not in self.choices:
            return None, Problem("not-a-choice", {"choices": list(self.choices)})
        return value, None

    def _file(self, value: object) -> tuple[object, Problem | None]:
        """A `File`, or a dict `{"name", "data", "sha256"?}` (data bytes or base64 text;
        a `path` may come with it and is ignored), as a `File`."""
        if value is None:
            return None, Problem("missing-file")
        limit = min(self.max_kb or DEFAULT_MAX_KB, MAX_KB)
        sha = None
        if isinstance(value, Mapping):
            data = value.get("data")
            if isinstance(data, str):
                if (
                    len(data) * 3 // 4 > limit * 1024 + 2
                ):  # too big to be worth decoding
                    return None, Problem("too-large", {"max_kb": limit})
                try:
                    data = base64.b64decode(data, validate=True)
                except (binascii.Error, ValueError):
                    return None, Problem("wrong-type", {"type": "file"})
            if not isinstance(value.get("name"), str) or not isinstance(
                data, (bytes, bytearray)
            ):
                return None, Problem("wrong-type", {"type": "file"})
            sha = value.get("sha256")
            name, data = value["name"], bytes(data)
        elif isinstance(value, File):
            name, data = value.name, value.data
        else:
            return None, Problem("wrong-type", {"type": "file"})
        if file_name_problem(name) is not None:
            return None, Problem("bad-file-name", {"name": name})
        suffixes = tuple(self.suffixes or ())
        if suffixes and not name.lower().endswith(tuple(s.lower() for s in suffixes)):
            return None, Problem("wrong-suffix", {"suffixes": list(suffixes)})
        if len(data) > limit * 1024:
            return None, Problem("too-large", {"max_kb": limit})
        digest = hashlib.sha256(data).hexdigest()
        if sha is not None and (not isinstance(sha, str) or sha.lower() != digest):
            return None, Problem("changed")
        return File(name, data), None

    def sentence(self, value: object, problem: Problem) -> str:
        """The sentence a `ParameterError` carries for `problem` found in `value`."""
        name, facts = self.name, problem.facts
        who = f"parameter '{name}'"
        code = problem.code
        if code == "missing-file":
            return f"{who} needs a file"
        if code == "bad-file-name":
            return (
                f"{who}: file name {facts['name']!r} {file_name_problem(facts['name'])}"
            )
        if code == "wrong-suffix":
            name_given = value.name if isinstance(value, File) else value["name"]
            return f"{who} must be a {' or '.join(facts['suffixes'])} file; got {name_given}"
        if code == "too-large":
            return str(_too_big(name, _size_of(value), facts["max_kb"]))
        if code == "changed":
            sha = value.get("sha256")
            if not isinstance(sha, str):
                return f"{who}: the sha256 must be 64 hex digits (text); got {sha!r}"
            return f"{who}: the sha256 of {value.get('name')} does not match its data"
        if code == "below-min" or code == "above-max":
            if self.min is not None and self.max is not None:
                return f"{who} must be between {self.min} and {self.max}; got {value!r}"
            if code == "below-min":
                return f"{who} must be at least {self.min}; got {value!r}"
            return f"{who} must be at most {self.max}; got {value!r}"
        if code == "not-a-choice":
            allowed = ", ".join(str(c) for c in self.choices)
            return f"{who} must be one of: {allowed}; got {value!r}"
        if self.type == "file":
            return f"{who} must be a file; got {value!r}"
        return f"{who} must be a {describe_type(self.type)}; got {value!r}"


def as_number(kind: str, value: object, form: bool) -> tuple[object, Problem | None]:
    """`(number, problem)`: `value` as an int or a float (`kind`), bounds not applied.
    `form` as in `ParamSpec.convert`."""
    if isinstance(value, str):
        if not form:
            return None, Problem("wrong-type", {"type": kind})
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
            if not form:
                return None, Problem("wrong-type", {"type": kind})
            if value != int(value):
                return None, Problem("not-an-integer")
        return int(value), None
    try:
        return float(value), None
    except OverflowError:  # an int too large for a float
        return None, Problem("not-a-number")


def _size_of(value: object) -> int:
    """The bytes a file value holds (what a base64 text will decode to, near enough)."""
    if isinstance(value, File):
        return value.size
    data = value.get("data")
    if isinstance(data, str):
        return len(data) * 3 // 4 - min(len(data) - len(data.rstrip("=")), 2)
    return len(data)


def _too_big(name: str, size: int, max_kb: int) -> ParameterError:
    """The refusal for a file of `size` bytes above `max_kb` (1 kB is 1024 bytes).

    Sizes are read in kB or MB; a rounded size would read like the limit, so both are
    also given in bytes.
    """
    if round(size / 1024, 1) <= max_kb:
        return ParameterError(
            f"parameter '{name}' is {size} bytes; the largest is {max_kb} kB "
            f"({max_kb * 1024} bytes; 1 kB is 1024 bytes)"
        )
    shown = (
        f"{size / (1024 * 1024):.1f} MB"
        if size >= 1024 * 1024
        else f"{size / 1024:.1f} kB"
    )
    return ParameterError(f"parameter '{name}' is {shown}; the largest is {max_kb} kB")


def _matches(value, values) -> bool:
    """True when `value` is one of `values`, type included.

    A bool, a number and a text never match one another (`True` is not `1`, `"1"` is
    not `1`); an int matches an equal float.
    """

    def family(item):
        return (
            "bool"
            if isinstance(item, bool)
            else ("text" if isinstance(item, str) else "number")
        )

    return any(family(item) == family(value) and item == value for item in values)


def resolve(specs: Iterable[ParamSpec], value_of: Callable) -> dict:
    """`{name: (value, problem)}` for the parameters shown, in `specs` order.

    The one place a `when` is followed, for the SDK, the core and the CLI. A parameter is
    asked (`value_of(spec) -> (value, problem)`) only after the field its `when` names,
    and only when that field is shown with one of the listed values; one that stays
    hidden is left out. `value` is what other fields' `when` compare against (a bad value
    counts as its default), `problem` is what `value_of` reports about it. A `when` that
    loops or names nothing hides its field (declarations refuse both).

    >>> use = ParamSpec("use", "str", default="fixed")
    >>> value = ParamSpec("value", "float", default=1.0, when=When("use", ("fixed",)))
    >>> list(resolve([use, value], lambda spec: (spec.default, None)))
    ['use', 'value']
    >>> list(resolve([use, value], lambda spec: ("inner", None)))
    ['use']
    """
    specs = list(specs)
    by_name = {spec.name: spec for spec in specs}
    found: dict = {}

    def visit(spec):
        if spec.name in found:
            return found[spec.name]
        found[spec.name] = None  # a loop shows nothing
        when = spec.when
        if when is not None:
            other = by_name.get(when.name)
            seen = visit(other) if other is not None else None
            if seen is None or not spec.applies({when.name: seen[0]}):
                return None
        found[spec.name] = value_of(spec)
        return found[spec.name]

    for spec in specs:
        visit(spec)
    return {
        spec.name: found[spec.name] for spec in specs if found[spec.name] is not None
    }


def _walk(
    specs: list[ParamSpec], values: Mapping[str, object], form: bool
) -> dict[str, tuple[object, Problem | None]]:
    """`{name: (value, problem)}` of the shown parameters: the value a missing one takes
    is its default, a bad one counts as its default for the `when`s that read it."""

    def take(spec: ParamSpec) -> tuple[object, Problem | None]:
        if spec.name in values:
            value, problem = spec.convert(values[spec.name], form=form)
        elif spec.type == "file":  # a file has no default: one must be chosen
            value, problem = None, Problem("missing-file")
        else:
            value, problem = spec.default, None
        return (value if problem is None else spec.default), problem

    return resolve(specs, take)


def convert_values(
    params: Iterable[ParamSpec], values: Mapping[str, object], *, form: bool = True
) -> tuple[dict[str, object], dict[str, Problem]]:
    """`(converted, problems)`: the values the shown parameters take, and what is wrong.

    `converted` holds each shown parameter without a problem (a missing one takes its
    default); `problems` is `name -> Problem`, `{}` when all is good. A parameter whose
    `when` does not hold is left out: not checked, not required, its value ignored.
    A name no parameter has is a problem, `unknown-parameter`; a file with no value,
    `missing-file`. `form` as in `ParamSpec.convert`.

    >>> n = ParamSpec("n", "int", default=1, min=0)
    >>> convert_values([n], {"n": "-1"})[1]["n"].code
    'below-min'
    >>> convert_values([n], {})
    ({'n': 1}, {})
    """
    specs = list(params)
    names = {spec.name for spec in specs}
    problems: dict[str, Problem] = {
        str(key): Problem("unknown-parameter") for key in values if key not in names
    }
    converted: dict[str, object] = {}
    for name, (value, problem) in _walk(specs, values, form).items():
        if problem is None:
            converted[name] = value
        else:
            problems[name] = problem
    return converted, problems


def shown_values(
    params: Iterable[ParamSpec], values: Mapping[str, object], *, form: bool = True
) -> dict[str, object]:
    """`{name: value}` of every shown parameter, a bad value counting as the default.

    What `convert_values` leaves out when a value is bad is here too: this says which
    fields the form shows, `convert_values` which are right.

    >>> n = ParamSpec("n", "int", default=1, min=0)
    >>> shown_values([n], {"n": -1})
    {'n': 1}
    """
    return {
        name: value for name, (value, _) in _walk(list(params), values, form).items()
    }


def check_values(
    params: Iterable[ParamSpec], values: Mapping[str, object], *, form: bool = True
) -> Mapping[str, Problem]:
    """What is wrong with `values` for `params`: `name -> Problem`, `{}` when all is good.

    >>> check_values([ParamSpec("n", "int", default=1)], {"m": 1})
    {'m': Problem(code='unknown-parameter', facts=mappingproxy({}))}
    """
    return convert_values(params, values, form=form)[1]


def fill_values(
    params: Iterable[ParamSpec], given: Mapping[str, object] | None
) -> dict:
    """The value of every shown parameter: the one given, or the default.

    A value of the wrong type or outside its bounds is refused with `ParameterError`
    naming the parameter; so is an unknown name (listing the real ones) and a file
    with no value. The result keeps the order of `params`. A parameter whose `when` is
    false is left out. The type must already be right (`form=False`).

    >>> vds = ParamSpec("vds", "float", default=0.1, min=-1.0, max=1.0)
    >>> fill_values([vds], None), fill_values([vds], {"vds": 1})
    ({'vds': 0.1}, {'vds': 1.0})
    """
    given = {} if given is None else dict(given)
    specs = list(params)
    names = [spec.name for spec in specs]
    for key in given:
        if key not in names:
            raise ParameterError(
                f"unknown parameter '{key}'; the parameters are: {', '.join(names)}"
            )
    for spec in specs:
        if spec.when is not None and spec.when.name not in names:
            raise ParameterError(
                f"parameter '{spec.name}' shows only when '{spec.when.name}' has a value, "
                f"but there is no such parameter; the parameters are: {', '.join(names)}"
            )
    values, problems = convert_values(specs, given, form=False)
    for name, message in sentences(specs, given, problems):
        raise ParameterError(message)
    return values


def sentences(
    params: Iterable[ParamSpec],
    given: Mapping[str, object],
    problems: Mapping[str, Problem],
) -> list[tuple[str, str]]:
    """`[(name, sentence)]` for each problem `convert_values` found in `given`, in order.

    The text a `ParameterError` carries, for the command line and the dev-mode form; the
    app turns a `Problem` into a sentence of its own.
    """
    by_name = {spec.name: spec for spec in params}
    return [
        (
            name,
            f"unknown parameter '{name}'; the parameters are: {', '.join(by_name)}"
            if name not in by_name
            else by_name[name].sentence(given.get(name), problem),
        )
        for name, problem in problems.items()
    ]


def check_value(spec: ParamSpec, value: object) -> object:
    """`value` as the parameter's type, or `ParameterError` naming the parameter.

    A float accepts an int or a finite float and returns a float; an int, an int only;
    a bool, True or False only; a str, text. `min`, `max` (both inclusive) and
    `choices` apply. A file accepts a `File` or a dict `{"name", "data", "sha256"?}`
    and returns a `File`.

    >>> check_value(ParamSpec("vds", "float", default=0.1, min=-1.0, max=1.0), 1)
    1.0
    """
    converted, problem = spec.convert(value)
    if problem is not None:
        raise ParameterError(spec.sentence(value, problem))
    return converted
