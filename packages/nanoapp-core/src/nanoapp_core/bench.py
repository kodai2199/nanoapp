"""The bench: the instruments of the lab and the roles they play, read from a TOML file.

Plain data only. A driver is kept as the text of a plugin reference; nothing is looked up,
started or opened here.
"""

import math
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Bench", "BenchError", "Instrument", "load", "parse"]

_TOP_KEYS = ("instruments", "roles")
_INSTRUMENT_KEYS = (
    "driver",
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

    def without_limits(self, roles: Iterable[str]) -> list[str]:
        """Return the ``"instrument:channel"`` texts of ``roles`` that have no limit at all.

        The texts are sorted and appear once; a whole-instrument role gives the instrument
        name alone. A role the bench does not map is left out.
        """
        found: set[str] = set()
        for role in roles:
            target = self.roles.get(role)
            if target is None:
                continue
            name, channel = target
            if not self.instruments[name].limits_for(channel):
                found.add(name if channel is None else f"{name}:{channel}")
        return sorted(found)


def load(path: Path) -> Bench:
    """Read the bench in the UTF-8 TOML file ``path``, or raise ``BenchError``."""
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
    return parse(data, str(path))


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
    for key in ("driver", "address"):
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
        name, texts["driver"], texts["address"], limits, channel_limits, **times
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
