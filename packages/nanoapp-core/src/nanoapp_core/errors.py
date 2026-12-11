"""The refusals of the core, in one family.

A `Refused` is something that was asked and not done, with a plain sentence as its message.
It may carry a stable `code` and a `detail` (plain data) that a window turns into words.
`BenchRefused` is the bench's (code and detail are its whole message), `RunRefused` a start
that did not begin (what is in the way), `StoppedBeforeStart` a Stop that came first.
This module imports nothing of the core but `runstate`, so every other module may import it.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from nanoapp_core.runstate import RunResult

__all__ = [
    "BenchRefused",
    "Blocker",
    "Refused",
    "RunRefused",
    "StoppedBeforeStart",
]


@dataclass(frozen=True)
class Blocker:
    """Why an experiment cannot start; the window turns the code into words.

    `detail` by code: run-active (experiment name, "" when the bench is lent and none is given),
    not-safe (role, channel), preparing (plugin), missing-role (role, kind), wrong-kind (role,
    kind wanted, kind bound; a fourth item, the methods the bound driver's kind lacks, when the
    kind is the right one), not-connected (role, instrument), limits-incomplete (role),
    no-limits (role), kept (role, channel, value, unit: a run left it on and this
    experiment does not use it; role is the bench's name for it, "sources[2]" in a list),
    output-not-zero (role, value), bench-busy (), wrong-shape (role, shape
    the experiment wants: the bench gave a channel for a list or a list for a single role),
    list-too-short (role, have, min), list-too-long (role, have, max). A list role's
    channels are named "role[i]" in the others; an optional role with no channel blocks
    nothing.
    """

    code: str
    detail: tuple = ()


class Refused(Exception):
    """A request that was not carried out; the message is one plain sentence.

    A refusal of a start (or of a step after it) carries a stable `code` and a `detail` tuple
    of its facts, so the app words it in its own language and the sentence stays for the
    command line and the logs. Where a `Blocker` says the same thing it has the same code and
    detail: wrong-shape (role, shape), list-too-short (role, have, min), list-too-long (role,
    have, max), missing-role (role, kind), wrong-kind (role, kind, bound kinds[, methods
    lacking]), kept (role, channel, value, unit), no-limits (channels). The others: borrowed (),
    instrument-in-run (instrument), instrument-missing (instrument), instrument-absent (label,
    instrument), instrument-not-connected (instrument, state, reason), instrument-refused-run
    (instrument, what it said), unknown-channel (role, channel, instrument, channels),
    role-driver (role, instrument, the lookup's facts), a plugin lookup's own code
    (plugin-unusable, no-plugin, no-entry, many-entries: its facts), parameter (what the check
    said), picks (fields), interrupted-unsafe (), still-unsafe (the first failure),
    experiment-refused (what the experiment said), a failed build's cause (lock-outdated,
    lock-missing, uv-missing, build-failed, build-timeout: what uv said), save-folder
    (project, why), save-record (why), save-inputs (folder, why), record-closed (),
    notes-not-written (), no-run ().

    `code` and `detail` are set where the refusal has a stable form (see `BenchRefused`).
    A start that failed after an instrument's run began carries how that run ended:
    `run_result` is its result (`safe`, `not_safe`), or None when the run was still being
    made safe when `start` gave up waiting, and then `not_safe_unknown` is True: the state
    of the instruments is not known.
    """

    run_result: RunResult | None = None
    not_safe_unknown: bool = False
    # a request whose picks do not fit: `{"field", "message"}`, each on the form's own field
    problems: tuple[Mapping, ...] = ()
    # a channel the bench keeps on that no role of the run uses: (role, channel, value, unit)
    kept: tuple = ()

    def __init__(self, message: str = "", code: str = "", detail: object = "") -> None:
        super().__init__(message)
        self.code = code
        self.detail = detail


class BenchRefused(Refused):
    """An action that cannot be done: `code` is a stable string, `detail` plain data."""

    def __init__(self, code: str, detail: object = None):
        super().__init__(
            code if detail in (None, "") else f"{code}: {detail}", code, detail
        )


class RunRefused(Refused):
    """A start that did not begin: `blockers` (what is in the way) and `problems` (parameter
    name -> (code, detail)), the same the form's `check` reports. Nothing was lent or held,
    or it was and has been given back."""

    problems: Mapping[str, tuple]  # a mapping here, not the picks' tuple

    def __init__(
        self,
        message: str,
        blockers: Iterable[Blocker] = (),
        problems: Mapping[str, tuple] | None = None,
    ) -> None:
        super().__init__(message)
        self.blockers = tuple(blockers)
        self.problems = dict(problems or {})


class StoppedBeforeStart(Refused):
    """A Stop came while `start` was still checking or connecting: nothing began, nothing is held."""
