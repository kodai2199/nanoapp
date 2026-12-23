"""Lending the instruments to a run, and pausing the live part while a run screen is open."""

import dataclasses
import logging
import sys
import threading
import time
import traceback
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence

from nanoapp_core import instrument_files
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import State
from nanoapp_core.live.parts import Part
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


log = logging.getLogger("nanoapp.core.live")


class _Lent:
    """A loan in progress: what is lent, and whether it has been given back."""

    def __init__(
        self, roles: Iterable[str], instruments: Iterable[str], scope: str | None = None
    ):
        self.roles = tuple(roles)
        self.scope = scope  # whose roles name the channels in the run's instruments
        self.instruments = frozenset(instruments)
        self.done = False
        self.expected: str | None = None  # the one run whose readings this loan takes
        self.unlisten: Callable[[], None] | None = None
        self.lent_names: list[
            str
        ] = []  # the names the instruments have lent out in `Instruments`, until the loan ends
        self.asked_safe: set[str] = set()  # lent instruments the run asked `safe` of
        self.after_safe: dict[
            str, float
        ] = {}  # role -> last value the run sent after that
        # what `lend` waits on until the instruments runs are over; the end sets it too
        self.waiting: threading.Event | None = None
        # the run's name for each lent channel (`sources[0]`) -> the instruments' (`sources[2]`)
        self.names: dict[str, str] = {}
        self.taken: dict[
            str, tuple[float | None, str]
        ] = {}  # channel text -> kept (value, unit)


