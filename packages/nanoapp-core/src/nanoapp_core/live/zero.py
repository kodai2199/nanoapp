"""Bringing every output to zero: the `zero` action and what it does on each instrument's thread."""

from nanoapp_sdk.kinds import usable_level

from nanoapp_core.errors import BenchRefused
from nanoapp_core.live.views import (
    NotSafe,
)
from nanoapp_core.live.walk import _Agent, _Walk


class _Zeroing:
    """The `zero` action: every channel not at zero walks there."""

    def zero(self) -> None:
        """Stop every walk and bring every bound, connected channel to zero."""
        with self._lock:
            self._life.check_open()
            self._check_lent(None)
            if self._paused:
                raise BenchRefused("busy", "paused")
            if self._zero_state == "running":
                return
            self._start_zero()

    def _start_zero(self) -> None:
        with self._lock:
            agents = list(self._agents.values())
            self._zero_state = "running"
            self._zero_not_safe = []
            self._zero_open = {a.name for a in agents}
            self._zero_event.clear()
            if not agents:
                self._zero_state = "idle"
                self._zero_event.set()
            for agent in agents:
                with agent.plock:
                    agent.walks.clear()
                    agent.walk_errors.clear()
                    agent.zero_requested = True
        for agent in agents:
            agent.wake.set()
        self._notify.mark("zero", "roles", "ready")

    def _begin_zero(self, a: _Agent) -> None:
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
            self._end_zero(a)

    def _end_zero(self, a: _Agent) -> None:
        """Every walk of the zero is over: the run's `safe` final word, then the report."""
        failed = dict(a.zero_failed)
        a.zero_active = False
        a.zero_failed = {}
        if a.bindings and a.run_id is not None:
            try:
                reply = self._instruments.request(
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
                        a.due[role] = self._clock() + float(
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
                self._unit_of(role),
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
            level = usable_level(self._call(a, role, kind.level))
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

    def _unit_of(self, role: str) -> str:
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

    def _finish_zero_early(self, a: _Agent) -> None:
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
                    self._unit_of(role),
                )
            )
        self._zero_done(a.name, report)

    def _zero_done(self, name: str, report: list[NotSafe]) -> None:
        with self._lock:
            self._zero_not_safe.extend(report)
            self._zero_open.discard(name)
            if self._zero_open:
                return
            self._zero_state = "idle"  # `not_safe` tells a failed one, in the view
            self._zero_event.set()
        self._notify.mark("zero", "roles", "ready")
