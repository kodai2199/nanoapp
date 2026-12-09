"""The state machine of one run. Plain code: no process, no thread of its own, no I/O."""

from __future__ import annotations

import enum
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path


class RunState(enum.Enum):
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    MAKING_SAFE = "making safe"
    DONE = "done"
    ABORTED = "aborted"
    FAILED = "failed"


FINAL = frozenset({RunState.DONE, RunState.ABORTED, RunState.FAILED})

_LIVE = (RunState.STARTING, RunState.RUNNING, RunState.PAUSED, RunState.STOPPING)
_OUTCOMES = {
    "done": RunState.DONE,
    "aborted": RunState.ABORTED,
    "failed": RunState.FAILED,
}


class IllegalTransition(Exception):
    """An action that the run's state does not allow."""


@dataclass(frozen=True)
class Change:
    """One change of state. ``old`` is None only for the change to STARTING."""

    run: str
    old: RunState | None
    new: RunState
    error: str | None = (
        None  # on the change to MAKING_SAFE and on the final one, if the body failed
    )
    safe: bool | None = None  # None until the final change
    not_safe: tuple[
        str, ...
    ] = ()  # on the final change: one text per instrument left unsafe


@dataclass(frozen=True)
class RunResult:
    run: str
    state: RunState
    error: str | None
    error_detail: Mapping | None
    safe: bool
    not_safe: tuple[str, ...]
    folder: Path | None = None  # the run folder, when the run was saved
    # binding -> {"value", "unit"}: channels the run left on (its `safe` reply's `kept`)
    kept: Mapping[str, Mapping] = field(default_factory=dict)
    started_kept: tuple[str, ...] = ()  # bindings the run took over already kept
    problems: tuple[
        Mapping, ...
    ] = ()  # {"field", "message"}: why the worker refused to start
    started: bool = True  # False: the experiment never ran, so no channel was touched
    safed: tuple[str, ...] = ()  # the instruments `safe` was asked of
    # binding -> "instrument:channel" ("instrument" for a whole instrument): what the run bound
    bound: Mapping[str, str] = field(default_factory=dict)


class RunMachine:
    """The state of one run. Methods may be called from any thread.

    One lock guards the state. Each change is queued under it and handed to
    ``on_change`` in the order it happened, outside the lock, by one thread at a
    time. So a callback may call back into the machine, and a call made from
    inside a callback has its change delivered after the current one.
    """

    def __init__(self, run: str, on_change: Callable[[Change], None]) -> None:
        self._run = run
        self._on_change = on_change
        self._lock = threading.Lock()
        self._queue: deque[Change] = deque()
        self._delivering = False
        self._state = RunState.STARTING
        self._stop_requested = False
        self._result = RunState.FAILED  # the final state, once the body has ended
        self._error: str | None = None
        with self._lock:
            self._queue.append(Change(run, None, RunState.STARTING))
        self._deliver()

    @property
    def state(self) -> RunState:
        with self._lock:
            return self._state

    @property
    def result(self) -> RunState:
        """The state the run will end in (FAILED until the body has ended): DONE, ABORTED
        (the user stopped it, even if the process then crashed) or FAILED."""
        with self._lock:
            return self._result

    @property
    def stop_requested(self) -> bool:
        with self._lock:
            return self._stop_requested

    def started(self) -> None:
        """The worker is up: STARTING -> RUNNING. A no-op if Stop came first."""
        with self._lock:
            if self._state is RunState.STOPPING:
                return
            self._require("start", RunState.STARTING)
            self._move(RunState.RUNNING)
        self._deliver()

    def pause(self) -> None:
        with self._lock:
            self._require("pause", RunState.RUNNING)
            self._move(RunState.PAUSED)
        self._deliver()

    def resume(self) -> None:
        with self._lock:
            self._require("resume", RunState.PAUSED)
            self._move(RunState.RUNNING)
        self._deliver()

    def stop(self) -> bool:
        """Ask the run to end. True if this call made the change; False in any other state."""
        with self._lock:
            if self._state not in (
                RunState.STARTING,
                RunState.RUNNING,
                RunState.PAUSED,
            ):
                return False
            self._stop_requested = True
            self._move(RunState.STOPPING)
        self._deliver()
        return True

    def body_ended(self, outcome: str, error: str | None = None) -> None:
        """The experiment's function is over: "done", "aborted", "failed" or "crashed"."""
        if outcome != "crashed" and outcome not in _OUTCOMES:
            raise ValueError(f"unknown outcome: {outcome!r}")
        with self._lock:
            self._require("end the body", *_LIVE)
            if outcome == "crashed":
                self._result = (
                    RunState.ABORTED if self._stop_requested else RunState.FAILED
                )
            else:
                self._result = _OUTCOMES[outcome]
            self._error = error
            self._move(RunState.MAKING_SAFE, error=error)
        self._deliver()

    def made_safe(self, not_safe: Sequence[str] = ()) -> None:
        """The instruments have been dealt with. Any that could not be made safe force FAILED."""
        with self._lock:
            self._require("make safe", RunState.MAKING_SAFE)
            if not_safe:
                self._move(
                    RunState.FAILED,
                    error=self._error,
                    safe=False,
                    not_safe=tuple(not_safe),
                )
            else:
                self._move(self._result, error=self._error, safe=True)
        self._deliver()

    def _require(self, action: str, *allowed: RunState) -> None:
        if self._state not in allowed:
            raise IllegalTransition(
                f"{self._run}: cannot {action} while {self._state.value}"
            )

    def _move(self, new: RunState, **fields) -> None:
        """Change the state and queue the change. Call with the lock held."""
        self._queue.append(Change(self._run, self._state, new, **fields))
        self._state = new

    def _deliver(self) -> None:
        """Hand the queued changes to the callback, in order, one thread at a time."""
        with self._lock:
            if self._delivering:
                return  # the thread that is delivering will reach ours
            self._delivering = True
        try:
            while True:
                with self._lock:
                    if not self._queue:
                        self._delivering = False
                        return
                    change = self._queue.popleft()
                self._on_change(change)
        except BaseException:
            with self._lock:
                self._delivering = False
            raise