class Loans(Part):
    """The loan to a run and the pause of the live part. It owns the loan, the pause flag and its event; the instrument threads ask it whether to stand down."""

    def __init__(self, lock: threading.RLock):
        self._lock = lock
        self.paused = False
        self.pause_event: threading.Event | None = None
        self.loan: _Lent | None = None

    def pause_live(self) -> threading.Event:
        """End the instruments runs and stop the readings, the instruments left connected.

        Refused "busy" while a walk or a zero goes on, "output-not-zero" while a
        channel the instruments set is not at zero, and "in-run" while the instruments are on
        loan. The event is set once no instruments run is open or being begun.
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
            if self._channels.away(role) and (
                role not in taking or self._channels.is_lost(role)
            ):
                raise Refused(
                    Problem(
                        "output-not-zero",
                        {"role": role, "value": self._channels.away_value(role)},
                    )
                )

    def _declare_pause(self, event: threading.Event) -> None:
        """From here no instruments run begins (`_rebind` looks again under the lock) and each
        agent ends its own; `event` is set when none is open. Caller holds the lock."""
        self.paused = True
        self.pause_event = event
        for agent in list(self._walks.agents.values()):
            agent.wake.set()
        self.check_paused()
        self._notify.mark("roles", "ready")

    def resume_live(self) -> None:
        """Begin the instruments runs again and go on with the readings; refused "in-run"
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

    def lend(
        self, roles: Iterable[str], *, scope: str | None = None, timeout: float = 10.0
    ) -> Loan:
        """Hand the connected instruments of `roles` to a run, and stop using them.

        The instruments' runs end, its readings stop and nothing of it begins again until
        `Loan.give_back` (or `reclaim`); the workers stay connected, so the run never
        connects. The gap a plain pause had (an agent already past its look at the pause
        beginning a run after it was declared) is closed in `_rebind`. Refused: "closed",
        "lent" (a loan is out), "not-bound" (a role), "not-connected" (its instrument),
        "busy" and "output-not-zero" (as `pause_live`; "busy" "paused" while paused),
        "busy" with the instrument when a connect, disconnect or replace of a lent
        instrument is wanted or under way (the check and the loan are one step under the
        lock, so none can be queued between), and "timeout" when the instruments' runs did not
        end within `timeout` seconds (the instruments then goes on as if nothing had happened).
        Anything else that goes wrong after the loan is declared (an interrupt in the
        wait included) undoes it before it propagates: a loan is never left abandoned.

        From the declare to the end of the loan the instruments mark the lent instruments as lent in
        `Instruments` (no idle check talks to a lent driver) and releases them once.
        While lent, the actions that touch a lent instrument or role are refused
        "in-run", `search` too (a scan may disturb a bus a run measures on). The whole
        instruments are quiet: the readings of the instruments not lent stay stopped too. The
        run's readings (`run.readings` notices of runs that are not the instruments' own)
        fill the same `RoleView` fields.

        `Runner._recover` reconnecting a lost borrowed instrument to bring it safe stays
        as it is: it is the safe path, the one place a run connects, and the instruments'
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
            if not asked and scope is None:  # a run of no role lends nothing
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
            loan = _Lent(asked, {bound[role].instrument for role in asked}, scope)
            loan.taken = {bound[role].text: taking[role] for role in taking}
            loan.waiting = event
            self._lend_instruments(loan)
            try:
                self.loan = loan
                self._channels.refresh()
                self._channels.drop_readings()  # the run's come in their place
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
                    self._loan_instruments(loan),
                    self._connections.instruments,
                    frozenset(
                        role for role in loan.roles if self._channels.is_accepted(role)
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
            found = self._channels.kept_for(role)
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
            entry, _, _ = self._connections.lookup(self._connections.file[name].driver)
            if entry is not None and entry.simulated:
                found.add(name)
        return frozenset(found)

    def _loan_instruments(self, loan: _Lent) -> instrument_files.InstrumentSet:
        """The instruments of the lent roles: the limits `_bindings` would send them, except for a
        role whose limits are invalid or incomplete and not accepted (none, so the runner then
        refuses it), and an accepted one keeps the valid limits the user did set. Caller holds
        the lock."""
        limits = {name: {} for name in loan.instruments}
        roles: dict[str, str | list[str]] = {}
        listed: dict[str, list[str]] = {}
        for role in loan.roles:
            saved = self._channels.entry(role)
            info = self._channels.role_info(role)
            state = self._viewing.limits_state(info)[1]
            kept = self._channels.limits_as(role)
            if state == "incomplete":
                if self._channels.is_accepted(role):
                    kept = {
                        key: value
                        for key, value in kept.items()
                        if not _limit_error(key, value)
                    }
                else:
                    kept = {}
            name, _, channel = str(saved.channel).partition(":")
            limits.get(name, {}).setdefault(channel or None, {}).update(kept)
            use = next((u for u in info.uses if u[0] == loan.scope), None)
            use = use or (info.uses[0] if info.uses else (None, role, None))
            if use[2] is None:
                roles[use[1]] = str(saved.channel)
                loan.names[use[1]] = role
            else:  # a list role: its channels back into the list, in order
                listed.setdefault(use[1], []).append(role)
        for name, items in listed.items():
            roles[name] = []
            for role in items:
                loan.names[f"{name}[{len(roles[name])}]"] = role
                roles[name].append(str(self._channels.entry(role).channel))
        instruments = {
            name: dataclasses.replace(
                item,
                limits=limits[name].get(None, {}),
                channel_limits={k: v for k, v in limits[name].items() if k is not None},
            )
            for name, item in self._connections.file.items()
            if name in loan.instruments
        }
        return instrument_files.compose(instruments, roles).instruments

    def reclaim(self, reason: str = "") -> bool:
        """Take the loan back without its borrower; False when nothing is lent or the loan
        had already ended (a `give_back` won the race and recorded the ending, not this call).

        For a borrower that never returns. The caller must first have ended the
        borrower's run or killed its experiment worker: the instruments start reading and
        setting again at once. Every lent role is recorded not safe ("was in a run that
        did not end", with `reason` and the last value the readings gave, if any), the
        instruments resume, the loan's later `give_back` does nothing. `close()` then works as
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
        cleared, the instruments resumed, the instruments released, in that order."""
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
        """What the instruments believe of the lent outputs once the loan is over. A failure
        here is logged and marks every lent role not safe: the safe side."""
        try:
            with self._lock:
                if reclaimed is not None:
                    why = "was in a run that did not end"
                    for role in loan.roles:
                        self._channels.lose(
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
                        self._channels.lose(role, None)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            with self._lock:
                for role in loan.roles:
                    self._channels.lose(role, None)

    def _note_kept(
        self, loan: _Lent, result: RunResult, only: Collection[str] | None = None
    ) -> None:
        """A run that began ended: its lent channels are kept again only if its `safe`
        reply said so, else clear. A run not safe for some instruments still leaves the
        channels of the others kept. `only` limits it to those roles. Caller holds the lock."""
        # a run not safe: only the instruments it did not name are properly kept
        lost = set() if result.safe else self._unsafe_names(loan, result.not_safe)
        for role in loan.roles if only is None else only:
            target = self._channels.target(role)
            if target is not None and target.instrument in lost:  # listed as such
                self._channels.drop_kept(role)
            else:
                self._settle_kept(loan, role)
        matched, unmatched = set(), []
        for binding, item in (getattr(result, "kept", None) or {}).items():
            role = loan.names.get(binding)  # the run's name: not the instruments'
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
            self._channels.keep(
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
                self._channels.lose(role)
            else:
                self._channels.set_out(role, float(value))
        if unmatched:
            # a kept channel the loan cannot name: which channel it is on is not known, so no
            # lent role it might be is believed at zero
            log.warning("a run kept %s, which no lent channel has", sorted(unmatched))
            for role in loan.roles if only is None else only:
                if role not in matched:
                    self._channels.lose(role, None)

    def _settle_kept(self, loan: _Lent, role: str) -> None:
        """A keep from before ends only if the run is known to have brought its channel to
        zero; else it stays, at the value the run is known to have left. Caller holds the lock."""
        zero = self._channels.zero_of(role)
        if self._left_at(loan, role) == zero:
            self._channels.drop_kept(role)
        elif (kept := self._channels.kept_for(role)) is not None:
            out = self._channels.out_of(role)
            if out not in (None, zero):
                self._channels.keep(dataclasses.replace(kept, value=out))
            elif kept.value is not None:
                self._channels.set_out(role, kept.value)

    def _left_at(self, loan: _Lent, role: str) -> float | None:
        """What a run that ended safe is known to have left on `role`: the last value it
        sent after `safe` was asked, else zero if its kind walks there itself (a kind
        with a `safe` of its own may only put things back), else None: not known."""
        kind = self._channels.kind_for(role)
        walks = (
            kind.setting and kind.level and "zero" in kind.at_end and kind.safe is None
        )
        return loan.after_safe.get(role, kind.zero if walks else None)

    def _note_safe(self, loan: _Lent, only: Collection[str] | None = None) -> None:
        """A run ended safe: each lent role (of `only`, if given) is where `_left_at`
        says; when it cannot say, what the app knew stands. Caller holds the lock."""
        for role in loan.roles if only is None else only:
            if self._channels.target(role) is not None:
                value = self._left_at(loan, role)
                if value is not None:
                    self._channels.set_out(role, value)

    def _finish_loan(self, loan: _Lent) -> None:
        try:
            with self._lock:
                if self.loan is loan:
                    self.loan = None
                    try:  # the run's own scope ends with its loan, however it ended
                        if loan.scope and loan.scope.endswith("#run"):
                            self._channels.release_scope(loan.scope)
                    finally:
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
                self._channels.lose(role)

    def _on_run_notice(self, name: str, method: str, params: object) -> None:
        """`run.readings` of a lent instrument's driver: what the run set and read, shown
        like the instruments' own. Anything else, anything malformed and the instruments' own runs
        (`instruments-N`) are ignored, and so is everything once the loan has ended."""
        if method != RunReadings.wire:
            return
        try:
            message = RunReadings.from_json(params)
        except ParameterError:
            return
        run, items = message.run, message.readings
        if not isinstance(run, str) or not run or run.startswith("instruments-"):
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
                    self._channels.add_reading(
                        role, quantity, None if value is None else float(value), at
                    )
                    changed = True
        sent = item.get("set")
        if isinstance(sent, dict) and kind.setting is not None:
            value = _number(sent.get(kind.setting[0]))
            if value is not None:
                self._channels.set_out(role, float(value))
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
