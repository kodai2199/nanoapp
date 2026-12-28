"""Which channel plays each role of each experiment: a project's `connections.toml`.

The file maps an experiment id, then a role, to ``"instrument:channel"`` (a list role to a
list of them; a role left empty on purpose is ``""`` or ``[]``). The user's last choice per experiment is kept in the user's settings, so a new
project starts from it. A channel is picked for a role by the project's saved choice, then by
its Wired-to label, then by the user's last choice (`resolve`).
"""

import tomllib
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from nanoapp_core.instrument_files import (
    InstrumentsError,
    Instrument,
    _key,
    _read_toml,
    _string,
    _write_text,
)
from nanoapp_core.plugins import Plugin, PluginNotFound
from nanoapp_core.plugins import resolve as find_entry
from nanoapp_core.settings import UserSettings
from nanoapp_core.store import saving

__all__ = [
    "CONNECTIONS_FORMAT",
    "Candidate",
    "Choice",
    "channels_of",
    "fitting",
    "from_table",
    "holder_of",
    "load_connections",
    "remember",
    "resolve",
    "resolve_picks",
    "resolve_roles",
    "save",
    "saved_lists",
]

CONNECTIONS_FORMAT = 1
# older_roles_noted is accepted and ignored: projects already saved have it.
_TOP_KEYS = ("format", "older_roles_noted", "experiments")

Chosen = str | list[str]


@dataclass(frozen=True)
class Candidate:
    """A channel that fits a role: ``"instrument:channel"``, the label it is wired to and the
    ways its kind may end (``at_end``: ``"zero"``, ``"keep"``)."""

    channel: str
    wired_to: str = ""
    at_end: tuple[str, ...] = ()


@dataclass(frozen=True)
class Choice:
    """The channel resolved for a role (None when none) and how: ``saved``, ``label``,
    ``last`` or ``""``."""

    channel: str | None = None
    how: str = ""


def load_connections(path: Path) -> dict[str, dict[str, Chosen]]:
    """Read a project's `connections.toml`; ``{}`` when it does not exist. Raise `InstrumentsError`
    (a file that is there and cannot be looked at is not taken as missing)."""
    path = Path(path)
    try:
        path.stat()
    except FileNotFoundError:
        return {}
    except OSError:
        pass  # said by the read
    data = _read_toml(path)
    source = str(path)
    for key in data:
        if key not in _TOP_KEYS:
            raise InstrumentsError(f"{source}: unknown key {key}")
    if data.get("format") != CONNECTIONS_FORMAT or isinstance(data.get("format"), bool):
        raise InstrumentsError(f"{source}: format must be {CONNECTIONS_FORMAT}")
    found: dict[str, dict[str, Chosen]] = {}
    experiments = data.get("experiments", {})
    if not isinstance(experiments, Mapping):
        raise InstrumentsError(f"{source}: experiments must be a table")
    for experiment, roles in experiments.items():
        if not isinstance(roles, Mapping):
            raise InstrumentsError(
                f"{source}: experiments.{experiment} must be a table"
            )
        found[str(experiment)] = {}
        for role, value in roles.items():
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                found[str(experiment)][str(role)] = list(value)
            elif isinstance(value, str):
                found[str(experiment)][str(role)] = value
            else:
                raise InstrumentsError(
                    f"{source}: experiments.{experiment}.{role} must be "
                    f'"instrument:channel" or a list of them'
                )
    return found


def _write(path: Path, found: Mapping[str, Mapping[str, Chosen]]) -> None:
    blocks = [f"format = {CONNECTIONS_FORMAT}\n"]
    for experiment, roles in found.items():
        lines = [f"[experiments.{_key(experiment)}]"]
        for role, value in roles.items():
            text = (
                _string(value)
                if isinstance(value, str)
                else "[" + ", ".join(_string(v) for v in value) + "]"
            )
            lines.append(f"{_key(role)} = {text}")
        blocks.append("\n".join(lines) + "\n")
    text = "\n".join(blocks)
    tomllib.loads(text)  # what is written must load
    _write_text(path, text)


