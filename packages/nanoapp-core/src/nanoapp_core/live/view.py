"""The picture the bench gives its owner: `view()` built from the model, and the call to `on_change`."""

import time
from collections.abc import Mapping, Sequence

from nanoapp_core.bench import Instrument
from nanoapp_core.instruments import State, Status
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
    NotSafe,
    Problem,
    ReadingView,
    Reason,
    RoleView,
    SearchView,
    SettingView,
    WalkView,
    ZeroView,
)
from nanoapp_core.live.walk import _Walk

_GAP = 0.05  # least time between two `on_change` calls: at most 20 a second


class _Viewing:
    """`view()` and the owner's notifications."""

    def view(self) -> BenchView:
        """An immutable picture of the whole bench; cheap, from any thread."""
        with self._lock:
            if (
                self._cache is None
                or self._cache_version != self._version
                or self._warned
                or self._timed()
            ):
                self._cache = self._build()
                self._cache_version = self._version
            return self._cache

    def _timed(self) -> bool:
        """A walk or a zero goes on: the view tells how long it still takes, so it ages."""
        return self._zero_state == "running" or any(
            a.walks for a in self._agents.values()
        )

    def _zero_left(self) -> float | None:
        """Seconds the zero in progress has still to run, at most: the longest of the
        channels' walks to zero, each followed by the delay `safe` waits for."""
        if self._zero_state != "running":
            return None
        now = self._clock()
        longest = 0.0
        for a in list(self._agents.values()):
            if not (a.zero_requested or a.zero_active):
                continue
            with a.plock:
                walks = dict(a.walks)
            for role, binding in list(a.bindings.items()):
                if not self._kind_for(role, binding["kind"]).zeroable:
                    continue
                walk = walks.get(role) or _Walk(
                    self._zero_of(role, binding["kind"]),
                    "stopping",
                    binding["limits"],
                    True,
                )
                delay = float(binding["limits"].get("step_delay") or 0.0)
                wait = max(0.0, a.due.get(role, 0.0) - now)
                left = self._steps_left(a, role, walk)
                longest = max(longest, wait + left * delay)
        return longest

    def _not_safe(self) -> list[NotSafe]:
        """Every channel not known to be at zero: the zero's failures, then the lost."""
        found = list(self._zero_not_safe)
        seen = {entry.role for entry in found}
        for role, value in self._lost.items():
            if role in seen:
                continue
            target = self._target(role)
            text = target.text if target is not None else role
            found.append(
                NotSafe(
                    role,
                    text,
                    self._lost_why.get(role, "lost"),
                    value,
                    self._unit_of(role),
                )
            )
        return found

    def _build(self) -> BenchView:
        bound = self._bound()
        used = {target.instrument for target in bound.values()}
        owners: dict[tuple[str, str | None], str] = {}
        for role, target in bound.items():
            owners[(target.instrument, target.channel)] = role
        shown = [item for item in self._file.values() if not self._hidden(item)]
        instruments = tuple(self._instrument_view(i, i.name in used) for i in shown)
        roles = tuple(self._role_view(info, owners, shown) for info in self._roles)
        waiting: list[Reason] = []
        if not shown:
            waiting.append(Reason("no-instrument"))
        if not bound:
            waiting.append(Reason("no-channel"))
        states = {}
        for item in shown:
            if item.name in used:
                states[item.name] = self._state_of(item.name)
                if states[item.name] in (State.CONNECTING, State.PREPARING):
                    waiting.append(Reason("connecting", item.name))
                elif states[item.name] is not State.CONNECTED:
                    waiting.append(Reason("not-connected", item.name))
        for view in roles:
            if view.missing is not None:
                waiting.append(Reason("missing", view.name, view.missing[1]))
            if view.channel is None or view.accepted:
                continue
            if view.limits_state == "none":
                waiting.append(Reason("no-limits", view.name))
            elif view.limits_state == "incomplete":
                waiting.append(Reason("limits-incomplete", view.name))
        lists = self._list_views()
        for item in lists:
            if item.count < item.min:
                waiting.append(Reason("short", item.role))
        not_safe = self._not_safe()
        for entry in not_safe:
            waiting.append(Reason("not-safe", entry.role))
        if self._zero_state == "running":
            waiting.append(Reason("zeroing"))
        if self._loan is not None:
            waiting.append(Reason("in-run"))
        elif self._paused:
            waiting.append(Reason("paused"))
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
        if self._zero_state == "running":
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
                self._searching, tuple(self._found), tuple(self._searched)
            ),
            drivers=self._drivers,
            zero=ZeroView(zero_state, tuple(not_safe), self._zero_left()),
            problems=tuple(self._problems) + tuple(self._live_problems()),
            paused=self._paused and self._loan is None,
            lent=self._loan is not None,
            lists=lists,
        )

    def _kind_label(self, role: str, kind: str) -> str | dict | None:
        """The label the driver of the role's first channel gives its kind, else the first
        installed declaration's."""
        names = self._list_names(role)
        return self._kind_for(names[0] if names else role, kind).label

    def _whole_players(self, role: str, kind: str) -> tuple[str, ...]:
        """The instruments that play `kind` as a whole, when the kind is one a whole
        instrument takes; none for a kind that channels play."""
        names = self._list_names(role)
        if not self._kind_for(names[0] if names else role, kind).whole_instrument:
            return ()
        found = []
        for item in self._file.values():
            offer = self._declares(self._lookup(item.driver)[0])
            if (
                not self._hidden(item)
                and offer is not None
                and offer.plays(None, kind, ()) is None
            ):
                found.append(item.name)
        return tuple(found)

    def _list_views(self) -> tuple[ListView, ...]:
        """The list roles: those the experiments declare as lists, and any with channels."""
        found = []
        for name, (kind, needed) in self._declared.items():
            held = self._project.get(name)
            count = len(held.channels) if held is not None else 0
            if name not in self._shapes and not count:
                continue
            low, high = self._shapes.get(name, (0, None))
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
                    self._labels.get(name),
                )
            )
        return tuple(found)

    def _live_problems(self) -> list[Problem]:
        found = []
        for name, agent in self._agents.items():
            if agent.broken is not None:
                found.append(Problem("thread-failed", (name, agent.broken)))
            if agent.run_error is not None:
                found.append(Problem("run-refused", (name, agent.run_error[1])))
            for role, text in agent.walk_errors.items():
                found.append(Problem("set-failed", (role, text)))
        return found

    def _state_of(self, name: str) -> State:
        agent = self._agents.get(name)
        if agent is not None and agent.broken is not None:
            return State.NOT_RESPONDING
        status = self._status.get(name)
        return status.state if status is not None else State.NOT_CONNECTED

    def _instrument_view(self, item: Instrument, in_use: bool) -> InstrumentView:
        entry, plugin, problem = self._lookup(item.driver)
        status = self._status.get(item.name)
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
        state = self._state_of(item.name)
        reason = status.reason if status else None
        agent = self._agents.get(item.name)
        if agent is not None and agent.broken is not None:
            reason = agent.broken
        offer = self._declares(entry)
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
        kind = self._kind_for(info.name)
        found = []
        for item in shown:
            entry, _, _ = self._lookup(item.driver)
            offer = self._declares(entry)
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

    def _limits_state(self, info: _RoleInfo) -> tuple[tuple[LimitView, ...], str]:
        kind = self._kind_for(info.name)
        saved = self._entry(info.name)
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

    def _why_not_set(self, info: _RoleInfo) -> tuple[str, str] | None:
        """Why the role cannot be set to a voltage now: a code and a detail, or None."""
        kind = self._kind_for(info.name)
        if kind.setting is None:
            return "no-setting", info.name
        target = self._target(info.name)
        if target is None or not target.usable:
            return "not-bound", info.name
        if self._zero_state == "running" or self._paused:
            return "busy", info.name
        if self._state_of(target.instrument) is not State.CONNECTED:
            return "not-connected", target.instrument
        limits, state = self._limits_state(info)
        if any(limit.error for limit in limits):
            return "no-limits", info.name
        if state in ("none", "incomplete") and info.name not in self._accepted:
            return "no-limits", info.name
        return None

    def _role_view(
        self,
        info: _RoleInfo,
        owners: Mapping[tuple[str, str | None], str],
        shown: Sequence[Instrument],
    ) -> RoleView:
        kind = self._kind_for(info.name)
        target = self._target(info.name)
        channel = None
        missing = None
        if target is not None:
            if target.instrument is None:
                missing = ("not-on-this-pc", target.written)
            elif target.hidden:
                missing = ("simulated-off", target.instrument)
            else:
                channel = target.text
        limits, state = self._limits_state(info)
        warned = self._warned.get(info.name)
        remaining = None
        if warned is not None:
            remaining = max(0.0, self._warning_seconds - (self._clock() - warned))
        live = (
            channel is not None and self._state_of(target.instrument) is State.CONNECTED
        )
        values = self._readings.get(info.name, {}) if live else {}
        readings = tuple(
            ReadingView(name, unit, *values.get(name, (None, None)))
            for name, unit, _ in kind.readings
        )
        why = self._why_not_set(info)
        kept = self._kept_for(info.name) if channel is not None else None
        walk = None
        agent = self._agents.get(target.instrument) if channel is not None else None
        if agent is not None:
            with agent.plock:
                current = agent.walks.get(info.name)
                if current is not None:
                    walk = WalkView(
                        current.target,
                        current.state,
                        self._walk_left(agent, info.name, current, self._clock()),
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
            accepted=info.name in self._accepted,
            warning_remaining=remaining,
            readings=readings,
            setting=(
                SettingView(kind.setting[0], kind.setting[1]) if kind.setting else None
            ),
            can_set=why is None,
            cannot_set_why=why[0] if why else None,
            walk=walk,
            output=self._out.get(info.name) if channel is not None else None,
            kind_methods=self._bound_methods(info, target) if channel else None,
            role=info.role or info.name,
            index=info.index,
            kept=None if kept is None else (kept.value, kept.unit),
            keep_only=self._keep_only(info.name),
            zero=kind.zero,
            kind_label=kind.label,
            endings=tuple(kind.at_end or ()),
            field_labels=dict(kind.field_labels),
            label=self._labels.get(info.role or info.name),
        )

    def _mark(self, *parts: str) -> None:
        with self._lock:
            self._version += 1
            self._pending.update(parts)
        self._notify_wake.set()

    def _notify_loop(self) -> None:
        last = 0.0
        while True:
            self._notify_wake.wait()
            gap = _GAP - (time.monotonic() - last)
            if gap > 0:
                time.sleep(gap)  # coalesces: a flood of changes is one call
            with self._notify_lock:
                if self._silent:
                    return
                with self._lock:
                    parts = frozenset(self._pending)
                    self._pending.clear()
                    self._notify_wake.clear()
                if parts:
                    try:
                        self._on_change(parts)
                    except Exception:
                        pass
            last = time.monotonic()

    def _on_status(self, status: Status) -> None:
        with self._lock:
            self._status[status.name] = status
            agents = [a for a in self._agents.values() if a.iname == status.name]
            if status.state in (State.NOT_RESPONDING, State.NOT_REACHABLE):
                self._note_lost(status.name)
        for agent in agents:
            agent.wake.set()
        self._mark("instruments", "ready")

    def _note_lost(self, name: str) -> None:
        """An instrument was lost: say so for every channel it left away from zero."""
        for role in self._roles_on(name):
            value = self._out.get(role)
            if self._off(role, value):
                self._lost[role] = value
