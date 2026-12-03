"""The bench: the instruments of the lab and the roles they play, read from a TOML file.

Plain data only. A driver is kept as the text of a plugin reference; nothing is looked up,
started or opened here.
"""

import math
import os
import re
import threading
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

__all__ = [
    "Bench",
    "BenchError",
    "Composed",
    "ProjectBench",
    "ProjectChannel",
    "ProjectRole",
    "Instrument",
    "compose",
    "keep_damaged",
    "load",
    "load_project",
    "load_instruments",
    "parse",
    "save_project",
    "save_instruments",
    "seed_project",
]

_TOP_KEYS = ("instruments", "roles")
_INSTRUMENT_KEYS = (
    "plugin",
    "address",
    "check_every",
    "call_timeout",
    "connect_timeout",
    "limits",
)


class BenchError(ValueError):
    """The bench file is wrong. The message starts with the source and names the key."""


@dataclass(frozen=True)
class Instrument:
    """One instrument of the bench. Times are in seconds; ``check_every`` 0 means never."""

    name: str
    driver: str
    address: str
    limits: Mapping[str, float]
    channel_limits: Mapping[str, Mapping[str, float]]
    check_every: float = 5.0
    call_timeout: float = 30.0
    connect_timeout: float = 10.0
    aliases: tuple[str, ...] = ()

    def limits_for(self, channel: str | None) -> dict[str, float]:
        """Return the limits of ``channel``: the instrument-wide ones, overlaid by its own."""
        merged = dict(self.limits)
        if channel is not None:
            merged.update(self.channel_limits.get(channel, {}))
        return merged


@dataclass(frozen=True)
class Bench:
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

    def without_limits(self, roles: Iterable[str]) -> list[str]:
        """Return the ``"instrument:channel"`` texts of ``roles`` that have no limit at all.

        The texts are sorted and appear once; a whole-instrument role gives the instrument
        name alone. A role the bench does not map is left out. A list role stands for all its
        channels, and "role[i]" for one of them.
        """
        found: set[str] = set()
        for role in roles:
            targets = list(self.lists.get(role, ()))
            if role in self.roles:
                targets.append(self.roles[role])
            elif role.endswith("]"):  # one channel of a list role: "role[i]"
                base, _, number = role[:-1].rpartition("[")
                have = self.lists.get(base, ())
                if number.isdigit() and int(number) < len(have):
                    targets.append(have[int(number)])
            for name, channel in targets:
                if name not in self.instruments:  # an absent list item
                    continue
                if not self.instruments[name].limits_for(channel):
                    found.add(name if channel is None else f"{name}:{channel}")
        return sorted(found)


def load(path: Path) -> Bench:
    """Read the bench in the UTF-8 TOML file ``path``, or raise ``BenchError``."""
    return parse(_read_toml(path), str(Path(path)))


def _read_toml(path: Path) -> dict:
    """Read the UTF-8 TOML file ``path``, or raise ``BenchError`` naming it."""
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        raise BenchError(f"{path}: the file does not exist") from None
    except OSError as error:
        raise BenchError(
            f"{path}: the file cannot be read ({error.strerror})"
        ) from None
    except UnicodeDecodeError:
        raise BenchError(f"{path}: the file is not UTF-8 text") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise BenchError(f"{path}: the file is not valid TOML ({error})") from None
    return data


def parse(data: Mapping, source: str = "bench") -> Bench:
    """Build a ``Bench`` from TOML data, or raise ``BenchError`` starting with ``source``."""
    _only(data, _TOP_KEYS, "the bench", source)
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
    return Bench(instruments, roles)


def _instrument(name: str, raw: object, source: str) -> Instrument:
    where = f"instruments.{name}"
    raw = _table(raw, where, source)
    _only(raw, _INSTRUMENT_KEYS, where, source)
    texts = {}
    for key in ("plugin", "address"):
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            raise BenchError(f"{source}: {where}.{key} must be non-empty text")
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
            raise BenchError(f"{source}: {where}.{key} must be greater than 0")
        if least is not None and value < least:
            raise BenchError(f"{source}: {where}.{key} must be 0 or more")
        times[key] = value
    limits, channel_limits = _limits(raw.get("limits", {}), f"{where}.limits", source)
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


def _limit(name: str, value: object, where: str, source: str) -> float:
    number = _number(value, f"{where}.{name}", source)
    if number < 0:
        raise BenchError(f"{source}: {where}.{name} must be 0 or more")
    if name == "max_step" and number == 0:
        raise BenchError(f"{source}: {where}.{name} must be greater than 0")
    return number


