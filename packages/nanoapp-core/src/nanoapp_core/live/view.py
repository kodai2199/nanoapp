"""The picture the instruments give its owner: `view()` built from the parts, and the call to `on_change`."""

import threading
from collections.abc import Mapping, Sequence
from typing import Any

from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import RoleSpec
from nanoapp_core import instrument_files
from nanoapp_core.instrument_files import Instrument
from nanoapp_core.instruments import State
from nanoapp_core.live.parts import Part
from nanoapp_core.live.limits import (
    _limit_error,
)
from nanoapp_core.live.records import _RoleInfo
from nanoapp_core.live.views import (
    InstrumentsView,
    Choice,
    InstrumentView,
    LimitView,
    SwitchView,
    ReadingView,
    RoleView,
    SearchView,
    SettingView,
    WalkView,
    ZeroView,
)


class Viewing(Part):
    """The picture of the instruments. It owns the cached picture and the version it was built at; everything else it reads from the other parts."""

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self.cache: InstrumentsView | None = None
        self.cache_version = -1

    def view(self) -> InstrumentsView:
        """An immutable picture of the whole instruments; cheap, from any thread."""
        with self._lock:
            if (
                self.cache is None
                or self.cache_version != self._notify.version
                or self._channels.has_warnings()
                or self._timed()
            ):
                self._channels.release_settled()  # never inside a `peek`'s trial
                self.cache = self._build()
                self.cache_version = self._notify.version
            return self.cache

    def peek(
        self, scope: str, roles: Mapping[str, Any], decls: Sequence[RoleSpec]
    ) -> InstrumentsView:
        """The picture the instruments would give with `scope` bound to `roles`, built apart:
        nothing binds, connects or is cached."""
        with self._lock, self._channels.trying(scope, roles, decls):
            return self._build()

    def _timed(self) -> bool:
        """A walk or a zero goes on: the view tells how long it still takes, so it ages."""
        return self._zeroing.running or any(
            a.walks for a in self._walks.agents.values()
        )

    def _build(self) -> InstrumentsView:
        bound = self._channels.bound()
        used = {target.instrument for target in bound.values()}
        owners: dict[tuple[str, str | None], str] = {}
        for role, target in bound.items():
            owners[(target.instrument, target.channel)] = role
        shown = [
            item
            for item in self._connections.file.values()
            if not self._connections.hidden(item)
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
        return InstrumentsView(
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
            zero=ZeroView(
                zero_state,
                tuple(not_safe),
                self._zeroing.zero_left(),
                tuple(self._zeroing.waiting()),
            ),
            problems=tuple(self._connections.problems) + tuple(self._live_problems()),
            suggestions=tuple(
                instrument_files.label_suggestions(
                    self._connections.plugins, self._connections.file
                )
            ),
            paused=self._loans.paused and self._loans.loan is None,
            lent=self._loans.loan is not None,
        )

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
        entry, plugin, problem = self._connections.lookup(item.driver)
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
        offer = self._connections.declares(entry)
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
            wired_to=tuple(item.wired_to.items()),
            limits=(
                ("", tuple(item.limits.items())),
                *((k, tuple(v.items())) for k, v in item.channel_limits.items()),
            ),
            channel_limits=self._channel_limits(item, offer),
            channel_settings=self._channel_settings(offer),
            switches=self._switches(item, offer),
        )

    def _channel_settings(self, offer: Any) -> tuple[tuple[str, str], ...]:
        """What each channel can be set to by hand: the unit of the setting its first kind with
        one declares."""
        found = []
        for channel in offer.channels if offer else ():
            kinds = (offer.kind_named(k) for k in channel.kinds)
            setting = next((k.setting for k in kinds if k and k.setting), None)
            if setting:
                found.append((channel.name, setting[1]))
        return tuple(found)

    @staticmethod
    def _switches(item: Instrument, offer: Any) -> tuple[SwitchView, ...]:
        """The driver's switches on each channel, with the value the file gives."""
        return tuple(
            SwitchView(
                channel.name,
                name,
                data["label"],
                data.get("help"),
                item.switches.get(channel.name, {}).get(name, data["default"]),
            )
            for channel in (offer.channels if offer else ())
            for name, data in (offer.switches if offer else {}).items()
        )

    def _channel_limits(
        self, item: Instrument, offer: Any
    ) -> tuple[tuple[str, tuple[LimitView, ...]], ...]:
        """What each channel of `item` may be limited in: the limits its kinds declare."""
        found = []
        for channel in offer.channels if offer else ():
            values = item.limits_for(channel.name)
            shown: dict[str, LimitView] = {}
            for kind in (offer.kind_named(k) for k in channel.kinds):
                for name, unit in kind.limit_pairs if kind else ():
                    shown.setdefault(
                        name,
                        LimitView(
                            name,
                            unit,
                            values.get(name),
                            _limit_error(name, values.get(name)),
                            kind.default_limits.get(name),
                            kind.field_labels.get(name),
                        ),
                    )
            found.append((channel.name, tuple(shown.values())))
        return tuple(found)

    def _choices(
        self,
        info: _RoleInfo,
        owners: Mapping[tuple[str, str | None], str],
        shown: Sequence[Instrument],
    ) -> tuple[Choice, ...]:
        kind = self._channels.kind_for(info.name)
        found = []
        for item in shown:
            entry, _, _ = self._connections.lookup(item.driver)
            offer = self._connections.declares(entry)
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
                name,
                unit,
                values.get(name),
                _limit_error(name, values.get(name)),
                kind.default_limits.get(name),
            )
            for name, unit in kind.limit_pairs
        )
        if not limits:
            return limits, "not-needed"
        if any(limit.error for limit in limits):
            return limits, "incomplete"  # until corrected
        needed = [limit for limit in limits if limit.name not in kind.optional_limits]
        have = [limit.value is not None for limit in needed]
        if all(
            h or limit.name in kind.default_limits for h, limit in zip(have, needed)
        ):
            return limits, "set"  # a limit the kind defaults needs no value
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
        warned = self._channels.warned_at(info.name)
        remaining = None
        if warned is not None:
            remaining = max(
                0.0, self._channels.warning_seconds - (self._walks.clock() - warned)
            )
        live = (
            channel is not None
            and self._connections.state_of(target.instrument) is State.CONNECTED
        )
        values = (self._channels.readings_of(info.name) or {}) if live else {}
        readings = tuple(
            ReadingView(name, unit, *values.get(name, (None, None)))
            for name, unit, _ in kind.readings
        )
        why = self._walks.why_not_set(info)
        kept = self._channels.kept_for(info.name) if channel is not None else None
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
            channel=channel,
            choices=self._choices(info, owners, shown),
            missing=missing,
            limits=limits,
            limits_state=state,
            accepted=self._channels.is_accepted(info.name),
            warning_remaining=remaining,
            readings=readings,
            setting=(
                SettingView(kind.setting[0], kind.setting[1]) if kind.setting else None
            ),
            can_set=why is None,
            cannot_set_why=why.code if why else None,
            walk=walk,
            output=self._channels.out_of(info.name) if channel is not None else None,
            kind_methods=self._channels.bound_methods(info, target)
            if channel
            else None,
            role=info.uses[0][1] if info.uses else None,
            uses=info.uses,
            kept=None if kept is None else (kept.value, kept.unit),
            keep_only=self._channels.keep_only(info.name),
            floored=self._channels.floored(info.name),
            zero=kind.zero,
            kind_label=kind.label,
            at_ends=tuple(kind.at_end or ()),
            field_labels=dict(kind.field_labels),
            label=info.label,
        )
