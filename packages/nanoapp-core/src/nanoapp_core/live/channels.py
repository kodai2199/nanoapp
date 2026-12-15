"""The roles experiments ask for: binding a role to a channel, a list role's channels, limits."""

import dataclasses
import threading
from collections.abc import Mapping, Sequence

from nanoapp_sdk.spec import KindSpec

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
from nanoapp_core.live.walk import _Agent
from nanoapp_core.names import plain_text
from nanoapp_core.wiring import Candidate, fitting
from nanoapp_sdk.problem import Problem


class Channels(Part):
    """The roles the experiments ask for, the project's bindings of them to instrument channels (the bench file), and their limits; and what the bench knows of each channel's level: the last voltage it set, the channels not known to be at zero, what a run left on, the readings and the 10-second rule's warnings. It owns that state; others read it and ask it to change."""

    def __init__(self, lock: threading.RLock, warning_seconds):
        self._lock = lock
        self.project: dict[str, _Held] = {}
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
        self._out: dict[str, float] = {}  # role -> the last voltage the bench set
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
        # a role's single channel in the file is the list's first, unless one experiment asks it alone
        for name in shapes.keys() - single:
            held = self.project.get(name)
            if held is not None and held.channel is not None and not held.channels:
                self.project[name] = _Held(channels=(held.channel,), is_list=True)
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
        """The shown roles, from the declared ones and the project's: a list role with
        channels is one entry per channel, `role[i]`."""
        self.roles = []
        for name, (kind, needed) in self.declared.items():
            held = self.project.get(name)
            if held is not None and held.channels:  # a list role: one entry per channel
                self.roles.extend(
                    _RoleInfo(f"{name}[{i}]", kind, needed, name, i)
                    for i in range(len(held.channels))
                )
            else:
                self.roles.append(_RoleInfo(name, kind, needed))
        self.kinds = {info.kind: self._kind_declared(info.kind) for info in self.roles}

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

    def entry(self, role: str) -> _Entry | None:
        """The channel bound to ``role`` (or to one channel of a list role, named
        ``"role[i]"``) and the limits that channel carries; None when the role is unknown."""
        found = self.project.get(role)
        if found is None and role.endswith("]"):
            name, _, number = role[:-1].rpartition("[")
            held = self.project.get(name)
            if (
                held is None
                or not number.isdigit()
                or int(number) >= len(held.channels)
            ):
                return None
            text = held.channels[int(number)]
        elif found is None:
            return None
        else:
            text = found.channel
        return _Entry(text, self.limits_of(text))

    def limits_of(self, text: str | None) -> dict[str, float]:
        """The limits of the channel ``text`` (``"instrument:channel"``) on this PC."""
        if text is None:
            return {}
        written, colon, channel = text.partition(":")
        name = self._connections.names().get(written.casefold())
        item = self._connections.file.get(name) if name else None
        return item.limits_for(channel if colon else None) if item else {}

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
        """The bench run's bindings for one instrument, from the parts as they are now."""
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
                    continue  # a limit the bench refuses: never sent to a driver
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
        """Every channel written with one of the names in ``known`` (lower case) is written with
        ``text``."""
        self.project = {
            role: dataclasses.replace(
                held,
                channel=self.moved_channel(held.channel, known, text),
                channels=tuple(
                    self.moved_channel(item, known, text) for item in held.channels
                ),
            )
            for role, held in self.project.items()
        }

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

    def bind(self, role: str, channel: str | None) -> None:
        """Choose the channel a role plays, saved at once; None leaves the role unbound.

        Refused "busy" while the role walks, and "output-not-zero" while its channel is
        away from zero. A list role's channels are changed with `add_channel`,
        `remove_channel` and `move_channel`: refused "not-found" here.
        """
        with self._lock:
            self._life.check_open()
            info = self.role_info(role)
            self._loans.check_lent_role(role)
            if info.index is not None:
                raise Refused(Problem("not-found", {"name": role}))
            self._check_not_placeholder(info)
            text = name = None
            if channel is not None:
                name, rest = self._resolve_channel(
                    self.kind_for(info.name), info.kind, channel, role
                )
                text = name if rest is None else f"{name}:{rest}"
            current = self.project.get(role, _Held())
            if current.channel == text:
                return
            self._walks.check_still(role)
            if self.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self.away_value(role)},
                    )
                )
            previous = self.target(role)
            self.project[role] = dataclasses.replace(current, channel=text)
            self.forget([role])
            touched = {previous.instrument} if previous is not None else set()
            touched.add(name)
            agents = [self._walks.agents[n] for n in touched if n in self._walks.agents]
            wanted = self._walks.agents.get(name) if text is not None else None
        for agent in agents:
            agent.wake.set()
        if (
            wanted is not None
            and self._connections.state_of(name) is not State.CONNECTED
        ):
            self._connections.want_connected(wanted)
        self._notify.mark("roles", "ready", "readings")

    def _check_not_placeholder(self, info: _RoleInfo) -> None:
        """Refuse "not-found" the one entry of a list role that has no channel yet."""
        if info.index is None and info.name in self.shapes:
            raise Refused(Problem("not-found", {"name": info.name}))

    def _resolve_channel(
        self, kind: KindSpec, kind_name: str, channel: object, besides: str | None
    ) -> tuple[str, str | None]:
        """The instrument and the channel (None for a whole instrument) `channel` names,
        for a role of this kind; refused "unknown-channel", "wrong-kind", "in-run", or
        "taken" (by a role other than `besides`). Caller holds the lock."""
        if not isinstance(channel, str):
            raise Refused(Problem("no-such-channel", {"channel": channel}))
        written, colon, rest = channel.strip().partition(":")
        name = self._connections.names().get(written.casefold())
        item = self._connections.file.get(name) if name else None
        if item is None or self._connections.hidden(item):
            raise Refused(Problem("no-such-channel", {"channel": channel}))
        entry, _, _ = self._connections.lookup(item.driver)
        if entry is None:
            raise Refused(Problem("no-such-channel", {"channel": channel}))
        if kind.whole_instrument:
            if colon:
                raise Refused(Problem("no-such-channel", {"channel": channel}))
            rest = None
        else:
            offer = self._connections.declares(entry)
            if offer is None or not colon or offer.channel_kinds(rest) is None:
                raise Refused(Problem("no-such-channel", {"channel": channel}))
        offer = self._connections.declares(entry)
        if offer is None or (
            offer.plays(None if kind.whole_instrument else rest, kind_name, ())
            is not None
        ):
            raise Refused(Problem("not-this-kind", {"instrument": name}))
        self._loans.check_lent(name)
        for other, target in self.bound().items():
            if (
                other != besides
                and target.instrument == name
                and target.channel == rest
            ):
                raise Refused(Problem("taken", {"role": other}))
        return name, rest

    def _list_role(self, role: str) -> tuple[str, str]:
        """The list role's name and kind; refused "not-found" for any other. Lock held."""
        found = self.declared.get(role) if isinstance(role, str) else None
        held = self.project.get(role) if found is not None else None
        if found is None or (
            role not in self.shapes and not (held is not None and held.channels)
        ):
            raise Refused(Problem("not-found", {"name": role}))
        return role, found[0]

    def list_names(self, role: str) -> list[str]:
        held = self.project.get(role)
        return [f"{role}[{i}]" for i in range(len(held.channels) if held else 0)]

    def _check_list_free(self, role: str) -> None:
        """A list's channels shift places: refused "in-run" while any is on loan, "busy"
        while zeroing or while one walks."""
        loan = self._loans.loan
        if loan is not None and any(r.startswith(f"{role}[") for r in loan.roles):
            raise Refused(Problem("in-run", {"name": role}))
        if self._zeroing.running:
            raise Refused(Problem("zeroing"))
        for name in self.list_names(role):
            if self._walks.walking(name):
                raise Refused(Problem("busy", {"name": name}))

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
                self.kinds.get(kind_name) or self._kind_declared(kind_name),
                kind_name,
                channel,
                None,
            )
            text = name if rest is None else f"{name}:{rest}"
            held = self.project.get(role, _Held(is_list=True))
            items = (*held.channels, text)
            woken = self._set_list(
                role, items, {i: i for i in range(len(held.channels))}
            )
            wanted = self._walks.agents.get(name)
        for agent in woken:
            agent.wake.set()
        if (
            wanted is not None
            and self._connections.state_of(name) is not State.CONNECTED
        ):
            self._connections.want_connected(wanted)

    def remove_channel(self, role: str, index: int) -> None:
        """Remove channel number `index` of a list role, saved at once; the later ones
        move up and keep their limits, outputs and kept channels.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "output-not-zero" while that channel is away from zero, "kept" while a run left
        it kept, "in-run" and "busy" as `add_channel`."""
        with self._lock:
            self._life.check_open()
            role, _ = self._list_role(role)
            names = self.list_names(role)
            if type(index) is not int or not 0 <= index < len(names):
                raise Refused(Problem("not-found", {"name": f"{role}[{index}]"}))
            self._check_list_free(role)
            self._check_list_settled(role, names)
            gone = names[index]
            found = self.kept_for(gone)
            if found is not None and found.blocking:
                target = self.target(gone)
                raise Refused(
                    Problem(
                        "kept",
                        {
                            "role": gone,
                            "channel": target.text,
                            "value": found.value,
                            "unit": found.unit,
                        },
                    )
                )
            if self.away(gone):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": gone, "value": self.away_value(gone)},
                    )
                )
            held = self.project[role]
            items = held.channels[:index] + held.channels[index + 1 :]
            moves = {i: i - (i > index) for i in range(len(names)) if i != index}
            woken = self._set_list(role, items, moves)
        for agent in woken:
            agent.wake.set()

    def move_channel(self, role: str, source: int, target: int) -> None:
        """Move channel number `source` of a list role to place `target`, saved at once;
        its limits, output and kept channel go with it.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "in-run" and "busy" as `add_channel`."""
        with self._lock:
            self._life.check_open()
            role, _ = self._list_role(role)
            names = self.list_names(role)
            for number in (source, target):
                if type(number) is not int or not 0 <= number < len(names):
                    raise Refused(Problem("not-found", {"name": f"{role}[{number}]"}))
            if source == target:
                return
            self._check_list_free(role)
            self._check_list_settled(role, names)
            order = list(range(len(names)))
            order.insert(target, order.pop(source))  # order[new] = old
            held = self.project[role]
            items = tuple(held.channels[old] for old in order)
            woken = self._set_list(
                role, items, {old: new for new, old in enumerate(order)}
            )
        for agent in woken:
            agent.wake.set()

    def _check_list_settled(self, role: str, names: Sequence[str]) -> None:
        """A channel the zero could not take to zero keeps its place: refused
        "output-not-zero" while any channel of the list is one."""
        for entry in self._zeroing.not_safe_entries():
            if entry.role in names:
                raise Refused(
                    Problem(
                        "output-not-zero", {"role": entry.role, "value": entry.value}
                    )
                )

    def _set_list(
        self,
        role: str,
        items: Sequence[str],
        moves: Mapping[int, int],
    ) -> list[_Agent]:
        """Save the list's new channels and carry what the bench knows of each channel
        (`moves`: old place -> new place) to its new name. Caller holds the lock.

        Returns the agents of every instrument the list had or has, for the caller to
        wake once it lets go of the lock: they rebind to the new names."""
        held = self.project.get(role, _Held(is_list=True))
        self.project[role] = dataclasses.replace(
            held, channel=None, channels=tuple(items), is_list=True
        )
        old = {f"{role}[{i}]": f"{role}[{new}]" for i, new in moves.items()}

        self.renumber(role, old)
        self._walks.forget_errors(role)
        self._expand_roles()
        self._notify.mark("roles", "ready", "readings")
        names = {c.partition(":")[0] for c in (*held.channels, *items)}
        return [a for n, a in self._walks.agents.items() if n in names]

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
            self._check_not_placeholder(info)
            names = [name for name, _ in self.kind_for(info.name).limit_pairs]
            if limit not in names:
                raise Refused(Problem("not-found", {"name": limit}))
            value = None
            if text is not None and not isinstance(text, str):
                raise Refused(Problem("invalid", {"reason": "not-a-number"}))
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text)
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

    # what the bench knows of each channel's level, below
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
            kinds = [spec.kind_named(k) for k in played or (spec.kinds if spec else ())]
            if limit not in {n for kind in kinds if kind for n in kind.limits}:
                raise Refused(Problem("not-found", {"name": limit}))
            value = None
            if text is not None and not isinstance(text, str):
                raise Refused(Problem("invalid", {"reason": "not-a-number"}))
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text)
                except _Invalid as error:
                    raise Refused(error.problem) from None
            self._connections.set_limit(instrument, channel, limit, value)
            self._notify.mark("instruments", "roles", "ready")

    def candidates(self, role: str) -> list[Candidate]:
        """The channels on this PC that fit the role's kind, with their Wired-to labels."""
        with self._lock:
            info = self.role_info(role)
            shown = {
                name: item
                for name, item in self._connections.file.items()
                if not self._connections.hidden(item)
            }
            return fitting(shown, self._connections.plugins, info.kind)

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

    def rename_kept(self, old: str, new: str) -> None:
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
        """A value the bench set that is not the role's zero; a kind that only keeps has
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
            info = self.role_info(role)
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
