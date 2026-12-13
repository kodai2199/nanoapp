"""Lending the bench's instruments to a run, and pausing the live part while a run screen is open."""

import dataclasses
import logging
import sys
import threading
import time
import traceback
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING

from nanoapp_core import bench
from nanoapp_core.bench import ProjectRole
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import State
from nanoapp_core.live.limits import (
    _limit_error,
    _number,
)
from nanoapp_core.live.records import _Kept, _Target
from nanoapp_core.live.views import (
    Loan,
)
from nanoapp_core.runstate import RunResult
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.wire import RunReadings, Safe

if TYPE_CHECKING:
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.connections import Connections
    from nanoapp_core.live.levels import Levels
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.registry import Registry
    from nanoapp_core.live.view import Viewing
    from nanoapp_core.live.walk import Walks
    from nanoapp_core.live.zero import Zeroing


log = logging.getLogger("nanoapp.core.live")


class _Lent:
    """A loan in progress: what is lent, and whether it has been given back."""

    def __init__(self, roles: Iterable[str], instruments: Iterable[str]):
        self.roles = tuple(roles)
        self.instruments = frozenset(instruments)
        self.done = False
        self.expected: str | None = None  # the one run whose readings this loan takes
        self.unlisten: Callable[[], None] | None = None
        self.lent_names: list[
            str
        ] = []  # the names the bench has lent out in `Instruments`, until the loan ends
        self.asked_safe: set[str] = set()  # lent instruments the run asked `safe` of
        self.after_safe: dict[
            str, float
        ] = {}  # role -> last value the run sent after that
        # what `lend` waits on until the bench runs are over; the end sets it too
        self.waiting: threading.Event | None = None
        # the run's name for each lent channel (`sources[0]`) -> the bench's (`sources[2]`)
        self.names: dict[str, str] = {}
        self.taken: dict[
            str, tuple[float | None, str]
        ] = {}  # channel text -> kept (value, unit)


