"""The instruments: the instruments of the lab and the roles they play, read from a TOML file.

Plain data only. A driver is kept as the text of a plugin reference; nothing is looked up,
started or opened here.
"""

import json
import math
import re
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from nanoapp_core.names import plain_text
from nanoapp_core.store import Store

__all__ = [
    "facts_of",
    "InstrumentSet",
    "InstrumentsError",
    "Composed",
    "Instrument",
    "compose",
    "label_suggestions",
    "load",
    "load_instruments",
    "parse",
    "save_instruments",
]

_TOP_KEYS = ("instruments", "roles")
_INSTRUMENT_KEYS = (
    "plugin",
    "address",
    "check_every",
    "call_timeout",
    "connect_timeout",
    "limits",
    "switches",
)


class InstrumentsError(ValueError):
    """The instruments file is wrong. The message starts with the source and names the key."""


def same_address(address: str) -> str:
    """`address` as two are compared: case and the space around it aside."""
    return address.strip().casefold()


def known_limits(kind, limits: Mapping, driver=None) -> dict:
    """The `limits` a `kind` (a driver's `KindSpec`; None: not known, all) declares: a channel
    may carry another kind's too, and one of those would refuse a run or the instruments'.
    With `driver` (its `DriverSpec`), a name no kind of it declares stays, to be refused:
    what is sent for a run must not lose a misspelt limit in silence."""
    if kind is None:
        return dict(limits)
    others = None if driver is None else {n for k in driver.kinds for n in k.limits}
    return {
        k: v
        for k, v in limits.items()
        if k in kind.limits or (others is not None and k not in others)
    }


@dataclass(frozen=True)
class Instrument:
    """One instrument of the instruments. Times are in seconds; ``check_every`` 0 means never."""

    name: str
    driver: str
    address: str
    limits: Mapping[str, float]
    channel_limits: Mapping[str, Mapping[str, float]]
    check_every: float = 5.0
    call_timeout: float = 30.0
    connect_timeout: float = 10.0
    aliases: tuple[str, ...] = ()
    # channel -> the label it is wired to (free text; a channel without one is not here)
    wired_to: Mapping[str, str] = field(default_factory=dict)
    # channel -> {switch name: on}; a name left out means the driver's default
    switches: Mapping[str, Mapping[str, bool]] = field(default_factory=dict)

    def limits_for(self, channel: str | None) -> dict[str, float]:
        """Return the limits of ``channel``: the instrument-wide ones, overlaid by its own."""
        merged = dict(self.limits)
        if channel is not None:
            merged.update(self.channel_limits.get(channel, {}))
        return merged


def renamed(item: Instrument, text: str) -> Instrument:
    """``item`` under the name ``text``: its old name stays an alias."""
    aliases = tuple(a for a in item.aliases if a.casefold() != text.casefold())
    if text.casefold() != item.name.casefold():
        aliases += (item.name,)
    return replace(item, name=text, aliases=aliases)


def channel_label(item: Instrument, channel: str | None) -> str:
    """The channel as the Connections card names it: ``smu1 · a — back gate`` (no address)."""
    if not channel:
        return item.name
    wired = item.wired_to.get(channel, "")
    plain = f"{item.name} · {channel}"
    return f"{plain} — {wired}" if wired else plain


def facts_of(item: Instrument | None, spec, channel: str | None) -> dict:
    """What a plugin may read of the instrument behind a channel: ``{"limits", "model", "label", "switches"}``.

    ``spec`` is the instrument's driver declaration (None when it is not installed). Only
    what the driver declares and the file chose goes in: never an address, a VISA string or a
    path. A whole-instrument role (no channel) has no switches.
    """
    if item is None:
        return {"limits": {}, "model": None, "label": None, "switches": {}}
    return {
        "limits": item.limits_for(channel),
        "model": plain_text(spec.name) if spec else None,
        "label": channel_label(item, channel),
        "switches": (
            spec.switch_facts(item.switches.get(channel, {}))
            if spec and channel is not None
            else {}
        ),
    }


