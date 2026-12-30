"""Bringing every output to zero: the `zero` action and what it does on each instrument's thread."""

import threading

from nanoapp_sdk.kinds import pace, usable_level

from nanoapp_core.errors import Refused
from nanoapp_core.instruments import State
from nanoapp_core.live.parts import Part
from nanoapp_core.live.views import (
    NotSafe,
)
from nanoapp_core.live.walk import _Agent, _Walk, _why
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import Safe


class Zeroing(Part):
    """The zero sequence: its state (idle, running, done), the instruments still to finish and what is not safe. It owns that state; the instrument threads call `begin`/`end` as they take their part, and `zero()` starts it."""

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self._state = "idle"
        self._unsafe: list[NotSafe] = []
        self._open: set[str] = set()
        self.idle = threading.Event()  # set while no zero is in progress
        self.idle.set()

    def zero(self) -> None:
        """Stop every walk and bring every bound, connected channel to zero."""
        with self._lock:
            self._life.check_open()
            self._loans.check_lent(None)
            if self._loans.paused:
                raise Refused(Problem("paused"))
            if self._state == "running":
                return
            self.start()

    @property
    def state(self) -> str:
        """ "idle", "running" or "done"."""
        return self._state

    @property
    def running(self) -> bool:
        """A zero is in progress."""
        return self._state == "running"

    def pending(self) -> list[str]:
        """The instruments that have not finished the zero in progress."""
        return sorted(self._open)

    def waiting(self) -> list[str]:
        """The instruments the zero in progress waits for: they are still connecting."""
        agents = self._walks.agents
        return [
            name
            for name in self.pending()
            if (a := agents.get(name))
            and a.zero_requested
            and self._walks.coming(a)
            and self._channels.zeroed_on(name)
        ]

    def leave_connecting(self) -> None:
        """Wait no longer for the instruments still connecting: what a zero acts on there did
        not reach it. One that connects all the same is zeroed."""
        for name in self.waiting():
            with self._lock:
                report = [self._late(role) for role in self._channels.zeroed_on(name)]
            self._zero_done(name, report)

    def late(self) -> list[NotSafe]:
        """The channels of the instruments whose zero is not over (a close that ran out of time)."""
        return [
            self._late(role)
            for name in self.pending()
            for role in self._channels.zeroed_on(name)
        ]

    def _late(self, role: str) -> NotSafe:
        return NotSafe(
            role,
            self._channels.target(role).text,
            Problem("zero-late"),
            self._channels.out_of(role),
            self.unit_of(role),
        )

    def not_safe_entries(self) -> list[NotSafe]:
        """What a finished zero could not make safe (kept until a zero reaches it)."""
        return list(self._unsafe)

    def drop_not_safe(self, role: str) -> None:
        """A zero reached the role: it is safe."""
        self._unsafe = [entry for entry in self._unsafe if entry.role != role]

    def start(self) -> None:
        with self._lock:
            agents = list(self._walks.agents.values())
            self._state = "running"
            self._unsafe = []
            self._open = {a.name for a in agents}
            self.idle.clear()
            if not agents:
                self._state = "idle"
                self.idle.set()
            for agent in agents:
                self._walks.request_zero(agent)
        for agent in agents:
            agent.wake.set()
        self._notify.mark("zero", "roles", "ready")

    def begin(self, a: _Agent) -> None:
        self._walks.zero_started(a)
        walks = {}
        for role, binding in list(
            a.bindings.items()
        ):  # the instruments' lock, then plock
            if self._channels.kind_for(
                role, binding["kind"]
            ).zeroable:  # a keep-only one stays
                walks[role] = _Walk(
                    self._channels.zero_of(role, binding["kind"]),
                    "stopping",
                    binding["limits"],
                    True,
                )
        empty = self._walks.add_zero_walks(a, walks)
        if empty:
            self.end(a)

    def end(self, a: _Agent) -> None:
        """Every walk of the zero is over: the run's `safe` final word, then the report."""
        failed = self._walks.zero_ended(a)
        if a.bindings and a.run_id is not None:
            try:
                reply = self._connections.instruments.ask(
                    a.iname,
                    Safe(run=a.run_id),
                    quiet=self.call_timeout(a),
                )
                reply = reply if isinstance(reply, dict) else {}
                results, left = reply.get("results"), dict(reply.get("left") or {})
                for role, item in (reply.get("kept") or {}).items():  # keep-only kinds
                    left[role] = item.get("value")
                for role, message in (results or {}).items():
                    binding = a.bindings.get(role)
                    if message:
                        why = Problem("driver-said", {"detail": str(message)})
                        self._unmade(a, role, failed.setdefault(role, why))
                    elif binding is not None:
                        if self._channels.kind_for(role, binding["kind"]).zeroable:
                            zero = self._channels.zero_of(role, binding["kind"])
                            if role not in failed:  # a failed walk stays flagged
                                if left.get(role) == zero:
                                    self._walks.level_known(a, role, zero)
                                    self._channels.set_out(role, zero)
                                else:
                                    why = failed[role] = Problem("level-unknown")
                                    self._unmade(a, role, why)
                            self._channels.clear_kept(
                                role
                            )  # the run's keep is over either way
                        self._walks.set_due_in(a, role, pace(binding["limits"])[1])
                said = {r for r, m in (results or {}).items() if m}
                for role in (a.beyond & failed.keys()) - said:
                    if self._zero_read_back(a, role):
                        del failed[role]
                        self._walks.clear_walk_error(
                            a, role
                        )  # it is at zero: no problem
            except Exception as error:
                text = _why(error)
                for role, binding in a.bindings.items():
                    if self._channels.kind_for(role, binding["kind"]).zeroable:
                        self._unmade(a, role, failed.setdefault(role, text))
        else:
            for role in self._channels.zeroed_on(a.name):
                failed.setdefault(role, Problem("no-run-begun"))
        report = [
            NotSafe(
                role,
                self._channel_text(role, a),
                reason,
                self._channels.out_of(role),
                self.unit_of(role),
            )
            for role, reason in failed.items()
        ]
        self._zero_done(a.name, report)

    def _unmade(self, a: _Agent, role: str, why: Problem) -> None:
        """`safe` failed on the channel: it may have moved it either way, so its level
        is not known, and the next zero reads it."""
        binding = a.bindings.get(role)
        if binding and self._channels.kind_for(role, binding["kind"]).zeroable:
            self._walks.lose_unknown(a, role, why)

    def holds(self, name: str) -> bool:
        """The zero of instrument `name` is not over: `safe` may still be on its way."""
        return name in self._open

    def _zero_read_back(self, a: _Agent, role: str) -> bool:
        """After `safe` on a channel the zero found past its bound: at its zero now, it is
        done (True); any other level, or none, leaves it flagged (False)."""
        binding = a.bindings[role]
        kind = self._channels.kind_for(role, binding["kind"])
        try:
            level = usable_level(self._walks.call(a, role, kind.level))
        except Exception:
            return False
        zero = self._channels.zero_of(role, binding["kind"])
        if level != zero:
            return False
        self._walks.level_known(a, role, zero)
        self._channels.set_out(role, zero)  # clears it from the lost
        self._channels.clear_kept(role)
        return True

    def call_timeout(self, a: _Agent) -> float:
        with self._lock:
            item = self._connections.file.get(a.name)
        return item.call_timeout if item is not None else 30.0

    def unit_of(self, role: str) -> str:
        """The unit of the role's kind setting; "" when it has none or the role is gone."""
        with self._lock:
            try:
                kind = self._channels.kind_for(role)
            except Refused:
                return ""
        return kind.setting[1] if kind.setting else ""

    def _channel_text(self, role: str, a: _Agent) -> str:
        with self._lock:
            target = self._channels.target(role)
        return target.text if target is not None and target.usable else a.name

    def finish_early(self, a: _Agent) -> None:
        """A zero is asked of an instrument that cannot be reached, or whose thread
        ends: say which of its channels are not known to be at zero, and end it."""
        asked, failed = self._walks.zero_cut_short(a)
        if not asked and a.name not in self._open:  # `_open`: `end` itself failed
            return
        self._walks.zero_inactive(a)
        report = []
        # one that answered and is gone may have any level on what is not known
        silent = (State.NOT_RESPONDING, State.NOT_REACHABLE)
        gone = a.answered and (
            a.vanished
            or a.broken is not None
            or self._walks.status_state(a) in silent  # its callback may come later
        )
        try:
            with self._lock:  # one look: a role cannot be let go halfway
                bindings = self._channels.bindings(a.name) if gone else {}
                for role in self._channels.roles_on(a.name):
                    value = self._channels.out_of(role)
                    if role in failed:
                        reason = failed[role]
                    elif self._channels.off(role, value) or (
                        gone and value is not None and self._channels.floored(role)
                    ):
                        reason = Problem("lost")
                    elif (
                        value is None
                        and role in bindings
                        and self._channels.kind_for(
                            role, bindings[role]["kind"]
                        ).zeroable
                    ):
                        facts = {"instrument": a.name, "role": role}
                        reason = Problem("lost-unknown", facts)
                    else:
                        continue
                    text = self._channel_text(role, a)
                    unit = self.unit_of(role)
                    report.append(NotSafe(role, text, reason, value, unit))
        except Exception as error:  # the zero ends all the same, and not as a clean one
            report.append(NotSafe(a.name, a.name, _why(error), None, ""))
            raise
        finally:
            self._zero_done(a.name, report)

    def _zero_done(self, name: str, report: list[NotSafe]) -> None:
        with self._lock:
            self._unsafe.extend(report)
            self._open.discard(name)
            if self._open:
                return
            self._state = "idle"  # `not_safe` tells a failed one, in the view
            self.idle.set()
        self._notify.mark("zero", "roles", "ready")

    def check_idle(self) -> None:
        if self._state == "running":
            raise Refused(Problem("zeroing"))

    def not_safe(self) -> list[NotSafe]:
        """Every channel not known to be at zero: the zero's failures, then the lost."""
        found = list(self._unsafe)
        seen = {entry.role for entry in found}
        for role in self._channels.lost_roles():
            value = self._channels.lost_value(role)
            if role in seen:
                continue
            target = self._channels.target(role)
            text = target.text if target is not None else role
            found.append(
                NotSafe(
                    role,
                    text,
                    self._channels.lost_reason(role) or Problem("lost"),
                    value,
                    self.unit_of(role),
                )
            )
        return found

    def zero_left(self) -> float | None:
        """Seconds the zero in progress has still to run, at most: the longest of the
        channels' walks to zero, each followed by the delay `safe` waits for."""
        if self._state != "running":
            return None
        now = self._walks.clock()
        longest = 0.0
        for a in list(self._walks.agents.values()):
            if not (a.zero_requested or a.zero_active):
                continue
            with a.plock:
                walks = dict(a.walks)
            for role, binding in list(a.bindings.items()):
                if not self._channels.kind_for(role, binding["kind"]).zeroable:
                    continue
                walk = walks.get(role) or _Walk(
                    self._channels.zero_of(role, binding["kind"]),
                    "stopping",
                    binding["limits"],
                    True,
                )
                delay = pace(walk.limits)[1]
                wait = max(0.0, a.due.get(role, 0.0) - now)
                left = self._walks.steps_left(a, role, walk)
                longest = max(longest, wait + left * delay)
        return longest