def _role(
    role: str, value: object, instruments: Mapping[str, Instrument], source: str
) -> tuple[str, str | None]:
    where = f"roles.{role}"
    if not isinstance(value, str):
        raise BenchError(
            f'{source}: {where} must be text such as "instrument" or "instrument:channel"'
        )
    name, colon, channel = value.partition(":")
    if not name or (colon and not channel):
        raise BenchError(
            f'{source}: {where} is "{value}"; it must be "instrument" or '
            f'"instrument:channel", with no part empty'
        )
    if name not in instruments:
        have = ", ".join(instruments) or "none"
        raise BenchError(
            f"{source}: {where} names the instrument {name}, which is not in "
            f"instruments. Instruments: {have}."
        )
    return name, (channel if colon else None)


def _number(value: object, where: str, source: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise BenchError(f"{source}: {where} must be a number")
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise BenchError(f"{source}: {where} must be a finite number")
    return number


def _table(value: object, where: str, source: str) -> Mapping:
    if not isinstance(value, Mapping):
        raise BenchError(f"{source}: {where} must be a table")
    return value


def _only(table: Mapping, allowed: tuple[str, ...], where: str, source: str) -> None:
    for key in table:
        if key not in allowed:
            raise BenchError(
                f"{source}: unknown key {key} in {where}; "
                f"the allowed keys are {', '.join(allowed)}"
            )


# The two files of the app: the instruments of this PC and the channels and limits of a project.

FORMAT = 2  # project file: 2 when a role holds a list of channels, 1 otherwise
FORMATS = (1, 2)  # the ones read
DAMAGED_SUFFIX = ".damaged"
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
)
_PROJECT_KEYS = ("format", "roles")
_ROLE_KEYS = ("channel", "limits", "channels")
_CHANNEL_KEYS = ("channel", "limits")
_ONE_ROLE = "a channel plays one role: one channel never fills two roles"
_TIME_DEFAULTS = (
    ("check_every", 5.0),
    ("call_timeout", 30.0),
    ("connect_timeout", 10.0),
)


@dataclass(frozen=True)
class ProjectChannel:
    """One channel of a list role: ``"instrument:channel"`` and the limits it keeps."""

    channel: str
    limits: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class ProjectRole:
    """What a project's ``bench.toml`` says of one role.

    ``channel`` is ``"instrument:channel"``, ``"instrument"`` for a whole-instrument role, or
    None when none is chosen. ``limits`` stay with the role when its channel changes.
    """

    channel: str | None = None
    limits: Mapping[str, float] = field(default_factory=dict)
    # a list role: each channel with its limits, in order; empty for any other role
    channels: tuple[ProjectChannel, ...] = ()
    # a list role with no channel yet (``channels = []``): still a list, not an unset role
    is_list: bool = False


@dataclass(frozen=True)
class ProjectBench:
    """The content of a project's ``bench.toml``: its roles, in file order."""

    roles: Mapping[str, ProjectRole] = field(default_factory=dict)


@dataclass(frozen=True)
class Composed:
    """A bench to run on, and what could not be composed.

    ``missing`` maps a role to the instrument its channel names when this PC has none (by
    name or alias); the role is left out of ``bench``. ``renamed`` maps a role to its channel
    written with the instrument's current name, for each role whose file text is out of date.
    """

    bench: Bench
    missing: dict[str, str]
    renamed: dict[str, str] = field(default_factory=dict)


# reading


def load_instruments(path: Path) -> dict[str, Instrument]:
    """Read ``instruments.toml``; ``{}`` when the file does not exist. Raise ``BenchError``."""
    path = Path(path)
    try:
        data = _read_toml(path)
    except BenchError:
        if path.exists():
            raise
        return {}
    return _instruments_from(data, str(path))


def load_project(path: Path) -> ProjectBench:
    """Read a project's ``bench.toml``; empty when the file does not exist. Raise ``BenchError``."""
    path = Path(path)
    try:
        data = _read_toml(path)
    except BenchError:
        if path.exists():
            raise
        return ProjectBench({})
    return _project_from(data, str(path))


def _format(data: Mapping, source: str, allowed: tuple[int, ...] = (1,)) -> int:
    value = data.get("format")
    if isinstance(value, bool) or value not in allowed:
        wanted = " or ".join(str(n) for n in allowed)
        raise BenchError(f"{source}: format must be {wanted}, not {value!r}")
    return value


