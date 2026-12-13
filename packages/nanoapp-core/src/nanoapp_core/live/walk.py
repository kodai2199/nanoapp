"""The instrument threads and the walks: one thread per instrument runs its bench run, reads
its channels and takes every voltage to where it was asked, one step at a time."""

import itertools
import math
import sys
import threading
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING

from nanoapp_sdk.errors import LimitError
from nanoapp_sdk.kinds import MAX_STEPS, usable_level
from nanoapp_sdk.spec import KindSpec
from nanoapp_sdk.wire import Call, RunBegin, RunEnd

from nanoapp_core.bench import ProjectRole
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import InstrumentLost, State
from nanoapp_core.live.limits import (
    _beyond,
    _Invalid,
    _typed,
)
from nanoapp_core.live.records import _RoleInfo
from nanoapp_core.service import Service
from nanoapp_core.worker import said
from nanoapp_sdk.problem import Problem

if TYPE_CHECKING:
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.connections import Connections
    from nanoapp_core.live.levels import Levels
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.view import Viewing
    from nanoapp_core.live.zero import Zeroing


def _why(error: BaseException) -> Problem:
    """Why a step or a zero failed: the driver's words, the worker's, or the cause an
    instrument was lost for."""
    told = getattr(error, "message", None)
    if told:  # the driver's own words: the app labels them as the plugin's
        return Problem("driver-said", {"detail": told})
    if isinstance(error, InstrumentLost):
        return error.reason or Problem("not-connected", {"instrument": error.name})
    return said(error)


class _BeyondBound(LimitError):
    """A zero finds the channel past its bound: the SDK's bounded setter would refuse
    every step, so the core sends none and leaves it to the worker's `safe`."""


class _Walk:
    """A voltage on its way somewhere, one step at a time.

    `limits` are the limits in force when it began: nothing changes them under it.
    """

    def __init__(
        self,
        target: float,
        state: str,
        limits: Mapping[str, float],
        zero: bool = False,
        takes_over: bool = False,
    ):
        self.target = target
        self.state = state  # "walking" | "stopping"
        self.limits = dict(limits)
        self.zero = zero  # a part of "outputs to zero"
        # a hand set on a kept channel: the keep ends at the walk's first real step, not
        # before (a first step that fails keeps it)
        self.takes_over = takes_over
        self.plan: list | None = None  # [start, delta, steps, done]


class _Agent:
    """One instrument's thread: its bench run, its readings, its walks."""

    def __init__(self, name: str):
        self.name = name  # the name in the bench's files
        self.iname = name  # the name `Instruments` knows it by
        self.lock = (
            threading.RLock()
        )  # one unit of work, or one change of the instrument
        self.plock = threading.Lock()  # the walks and flags other threads set
        self.wake = threading.Event()
        self.want = False  # the instrument should be connected
        self.ops = 0  # connect, disconnect and replace operations queued or running (the bench's lock)
        self.stop = False
        self.dead = False
        self.thread: Service | None = None
        self.run_id: str | None = None
        self.signature: tuple | None = None
        self.failed: tuple | None = None  # a signature the driver refused
        self.bindings: dict[str, dict] = {}
        self.last_set: dict[str, float] = {}  # what this run knows of each channel
        self.due: dict[str, float] = {}  # earliest clock time of a role's next set
        self.walks: dict[str, _Walk] = {}
        self.zero_requested = False
        self.zero_active = False
        self.zero_failed: dict[str, str] = {}
        self.beyond: set[str] = set()  # roles a zero found past their bound
        self.tick = False
        self.walk_errors: dict[str, Problem] = {}
        self.run_error: tuple[str, Problem] | None = None
        self.broken: Problem | None = None  # the thread met an unexpected error
        self.beginning = (
            False  # a bench run is being begun (guarded by the bench's lock)
        )
        self.ready = threading.Event()  # `Instruments` has the instrument
        self.ready.set()


