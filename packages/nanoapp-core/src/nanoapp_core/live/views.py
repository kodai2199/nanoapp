"""The frozen views the bench shows its owner: what the window draws, read-only."""

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from nanoapp_core import bench, search
from nanoapp_core.instruments import Instruments

# what the owner sees


@dataclass(frozen=True)
class Reason:
    """One thing the bench still waits for: a code and the instrument or role it is about.

    "missing" names the role in `detail` and the instrument it lacks in `instrument`.
    """

    code: str
    detail: str = ""
    instrument: str = ""


@dataclass(frozen=True)
class Problem:
    """Something the user should know: a damaged file, two kinds for one role, ..."""

    code: str
    detail: tuple[str, ...] = ()


@dataclass(frozen=True)
class NotSafe:
    """A channel that is not known to be at zero. `reason` "lost" means its instrument
    was lost while the channel was not at zero; `value` is the last voltage set."""

    role: str
    channel: str
    reason: str
    value: float | None = None
    # the unit of the role's kind setting ("" when unknown); not part of the comparison
    unit: str = field(default="", compare=False)


@dataclass(frozen=True)
class ZeroView:
    """How the outputs-to-zero action stands, and the channels not known to be at zero."""

    state: str  # "idle" | "running" | "failed"
    not_safe: tuple[NotSafe, ...] = ()
    remaining_seconds: float | None = (
        None  # while "running": at most, from now to its end
    )


@dataclass(frozen=True)
class SearchView:
    """The instrument search: whether it runs, what it found and how each driver ended."""

    searching: bool
    found: tuple[search.Found, ...] = ()
    searched: tuple[search.Searched, ...] = ()


@dataclass(frozen=True)
class InstrumentView:
    """One instrument of this PC as the window shows it: its file entry and its live state."""

    name: str
    driver: str
    driver_name: str
    address: str
    simulated: bool
    state: str  # the text of the instrument's State
    reason: str | None
    identity: str | None
    channels: tuple[str, ...]
    in_use: bool
    problem: str | None
    needs: tuple[str, ...] = ()
    # channel -> the driver's kind names for it, in channel order
    channel_kinds: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # kind name -> the label its driver gives it (a text or a per-language map; None: none)
    kind_labels: tuple[tuple[str, str | dict | None], ...] = ()


@dataclass(frozen=True)
class Choice:
    """One thing a role could be bound to: a channel, or a whole instrument, and who has it."""

    value: str  # "smu1:a", or "smu1" for a role that takes a whole instrument
    instrument: str
    channel: str | None
    taken_by: str | None


@dataclass(frozen=True)
class LimitView:
    """One limit of a role (name, unit) and its value, None while unset."""

    name: str
    unit: str
    value: float | None
    error: str | None = None  # "too-large": a file's value the bench refuses to use


@dataclass(frozen=True)
class ReadingView:
    """One reading of a role's channel (name, unit), None until the first one, with its time."""

    name: str
    unit: str
    value: float | None
    at: float | None  # epoch seconds


@dataclass(frozen=True)
class SettingView:
    """What a role's value is set in: its name and unit."""

    name: str
    unit: str


@dataclass(frozen=True)
class WalkView:
    """A walk of a role's voltage towards `target`, running or being stopped."""

    target: float
    state: str  # "walking" | "stopping"
    remaining_seconds: float = 0.0  # at most, from now to its last step


