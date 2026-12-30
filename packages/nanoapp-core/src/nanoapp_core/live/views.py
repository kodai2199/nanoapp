"""The frozen views the instruments show its owner: what the window draws, read-only."""

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from nanoapp_sdk.problem import Problem

from nanoapp_core import instrument_files, search
from nanoapp_core.instruments import Instruments

# what the owner sees


@dataclass(frozen=True)
class NotSafe:
    """A channel that is not known to be at zero. `reason` is why, a `Problem`: ``lost`` means its instrument
    was lost while the channel was not at zero; `value` is the last voltage set."""

    role: str
    channel: str
    reason: Problem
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
    waiting: tuple[str, ...] = ()  # while "running": instruments still connecting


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
    reason: Problem | None
    identity: str | None
    channels: tuple[str, ...]
    in_use: bool
    problem: Problem | None
    needs: tuple[str, ...] = ()
    # channel -> the driver's kind names for it, in channel order
    channel_kinds: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # kind name -> the label its driver gives it (a text or a per-language map; None: none)
    kind_labels: tuple[tuple[str, str | dict | None], ...] = ()
    # channel -> the label it is wired to ("" for the whole instrument), and the limits it
    # carries: channel ("" for instrument-wide) -> ((name, value), ...)
    wired_to: tuple[tuple[str, str], ...] = ()
    limits: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = ()
    # channel -> the limits its kinds declare, each with the value the channel carries (instrument-wide
    # ones included), the default its kind uses and the label its kind gives
    channel_limits: tuple[tuple[str, tuple["LimitView", ...]], ...] = ()
    # channel -> unit of the value it can be set to by hand (channels that only read: none)
    channel_settings: tuple[tuple[str, str], ...] = ()
    switches: tuple["SwitchView", ...] = ()  # the driver's, on each channel


@dataclass(frozen=True)
class Choice:
    """One thing a role could be bound to: a channel, or a whole instrument, and who has it."""

    value: str  # "smu1:a", or "smu1" for a role that takes a whole instrument
    instrument: str
    channel: str | None
    taken_by: str | None


@dataclass(frozen=True)
class SwitchView:
    """One on/off option of a driver's channel."""

    channel: str
    name: str
    label: str | dict
    help: str | dict | None
    value: bool  # what the file gives, else the driver's default


@dataclass(frozen=True)
class LimitView:
    """One limit of a role (name, unit) and its value, None while unset."""

    name: str
    unit: str
    value: float | None
    error: str | None = (
        None  # "too-large": a file's value the instruments refuse to use
    )
    default: float | None = None  # what the kind uses while none is set
    label: str | dict | None = (
        None  # the kind's own words for it (a text or one per language)
    )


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
    without limits), "incomplete" or "not-needed"; `output` is the last voltage the instruments set."""

    name: str
    kind: str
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
    output: float | None = (
        None  # the last voltage the instruments set; None if it set none
    )
    # the methods the bound driver's declaration of the kind has; None when none is bound
    kind_methods: tuple[str, ...] | None = None
    # the experiment's role this belongs to, and its place when the role is a list
    # (then `name` is "role[i]"); a single role has `role == name` and no index
    role: str | None = None
    index: int | None = None
    # every (scope, role, place in a list) this channel is bound for
    uses: tuple[tuple[str, str, int | None], ...] = ()
    # what a run left this channel at, `(value, unit)`, while it is kept (value None: not
    # known); `keep_only`: its kind only ever ends by "keep", so it never blocks anything
    kept: tuple[float | None, str] | None = None
    keep_only: bool = False
    floored: bool = (
        False  # `keep_only`, set by hand above its floor: Zero brings it there
    )
    zero: float = 0.0  # the value the kind's declaration calls zero
    kind_label: str | dict | None = None  # the label the bound driver gives the kind
    # the at_end values its kind declares, in order (empty: not known)
    at_ends: tuple[str, ...] = ()
    label: str | dict | None = None  # the label an experiment gives the role
    # the kind's labels for its readings, limits and setting: name -> text or per language
    field_labels: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KeptChannel:
    """A channel a run left on and the instruments have not taken back (for the quit question)."""

    instrument: str
    channel: str | None
    value: float | None
    unit: str
    run: str  # the run that left it on
    role: str  # the binding (role name) it had in that run


@dataclass(frozen=True)
class InstrumentsView:
    """Everything the window shows of the instruments at one moment; a snapshot, never changed.

    `ready` is the core's verdict, `next` the one thing to do next and `waiting` why it is not ready."""

    instruments: tuple[InstrumentView, ...]
    roles: tuple[RoleView, ...]
    ready: bool
    next: str  # "add-instrument" | "choose-channels" | "connect" | ""
    waiting: tuple[Problem, ...]
    search: SearchView
    drivers: tuple[search.DriverInfo, ...]
    zero: ZeroView
    problems: tuple[Problem, ...]
    suggestions: tuple[str, ...] = ()  # the labels a channel may be wired to
    paused: bool = False
    lent: bool = (
        False  # the instruments are on loan to a run: see `LiveInstruments.lend`
    )


@dataclass(frozen=True)
class Loan:
    """The instruments on loan to one run, and the way to give them back.

    `instruments` is composed for the roles lent (their instruments and channels; the limits as
    the instruments would send them, none for a role whose limits are invalid or incomplete);
    `instruments` is the instruments' own object, its workers already connected; `accepted`
    names the lent roles the user accepted without limits (the 10-second warning);
    `simulated` the lent instruments whose driver is a simulated one.
    `give_back(result=None, *, not_safe_unknown=())` ends the loan, at most once and never
    raising, and always: the instruments read again whatever else fails. A `result` that says
    not safe goes into the instruments' not-safe list; one that says safe makes the instruments
    believe the lent roles are at their safe state (the last value the run sent after it
    asked `safe`, else zero). `not_safe_unknown` names the instruments a refused start
    could not tell were made safe (`Refused.not_safe_unknown`): their lent roles go into
    the not-safe list. `give_back(None)` with nothing named means nothing began.
    `expect(run_id)` names the borrower's run as soon as the runner has given it its id:
    until then, and for any other run id, the run's readings are ignored. The first name
    stays; `give_back` and `reclaim` forget it.
    """

    instrument_set: instrument_files.InstrumentSet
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
