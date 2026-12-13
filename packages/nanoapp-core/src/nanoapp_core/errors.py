"""The refusals of the core, in one family.

A `Refused` is something that was asked and not done. When the refusal has a stable form it
carries a `Problem` (a code and named facts, worded by the catalog in `problems.toml`), and
its English sentence is the exception's message, for the command line and the logs.
`RunRefused` is a start that did not begin (what is in the way), `StoppedBeforeStart` a
Stop that came first.
This module imports nothing of the core but `problems` and `runstate`, so every other module
may import it.
"""

from collections.abc import Iterable, Mapping

from nanoapp_sdk.problem import Problem

from nanoapp_core.problems import sentence
from nanoapp_core.runstate import RunResult

__all__ = [
    "ProblemError",
    "ProblemValueError",
    "Refused",
    "RunRefused",
    "StoppedBeforeStart",
]


class ProblemError(Exception):
    """An exception that says why in a `Problem`; its English sentence is the message."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(sentence(problem))
        self.problem = problem


class ProblemValueError(ProblemError, ValueError):
    """A `ValueError` that says why in a `Problem`: a value or a column that cannot be used."""


class Refused(Exception):
    """A request that was not carried out; the message is one plain sentence.

    `Refused(problem)` says it with the catalog's sentence and keeps the `problem` for a
    window to word in its own language; `Refused("a sentence")` has no stable form
    (`problem` is None). A start that failed after an instrument's run began carries how
    that run ended: `run_result` is its result (`safe`, `not_safe`), or None when the run
    was still being made safe when `start` gave up waiting, and then `not_safe_unknown` is
    True: the state of the instruments is not known.
    """

    run_result: RunResult | None = None
    not_safe_unknown: bool = False
    # a request whose picks do not fit: `{"field", "message"}`, each on the form's own field
    problems: tuple[Mapping, ...] = ()

    def __init__(self, what: str | Problem = "") -> None:
        problem = what if isinstance(what, Problem) else None
        super().__init__(sentence(problem) if problem else what)
        self.problem = problem


class RunRefused(Refused):
    """A start that did not begin: `blockers` (what is in the way) and `problems` (parameter
    name -> its problem), the same the form's `check` reports. Nothing was lent,
    or it was and has been given back."""

    problems: Mapping[str, Problem]  # a mapping here, not the picks' tuple

    def __init__(
        self,
        message: str,
        blockers: Iterable[Problem] = (),
        problems: Mapping[str, Problem] | None = None,
    ) -> None:
        super().__init__(message)
        self.blockers = tuple(blockers)
        self.problems = dict(problems or {})


class StoppedBeforeStart(Refused):
    """A Stop came while `start` was still checking or connecting: nothing began, nothing is lent."""
