"""The instrument threads and the walks: one thread per instrument runs its instruments run, reads
its channels and takes every voltage to where it was asked, one step at a time."""

import math
import contextlib
import itertools
import sys
import threading
import time
import traceback
from collections.abc import Callable, Mapping, Sequence

from nanoapp_sdk.errors import LimitError
from nanoapp_sdk.kinds import BeyondBound, Stepper, pace, paced_by, usable_level
from nanoapp_sdk.spec import KindSpec
from nanoapp_sdk.wire import Call, RunBegin, RunEnd

from nanoapp_core.errors import Refused
from nanoapp_core.instruments import InstrumentLost, State
from nanoapp_core.live.parts import Part
from nanoapp_core.live.limits import (
    _beyond,
    _Invalid,
    _typed,
)
from nanoapp_core.live.records import _Entry, _RoleInfo
from nanoapp_core.service import Service
from nanoapp_core.worker import said
from nanoapp_sdk.problem import Problem


def _why(error: BaseException) -> Problem:
    """Why a step or a zero failed: the driver's words, the worker's, or the cause an
    instrument was lost for."""
    if isinstance(error, BeyondBound | Refused) and getattr(error, "problem", None):
        return error.problem  # the core's own words
    told = getattr(error, "message", None)
    if told:  # the driver's own words: the app labels them as the plugin's
        return Problem("driver-said", {"detail": told})
    if isinstance(error, InstrumentLost):
        return error.reason or Problem("not-connected", {"instrument": error.name})
    return said(error)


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
        self.stood_in = False  # it began at a delay stood in: that may be corrected
        self.state = state  # "walking" | "stopping"
        self.limits = dict(limits)
        self.zero = zero  # a part of "outputs to zero"
        # a hand set on a kept channel: the keep ends at the walk's first real step, not
        # before (a first step that fails keeps it)
        self.takes_over = takes_over
        self.plan: list | None = None  # [start, delta, steps, done]
        self.held: dict[str, float] | None = None  # `limits` before a slower pace


class _Agent:
    """One instrument's thread: its instruments run, its readings, its walks."""

    def __init__(self, name: str):
        self.name = name  # the name in the instruments' files
        self.iname = name  # the name `Instruments` knows it by
        self.lock = (
            threading.RLock()
        )  # one unit of work, or one change of the instrument
        self.plock = threading.Lock()  # the walks and flags other threads set
        self.wake = threading.Event()
        self.want = False  # the instrument should be connected
        self.ops = 0  # connect, disconnect and replace operations queued or running (the instruments' lock)
        # disconnects and address changes queued or running: no output is raised meanwhile
        self.parting = 0
        self.stop = False
        self.dead = False
        self.thread: Service | None = None
        self.run_id: str | None = None
        self.signature: tuple | None = None
        # `(signature, link)` the driver refused: of that link only, not of the next one
        self.failed: tuple | None = None
        self.retry = False  # ... because the run before had not ended there yet
        self.link = 0  # how many times it has connected (the instruments' lock)
        self.bindings: dict[str, dict] = {}
        self.last_set: dict[str, float] = {}  # what this run knows of each channel
        self.stood_in: set[str] = set()  # roles this run was given a delay in place of
        self.due: dict[str, float] = {}  # earliest clock time of a role's next set
        self.slower: dict[str, float] = {}  # what a slower pace another app saved added
        self.walks: dict[str, _Walk] = {}
        self.asked: dict[
            str, _Walk
        ] = {}  # the last walk asked of each role, ended or not
        self.zero_requested = False
        self.zero_active = False
        self.zero_failed: dict[str, str] = {}
        self.beyond: set[str] = set()  # roles a zero found past their bound
        self.tick = False
        self.walk_errors: dict[str, Problem] = {}
        self.run_error: tuple[str, Problem] | None = None
        self.broken: Problem | None = None  # the thread met an unexpected error
        self.sending: str | None = None  # the role a set is on the way to (plock)
        self.beginning = False  # a set of instruments run is being begun (guarded by the instruments' lock)
        self.answered = False  # it has connected at the address it has now
        self.vanished = False  # it stopped answering and has not connected since
        self.ready = threading.Event()  # `Instruments` has the instrument
        self.ready.set()


