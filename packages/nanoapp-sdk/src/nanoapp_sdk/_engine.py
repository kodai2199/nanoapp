"""Runs one experiment to its end and leaves its instruments safe.

One set of code for the dev mode (one process) and, in M2, the worker.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RunError:
    """Why a run failed, pointing at the author's own code."""

    type: str  # the exception's class name
    message: str
    file: str  # the innermost file of the traceback that is not part of the SDK
    line: int
    traceback: str

    def __str__(self) -> str:
        return f"{self.type}: {self.message} ({self.file}, line {self.line})"


@dataclass
class Result:
    """How a run ended."""

    state: str = "done"  # "done", "aborted" or "failed"
    points: list = field(default_factory=list)
    log: list = field(default_factory=list)
    error: RunError | None = None
    progress: tuple | None = None  # the last (done, total) reported


def bind(spec, roles: dict, limits: dict | None):
    """Check the bindings and limits of a run before it starts; return what ``execute`` needs.

    ``roles`` maps each role argument of the experiment to ``(driver instance, channel)``,
    or to the driver instance alone for a whole-instrument role or a one-channel driver.
    Refused with ``ParameterError``, naming the argument: a role argument left out, a name
    that is no role argument, an object that is not a ``@driver`` instance, a driver that
    does not play the role, an unknown channel (listing the real ones).

    ``limits`` is either one dict for every binding (``{"max_step": 1.0}``) or a dict of
    such dicts keyed by role argument. A limit name that no bound role understands, a
    value that is not a finite number, a negative value or a ``max_step`` of zero is
    refused with ``ParameterError``.
    """
    raise NotImplementedError


def execute(
    spec,
    params: dict | None,
    roles: dict,
    limits: dict | None,
    control,
    stop_after=None,
    on_event=None,
) -> Result:
    """Run ``spec.func`` on the calling thread and return the result.

    Before the run: ``check_values`` on ``params`` and ``bind``; their ``ParameterError``
    is raised to the caller and nothing has been sent to any instrument.

    The run: the function receives the ``Run`` and, by name, one port per role argument
    and one value per parameter. A port accepts the role's methods with positional
    arguments only; each call is a checkpoint and then goes through ``Role.call``. An
    unknown method is an ``AttributeError`` naming the role and listing its methods.

    The ending: "aborted" if Stop was requested before the function ended (however it
    ended), "failed" with a ``RunError`` if it raised, else "done". Then the control is
    disarmed and ``Role.make_safe`` is called for every binding, each on its own: a
    failure there adds the log line ``safe state failed: <argument>: <message>`` and does
    not stop the others; a run that was "done" becomes "failed" with that error.

    ``on_event``, if given, is called as ``on_event(kind, payload)`` with kind
    "point", "progress" or "log" as each happens.
    """
    raise NotImplementedError