def save(path: Path, experiment: str, roles: Mapping[str, Chosen]) -> None:
    """Make ``roles`` the whole table of ``experiment`` in the project's file, in one write; the
    other experiments' stay. Raise `InstrumentsError` for a file that cannot be read: it is never
    written over."""
    path = Path(path)
    with saving(path):  # another app may be confirming too
        found = load_connections(path)
        found[experiment] = dict(roles)
        _write(path, {key: value for key, value in found.items() if value})


def remember(
    settings: UserSettings, experiment: str, channels: Mapping[str, str]
) -> UserSettings:
    """The user's settings with ``channels`` as their last choice for roles of ``experiment``."""
    last = {key: dict(value) for key, value in settings.last_channels.items()}
    last.setdefault(experiment, {}).update(channels)
    return settings.with_value("last_channels", last)


def channels_of(value: Chosen | None) -> list[str]:
    """The channels a saved value names: a text is one, `""` and `[]` are none."""
    return [v for v in ([value] if isinstance(value, str) else value or ()) if v]


def holder_of(taken: Mapping[str, str], channel: str) -> str | None:
    """The field that already holds `channel`, or the instrument it is a part of (or a
    channel of): one instrument is not a whole ("i") and a channel ("i:a") in one run."""
    if channel in taken:
        return taken[channel]
    instrument, colon, _ = channel.partition(":")
    for other, field_name in taken.items():
        name, other_colon, _ = other.partition(":")
        if name == instrument and (not colon or not other_colon):
            return field_name
    return None


def from_table(
    roles: Sequence[object],
    instruments: Mapping[str, Instrument],
    found: Sequence[Plugin],
    table: Mapping[str, Chosen],
    picked: Collection[str] = (),
) -> dict[str, Chosen]:
    """The channels of ``roles`` as the project's ``table`` for the experiment says them,
    with no label or last choice standing in: what the command line runs on. The roles in
    ``picked`` are the caller's. `ValueError` names the first role the table does not answer."""
    chosen: dict[str, Chosen] = {}
    taken: dict[str, str] = {}  # channel -> the role that holds it
    for item in roles:
        if item.name in picked:
            continue
        kept = channels_of(table.get(item.name))
        channels = [_current(text, instruments) for text in kept]
        offered = {c.channel for c in fitting(instruments, found, item.kind)}
        way = (
            f"confirm the connections in NanoApp, or give "
            f"--pick {item.name}=instrument:channel"
        )
        for text, channel in zip(kept, channels, strict=True):
            if channel not in offered:
                raise ValueError(
                    f"'{item.name}': the project's connections give it '{text}', which is "
                    f"gone or is no {item.kind}; {way}"
                )
            if holder := holder_of(taken, channel):
                raise ValueError(
                    f"'{item.name}': the project's connections give it '{text}', which "
                    f"is already picked for '{holder}'; {way}"
                )
            taken[channel] = item.name
        if item.shape == "list":
            needed = item.min > 0
        else:
            needed = item.shape == "one"
            if len(channels) > 1:
                raise ValueError(
                    f"'{item.name}': it takes one channel, the project's connections give "
                    f"it '{', '.join(kept)}'; {way}"
                )
        if needed and not channels:
            raise ValueError(
                f"'{item.name}': the project's connections give it no channel; {way}"
            )
        if channels:
            chosen[item.name] = channels if item.shape == "list" else channels[0]
    return chosen


def resolve(
    role: str,
    candidates: Sequence[Candidate],
    saved: str | None,
    last: str | None,
    taken: Sequence[str] = (),
) -> Choice:
    """The channel for ``role``, among the ``candidates`` that fit its kind (the channels
    in ``taken`` by other roles left out). In order: the project's ``saved`` choice; the one
    candidate wired to the role's name (case aside); the user's ``last`` choice. Each applies only
    while its channel is still among the candidates."""
    free = [item for item in candidates if item.channel not in taken]
    names = {item.channel for item in free}
    if saved in names:
        return Choice(saved, "saved")
    same = [item for item in free if item.wired_to.casefold() == role.casefold()]
    if len(same) == 1:
        return Choice(same[0].channel, "label")
    if last in names:
        return Choice(last, "last")
    return Choice()


