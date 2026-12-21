"""The channels the instruments hold for the experiments that are open: what binds a role to one, their limits, and what the instruments know of each."""

import contextlib
import dataclasses
import threading
from collections.abc import Iterator, Mapping, Sequence

from nanoapp_sdk.spec import KindSpec

from nanoapp_core import instrument_files
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import State
from nanoapp_core.live.parts import Part
from nanoapp_core.live.limits import (
    _MAX_STEP_DELAY,
    _below_output,
    _Invalid,
    _limit_error,
    _parse_limit,
)
from nanoapp_core.live.records import _Entry, _Held, _Kept, _RoleInfo, _Target
from nanoapp_core.live.views import KeptChannel
from nanoapp_core.names import plain_text
from nanoapp_core.wiring import Candidate, fitting
from nanoapp_sdk.problem import Problem


class Channels(Part):
    """The roles the experiments ask for, the channels each open experiment or run binds them to (per scope, never one map of role names), and their limits; and what the instruments know of each channel's level: the last voltage it set, the channels not known to be at zero, what a run left on, the readings and the 10-second rule's warnings. All of it is kept per channel, named by the channel text. It owns that state; others read it and ask it to change."""

    def __init__(self, lock: threading.RLock, warning_seconds):
        self._lock = lock
        # experiment id (or run) -> role -> the channel(s) bound for it, while it is open
        self.scopes: dict[str, dict[str, _Held]] = {}
        self.roles: list[_RoleInfo] = []
        self.declared: dict[
            str, tuple[str, tuple[str, ...]]
        ] = {}  # role -> kind, needed_by
        self.labels: dict[
            str, str | dict
        ] = {}  # role -> the label an experiment gives it
        self.shapes: dict[str, tuple[int, int | None]] = {}  # list role -> (min, max)
        self.kinds: dict[str, KindSpec] = {}
        self._warning_seconds = warning_seconds
        self._readings: dict[str, dict[str, tuple[float | None, float]]] = {}
        self._out: dict[str, float] = {}  # role -> the last voltage the instruments set
        self._lost: dict[
            str, float | None
        ] = {}  # role -> its value when the instrument was lost (None: not known)
        self._lost_why: dict[str, Problem] = {}  # role -> why, when not just "lost"
        # (instrument, channel) -> what a run left on there (M6.4 D6)
        self._kept: dict[tuple[str, str | None], _Kept] = {}
        self._accepted: set[str] = set()
        self._warned: dict[str, float] = {}

    def read_roles(self) -> None:
        """The roles every installed experiment asks for, in order of first appearance."""
        found: dict[str, str] = {}
        needed: dict[str, list[str]] = {}
        conflicts: dict[str, list[str]] = {}
        shapes: dict[str, tuple[int, int | None]] = {}  # list roles: (min, max)
        labels: dict[str, str | dict] = {}
        single: set[str] = set()  # roles an experiment asks as one channel
        for plugin in self._connections.plugins:
            for entry in plugin.entries:
                if entry.kind != "experiment":
                    continue
                for item in entry.spec.roles:
                    name, kind = item.name, item.kind
                    if item.label and name not in labels:
                        labels[name] = item.label
                    if name not in found:
                        found[name] = kind
                    elif found[name] != kind:
                        conflicts.setdefault(name, [found[name]])
                        if kind not in conflicts[name]:
                            conflicts[name].append(kind)
                    if item.shape == "list":  # the tightest of what experiments ask
                        low, high = shapes.get(name, (0, None))
                        ceiling = (
                            high
                            if item.max is None
                            else item.max
                            if high is None
                            else min(high, item.max)
                        )
                        shapes[name] = (max(low, item.min), ceiling)
                    else:
                        single.add(name)
                    users = needed.setdefault(name, [])
                    if plain_text(entry.name) not in users:
                        users.append(plain_text(entry.name))
        self.declared = {
            name: (kind, tuple(needed[name])) for name, kind in found.items()
        }
        self.shapes = shapes
        self.labels = labels
        self._expand_roles()
        for name, kinds in conflicts.items():
            self._connections.add_problem(
                Problem("role-kind-conflict", {"role": name, "kinds": list(kinds)})
            )
        for name, (low, high) in shapes.items():
            if high is not None and low > high:
                self._connections.add_problem(
                    Problem(
                        "list-shape-conflict",
                        {"role": name, "low": low, "high": high},
                    )
                )
            if name in single:
                self._connections.add_problem(
                    Problem("role-shape-conflict", {"role": name})
                )

    def _expand_roles(self) -> None:
        """The channels the instruments hold: one per channel some scope binds a role to, and any
        channel whose state is not settled (away from zero, lost, kept or walking), which
        stays held until it is. A channel is named by its text, `"instrument:channel"`."""
        uses: dict[str, list[tuple[str, str, int | None]]] = {}
        kinds: dict[str, str] = {}
        for scope, held in self.scopes.items():
            for role, item in held.items():
                declared = self.declared.get(role)
                if declared is None:
                    continue
                texts = item.channels if item.is_list else (item.channel,)
                for place, text in enumerate(texts):
                    if text is None:
                        continue
                    key = self.channel_key(text)
                    uses.setdefault(key, []).append(
                        (scope, role, place if item.is_list else None)
                    )
                    kinds.setdefault(key, declared[0])
        before = {info.name: info for info in self.roles}
        found: dict[str, _RoleInfo] = {}
        for key, items in uses.items():
            needed = tuple(
                dict.fromkeys(
                    name for _, role, _ in items for name in self.declared[role][1]
                )
            )
            found[key] = _RoleInfo(key, kinds[key], needed, tuple(items))
        held_on = [
            dataclasses.replace(info, uses=())
            for key, info in before.items()
            if key not in found and self._unsettled(key)
        ]
        self.roles = [*found.values(), *held_on]
        # A kind stays known after the last channel of it is let go: a zero still on its way
        # asks for it.
        self.kinds |= {info.kind: self._kind_declared(info.kind) for info in self.roles}

    def release_settled(self) -> None:
        """Let go of the channels no scope binds that are now at rest."""
        if any(not i.uses and not self._unsettled(i.name) for i in self.roles):
            self._expand_roles()

    def _unsettled(self, key: str) -> bool:
        """The channel is not known to be at rest: the instruments keep it in view."""
        return (
            key in self._lost
            or self.off(key, self._out.get(key))
            or any(h.role == key and h.blocking for h in self._kept.values())
            or self._walks.walking(key)
        )

    def channel_key(self, text: str) -> str:
        """The name the instruments hold channel `text` under: its instrument as the file
        spells it now."""
        written, colon, channel = text.strip().partition(":")
        name = self._connections.names().get(written.casefold())
        return (name or written) + colon + channel

    def bind_scope(
        self, scope: str, roles: Mapping[str, str | Sequence[str] | None]
    ) -> None:
        """Bind the roles of `scope` (an experiment's page, a run) to channels for as long as
        it is open; it replaces what the scope had. A role takes a channel text, a list role
        takes its channels in order, None leaves the role unbound. Two scopes may give one
        role name different channels: what the instruments know of a channel is its own."""
        with self._lock:
            self._life.check_open()
            held = _held_of(roles)
            if held == self.scopes.get(scope, {}):
                return
            if held:
                self.scopes[scope] = held
            else:
                self.scopes.pop(scope, None)
            self._expand_roles()
            for target in self.bound().values():
                if target.instrument is None:
                    continue
                agent = self._walks.agents.get(target.instrument)
                if agent is not None:
                    agent.wake.set()
                if (
                    agent is not None
                    and self._connections.state_of(target.instrument)
                    is not State.CONNECTED
                ):
                    self._connections.want_connected(agent)
            self._notify.mark("roles", "ready", "readings")

    @contextlib.contextmanager
    def trying(
        self, scope: str, roles: Mapping[str, str | Sequence[str] | None]
    ) -> Iterator[None]:
        """Inside the block the instruments read as if `scope` had bound `roles`; nothing is
        woken or connected, and what it held before comes back at the end."""
        with self._lock:
            scopes, found, kinds = self.scopes, self.roles, dict(self.kinds)
            held = _held_of(roles)
            self.scopes = {**scopes, scope: held} if held else scopes
            try:
                self._expand_roles()
                yield
            finally:
                self.scopes, self.roles, self.kinds = scopes, found, kinds

    def unbind_scope(self, scope: str) -> None:
        """The roles of `scope` are no longer bound (its page closed, its run ended)."""
        self.bind_scope(scope, {})

    def scope_of(self, scope: str) -> dict[str, str | list[str]]:
        """The channels `scope` has bound, by role (those bound for scope "", every
        experiment's, under them)."""
        with self._lock:
            return {
                role: item.channel if not item.is_list else list(item.channels)
                for use in ("", scope)
                for role, item in self.scopes.get(use, {}).items()
            }

    def _kind_declared(self, name: str) -> KindSpec:
        """The kind as the first installed driver that declares it describes it.

        A role is read before any driver is bound, so the declaration of the driver that ends
        up bound is not known yet; a kind nobody declares is a bare name (nothing can bind it).
        """
        for plugin in self._connections.plugins:
            for entry in plugin.entries:
                if entry.kind != "driver":
                    continue
                found = entry.spec.kind_named(name)
                if found is not None:
                    return found
        return KindSpec(name)

    def bound_methods(self, info: _RoleInfo, target: _Target) -> tuple[str, ...] | None:
        """The methods the bound instrument's driver declares for the role's kind."""
        item = (
            self._connections.file.get(target.instrument) if target.instrument else None
        )
        offer = (
            self._connections.declares(self._connections.lookup(item.driver)[0])
            if item
            else None
        )
        found = offer.kind_named(info.kind) if offer else None
        return found.methods if found is not None else None

    def entry(self, key: str) -> _Entry | None:
        """The channel `key` (its text) and the limits it carries; None when the instruments hold
        no such channel."""
        if not any(info.name == key for info in self.roles):
            return None
        return _Entry(key, self.limits_of(key))

    def limits_of(self, text: str | None) -> dict[str, float]:
        """The limits of the channel ``text`` (``"instrument:channel"``) on this PC."""
        if text is None:
            return {}
        written, colon, channel = text.partition(":")
        name = self._connections.names().get(written.casefold())
        item = self._connections.file.get(name) if name else None
        return item.limits_for(channel if colon else None) if item else {}

    def facts_of(self, text: str | None) -> dict:
        """The facts of channel ``text``: ``{"limits", "model", "label", "switches"}`` (see ``instrument_files.facts_of``)."""
        written, colon, channel = (text or "").partition(":")
        name = self._connections.names().get(written.casefold()) if text else None
        item = self._connections.file.get(name) if name else None
        spec = (
            self._connections.declares(self._connections.lookup(item.driver)[0])
            if item
            else None
        )
        return instrument_files.facts_of(item, spec, channel if colon else None)

    def kind_for(self, role: str, name: str | None = None) -> KindSpec:
        """The kind as the driver the role is bound to declares it (two drivers may
        declare one name differently); the first installed declaration when unbound.
        `name` is the kind's name when the role may be gone (a binding still holds it)."""
        with self._lock:
            info = next((i for i in self.roles if i.name == role), None)
            kind = info.kind if info is not None else name
            if info is None and name is None:
                raise Refused(Problem("not-found", {"name": role}))
            target = self.target(role) if info is not None else None
            if target is not None and target.instrument in self._connections.file:
                item = self._connections.file[target.instrument]
                found = self._connections.declares(
                    self._connections.lookup(item.driver)[0]
                )
                found = found.kind_named(kind) if found is not None else None
                if found is not None:
                    return found
            return self.kinds[kind]

    def zero_of(self, role: str, name: str | None = None) -> float:
        """The value that is zero for the role's kind, as its driver declares it (0.0 for
        a kind that declares none). An unknown role or binding raises: it is a bug."""
        return self.kind_for(role, name).zero

    def target(self, role: str) -> _Target | None:
        entry = self.entry(role)
        if entry is None or entry.channel is None:
            return None
        written, colon, channel = entry.channel.partition(":")
        name = self._connections.names().get(written.casefold())
        if name is None:
            return _Target(None, channel if colon else None, written)
        return _Target(
            name,
            channel if colon else None,
            written,
            hidden=self._connections.hidden(self._connections.file[name]),
        )

    def role_info(self, role: str) -> _RoleInfo:
        for info in self.roles:
            if info.name == role:
                return info
        raise Refused(Problem("not-found", {"name": role}))

    def hold(self, text: str) -> _RoleInfo:
        """The channel `text`, held: one no scope binds (set by hand from the Instruments
        page) plays the first kind its driver says it plays that has a setting, and
        `release_settled` lets it go once it is at rest."""
        with self._lock:
            key = self.channel_key(text)
            for info in self.roles:
                if info.name == key:
                    return info
            name, _, channel = key.partition(":")
            item = self._connections.instrument(name)
            spec = self._connections.declares(self._connections.lookup(item.driver)[0])
            played = spec.channel_kinds(channel) if spec and channel else None
            kind = next(
                (
                    k
                    for k in played or ()
                    if (declared := spec.kind_named(k)) and declared.setting
                ),
                None,
            )
            if kind is None:
                raise Refused(Problem("no-setting", {"role": key}))
            info = _RoleInfo(key, kind, ())
            self.roles.append(info)
            self.kinds[kind] = self._kind_declared(kind)
            self._notify.mark("roles")
            return info

    def bound(self) -> dict[str, _Target]:
        """Role to target, for every shown role bound to an instrument of this PC."""
        found = {}
        for info in self.roles:
            target = self.target(info.name)
            if target is not None and target.usable:
                found[info.name] = target
        return found

    def roles_on(self, name: str) -> list[str]:
        """The roles bound to the instrument `name`."""
        return [r for r, t in self.bound().items() if t.instrument == name]

    def used_instruments(self) -> list[str]:
        with self._lock:
            used = {target.instrument for target in self.bound().values()}
            return [name for name in self._connections.file if name in used]

    def bindings(self, name: str) -> dict[str, dict]:
        """The instruments run's bindings for one instrument, from the parts as they are now."""
        with self._lock:
            found = {}
            for role, target in self.bound().items():
                if target.instrument != name:
                    continue
                kind = self.kind_for(role)
                limits = {}
                if target.channel is not None:
                    limits = dict(self.entry(role).limits)
                if any(_limit_error(key, value) for key, value in limits.items()):
                    continue  # a limit the instruments refuse: never sent to a driver
                found[role] = {
                    "name": role,
                    "channel": target.channel,
                    "kind": kind.name,
                    "limits": limits,
                }
            return found

    @staticmethod
    def signature(bindings: Mapping[str, dict]) -> tuple:
        return tuple(
            (
                role,
                item["channel"],
                item["kind"],
                tuple(sorted(item["limits"].items())),
            )
            for role, item in sorted(bindings.items())
        )

    def rename_instrument(self, known: set[str], text: str) -> None:
        """Every channel written with one of the names in `known` (lower case) is written with
        `text`: the scopes' bindings and what the instruments know of each channel follow."""
        for role in self.roles_on_names(known):
            self._walks.check_still(role)
        moves = {
            info.name: self.moved_channel(info.name, known, text) for info in self.roles
        }
        self.scopes = {
            scope: {
                role: dataclasses.replace(
                    held,
                    channel=self.moved_channel(held.channel, known, text),
                    channels=tuple(
                        self.moved_channel(item, known, text) for item in held.channels
                    ),
                )
                for role, held in roles.items()
            }
            for scope, roles in self.scopes.items()
        }

        def carried(table: dict) -> dict:
            return {moves.get(key, key): value for key, value in table.items()}

        self._out = carried(self._out)
        self._lost = carried(self._lost)
        self._lost_why = carried(self._lost_why)
        self._readings = carried(self._readings)
        self._warned = carried(self._warned)
        self._accepted = {moves.get(key, key) for key in self._accepted}
        self._kept = {
            key: dataclasses.replace(h, role=moves.get(h.role, h.role))
            for key, h in self._kept.items()
        }
        self.roles = [
            dataclasses.replace(info, name=moves[info.name]) for info in self.roles
        ]

    def roles_on_names(self, known: set[str]) -> list[str]:
        """The held channels on an instrument written with one of `known` (lower case)."""
        return [
            info.name
            for info in self.roles
            if info.name.partition(":")[0].casefold() in known
        ]

    @staticmethod
    def moved_channel(item: str | None, known: set[str], text: str) -> str | None:
        """A channel, written with the instrument's new name when it was on it."""
        if item is None:
            return None
        written, colon, channel = item.partition(":")
        if written.casefold() not in known:
            return item
        return text + colon + channel

    def keep_only(self, role: str) -> bool:
        """The role's kind ends only by "keep": it is always in that state, as Raw is."""
        try:
            ends = self.kind_for(role).at_end
        except Refused:
            return False
        return bool(ends) and "zero" not in ends

    def check_detach(self, names: Sequence[str]) -> None:
        """Nothing is taken from the channels of these instruments while one is not
        at zero: "busy" while it walks, "output-not-zero" while it is away from zero."""
        roles = [role for name in names for role in self.roles_on(name)]
        for role in roles:
            if self._walks.walking(role):
                raise Refused(Problem("busy", {"name": role}))
        for role in roles:
            if self.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self.away_value(role)},
                    )
                )

    def set_limit(self, role: str, limit: str, text: str | None) -> None:
        """Set one limit of a role from what a user typed; None or "" clears it.

        Refused "busy" while the role walks or a zero goes on; "output-not-zero" to
        clear a limit while the channel is away from zero; "below-output" for a
        maximum voltage under the voltage the channel is at.
        """
        with self._lock:
            self._life.check_open()
            info = self.role_info(role)
            self._loans.check_lent_role(role)
            units = dict(self.kind_for(info.name).limit_pairs)
            if limit not in units:
                raise Refused(Problem("not-found", {"name": limit}))
            value = None
            if text is not None and not isinstance(text, str):
                raise Refused(Problem("invalid", {"reason": "not-a-number"}))
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text, units[limit])
                except _Invalid as error:
                    raise Refused(error.problem) from None
            self._walks.check_still(role)
            out = self.out_of(role)
            if value is None and self.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self.away_value(role)},
                    )
                )
            if _below_output(self.kind_for(info.name), limit, value, out) or (
                out is None  # lost, level not known: no bound can be checked against it
                and self.is_lost(role)
                and limit == self.kind_for(info.name).bound
                and value is not None
            ):
                raise Refused(Problem("below-output", {"value": out}))
            target = self.target(role)
            if target is not None and target.usable:  # the channel carries its limits
                self._connections.set_limit(
                    target.instrument, target.channel, limit, value
                )
            if self._viewing.limits_state(info)[1] == "set":
                self.settle(role)
            target = self.target(role)
            agent = self._walks.agents.get(target.instrument) if target else None
        if agent is not None:
            agent.wake.set()
        self._notify.mark("roles", "ready")

    def fitting(self, kind: str) -> list[Candidate]:
        """The channels on this PC that can play a role of `kind`, with the label each is
        wired to, in the instruments' order."""
        with self._lock:
            shown = {
                name: item
                for name, item in self._connections.file.items()
                if not self._connections.hidden(item)
            }
            return fitting(shown, self._connections.plugins, kind)

    # what the instruments know of each channel's level, below
    def set_channel_limit(
        self, instrument: str, channel: str | None, limit: str, text: str | None
    ) -> None:
        """Set one limit of a channel (None: a whole instrument) as the user typed it; None or
        "" clears it. The channel carries its limits, whatever role it plays. While a role is
        on the channel `set_limit` decides (its refusals); otherwise the limit must be one a
        kind the channel plays declares: refused "not-found" if not, "invalid" for a bad
        number."""
        with self._lock:
            self._life.check_open()
            for role, target in self.bound().items():
                if target.instrument == instrument and target.channel == channel:
                    self.set_limit(role, limit, text)
                    return
            item = self._connections.instrument(instrument)
            spec = self._connections.declares(self._connections.lookup(item.driver)[0])
            played = spec.channel_kinds(channel) if spec and channel else None
            names = played or [k.name for k in spec.kinds] if spec else ()
            kinds = [spec.kind_named(k) for k in names]
            units = {n: u for kind in kinds if kind for n, u in kind.limit_pairs}
            if limit not in units:
                raise Refused(Problem("not-found", {"name": limit}))
            value = None
            if text is not None and not isinstance(text, str):
                raise Refused(Problem("invalid", {"reason": "not-a-number"}))
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text, units[limit])
                except _Invalid as error:
                    raise Refused(error.problem) from None
            self._connections.set_limit(instrument, channel, limit, value)
            self._notify.mark("instruments", "roles", "ready")

    @property
    def warning_seconds(self) -> float:
        """How long the 10-second rule asks to wait."""
        return self._warning_seconds

    def has_warnings(self) -> bool:
        """Some role is under a warning (a view must age it)."""
        return bool(self._warned)

    def out_of(self, role: str) -> float | None:
        """The last voltage the instruments set on the role, if it knows."""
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
        """The role's channel is not known to be at zero (it was `out`, if the instruments set it)."""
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

    def rename_kept(self, old: str, new: str) -> None:
        """What runs left on follows the instrument to its new name."""
        self._kept = {
            (new if key[0] == old else key[0], key[1]): (
                dataclasses.replace(kept, instrument=new) if key[0] == old else kept
            )
            for key, kept in self._kept.items()
        }

    def end_notices(self) -> None:
        """The instruments end: an acceptance and a warning end with it."""
        self._accepted.clear()
        self._warned.clear()

    def settle(self, role: str) -> None:
        """The role's limits are set: nothing to accept, no warning."""
        self._accepted.discard(role)
        self._warned.pop(role, None)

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
            if value == self.zero_of(role):
                self._lost.pop(role, None)
                self._lost_why.pop(role, None)
                self._zeroing.drop_not_safe(role)
        self._notify.mark("roles", "zero", "ready")

    def away(self, role: str) -> bool:
        """The role's channel is not known to be at zero: it was set away from zero, or a
        run left it not safe (`_lost`, whatever the last value known). Caller holds the lock."""
        if self.keep_only(role):  # a kind that only keeps is never away
            return False
        return role in self._lost or self.off(role, self._out.get(role))

    def away_value(self, role: str) -> float | None:
        """The value to name for a role `_away` says is not at zero; None when unknown."""
        for value in (self._out.get(role), self._lost.get(role)):
            if self.off(role, value):
                return value
        return None

    def off(self, role: str, value: float | None) -> bool:
        """A value the instruments set that is not the role's zero; a kind that only keeps has
        none to be away from."""
        return (
            value is not None
            and not self.keep_only(role)
            and value != self.zero_of(role)
        )

    def kept_for(self, role: str) -> _Kept | None:
        """What a run left the role's channel at, while it stays kept. Caller holds the lock."""
        with self._lock:
            target = self.target(role)
            if target is None:
                return None
            return self._kept.get((target.instrument, target.channel))

    def clear_kept(self, role: str) -> None:
        """The channel is not kept any more: the instruments own its value again."""
        with self._lock:
            for key in [k for k, h in self._kept.items() if h.role == role]:
                del self._kept[key]
        self._notify.mark("roles", "ready")

    def kept(self) -> list[KeptChannel]:
        """The channels a run left on that the instruments have not taken back, for the quit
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
            info = self.role_info(role)
            self._loans.check_lent_role(role)
            self._walks.check_still(role)
            limits, state = self._viewing.limits_state(info)
            for limit in limits:
                if limit.error:  # no way round a value the instruments refuse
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
            info = self.role_info(role)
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
            self.role_info(role)
            self._walks.check_still(role)
            self._warned.pop(role, None)
        self._notify.mark("roles")


def _held_of(roles: Mapping[str, str | Sequence[str] | None]) -> dict[str, _Held]:
    """What a scope's `roles` bind: a role with no channel (None) is left out."""
    held: dict[str, _Held] = {}
    for role, value in roles.items():
        if value is None:
            continue
        if isinstance(value, str):
            held[role] = _Held(value)
        else:
            held[role] = _Held(channels=tuple(value), is_list=True)
    return held