def _instrument_name(name: str, where: str, source: str) -> str:
    if not _NAME.fullmatch(name):
        raise BenchError(
            f"{source}: {where}: {name!r} is not a name; use 1 to 40 letters, digits, "
            f"_ or -"
        )
    return name


def _instruments_from(data: Mapping, source: str) -> dict[str, Instrument]:
    _only(data, _INSTRUMENTS_KEYS, "the file", source)
    _format(data, source)
    raw_all = _table(data.get("instruments", {}), "instruments", source)
    taken: dict[str, str] = {}  # lower case name or alias -> where it was first used

    def claim(name: str, where: str) -> None:
        _instrument_name(name, where, source)
        before = taken.setdefault(name.casefold(), where)
        if before != where:
            raise BenchError(
                f"{source}: {where}: {name!r} is already used by {before} "
                f"(names and aliases differ by more than case)"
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
            raise BenchError(f"{source}: {where}.aliases must be a list of names")
        for number, alias in enumerate(aliases):
            claim(alias, f"{where}.aliases[{number}]")
        plain = {key: value for key, value in raw.items() if key != "aliases"}
        found[str(name)] = replace(
            _instrument(str(name), plain, source), aliases=tuple(aliases)
        )
    return found


def _project_from(data: Mapping, source: str) -> ProjectBench:
    _only(data, _PROJECT_KEYS, "the file", source)
    version = _format(data, source, FORMATS)
    raw_all = _table(data.get("roles", {}), "roles", source)
    roles: dict[str, ProjectRole] = {}
    for role, raw in raw_all.items():
        where = f"roles.{role}"
        if not str(role).strip():
            raise BenchError(f"{source}: {where}: a role needs a name")
        raw = _table(raw, where, source)
        _only(raw, _ROLE_KEYS, where, source)
        channel = raw.get("channel")
        if "channel" in raw:
            channel = _channel(channel, f"{where}.channel", source)
        limits = _role_limits(raw.get("limits", {}), where, source)
        channels = ()
        if "channels" in raw:
            if version < 2:
                raise BenchError(
                    f"{source}: {where}.channels needs format = 2 (a list of channels)"
                )
            if "channel" in raw or "limits" in raw:
                raise BenchError(
                    f"{source}: {where} has channels, so it has no channel or "
                    f"limits of its own; give each channel its limits"
                )
            channels = _channel_list(raw["channels"], where, source)
        roles[str(role)] = ProjectRole(channel, limits, channels, "channels" in raw)
    _no_shared(roles, source)
    return ProjectBench(roles)


def _role_limits(raw: object, where: str, source: str) -> dict[str, float]:
    raw = _table(raw, f"{where}.limits", source)
    return {
        str(key): _limit(str(key), value, f"{where}.limits", source)
        for key, value in raw.items()
    }


def _channel_list(raw: object, where: str, source: str) -> tuple[ProjectChannel, ...]:
    if not isinstance(raw, list):
        raise BenchError(f"{source}: {where}.channels must be a list of tables")
    found = []
    for number, item in enumerate(raw):
        here = f"{where}.channels[{number}]"
        item = _table(item, here, source)
        _only(item, _CHANNEL_KEYS, here, source)
        if "channel" not in item:
            raise BenchError(f"{source}: {here}.channel is missing")
        found.append(
            ProjectChannel(
                _channel(item["channel"], f"{here}.channel", source),
                _role_limits(item.get("limits", {}), here, source),
            )
        )
    return tuple(found)


def _no_shared(roles: Mapping[str, ProjectRole], source: str) -> None:
    """Refuse a channel written twice in a role, or in a list role and another role."""
    where_is: dict[str, str] = {}
    for role, entry in roles.items():
        if not entry.channels:
            continue
        for number, item in enumerate(entry.channels):
            here = f"roles.{role}.channels[{number}]"
            before = where_is.setdefault(item.channel, here)
            if before != here:
                raise BenchError(
                    f"{source}: {before} and {here} are both on {item.channel}; "
                    f"{_ONE_ROLE}"
                )
    for role, entry in roles.items():
        if entry.channel is not None and entry.channel in where_is:
            raise BenchError(
                f"{source}: roles.{role}.channel and {where_is[entry.channel]} are "
                f"both on {entry.channel}; {_ONE_ROLE}"
            )


def _channel(value: object, where: str, source: str) -> str:
    if not isinstance(value, str):
        raise BenchError(
            f'{source}: {where} must be text such as "instrument" or "instrument:channel"'
        )
    name, colon, channel = value.partition(":")
    if not name or (colon and not channel):
        raise BenchError(
            f'{source}: {where} is "{value}"; it must be "instrument" or '
            f'"instrument:channel", with no part empty'
        )
    _instrument_name(name, where, source)
    return value


# composing


def compose(instruments: Mapping[str, Instrument], project: ProjectBench) -> Composed:
    """Join the instruments of this PC and a project's roles into the bench to run on.

    A role's limits become those of the channel it is bound to (of the whole instrument for a
    whole-instrument role). A channel names its instrument by current name or by alias. A role
    with no channel, or whose instrument this PC lacks, is left out of the bench (the latter
    is reported in ``missing``). Two roles on one channel raise ``BenchError``.
    """
    names = {name.casefold(): name for name in instruments}
    for name, instrument in instruments.items():
        for alias in instrument.aliases:
            names.setdefault(alias.casefold(), name)
    roles: dict[str, tuple[str, str | None]] = {}
    missing: dict[str, str] = {}
    renamed: dict[str, str] = {}
    owner: dict[tuple[str, str | None], str] = {}
    limits = {name: dict(item.limits) for name, item in instruments.items()}
    channel_limits = {
        name: {key: dict(value) for key, value in item.channel_limits.items()}
        for name, item in instruments.items()
    }
    lists: dict[str, tuple[tuple[str, str | None], ...]] = {}
    absent: dict[str, str] = {}

    def place(label: str, written_text: str, own: Mapping[str, float]) -> tuple | None:
        written, colon, channel = written_text.partition(":")
        name = names.get(written.casefold())
        if name is None:
            missing[label] = written
            return None
        target = (name, channel if colon else None)
        text = name if target[1] is None else f"{name}:{target[1]}"
        if target in owner:
            raise BenchError(
                f"roles {owner[target]} and {label} are both on {text}; {_ONE_ROLE}"
            )
        owner[target] = label
        if name != written:
            renamed[label] = text
        if target[1] is None:
            limits[name].update(own)
        elif own:
            channel_limits[name].setdefault(target[1], {}).update(own)
        return target

    for role, entry in project.roles.items():
        if entry.channels or entry.is_list:
            targets = []
            for number, item in enumerate(entry.channels):
                label = f"{role}[{number}]"
                target = place(label, item.channel, item.limits)
                if (
                    target is None
                ):  # it keeps its index and blocks like a missing channel
                    written, colon, channel = item.channel.partition(":")
                    target = (written, channel if colon else None)
                    absent[label] = written
                targets.append(target)
            lists[role] = tuple(targets)
        elif entry.channel is not None:
            target = place(role, entry.channel, entry.limits)
            if target is not None:
                roles[role] = target
    bench = Bench(
        {
            name: replace(
                item, limits=limits[name], channel_limits=channel_limits[name]
            )
            for name, item in instruments.items()
        },
        roles,
        lists,
        absent,
    )
    return Composed(bench, missing, renamed)


def seed_project(target: Path, candidates: Sequence[Path]) -> Path | None:
    """Give a new project the bench of the first of ``candidates`` that exists and loads.

    Does nothing when ``target`` exists. Returns the candidate used, or None (nothing written).
    """
    target = Path(target)
    if target.exists():
        return None
    for candidate in candidates:
        candidate = Path(candidate)
        if not candidate.is_file():
            continue
        try:
            project = load_project(candidate)
        except BenchError:
            continue
        # exclusive: a bench.toml that appears meanwhile wins and stays as it is
        if _write_text(target, _project_text(target, project), exclusive=True):
            return candidate
        return None
    return None


# writing


def save_instruments(path: Path, instruments: Mapping[str, Instrument]) -> None:
    """Write ``instruments.toml`` whole or not at all; the folder is made if missing."""
    path = Path(path)
    blocks = ["format = 1\n"]
    for name, item in instruments.items():
        if item.name != name:
            raise BenchError(
                f"{path}: instruments.{name}: the instrument is named {item.name}"
            )
        if item.limits or item.channel_limits:
            raise BenchError(
                f"{path}: instruments.{name}.limits: limits belong to a project's bench"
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
        blocks.append("\n".join(lines) + "\n")
    text = "\n".join(blocks)
    _instruments_from(tomllib.loads(text), str(path))  # what is written must load
    _write_text(path, text)


def save_project(path: Path, project: ProjectBench) -> None:
    """Write a project's ``bench.toml`` whole or not at all; the folder is made if missing."""
    path = Path(path)
    _write_text(path, _project_text(path, project))


def _empty_list(entry: ProjectRole) -> bool:
    """True for a list role with no channel, which needs ``channels = []`` to stay a list."""
    return (
        entry.is_list
        and not entry.channels
        and not entry.limits
        and (entry.channel is None)
    )


def _project_text(path: Path, project: ProjectBench) -> str:
    # format 2 only when a role holds a list: an older app still reads the rest
    listed = any(
        entry.channels or _empty_list(entry) for entry in project.roles.values()
    )
    blocks = [f"format = {2 if listed else 1}\n"]
    for role, entry in project.roles.items():
        where = f"roles.{ascii(role)[1:-1]}"
        lines = [f"[roles.{_key(_utf8(role, path, where))}]"]
        if _empty_list(entry):
            lines.append("channels = []")
        if entry.channel is not None:
            channel = _utf8(entry.channel, path, where + ".channel")
            lines.append(f"channel = {_string(channel)}")
        blocks.append("\n".join(lines) + "\n")
        if entry.limits:
            lines = [f"[roles.{_key(role)}.limits]"]
            for key, value in entry.limits.items():
                _utf8(key, path, f"{where}.limits.{ascii(key)[1:-1]}")
                lines.append(f"{_key(key)} = {_number_text(value)}")
            blocks.append("\n".join(lines) + "\n")
        for number, item in enumerate(entry.channels):
            here = f"{where}.channels[{number}]"
            lines = [
                f"[[roles.{_key(role)}.channels]]",
                f"channel = {_string(_utf8(item.channel, path, here + '.channel'))}",
            ]
            if item.limits:
                pairs = []
                for key, value in item.limits.items():
                    _utf8(key, path, f"{here}.limits.{ascii(key)[1:-1]}")
                    pairs.append(f"{_key(key)} = {_number_text(value)}")
                lines.append(f"limits = {{ {', '.join(pairs)} }}")
            blocks.append("\n".join(lines) + "\n")
    text = "\n".join(blocks)
    _project_from(tomllib.loads(text), str(path))  # what is written must load
    return text


def keep_damaged(path: Path) -> Path | None:
    """Move a file that was read but is not UTF-8 text or not TOML to ``<name>.damaged``.

    The name gets ``.1``, ``.2``, ... when the copy of an earlier one is there. Returns where
    the file went, or None when it is missing, readable (even if the bench refuses its
    content) or cannot be moved. The loaders move nothing.
    """
    path = Path(path)
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
    except OSError:  # unreadable is not damaged: leave it where it is
        return None
    try:
        tomllib.loads(raw.decode("utf-8"))
        return None
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        pass
    kept = path.with_name(path.name + DAMAGED_SUFFIX)
    number = 0
    while kept.exists():
        number += 1
        kept = path.with_name(f"{path.name}{DAMAGED_SUFFIX}.{number}")
    try:
        os.replace(path, kept)
    except OSError:
        return None
    return kept


def _write_text(path: Path, text: str, exclusive: bool = False) -> bool:
    """Write ``text`` whole or not at all: a temp file beside ``path``, fsync, then replace.

    With ``exclusive`` the file is linked into place instead and an existing ``path`` wins:
    nothing is replaced and False is returned. Otherwise returns True.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if exclusive:
            try:
                os.link(temp, path)
            except FileExistsError:
                return False
            except (
                OSError
            ):  # no hard links here (exFAT, some shares): create it exclusively
                return _create_exclusive(path, text)
            return True
        os.replace(temp, path)
        return True
    finally:
        temp.unlink(missing_ok=True)


def _create_exclusive(path: Path, text: str) -> bool:
    """Create ``path`` with ``text``, False when it exists; a partial file is removed."""
    try:
        f = open(path, "x", encoding="utf-8", newline="\n")
    except FileExistsError:
        return False
    try:
        with f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return True


def _utf8(value: str, path: Path, where: str) -> str:
    """``value``, or ``BenchError`` naming the file and key when it cannot be UTF-8 text."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise BenchError(f"{path}: {where} cannot be written as UTF-8 text") from None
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


def _key(name: str) -> str:
    """``name`` as a TOML key: bare when it can be, quoted otherwise."""
    return name if _BARE_KEY.fullmatch(name) else _string(name)


def _number_text(value: float) -> str:
    return repr(float(value))
