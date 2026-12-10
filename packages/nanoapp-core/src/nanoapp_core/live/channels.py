"""The project's roles: binding a role to a channel, the channels of a list role, the limits."""

import dataclasses
from collections.abc import Mapping, Sequence

from nanoapp_sdk.tooling.manifest import KindSpec

from nanoapp_core import bench
from nanoapp_core.bench import ProjectRole
from nanoapp_core.errors import BenchRefused
from nanoapp_core.instruments import State
from nanoapp_core.live.limits import (
    _MAX_STEP_DELAY,
    _below_output,
    _Invalid,
    _parse_limit,
)
from nanoapp_core.live.records import _RoleInfo
from nanoapp_core.live.walk import _Agent


class _Binding:
    """Actions on roles: `bind`, the channels of a list role, `set_limit`, the 10-second rule."""

    def bind(self, role: str, channel: str | None) -> None:
        """Choose the channel a role plays, saved at once; None leaves the role unbound.

        Refused "busy" while the role walks, and "output-not-zero" while its channel is
        away from zero. A list role's channels are changed with `add_channel`,
        `remove_channel` and `move_channel`: refused "not-found" here.
        """
        with self._lock:
            self._life.check_open()
            info = self._role_info(role)
            self._check_lent_role(role)
            if info.index is not None:
                raise BenchRefused("not-found", role)
            self._check_not_placeholder(info)
            text = name = None
            if channel is not None:
                name, rest = self._resolve_channel(
                    self._kind_for(info.name), info.kind, channel, role
                )
                text = name if rest is None else f"{name}:{rest}"
            current = self._project.get(role, ProjectRole())
            if current.channel == text:
                return
            self._check_still(role)
            if self._away(role):
                raise BenchRefused("output-not-zero", (role, self._away_value(role)))
            previous = self._target(role)
            before = dict(self._project)
            self._project[role] = dataclasses.replace(current, channel=text)
            self._save_project(before)
            self._forget([role])
            touched = {previous.instrument} if previous is not None else set()
            touched.add(name)
            agents = [self._agents[n] for n in touched if n in self._agents]
            wanted = self._agents.get(name) if text is not None else None
        for agent in agents:
            agent.wake.set()
        if wanted is not None and self._state_of(name) is not State.CONNECTED:
            self._want_connected(wanted)
        self._notify.mark("roles", "ready", "readings")

    def _check_not_placeholder(self, info: _RoleInfo) -> None:
        """Refuse "not-found" the one entry of a list role that has no channel yet."""
        if info.index is None and info.name in self._shapes:
            raise BenchRefused("not-found", info.name)

    def _resolve_channel(
        self, kind: KindSpec, kind_name: str, channel: object, besides: str | None
    ) -> tuple[str, str | None]:
        """The instrument and the channel (None for a whole instrument) `channel` names,
        for a role of this kind; refused "unknown-channel", "wrong-kind", "in-run", or
        "taken" (by a role other than `besides`). Caller holds the lock."""
        if not isinstance(channel, str):
            raise BenchRefused("unknown-channel", channel)
        written, colon, rest = channel.strip().partition(":")
        name = self._registry.names().get(written.casefold())
        item = self._registry.file.get(name) if name else None
        if item is None or self._registry.hidden(item):
            raise BenchRefused("unknown-channel", channel)
        entry, _, _ = self._registry.lookup(item.driver)
        if entry is None:
            raise BenchRefused("unknown-channel", channel)
        if kind.whole_instrument:
            if colon:
                raise BenchRefused("unknown-channel", channel)
            rest = None
        else:
            offer = self._registry.declares(entry)
            if offer is None or not colon or offer.channel_kinds(rest) is None:
                raise BenchRefused("unknown-channel", channel)
        offer = self._registry.declares(entry)
        if offer is None or (
            offer.plays(None if kind.whole_instrument else rest, kind_name, ())
            is not None
        ):
            raise BenchRefused("wrong-kind", name)
        self._check_lent(name)
        for other, target in self._bound().items():
            if (
                other != besides
                and target.instrument == name
                and target.channel == rest
            ):
                raise BenchRefused("taken", other)
        return name, rest

    def _store_limits(self, info: _RoleInfo, limits: dict[str, float]) -> None:
        """Put `limits` on the role's entry, or on its channel in a list. Caller saves."""
        if info.index is None:
            current = self._project.get(info.name, ProjectRole())
            self._project[info.name] = dataclasses.replace(current, limits=limits)
            return
        held = self._project[info.role]
        items = list(held.channels)
        items[info.index] = dataclasses.replace(items[info.index], limits=limits)
        self._project[info.role] = dataclasses.replace(held, channels=tuple(items))

    def _list_role(self, role: str) -> tuple[str, str]:
        """The list role's name and kind; refused "not-found" for any other. Lock held."""
        found = self._declared.get(role) if isinstance(role, str) else None
        held = self._project.get(role) if found is not None else None
        if found is None or (
            role not in self._shapes and not (held is not None and held.channels)
        ):
            raise BenchRefused("not-found", role)
        return role, found[0]

    def _list_names(self, role: str) -> list[str]:
        held = self._project.get(role)
        return [f"{role}[{i}]" for i in range(len(held.channels) if held else 0)]

    def _check_list_free(self, role: str) -> None:
        """A list's channels shift places: refused "in-run" while any is on loan, "busy"
        while zeroing or while one walks."""
        loan = self._loan
        if loan is not None and any(r.startswith(f"{role}[") for r in loan.roles):
            raise BenchRefused("in-run", role)
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")
        for name in self._list_names(role):
            if self._walking(name):
                raise BenchRefused("busy", name)

    def add_channel(self, role: str, channel: str) -> None:
        """Append `channel` ("instrument:channel") to a list role, saved at once.

        Refused "not-found" for a role that is no list, "unknown-channel" and
        "wrong-kind" as `bind`, "taken" when another role has the channel, "in-run" on
        loan, "busy" while the list walks or zeroing goes on."""
        with self._lock:
            self._life.check_open()
            role, kind_name = self._list_role(role)
            self._check_list_free(role)
            name, rest = self._resolve_channel(
                self._kinds.get(kind_name) or self._kind_declared(kind_name),
                kind_name,
                channel,
                None,
            )
            text = name if rest is None else f"{name}:{rest}"
            held = self._project.get(role, ProjectRole(is_list=True))
            items = (*held.channels, bench.ProjectChannel(text))
            woken = self._set_list(
                role, items, {i: i for i in range(len(held.channels))}
            )
            wanted = self._agents.get(name)
        for agent in woken:
            agent.wake.set()
        if wanted is not None and self._state_of(name) is not State.CONNECTED:
            self._want_connected(wanted)

    def remove_channel(self, role: str, index: int) -> None:
        """Remove channel number `index` of a list role, saved at once; the later ones
        move up and keep their limits, outputs and holds.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "output-not-zero" while that channel is away from zero, "kept" while a run left
        it kept, "in-run" and "busy" as `add_channel`."""
        with self._lock:
            self._life.check_open()
            role, _ = self._list_role(role)
            names = self._list_names(role)
            if type(index) is not int or not 0 <= index < len(names):
                raise BenchRefused("not-found", f"{role}[{index}]")
            self._check_list_free(role)
            self._check_list_settled(role, names)
            gone = names[index]
            found = self._kept_for(gone)
            if found is not None and found.blocking:
                target = self._target(gone)
                raise BenchRefused("kept", (gone, target.text, found.value, found.unit))
            if self._away(gone):
                raise BenchRefused("output-not-zero", (gone, self._away_value(gone)))
            held = self._project[role]
            items = held.channels[:index] + held.channels[index + 1 :]
            moves = {i: i - (i > index) for i in range(len(names)) if i != index}
            woken = self._set_list(role, items, moves)
        for agent in woken:
            agent.wake.set()

    def move_channel(self, role: str, source: int, target: int) -> None:
        """Move channel number `source` of a list role to place `target`, saved at once;
        its limits, output and hold go with it.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "in-run" and "busy" as `add_channel`."""
        with self._lock:
            self._life.check_open()
            role, _ = self._list_role(role)
            names = self._list_names(role)
            for number in (source, target):
                if type(number) is not int or not 0 <= number < len(names):
                    raise BenchRefused("not-found", f"{role}[{number}]")
            if source == target:
                return
            self._check_list_free(role)
            self._check_list_settled(role, names)
            order = list(range(len(names)))
            order.insert(target, order.pop(source))  # order[new] = old
            held = self._project[role]
            items = tuple(held.channels[old] for old in order)
            woken = self._set_list(
                role, items, {old: new for new, old in enumerate(order)}
            )
        for agent in woken:
            agent.wake.set()

    def _check_list_settled(self, role: str, names: Sequence[str]) -> None:
        """A channel the zero could not take to zero keeps its place: refused
        "output-not-zero" while any channel of the list is one."""
        for entry in self._zero_not_safe:
            if entry.role in names:
                raise BenchRefused("output-not-zero", (entry.role, entry.value))

    def _set_list(
        self,
        role: str,
        items: Sequence[bench.ProjectChannel],
        moves: Mapping[int, int],
    ) -> list[_Agent]:
        """Save the list's new channels and carry what the bench knows of each channel
        (`moves`: old place -> new place) to its new name. Caller holds the lock.

        Returns the agents of every instrument the list had or has, for the caller to
        wake once it lets go of the lock: they rebind to the new names."""
        before = dict(self._project)
        held = self._project.get(role, ProjectRole(is_list=True))
        self._project[role] = dataclasses.replace(
            held, channel=None, channels=tuple(items), is_list=True
        )
        self._save_project(before)
        old = {f"{role}[{i}]": f"{role}[{new}]" for i, new in moves.items()}

        def carried(table: dict) -> dict:
            kept = {k: v for k, v in table.items() if not k.startswith(f"{role}[")}
            kept.update({old[k]: v for k, v in table.items() if k in old})
            return kept

        self._out = carried(self._out)
        self._lost = carried(self._lost)
        self._lost_why = carried(self._lost_why)
        self._readings = carried(self._readings)
        self._warned = carried(self._warned)
        self._accepted = {
            old.get(r, r)
            for r in self._accepted
            if r in old or not r.startswith(f"{role}[")
        }
        self._kept = {
            key: (dataclasses.replace(h, role=old[h.role]) if h.role in old else h)
            for key, h in self._kept.items()
            if h.role in old or not h.role.startswith(f"{role}[")
        }
        for agent in self._agents.values():
            with agent.plock:
                for table in (agent.walk_errors, agent.zero_failed):
                    for key in [k for k in table if k.startswith(f"{role}[")]:
                        del table[key]
        self._expand_roles()
        self._notify.mark("roles", "ready", "readings")
        names = {c.channel.partition(":")[0] for c in (*held.channels, *items)}
        return [a for n, a in self._agents.items() if n in names]

    def set_limit(self, role: str, limit: str, text: str | None) -> None:
        """Set one limit of a role from what a user typed; None or "" clears it.

        Refused "busy" while the role walks or a zero goes on; "output-not-zero" to
        clear a limit while the channel is away from zero; "below-output" for a
        maximum voltage under the voltage the channel is at.
        """
        with self._lock:
            self._life.check_open()
            info = self._role_info(role)
            self._check_lent_role(role)
            self._check_not_placeholder(info)
            names = [name for name, _ in self._kind_for(info.name).limit_pairs]
            if limit not in names:
                raise BenchRefused("not-found", limit)
            value = None
            if text is not None and not isinstance(text, str):
                raise BenchRefused("invalid", "not-a-number")
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text)
                except _Invalid as error:
                    raise BenchRefused(
                        "invalid",
                        error.args[0] if len(error.args) == 1 else error.args,
                    ) from None
            self._check_still(role)
            out = self._out.get(role)
            if value is None and self._away(role):
                raise BenchRefused("output-not-zero", (role, self._away_value(role)))
            if _below_output(self._kind_for(info.name), limit, value, out) or (
                out is None  # lost, level not known: no bound can be checked against it
                and role in self._lost
                and limit == self._kind_for(info.name).bound
                and value is not None
            ):
                raise BenchRefused("below-output", out)
            limits = dict((self._entry(role) or ProjectRole()).limits)
            if value is None:
                limits.pop(limit, None)
            else:
                limits[limit] = value
            before = dict(self._project)
            self._store_limits(info, limits)
            self._save_project(before)
            if self._limits_state(info)[1] == "set":
                self._accepted.discard(role)
                self._warned.pop(role, None)
            target = self._target(role)
            agent = self._agents.get(target.instrument) if target else None
        if agent is not None:
            agent.wake.set()
        self._notify.mark("roles", "ready")

    def warn(self, role: str) -> None:
        """Start the countdown before working without limits is accepted."""
        with self._lock:
            self._life.check_open()
            info = self._role_info(role)
            self._check_lent_role(role)
            self._check_still(role)
            limits, state = self._limits_state(info)
            for limit in limits:
                if limit.error:  # no way round a value the bench refuses
                    raise BenchRefused("invalid", (limit.error, _MAX_STEP_DELAY))
            if state in ("set", "not-needed"):
                raise BenchRefused("limits-set", role)
            if role in self._accepted:
                return  # accepted already: nothing to count down
            self._warned[role] = self._clock()
        self._notify.mark("roles")

    def accept(self, role: str) -> None:
        """Accept working without limits, once `warning_seconds` have passed since `warn`."""
        with self._lock:
            self._life.check_open()
            info = self._role_info(role)
            self._check_lent_role(role)
            self._check_still(role)
            started = self._warned.get(role)
            if started is None:
                raise BenchRefused("not-warned", role)
            if self._limits_state(info)[1] in ("set", "not-needed"):
                self._warned.pop(role, None)
                raise BenchRefused("limits-set", role)
            left = self._warning_seconds - (self._clock() - started)
            if left > 0:
                raise BenchRefused("too-early", left)
            del self._warned[role]
            self._accepted.add(role)
        self._notify.mark("roles", "ready")

    def cancel_warning(self, role: str) -> None:
        """Drop the 10-second warning of a role that was asked to work without limits."""
        with self._lock:
            self._role_info(role)
            self._check_still(role)
            self._warned.pop(role, None)
        self._notify.mark("roles")
