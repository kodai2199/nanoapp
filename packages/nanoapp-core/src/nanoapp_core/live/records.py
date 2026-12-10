"""What the bench keeps about a role: a channel a run left on, a role's facts, where its saved
channel leads on this PC."""

from dataclasses import dataclass


@dataclass(frozen=True)
class _Kept:
    """A channel a run left on, as the bench remembers it."""

    role: str
    instrument: str
    channel: str | None
    value: float | None
    unit: str
    run: str
    blocking: bool  # False for a kind that only keeps: it is always in that state


@dataclass(frozen=True)
class _RoleInfo:
    name: str
    kind: str
    needed_by: tuple[str, ...]
    role: str | None = None  # a list role's name, when this is one of its channels
    index: int | None = None  # ... and the channel's place in the list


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