@dataclass(frozen=True)
class RoleView:
    """One role of the experiment as the window shows it: its channel, limits, readings and state.

    `missing` says why a bound channel is not usable; `limits_state` is "set", "none" (accepted
    without limits), "incomplete" or "not-needed"; `output` is the last voltage the bench set."""

    name: str
    kind: str
    needed_by: tuple[str, ...]
    channel: str | None
    choices: tuple[Choice, ...]
    missing: tuple[str, str] | None  # ("not-on-this-pc" | "simulated-off", instrument)
    limits: tuple[LimitView, ...]
    limits_state: str  # "set" | "none" | "incomplete" | "not-needed"
    accepted: bool
    warning_remaining: float | None
    readings: tuple[ReadingView, ...]
    setting: SettingView | None
    can_set: bool
    cannot_set_why: str | None
    walk: WalkView | None
    output: float | None = None  # the last voltage the bench set; None if it set none
    # the methods the bound driver's declaration of the kind has; None when none is bound
    kind_methods: tuple[str, ...] | None = None
    # the experiment's role this belongs to, and its place when the role is a list
    # (then `name` is "role[i]"); a single role has `role == name` and no index
    role: str | None = None
    index: int | None = None
    # what a run left this channel at, `(value, unit)`, while it is kept (value None: not
    # known); `keep_only`: its kind only ever ends by "keep", so it never blocks anything
    kept: tuple[float | None, str] | None = None
    keep_only: bool = False
    zero: float = 0.0  # the value the kind's declaration calls zero
    kind_label: str | dict | None = None  # the label the bound driver gives the kind
    # the at_end values its kind declares, in order (empty: not known)
    at_ends: tuple[str, ...] = ()
    label: str | dict | None = None  # the label an experiment gives the role
    # the kind's labels for its readings, limits and setting: name -> text or per language
    field_labels: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ListView:
    """One list role: its kind, how many channels the experiments ask of it, and has."""

    role: str
    kind: str
    min: int
    max: int | None
    needed_by: tuple[str, ...]
    count: int
    kind_label: str | dict | None = None
    # the instruments that play the kind as a whole (a kind taken by a whole instrument,
    # not by channels); `add_channel` takes the bare instrument name for them
    whole: tuple[str, ...] = ()
    label: str | dict | None = None  # the label an experiment gives the list role


@dataclass(frozen=True)
class KeptChannel:
    """A channel a run left on and the bench has not taken back (for the quit question)."""

    instrument: str
    channel: str | None
    value: float | None
    unit: str
    run: str  # the run that left it on
    role: str  # the binding (role name) it had in that run


@dataclass(frozen=True)
class BenchView:
    """Everything the window shows of the bench at one moment; a snapshot, never changed.

    `ready` is the core's verdict, `next` the one thing to do next and `waiting` why it is not ready."""

    instruments: tuple[InstrumentView, ...]
    roles: tuple[RoleView, ...]
    ready: bool
    next: str  # "add-instrument" | "choose-channels" | "connect" | ""
    waiting: tuple[Reason, ...]
    search: SearchView
    drivers: tuple[search.DriverInfo, ...]
    zero: ZeroView
    problems: tuple[Problem, ...]
    paused: bool = False
    lent: bool = False  # the instruments are on loan to a run: see `LiveBench.lend`
    lists: tuple[ListView, ...] = ()  # the list roles, with channels or without


@dataclass(frozen=True)
class Loan:
    """The bench's instruments on loan to one run, and the way to give them back.

    `bench` is composed for the roles lent (their instruments and channels; the limits as
    the bench would send them, none for a role whose limits are invalid or incomplete);
    `instruments` is the bench's own object, its workers already connected; `accepted`
    names the lent roles the user accepted without limits (the 10-second warning);
    `simulated` the lent instruments whose driver is a simulated one.
    `give_back(result=None, *, not_safe_unknown=())` ends the loan, at most once and never
    raising, and always: the bench reads again whatever else fails. A `result` that says
    not safe goes into the bench's not-safe list; one that says safe makes the bench
    believe the lent roles are at their safe state (the last value the run sent after it
    asked `safe`, else zero). `not_safe_unknown` names the instruments a refused start
    could not tell were made safe (`Refused.not_safe_unknown`): their lent roles go into
    the not-safe list. `give_back(None)` with nothing named means nothing began.
    `expect(run_id)` names the borrower's run as soon as the runner has given it its id:
    until then, and for any other run id, the run's readings are ignored. The first name
    stays; `give_back` and `reclaim` forget it.
    """

    bench: bench.Bench
    instruments: Instruments
    accepted: frozenset[str]
    simulated: frozenset[str]
    give_back: Callable[..., None]  # (result=None, *, not_safe_unknown=())
    expect: Callable[[str], None] = lambda run_id: None  # (run_id)
    # `instrument:channel` -> (value, unit) of the lent channels a run left on before:
    # `Runner.start(kept=...)` takes them over
    kept: Mapping[str, tuple[float | None, str]] = dataclasses.field(
        default_factory=dict
    )
