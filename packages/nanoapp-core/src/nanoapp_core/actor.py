"""The actor: one inbox, one thread, the pure machine of `runstate` moved one event at a time.

Callers `send` an event (never blocks, safe in a `finally`), `ask` one that wants an answer (the
refusal is raised in the caller's thread), read `snapshot()` (one reference, replaced whole, so no
lock is needed) or `wait` for a condition. The actor thread applies `transition`, swaps the state,
and hands the effects, in order, to the `Effectors`: those that block never run on the actor thread.
All the threads of the machinery are named `nanoapp-*` and `threads()` lists them for a leak check.
"""

from __future__ import annotations

import enum
import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import replace

from nanoapp_core.errors import Refused
from nanoapp_core.runstate import (
    Denied,
    Effect,
    Event,
    Park,
    Reply,
    Wait,
    holds,
    transition,
)
from nanoapp_sdk.problem import Problem

__all__ = ["Actor", "Effectors", "Lane", "LaneEffectors", "Ticket"]

_log = logging.getLogger(__name__)
_POLL = (
    0.1  # how often a waiting caller looks whether the actor's thread is still there
)


class Ticket:
    """What a caller waits on for the answer to one event."""

    def __init__(self) -> None:
        self._done = threading.Event()
        self.value: object = None

    def set(self, value: object) -> None:
        self.value = value
        self._done.set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)


class Effectors:
    """What carries out the effects of a transition. `run` must not block: the actor calls it.

    This one only answers tickets; a real one hands the rest to threads of its own."""

    def run(self, effect: Effect) -> None:
        if isinstance(effect, Reply):
            effect.ticket.set(effect.value)  # type: ignore[attr-defined]

    def close(self, timeout: float | None = None) -> bool:
        """Finish what was handed over and end the threads; True when they have ended."""
        return True

    def threads(self) -> list[threading.Thread]:
        return []

    def lanes(self) -> list[threading.Thread]:
        """The threads the actor must never wait on: a lane that waited on the actor would
        keep it from answering (`threads` also lists threads that only report events)."""
        return []


class LaneEffectors(Effectors):
    """Effects carried out in order on one thread of their own (a lane): a slow one delays the ones
    behind it, never the actor. `handle` does the work; an error in it is logged and the lane goes on.

    A `Reply` goes through the lane too, so a caller that asked is answered only after the effects
    that came before the answer (a notice delivered, a signal sent) were carried out."""

    def __init__(self, name: str) -> None:
        self._effects: queue.SimpleQueue[Effect | None] = queue.SimpleQueue()
        self._thread = threading.Thread(
            target=self._loop, name=f"nanoapp-{name}", daemon=True
        )
        self._thread.start()

    def run(self, effect: Effect) -> None:
        self._effects.put(effect)

    def handle(self, effect: Effect) -> None:
        """Carry out one effect other than `Reply`."""

    def close(self, timeout: float | None = None) -> bool:
        self._effects.put(None)
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout)
        return not self._thread.is_alive()

    def threads(self) -> list[threading.Thread]:
        return [self._thread] if self._thread.is_alive() else []

    def lanes(self) -> list[threading.Thread]:
        return [self._thread]

    def _loop(self) -> None:
        while True:
            effect = self._effects.get()
            if effect is None:
                return
            try:
                if isinstance(effect, Reply):
                    effect.ticket.set(effect.value)  # type: ignore[attr-defined]
                else:
                    self.handle(effect)
            except Exception:
                _log.exception("effect %s failed", type(effect).__name__)


