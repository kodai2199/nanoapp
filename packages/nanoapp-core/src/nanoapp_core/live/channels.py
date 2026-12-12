"""The project's roles: binding a role to a channel, the channels of a list role, the limits."""

import dataclasses
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from nanoapp_sdk.tooling.manifest import KindSpec

from nanoapp_core import bench
from nanoapp_core.bench import BenchError, ProjectRole
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import State
from nanoapp_core.live.limits import (
    _below_output,
    _Invalid,
    _limit_error,
    _parse_limit,
)
from nanoapp_core.live.records import _RoleInfo, _Target
from nanoapp_core.live.walk import _Agent
from nanoapp_core.names import plain_text
from nanoapp_sdk.problem import Problem

if TYPE_CHECKING:
    from nanoapp_core.live.connections import Connections
    from nanoapp_core.live.levels import Levels
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.registry import Registry
    from nanoapp_core.live.view import Viewing
    from nanoapp_core.live.walk import Walks
    from nanoapp_core.live.zero import Zeroing


class Channels:
    """The roles the experiments ask for, the project's bindings of them to instrument channels (the bench file), and their limits. It owns that file's state; others read the roles and ask it to change them."""

    def __init__(self, lock: threading.RLock, bench_path, seed):
        self._lock = lock
        self.bench_path = Path(bench_path)
        self.seed = list(seed)
        self.project: dict[str, ProjectRole] = {}
        self.roles: list[_RoleInfo] = []
        self.declared: dict[
            str, tuple[str, tuple[str, ...]]
        ] = {}  # role -> kind, needed_by
        self.labels: dict[
            str, str | dict
        ] = {}  # role -> the label an experiment gives it
        self.shapes: dict[str, tuple[int, int | None]] = {}  # list role -> (min, max)
        self.kinds: dict[str, KindSpec] = {}

    def wire(
        self,
        *,
        connections: "Connections",
        levels: "Levels",
        life: "Lifecycle",
        loans: "Loans",
        notify: "Notifier",
        registry: "Registry",
        viewing: "Viewing",
        walks: "Walks",
        zeroing: "Zeroing",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._connections = connections
        self._levels = levels
        self._life = life
        self._loans = loans
        self._notify = notify
        self._registry = registry
        self._viewing = viewing
        self._walks = walks
        self._zeroing = zeroing

    def read_roles(self) -> None:
        """The roles every installed experiment asks for, in order of first appearance."""
        found: dict[str, str] = {}
        needed: dict[str, list[str]] = {}
        conflicts: dict[str, list[str]] = {}
        shapes: dict[str, tuple[int, int | None]] = {}  # list roles: (min, max)
        labels: dict[str, str | dict] = {}
        single: set[str] = set()  # roles an experiment asks as one channel
        for plugin in self._registry.plugins:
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
                self.project[name] = ProjectRole(
                    channels=(bench.ProjectChannel(held.channel, held.limits),),
                    is_list=True,
                )
        self._expand_roles()
        for name, kinds in conflicts.items():
            self._registry.add_problem(
                Problem("role-kind-conflict", {"role": name, "kinds": list(kinds)})
            )
        for name, (low, high) in shapes.items():
            if high is not None and low > high:
                self._registry.add_problem(
                    Problem(
                        "list-shape-conflict",
                        {"role": name, "low": low, "high": high},
                    )
                )
            if name in single:
                self._registry.add_problem(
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
        for plugin in self._registry.plugins:
            for entry in plugin.entries:
                if entry.kind != "driver":
                    continue
                found = entry.spec.kind_named(name)
                if found is not None:
                    return found
        return KindSpec(name)

    def bound_methods(self, info: _RoleInfo, target: _Target) -> tuple[str, ...] | None:
        """The methods the bound instrument's driver declares for the role's kind."""
        item = self._registry.file.get(target.instrument) if target.instrument else None
        offer = (
            self._registry.declares(self._registry.lookup(item.driver)[0])
            if item
            else None
        )
        found = offer.kind_named(info.kind) if offer else None
        return found.methods if found is not None else None

    def entry(self, role: str) -> ProjectRole | None:
        """What the project file says of a role, or of one channel of a list role
        (named ``"role[i]"``)."""
        found = self.project.get(role)
        if found is not None or not role.endswith("]"):
            return found
        name, _, number = role[:-1].rpartition("[")
        entry = self.project.get(name)
        if entry is None or not number.isdigit() or int(number) >= len(entry.channels):
            return None
        item = entry.channels[int(number)]
        return ProjectRole(item.channel, item.limits)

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
            if target is not None and target.instrument in self._registry.file:
                item = self._registry.file[target.instrument]
                found = self._registry.declares(self._registry.lookup(item.driver)[0])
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
        name = self._registry.names().get(written.casefold())
        if name is None:
            return _Target(None, channel if colon else None, written)
        return _Target(
            name,
            channel if colon else None,
            written,
            hidden=self._registry.hidden(self._registry.file[name]),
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
            return [name for name in self._registry.file if name in used]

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

    def load(self) -> None:
        """Seed the project's file and read it; a damaged one is kept as `.damaged`."""
        try:
            bench.seed_project(self.bench_path, self.seed)
        except OSError:
            pass
        try:
            project = bench.load_project(self.bench_path)
            self.project = dict(project.roles)
        except BenchError:
            self.project = {}
            self._registry.set_aside("damaged-bench", self.bench_path)

    def rename_instrument(self, known: set[str], text: str) -> None:
        """Every channel written with one of the names `known` (lower case) is written with
        `text`; saved at once. Refused "not-saved" (and nothing changes) when it cannot be."""
        before = dict(self.project)
        moved = {}
        for role, entry in self.project.items():
            written, colon, channel = (entry.channel or "").partition(":")
            if entry.channel is not None and written.casefold() in known:
                entry = dataclasses.replace(entry, channel=text + colon + channel)
            if entry.channels:
                entry = dataclasses.replace(
                    entry,
                    channels=tuple(
                        self.moved_channel(item, known, text) for item in entry.channels
                    ),
                )
            moved[role] = entry
        self.project = moved
        self.save_project(before)

    def save_project(self, before: dict[str, ProjectRole]) -> None:
        try:
            bench.save_project(self.bench_path, bench.ProjectBench(self.project))
        except (BenchError, OSError) as error:
            self.project = before
            raise Refused(Problem("not-saved", {"detail": str(error)})) from None

    @staticmethod
    def moved_channel(item, known: set[str], text: str):
        """A list channel, written with the instrument's new name when it was on it."""
        written, colon, channel = item.channel.partition(":")
        if written.casefold() not in known:
            return item
        return dataclasses.replace(item, channel=text + colon + channel)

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
            if self._levels.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self._levels.away_value(role)},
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
            current = self.project.get(role, ProjectRole())
            if current.channel == text:
                return
            self._walks.check_still(role)
            if self._levels.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self._levels.away_value(role)},
                    )
                )
            previous = self.target(role)
            before = dict(self.project)
            self.project[role] = dataclasses.replace(current, channel=text)
            self.save_project(before)
            self._levels.forget([role])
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
        name = self._registry.names().get(written.casefold())
        item = self._registry.file.get(name) if name else None
        if item is None or self._registry.hidden(item):
            raise Refused(Problem("no-such-channel", {"channel": channel}))
        entry, _, _ = self._registry.lookup(item.driver)
        if entry is None:
            raise Refused(Problem("no-such-channel", {"channel": channel}))
        if kind.whole_instrument:
            if colon:
                raise Refused(Problem("no-such-channel", {"channel": channel}))
            rest = None
        else:
            offer = self._registry.declares(entry)
            if offer is None or not colon or offer.channel_kinds(rest) is None:
                raise Refused(Problem("no-such-channel", {"channel": channel}))
        offer = self._registry.declares(entry)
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

    def _store_limits(self, info: _RoleInfo, limits: dict[str, float]) -> None:
        """Put `limits` on the role's entry, or on its channel in a list. Caller saves."""
        if info.index is None:
            current = self.project.get(info.name, ProjectRole())
            self.project[info.name] = dataclasses.replace(current, limits=limits)
            return
        held = self.project[info.role]
        items = list(held.channels)
        items[info.index] = dataclasses.replace(items[info.index], limits=limits)
        self.project[info.role] = dataclasses.replace(held, channels=tuple(items))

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
            held = self.project.get(role, ProjectRole(is_list=True))
            items = (*held.channels, bench.ProjectChannel(text))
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
            found = self._levels.kept_for(gone)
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
            if self._levels.away(gone):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": gone, "value": self._levels.away_value(gone)},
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
        items: Sequence[bench.ProjectChannel],
        moves: Mapping[int, int],
    ) -> list[_Agent]:
        """Save the list's new channels and carry what the bench knows of each channel
        (`moves`: old place -> new place) to its new name. Caller holds the lock.

        Returns the agents of every instrument the list had or has, for the caller to
        wake once it lets go of the lock: they rebind to the new names."""
        before = dict(self.project)
        held = self.project.get(role, ProjectRole(is_list=True))
        self.project[role] = dataclasses.replace(
            held, channel=None, channels=tuple(items), is_list=True
        )
        self.save_project(before)
        old = {f"{role}[{i}]": f"{role}[{new}]" for i, new in moves.items()}

        self._levels.renumber(role, old)
        self._walks.forget_errors(role)
        self._expand_roles()
        self._notify.mark("roles", "ready", "readings")
        names = {c.channel.partition(":")[0] for c in (*held.channels, *items)}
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
                raise Refused(Problem("invalid", {"detail": "not-a-number"}))
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text)
                except _Invalid as error:
                    raise Refused(
                        Problem(
                            "invalid",
                            {
                                "detail": error.args[0]
                                if len(error.args) == 1
                                else error.args
                            },
                        )
                    ) from None
            self._walks.check_still(role)
            out = self._levels.out_of(role)
            if value is None and self._levels.away(role):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self._levels.away_value(role)},
                    )
                )
            if _below_output(self.kind_for(info.name), limit, value, out) or (
                out is None  # lost, level not known: no bound can be checked against it
                and self._levels.is_lost(role)
                and limit == self.kind_for(info.name).bound
                and value is not None
            ):
                raise Refused(Problem("below-output", {"value": out}))
            limits = dict((self.entry(role) or ProjectRole()).limits)
            if value is None:
                limits.pop(limit, None)
            else:
                limits[limit] = value
            before = dict(self.project)
            self._store_limits(info, limits)
            self.save_project(before)
            if self._viewing.limits_state(info)[1] == "set":
                self._levels.settle(role)
            target = self.target(role)
            agent = self._walks.agents.get(target.instrument) if target else None
        if agent is not None:
            agent.wake.set()
        self._notify.mark("roles", "ready")
