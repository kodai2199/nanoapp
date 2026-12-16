"""What a test says of a instruments' roles: each role's channel and the limits that channel carries.

`compose` and `limited` turn it into the instruments' own shape: the limits go to the instruments'
channels (that is where the app keeps them), the roles to their channels.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from nanoapp_core import instrument_files


@dataclass(frozen=True)
class RoleChannel:
    channel: str
    limits: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Role:
    channel: str | None = None
    limits: Mapping[str, float] = field(default_factory=dict)
    channels: tuple[RoleChannel, ...] = ()
    is_list: bool = False


@dataclass(frozen=True)
class Roles:
    roles: Mapping[str, Role] = field(default_factory=dict)


def chosen(roles: Roles) -> dict[str, str | list[str]]:
    """Role -> channel text, or a list of them for a list role."""
    found: dict[str, str | list[str]] = {}
    for name, role in roles.roles.items():
        if role.channels or role.is_list:
            found[name] = [item.channel for item in role.channels]
        elif role.channel is not None:
            found[name] = role.channel
    return found


def limited(instruments, roles: Roles) -> dict[str, instrument_files.Instrument]:
    """The instruments (a list or a dict) with the roles' limits on their channels."""
    named = (
        dict(instruments)
        if isinstance(instruments, Mapping)
        else {i.name: i for i in instruments}
    )
    limits = {name: dict(item.limits) for name, item in named.items()}
    per_channel = {
        name: {k: dict(v) for k, v in item.channel_limits.items()}
        for name, item in named.items()
    }
    for role in roles.roles.values():
        for text, own in [
            (role.channel, role.limits),
            *((item.channel, item.limits) for item in role.channels),
        ]:
            if text is None or not own:
                continue
            written, colon, channel = text.partition(":")
            name = next(
                (
                    n
                    for n, item in named.items()
                    if written.casefold()
                    in (n.casefold(), *(a.casefold() for a in item.aliases))
                ),
                None,
            )
            if name is None:
                continue
            if colon:
                per_channel[name].setdefault(channel, {}).update(own)
            else:
                limits[name].update(own)
    return {
        name: replace(item, limits=limits[name], channel_limits=per_channel[name])
        for name, item in named.items()
    }


def compose(instruments, roles: Roles) -> instrument_files.Composed:
    return instrument_files.compose(limited(instruments, roles), chosen(roles))