class Lane:
    """One thread and one queue of jobs: what is put runs in order, one at a time.

    The owner of something that must be touched by one thread only (a record on disk, the
    callbacks of a listener) hands its jobs to a lane instead of guarding it with a lock. A
    slow job delays the ones behind it, never the thread that put them."""

    def __init__(self, name: str) -> None:
        self._jobs: queue.SimpleQueue[Callable[[], None] | None] = queue.SimpleQueue()
        self._closed = False
        self._thread = threading.Thread(
            target=self._loop, name=f"nanoapp-{name}", daemon=True
        )
        self._thread.start()

    def on_lane(self) -> bool:
        return threading.current_thread() is self._thread

    @property
    def closed(self) -> bool:
        """`close` was called: what is put now is dropped."""
        return self._closed

    def put(self, job: Callable[[], None]) -> None:
        """Queue `job`. Never blocks. After `close` it is dropped. An error in a job is
        logged and the lane goes on."""
        if not self._closed:
            self._jobs.put(job)

    def call(self, function: Callable[..., object], *args: object) -> object:
        """Run `function` on the lane, after every job put before it, and wait for it:
        its value, or its error raised here. Inline when already on the lane, or when the
        lane has ended (a late caller)."""
        if self.on_lane() or not self._thread.is_alive():
            return function(*args)
        done = threading.Event()
        outcome: list[tuple[bool, object]] = []

        def job() -> None:
            try:
                outcome.append((True, function(*args)))
            except BaseException as exc:
                outcome.append((False, exc))
            finally:
                done.set()

        self._jobs.put(job)
        while not done.wait(_POLL):
            if not self._thread.is_alive() and not done.is_set():
                return function(*args)  # closed behind the job: it will never run
        ok, value = outcome[0]
        if not ok:
            raise value  # type: ignore[misc]
        return value

    def close(self, timeout: float | None = None) -> bool:
        """Run what was put before, then end the thread; True once it has ended."""
        self._closed = True
        self._jobs.put(None)
        if not self.on_lane():
            self._thread.join(timeout)
        return not self._thread.is_alive()

    def threads(self) -> list[threading.Thread]:
        return [self._thread] if self._thread.is_alive() else []

    def _loop(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            try:
                job()
            except Exception:
                _log.exception("a job of %s failed", self._thread.name)


class _Cancel:
    """A caller gave up waiting: forget its ticket."""

    def __init__(self, ticket: Ticket) -> None:
        self.ticket = ticket


class Actor[S]:
    """One machine (the run's or the queue's), one thread. `effectors` carries out what each transition asks."""

    def __init__(
        self,
        machine: S,
        effectors: Effectors | None = None,
        name: str = "actor",
        *,
        step: Callable = transition,  # what applies an event: the run's, or the queue's
        holds: Callable = holds,  # what says a `Wait` is met, of the same machine
    ) -> None:
        self._state = machine
        self._effectors = effectors if effectors is not None else Effectors()
        self._step = step
        self._holds = holds
        self._inbox: queue.SimpleQueue[Event | _Cancel | None] = queue.SimpleQueue()
        self._waiting: list[
            tuple[enum.Enum, Ticket]
        ] = []  # only the actor thread touches it
        self._closed = False
        self._thread = threading.Thread(
            target=self._loop, name=f"nanoapp-{name}", daemon=True
        )
        self._thread.start()

    # callers

    def send(self, event: Event) -> None:
        """Put the event in the inbox. Never blocks. After `close` it is dropped."""
        if not self._closed:
            self._inbox.put(event)

    def ask(self, event: Event, timeout: float | None = None) -> object:
        """Send the event with a ticket and wait for the answer. A `Denied` answer is raised as
        `Refused` here, in the caller's thread; an error of the transition is raised as it came.
        A Ctrl+C while waiting does not send the event again: the wait goes on and the interrupt is
        raised once the answer is in."""
        self._not_inside()
        if self._closed:
            raise Refused(Problem("closed"))
        ticket = Ticket()
        self.send(replace(event, ticket=ticket))  # type: ignore[type-var]
        interrupted: KeyboardInterrupt | None = None
        while True:
            try:
                answered = self._answered(ticket, timeout)
                break
            except KeyboardInterrupt as exc:
                interrupted = exc
        if not answered:
            if not self._thread.is_alive():  # closed after the event reached the inbox
                raise Refused(Problem("closed"))
            raise TimeoutError(f"no answer to {type(event).__name__}")
        value = ticket.value
        if isinstance(value, Denied):  # a refusal is raised first: an interrupt that
            raise Refused(value.problem)  # follows means the event was applied
        if isinstance(value, BaseException):
            raise value
        if interrupted is not None:
            raise interrupted
        return value

    @property
    def effectors(self) -> Effectors:
        """What carries out the effects: whoever shares the actor hands it its own runs."""
        return self._effectors

    def snapshot(self) -> S:
        """The state now: a value that is never changed afterwards."""
        return self._state

    def wait(self, cond: enum.Enum, timeout: float | None = None) -> bool:
        """True once `holds(cond)`; False if `timeout` ran out or the actor closed first."""
        self._not_inside()
        ticket = Ticket()
        self._inbox.put(Wait(cond, ticket))
        if not self._answered(ticket, timeout):
            self._inbox.put(_Cancel(ticket))
        return ticket.value is True

    def _answered(self, ticket: Ticket, timeout: float | None) -> bool:
        """Wait for `ticket`; False when `timeout` ran out, or the actor's thread ended first
        (a caller whose event reached the inbox after the thread's last read is never answered)."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            step = _POLL
            if deadline is not None:
                step = min(step, max(0.0, deadline - time.monotonic()))
            if ticket.wait(step):
                return True
            if not self._thread.is_alive():
                return ticket.wait(0)
            if deadline is not None and time.monotonic() >= deadline:
                return False

    def close(self, timeout: float | None = None) -> bool:
        """Apply what is in the inbox, end the actor thread and the effectors' threads. True when
        none is left."""
        self._not_inside()
        self._closed = True
        self._inbox.put(None)
        self._thread.join(timeout)
        return self._effectors.close(timeout) and not self._thread.is_alive()

    def threads(self) -> list[threading.Thread]:
        """The threads of the machinery that are alive."""
        found = [self._thread] if self._thread.is_alive() else []
        return found + self._effectors.threads()

    # the thread

    def inside(self) -> bool:
        """True on a thread the actor depends on (its own, or a lane of its effectors)."""
        return threading.current_thread() in [self._thread, *self._effectors.lanes()]

    def preview(self, event: Event) -> object:
        """What the actor would answer `event` now, from the snapshot: `Refused` is raised
        for a refusal. The state may change before the event is applied."""
        marker = Ticket()
        _, effects = self._step(self._state, replace(event, ticket=marker))  # type: ignore[type-var]
        for effect in effects:
            if isinstance(effect, Reply) and effect.ticket is marker:  # type: ignore[attr-defined]
                value = effect.value  # type: ignore[attr-defined]
                if isinstance(value, Denied):
                    raise Refused(value.problem)
                return value
        return None

    def tell(self, event: Event) -> object:
        """`ask`, except on a thread the actor depends on, where waiting would deadlock:
        there the event is sent and the answer is the `preview`'s."""
        if not self.inside():
            return self.ask(event)
        answer = self.preview(event)
        self.send(event)
        return answer

    def _not_inside(self) -> None:
        if self.inside():
            raise RuntimeError("the actor's own threads cannot wait on the actor")

    def _loop(self) -> None:
        while True:
            item = self._inbox.get()
            if item is None:
                break
            if isinstance(item, _Cancel):
                self._waiting = [w for w in self._waiting if w[1] is not item.ticket]
                continue
            self._apply(item)
        for _, ticket in self._waiting:
            ticket.set(False)
        self._waiting = []

    def _apply(self, event: Event) -> None:
        try:
            state, effects = self._step(self._state, event)
        except Exception as exc:
            _log.exception("%s was not applied", type(event).__name__)
            ticket = getattr(event, "ticket", None)
            if ticket is not None:
                failure = RuntimeError(f"{type(event).__name__} failed: {exc!r}")
                failure.__cause__ = exc
                ticket.set(failure)
            return
        self._state = state
        for effect in effects:
            if isinstance(effect, Park):
                self._waiting.append((effect.cond, effect.ticket))
                continue
            try:
                self._effectors.run(effect)
            except Exception:
                _log.exception("effect %s was not handed over", type(effect).__name__)
        still = []
        for cond, ticket in self._waiting:
            if self._holds(cond, state):
                ticket.set(True)
            else:
                still.append((cond, ticket))
        self._waiting = still