class Walks:
    """The agents (one thread per instrument), the walks they run and what times them: the clock, the wait between readings and the numbers of the bench's runs. It owns that state; the other parts reach an agent through it."""

    def __init__(self, lock: threading.RLock, read_every, clock, wait):
        self._lock = lock
        self.read_every = read_every
        self.clock = clock
        self.wait = wait or (lambda event, seconds: event.wait(seconds))
        self.agents: dict[str, _Agent] = {}
        self.seam: Callable[[str, str], None] | None = None  # tests: hold an agent
        self.run_numbers = itertools.count(1)
        self.threads: list[Service] = []

    def wire(
        self,
        *,
        channels: "Channels",
        connections: "Connections",
        levels: "Levels",
        life: "Lifecycle",
        loans: "Loans",
        notify: "Notifier",
        viewing: "Viewing",
        zeroing: "Zeroing",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._channels = channels
        self._connections = connections
        self._levels = levels
        self._life = life
        self._loans = loans
        self._notify = notify
        self._viewing = viewing
        self._zeroing = zeroing

    def rename_agent(self, name: str, text: str) -> _Agent:
        """The instrument `name` is now called `text`: its agent follows, one more
        operation counted on it. Caller holds the lock."""
        agent = self.agents.pop(name)
        agent.name = text
        self.agents[text] = agent
        agent.ops += 1
        return agent

    def forget_errors(self, role: str) -> None:
        """Drop what the agents remember went wrong on the channels of the list `role`
        (their numbers just changed). Caller holds the lock."""
        for agent in self.agents.values():
            with agent.plock:
                for table in (agent.walk_errors, agent.zero_failed):
                    for key in [k for k in table if k.startswith(f"{role}[")]:
                        del table[key]

    def stand_down(self) -> list[_Agent]:
        """No agent wants its instrument connected any more; returns the agents."""
        agents = list(self.agents.values())
        for agent in agents:
            agent.want = False
        return agents

    def end_agents(self, agents: list[_Agent], within: float) -> None:
        """Tell the agents to end and wait up to `within` seconds for their threads."""
        for agent in agents:
            agent.stop = True
            agent.wake.set()
        until = time.monotonic() + within
        for agent in agents:
            if agent.thread is not None:
                agent.thread.join(max(0.0, until - time.monotonic()))

    def all_threads(self, agents: list[_Agent]) -> list[Service]:
        """The threads started by hand besides the agents' own, and the agents' own."""
        with self._lock:
            threads = list(self.threads)
        threads += [a.thread for a in agents if a.thread is not None]
        return threads

    def take_agent(self, name: str) -> _Agent:
        """Take the agent of `name` out of the bench. Caller holds the lock."""
        return self.agents.pop(name)

    # The agent record is written only here. The other parts name what happened and
    # these methods set the fields. Each says which lock it needs; none takes `_lock`,
    # and `plock` is taken inside `_lock`, never the other way.

    def mark_unready(self, agent: _Agent) -> None:
        """`Instruments` has not got this instrument yet (one of its name is still
        being ended): its first connection waits for `mark_ready`. No lock needed."""
        agent.ready.clear()

    def mark_ready(self, agent: _Agent) -> None:
        """`Instruments` has the instrument, or gave up on it: connections may go on."""
        agent.ready.set()

    def count_op(self, agent: _Agent) -> None:
        """One more operation is queued on the agent; `spawn_op(counted=True)` follows.
        Caller holds the lock."""
        agent.ops += 1

    def wish_connected(self, agent: _Agent) -> None:
        """The instrument should be connected. No lock needed."""
        agent.want = True

    def wish_not_connected(self, agent: _Agent) -> None:
        """The instrument should not be connected. Takes no lock (a caller may hold the
        bench's)."""
        agent.want = False

    def mark_dead(self, agent: _Agent) -> None:
        """The instrument is removed: the agent's thread ends and nothing connects it
        again. Caller holds the agent's `lock`."""
        agent.stop = agent.dead = True

    def instrument_renamed(self, agent: _Agent, name: str) -> None:
        """`Instruments` knows the instrument by `name` now. Caller holds the agent's
        `lock`."""
        agent.iname = name

    def clear_broken(self, agent: _Agent) -> None:
        """Forget that the thread met an unexpected error: a new try. Caller holds the
        lock."""
        agent.broken = None

    def request_zero(self, agent: _Agent) -> None:
        """A zero is asked of the agent: its walks and their errors are dropped. Takes
        `plock`."""
        with agent.plock:
            agent.walks.clear()
            agent.walk_errors.clear()
            agent.zero_requested = True

    def zero_started(self, agent: _Agent) -> None:
        """The agent's thread begins the zero it was asked. Takes `plock` for the request
        only; the agent's own thread sets the rest."""
        with agent.plock:
            agent.zero_requested = False
        agent.zero_active = True
        agent.zero_failed = {}
        agent.beyond = set()

    def add_zero_walks(self, agent: _Agent, walks: dict[str, _Walk]) -> bool:
        """The walks to zero join the agent's; True when it has none at all. Takes
        `plock`."""
        with agent.plock:
            agent.walks.update(walks)
            return not agent.walks

    def zero_ended(self, agent: _Agent) -> dict[str, str]:
        """Every walk to zero is over: the zero is no longer active; returns what it
        recorded as failed. The agent's own thread calls it, without `plock`."""
        failed = dict(agent.zero_failed)
        agent.zero_active = False
        agent.zero_failed = {}
        return failed

    def zero_cut_short(self, agent: _Agent) -> tuple[bool, dict[str, str]]:
        """The zero will never reach the instrument: forget what was asked and the
        walks; returns whether a zero was asked, and what it recorded as failed. Takes
        `plock`."""
        with agent.plock:
            asked = agent.zero_requested or agent.zero_active
            agent.zero_requested = False
            failed = dict(agent.zero_failed)
            agent.zero_failed = {}
            agent.walks.clear()
        return asked, failed

    def zero_inactive(self, agent: _Agent) -> None:
        """No zero is active on the agent. The agent's own thread calls it, without
        `plock`."""
        agent.zero_active = False

    def level_known(self, agent: _Agent, role: str, level: float) -> None:
        """The run knows `role` is at `level`. The agent's own thread calls it, without
        `plock`."""
        agent.last_set[role] = level

    def set_due_in(self, agent: _Agent, role: str, delay: float) -> None:
        """The next set of `role` is due `delay` seconds from now. The agent's own thread
        calls it, without `plock`."""
        agent.due[role] = self.clock() + delay

    def clear_walk_error(self, agent: _Agent, role: str) -> None:
        """`role` has no problem to report. Takes `plock`."""
        with agent.plock:
            agent.walk_errors.pop(role, None)

    def spawn(self, name: str, target: Callable, *args: object) -> None:
        thread = Service(target, *args, name=f"livebench-{name}")
        with self._lock:
            self.threads = [t for t in self.threads if t.alive]
            self.threads.append(thread)
        thread.start()

    def spawn_op(
        self, agent: _Agent, target: Callable, *args: object, counted: bool = False
    ) -> None:
        """Run `target(*args)` in a thread, counted in `agent.ops` while it is queued or
        runs (`lend` refuses an instrument with one). `counted`: the caller, under the lock,
        already added it."""
        if not counted:
            with self._lock:
                agent.ops += 1
        try:
            self.spawn(agent.name, self._counted, agent, target, *args)
        except BaseException:
            with self._lock:
                agent.ops -= 1
            raise

    def _counted(self, agent: _Agent, target: Callable, *args: object) -> None:
        try:
            target(*args)
        finally:
            with self._lock:
                agent.ops -= 1

    def start_agent(self, name: str) -> _Agent:
        agent = _Agent(name)
        thread = Service(self._agent_main, agent, name=f"livebench-agent-{name}")
        agent.thread = thread
        with self._lock:
            self.agents[name] = agent
        thread.start()
        return agent

    def _agent_main(self, agent: _Agent) -> None:
        try:
            while not agent.stop:
                agent.wake.clear()
                try:
                    delay = self._tend(agent)
                except Exception as error:
                    if agent.stop:
                        break
                    self._crashed(agent, error)
                    delay = None
                if agent.stop:
                    break
                if delay is None:
                    woken = self.wait(agent.wake, self.read_every)
                    agent.tick = not woken
                elif delay > 0:
                    self.wait(agent.wake, delay)
        finally:
            try:
                with agent.lock:
                    self.drop_run(agent, polite=True)
                    self._zeroing.finish_early(agent)
            except Exception:
                pass

    def _crashed(self, a: _Agent, error: Exception) -> None:
        """An unexpected error in an instrument's thread: log it, show it, go on.

        The instrument shows as not responding until `connect` tries it again.
        """
        traceback.print_exception(error, file=sys.stderr)
        with self._lock:
            a.broken = Problem(
                "unexpected", {"type": type(error).__name__, "detail": str(error)}
            )
            self._connections.note_lost(a.name)
        with a.plock:
            a.walks.clear()
        try:
            self.drop_run(a, polite=False)
        except Exception:
            pass
        try:
            self._zeroing.finish_early(a)
        except Exception:
            pass
        self._notify.mark("instruments", "problems", "roles", "ready", "zero")

    def _tend(self, a: _Agent) -> float | None:
        """Do the next thing this instrument needs; the delay before the next, or None."""
        with a.lock:
            if a.stop:
                return None
            if a.broken is not None or self.status_state(a) is not State.CONNECTED:
                self._lose(a)
                return None
            if self._loans.paused:
                self.drop_run(a, polite=True)
                if self._loans.loan is None:  # on loan, the run's readings are shown
                    self._clear_readings(a)
                self._loans.check_paused()
                return None
            wanted = self._channels.bindings(a.name)
            signature = self._channels.signature(wanted)
            if signature != (a.signature or ()) and signature != a.failed:
                self._rebind(a, wanted, signature)
                return 0.0
            if a.zero_requested:
                self._zeroing.begin(a)
                return 0.0
            delay = None
            if a.walks or a.zero_active:
                delay = self._walk_round(a)
            if a.tick and a.run_id is not None:
                a.tick = False
                self._read_all(a)
            return delay

    def status_state(self, a: _Agent) -> State:
        try:
            return self._connections.instruments.status(a.iname).state
        except KeyError:
            return State.NOT_CONNECTED

    def _lose(self, a: _Agent) -> None:
        """The instrument is not there: nothing runs on it; a zero asked of it ends."""
        self.drop_run(a, polite=False)
        with a.plock:
            a.walks.clear()
        self._clear_readings(a)
        self._zeroing.finish_early(a)
        self._loans.check_paused()

    def _clear_readings(self, a: _Agent) -> None:
        with self._lock:
            roles = [r for r in self._levels.reading_roles() if self._on(r, a)]
            for role in roles:
                self._levels.drop_readings([role])
        if roles:
            self._notify.mark("readings")

    def _on(self, role: str, a: _Agent) -> bool:
        target = self._channels.target(role)
        return target is not None and target.instrument == a.name

    def call(self, a: _Agent, role: str, method: str, *args: object) -> object:
        reply = self._connections.instruments.ask(
            a.iname, Call(run=a.run_id, name=role, method=method, args=list(args))
        )
        return reply.get("value") if isinstance(reply, dict) else reply

    def _rebind(self, a: _Agent, wanted: dict[str, dict], signature: tuple) -> None:
        """The bench run no longer matches the bindings: end it and begin the right one.

        Outputs are not touched; a channel that stays keeps what the run knows of it.
        """
        keep = {}
        for role, old in a.bindings.items():
            now = wanted.get(role)
            if now is not None and now["channel"] == old["channel"]:
                if role in a.last_set:
                    keep[role] = a.last_set[role]
            else:
                a.due.pop(role, None)
        for role in list(a.due):
            if role not in wanted:
                del a.due[role]
        with a.plock:
            for role in list(a.walks):
                if role not in wanted:
                    del a.walks[role]
                else:
                    a.walks[role].plan = None  # start again from where the run is
        self.drop_run(a, polite=True)
        a.failed = None
        a.run_error = None
        if not wanted:
            self._notify.mark("roles", "ready", "problems")
            return
        run_id = f"bench-{next(self.run_numbers)}"
        if self.seam is not None:
            self.seam("before", a.name)
        with self._lock:
            # `_tend` looked at the pause some time ago: look again, and from here on
            # `beginning` tells `_check_paused` that a run is on its way.
            paused = self._loans.paused
            a.beginning = not paused
        if paused:
            if self.seam is not None:
                self.seam("bench-paused", a.name)
            self._loans.check_paused()
            return
        try:
            lent = False
            try:
                self._connections.instruments.lend([a.iname])
                lent = True
                self._connections.instruments.ask(
                    a.iname, RunBegin(run=run_id, bindings=list(wanted.values()))
                )
            except Exception as error:
                if lent:
                    try:
                        self._connections.instruments.release([a.iname])
                    except KeyError:
                        pass
                a.failed = signature
                a.run_error = (a.name, _why(error))
                self._notify.mark("problems", "roles", "ready")
                return
            if self.seam is not None:
                self.seam("begun", a.name)
            a.run_id, a.signature, a.bindings = run_id, signature, wanted
            a.last_set.update(keep)
            a.tick = True
            self._notify.mark("roles", "ready")
        finally:
            with self._lock:
                a.beginning = False
            self._loans.check_paused()

    def drop_run(self, a: _Agent, *, polite: bool) -> None:
        if a.run_id is None:
            return
        if polite:
            try:
                self._connections.instruments.ask(a.iname, RunEnd(run=a.run_id))
            except Exception:
                pass
        try:
            self._connections.instruments.release([a.iname])
        except KeyError:
            pass
        a.run_id = None
        a.signature = None
        a.bindings = {}
        a.last_set.clear()

    def _read_all(self, a: _Agent, besides: Sequence[str] = ()) -> None:
        try:
            for role in list(a.bindings):
                if role not in besides:
                    self._read_role(a, role)
        except InstrumentLost:
            self._clear_readings(a)

    def _read_role(self, a: _Agent, role: str) -> None:
        binding = a.bindings[role]
        kind = self._channels.kind_for(role, binding["kind"])
        values: dict[str, tuple[float | None, float]] = {}
        for name, _, method in kind.readings:
            try:
                value = self.call(a, role, method)
                number = float(value) if isinstance(value, int | float) else None
            except InstrumentLost:
                raise
            except Exception:
                number = None
            values[name] = (number, time.time())
        with self._lock:
            target = self._channels.target(role)
            if (
                target is None
                or not target.usable
                or target.instrument != a.name
                or target.channel != binding["channel"]
                or self._loans.paused
            ):
                return  # the role moved, or the bench paused, while it answered
            self._levels.set_readings(role, values)
        self._notify.mark("readings")

    def walking(self, role: str) -> bool:
        """The role has a walk (by hand, stopping or zeroing) in progress."""
        target = self._channels.target(role)
        agent = self.agents.get(target.instrument) if target else None
        if agent is None:
            return False
        with agent.plock:
            return role in agent.walks

    def steps_left(self, a: _Agent, role: str, walk: _Walk) -> int:
        """Steps a walk has still to send. Before its first step, from the last voltage the
        bench set (zero if it set none); a channel whose voltage is unknown counts one."""
        if walk.plan is not None:
            _, delta, steps, done = walk.plan
            return 0 if delta == 0 and done == 0 else steps - done
        start = a.last_set.get(role, self._levels.out_of(role))
        if start is None:
            return 1
        delta = walk.target - start
        if delta == 0:
            return 0
        largest = walk.limits.get("max_step")
        if not largest:
            return 1
        return max(1, math.ceil(abs(delta) / largest - 1e-9))

    def walk_left(self, a: _Agent, role: str, walk: _Walk, now: float) -> float:
        """Seconds a walk has still to run, at most: the wait for its next step, then one
        delay for each step after it."""
        left = self.steps_left(a, role, walk)
        if left == 0:
            return 0.0
        delay = float(walk.limits.get("step_delay") or 0.0)
        return max(0.0, a.due.get(role, 0.0) - now) + (left - 1) * delay

    def _walk_round(self, a: _Agent) -> float | None:
        """One step of every walk that is due; the delay before the next one is."""
        now = self.clock()
        with a.plock:
            current = list(a.walks.items())
        sent = False
        delay: float | None = None
        for role, walk in current:
            due = a.due.get(role, 0.0)
            if due > now:
                left = due - now
                delay = left if delay is None else min(delay, left)
                continue
            more = self._advance(a, role, walk)
            sent = True
            with a.plock:
                if a.walks.get(role) is walk and not more:
                    del a.walks[role]
            if more:
                left = max(0.0, a.due.get(role, 0.0) - self.clock())
                delay = left if delay is None else min(delay, left)
        if sent:
            self._notify.mark("roles", "ready")
            with a.plock:
                moving = list(a.walks)
            self._read_all(a, besides=moving)
        with a.plock:
            left_over = bool(a.walks)
        if left_over:
            return delay if delay is not None else 0.0
        if a.zero_active:
            # `safe` may send a set of its own: it waits for the step delay as well
            wait = max([a.due.get(role, 0.0) for role in a.bindings] or [0.0])
            wait -= self.clock()
            if wait > 0:
                return wait
            self._zeroing.end(a)
            return 0.0
        return None

    def _advance(self, a: _Agent, role: str, walk: _Walk) -> bool:
        """Send the walk's next step; True while more steps are left."""
        binding = a.bindings.get(role)
        if binding is None:
            return False
        kind = self._channels.kind_for(role, binding["kind"])
        try:
            return self._step(a, role, walk, kind)
        except Exception as error:
            reason = _why(error)
            with a.plock:
                a.walk_errors[role] = reason
                if isinstance(error, _BeyondBound):
                    a.beyond.add(role)
                if walk.zero or a.zero_active:
                    a.zero_failed.setdefault(role, reason)
            self._notify.mark("problems")
            return False

    def _step(self, a: _Agent, role: str, walk: _Walk, kind: KindSpec) -> bool:
        setting, _, method = kind.setting
        limits = walk.limits
        if walk.plan is None:
            start = a.last_set.get(role)
            read = start is None
            if read:
                if kind.level is None:
                    raise RuntimeError(f"{kind.name} declares no level to start from")
                # a walk to zero goes down wherever the channel is; any other keeps the bound
                bound = None if walk.state == "stopping" else limits.get(kind.bound)
                words = dict(
                    who=f"{kind.level}() ",
                    unit=kind.setting[1],
                    name=setting,
                    bound=kind.bound or "",
                )
                try:
                    raw = self.call(a, role, kind.level)
                    start = usable_level(raw, bound, **words)
                    if walk.zero:
                        try:
                            usable_level(raw, limits.get(kind.bound), **words)
                        except LimitError as past:
                            raise _BeyondBound(*past.args) from None
                except LimitError as error:
                    self._lose_unknown(a, role, error)  # nothing sent: level unknown
                    raise
            delta = walk.target - start
            largest = limits.get("max_step")
            steps = 1
            if largest:
                ratio = abs(delta) / largest - 1e-9
                if not ratio <= MAX_STEPS:  # never shortened into a jump
                    error = LimitError(
                        f"from {start} to {walk.target} {kind.setting[1]} with max_step "
                        f"{largest} takes more than the {MAX_STEPS} steps allowed"
                    )
                    if read:
                        self._lose_unknown(a, role, error)
                    raise error
                steps = max(1, math.ceil(ratio))
            walk.plan = [start, delta, steps, 0]
        start, delta, steps, done = walk.plan
        if delta == 0 and done == 0:  # already there: nothing to send
            a.last_set[role] = walk.target
            self._levels.set_out(role, walk.target)
            if walk.takes_over or walk.target == self._channels.zero_of(role):
                self._levels.clear_kept(role)
            return False
        done += 1
        value = walk.target if done == steps else start + delta * done / steps
        try:
            self.call(a, role, method, value)
        except Exception as error:
            # the instrument may have applied it before the reply failed: the level is
            # not known, as for a channel lost
            self._lose_unknown(a, role, error)
            raise
        a.last_set[role] = value
        a.due[role] = self.clock() + float(limits.get("step_delay") or 0.0)
        walk.plan[3] = done
        self._levels.set_out(role, value)
        if walk.takes_over or (
            done == steps and walk.target == self._channels.zero_of(role)
        ):
            walk.takes_over = False
            self._levels.clear_kept(
                role
            )  # the bench owns the value now, or it is at zero
        self._read_role(a, role)
        return done < steps

    def _lose_unknown(self, a: _Agent, role: str, error: Exception) -> None:
        """A set raised: the channel's level is not known, so it is not safe and is not
        believed where it was. A zero that reaches it clears it (`_set_out`)."""
        with self._lock:
            self._levels.lose_unknown(role, _why(error))
        a.last_set.pop(role, None)
        self._notify.mark("roles", "zero", "ready")

    def set(self, role: str, text: str) -> None:
        """Walk the role's channel to a voltage, under its limits; returns at once."""
        with self._lock:
            self._life.check_open()
            info = self._channels.role_info(role)
            self._loans.check_lent_role(role)
            why = self.why_not_set(info)
            if why is not None:
                raise Refused(why)
            try:
                value = _typed(text)
            except _Invalid as error:
                raise Refused(error.problem) from None
            limits = (self._channels.entry(role) or ProjectRole()).limits
            largest = _beyond(self._channels.kind_for(info.name), limits, value)
            if largest is not None:
                raise Refused(Problem("beyond-limit", {"value": largest}))
            agent = self.agents[self._channels.target(role).instrument]
            with (
                agent.plock
            ):  # under the bench's lock: a zero or a rebind cannot slip in
                agent.walks[role] = _Walk(value, "walking", limits, takes_over=True)
                agent.walk_errors.pop(role, None)
        agent.wake.set()
        self._notify.mark("roles", "problems")

    def stop(self, role: str) -> None:
        """Bring the channel back to zero: a walk ends and walks back; a channel the
        bench left away from zero is walked there; otherwise nothing is done."""
        with self._lock:
            self._life.check_open()
            self._channels.role_info(role)
            self._loans.check_lent_role(role)
            if self._zeroing.running or self._loans.paused:
                raise Refused(Problem("busy", {"name": role}))
            target = self._channels.target(role)
            if target is None or not target.usable:
                return
            agent = self.agents.get(target.instrument)
            if agent is None:
                return
            with agent.plock:
                current = agent.walks.get(role)
                if current is not None:
                    agent.walks[role] = _Walk(
                        self._channels.zero_of(role), "stopping", current.limits
                    )
                    acted = True
                else:
                    acted = False
            if not acted:
                if not self._levels.away(
                    role
                ):  # a level not known is away: walked back
                    if self._levels.out_of(role) is not None:
                        self._levels.clear_kept(
                            role
                        )  # already at zero: nothing to walk
                    return
                if self._connections.state_of(target.instrument) is not State.CONNECTED:
                    raise Refused(
                        Problem("not-connected", {"instrument": target.instrument})
                    )
                limits = (self._channels.entry(role) or ProjectRole()).limits
                with agent.plock:
                    agent.walks[role] = _Walk(
                        self._channels.zero_of(role), "stopping", limits
                    )
        agent.wake.set()
        self._notify.mark("roles")

    def check_still(self, role: str) -> None:
        """The role may be changed: nothing walks it and nothing zeroes."""
        if self._zeroing.running:
            raise Refused(Problem("zeroing"))
        if self.walking(role):
            raise Refused(Problem("busy", {"name": role}))

    def why_not_set(self, info: _RoleInfo) -> Problem | None:
        """Why the role cannot be set to a voltage now, or None."""
        kind = self._channels.kind_for(info.name)
        if kind.setting is None:
            return Problem("no-setting", {"role": info.name})
        target = self._channels.target(info.name)
        if target is None or not target.usable:
            return Problem("not-bound", {"role": info.name})
        if self._zeroing.running or self._loans.paused:
            return Problem("busy", {"name": info.name})
        if self._connections.state_of(target.instrument) is not State.CONNECTED:
            return Problem("not-connected", {"instrument": target.instrument})
        limits, state = self._viewing.limits_state(info)
        if any(limit.error for limit in limits):
            return Problem("no-limits", {"role": info.name})
        if state in ("none", "incomplete") and not self._levels.is_accepted(info.name):
            return Problem("no-limits", {"role": info.name})
        return None
