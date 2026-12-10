"""Bringing every output to zero: the `zero` action and what it does on each instrument's thread."""

import threading
from typing import TYPE_CHECKING

from nanoapp_sdk.kinds import usable_level

from nanoapp_core.errors import BenchRefused
from nanoapp_core.live.views import (
    NotSafe,
)
from nanoapp_core.live.walk import _Agent, _Walk

if TYPE_CHECKING:
    from nanoapp_core.live.bench import LiveBench
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.connections import Connections
    from nanoapp_core.live.levels import Levels
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.registry import Registry


class Zeroing:
    """The zero sequence: its state (idle, running, done), the instruments still to finish and what is not safe. It owns that state; the instrument threads call `begin`/`end` as they take their part, and `zero()` starts it."""

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self._state = "idle"
        self._unsafe: list[NotSafe] = []
        self._open: set[str] = set()
        self._event = threading.Event()
        self._event.set()

    def wire(
        self,
        *,
        bench: "LiveBench",
        channels: "Channels",
        connections: "Connections",
        levels: "Levels",
        life: "Lifecycle",
        loans: "Loans",
        notify: "Notifier",
        registry: "Registry",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._bench = bench
        self._channels = channels
        self._connections = connections
        self._levels = levels
        self._life = life
        self._loans = loans
        self._notify = notify
        self._registry = registry

    def zero(self) -> None:
        """Stop every walk and bring every bound, connected channel to zero."""
        with self._lock:
            self._life.check_open()
            self._loans.check_lent(None)
            if self._loans.paused:
                raise BenchRefused("busy", "paused")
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

    def wait(self, seconds: float) -> bool:
        """Wait for a zero in progress to end; True when none is."""
        return self._event.wait(seconds)

    def pending(self) -> list[str]:
        """The instruments that have not finished the zero in progress."""
        return sorted(self._open)

    def not_safe_entries(self) -> list[NotSafe]:
        """What a finished zero could not make safe (kept until a zero reaches it)."""
        return list(self._unsafe)

    def drop_not_safe(self, role: str) -> None:
        """A zero reached the role: it is safe."""
        self._unsafe = [entry for entry in self._unsafe if entry.role != role]

    def start(self) -> None:
        with self._lock:
            agents = list(self._bench._agents.values())
            self._state = "running"
            self._unsafe = []
            self._open = {a.name for a in agents}
            self._event.clear()
            if not agents:
                self._state = "idle"
                self._event.set()
            for agent in agents:
                with agent.plock:
                    agent.walks.clear()
                    agent.walk_errors.clear()
                    agent.zero_requested = True
        for agent in agents:
            agent.wake.set()
        self._notify.mark("zero", "roles", "ready")

    def begin(self, a: _Agent) -> None:
        with a.plock:
            a.zero_requested = False
        a.zero_active = True
        a.zero_failed = {}
        a.beyond = set()
        walks = {}
        for role, binding in list(a.bindings.items()):  # the model lock, then plock
            if self._channels.kind_for(
                role, binding["kind"]
            ).zeroable:  # a keep-only one stays
                walks[role] = _Walk(
                    self._channels.zero_of(role, binding["kind"]),
                    "stopping",
                    binding["limits"],
                    True,
                )
        with a.plock:
            a.walks.update(walks)
            empty = not a.walks
        if empty:
            self.end(a)

    def end(self, a: _Agent) -> None:
        """Every walk of the zero is over: the run's `safe` final word, then the report."""
        failed = dict(a.zero_failed)
        a.zero_active = False
        a.zero_failed = {}
        if a.bindings and a.run_id is not None:
            try:
                reply = self._connections.instruments.request(
                    a.iname,
                    "safe",
                    quiet=self._call_timeout(a),
                    run=a.run_id,
                )
                results = reply.get("results") if isinstance(reply, dict) else None
                for role, message in (results or {}).items():
                    binding = a.bindings.get(role)
                    if message:
                        failed.setdefault(role, str(message))
                    elif binding is not None:
                        if self._channels.kind_for(role, binding["kind"]).zeroable:
                            if role not in failed:  # a failed walk stays flagged
                                zero = self._channels.zero_of(role, binding["kind"])
                                a.last_set[role] = zero
                                self._levels.set_out(role, zero)
                            self._levels.clear_kept(
                                role
                            )  # the run's hold is over either way
                        a.due[role] = self._bench._clock() + float(
                            binding["limits"].get("step_delay") or 0.0
                        )
                said = {r for r, m in (results or {}).items() if m}
                for role in (a.beyond & failed.keys()) - said:
                    if self._zero_read_back(a, role):
                        del failed[role]
                        with a.plock:
                            a.walk_errors.pop(role, None)  # it is at zero: no problem
            except Exception as error:
                text = getattr(error, "message", None) or str(error)
                for role in a.bindings:
                    failed.setdefault(role, text)
        else:
            for role in self._channels.bindings(a.name):
                failed.setdefault(role, "no run could be begun on the instrument")
        report = [
            NotSafe(
                role,
                self._channel_text(role, a),
                reason,
                self._levels.out_of(role),
                self.unit_of(role),
            )
            for role, reason in failed.items()
        ]
        self._zero_done(a.name, report)

    def _zero_read_back(self, a: _Agent, role: str) -> bool:
        """After `safe` on a channel the zero found past its bound: at its zero now, it is
        done (True); any other level, or none, leaves it flagged (False)."""
        binding = a.bindings[role]
        kind = self._channels.kind_for(role, binding["kind"])
        try:
            level = usable_level(self._bench._call(a, role, kind.level))
        except Exception:
            return False
        zero = self._channels.zero_of(role, binding["kind"])
        if level != zero:
            return False
        a.last_set[role] = zero
        self._levels.set_out(role, zero)  # clears it from the lost
        self._levels.clear_kept(role)
        return True

    def _call_timeout(self, a: _Agent) -> float:
        with self._lock:
            item = self._registry.file.get(a.name)
        return item.call_timeout if item is not None else 30.0

    def unit_of(self, role: str) -> str:
        """The unit of the role's kind setting; "" when it has none or the role is gone."""
        with self._lock:
            try:
                kind = self._channels.kind_for(role)
            except BenchRefused:
                return ""
        return kind.setting[1] if kind.setting else ""

    def _channel_text(self, role: str, a: _Agent) -> str:
        with self._lock:
            target = self._channels.target(role)
        return target.text if target is not None and target.usable else a.name

    def finish_early(self, a: _Agent) -> None:
        """A zero is asked of an instrument that cannot be reached, or whose thread
        ends: say which of its channels are not known to be at zero, and end it."""
        with a.plock:
            asked = a.zero_requested or a.zero_active
            a.zero_requested = False
            failed = dict(a.zero_failed)
            a.zero_failed = {}
            a.walks.clear()
        if not asked:
            return
        a.zero_active = False
        with self._lock:
            roles = self._channels.roles_on(a.name)
            values = {role: self._levels.out_of(role) for role in roles}
        report = []
        for role in roles:
            if role in failed:
                reason = failed[role]
            elif self._levels.off(role, values[role]):
                reason = "lost"
            else:
                continue
            report.append(
                NotSafe(
                    role,
                    self._channel_text(role, a),
                    reason,
                    values[role],
                    self.unit_of(role),
                )
            )
        self._zero_done(a.name, report)

    def _zero_done(self, name: str, report: list[NotSafe]) -> None:
        with self._lock:
            self._unsafe.extend(report)
            self._open.discard(name)
            if self._open:
                return
            self._state = "idle"  # `not_safe` tells a failed one, in the view
            self._event.set()
        self._notify.mark("zero", "roles", "ready")

    def check_idle(self) -> None:
        if self._state == "running":
            raise BenchRefused("busy", "zeroing")

    def not_safe(self) -> list[NotSafe]:
        """Every channel not known to be at zero: the zero's failures, then the lost."""
        found = list(self._unsafe)
        seen = {entry.role for entry in found}
        for role in self._levels.lost_roles():
            value = self._levels.lost_value(role)
            if role in seen:
                continue
            target = self._channels.target(role)
            text = target.text if target is not None else role
            found.append(
                NotSafe(
                    role,
                    text,
                    (self._levels.lost_reason(role) or "lost"),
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
        now = self._bench._clock()
        longest = 0.0
        for a in list(self._bench._agents.values()):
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
                delay = float(binding["limits"].get("step_delay") or 0.0)
                wait = max(0.0, a.due.get(role, 0.0) - now)
                left = self._bench._steps_left(a, role, walk)
                longest = max(longest, wait + left * delay)
        return longest
