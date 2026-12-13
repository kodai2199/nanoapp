"""The picture the bench gives its owner: `view()` built from the parts, and the call to `on_change`."""

import threading
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from nanoapp_sdk.problem import Problem
from nanoapp_core.bench import Instrument
from nanoapp_core.instruments import State
from nanoapp_core.live.limits import (
    _limit_error,
)
from nanoapp_core.live.records import _RoleInfo
from nanoapp_core.live.views import (
    BenchView,
    Choice,
    InstrumentView,
    LimitView,
    ListView,
    ReadingView,
    RoleView,
    SearchView,
    SettingView,
    WalkView,
    ZeroView,
)

if TYPE_CHECKING:
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.connections import Connections
    from nanoapp_core.live.levels import Levels
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.registry import Registry
    from nanoapp_core.live.walk import Walks
    from nanoapp_core.live.zero import Zeroing


class Viewing:
    """The picture of the bench. It owns the cached picture and the version it was built at; everything else it reads from the other parts."""

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self.cache: BenchView | None = None
        self.cache_version = -1

    def wire(
        self,
        *,
        channels: "Channels",
        connections: "Connections",
        levels: "Levels",
        loans: "Loans",
        notify: "Notifier",
        registry: "Registry",
        walks: "Walks",
        zeroing: "Zeroing",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._channels = channels
        self._connections = connections
        self._levels = levels
        self._loans = loans
        self._notify = notify
        self._registry = registry
        self._walks = walks
        self._zeroing = zeroing

    def view(self) -> BenchView:
        """An immutable picture of the whole bench; cheap, from any thread."""
        with self._lock:
            if (
                self.cache is None
                or self.cache_version != self._notify.version
                or self._levels.has_warnings()
                or self._timed()
            ):
                self.cache = self._build()
                self.cache_version = self._notify.version
            return self.cache

    def _timed(self) -> bool:
        """A walk or a zero goes on: the view tells how long it still takes, so it ages."""
        return self._zeroing.running or any(
            a.walks for a in self._walks.agents.values()
        )

    def _build(self) -> BenchView:
        bound = self._channels.bound()
        used = {target.instrument for target in bound.values()}
        owners: dict[tuple[str, str | None], str] = {}
        for role, target in bound.items():
            owners[(target.instrument, target.channel)] = role
        shown = [
            item
            for item in self._registry.file.values()
            if not self._registry.hidden(item)
        ]
        instruments = tuple(self._instrument_view(i, i.name in used) for i in shown)
        roles = tuple(
            self._role_view(info, owners, shown) for info in self._channels.roles
        )
        waiting: list[Problem] = []
        if not shown:
            waiting.append(Problem("no-instrument"))
        if not bound:
            waiting.append(Problem("no-channel"))
        states = {}
        for item in shown:
            if item.name in used:
                states[item.name] = self._connections.state_of(item.name)
                if states[item.name] in (State.CONNECTING, State.PREPARING):
                    waiting.append(Problem("connecting", {"instrument": item.name}))
                elif states[item.name] is not State.CONNECTED:
                    waiting.append(Problem("not-connected", {"instrument": item.name}))
        for view in roles:
            if view.missing is not None:
                waiting.append(
                    Problem(
                        "missing", {"role": view.name, "instrument": view.missing[1]}
                    )
                )
            if view.channel is None or view.accepted:
                continue
            if view.limits_state == "none":
                waiting.append(Problem("no-limits", {"role": view.name}))
            elif view.limits_state == "incomplete":
                waiting.append(Problem("limits-incomplete", {"role": view.name}))
        lists = self._list_views()
        for item in lists:
            if item.count < item.min:
                waiting.append(Problem("short", {"role": item.role}))
        not_safe = self._zeroing.not_safe()
        for entry in not_safe:
            waiting.append(Problem("not-safe", {"role": entry.role}))
        if self._zeroing.running:
            waiting.append(Problem("zeroing"))
        if self._loans.loan is not None:
            waiting.append(Problem("in-run"))
        elif self._loans.paused:
            waiting.append(Problem("paused"))
        if not shown:
            following = "add-instrument"
        elif not bound:
            following = "choose-channels"
        elif any(
            state not in (State.CONNECTED, State.CONNECTING, State.PREPARING)
            for state in states.values()
        ):
            following = "connect"
        else:
            following = ""
        if self._zeroing.running:
            zero_state = "running"
        else:
            zero_state = "failed" if not_safe else "idle"
        return BenchView(
            instruments=instruments,
            roles=roles,
            ready=bool(bound) and not waiting,
            next=following,
            waiting=tuple(waiting),
            search=SearchView(
                self._connections.searching,
                tuple(self._connections.found),
                tuple(self._connections.searched),
            ),
            drivers=self._connections.drivers,
            zero=ZeroView(zero_state, tuple(not_safe), self._zeroing.zero_left()),
            problems=tuple(self._registry.problems) + tuple(self._live_problems()),
            paused=self._loans.paused and self._loans.loan is None,
            lent=self._loans.loan is not None,
            lists=lists,
        )

    def _kind_label(self, role: str, kind: str) -> str | dict | None:
        """The label the driver of the role's first channel gives its kind, else the first
        installed declaration's."""
        names = self._channels.list_names(role)
        return self._channels.kind_for(names[0] if names else role, kind).label

    def _whole_players(self, role: str, kind: str) -> tuple[str, ...]:
        """The instruments that play `kind` as a whole, when the kind is one a whole
        instrument takes; none for a kind that channels play."""
        names = self._channels.list_names(role)
        if not self._channels.kind_for(
            names[0] if names else role, kind
        ).whole_instrument:
            return ()
        found = []
        for item in self._registry.file.values():
            offer = self._registry.declares(self._registry.lookup(item.driver)[0])
            if (
                not self._registry.hidden(item)
                and offer is not None
                and offer.plays(None, kind, ()) is None
            ):
                found.append(item.name)
        return tuple(found)

    def _list_views(self) -> tuple[ListView, ...]:
        """The list roles: those the experiments declare as lists, and any with channels."""
        found = []
        for name, (kind, needed) in self._channels.declared.items():
            held = self._channels.project.get(name)
            count = len(held.channels) if held is not None else 0
            if name not in self._channels.shapes and not count:
                continue
            low, high = self._channels.shapes.get(name, (0, None))
            found.append(
                ListView(
                    name,
                    kind,
                    low,
                    high,
                    needed,
                    count,
                    self._kind_label(name, kind),
                    self._whole_players(name, kind),
                    self._channels.labels.get(name),
                )
            )
        return tuple(found)

    def _live_problems(self) -> list[Problem]:
        found = []
        for name, agent in self._walks.agents.items():
            if agent.broken is not None:
                found.append(
                    Problem(
                        "thread-failed", {"instrument": name, "detail": agent.broken}
                    )
                )
            if agent.run_error is not None:
                found.append(
                    Problem(
                        "instrument-refused-run",
                        {"instrument": name, "said": agent.run_error[1]},
                    )
                )
            for role, text in agent.walk_errors.items():
                found.append(Problem("set-failed", {"role": role, "detail": text}))
        return found

    def _instrument_view(self, item: Instrument, in_use: bool) -> InstrumentView:
        entry, plugin, problem = self._registry.lookup(item.driver)
        status = self._connections.status.get(item.name)
        needs: tuple[str, ...] = ()
        if plugin is not None:
            texts = []
            for need in plugin.requires:
                text = str(need["name"])
                if need.get("why"):
                    text += f": {need['why']}"
                if need.get("url"):
                    text += f" ({need['url']})"
                texts.append(text)
            needs = tuple(texts)
        state = self._connections.state_of(item.name)
        reason = status.reason if status else None
        agent = self._walks.agents.get(item.name)
        if agent is not None and agent.broken is not None:
            reason = agent.broken
        offer = self._registry.declares(entry)
        return InstrumentView(
            name=item.name,
            driver=item.driver,
            driver_name=entry.name if entry is not None else item.driver,
            address=item.address,
            simulated=entry.simulated if entry is not None else False,
            state=state.value,
            reason=reason,
            identity=status.identity if status else None,
            channels=tuple(c.name for c in offer.channels) if offer else (),
            in_use=in_use,
            problem=problem,
            needs=needs,
            kind_labels=(
                tuple((k.name, k.label) for k in offer.kinds) if offer else ()
            ),
            channel_kinds=(
                tuple((c.name, c.kinds) for c in offer.channels) if offer else ()
            ),
        )

    def _choices(
        self,
        info: _RoleInfo,
        owners: Mapping[tuple[str, str | None], str],
        shown: Sequence[Instrument],
    ) -> tuple[Choice, ...]:
        kind = self._channels.kind_for(info.name)
        found = []
        for item in shown:
            entry, _, _ = self._registry.lookup(item.driver)
            offer = self._registry.declares(entry)
            if offer is None or offer.plays(None, info.kind, ()) is not None:
                continue
            channels = (
                [None]
                if kind.whole_instrument
                else [c.name for c in offer.channels if info.kind in c.kinds]
            )
            for channel in channels:
                owner = owners.get((item.name, channel))
                value = item.name if channel is None else f"{item.name}:{channel}"
                found.append(
                    Choice(
                        value,
                        item.name,
                        channel,
                        owner if owner != info.name else None,
                    )
                )
        return tuple(found)

    def limits_state(self, info: _RoleInfo) -> tuple[tuple[LimitView, ...], str]:
        kind = self._channels.kind_for(info.name)
        saved = self._channels.entry(info.name)
        values = saved.limits if saved is not None else {}
        limits = tuple(
            LimitView(
                name, unit, values.get(name), _limit_error(name, values.get(name))
            )
            for name, unit in kind.limit_pairs
        )
        if not limits:
            return limits, "not-needed"
        have = [limit.value is not None for limit in limits]
        if any(limit.error for limit in limits):
            return limits, "incomplete"  # until corrected
        if all(have):
            return limits, "set"
        return limits, "incomplete" if any(have) else "none"

    def _role_view(
        self,
        info: _RoleInfo,
        owners: Mapping[tuple[str, str | None], str],
        shown: Sequence[Instrument],
    ) -> RoleView:
        kind = self._channels.kind_for(info.name)
        target = self._channels.target(info.name)
        channel = None
        missing = None
        if target is not None:
            if target.instrument is None:
                missing = ("not-on-this-pc", target.written)
            elif target.hidden:
                missing = ("simulated-off", target.instrument)
            else:
                channel = target.text
        limits, state = self.limits_state(info)
        warned = self._levels.warned_at(info.name)
        remaining = None
        if warned is not None:
            remaining = max(
                0.0, self._levels.warning_seconds - (self._walks.clock() - warned)
            )
        live = (
            channel is not None
            and self._connections.state_of(target.instrument) is State.CONNECTED
        )
        values = (self._levels.readings_of(info.name) or {}) if live else {}
        readings = tuple(
            ReadingView(name, unit, *values.get(name, (None, None)))
            for name, unit, _ in kind.readings
        )
        why = self._walks.why_not_set(info)
        kept = self._levels.kept_for(info.name) if channel is not None else None
        walk = None
        agent = (
            self._walks.agents.get(target.instrument) if channel is not None else None
        )
        if agent is not None:
            with agent.plock:
                current = agent.walks.get(info.name)
                if current is not None:
                    walk = WalkView(
                        current.target,
                        current.state,
                        self._walks.walk_left(
                            agent, info.name, current, self._walks.clock()
                        ),
                    )
        return RoleView(
            name=info.name,
            kind=info.kind,
            needed_by=info.needed_by,
            channel=channel,
            choices=self._choices(info, owners, shown),
            missing=missing,
            limits=limits,
            limits_state=state,
            accepted=self._levels.is_accepted(info.name),
            warning_remaining=remaining,
            readings=readings,
            setting=(
                SettingView(kind.setting[0], kind.setting[1]) if kind.setting else None
            ),
            can_set=why is None,
            cannot_set_why=why.code if why else None,
            walk=walk,
            output=self._levels.out_of(info.name) if channel is not None else None,
            kind_methods=self._channels.bound_methods(info, target)
            if channel
            else None,
            role=info.role or info.name,
            index=info.index,
            kept=None if kept is None else (kept.value, kept.unit),
            keep_only=self._channels.keep_only(info.name),
            zero=kind.zero,
            kind_label=kind.label,
            at_ends=tuple(kind.at_end or ()),
            field_labels=dict(kind.field_labels),
            label=self._channels.labels.get(info.role or info.name),
        )