class Loans:
    """The loan to a run and the pause of the live part. It owns the loan, the pause flag and its event; the instrument threads ask it whether to stand down."""

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self.paused = False
        self.pause_event: threading.Event | None = None
        self.loan: _Lent | None = None

    def wire(
        self,
        *,
        channels: "Channels",
        connections: "Connections",
        levels: "Levels",
        life: "Lifecycle",
        notify: "Notifier",
        registry: "Registry",
        viewing: "Viewing",
        walks: "Walks",
        zeroing: "Zeroing",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._channels = channels
        self._connections = connections
        self._levels = levels
        self._life = life
        self._notify = notify
        self._registry = registry
        self._viewing = viewing
        self._walks = walks
        self._zeroing = zeroing

    def pause_live(self) -> threading.Event:
        """End the bench runs and stop the readings, the instruments left connected.

        Refused "busy" while a walk or a zero goes on, "output-not-zero" while a
        channel the bench set is not at zero, and "in-run" while the instruments are on
        loan. The event is set once no bench run is open or being begun.
        """
        event = threading.Event()
        with self._lock:
            self._life.check_open()
            if self.loan is not None:
                raise Refused(Problem("in-run"))
            self._check_pausable()
            self._declare_pause(event)
        return event

    def _check_pausable(self, taking: Collection[str] = ()) -> None:
        """Refuse what `pause_live` refuses; caller holds the lock."""
        if self._zeroing.running:
            raise Refused(Problem("zeroing"))
        for role in self._channels.bound():
            if self._walks.walking(role):
                raise Refused(Problem("busy", {"name": role}))
        for role in self._channels.bound():
            if self._levels.away(role) and (
                role not in taking or self._levels.is_lost(role)
            ):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self._levels.away_value(role)},
                    )
                )

    def _declare_pause(self, event: threading.Event) -> None:
        """From here no bench run begins (`_rebind` looks again under the lock) and each
        agent ends its own; `event` is set when none is open. Caller holds the lock."""
        self.paused = True
        self.pause_event = event
        for agent in list(self._walks.agents.values()):
            agent.wake.set()
        self.check_paused()
        self._notify.mark("roles", "ready")

    def resume_live(self) -> None:
        """Begin the bench runs again and go on with the readings; refused "in-run"
        while the instruments are on loan (`Loan.give_back` ends that)."""
        with self._lock:
            if self.loan is not None:
                raise Refused(Problem("in-run"))
            self._resume()

    def clear_pause(self) -> None:
        """The pause ends, whoever waited on it is not told (`close` uses this)."""
        with self._lock:
            self.paused = False
            self.pause_event = None

    def _resume(self) -> None:
        with self._lock:
            self.clear_pause()
            agents = list(self._walks.agents.values())
            for agent in agents:
                agent.wake.set()
            self._notify.mark("roles", "ready")

    def check_paused(self) -> None:
        with self._lock:
            event = self.pause_event
            if (
                event is not None
                and self.paused
                and all(
                    a.run_id is None and not a.beginning
                    for a in self._walks.agents.values()
                )
            ):
                event.set()

    def lend(self, roles: Iterable[str], *, timeout: float = 10.0) -> Loan:
        """Hand the connected instruments of `roles` to a run, and stop using them.

        The bench's runs end, its readings stop and nothing of it begins again until
        `Loan.give_back` (or `reclaim`); the workers stay connected, so the run never
        connects. The gap a plain pause had (an agent already past its look at the pause
        beginning a run after it was declared) is closed in `_rebind`. Refused: "closed",
        "lent" (a loan is out), "not-bound" (a role), "not-connected" (its instrument),
        "busy" and "output-not-zero" (as `pause_live`; "busy" "paused" while paused),
        "busy" with the instrument when a connect, disconnect or replace of a lent
        instrument is wanted or under way (the check and the loan are one step under the
        lock, so none can be queued between), and "timeout" when the bench's runs did not
        end within `timeout` seconds (the bench then goes on as if nothing had happened).
        Anything else that goes wrong after the loan is declared (an interrupt in the
        wait included) undoes it before it propagates: a loan is never left abandoned.

        From the declare to the end of the loan the bench marks the lent instruments as lent in
        `Instruments` (no idle check talks to a lent driver) and releases them once.
        While lent, the actions that touch a lent instrument or role are refused
        "in-run", `search` too (a scan may disturb a bus a run measures on). The whole
        bench is quiet: the readings of the instruments not lent stay stopped too. The
        run's readings (`run.readings` notices of runs that are not the bench's own)
        fill the same `RoleView` fields.

        `Runner._recover` reconnecting a lost borrowed instrument to bring it safe stays
        as it is: it is the safe path, the one place a run connects, and the bench's
        agents stay paused while it does.
        """
        asked = list(dict.fromkeys([roles] if isinstance(roles, str) else roles))
        event = threading.Event()
        with self._lock:
            self._life.check_open()
            if self.loan is not None:
                raise Refused(Problem("lent"))
            if self.paused:
                raise Refused(Problem("paused"))
            bound = self._channels.bound()
            if not asked:
                raise Refused(Problem("not-bound", {"role": ""}))
            for role in asked:
                if role not in bound:
                    raise Refused(Problem("not-bound", {"role": role}))
            for role in asked:
                name = bound[role].instrument
                if self._connections.state_of(name) is not State.CONNECTED:
                    raise Refused(Problem("not-connected", {"instrument": name}))
            taking = self._check_kept(bound, asked)
            self._check_pausable(taking)
            self._check_no_operation({bound[role].instrument for role in asked})
            loan = _Lent(asked, {bound[role].instrument for role in asked})
            loan.taken = {bound[role].text: taking[role] for role in taking}
            loan.waiting = event
            self._lend_instruments(loan)
            try:
                self.loan = loan
                self._levels.drop_readings()  # the run's come in their place
                self._declare_pause(event)
            except BaseException:
                self._end_loan(loan, None)
                raise
        try:
            if not event.wait(timeout):
                raise Refused(Problem("timeout", {"seconds": timeout}))
            with self._lock:
                if loan.done:  # taken back (`reclaim`) before it was granted
                    raise Refused(Problem("busy", {"name": "reclaimed"}))
                lent = Loan(
                    self._loan_bench(loan),
                    self._connections.instruments,
                    frozenset(
                        role for role in loan.roles if self._levels.is_accepted(role)
                    ),
                    self._simulated_among(loan.instruments),
                    lambda result=None, *, not_safe_unknown=(): self._give_back(
                        loan, result, not_safe_unknown
                    ),
                    lambda run_id: self._expect(loan, run_id),
                    dict(loan.taken),
                )
                loan.unlisten = self._connections.instruments.listen(
                    on_notice=self._on_run_notice, on_request=self._on_run_request
                )
        except BaseException:
            self._end_loan(loan, None)
            raise
        return lent

    def _check_kept(
        self, bound: Mapping[str, _Target], asked: Sequence[str]
    ) -> dict[str, tuple[float | None, str]]:
        """A start must use every channel a run left on: refuse "kept" (role, channel text, value,
        unit) for one it leaves out. Returns `role -> (value, unit)` of those it takes over.
        Caller holds the lock."""
        taking = {}
        for role, target in bound.items():
            found = self._levels.kept_for(role)
            if found is None or not found.blocking:
                continue
            if role not in asked:
                raise Refused(
                    Problem(
                        "kept",
                        {
                            "role": role,
                            "channel": target.text,
                            "value": found.value,
                            "unit": found.unit,
                        },
                    )
                )
            taking[role] = (found.value, found.unit)
        return taking

    def _check_no_operation(self, names: Iterable[str]) -> None:
        """Refuse "busy" while a connect, disconnect or replace of one of `names` is wanted
        or under way (`want` off on a connected instrument is a disconnect on its way).
        Caller holds the lock."""
        for name in sorted(names):
            agent = self._walks.agents.get(name)
            if agent is None or agent.ops or not agent.want:
                raise Refused(Problem("busy", {"name": name}))

    def _lend_instruments(self, loan: _Lent) -> None:
        """Mark the lent instruments as lent in `Instruments` until the loan ends. Caller holds the lock."""
        names = [self._walks.agents[name].iname for name in sorted(loan.instruments)]
        try:
            self._connections.instruments.lend(names)
        except KeyError as error:
            raise Refused(Problem("busy", {"name": str(error)})) from None
        loan.lent_names = names

    def _simulated_among(self, names: Iterable[str]) -> frozenset[str]:
        """The instruments of `names` whose driver is a simulated one. Caller holds the lock."""
        found = set()
        for name in names:
            entry, _, _ = self._registry.lookup(self._registry.file[name].driver)
            if entry is not None and entry.simulated:
                found.add(name)
        return frozenset(found)

    def _loan_bench(self, loan: _Lent) -> bench.Bench:
        """The bench for the lent roles: limits as `_bindings` would send them, except
        that a role whose limits are invalid or incomplete and was not accepted has none
        (the runner then refuses it), and an accepted one keeps the valid limits the
        user did set. Caller holds the lock."""
        instruments = {
            name: dataclasses.replace(item, limits={}, channel_limits={})
            for name, item in self._registry.file.items()
            if name in loan.instruments
        }
        project: dict[str, ProjectRole] = {}
        for role in loan.roles:
            saved = self._channels.entry(role) or ProjectRole()
            info = self._channels.role_info(role)
            state = self._viewing.limits_state(info)[1]
            limits = dict(saved.limits)
            if state == "incomplete":
                if self._levels.is_accepted(role):
                    limits = {
                        key: value
                        for key, value in limits.items()
                        if not _limit_error(key, value)
                    }
                else:
                    limits = {}
            if info.index is None:
                project[role] = ProjectRole(saved.channel, limits)
                loan.names[role] = role
            else:  # one channel of a list role: back into its list, in order
                channels = project.get(info.role, ProjectRole()).channels
                item = bench.ProjectChannel(str(saved.channel), limits)
                project[info.role] = ProjectRole(None, {}, (*channels, item))
                loan.names[f"{info.role}[{len(channels)}]"] = role
        return bench.compose(instruments, bench.ProjectBench(project)).bench

    def reclaim(self, reason: str = "") -> bool:
        """Take the loan back without its borrower; False when nothing is lent or the loan
        had already ended (a `give_back` won the race and recorded the ending, not this call).

        For a borrower that never returns. The caller must first have ended the
        borrower's run or killed its experiment worker: the bench starts reading and
        setting again at once. Every lent role is recorded not safe ("was in a run that
        did not end", with `reason` and the last value the readings gave, if any), the
        bench resumes, the loan's later `give_back` does nothing. `close()` then works as
        it does with any not-safe output."""
        with self._lock:
            loan = self.loan
            if loan is None or loan.done:
                return False
        try:
            return self._end_loan(loan, None, reclaimed=reason)
        except Exception:
            traceback.print_exc(file=sys.stderr)
        return True  # the ending was taken, and failed half way: nothing is lent

    def _give_back(
        self,
        loan: _Lent,
        result: RunResult | None,
        not_safe_unknown: Collection[str] = (),
    ) -> None:
        """`Loan.give_back`: once, never raising."""
        try:
            self._end_loan(loan, result, not_safe_unknown)
        except Exception:
            traceback.print_exc(file=sys.stderr)

    def _end_loan(
        self,
        loan: _Lent,
        result: RunResult | None,
        not_safe_unknown: Collection[str] = (),
        *,
        reclaimed: str | None = None,
    ) -> bool:
        """End the loan, once; True for the one call that did (the others return False
        at once). Recording what is known of the outputs may fail; the loan still ends:
        cleared, the bench resumed, the instruments released, in that order."""
        with self._lock:
            if loan.done:
                return False
            loan.done = True
            loan.expected = None
            if loan.waiting is not None:
                loan.waiting.set()  # a `lend` still waiting stops at once
            unlisten, loan.unlisten = loan.unlisten, None
        try:
            if unlisten is not None:
                unlisten()
        finally:
            try:
                self._record_end(loan, result, not_safe_unknown, reclaimed)
            finally:
                self._finish_loan(loan)
        return True

    def _expect(self, loan: _Lent, run_id: str) -> None:
        """`Loan.expect`: the first run named is the loan's run."""
        if not isinstance(run_id, str) or not run_id:
            return
        with self._lock:
            if not loan.done and loan.expected is None:
                loan.expected = run_id

    def _record_end(
        self,
        loan: _Lent,
        result: RunResult | None,
        not_safe_unknown: Collection[str],
        reclaimed: str | None,
    ) -> None:
        """What the bench believes of the lent outputs once the loan is over. A failure
        here is logged and marks every lent role not safe: the safe side."""
        try:
            with self._lock:
                if reclaimed is not None:
                    why = "was in a run that did not end"
                    for role in loan.roles:
                        self._lose_lent(
                            role, f"{why}: {reclaimed}" if reclaimed else why
                        )
                    return
                if result is not None:
                    only = None  # the lent roles the result speaks for: all
                    if not getattr(result, "started", True):
                        # the experiment never ran: no channel was touched but those of an
                        # instrument it was routed a call to, and `safe` was asked of that
                        safed = set(getattr(result, "safed", ()) or ())
                        only = {
                            role
                            for role in loan.roles
                            if (target := self._channels.target(role)) is not None
                            and target.instrument in safed
                        }
                    if only is None or only:
                        if result.safe:
                            self._note_safe(loan, only)
                        else:
                            self._note_not_safe(loan, result.not_safe, only)
                        self._note_kept(loan, result, only)
                named = (
                    {not_safe_unknown}
                    if isinstance(not_safe_unknown, str)
                    else set(not_safe_unknown)
                )
                for role in loan.roles:
                    target = self._channels.target(role)
                    if target is not None and target.instrument in named:
                        self._lose_lent(role, None)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            with self._lock:
                for role in loan.roles:
                    self._lose_lent(role, None)

    def _note_kept(
        self, loan: _Lent, result: RunResult, only: Collection[str] | None = None
    ) -> None:
        """A run that began ended: its lent channels are kept again only if its `safe`
        reply said so, else clear. A run not safe for some instruments still leaves the
        channels of the others kept. `only` limits it to those roles. Caller holds the lock."""
        for role in loan.roles if only is None else only:
            self._levels.drop_kept(role)
        # a run not safe: only the instruments it did not name are properly kept
        lost = set() if result.safe else self._unsafe_names(loan, result.not_safe)
        matched, unmatched = set(), []
        for binding, item in (getattr(result, "kept", None) or {}).items():
            role = loan.names.get(binding)  # the run's name: not the bench's
            if role is None:
                unmatched.append(binding)
            target = self._channels.target(role) if role is not None else None
            if role is None or target is None or not isinstance(item, Mapping):
                continue
            if only is not None and role not in only:
                continue
            if target.instrument in lost:  # `_note_not_safe` has marked it
                continue
            matched.add(role)
            value = _number(item.get("value"))
            kind = self._channels.kind_for(role)
            unit = str(item.get("unit") or (kind.setting[1] if kind.setting else ""))
            self._levels.keep(
                _Kept(
                    role,
                    target.instrument,
                    target.channel,
                    None if value is None else float(value),
                    unit,
                    result.run,
                    blocking=not self._channels.keep_only(role),
                )
            )
            if value is None:
                self._levels.lose(role)
            else:
                self._levels.set_out(role, float(value))
        if unmatched:
            # a kept channel the loan cannot name: which channel it is on is not known, so no
            # lent role it might be is believed at zero
            log.warning("a run kept %s, which no lent channel has", sorted(unmatched))
            for role in loan.roles if only is None else only:
                if role not in matched:
                    self._lose_lent(role, None)

    def _lose_lent(self, role: str, why: Problem | None) -> None:
        """A lent role is not known to be at zero. Caller holds the lock."""
        self._levels.lose(role, why)

    def _note_safe(self, loan: _Lent, only: Collection[str] | None = None) -> None:
        """A run ended safe: each lent role (of `only`, if given) is at its safe state, the
        value of the last notice after the run asked `safe` if there was one, else zero.
        Caller holds the lock."""
        for role in loan.roles if only is None else only:
            if self._channels.target(role) is not None:
                self._levels.set_out(
                    role, loan.after_safe.get(role, self._channels.zero_of(role))
                )

    def _finish_loan(self, loan: _Lent) -> None:
        try:
            with self._lock:
                if self.loan is loan:
                    self.loan = None
                    self._resume()
        finally:
            with self._lock:
                lent, loan.lent_names = loan.lent_names, []
            try:
                if lent:
                    self._connections.instruments.release(lent)
            finally:
                self._notify.mark("roles", "zero", "ready")

    @staticmethod
    def _unsafe_names(loan: _Lent, texts: Iterable[Problem | str]) -> set[str]:
        """The lent instruments a not-safe run names (all of them when it names none): a
        problem names its `instrument`, a sentence starts with it or has it in parentheses."""
        names: set[str] = set()
        for text in texts:
            if isinstance(text, Problem):
                found = {text.facts.get("instrument")} & set(loan.instruments)
                names |= found or loan.instruments
                continue
            found = {
                name
                for name in loan.instruments
                if text == name
                or text.startswith(f"{name}:")
                or f"({name}:" in text
                or f"({name})" in text
            }
            names |= found or loan.instruments
        return names or set(loan.instruments)

    def _note_not_safe(
        self,
        loan: _Lent,
        texts: Iterable[Problem | str],
        only: Collection[str] | None = None,
    ) -> None:
        """A run ended not safe: say, as for an instrument lost with an output up, that
        its channels are not known to be at zero. The value shown is the last one the
        run's readings gave. `texts` name the instruments (`m: ...`, `gate (m:a): ...`);
        one that names none of the lent ones counts for all of them. `only` limits it to
        those roles. Caller holds the lock."""
        names = self._unsafe_names(loan, texts)
        for role in loan.roles if only is None else only:
            target = self._channels.target(role)
            if target is not None and target.instrument in names:
                self._levels.lose(role)

    def _on_run_notice(self, name: str, method: str, params: object) -> None:
        """`run.readings` of a lent instrument's driver: what the run set and read, shown
        like the bench's own. Anything else, anything malformed and the bench's own runs
        (`bench-N`) are ignored, and so is everything once the loan has ended."""
        if method != RunReadings.wire:
            return
        try:
            message = RunReadings.from_json(params)
        except ParameterError:
            return
        run, items = message.run, message.readings
        if not isinstance(run, str) or not run or run.startswith("bench-"):
            return
        changed = False
        with self._lock:
            loan = self.loan
            if loan is None or loan.done or name not in loan.instruments:
                return
            if run != loan.expected:  # not named yet, or another run's late notice
                return
            for item in items:
                changed = self._take_reading(loan, name, item) or changed
        if changed:
            self._notify.mark("roles", "readings", "zero", "ready")

    def _on_run_request(self, name: str, method: str) -> None:
        """A request goes to a lent instrument: from the run's `safe`, the notices that
        come are what the outputs were left at."""
        if method != Safe.wire:
            return
        with self._lock:
            loan = self.loan
            if loan is None or loan.done or name not in loan.instruments:
                return
            loan.asked_safe.add(name)
            for role in loan.roles:
                target = self._channels.target(role)
                if target is not None and target.instrument == name:
                    loan.after_safe.pop(role, None)

    def _take_reading(self, loan: _Lent, name: str, item: object) -> bool:
        """One binding's entry of a `run.readings` notice; True if it changed the view.

        The entry names the kind and the channel, not the binding: it goes to
        every lent role of `name` that is of that class on that channel."""
        if not isinstance(item, dict):
            return False
        cls, channel = item.get("kind"), item.get("channel")
        if not isinstance(cls, str):
            return False
        changed = False
        for role in loan.roles:
            target = self._channels.target(role)
            if (
                target is None
                or not target.usable
                or target.instrument != name
                or channel != target.channel
                or self._channels.role_info(role).kind != cls
            ):
                continue
            changed = self._show_reading(role, item, loan) or changed
        return changed

    def _show_reading(self, role: str, item: dict, loan: _Lent) -> bool:
        kind = self._channels.kind_for(role)
        age = item.get("age")
        age = float(age) if _number(age) is not None and age >= 0 else 0.0
        at = time.time() - age
        changed = False
        read = item.get("read")
        known = {quantity for quantity, _, _ in kind.readings}
        if isinstance(read, dict):
            for quantity, value in read.items():
                if quantity in known and (value is None or _number(value) is not None):
                    self._levels.add_reading(
                        role, quantity, None if value is None else float(value), at
                    )
                    changed = True
        sent = item.get("set")
        if isinstance(sent, dict) and kind.setting is not None:
            value = _number(sent.get(kind.setting[0]))
            if value is not None:
                self._levels.set_out(role, float(value))
                if self._channels.target(role).instrument in loan.asked_safe:
                    loan.after_safe[role] = float(value)
                changed = True
        return changed

    def check_lent_role(self, role: str) -> None:
        """Refuse "in-run" what touches a role on loan, or any role on a lent instrument."""
        loan = self.loan
        if loan is None:
            return
        target = self._channels.target(role)
        if role in loan.roles or (
            target is not None and target.instrument in loan.instruments
        ):
            raise Refused(Problem("in-run", {"name": role}))

    def check_lent(self, name: str | None) -> None:
        """Refuse "in-run" what touches instrument `name`; None means every instrument."""
        loan = self.loan
        if loan is not None and (name is None or name in loan.instruments):
            raise Refused(Problem("in-run", {"name": name}))