class Walks(Part):
    """The agents (one thread per instrument), the walks they run and what times them: the clock, the wait between readings and the numbers of the instruments' runs. It owns that state; the other parts reach an agent through it."""

    def __init__(self, lock: threading.RLock, read_every, clock, wait):
        self._lock = lock
        self.read_every = read_every
        self.clock = clock
        self.wait = wait or (lambda event, seconds: event.wait(seconds))
        self.agents: dict[str, _Agent] = {}
        self.seam: Callable[[str, str], None] | None = None  # tests: hold an agent
        self.run_numbers = itertools.count(1)
        self.threads: list[Service] = []

    def rename_agent(self, name: str, text: str) -> _Agent:
        """The instrument `name` is now called `text`: its agent follows, one more
        operation counted on it. Caller holds the lock."""
        agent = self.agents.pop(name)
        agent.name = text
        with agent.plock:  # what was asked of its channels is still asked
            agent.asked = {
                f"{text}:{role.partition(':')[2]}" if ":" in role else role: walk
                for role, walk in agent.asked.items()
            }
        self.agents[text] = agent
        agent.ops += 1
        return agent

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
        instruments')."""
        agent.want = False

    def count_parting(self, agent: _Agent) -> None:
        """A disconnect or an address change is coming. Caller holds the lock."""
        agent.parting += 1

    def parted(self, agent: _Agent) -> None:
        with self._lock:
            agent.parting -= 1
        self._notify.mark("roles", "ready")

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
            for role in agent.walks:  # not on its way any more to what was asked
                agent.asked[role] = object()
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
        agent.slower.pop(role, None)

    def clear_walk_error(self, agent: _Agent, role: str) -> None:
        """`role` has no problem to report. Takes `plock`."""
        with agent.plock:
            agent.walk_errors.pop(role, None)

    def spawn(self, name: str, target: Callable, *args: object) -> None:
        thread = Service(target, *args, name=f"liveinstruments-{name}")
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
            agent.wake.set()  # a zero may wait for this operation to end

    def start_agent(self, name: str) -> _Agent:
        agent = _Agent(name)
        thread = Service(self._agent_main, agent, name=f"liveinstruments-agent-{name}")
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
            coming = self.coming(a)
            if a.broken is not None or self.status_state(a) is not State.CONNECTED:
                self._lose(a, coming)
                return None
            if self._loans.paused:
                self.drop_run(a, polite=True)
                if self._loans.loan is None:  # on loan, the run's readings are shown
                    self._clear_readings(a)
                self._loans.check_paused()
                return None
            wanted = self._channels.bindings(a.name)
            signature = self._channels.signature(wanted)
            again = a.tick and a.retry
            if signature != (a.signature or ()) and (
                again or (signature, a.link) != a.failed
            ):
                a.tick = False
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

    def gone(self, name: str) -> bool:
        """`name` cannot be read or set any more: not connected, lost, or going."""
        agent = self.agents.get(name)
        if agent is None or agent.parting:
            return True
        return self._connections.state_of(name) is not State.CONNECTED

    def status_state(self, a: _Agent) -> State:
        try:
            return self._connections.instruments.status(a.iname).state
        except KeyError:
            return State.NOT_CONNECTED

    def coming(self, a: _Agent) -> bool:
        """A connect of the instrument is queued or under way (never once it is connected).
        The operations are read first: one that ends has set its state before."""
        queued = a.ops > 0
        state = self.status_state(a)
        under_way = state in (State.CONNECTING, State.PREPARING)
        return under_way or (queued and state is not State.CONNECTED)

    def _lose(self, a: _Agent, coming: bool) -> None:
        """The instrument is not there: nothing runs on it. A zero asked of it ends, unless
        it is `coming` with something a zero acts on: then it waits, and is made as soon as
        the instrument connects."""
        self.drop_run(a, polite=False)
        with a.plock:
            a.walks.clear()
        self._clear_readings(a)
        waits = coming and a.broken is None and a.zero_requested
        if not (waits and self._channels.zeroed_on(a.name)):
            self._zeroing.finish_early(a)
        self._loans.check_paused()
        if a.run_error is not None:  # the link went: the refusal is no longer news
            a.failed = a.run_error = None
            self._notify.mark("problems", "roles", "ready")

    def _clear_readings(self, a: _Agent) -> None:
        with self._lock:
            roles = [r for r in self._channels.reading_roles() if self._on(r, a)]
            for role in roles:
                self._channels.drop_readings([role])
        if roles:
            self._notify.mark("readings")

    def _on(self, role: str, a: _Agent) -> bool:
        target = self._channels.target(role)
        return target is not None and target.instrument == a.name

    def call(self, a: _Agent, role: str, method: str, *args: object) -> object:
        reply = self._connections.instruments.ask(
            a.iname,
            Call(run=a.run_id, name=role, method=method, args=list(args)),
            # may walk to zero itself: no time limit while it moves
            quiet=self._zeroing.call_timeout(a) if method == "_look" else None,
        )
        return reply.get("value") if isinstance(reply, dict) else reply

    def _rebind(self, a: _Agent, wanted: dict[str, dict], signature: tuple) -> None:
        """The instruments run no longer matches the bindings: end it and begin the right one.

        Outputs are not touched; a channel that stays keeps what the run knows of it.
        """
        keep = {}
        for role, old in a.bindings.items():
            now = wanted.get(role)
            if now is not None and now["channel"] == old["channel"]:
                if now["kind"] == old["kind"] and role in a.last_set:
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
                    walk = a.walks[role]
                    walk.plan = None  # start again from where the run is
                    walk.stood_in |= role in a.stood_in
                    if walk.stood_in and not self._channels.stood_in(role):
                        self._retime(a, role, wanted[role]["limits"])
        self.drop_run(a, polite=True)
        a.failed = None
        a.retry = False
        a.run_error = None
        if not wanted:
            self._notify.mark("roles", "ready", "problems")
            return
        run_id = f"instruments-{next(self.run_numbers)}"
        if self.seam is not None:
            self.seam("before", a.name)
        with self._lock:
            # `_tend` looked at the pause some time ago: look again, and from here on
            # `beginning` tells `_check_paused` that a run is on its way.
            paused = self._loans.paused
            a.beginning = not paused
            link = a.link
        if paused:
            if self.seam is not None:
                self.seam("instruments-paused", a.name)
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
                a.failed = (signature, link)
                a.retry = getattr(error, "type", None) == "Busy"
                a.run_error = (a.name, _why(error))
                self._notify.mark("problems", "roles", "ready")
                return
            if self.seam is not None:
                self.seam("begun", a.name)
            a.run_id, a.signature, a.bindings = run_id, signature, wanted
            a.stood_in = {role for role in wanted if self._channels.stood_in(role)}
            a.last_set.update(keep)
            a.tick = True
            self._notify.mark("roles", "ready")
        finally:
            with self._lock:
                a.beginning = False
            self._loans.check_paused()

    def _retime(self, a: _Agent, role: str, limits: Mapping[str, float]) -> None:
        """A usable delay was typed for a walk that goes at one stood in: its next step
        comes that long after the last. Caller holds `a.plock`."""
        walk = a.walks[role]
        delay = limits.get("step_delay")
        if delay is None:
            return
        if role in a.due:
            a.due[role] += delay - pace(walk.limits)[1]
        walk.limits = {**walk.limits, "step_delay": delay}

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
                if number is not None and not math.isfinite(number):
                    number = None  # no sensor, over range: nothing was read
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
                return  # the role moved, or the instruments paused, while it answered
            self._channels.set_readings(role, values)
        self._notify.mark("readings")

    def asked(self, role: str) -> object:
        """The last set asked of the channel `role`, as `set` gave it: another one once anybody
        sets it again, or the instrument connects again. No scope needs to bind it."""
        name = self._connections.names().get(role.partition(":")[0].casefold())
        agent = self.agents.get(name) if name else None
        if agent is None:
            return None
        with agent.plock:
            return agent.asked.get(role), agent.link

    def on_stand_in(self, role: str) -> bool:
        """A walk of the role goes, begun at a delay stood in."""
        target = self._channels.target(role)
        agent = self.agents.get(target.instrument) if target else None
        if agent is None:
            return False
        with agent.plock:
            walk = agent.walks.get(role)
            return walk is not None and (walk.stood_in or role in agent.stood_in)

    def walking(self, role: str) -> bool:
        """The role has a walk (by hand, stopping or zeroing) in progress."""
        target = self._channels.target(role)
        agent = self.agents.get(target.instrument) if target else None
        if agent is None:
            return False
        with agent.plock:
            return role in agent.walks or role == agent.sending

    def steps_left(self, a: _Agent, role: str, walk: _Walk) -> int:
        """Steps a walk has still to send. Before its first step, from the last voltage the
        instruments set (zero if it set none); a channel whose voltage is unknown counts one."""
        if walk.plan is not None:
            plan = walk.plan
            return 0 if plan.delta == 0 and plan.done == 0 else plan.left
        start = a.last_set.get(role, self._channels.out_of(role))
        if start is None:
            return 1
        if walk.target == start:
            return 0
        try:
            return Stepper(start, walk.target, pace(walk.limits)[0]).left
        except LimitError:  # refused when it starts; one counts meanwhile
            return 1

    def walk_left(self, a: _Agent, role: str, walk: _Walk, now: float) -> float:
        """Seconds a walk has still to run, at most: the wait for its next step, then one
        delay for each step after it."""
        left = self.steps_left(a, role, walk)
        if left == 0:
            return 0.0
        delay = pace(walk.limits)[1]
        return max(0.0, a.due.get(role, 0.0) - now) + (left - 1) * delay

    def _walk_round(self, a: _Agent) -> float | None:
        """One step of every walk that is due; the delay before the next one is."""
        now = self.clock()
        if self._life.closing:  # it has a deadline: the pace held here
            for role, added in a.slower.items():
                a.due[role] = a.due.get(role, 0.0) - added
            a.slower.clear()
        with a.plock:
            current = list(a.walks.items())
        sent = False
        delay: float | None = None
        for role, walk in current:
            if walk.held is not None and self._life.closing:
                walk.limits, walk.held, walk.plan = walk.held, None, None
            due = a.due.get(role, 0.0)
            if due > now:
                left = due - now
                delay = left if delay is None else min(delay, left)
                continue
            with a.plock:
                # until the answer the output may be on, whatever happens to the walk
                a.sending = role
            try:
                more = self._advance(a, role, walk)
            finally:
                a.sending = None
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
        try:
            if binding is None:  # the new run of a re-bind was refused: say so
                raise Refused(Problem("no-run-begun"))
            kind = self._channels.kind_for(role, binding["kind"])
            return self._step(a, role, walk, kind)
        except Exception as error:
            reason = _why(error)
            with a.plock:
                if a.walks.get(role) is not walk:
                    return False  # a Stop or a zero took over: its own walk says how it went
                a.walk_errors[role] = reason
                a.asked[role] = object()  # it stops short of what was asked
                if isinstance(error, BeyondBound):
                    a.beyond.add(role)
                if walk.zero or a.zero_active:
                    a.zero_failed.setdefault(role, reason)
            self._notify.mark("problems")
            return False

    def _step(self, a: _Agent, role: str, walk: _Walk, kind: KindSpec) -> bool:
        setting, _, method = kind.setting
        limits = walk.limits
        if walk.plan is None:
            start = known = a.last_set.get(role)
            if known is None and kind.level is None:
                raise RuntimeError(f"{kind.name} declares no level to start from")
            if kind.level is not None:
                # read as a new run would; refused: nothing is lost
                to_zero = walk.target == self._channels.zero_of(role)
                value = self.call(a, role, "_look", to_zero)
                # Stop and a set to zero go down anyway: no bound holds them back
                down = to_zero and not walk.zero
                try:
                    start = usable_level(
                        value,
                        None if down else limits.get(kind.bound),
                        who=f"{kind.level}() ",
                        unit=kind.setting[1],
                        name=setting,
                        bound=kind.bound or "",
                    )
                except LimitError as error:  # nothing sent: level unknown
                    if isinstance(error, BeyondBound):
                        facts = {"value": float(value), "max": limits[kind.bound]}
                        if kind.zeroable:  # else Zero is no way out: it has none
                            facts["way"] = "zero"
                        error.problem = Problem(
                            "beyond-bound", {**facts, "unit": kind.setting[1]}
                        )
                    self.lose_unknown(a, role, _why(error))
                    raise
            # a slower pace another app saved is taken, but a close could not wait for it
            if walk.state == "stopping" and not self._life.closing:
                channel = a.bindings[role]["channel"]
                slower = self._connections.tightened(a.name, channel, limits)
                with contextlib.suppress(LimitError):  # too many steps: as held
                    Stepper(start, walk.target, pace(slower)[0])
                    walk.held, limits = walk.limits, slower
                    walk.limits = slower
            try:
                walk.plan = Stepper(
                    start,
                    walk.target,
                    pace(limits)[0],
                    limit=paced_by(limits),
                    unit=kind.setting[1],
                )
            except LimitError as error:  # never shortened into a jump
                if known is None:
                    self.lose_unknown(a, role, _why(error))
                raise
        with a.plock:
            if a.walks.get(role) is not walk:
                return False  # dropped since the round listed it, or while it looked
        plan = walk.plan
        believed = a.last_set.get(role, self._channels.out_of(role))
        sure = not self._channels.is_lost(role) and believed in (None, plan.start)
        # already there: send nothing. A set point is sent: a controller whose loop is off
        # answers the measured temperature, and the set switches the loop on
        if plan.delta == 0 and plan.done == 0 and sure and kind.zeroable:
            a.last_set[role] = walk.target
            self._channels.set_out(role, walk.target)
            if walk.takes_over or walk.target == self._channels.zero_of(role):
                self._channels.clear_kept(role)
            return False
        value = plan.next_level
        try:
            self.call(a, role, method, value)
        except Exception as error:
            # the instrument may have applied it before the reply failed: the level is
            # not known, as for a channel lost
            self.lose_unknown(a, role, _why(error))
            raise
        plan.advance()
        a.last_set[role] = value
        delay = pace(limits)[1]
        a.due[role] = self.clock() + delay
        a.slower[role] = delay - pace(walk.held)[1] if walk.held is not None else 0.0
        self._channels.set_out(role, value)
        if walk.takes_over or (
            not plan.left and walk.target == self._channels.zero_of(role)
        ):
            walk.takes_over = False
            self._channels.clear_kept(
                role
            )  # the instruments own the value now, or it is at zero
        self._read_role(a, role)
        return plan.left > 0

    def lose_unknown(self, a: _Agent, role: str, why: Problem) -> None:
        """A set or `safe` failed: the channel's level is not known, so it is not safe and is not
        believed where it was. A zero that reaches it clears it (`_set_out`)."""
        with self._lock:
            self._channels.lose_unknown(role, why)
        a.last_set.pop(role, None)
        self._notify.mark("roles", "zero", "ready")

    def set(
        self, role: str, text: str, vouch: Callable[[], None] | None = None
    ) -> object:
        """Walk the role's channel to a voltage, under its limits; returns at once, with what
        `asked` says until the next set. `vouch` is the caller's last word, under the
        instruments' lock, on the instrument about to be driven: it raises to refuse."""
        with self._lock:
            self._life.check_open()
            self._loans.check_lent(self._channels.channel_key(role).partition(":")[0])
            info = self._channels.hold(role)
            target = self._channels.target(role)
            if target is None or target.instrument is None:  # renamed or removed since
                name = role.partition(":")[0]
                raise Refused(Problem("not-found", {"what": "none", "name": name}))
            # the limits in the file now
            self._connections.reread(target.instrument)
            self._loans.check_lent_role(role)
            if vouch is not None:
                vouch()
            why = self.why_not_set(info)
            if why is not None:
                raise Refused(why)
            try:
                value = _typed(text)
            except _Invalid as error:
                raise Refused(error.problem) from None
            limits = (self._channels.entry(role) or _Entry()).limits
            largest = _beyond(self._channels.kind_for(info.name), limits, value)
            if largest is not None:
                raise Refused(Problem("beyond-limit", {"value": largest}))
            agent = self.agents[self._channels.target(role).instrument]
            with (
                agent.plock
            ):  # under the instruments' lock: a zero or a rebind cannot slip in
                walk = _Walk(value, "walking", limits, takes_over=True)
                agent.walks[role] = agent.asked[role] = walk
                asked = walk, agent.link
                agent.walk_errors.pop(role, None)
        agent.wake.set()
        self._notify.mark("roles", "problems")
        return asked

    def stop(self, role: str) -> None:
        """Bring the channel back to zero: a walk ends and walks back; a channel the
        instruments left away from zero is walked there; otherwise nothing is done. A set
        point has no zero (0 K is none): its walk ends where it is."""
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
                if current is not None and not self._channels.kind_for(role).zeroable:
                    del agent.walks[role]
                    agent.asked.pop(role, None)  # it goes there no more
                    acted = True
                elif current is not None:
                    agent.walks[role] = _Walk(
                        self._channels.zero_of(role),
                        "stopping",
                        current.limits if current.held is None else current.held,
                    )
                    acted = True
                else:
                    acted = False
            if not acted:
                if not self._channels.away(
                    role
                ):  # a level not known is away: walked back
                    if self._channels.out_of(role) is not None:
                        self._channels.clear_kept(
                            role
                        )  # already at zero: nothing to walk
                    return
                if self._connections.state_of(target.instrument) is not State.CONNECTED:
                    raise Refused(
                        Problem("not-connected", {"instrument": target.instrument})
                    )
                # as the instruments have them: the file may hold one they refuse
                given = self._channels.bindings(agent.name).get(role, {})
                with agent.plock:
                    agent.walks[role] = _Walk(
                        self._channels.zero_of(role),
                        "stopping",
                        given.get("limits", {}),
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
        # a disconnect on its way would leave the output where it is raised to
        agent = self.agents.get(target.instrument)
        leaving = agent is not None and (agent.parting or not agent.want)
        state = self._connections.state_of(target.instrument)
        if leaving or state is not State.CONNECTED:
            return Problem("not-connected", {"instrument": target.instrument})
        limits, state = self._viewing.limits_state(info)
        if any(limit.error for limit in limits):
            return Problem("no-limits", {"role": info.name})
        if state in ("none", "incomplete") and not self._channels.is_accepted(
            info.name
        ):
            return Problem("no-limits", {"role": info.name})
        return None