@dataclass(frozen=True)
class InstrumentSet:
    """The instruments by name and the roles by name, both in file order."""

    instruments: Mapping[str, Instrument]
    roles: Mapping[str, tuple[str, str | None]]
    # list roles: each one's (instrument, channel) targets, in order (a role is in
    # ``roles`` or here, never both)
    lists: Mapping[str, tuple[tuple[str, str | None], ...]] = field(
        default_factory=dict
    )
    # "role[i]" -> the instrument name written for a list item this PC lacks; the item
    # keeps its place in ``lists`` (as that name and channel), so indices never shift
    absent: Mapping[str, str] = field(default_factory=dict)

    def without_limits_at(self, targets: Iterable[tuple]) -> list[str]:
        """The ``"instrument:channel"`` texts of ``targets``, ``(instrument, channel[, kind])``
        as a run binds them, that have no limit their kind knows, sorted, each once."""
        found: set[str] = set()
        for name, channel, *kind in targets:  # no kind: every limit counts
            if name not in self.instruments:  # an absent list item
                continue
            if not known_limits(
                *(kind or [None]), self.instruments[name].limits_for(channel)
            ):
                found.add(name if channel is None else f"{name}:{channel}")
        return sorted(found)


def load(path: Path) -> InstrumentSet:
    """Read the instruments in the UTF-8 TOML file ``path``, or raise ``InstrumentsError``."""
    return parse(_read_toml(path), str(Path(path)))


def _read_toml(path: Path) -> dict:
    """Read the UTF-8 TOML file ``path``, or raise ``InstrumentsError`` naming it."""
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8-sig")  # an editor's BOM
    except FileNotFoundError:
        raise InstrumentsError(f"{path}: the file does not exist") from None
    except OSError as error:
        raise InstrumentsError(
            f"{path}: the file cannot be read ({error.strerror})"
        ) from None
    except UnicodeDecodeError:
        raise InstrumentsError(f"{path}: the file is not UTF-8 text") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise InstrumentsError(
            f"{path}: the file is not valid TOML ({error})"
        ) from None
    return data


def parse(data: Mapping, source: str = "instruments") -> InstrumentSet:
    """Build a ``InstrumentSet`` from TOML data, or raise ``InstrumentsError`` starting with ``source``."""
    _only(data, _TOP_KEYS, "the instruments", source)
    raw_instruments = _table(data.get("instruments", {}), "instruments", source)
    instruments = {
        str(name): _instrument(str(name), raw, source)
        for name, raw in raw_instruments.items()
    }
    raw_roles = _table(data.get("roles", {}), "roles", source)
    roles = {
        str(role): _role(str(role), value, instruments, source)
        for role, value in raw_roles.items()
    }
    return InstrumentSet(instruments, roles)


def _instrument(name: str, raw: object, source: str) -> Instrument:
    where = f"instruments.{name}"
    raw = _table(raw, where, source)
    _only(raw, _INSTRUMENT_KEYS, where, source)
    texts = {}
    for key in ("plugin", "address"):
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            raise InstrumentsError(f"{source}: {where}.{key} must be non-empty text")
        texts[key] = value
    times = {}
    for key, default, least in (
        ("check_every", 5.0, 0.0),
        ("call_timeout", 30.0, None),
        ("connect_timeout", 10.0, None),
    ):
        if key not in raw:
            times[key] = default
            continue
        value = _number(raw[key], f"{where}.{key}", source)
        if least is None and value <= 0:
            raise InstrumentsError(f"{source}: {where}.{key} must be greater than 0")
        if least is not None and value < least:
            raise InstrumentsError(f"{source}: {where}.{key} must be 0 or more")
        times[key] = value
    limits, channel_limits = _limits(raw.get("limits", {}), f"{where}.limits", source)
    times["switches"] = _switches(raw.get("switches", {}), f"{where}.switches", source)
    return Instrument(
        name, texts["plugin"], texts["address"], limits, channel_limits, **times
    )


def _limits(raw: object, where: str, source: str):
    raw = _table(raw, where, source)
    limits: dict[str, float] = {}
    channels: dict[str, dict[str, float]] = {}
    for key, value in raw.items():
        if isinstance(value, Mapping):
            channels[str(key)] = {
                str(name): _limit(str(name), item, f"{where}.{key}", source)
                for name, item in value.items()
            }
        else:
            limits[str(key)] = _limit(str(key), value, where, source)
    return limits, channels


