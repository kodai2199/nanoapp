"""What the instruments keep about a role: a channel a run left on, a role's facts, where its saved
channel leads on this PC."""

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class _Kept:
    """A channel a run left on, as the instruments remember it."""

    role: str
    instrument: str
    channel: str | None
    value: float | None
    unit: str
    run: str
    blocking: bool  # False for a kind that only keeps: it is always in that state


@dataclass(frozen=True)
class _RoleInfo:
    """One channel the instruments hold: its name is the channel text, `uses` the roles of
    the experiments (and runs) it is bound for, `label` what the first of them calls it."""

    name: str
    kind: str
    uses: tuple[tuple[str, str, int | None], ...] = ()  # scope, role, place in list
    label: str | dict | None = None
    held_over: bool = False  # it has the kind it had, until it is at rest


@dataclass(frozen=True)
class _Target:
    """Where a role's saved channel leads on this PC."""

    instrument: str | None  # the current name; None when the PC has no such instrument
    channel: str | None
    written: str
    hidden: bool = False  # a simulated instrument, with the simulated ones off

    @property
    def usable(self) -> bool:
        return self.instrument is not None and not self.hidden

    @property
    def text(self) -> str:
        if self.channel is None:
            return str(self.instrument)
        return f"{self.instrument}:{self.channel}"


@dataclass(frozen=True)
class _Held:
    """What a role is bound to: one channel (``"instrument:channel"``), or a list role's."""

    channel: str | None = None
    channels: tuple[str, ...] = ()
    is_list: bool = False  # a list role with no channel yet is still a list
    kind: str = ""  # from the declaration of whoever bound it
    label: str | dict | None = None


@dataclass(frozen=True)
class _Entry:
    """A bound role's channel and the limits that channel carries (the instrument's)."""

    channel: str | None = None
    limits: Mapping[str, float] = field(default_factory=dict)
