"""What the bench knows of each channel's level: what it set, what a run left, what was lost, what was read."""

import dataclasses
import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING

from nanoapp_core.errors import Refused
from nanoapp_core.live.limits import (
    _MAX_STEP_DELAY,
)
from nanoapp_core.live.records import _Kept
from nanoapp_core.live.views import (
    KeptChannel,
)
from nanoapp_sdk.problem import Problem

if TYPE_CHECKING:
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.view import Viewing
    from nanoapp_core.live.walk import Walks
    from nanoapp_core.live.zero import Zeroing


class Levels:
    """The last voltage the bench set on each role, the channels not known to be at zero, what a run left on, the readings, and the 10-second rule's warnings. It owns that state; the others ask through its methods."""

    def __init__(self, lock: threading.RLock, warning_seconds):
        self._lock = lock
        self._warning_seconds = warning_seconds
        self._readings: dict[str, dict[str, tuple[float | None, float]]] = {}
        self._out: dict[str, float] = {}  # role -> the last voltage the bench set
        self._lost: dict[
            str, float | None
        ] = {}  # role -> its value when the instrument was lost (None: not known)
        self._lost_why: dict[str, Problem] = {}  # role -> why, when not just "lost"
        # (instrument, channel) -> what a run left on there (M6.4 D6)
        self._kept: dict[tuple[str, str | None], _Kept] = {}
        self._accepted: set[str] = set()
        self._warned: dict[str, float] = {}

    def wire(
        self,
        *,
        channels: "Channels",
        life: "Lifecycle",
        loans: "Loans",
        notify: "Notifier",
        viewing: "Viewing",
        walks: "Walks",
        zeroing: "Zeroing",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._channels = channels
        self._life = life
        self._loans = loans
        self._notify = notify
        self._viewing = viewing
        self._walks = walks
        self._zeroing = zeroing

    # what the others may read
    @property
    def warning_seconds(self) -> float:
        """How long the 10-second rule asks to wait."""
        return self._warning_seconds

    def has_warnings(self) -> bool:
        """Some role is under a warning (a view must age it)."""
        return bool(self._warned)

    def out_of(self, role: str) -> float | None:
        """The last voltage the bench set on the role, if it knows."""
        return self._out.get(role)

    def outs(self) -> dict[str, float]:
        """A copy of every role's last voltage set."""
        return dict(self._out)

    def lost_value(self, role: str) -> float | None:
        """The value of a role lost (None: not known); `is_lost` says whether it is."""
        return self._lost.get(role)

    def is_lost(self, role: str) -> bool:
        return role in self._lost

    def lost_roles(self) -> list[str]:
        return list(self._lost)

    def lost_reason(self, role: str) -> Problem | None:
        """Why a role is lost, when it is not just "lost"."""
        return self._lost_why.get(role)

    def has_lost_reasons(self) -> bool:
        return bool(self._lost_why)

    def kept_values(self) -> list[_Kept]:
        """What runs left on, the channels' records."""
        return list(self._kept.values())

    def kept_at(self, instrument: str | None, channel: str | None) -> _Kept | None:
        return self._kept.get((instrument, channel))

    def kept_roles(self) -> set[str]:
        return {h.role for h in self._kept.values()}

    def readings_of(self, role: str) -> dict[str, tuple[float | None, float]] | None:
        return self._readings.get(role)

    def reading_roles(self) -> list[str]:
        return list(self._readings)

    def is_accepted(self, role: str) -> bool:
        return role in self._accepted

    def warned_at(self, role: str) -> float | None:
        return self._warned.get(role)

    # what the others change
    def lose(self, role: str, why: Problem | None = None) -> None:
        """The role's channel is not known to be at zero (it was `out`, if the bench set it)."""
        self._lost[role] = self._out.get(role)
        if why is not None:
            self._lost_why[role] = why

    def lose_unknown(self, role: str, reason: Problem) -> None:
        """A set raised: the level is not known, so it is not believed where it was."""
        self._lost[role] = None
        self._lost_why[role] = reason
        self._out.pop(role, None)

    def keep(self, kept: _Kept) -> None:
        """A run left the channel on: remember it."""
        self._kept[(kept.instrument, kept.channel)] = kept

    def drop_kept(self, role: str) -> None:
        """Forget what a run left on the role's channel (no notice)."""
        for key in [k for k, h in self._kept.items() if h.role == role]:
            del self._kept[key]

    def rename_instrument(self, old: str, new: str) -> None:
        """What runs left on follows the instrument to its new name."""
        self._kept = {
            (new if key[0] == old else key[0], key[1]): (
                dataclasses.replace(kept, instrument=new) if key[0] == old else kept
            )
            for key, kept in self._kept.items()
        }

    def end_notices(self) -> None:
        """The bench ends: an acceptance and a warning end with it."""
        self._accepted.clear()
        self._warned.clear()

    def settle(self, role: str) -> None:
        """The role's limits are set: nothing to accept, no warning."""
        self._accepted.discard(role)
        self._warned.pop(role, None)

    def renumber(self, role: str, moves: dict[str, str]) -> None:
        """The channels of the list role `role` moved (`moves`: old name to new name): what is
        known of them follows, and what is known of those that went is dropped."""

        def carried(table: dict) -> dict:
            kept = {k: v for k, v in table.items() if not k.startswith(f"{role}[")}
            kept.update({moves[k]: v for k, v in table.items() if k in moves})
            return kept

        self._out = carried(self._out)
        self._lost = carried(self._lost)
        self._lost_why = carried(self._lost_why)
        self._readings = carried(self._readings)
        self._warned = carried(self._warned)
        self._accepted = {
            moves.get(r, r)
            for r in self._accepted
            if r in moves or not r.startswith(f"{role}[")
        }
        self._kept = {
            key: (dataclasses.replace(h, role=moves[h.role]) if h.role in moves else h)
            for key, h in self._kept.items()
            if h.role in moves or not h.role.startswith(f"{role}[")
        }

    def set_readings(
        self, role: str, values: dict[str, tuple[float | None, float]]
    ) -> None:
        self._readings[role] = values

    def add_reading(
        self, role: str, quantity: str, value: float | None, at: float
    ) -> None:
        self._readings.setdefault(role, {})[quantity] = (value, at)

    def drop_readings(self, roles: Sequence[str] | None = None) -> None:
        """Forget the readings of these roles (every role's when none are named)."""
        if roles is None:
            self._readings.clear()
        for role in roles or ():
            self._readings.pop(role, None)

    def set_out(self, role: str, value: float) -> None:
        with self._lock:
            self._out[role] = value
            if value == self._channels.zero_of(role):
                self._lost.pop(role, None)
                self._lost_why.pop(role, None)
                self._zeroing.drop_not_safe(role)
        self._notify.mark("roles", "zero", "ready")

    def away(self, role: str) -> bool:
        """The role's channel is not known to be at zero: it was set away from zero, or a
        run left it not safe (`_lost`, whatever the last value known). Caller holds the lock."""
        if self._channels.keep_only(role):  # a kind that only keeps is never away
            return False
        return role in self._lost or self.off(role, self._out.get(role))

    def away_value(self, role: str) -> float | None:
        """The value to name for a role `_away` says is not at zero; None when unknown."""
        for value in (self._out.get(role), self._lost.get(role)):
            if self.off(role, value):
                return value
        return None

    def off(self, role: str, value: float | None) -> bool:
        """A value the bench set that is not the role's zero; a kind that only keeps has
        none to be away from."""
        return (
            value is not None
            and not self._channels.keep_only(role)
            and value != self._channels.zero_of(role)
        )

    def kept_for(self, role: str) -> _Kept | None:
        """What a run left the role's channel at, while it stays kept. Caller holds the lock."""
        with self._lock:
            target = self._channels.target(role)
            if target is None:
                return None
            return self._kept.get((target.instrument, target.channel))

    def clear_kept(self, role: str) -> None:
        """The channel is not kept any more: the bench owns its value again."""
        with self._lock:
            for key in [k for k, h in self._kept.items() if h.role == role]:
                del self._kept[key]
        self._notify.mark("roles", "ready")

    def kept(self) -> list[KeptChannel]:
        """The channels a run left on that the bench has not taken back, for the quit
        question; a kind that only keeps is left out (it is always in that state)."""
        with self._lock:
            return sorted(
                (
                    KeptChannel(h.instrument, h.channel, h.value, h.unit, h.run, h.role)
                    for h in self._kept.values()
                    if h.blocking
                ),
                key=lambda h: (h.instrument, h.channel or ""),
            )

    def forget(self, roles: Sequence[str]) -> None:
        """Roles whose channel changes or goes: what is known of them ends, except that
        a role not safe stays so until a zero reaches it (the callers refuse first)."""
        for role in roles:
            self._accepted.discard(role)
            self._warned.pop(role, None)
            self._readings.pop(role, None)
            self._out.pop(role, None)
            for key in [k for k, h in self._kept.items() if h.role == role]:
                del self._kept[key]

    def warn(self, role: str) -> None:
        """Start the countdown before working without limits is accepted."""
        with self._lock:
            self._life.check_open()
            info = self._channels.role_info(role)
            self._loans.check_lent_role(role)
            self._walks.check_still(role)
            limits, state = self._viewing.limits_state(info)
            for limit in limits:
                if limit.error:  # no way round a value the bench refuses
                    raise Refused(
                        Problem(
                            "invalid", {"reason": limit.error, "max": _MAX_STEP_DELAY}
                        )
                    )
            if state in ("set", "not-needed"):
                raise Refused(Problem("limits-set", {"role": role}))
            if role in self._accepted:
                return  # accepted already: nothing to count down
            self._warned[role] = self._walks.clock()
        self._notify.mark("roles")

    def accept(self, role: str) -> None:
        """Accept working without limits, once `warning_seconds` have passed since `warn`."""
        with self._lock:
            self._life.check_open()
            info = self._channels.role_info(role)
            self._loans.check_lent_role(role)
            self._walks.check_still(role)
            started = self._warned.get(role)
            if started is None:
                raise Refused(Problem("not-warned", {"role": role}))
            if self._viewing.limits_state(info)[1] in ("set", "not-needed"):
                self._warned.pop(role, None)
                raise Refused(Problem("limits-set", {"role": role}))
            left = self._warning_seconds - (self._walks.clock() - started)
            if left > 0:
                raise Refused(Problem("too-early", {"seconds": left}))
            del self._warned[role]
            self._accepted.add(role)
        self._notify.mark("roles", "ready")

    def cancel_warning(self, role: str) -> None:
        """Drop the 10-second warning of a role that was asked to work without limits."""
        with self._lock:
            self._channels.role_info(role)
            self._walks.check_still(role)
            self._warned.pop(role, None)
        self._notify.mark("roles")