def _switches(raw: object, where: str, source: str) -> dict:
    out = {
        channel: dict(_table(table, f"{where}.{channel}", source))
        for channel, table in _table(raw, where, source).items()
    }
    if not all(isinstance(on, bool) for table in out.values() for on in table.values()):
        raise InstrumentsError(f"{source}: {where} must be true or false")
    return out


def _limit(name: str, value: object, where: str, source: str) -> float:
    number = _number(value, f"{where}.{name}", source)
    if number < 0:
        raise InstrumentsError(f"{source}: {where}.{name} must be 0 or more")
    if name in ("max_step", "max_rate") and number == 0:
        raise InstrumentsError(f"{source}: {where}.{name} must be greater than 0")
    return number


def _split_ref(value: object, where: str, source: str) -> tuple[str, str | None]:
    """Split ``"instrument"`` or ``"instrument:channel"`` into its two parts."""
    if not isinstance(value, str):
        raise InstrumentsError(
            f'{source}: {where} must be text such as "instrument" or "instrument:channel"'
        )
    name, colon, channel = value.partition(":")
    if not name or (colon and not channel):
        raise InstrumentsError(
            f'{source}: {where} is "{value}"; it must be "instrument" or '
            f'"instrument:channel", with no part empty'
        )
    return name, (channel if colon else None)


def _role(
    role: str, value: object, instruments: Mapping[str, Instrument], source: str
) -> tuple[str, str | None]:
    where = f"roles.{role}"
    name, channel = _split_ref(value, where, source)
    if name not in instruments:
        have = ", ".join(instruments) or "none"
        raise InstrumentsError(
            f"{source}: {where} names the instrument {name}, which is not in "
            f"instruments. Instruments: {have}."
        )
    return name, channel


