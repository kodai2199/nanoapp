"""The channels the instruments hold for the experiments that are open and the run: what binds a role to one, their limits, and what the instruments know of each."""

import contextlib
import dataclasses
import threading
from collections.abc import Iterable, Iterator, Mapping, Sequence

from nanoapp_sdk.spec import KindSpec, RoleSpec

from nanoapp_core import instrument_files
from nanoapp_core.instrument_files import Instrument, known_limits
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import State
from nanoapp_core.live.parts import Part
from nanoapp_core.live.limits import (
    _below_output,
    _Invalid,
    _MAX_STEP_DELAY,
    _limit_error,
    _parse_limit,
)
from nanoapp_core.live.records import _Entry, _Held, _Kept, _RoleInfo, _Target
from nanoapp_core.live.views import KeptChannel
from nanoapp_core.wiring import Candidate, fitting
from nanoapp_sdk.problem import Problem


class Channels(Part):
    """The roles the experiments ask for, the channels each open experiment or run binds them to (per scope, never one map of role names), and their limits; and what the instruments know of each channel's level: the last voltage it set, the channels not known to be at zero, what a run left on, the readings and the 10-second rule's warnings. All of it is kept per channel, named by the channel text. It owns that state; others read it and ask it to change."""

    def __init__(self, lock: threading.RLock, warning_seconds):
        self._lock = lock
        # experiment id, or "<experiment id>#run" -> role -> what is bound for it
        self.scopes: dict[str, dict[str, _Held]] = {}
        self.roles: list[_RoleInfo] = []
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
        self._delays: dict[str, float] = {}  # role -> the step delay last given
        self._known_as: dict[
            str, str
        ] = {}  # channel -> the kind of what is known of it
        self._accepted: set[str] = set()
        self._warned: dict[str, float] = {}

    def _expanded(
        self,
        scopes: Mapping[str, Mapping[str, _Held]],
        trial_run: str | None = None,
    ) -> tuple[list[_RoleInfo], dict[str, KindSpec]]:
        """The channels held under `scopes`: one per channel some scope binds a role to, and
        any lent channel or one not at rest, which stays held until it is neither. Changes
        nothing. A channel is named by its text, `"instrument:channel"`.

        Its kind is the run's while it is lent (`trial_run`: the scope a check reads as if
        lent); else, while not at rest, the one it had; else the first scope's."""
        uses: dict[str, list[tuple[tuple[str, str, int | None], _Held]]] = {}
        for scope, held in scopes.items():
            for role, item in held.items():
                texts = item.channels if item.is_list else (item.channel,)
                for place, text in enumerate(texts):
                    use = (scope, role, place if item.is_list else None)
                    uses.setdefault(self.channel_key(text), []).append((use, item))
        before = {info.name: info for info in self.roles}
        loan = self._loans.loan
        lent = set(loan.roles) if loan is not None else set()
        found: dict[str, _RoleInfo] = {}
        for key, items in uses.items():
            run = loan.scope if key in lent else trial_run
            # the run's own use first: it names the channel
            items.sort(key=lambda x: x[0][0] != run)
            item = items[0][1]
            kind = item.kind
            if items[0][0][0] != run and key in before and self._unsettled(key):
                kind = self._known_as.get(key, before[key].kind)
            used = tuple(use for use, _ in items)
            found[key] = _RoleInfo(key, kind, used, item.label, kind != item.kind)
        held_on = [
            dataclasses.replace(
                info,
                uses=(),
                kind=info.kind if key in lent else self._known_as.get(key, info.kind),
            )
            for key, info in before.items()
            if key not in found and (key in lent or self._unsettled(key))
        ]
        roles = [*found.values(), *held_on]
        # A kind stays known after the last channel of it is let go: a zero still on its way
        # asks for it.
        kinds = self.kinds | {i.kind: self._kind_declared(i.kind) for i in roles}
        return roles, kinds

    def _changed(self, roles: list[_RoleInfo]) -> list[str]:
        """The channels of `roles` at rest whose kind is no longer the one known."""
        before = {info.name: info.kind for info in self.roles}
        return [
            i.name
            for i in roles
            if self._known_as.get(i.name, before.get(i.name, i.kind)) != i.kind
            and not (i.name in before and self._unsettled(i.name))
        ]

    def _commit(self, scopes: dict[str, dict[str, _Held]]) -> None:
        """Hold what `scopes` bind. All is worked out before any is kept, so an exception
        leaves what there was. What was known of a channel at rest ends with its kind."""
        roles, kinds = self._expanded(scopes)
        changed = self._changed(roles)
        # a level left on under the same setting is as true under the new kind
        had = {i.name: i.kind for i in self.roles} | self._known_as
        now = {i.name: i.kind for i in roles}
        carried = {
            at: kept
            for at, kept in self._kept.items()
            if kept.role in changed
            and kinds[had[kept.role]].setting == kinds[now[kept.role]].setting
        }
        out = {
            h.role: self._out[h.role] for h in carried.values() if h.role in self._out
        }
        self.scopes, self.roles, self.kinds = scopes, roles, kinds
        self.forget(changed)
        self._kept.update(carried)
        self._out.update(out)

    def refresh(self) -> None:
        """A loan was just declared: the lent channels take the run's kind."""
        self._commit(self.scopes)

    def release_settled(self) -> None:
        """Let go of the channels no scope binds that are now at rest, and give those that
        kept a kind until then the one they are bound as."""
        loan = self._loans.loan
        lent = loan.roles if loan is not None else ()
        if any(
            (not i.uses or i.held_over)
            and i.name not in lent
            and not self._unsettled(i.name)
            for i in self.roles
        ):
            self._commit(self.scopes)

    def _unsettled(self, key: str) -> bool:
        """The channel is not known to be at rest: the instruments keep it in view."""
        target = self.target(key)
        return (
            (target is not None and self._zeroing.holds(target.instrument))
            or key in self._lost
            or self.off(key, self._out.get(key))
            or self.floored(key)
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
        self,
        scope: str,
        roles: Mapping[str, str | Sequence[str] | None],
        decls: Sequence[RoleSpec],
    ) -> None:
        """Bind the roles of `scope` (an experiment's page, a run) to channels for as long as
        it is open; it replaces what the scope had. A role takes a channel text, a list role
        takes its channels in order, None leaves the role unbound. `decls` are the scope's
        own declarations: each binding keeps its kind and label (a role with none is refused
        "not-found"). Two scopes may give one role name different channels, and one channel
        different kinds: what the instruments know of a channel is its own."""
        with self._lock:
            self._life.check_open()
            held = _held_of(roles, decls)
            if held == self.scopes.get(scope, {}):
                return
            loan = self._loans.loan  # a run keeps what it was lent with to its end
            if loan is not None and loan.scope == scope and scope.endswith("#run"):
                raise Refused(Problem("lent"))
            self._replace(scope, held)
            bound = self.bound()
            for text in _channels_of(held):
                target = bound.get(self.channel_key(text))
                agent = target and self._walks.agents.get(target.instrument)
                if agent and (
                    self._connections.state_of(target.instrument) is not State.CONNECTED
                ):
                    self._connections.want_connected(agent)

    def _replace(self, scope: str, held: dict[str, _Held]) -> None:
        """`scope` binds `held` from here (nothing: it is let go). Caller holds the lock."""
        scopes = {**self.scopes, scope: held}
        if not held:
            del scopes[scope]
        self._commit(scopes)
        for target in self.bound().values():
            agent = self._walks.agents.get(target.instrument)
            if agent is not None:
                agent.wake.set()
        self._notify.mark("roles", "ready", "readings")

    @contextlib.contextmanager
    def trying(
        self,
        scope: str,
        roles: Mapping[str, str | Sequence[str] | None],
        decls: Sequence[RoleSpec],
    ) -> Iterator[None]:
        """Inside the block the instruments read as if `scope` had bound `roles` (a run's
        scope: as if lent too); nothing is woken or connected, and what it held before comes
        back at the end."""
        with self._lock:
            before = self.scopes, self.roles, self.kinds
            accepted = self._accepted
            held = _held_of(roles, decls)
            scopes = {**self.scopes, scope: held} if held else self.scopes
            try:
                roles, kinds = self._expanded(
                    scopes, scope if scope.endswith("#run") else None
                )
                # as a bind would: an acceptance given under another kind is gone
                self._accepted = accepted - set(self._changed(roles))
                self.scopes, self.roles, self.kinds = scopes, roles, kinds
                yield
            finally:
                self.scopes, self.roles, self.kinds = before
                self._accepted = accepted

    def unbind_scope(self, scope: str) -> None:
        """The roles of `scope` are no longer bound (its page closed)."""
        self.bind_scope(scope, {}, ())

    def release_scope(self, scope: str) -> None:
        """A run's scope is let go: at any time, also while closing, as often as asked.
        It connects nothing."""
        with self._lock:
            loan = self._loans.loan
            if scope in self.scopes and (loan is None or loan.scope != scope):
                self._replace(scope, {})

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
            info = _RoleInfo(key, kind)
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

    def zeroed_on(self, name: str) -> list[str]:
        """The roles of instrument `name` that Zero and a close act on."""
        with self._lock:
            return [r for r in self.roles_on(name) if self.kind_for(r).zeroable]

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
                    limits = known_limits(kind, self.entry(role).limits)
                # a delay no driver takes: the last good one, else the driver's default, else the
                # longest. A channel left out would be out of reach of Stop, Zero and the close
                if _limit_error("step_delay", limits.get("step_delay")):
                    usual = kind.default_limits.get("step_delay", _MAX_STEP_DELAY)
                    limits["step_delay"] = self._delays.get(role, usual)
                elif "step_delay" in limits:
                    self._delays[role] = limits["step_delay"]
                else:
                    self._delays.pop(role, None)
                found[role] = {
                    "name": role,
                    "channel": target.channel,
                    "kind": kind.name,
                    "limits": limits,
                }
            return found

    def stood_in(self, role: str) -> bool:
        """The delay the file holds for the role's channel is one no driver takes: `bindings`
        gives another in its place."""
        entry = self.entry(role)
        delay = None if entry is None else entry.limits.get("step_delay")
        return _limit_error("step_delay", delay) is not None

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
        self._known_as = carried(self._known_as)
        self._delays = carried(self._delays)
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

    def floored(self, role: str) -> bool:
        """A kind that only keeps but has a floor (the SINE OUT), left above it by hand, or at a
        level not known: Zero and a close bring it there, and its instrument does not leave
        before (disconnect, remove, address, plugin update). A run is not held back by it.
        Caller holds the lock."""
        if not (self.keep_only(role) and self.kind_for(role).zeroable):
            return False
        if role in self._lost:
            return True
        value = self._out.get(role)
        return (
            self.kept_for(role) is None
            and value is not None
            and value != self.zero_of(role)
        )

    def holds(self, name: str) -> bool:
        """Some channel of the instrument is lost, away from zero or left on. Caller holds
        the lock."""
        if any(instrument == name for instrument, _ in self._kept):
            return True
        lost = {
            role
            for role in self._lost
            if (target := self.target(role)) is not None and target.instrument == name
        }
        return any(
            self.away(role) or self.is_lost(role) or self.floored(role)
            for role in lost.union(self.roles_on(name))
        )

    def check_detach(self, names: Sequence[str]) -> None:
        """Nothing is taken from the channels of these instruments while one is not
        at zero: "busy" while it walks, "output-not-zero" while it is away from zero or above
        its floor."""
        roles = [role for name in names for role in self.roles_on(name)]
        for role in roles:
            if self._walks.walking(role):
                raise Refused(Problem("busy", {"name": role}))
        for role in roles:
            if self.away(role) or self.floored(role):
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
        with self._connections.saving(), self._lock:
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
            self._check_still_for(role, limit, value)
            if value is None and self.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self.away_value(role)},
                    )
                )
            self._refuse_below(role, limit, value)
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

    def _check_still_for(self, role: str, limit: str, value: float | None) -> None:
        """`check_still`, except for a delay typed while a walk goes at one stood in: the
        walk takes it from its next step, and it may be corrected until the walk ends."""
        typed = limit == "step_delay" and value is not None
        if not (typed and (self.stood_in(role) or self._walks.on_stand_in(role))):
            self._walks.check_still(role)

    def defined(self) -> dict[str, Instrument]:
        """This PC's instruments by name, as the file holds them now."""
        with self._lock:
            return dict(self._connections.file)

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
    def _refuse_below(
        self, role: str, limit: str, value: float | None, **named: str
    ) -> None:
        """Refused "below-output" for a maximum under what the role's channel is at."""
        kind = self.kind_for(self.role_info(role).name)
        out = self.out_of(role)
        if _below_output(kind, limit, value, out) or (
            out is None  # lost, level not known: no bound can be checked against it
            and self.is_lost(role)
            and limit == kind.bound
            and value is not None
            and not self.keep_only(role)  # no Zero: a new bound is its way out
        ):
            raise Refused(Problem("below-output", {"value": out, **named}))

    def set_channel_limit(
        self, instrument: str, channel: str | None, limit: str, text: str | None
    ) -> None:
        """Set one limit of a channel (None: a whole instrument) as the user typed it; None or
        "" clears it. The channel carries its limits, whatever role it plays. While a role is
        on the channel `set_limit` decides (its refusals); otherwise the limit must be one a
        kind the channel plays declares: refused "not-found" if not, "invalid" for a bad
        number."""
        with self._connections.saving(), self._lock:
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
            if channel is None:  # it holds for every channel with none of its own
                for role, target in self.bound().items():
                    own = item.channel_limits.get(target.channel, {})
                    if target.instrument == instrument and limit not in own:
                        self._loans.check_lent_role(role)
                        self._check_still_for(role, limit, value)
                        self._refuse_below(role, limit, value, channel=target.channel)
            self._connections.set_limit(instrument, channel, limit, value)
            if agent := self._walks.agents.get(instrument):
                agent.wake.set()  # a walk may go at this delay from its next step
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
    def _note_kind(self, key: str) -> None:
        if any(h.role == key for h in self._kept.values()):
            return  # while kept it stays the keeper's: that kind can zero it
        for info in self.roles:
            if info.name == key:
                self._known_as[key] = info.kind

    def lose(self, role: str, why: Problem | None = None) -> None:
        """The role's channel is not known to be at zero (it was `out`, if the instruments set it)."""
        if not self._drives(role):
            return
        self._note_kind(role)
        self._lost[role] = self._out.get(role)
        if why is not None:
            self._lost_why[role] = why

    def lose_unknown(self, role: str, reason: Problem) -> None:
        """A set or a `safe` failed, or a run left the level not known: it is not believed
        where it was."""
        if not self._drives(role):
            return
        if self.keep_only(role) and not self.kind_for(role).zeroable:
            # no zero would ever clear it (one with a floor is walked there)
            self.keep_unknown(role, self.kind_for(role).setting[1], "")
            return
        self._note_kind(role)
        self._lost[role] = None
        self._lost_why[role] = reason
        self._out.pop(role, None)

    def _drives(self, role: str) -> bool:
        """The role's kind has a setting: one that only measures has driven nothing."""
        try:
            return self.kind_for(role).setting is not None
        except Refused:
            return True

    def keep_unknown(self, role: str, unit: str, run: str) -> None:
        """A channel only kept, at a level not known: listed, and in nobody's way."""
        target = self.target(role)
        self.keep(
            _Kept(role, target.instrument, target.channel, None, unit, run, False)
        )
        self._out.pop(role, None)

    def reconnected(self, name: str) -> None:
        """Instrument `name` is back: all that was lost on it is `back`."""
        self.back(self.roles_on(name))

    def back(self, roles: Iterable[str]) -> None:
        """These channels answer again. No zero walks a kind that only keeps, so what was
        lost on one is from now on kept, at a level not known."""
        for role in roles:
            if (
                role in self._lost
                and self.keep_only(role)
                and not self.kind_for(role).zeroable
            ):
                del self._lost[role]
                self._lost_why.pop(role, None)
                self._zeroing.drop_not_safe(role)
                self.keep_unknown(role, self.kind_for(role).setting[1], "")

    def keep(self, kept: _Kept) -> None:
        """A run left the channel on: remember it."""
        self._note_kind(kept.role)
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
            self._note_kind(role)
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
        """The value to name for a role `away` or `floored` says is not at zero; None when
        unknown."""
        for value in (self._out.get(role), self._lost.get(role)):
            if value is not None and value != self.zero_of(role):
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
            self._known_as.pop(role, None)
            self._delays.pop(role, None)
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
            self._note_kind(role)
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


def _held_of(
    roles: Mapping[str, str | Sequence[str] | None], decls: Sequence[RoleSpec]
) -> dict[str, _Held]:
    """What a scope's `roles` bind: a role with no channel (None) is left out."""
    by_name = {decl.name: decl for decl in decls}
    held: dict[str, _Held] = {}
    for role, value in roles.items():
        decl = by_name.get(role)
        if decl is None:
            raise Refused(Problem("not-found", {"name": role}))
        if value is None:
            continue
        means = {"kind": decl.kind, "label": decl.label}
        if isinstance(value, str):
            held[role] = _Held(value, **means)
        else:
            held[role] = _Held(channels=tuple(value), is_list=True, **means)
    return held


def _channels_of(held: Mapping[str, _Held]) -> Iterator[str]:
    for item in held.values():
        yield from item.channels if item.is_list else (item.channel,)