def fitting(
    instruments: Mapping[str, Instrument], found: Sequence[Plugin], kind: str
) -> list[Candidate]:
    """The channels (``"instrument"`` for a whole-instrument kind) whose driver plays the
    role kind ``kind``, in the instruments' order, each with its Wired-to label."""
    items: list[Candidate] = []
    for name, item in instruments.items():
        try:
            spec = find_entry(found, item.driver, "driver").spec
        except PluginNotFound:
            continue
        declared = spec.kind_named(kind)
        if declared is None:
            continue
        if declared.whole_instrument:
            if spec.plays(None, kind, ()) is None:
                items.append(
                    Candidate(name, item.wired_to.get("", ""), declared.at_end)
                )
            continue
        items.extend(
            Candidate(
                f"{name}:{channel.name}",
                item.wired_to.get(channel.name, ""),
                declared.at_end,
            )
            for channel in spec.channels
            if kind in channel.kinds
        )
    return items


def _current(text: str | None, instruments: Mapping[str, Instrument]) -> str | None:
    """``text`` (``"instrument:channel"``) with the instrument written by its current name
    when it was saved under an alias."""
    if text is None:
        return None
    written, colon, rest = text.partition(":")
    for name, item in instruments.items():
        if written.casefold() in (
            name.casefold(),
            *(a.casefold() for a in item.aliases),
        ):
            return name + colon + rest
    return text


def resolve_roles(
    roles: Sequence[object],
    instruments: Mapping[str, Instrument],
    found: Sequence[Plugin],
    saved: Mapping[str, Chosen],
    last: Mapping[str, str],
) -> dict[str, Choice]:
    """`resolve` every single role of an experiment (``roles``: its declared roles), in
    order; a channel chosen for one role is not offered to the next. List roles are left out."""
    return resolve_picks(
        roles,
        lambda kind: fitting(instruments, found, kind),
        lambda text: _current(text, instruments),
        saved,
        last,
    )


def resolve_picks(
    roles: Sequence[object],
    candidates: Callable[[str], Sequence[Candidate]],
    current: Callable[[str], str | None],
    saved: Mapping[str, Chosen],
    last: Mapping[str, str],
) -> dict[str, Choice]:
    """`resolve_roles` with the channels given by ``candidates(kind)`` and a channel's
    text brought up to date by ``current`` (the live instruments have both, not the instruments).
    A channel the project saved for a role is not offered to any other, earlier ones too; a role
    saved empty stays empty."""
    held = [
        current(text) or text
        for item in roles
        for text in channels_of(saved.get(item.name))
    ]
    chosen: dict[str, Choice] = {}
    taken: list[str] = []
    for item in roles:
        if item.shape == "list":
            continue
        kept = channels_of(saved.get(item.name))
        # confirmed as none: no label or last choice stands in
        if item.name in saved and not kept:
            chosen[item.name] = Choice(None, "saved")
            continue
        mine = current(kept[0]) if len(kept) == 1 else None
        used = last.get(item.name)
        choice = resolve(
            item.name,
            candidates(item.kind),
            mine,
            current(used) if used else None,
            [*taken, *(c for c in held if c != mine)],
        )
        chosen[item.name] = choice
        if choice.channel is not None:
            taken.append(choice.channel)
    return chosen


def saved_lists(
    roles: Sequence[object],
    current: Callable[[str], str | None],
    saved: Mapping[str, Chosen],
) -> dict[str, list[str]]:
    """The channels the project saved for each list role of ``roles``, brought up to date."""
    return {
        item.name: [current(text) or text for text in channels_of(saved[item.name])]
        for item in roles
        if item.shape == "list" and item.name in saved
    }