def _number(value: object, where: str, source: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InstrumentsError(f"{source}: {where} must be a number")
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise InstrumentsError(f"{source}: {where} must be a finite number")
    return number


def _table(value: object, where: str, source: str) -> Mapping:
    if not isinstance(value, Mapping):
        raise InstrumentsError(f"{source}: {where} must be a table")
    return value


def _only(table: Mapping, allowed: tuple[str, ...], where: str, source: str) -> None:
    for key in table:
        if key not in allowed:
            raise InstrumentsError(
                f"{source}: unknown key {key} in {where}; "
                f"the allowed keys are {', '.join(allowed)}"
            )


# The instruments of this PC, with each channel's Wired-to label and safety limits.

INSTRUMENTS_FORMAT = 2
_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
_INSTRUMENTS_KEYS = ("format", "instruments")
_FILE_INSTRUMENT_KEYS = (
    "plugin",
    "address",
    "check_every",
    "call_timeout",
    "connect_timeout",
    "aliases",
    "limits",
    "switches",
    "wired_to",
)
_ONE_ROLE = "a channel plays one role: one channel never fills two roles"
_TIME_DEFAULTS = (
    ("check_every", 5.0),
    ("call_timeout", 30.0),
    ("connect_timeout", 10.0),
)


@dataclass(frozen=True)
class Composed:
    """A set of instruments to run on, and what could not be composed.

    ``missing`` maps a role to the instrument its channel names when this PC has none (by
    name or alias); the role is left out of ``instruments``. ``renamed`` maps a role to its channel
    written with the instrument's current name, for each role whose text is out of date.
    """

    instruments: InstrumentSet
    missing: dict[str, str]
    renamed: dict[str, str] = field(default_factory=dict)


# reading


def load_instruments(path: Path) -> dict[str, Instrument]:
    """Read ``instruments.toml``; ``{}`` when the file does not exist. Raise ``InstrumentsError``."""
    path = Path(path)
    try:
        data = _read_toml(path)
    except InstrumentsError:
        if path.exists():
            raise
        return {}
    return _instruments_from(data, str(path))


def _format(data: Mapping, source: str) -> None:
    value = data.get("format")
    if value == 1 and not isinstance(value, bool):
        raise InstrumentsError(
            f"{source}: this instruments file is from an older NanoApp (format 1); "
            f"add the instruments again"
        )
    if isinstance(value, bool) or value != INSTRUMENTS_FORMAT:
        raise InstrumentsError(
            f"{source}: format must be {INSTRUMENTS_FORMAT}, not {value!r}"
        )


def _instrument_name(name: str, where: str, source: str) -> str:
    if not _NAME.fullmatch(name):
        raise InstrumentsError(
            f"{source}: {where}: {name!r} is not a name; use 1 to 40 letters, digits, "
            f"_ or -"
        )
    return name


def _instruments_from(data: Mapping, source: str) -> dict[str, Instrument]:
    _only(data, _INSTRUMENTS_KEYS, "the file", source)
    _format(data, source)
    raw_all = _table(data.get("instruments", {}), "instruments", source)
    taken: dict[str, str] = {}  # lower case name or alias -> where first used

    def claim(name: str, where: str) -> None:
        _instrument_name(name, where, source)
        before = taken.setdefault(name.casefold(), where)
        if before != where:
            raise InstrumentsError(
                f"{source}: {where}: {name!r} is already used by {before} "
                f"(names and aliases differ by case)"
            )

    found: dict[str, Instrument] = {}
    for name, raw in raw_all.items():
        where = f"instruments.{name}"
        claim(str(name), where)
        raw = _table(raw, where, source)
        _only(raw, _FILE_INSTRUMENT_KEYS, where, source)
        aliases = raw.get("aliases", [])
        if not isinstance(aliases, list) or not all(
            isinstance(a, str) for a in aliases
        ):
            raise InstrumentsError(f"{source}: {where}.aliases must be a list of names")
        for number, alias in enumerate(aliases):
            claim(alias, f"{where}.aliases[{number}]")
        wired = _table(raw.get("wired_to", {}), f"{where}.wired_to", source)
        for channel, label in wired.items():
            if not isinstance(label, str):
                raise InstrumentsError(
                    f"{source}: {where}.wired_to.{channel} must be text"
                )
        plain = {
            key: value
            for key, value in raw.items()
            if key not in ("aliases", "wired_to")
        }
        found[str(name)] = replace(
            _instrument(str(name), plain, source),
            aliases=tuple(aliases),
            wired_to={str(k): v.strip() for k, v in wired.items() if v.strip()},
        )
    return found


# composing


def compose(
    instruments: Mapping[str, Instrument],
    roles: Mapping[str, str | Sequence[str] | None],
) -> Composed:
    """Join the instruments of this PC and the channels chosen for roles into the instruments to run on.

    ``roles`` maps a role to its ``"instrument:channel"`` (or ``"instrument"`` for a
    whole-instrument role), or to a list of them for a list role; None leaves the role out.
    The limits are those of the channels (the instruments'). A channel names its instrument
    by its current name or by an alias. A role whose instrument this PC lacks is left out of
    the instruments and reported in ``missing``. Two roles on one channel raise ``InstrumentsError``.
    """
    names = {name.casefold(): name for name in instruments}
    for name, instrument in instruments.items():
        for alias in instrument.aliases:
            names.setdefault(alias.casefold(), name)
    found: dict[str, tuple[str, str | None]] = {}
    missing: dict[str, str] = {}
    renamed: dict[str, str] = {}
    owner: dict[tuple[str, str | None], str] = {}
    lists: dict[str, tuple[tuple[str, str | None], ...]] = {}
    absent: dict[str, str] = {}

    def place(label: str, written_text: str) -> tuple[str, str | None] | None:
        written, colon, channel = written_text.partition(":")
        name = names.get(written.casefold())
        if name is None:
            missing[label] = written
            return None
        target = (name, channel if colon else None)
        text = name if target[1] is None else f"{name}:{target[1]}"
        if target in owner:
            raise InstrumentsError(
                f"roles {owner[target]} and {label} are both on {text}; {_ONE_ROLE}"
            )
        owner[target] = label
        if name != written:
            renamed[label] = text
        return target

    for role, value in roles.items():
        if value is None:
            continue
        if not isinstance(value, str):  # a list role
            targets = []
            for number, item in enumerate(value):
                label = f"{role}[{number}]"
                target = place(label, item)
                if target is None:  # keeps its index and blocks like a missing channel
                    written, colon, channel = item.partition(":")
                    target = (written, channel if colon else None)
                    absent[label] = written
                targets.append(target)
            lists[role] = tuple(targets)
            continue
        target = place(role, value)
        if target is not None:
            found[role] = target
    return Composed(
        InstrumentSet(dict(instruments), found, lists, absent), missing, renamed
    )


def label_suggestions(
    plugins: Iterable[object], instruments: Mapping[str, Instrument]
) -> list[str]:
    """The Wired-to labels to suggest on this PC: the role names of every installed
    experiment and the labels already used, each once (case aside), sorted."""
    found: dict[str, str] = {}
    for plugin in plugins:
        for entry in plugin.entries:
            if entry.kind == "experiment":
                for role in entry.spec.roles:
                    found.setdefault(role.name.casefold(), role.name)
    for item in instruments.values():
        for label in item.wired_to.values():
            found.setdefault(label.casefold(), label)
    return [found[key] for key in sorted(found)]


# writing


def save_instruments(path: Path, instruments: Mapping[str, Instrument]) -> None:
    """Write ``instruments.toml`` whole or not at all; folder made if missing."""
    path = Path(path)
    blocks = [f"format = {INSTRUMENTS_FORMAT}\n"]
    for name, item in instruments.items():
        if item.name != name:
            raise InstrumentsError(
                f"{path}: instruments.{name}: instrument is named {item.name}"
            )
        where = f"instruments.{ascii(name)[1:-1]}"
        lines = [
            f"[instruments.{_key(_utf8(name, path, where))}]",
            f"plugin = {_string(_utf8(item.driver, path, where + '.plugin'))}",
            f"address = {_string(_utf8(item.address, path, where + '.address'))}",
        ]
        for key, default in _TIME_DEFAULTS:
            value = getattr(item, key)
            if value != default:
                lines.append(f"{key} = {_number_text(value)}")
        if item.aliases:
            aliases = [
                _string(_utf8(a, path, f"{where}.aliases[{n}]"))
                for n, a in enumerate(item.aliases)
            ]
            lines.append(f"aliases = [{', '.join(aliases)}]")
        if item.limits or item.channel_limits:
            pairs = [_pairs(item.limits, _number_text, path, where)] * bool(item.limits)
            for channel, values in item.channel_limits.items():
                if values:
                    inner = _pairs(values, _number_text, path, where)
                    pairs.append(f"{_key(_utf8(channel, path, where))} = {{ {inner} }}")
            lines.append(f"limits = {{ {', '.join(pairs)} }}")
        if any(item.switches.values()):
            inner = ", ".join(
                f"{_key(_utf8(c, path, where))} = {{ {_pairs(on, json.dumps, path, where)} }}"
                for c, on in item.switches.items()
                if on
            )
            lines.append(f"switches = {{ {inner} }}")
        if item.wired_to:
            labels = ", ".join(
                f"{_key(_utf8(channel, path, where))} = "
                f"{_string(_utf8(label, path, where + '.wired_to'))}"
                for channel, label in item.wired_to.items()
            )
            lines.append(f"wired_to = {{ {labels} }}")
        blocks.append("\n".join(lines) + "\n")
    text = "\n".join(blocks)
    _instruments_from(tomllib.loads(text), str(path))  # what is written must load
    _write_text(path, text)


def _write_text(path: Path, text: str) -> None:
    """Write ``text`` whole or not at all, folder made if missing (see ``Store.write_text``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    Store(path, None, "toml").write_text(text)


def _utf8(value: str, path: Path, where: str) -> str:
    """``value``, or ``InstrumentsError`` naming the file and key when it cannot be UTF-8 text."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise InstrumentsError(
            f"{path}: {where} cannot be written as UTF-8 text"
        ) from None
    return value


_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def _string(value: str) -> str:
    """``value`` as a TOML basic string."""
    out = []
    for char in value:
        if char in _ESCAPES:
            out.append(_ESCAPES[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04X}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _pairs(values: Mapping, text, path: Path, where: str) -> str:
    """``a = 1, b = 2``: the keys of ``values`` with ``text(value)``."""
    return ", ".join(
        f"{_key(_utf8(k, path, where))} = {text(v)}" for k, v in values.items()
    )


def _key(name: str) -> str:
    """``name`` as a TOML key: bare when it can be, quoted otherwise."""
    return name if _BARE_KEY.fullmatch(name) else _string(name)


def _number_text(value: float) -> str:
    return repr(float(value))
