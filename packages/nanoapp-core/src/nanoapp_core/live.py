"""The live bench: what a window shows and does while a project is open.

`LiveBench` owns the instruments of this PC and the channels and limits of the project,
and everything live: connecting, readings, voltage set by hand, outputs to zero. Every
public method is thread-safe and answers at once: slow work (connecting, a call to an
instrument, a walk) happens on the bench's own threads, one per instrument. The owner
reads `view()`, an immutable picture of the whole bench, and is told by `on_change`
which parts of it changed.

The live part uses the drivers' own run messages: each connected instrument with a
bound role gets a "bench run" (`run.begin`, then `call`, `safe`, `run.end`). If the
process that owns the bench dies, each driver brings its channels to zero by itself
when its input closes (the SDK does that), so nothing here has to survive for it.

Two rules shape the code. Between two `set_voltage` calls on one channel at least
`step_delay` passes on the clock, whatever wakes the thread: the next step is due at a
time, and a wake-up may change where a walk goes, never how soon the next step is sent.
And the bench remembers the last voltage it set on each role: a channel that is not at
zero is never detached (disconnect, remove, new address, other channel, cleared limit,
pause) until it has been brought to zero.
"""

import dataclasses
import itertools
import logging
import math
import os
import re
import sys
import threading
import time
import traceback
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any


from nanoapp_core import bench as bench_module
from nanoapp_core import numtext
from nanoapp_core import plugins as plugins_module
from nanoapp_core import search as search_module
from nanoapp_core.declared import DriverDecl, KindDecl, driver_decl, role_decls
from nanoapp_core.names import plain_text
from nanoapp_core.bench import BenchError, ProjectRole, Instrument
from nanoapp_core.instruments import InstrumentLost, Instruments, State, Status
from nanoapp_core.plugins import Entry, Plugin, PluginNotFound
from nanoapp_sdk.errors import LimitError
from nanoapp_sdk.kinds import MAX_STEPS, usable_level

if TYPE_CHECKING:
    from nanoapp_core.runner import RunResult

__all__ = [
    "BenchRefused",
    "BenchView",
    "Choice",
    "HeldChannel",
    "InstrumentView",
    "LimitView",
    "LiveBench",
    "Loan",
    "NotSafe",
    "Problem",
    "ReadingView",
    "Reason",
    "RoleView",
    "SearchView",
    "SettingView",
    "WalkView",
    "ZeroView",
]

log = logging.getLogger("nanoapp.core.live")

_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")
_MAX_STEP_DELAY = 60.0  # seconds: the one limit with an upper bound
_GAP = 0.05  # least time between two `on_change` calls: at most 20 a second
_AGENT_JOIN = 3.0  # `close` waits this long for the instrument threads before it cuts


class BenchRefused(Exception):
    """An action that cannot be done: `code` is a stable string, `detail` plain data."""

    def __init__(self, code: str, detail: object = None):
        super().__init__(code if detail in (None, "") else f"{code}: {detail}")
        self.code = code
        self.detail = detail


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
    found: tuple[search_module.Found, ...] = ()
    searched: tuple[search_module.Searched, ...] = ()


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
    # what a run left this channel at, `(value, unit)`, while it is held (value None: not
    # known); `hold_only`: its kind only ever ends by "hold", so it never blocks anything
    held: tuple[float | None, str] | None = None
    hold_only: bool = False
    zero: float = 0.0  # the value the kind's declaration calls zero
    kind_label: str | dict | None = None  # the label the bound driver gives the kind
    # the endings its kind declares, in order (empty: not known)
    endings: tuple[str, ...] = ()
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
class HeldChannel:
    """A channel a run left held and the bench has not taken back (for the quit question)."""

    instrument: str
    channel: str | None
    value: float | None
    unit: str
    run: str  # the run that held it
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
    drivers: tuple[search_module.DriverInfo, ...]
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

    bench: bench_module.Bench
    instruments: Instruments
    accepted: frozenset[str]
    simulated: frozenset[str]
    give_back: Callable[..., None]  # (result=None, *, not_safe_unknown=())
    expect: Callable[[str], None] = lambda run_id: None  # (run_id)
    # `instrument:channel` -> (value, unit) of the lent channels a run left held before:
    # `Runner.start(held=...)` takes them over
    held: Mapping[str, tuple[float | None, str]] = dataclasses.field(
        default_factory=dict
    )


# small helpers


class _Invalid(ValueError):
    """Text that is not an acceptable number; `args[0]` is the reason code."""


def _typed(text: object) -> float:
    """A number as a user types it (the rule is `numtext.parse_number`'s); `_Invalid`
    says why not: "not-finite" for "inf", "nan" and "1e999", else "not-a-number"."""
    value = numtext.parse_number(text)
    if value is not None:
        return value
    cleaned = text.strip() if isinstance(text, str) else ""
    if cleaned.isascii():
        try:
            found = float(cleaned.replace(",", "."))
        except ValueError:
            found = 0.0
        if not math.isfinite(found):
            raise _Invalid("not-finite")
    raise _Invalid("not-a-number")


def _parse_limit(name: str, text: str) -> float:
    value = _typed(text)
    if value < 0:
        raise _Invalid("negative")
    if name == "max_step" and value == 0:
        raise _Invalid("zero-step")
    if name == "step_delay" and value > _MAX_STEP_DELAY:
        raise _Invalid("too-large", _MAX_STEP_DELAY)
    return value


def _limit_error(name: str, value: float | None) -> str | None:
    """Why a value a file holds cannot be used: only a `step_delay` over the bound."""
    if name == "step_delay" and value is not None and value > _MAX_STEP_DELAY:
        return "too-large"
    return None


def _number(value: object) -> float | None:
    """`value` if it is a finite number (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


@dataclass(frozen=True)
class _Kind:
    """What a driver declares about a kind (see `declared.KindDecl`)."""

    name: str
    limits: tuple[tuple[str, str], ...]  # (name, unit) in the declaration's order
    readings: tuple[tuple[str, str, str], ...]
    setting: tuple[str, str, str] | None
    whole: bool
    label: str | dict | None = None
    bound: str | None = None  # the limit a value set by hand may not exceed
    zero: float = 0.0
    at_end: tuple[str, ...] = ()
    field_labels: Mapping[str, Any] = field(default_factory=dict)
    level: str | None = None  # the method that reads the setting back

    @property
    def zeroable(self) -> bool:
        """The core may walk it to its zero: it has a setting and does not only hold."""
        return self.setting is not None and not (
            self.at_end and "zero" not in self.at_end
        )


def _kind(decl: KindDecl) -> _Kind:
    units = decl.limit_units
    return _Kind(
        decl.name,
        tuple((limit, units.get(limit, "")) for limit in decl.limits),
        decl.readings,
        decl.setting,
        decl.whole_instrument,
        decl.label,
        decl.bound,
        decl.zero,
        decl.at_end,
        decl.field_labels,
        decl.level,
    )


def _beyond(kind: _Kind, limits: Mapping[str, float], value: float) -> float | None:
    """The kind's bound when `value` is larger than it (either sign), else None."""
    largest = limits.get(kind.bound) if kind.bound is not None else None
    if largest is not None and abs(value) > largest:
        return largest
    return None


def _below_output(
    kind: _Kind, limit: str, value: float | None, output: float | None
) -> bool:
    """A new bound under the value the channel is at."""
    return (
        limit == kind.bound
        and value is not None
        and output is not None
        and abs(output) > value
    )


class _BeyondBound(LimitError):
    """A zero finds the channel past its bound: the SDK's bounded setter would refuse
    every step, so the core sends none and leaves it to the worker's `safe`."""


@dataclass(frozen=True)
class _Held:
    """A channel a run left held, as the bench remembers it."""

    role: str
    instrument: str
    channel: str | None
    value: float | None
    unit: str
    run: str
    blocking: bool  # False for a kind that only holds: it is always in that state


@dataclass(frozen=True)
class _RoleInfo:
    name: str
    kind: str
    needed_by: tuple[str, ...]
    role: str | None = None  # a list role's name, when this is one of its channels
    index: int | None = None  # ... and the channel's place in the list


@dataclass(frozen=True)
class _Target:
    """Where a role's saved channel leads on this PC."""

    instrument: str | None  # the current name; None when the PC has no such instrument
    channel: str | None
    written: str
    hidden: bool = False  # a simulated instrument, with the simulated ones off

    @property
    def usable(self) -> bool:
        return self.instrument is not None and not self.hidden

    @property
    def text(self) -> str:
        if self.channel is None:
            return str(self.instrument)
        return f"{self.instrument}:{self.channel}"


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
        # a hand set on a held channel: the hold ends at the walk's first real step, not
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
        self.ops = 0  # connect, disconnect and replace operations queued or running (model lock)
        self.stop = False
        self.dead = False
        self.thread: threading.Thread | None = None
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
        self.walk_errors: dict[str, str] = {}
        self.run_error: tuple[str, str] | None = None
        self.broken: str | None = None  # the thread met an unexpected error
        self.beginning = False  # a bench run is being begun (guarded by the model lock)
        self.ready = threading.Event()  # `Instruments` has the instrument
        self.ready.set()


class _Lent:
    """A loan in progress: what is lent, and whether it has been given back."""

    def __init__(self, roles: Iterable[str], instruments: Iterable[str]):
        self.roles = tuple(roles)
        self.instruments = frozenset(instruments)
        self.done = False
        self.expected: str | None = None  # the one run whose readings this loan takes
        self.unlisten: Callable[[], None] | None = None
        self.held: list[
            str
        ] = []  # the names the bench holds in `Instruments`, until the loan ends
        self.asked_safe: set[str] = set()  # lent instruments the run asked `safe` of
        self.after_safe: dict[
            str, float
        ] = {}  # role -> last value the run sent after that
        # what `lend` waits on until the bench runs are over; the end sets it too
        self.waiting: threading.Event | None = None
        # the run's name for each lent channel (`sources[0]`) -> the bench's (`sources[2]`)
        self.names: dict[str, str] = {}
        self.taken: dict[
            str, tuple[float | None, str]
        ] = {}  # channel text -> held (value, unit)


class LiveBench:
    """The bench of one open project: this PC's instruments, the project's roles, and everything live.

    Open it, call its actions from any thread, read `view()`, then `close()`; see the module
    docstring. An action is refused with `BenchRefused` or returns without waiting for the
    instruments: connecting, searching, setting outputs and zeroing go on in threads. What can
    block is short: the bench's lock (held only to change state, never across a call out to
    an instrument), and, in the actions that edit a settings file (`add_instrument`,
    `rename_instrument`, `set_address`, `remove_instrument`, `bind`, `set_limit`), the write
    of that file (milliseconds, longer on a slow disk). `open()` reads the two files before it
    returns. `close()` waits up to its `timeout`.

    Lock order: the model's `_lock` first, then an agent's `plock`, never the reverse. A
    section that holds a `plock` takes no `_lock`, directly or through a helper
    (`_kind_for`, `_zero_of`, `_held_for`, `_set_out`, `_clear_held`, ...): what it needs
    is computed before the `plock` is taken, or read from the agent, which its own thread owns."""

    def __init__(
        self,
        *,
        instruments_path: Path,
        bench_path: Path,
        plugins: Sequence[Plugin],
        simulated: bool,
        on_change: Callable[[frozenset[str]], None],
        seed: Sequence[Path] = (),
        read_every: float = 1.0,
        warning_seconds: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
        env: Mapping[str, object] | None = None,
        wait: Callable[[threading.Event, float], bool] | None = None,
    ):
        """`wait(event, seconds)` is every pause of the bench's threads (the tick between
        two readings, the delay between two steps of a walk): it returns True when the
        event was set. `clock` times the steps and the 10-second rule. Tests inject
        their own; real time is the default."""
        self._instruments_path = Path(instruments_path)
        self._bench_path = Path(bench_path)
        self._plugins = sorted(plugins, key=lambda p: p.name)
        self._simulated = simulated
        self._on_change = on_change
        self._seed = list(seed)
        self._read_every = read_every
        self._warning_seconds = warning_seconds
        self._clock = clock
        self._env = dict(env or {})
        self._wait = wait or (lambda event, seconds: event.wait(seconds))

        self._lock = threading.RLock()  # the model; never held across a call out
        self._opened = False
        self._open_done = threading.Event()
        self._closing = False
        self._closed = False
        self._closed_event = threading.Event()
        self._result: tuple[NotSafe, ...] | None = None
        self._close_error: BaseException | None = None
        self._file: dict[str, Instrument] = {}
        self._project: dict[str, ProjectRole] = {}
        self._problems: list[Problem] = []
        self._roles: list[_RoleInfo] = []
        self._declared: dict[
            str, tuple[str, tuple[str, ...]]
        ] = {}  # role -> kind, needed_by
        self._labels: dict[
            str, str | dict
        ] = {}  # role -> the label an experiment gives it
        self._shapes: dict[str, tuple[int, int | None]] = {}  # list role -> (min, max)
        self._kinds: dict[str, _Kind] = {}
        self._status: dict[str, Status] = {}
        self._agents: dict[str, _Agent] = {}
        self._readings: dict[str, dict[str, tuple[float | None, float]]] = {}
        self._out: dict[str, float] = {}  # role -> the last voltage the bench set
        self._lost: dict[
            str, float | None
        ] = {}  # role -> its value when the instrument was lost (None: not known)
        self._lost_why: dict[str, str] = {}  # role -> why, when not just "lost"
        # (instrument, channel) -> what a run left held there (M6.4 D6)
        self._held: dict[tuple[str, str | None], _Held] = {}
        self._accepted: set[str] = set()
        self._warned: dict[str, float] = {}
        self._search: search_module.Search | None = None
        self._searching = False
        self._found: list[search_module.Found] = []
        self._searched: list[search_module.Searched] = []
        self._drivers: tuple[search_module.DriverInfo, ...] = ()
        self._zero_state = "idle"
        self._zero_not_safe: list[NotSafe] = []
        self._zero_open: set[str] = set()
        self._zero_event = threading.Event()
        self._zero_event.set()
        self._paused = False
        self._pause_event: threading.Event | None = None
        self._loan: _Lent | None = None
        self._seam: Callable[[str, str], None] | None = None  # tests: hold an agent
        self._instruments: Instruments | None = None
        self._run_numbers = itertools.count(1)
        self._threads: list[threading.Thread] = []
        self._removing: dict[str, threading.Event] = {}  # names being removed

        self._version = 0
        self._cache: BenchView | None = None
        self._cache_version = -1
        self._pending: set[str] = set()
        self._notify_wake = threading.Event()
        self._notify_lock = threading.RLock()
        self._silent = False
        self._notifier: threading.Thread | None = None

    # opening

    def open(self) -> None:
        """Load the two files (a damaged one is kept as `.damaged`), seed the project's,
        and connect what the project uses. Returns at once; connecting goes on behind."""
        with self._lock:
            if self._opened or self._closing:
                raise RuntimeError("the bench is open or closed already")
            self._opened = True
        try:
            self._open()
        finally:
            self._open_done.set()

    def _open(self) -> None:
        try:
            self._file = bench_module.load_instruments(self._instruments_path)
        except BenchError:
            self._file = {}
            self._set_aside("damaged-instruments", self._instruments_path)
        try:
            bench_module.seed_project(self._bench_path, self._seed)
        except OSError:
            pass
        try:
            project = bench_module.load_project(self._bench_path)
            self._project = dict(project.roles)
        except BenchError:
            self._project = {}
            self._set_aside("damaged-bench", self._bench_path)
        self._read_roles()
        self._drivers = tuple(
            search_module.drivers(self._plugins, simulated=self._simulated)
        )
        shown = {
            name: item for name, item in self._file.items() if not self._hidden(item)
        }
        self._instruments = Instruments(
            bench_module.Bench(shown, {}),
            self._plugins,
            on_change=self._on_status,
            env=self._env,
        )
        self._status = dict(self._instruments.all())
        self._notifier = threading.Thread(
            target=self._notify_loop, name="livebench-notify", daemon=True
        )
        self._notifier.start()
        for name in shown:
            self._start_agent(name)
        for name in self._used_instruments():
            self._want_connected(self._agents[name])
        self._mark("instruments", "roles", "ready", "problems")

    def _set_aside(self, code: str, path: Path) -> None:
        """Keep a file the bench cannot read beside itself; say where it went."""
        moved = bench_module.keep_damaged(path)
        if moved is None and path.exists():
            number = 0
            moved = path.with_name(path.name + ".damaged")
            while moved.exists():
                number += 1
                moved = path.with_name(f"{path.name}.damaged.{number}")
            try:
                os.replace(path, moved)
            except OSError:
                moved = None
        self._problems.append(Problem(code, (str(moved) if moved else "",)))

    def _read_roles(self) -> None:
        """The roles every installed experiment asks for, in order of first appearance."""
        found: dict[str, str] = {}
        needed: dict[str, list[str]] = {}
        conflicts: dict[str, list[str]] = {}
        shapes: dict[str, tuple[int, int | None]] = {}  # list roles: (min, max)
        labels: dict[str, str | dict] = {}
        single: set[str] = set()  # roles an experiment asks as one channel
        for plugin in self._plugins:
            for entry in plugin.entries:
                if entry.kind != "experiment":
                    continue
                for item in role_decls(entry.declared):
                    name, kind = item.name, item.kind
                    if item.label and name not in labels:
                        labels[name] = item.label
                    if name not in found:
                        found[name] = kind
                    elif found[name] != kind:
                        conflicts.setdefault(name, [found[name]])
                        if kind not in conflicts[name]:
                            conflicts[name].append(kind)
                    if item.shape == "list":  # the tightest of what experiments ask
                        low, high = shapes.get(name, (0, None))
                        ceiling = (
                            high
                            if item.max is None
                            else item.max
                            if high is None
                            else min(high, item.max)
                        )
                        shapes[name] = (max(low, item.min), ceiling)
                    else:
                        single.add(name)
                    users = needed.setdefault(name, [])
                    if plain_text(entry.name) not in users:
                        users.append(plain_text(entry.name))
        self._declared = {
            name: (kind, tuple(needed[name])) for name, kind in found.items()
        }
        self._shapes = shapes
        self._labels = labels
        # a role's single channel in the file is the list's first, unless one experiment asks it alone
        for name in shapes.keys() - single:
            held = self._project.get(name)
            if held is not None and held.channel is not None and not held.channels:
                self._project[name] = ProjectRole(
                    channels=(bench_module.ProjectChannel(held.channel, held.limits),),
                    is_list=True,
                )
        self._expand_roles()
        for name, kinds in conflicts.items():
            self._problems.append(Problem("role-kind-conflict", (name, *kinds)))
        for name, (low, high) in shapes.items():
            if high is not None and low > high:
                self._problems.append(
                    Problem("list-shape-conflict", (name, str(low), str(high)))
                )
            if name in single:
                self._problems.append(Problem("role-shape-conflict", (name,)))

    def _expand_roles(self) -> None:
        """The shown roles, from the declared ones and the project's: a list role with
        channels is one entry per channel, `role[i]`."""
        self._roles = []
        for name, (kind, needed) in self._declared.items():
            held = self._project.get(name)
            if held is not None and held.channels:  # a list role: one entry per channel
                self._roles.extend(
                    _RoleInfo(f"{name}[{i}]", kind, needed, name, i)
                    for i in range(len(held.channels))
                )
            else:
                self._roles.append(_RoleInfo(name, kind, needed))
        self._kinds = {
            info.kind: self._kind_declared(info.kind) for info in self._roles
        }

    def _kind_declared(self, name: str) -> _Kind:
        """The kind as the first installed driver that declares it describes it.

        A role is read before any driver is bound, so the declaration of the driver that ends
        up bound is not known yet; a kind nobody declares is a bare name (nothing can bind it).
        """
        for plugin in self._plugins:
            for entry in plugin.entries:
                if entry.kind != "driver":
                    continue
                try:
                    found = driver_decl(entry.declared).kinds.get(name)
                except ValueError:
                    continue
                if found is not None:
                    return _kind(found)
        return _kind(KindDecl.named(name))

    def _bound_methods(
        self, info: _RoleInfo, target: _Target
    ) -> tuple[str, ...] | None:
        """The methods the bound instrument's driver declares for the role's kind."""
        item = self._file.get(target.instrument) if target.instrument else None
        offer = self._declares(self._lookup(item.driver)[0]) if item else None
        found = offer.kinds.get(info.kind) if offer else None
        return found.methods if found is not None else None

    def _declares(self, entry: Entry | None) -> DriverDecl | None:
        """What a driver entry declares, or None for no driver or a damaged block."""
        if entry is None:
            return None
        try:
            return driver_decl(entry.declared)
        except ValueError:
            return None

    # looking things up (under the model's lock)

    def _lookup(self, driver: str) -> tuple[Entry | None, Plugin | None, str | None]:
        """The entry and plugin a driver text names, else a plain reason why not."""
        try:
            entry = plugins_module.resolve(self._plugins, driver, "driver")
        except PluginNotFound as error:
            return None, None, str(error)
        plugin = next(p for p in self._plugins if p.name == entry.plugin)
        system = plugins_module.current_system()
        if system not in plugin.systems:
            works = ", ".join(plugin.systems) or "no system"
            return (
                entry,
                plugin,
                f"{plugin.name} is not for {system}; it is for {works}.",
            )
        return entry, plugin, None

    def _hidden(self, instrument: Instrument) -> bool:
        """A simulated instrument, while the simulated ones are off."""
        if self._simulated:
            return False
        entry, _, _ = self._lookup(instrument.driver)
        return entry is not None and entry.simulated

    def _names(self) -> dict[str, str]:
        """Every name and alias, lower case, to the instrument's current name."""
        names: dict[str, str] = {}
        for name in self._file:
            names[name.casefold()] = name
        for name, item in self._file.items():
            for alias in item.aliases:
                names.setdefault(alias.casefold(), name)
        return names

    @staticmethod
    def _moved_channel(item, known: set[str], text: str):
        """A list channel, written with the instrument's new name when it was on it."""
        written, colon, channel = item.channel.partition(":")
        if written.casefold() not in known:
            return item
        return dataclasses.replace(item, channel=text + colon + channel)

    def _entry(self, role: str) -> ProjectRole | None:
        """What the project file says of a role, or of one channel of a list role
        (named ``"role[i]"``)."""
        found = self._project.get(role)
        if found is not None or not role.endswith("]"):
            return found
        name, _, number = role[:-1].rpartition("[")
        entry = self._project.get(name)
        if entry is None or not number.isdigit() or int(number) >= len(entry.channels):
            return None
        item = entry.channels[int(number)]
        return ProjectRole(item.channel, item.limits)

    def _kind_for(self, role: str, name: str | None = None) -> _Kind:
        """The kind as the driver the role is bound to declares it (two drivers may
        declare one name differently); the first installed declaration when unbound.
        `name` is the kind's name when the role may be gone (a binding still holds it)."""
        with self._lock:
            info = next((i for i in self._roles if i.name == role), None)
            kind = info.kind if info is not None else name
            if info is None and name is None:
                raise BenchRefused("not-found", role)
            target = self._target(role) if info is not None else None
            if target is not None and target.instrument in self._file:
                item = self._file[target.instrument]
                found = self._declares(self._lookup(item.driver)[0])
                found = found.kinds.get(kind) if found is not None else None
                if found is not None:
                    return _kind(found)
            return self._kinds[kind]

    def _zero_of(self, role: str, name: str | None = None) -> float:
        """The value that is zero for the role's kind, as its driver declares it (0.0 for
        a kind that declares none). An unknown role or binding raises: it is a bug."""
        return self._kind_for(role, name).zero

    def _off(self, role: str, value: float | None) -> bool:
        """A value the bench set that is not the role's zero; a kind that only holds has
        none to be away from."""
        return (
            value is not None
            and not self._hold_only(role)
            and value != self._zero_of(role)
        )

    def _target(self, role: str) -> _Target | None:
        entry = self._entry(role)
        if entry is None or entry.channel is None:
            return None
        written, colon, channel = entry.channel.partition(":")
        name = self._names().get(written.casefold())
        if name is None:
            return _Target(None, channel if colon else None, written)
        return _Target(
            name,
            channel if colon else None,
            written,
            hidden=self._hidden(self._file[name]),
        )

    def _role_info(self, role: str) -> _RoleInfo:
        for info in self._roles:
            if info.name == role:
                return info
        raise BenchRefused("not-found", role)

    def _bound(self) -> dict[str, _Target]:
        """Role to target, for every shown role bound to an instrument of this PC."""
        found = {}
        for info in self._roles:
            target = self._target(info.name)
            if target is not None and target.usable:
                found[info.name] = target
        return found

    def _roles_on(self, name: str) -> list[str]:
        """The roles bound to the instrument `name`."""
        return [r for r, t in self._bound().items() if t.instrument == name]

    def _used_instruments(self) -> list[str]:
        with self._lock:
            used = {target.instrument for target in self._bound().values()}
            return [name for name in self._file if name in used]

    def _bindings(self, name: str) -> dict[str, dict]:
        """The bench run's bindings for one instrument, from the model as it is now."""
        with self._lock:
            found = {}
            for role, target in self._bound().items():
                if target.instrument != name:
                    continue
                kind = self._kind_for(role)
                limits = {}
                if target.channel is not None:
                    limits = dict(self._entry(role).limits)
                if any(_limit_error(key, value) for key, value in limits.items()):
                    continue  # a limit the bench refuses: never sent to a driver
                found[role] = {
                    "name": role,
                    "channel": target.channel,
                    "kind": kind.name,
                    "limits": limits,
                }
            return found

    @staticmethod
    def _signature(bindings: Mapping[str, dict]) -> tuple:
        return tuple(
            (
                role,
                item["channel"],
                item["kind"],
                tuple(sorted(item["limits"].items())),
            )
            for role, item in sorted(bindings.items())
        )

    def _walking(self, role: str) -> bool:
        """The role has a walk (by hand, stopping or zeroing) in progress."""
        target = self._target(role)
        agent = self._agents.get(target.instrument) if target else None
        if agent is None:
            return False
        with agent.plock:
            return role in agent.walks

    # the view

    def view(self) -> BenchView:
        """An immutable picture of the whole bench; cheap, from any thread."""
        with self._lock:
            if (
                self._cache is None
                or self._cache_version != self._version
                or self._warned
                or self._timed()
            ):
                self._cache = self._build()
                self._cache_version = self._version
            return self._cache

    def _timed(self) -> bool:
        """A walk or a zero goes on: the view tells how long it still takes, so it ages."""
        return self._zero_state == "running" or any(
            a.walks for a in self._agents.values()
        )

    def _steps_left(self, a: _Agent, role: str, walk: _Walk) -> int:
        """Steps a walk has still to send. Before its first step, from the last voltage the
        bench set (zero if it set none); a channel whose voltage is unknown counts one."""
        if walk.plan is not None:
            _, delta, steps, done = walk.plan
            return 0 if delta == 0 and done == 0 else steps - done
        start = a.last_set.get(role, self._out.get(role))
        if start is None:
            return 1
        delta = walk.target - start
        if delta == 0:
            return 0
        largest = walk.limits.get("max_step")
        if not largest:
            return 1
        return max(1, math.ceil(abs(delta) / largest - 1e-9))

    def _walk_left(self, a: _Agent, role: str, walk: _Walk, now: float) -> float:
        """Seconds a walk has still to run, at most: the wait for its next step, then one
        delay for each step after it."""
        left = self._steps_left(a, role, walk)
        if left == 0:
            return 0.0
        delay = float(walk.limits.get("step_delay") or 0.0)
        return max(0.0, a.due.get(role, 0.0) - now) + (left - 1) * delay

    def _zero_left(self) -> float | None:
        """Seconds the zero in progress has still to run, at most: the longest of the
        channels' walks to zero, each followed by the delay `safe` waits for."""
        if self._zero_state != "running":
            return None
        now = self._clock()
        longest = 0.0
        for a in list(self._agents.values()):
            if not (a.zero_requested or a.zero_active):
                continue
            with a.plock:
                walks = dict(a.walks)
            for role, binding in list(a.bindings.items()):
                if not self._kind_for(role, binding["kind"]).zeroable:
                    continue
                walk = walks.get(role) or _Walk(
                    self._zero_of(role, binding["kind"]),
                    "stopping",
                    binding["limits"],
                    True,
                )
                delay = float(binding["limits"].get("step_delay") or 0.0)
                wait = max(0.0, a.due.get(role, 0.0) - now)
                left = self._steps_left(a, role, walk)
                longest = max(longest, wait + left * delay)
        return longest

    def _not_safe(self) -> list[NotSafe]:
        """Every channel not known to be at zero: the zero's failures, then the lost."""
        found = list(self._zero_not_safe)
        seen = {entry.role for entry in found}
        for role, value in self._lost.items():
            if role in seen:
                continue
            target = self._target(role)
            text = target.text if target is not None else role
            found.append(
                NotSafe(
                    role,
                    text,
                    self._lost_why.get(role, "lost"),
                    value,
                    self._unit_of(role),
                )
            )
        return found

    def _build(self) -> BenchView:
        bound = self._bound()
        used = {target.instrument for target in bound.values()}
        owners: dict[tuple[str, str | None], str] = {}
        for role, target in bound.items():
            owners[(target.instrument, target.channel)] = role
        shown = [item for item in self._file.values() if not self._hidden(item)]
        instruments = tuple(self._instrument_view(i, i.name in used) for i in shown)
        roles = tuple(self._role_view(info, owners, shown) for info in self._roles)
        waiting: list[Reason] = []
        if not shown:
            waiting.append(Reason("no-instrument"))
        if not bound:
            waiting.append(Reason("no-channel"))
        states = {}
        for item in shown:
            if item.name in used:
                states[item.name] = self._state_of(item.name)
                if states[item.name] in (State.CONNECTING, State.PREPARING):
                    waiting.append(Reason("connecting", item.name))
                elif states[item.name] is not State.CONNECTED:
                    waiting.append(Reason("not-connected", item.name))
        for view in roles:
            if view.missing is not None:
                waiting.append(Reason("missing", view.name, view.missing[1]))
            if view.channel is None or view.accepted:
                continue
            if view.limits_state == "none":
                waiting.append(Reason("no-limits", view.name))
            elif view.limits_state == "incomplete":
                waiting.append(Reason("limits-incomplete", view.name))
        lists = self._list_views()
        for item in lists:
            if item.count < item.min:
                waiting.append(Reason("short", item.role))
        not_safe = self._not_safe()
        for entry in not_safe:
            waiting.append(Reason("not-safe", entry.role))
        if self._zero_state == "running":
            waiting.append(Reason("zeroing"))
        if self._loan is not None:
            waiting.append(Reason("in-run"))
        elif self._paused:
            waiting.append(Reason("paused"))
        if not shown:
            following = "add-instrument"
        elif not bound:
            following = "choose-channels"
        elif any(
            state not in (State.CONNECTED, State.CONNECTING, State.PREPARING)
            for state in states.values()
        ):
            following = "connect"
        else:
            following = ""
        if self._zero_state == "running":
            zero_state = "running"
        else:
            zero_state = "failed" if not_safe else "idle"
        return BenchView(
            instruments=instruments,
            roles=roles,
            ready=bool(bound) and not waiting,
            next=following,
            waiting=tuple(waiting),
            search=SearchView(
                self._searching, tuple(self._found), tuple(self._searched)
            ),
            drivers=self._drivers,
            zero=ZeroView(zero_state, tuple(not_safe), self._zero_left()),
            problems=tuple(self._problems) + tuple(self._live_problems()),
            paused=self._paused and self._loan is None,
            lent=self._loan is not None,
            lists=lists,
        )

    def _kind_label(self, role: str, kind: str) -> str | dict | None:
        """The label the driver of the role's first channel gives its kind, else the first
        installed declaration's."""
        names = self._list_names(role)
        return self._kind_for(names[0] if names else role, kind).label

    def _whole_players(self, role: str, kind: str) -> tuple[str, ...]:
        """The instruments that play `kind` as a whole, when the kind is one a whole
        instrument takes; none for a kind that channels play."""
        names = self._list_names(role)
        if not self._kind_for(names[0] if names else role, kind).whole:
            return ()
        found = []
        for item in self._file.values():
            offer = self._declares(self._lookup(item.driver)[0])
            if (
                not self._hidden(item)
                and offer is not None
                and offer.plays(None, kind, ()) is None
            ):
                found.append(item.name)
        return tuple(found)

    def _list_views(self) -> tuple[ListView, ...]:
        """The list roles: those the experiments declare as lists, and any with channels."""
        found = []
        for name, (kind, needed) in self._declared.items():
            held = self._project.get(name)
            count = len(held.channels) if held is not None else 0
            if name not in self._shapes and not count:
                continue
            low, high = self._shapes.get(name, (0, None))
            found.append(
                ListView(
                    name,
                    kind,
                    low,
                    high,
                    needed,
                    count,
                    self._kind_label(name, kind),
                    self._whole_players(name, kind),
                    self._labels.get(name),
                )
            )
        return tuple(found)

    def _live_problems(self) -> list[Problem]:
        found = []
        for name, agent in self._agents.items():
            if agent.broken is not None:
                found.append(Problem("thread-failed", (name, agent.broken)))
            if agent.run_error is not None:
                found.append(Problem("run-refused", (name, agent.run_error[1])))
            for role, text in agent.walk_errors.items():
                found.append(Problem("set-failed", (role, text)))
        return found

    def _state_of(self, name: str) -> State:
        agent = self._agents.get(name)
        if agent is not None and agent.broken is not None:
            return State.NOT_RESPONDING
        status = self._status.get(name)
        return status.state if status is not None else State.NOT_CONNECTED

    def _instrument_view(self, item: Instrument, in_use: bool) -> InstrumentView:
        entry, plugin, problem = self._lookup(item.driver)
        status = self._status.get(item.name)
        needs: tuple[str, ...] = ()
        if plugin is not None:
            texts = []
            for need in plugin.requires:
                text = str(need["name"])
                if need.get("why"):
                    text += f": {need['why']}"
                if need.get("url"):
                    text += f" ({need['url']})"
                texts.append(text)
            needs = tuple(texts)
        state = self._state_of(item.name)
        reason = status.reason if status else None
        agent = self._agents.get(item.name)
        if agent is not None and agent.broken is not None:
            reason = agent.broken
        offer = self._declares(entry)
        return InstrumentView(
            name=item.name,
            driver=item.driver,
            driver_name=entry.name if entry is not None else item.driver,
            address=item.address,
            simulated=entry.simulated if entry is not None else False,
            state=state.value,
            reason=reason,
            identity=status.identity if status else None,
            channels=tuple(offer.channels) if offer else (),
            in_use=in_use,
            problem=problem,
            needs=needs,
            kind_labels=(
                tuple((k, d.label) for k, d in offer.kinds.items()) if offer else ()
            ),
            channel_kinds=(
                tuple((c, tuple(k)) for c, k in offer.channels.items()) if offer else ()
            ),
        )

    def _choices(
        self,
        info: _RoleInfo,
        owners: Mapping[tuple[str, str | None], str],
        shown: Sequence[Instrument],
    ) -> tuple[Choice, ...]:
        kind = self._kind_for(info.name)
        found = []
        for item in shown:
            entry, _, _ = self._lookup(item.driver)
            offer = self._declares(entry)
            if offer is None or offer.plays(None, info.kind, ()) is not None:
                continue
            channels = (
                [None]
                if kind.whole
                else [c for c in offer.channels if info.kind in offer.channels[c]]
            )
            for channel in channels:
                owner = owners.get((item.name, channel))
                value = item.name if channel is None else f"{item.name}:{channel}"
                found.append(
                    Choice(
                        value,
                        item.name,
                        channel,
                        owner if owner != info.name else None,
                    )
                )
        return tuple(found)

    def _limits_state(self, info: _RoleInfo) -> tuple[tuple[LimitView, ...], str]:
        kind = self._kind_for(info.name)
        saved = self._entry(info.name)
        values = saved.limits if saved is not None else {}
        limits = tuple(
            LimitView(
                name, unit, values.get(name), _limit_error(name, values.get(name))
            )
            for name, unit in kind.limits
        )
        if not limits:
            return limits, "not-needed"
        have = [limit.value is not None for limit in limits]
        if any(limit.error for limit in limits):
            return limits, "incomplete"  # until corrected
        if all(have):
            return limits, "set"
        return limits, "incomplete" if any(have) else "none"

    def _why_not_set(self, info: _RoleInfo) -> tuple[str, str] | None:
        """Why the role cannot be set to a voltage now: a code and a detail, or None."""
        kind = self._kind_for(info.name)
        if kind.setting is None:
            return "no-setting", info.name
        target = self._target(info.name)
        if target is None or not target.usable:
            return "not-bound", info.name
        if self._zero_state == "running" or self._paused:
            return "busy", info.name
        if self._state_of(target.instrument) is not State.CONNECTED:
            return "not-connected", target.instrument
        limits, state = self._limits_state(info)
        if any(limit.error for limit in limits):
            return "no-limits", info.name
        if state in ("none", "incomplete") and info.name not in self._accepted:
            return "no-limits", info.name
        return None

    def _role_view(
        self,
        info: _RoleInfo,
        owners: Mapping[tuple[str, str | None], str],
        shown: Sequence[Instrument],
    ) -> RoleView:
        kind = self._kind_for(info.name)
        target = self._target(info.name)
        channel = None
        missing = None
        if target is not None:
            if target.instrument is None:
                missing = ("not-on-this-pc", target.written)
            elif target.hidden:
                missing = ("simulated-off", target.instrument)
            else:
                channel = target.text
        limits, state = self._limits_state(info)
        warned = self._warned.get(info.name)
        remaining = None
        if warned is not None:
            remaining = max(0.0, self._warning_seconds - (self._clock() - warned))
        live = (
            channel is not None and self._state_of(target.instrument) is State.CONNECTED
        )
        values = self._readings.get(info.name, {}) if live else {}
        readings = tuple(
            ReadingView(name, unit, *values.get(name, (None, None)))
            for name, unit, _ in kind.readings
        )
        why = self._why_not_set(info)
        held = self._held_for(info.name) if channel is not None else None
        walk = None
        agent = self._agents.get(target.instrument) if channel is not None else None
        if agent is not None:
            with agent.plock:
                current = agent.walks.get(info.name)
                if current is not None:
                    walk = WalkView(
                        current.target,
                        current.state,
                        self._walk_left(agent, info.name, current, self._clock()),
                    )
        return RoleView(
            name=info.name,
            kind=info.kind,
            needed_by=info.needed_by,
            channel=channel,
            choices=self._choices(info, owners, shown),
            missing=missing,
            limits=limits,
            limits_state=state,
            accepted=info.name in self._accepted,
            warning_remaining=remaining,
            readings=readings,
            setting=(
                SettingView(kind.setting[0], kind.setting[1]) if kind.setting else None
            ),
            can_set=why is None,
            cannot_set_why=why[0] if why else None,
            walk=walk,
            output=self._out.get(info.name) if channel is not None else None,
            kind_methods=self._bound_methods(info, target) if channel else None,
            role=info.role or info.name,
            index=info.index,
            held=None if held is None else (held.value, held.unit),
            hold_only=self._hold_only(info.name),
            zero=kind.zero,
            kind_label=kind.label,
            endings=tuple(kind.at_end or ()),
            field_labels=dict(kind.field_labels),
            label=self._labels.get(info.role or info.name),
        )

    # telling the owner

    def _mark(self, *parts: str) -> None:
        with self._lock:
            self._version += 1
            self._pending.update(parts)
        self._notify_wake.set()

    def _notify_loop(self) -> None:
        last = 0.0
        while True:
            self._notify_wake.wait()
            gap = _GAP - (time.monotonic() - last)
            if gap > 0:
                time.sleep(gap)  # coalesces: a flood of changes is one call
            with self._notify_lock:
                if self._silent:
                    return
                with self._lock:
                    parts = frozenset(self._pending)
                    self._pending.clear()
                    self._notify_wake.clear()
                if parts:
                    try:
                        self._on_change(parts)
                    except Exception:
                        pass
            last = time.monotonic()

    def _on_status(self, status: Status) -> None:
        with self._lock:
            self._status[status.name] = status
            agents = [a for a in self._agents.values() if a.iname == status.name]
            if status.state in (State.NOT_RESPONDING, State.NOT_REACHABLE):
                self._note_lost(status.name)
        for agent in agents:
            agent.wake.set()
        self._mark("instruments", "ready")

    def _note_lost(self, name: str) -> None:
        """An instrument was lost: say so for every channel it left away from zero."""
        for role in self._roles_on(name):
            value = self._out.get(role)
            if self._off(role, value):
                self._lost[role] = value

    # threads

    def _spawn(self, name: str, target: Callable, *args: object) -> None:
        thread = threading.Thread(
            target=target, args=args, name=f"livebench-{name}", daemon=True
        )
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()]
            self._threads.append(thread)
        thread.start()

    def _spawn_op(
        self, agent: _Agent, target: Callable, *args: object, counted: bool = False
    ) -> None:
        """Run `target(*args)` in a thread, counted in `agent.ops` while it is queued or
        runs (`lend` refuses an instrument with one). `counted`: the caller, under the lock,
        already added it."""
        if not counted:
            with self._lock:
                agent.ops += 1
        try:
            self._spawn(agent.name, self._counted, agent, target, *args)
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

    def _start_agent(self, name: str) -> _Agent:
        agent = _Agent(name)
        thread = threading.Thread(
            target=self._agent_main,
            args=(agent,),
            name=f"livebench-agent-{name}",
            daemon=True,
        )
        agent.thread = thread
        with self._lock:
            self._agents[name] = agent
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
                    woken = self._wait(agent.wake, self._read_every)
                    agent.tick = not woken
                elif delay > 0:
                    self._wait(agent.wake, delay)
        finally:
            try:
                with agent.lock:
                    self._drop_run(agent, polite=True)
                    self._finish_zero_early(agent)
            except Exception:
                pass

    def _crashed(self, a: _Agent, error: Exception) -> None:
        """An unexpected error in an instrument's thread: log it, show it, go on.

        The instrument shows as not responding until `connect` tries it again.
        """
        traceback.print_exception(error, file=sys.stderr)
        text = f"{type(error).__name__}: {error}"
        with self._lock:
            a.broken = text
            self._note_lost(a.name)
        with a.plock:
            a.walks.clear()
        try:
            self._drop_run(a, polite=False)
        except Exception:
            pass
        try:
            self._finish_zero_early(a)
        except Exception:
            pass
        self._mark("instruments", "problems", "roles", "ready", "zero")

    # one unit of an agent's work

    def _tend(self, a: _Agent) -> float | None:
        """Do the next thing this instrument needs; the delay before the next, or None."""
        with a.lock:
            if a.stop:
                return None
            if a.broken is not None or self._status_state(a) is not State.CONNECTED:
                self._lose(a)
                return None
            if self._paused:
                self._drop_run(a, polite=True)
                if self._loan is None:  # on loan, the run's readings are shown
                    self._clear_readings(a)
                self._check_paused()
                return None
            wanted = self._bindings(a.name)
            signature = self._signature(wanted)
            if signature != (a.signature or ()) and signature != a.failed:
                self._rebind(a, wanted, signature)
                return 0.0
            if a.zero_requested:
                self._begin_zero(a)
                return 0.0
            delay = None
            if a.walks or a.zero_active:
                delay = self._walk_round(a)
            if a.tick and a.run_id is not None:
                a.tick = False
                self._read_all(a)
            return delay

    def _status_state(self, a: _Agent) -> State:
        try:
            return self._instruments.status(a.iname).state
        except KeyError:
            return State.NOT_CONNECTED

    def _lose(self, a: _Agent) -> None:
        """The instrument is not there: nothing runs on it; a zero asked of it ends."""
        self._drop_run(a, polite=False)
        with a.plock:
            a.walks.clear()
        self._clear_readings(a)
        self._finish_zero_early(a)
        self._check_paused()

    def _clear_readings(self, a: _Agent) -> None:
        with self._lock:
            roles = [r for r in self._readings if self._on(r, a)]
            for role in roles:
                del self._readings[role]
        if roles:
            self._mark("readings")

    def _on(self, role: str, a: _Agent) -> bool:
        target = self._target(role)
        return target is not None and target.instrument == a.name

    def _call(self, a: _Agent, role: str, method: str, *args: object) -> object:
        reply = self._instruments.request(
            a.iname, "call", run=a.run_id, name=role, method=method, args=list(args)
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
        self._drop_run(a, polite=True)
        a.failed = None
        a.run_error = None
        if not wanted:
            self._mark("roles", "ready", "problems")
            return
        run_id = f"bench-{next(self._run_numbers)}"
        if self._seam is not None:
            self._seam("before", a.name)
        with self._lock:
            # `_tend` looked at the pause some time ago: look again, and from here on
            # `beginning` tells `_check_paused` that a run is on its way.
            held_off = self._paused
            a.beginning = not held_off
        if held_off:
            if self._seam is not None:
                self._seam("held-off", a.name)
            self._check_paused()
            return
        try:
            held = False
            try:
                self._instruments.hold([a.iname])
                held = True
                self._instruments.request(
                    a.iname, "run.begin", run=run_id, bindings=list(wanted.values())
                )
            except Exception as error:
                if held:
                    try:
                        self._instruments.release([a.iname])
                    except KeyError:
                        pass
                a.failed = signature
                a.run_error = (a.name, getattr(error, "message", None) or str(error))
                self._mark("problems", "roles", "ready")
                return
            if self._seam is not None:
                self._seam("begun", a.name)
            a.run_id, a.signature, a.bindings = run_id, signature, wanted
            a.last_set.update(keep)
            a.tick = True
            self._mark("roles", "ready")
        finally:
            with self._lock:
                a.beginning = False
            self._check_paused()

    def _drop_run(self, a: _Agent, *, polite: bool) -> None:
        if a.run_id is None:
            return
        if polite:
            try:
                self._instruments.request(a.iname, "run.end", run=a.run_id)
            except Exception:
                pass
        try:
            self._instruments.release([a.iname])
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
        kind = self._kind_for(role, binding["kind"])
        values: dict[str, tuple[float | None, float]] = {}
        for name, _, method in kind.readings:
            try:
                value = self._call(a, role, method)
                number = float(value) if isinstance(value, int | float) else None
            except InstrumentLost:
                raise
            except Exception:
                number = None
            values[name] = (number, time.time())
        with self._lock:
            target = self._target(role)
            if (
                target is None
                or not target.usable
                or target.instrument != a.name
                or target.channel != binding["channel"]
                or self._paused
            ):
                return  # the role moved, or the bench paused, while it answered
            self._readings[role] = values
        self._mark("readings")

    # remembering what was set

    def _set_out(self, role: str, value: float) -> None:
        with self._lock:
            self._out[role] = value
            if value == self._zero_of(role):
                self._lost.pop(role, None)
                self._lost_why.pop(role, None)
                self._zero_not_safe = [
                    entry for entry in self._zero_not_safe if entry.role != role
                ]
        self._mark("roles", "zero", "ready")

    # walks

    def _walk_round(self, a: _Agent) -> float | None:
        """One step of every walk that is due; the delay before the next one is."""
        now = self._clock()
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
                left = max(0.0, a.due.get(role, 0.0) - self._clock())
                delay = left if delay is None else min(delay, left)
        if sent:
            self._mark("roles", "ready")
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
            wait -= self._clock()
            if wait > 0:
                return wait
            self._end_zero(a)
            return 0.0
        return None

    def _advance(self, a: _Agent, role: str, walk: _Walk) -> bool:
        """Send the walk's next step; True while more steps are left."""
        binding = a.bindings.get(role)
        if binding is None:
            return False
        kind = self._kind_for(role, binding["kind"])
        try:
            return self._step(a, role, walk, kind)
        except Exception as error:
            reason = (
                getattr(error, "message", None) or str(error) or type(error).__name__
            )
            with a.plock:
                a.walk_errors[role] = reason
                if isinstance(error, _BeyondBound):
                    a.beyond.add(role)
                if walk.zero or a.zero_active:
                    a.zero_failed.setdefault(role, reason)
            self._mark("problems")
            return False

    def _step(self, a: _Agent, role: str, walk: _Walk, kind: _Kind) -> bool:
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
                    raw = self._call(a, role, kind.level)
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
            self._set_out(role, walk.target)
            if walk.takes_over or walk.target == self._zero_of(role):
                self._clear_held(role)
            return False
        done += 1
        value = walk.target if done == steps else start + delta * done / steps
        try:
            self._call(a, role, method, value)
        except Exception as error:
            # the instrument may have applied it before the reply failed: the level is
            # not known, as for a channel lost
            self._lose_unknown(a, role, error)
            raise
        a.last_set[role] = value
        a.due[role] = self._clock() + float(limits.get("step_delay") or 0.0)
        walk.plan[3] = done
        self._set_out(role, value)
        if walk.takes_over or (done == steps and walk.target == self._zero_of(role)):
            walk.takes_over = False
            self._clear_held(role)  # the bench owns the value now, or it is at zero
        self._read_role(a, role)
        return done < steps

    def _lose_unknown(self, a: _Agent, role: str, error: Exception) -> None:
        """A set raised: the channel's level is not known, so it is not safe and is not
        believed where it was. A zero that reaches it clears it (`_set_out`)."""
        reason = getattr(error, "message", None) or str(error) or type(error).__name__
        with self._lock:
            self._lost[role] = None
            self._lost_why[role] = reason
            self._out.pop(role, None)
        a.last_set.pop(role, None)
        self._mark("roles", "zero", "ready")

    # zero

    def zero(self) -> None:
        """Stop every walk and bring every bound, connected channel to zero."""
        with self._lock:
            self._check_not_closed()
            self._check_lent(None)
            if self._paused:
                raise BenchRefused("busy", "paused")
            if self._zero_state == "running":
                return
            self._start_zero()

    def _start_zero(self) -> None:
        with self._lock:
            agents = list(self._agents.values())
            self._zero_state = "running"
            self._zero_not_safe = []
            self._zero_open = {a.name for a in agents}
            self._zero_event.clear()
            if not agents:
                self._zero_state = "idle"
                self._zero_event.set()
            for agent in agents:
                with agent.plock:
                    agent.walks.clear()
                    agent.walk_errors.clear()
                    agent.zero_requested = True
        for agent in agents:
            agent.wake.set()
        self._mark("zero", "roles", "ready")

    def _begin_zero(self, a: _Agent) -> None:
        with a.plock:
            a.zero_requested = False
        a.zero_active = True
        a.zero_failed = {}
        a.beyond = set()
        walks = {}
        for role, binding in list(a.bindings.items()):  # the model lock, then plock
            if self._kind_for(role, binding["kind"]).zeroable:  # a hold-only one stays
                walks[role] = _Walk(
                    self._zero_of(role, binding["kind"]),
                    "stopping",
                    binding["limits"],
                    True,
                )
        with a.plock:
            a.walks.update(walks)
            empty = not a.walks
        if empty:
            self._end_zero(a)

    def _end_zero(self, a: _Agent) -> None:
        """Every walk of the zero is over: the run's `safe` final word, then the report."""
        failed = dict(a.zero_failed)
        a.zero_active = False
        a.zero_failed = {}
        if a.bindings and a.run_id is not None:
            try:
                reply = self._instruments.request(
                    a.iname,
                    "safe",
                    quiet=self._call_timeout(a),
                    run=a.run_id,
                )
                results = reply.get("results") if isinstance(reply, dict) else None
                for role, message in (results or {}).items():
                    binding = a.bindings.get(role)
                    if message:
                        failed.setdefault(role, str(message))
                    elif binding is not None:
                        if self._kind_for(role, binding["kind"]).zeroable:
                            if role not in failed:  # a failed walk stays flagged
                                zero = self._zero_of(role, binding["kind"])
                                a.last_set[role] = zero
                                self._set_out(role, zero)
                            self._clear_held(role)  # the run's hold is over either way
                        a.due[role] = self._clock() + float(
                            binding["limits"].get("step_delay") or 0.0
                        )
                said = {r for r, m in (results or {}).items() if m}
                for role in (a.beyond & failed.keys()) - said:
                    if self._zero_read_back(a, role):
                        del failed[role]
                        with a.plock:
                            a.walk_errors.pop(role, None)  # it is at zero: no problem
            except Exception as error:
                text = getattr(error, "message", None) or str(error)
                for role in a.bindings:
                    failed.setdefault(role, text)
        else:
            for role in self._bindings(a.name):
                failed.setdefault(role, "no run could be begun on the instrument")
        report = [
            NotSafe(
                role,
                self._channel_text(role, a),
                reason,
                self._out.get(role),
                self._unit_of(role),
            )
            for role, reason in failed.items()
        ]
        self._zero_done(a.name, report)

    def _zero_read_back(self, a: _Agent, role: str) -> bool:
        """After `safe` on a channel the zero found past its bound: at its zero now, it is
        done (True); any other level, or none, leaves it flagged (False)."""
        binding = a.bindings[role]
        kind = self._kind_for(role, binding["kind"])
        try:
            level = usable_level(self._call(a, role, kind.level))
        except Exception:
            return False
        zero = self._zero_of(role, binding["kind"])
        if level != zero:
            return False
        a.last_set[role] = zero
        self._set_out(role, zero)  # clears it from the lost
        self._clear_held(role)
        return True

    def _call_timeout(self, a: _Agent) -> float:
        with self._lock:
            item = self._file.get(a.name)
        return item.call_timeout if item is not None else 30.0

    def _unit_of(self, role: str) -> str:
        """The unit of the role's kind setting; "" when it has none or the role is gone."""
        with self._lock:
            try:
                kind = self._kind_for(role)
            except BenchRefused:
                return ""
        return kind.setting[1] if kind.setting else ""

    def _channel_text(self, role: str, a: _Agent) -> str:
        with self._lock:
            target = self._target(role)
        return target.text if target is not None and target.usable else a.name

    def _finish_zero_early(self, a: _Agent) -> None:
        """A zero is asked of an instrument that cannot be reached, or whose thread
        ends: say which of its channels are not known to be at zero, and end it."""
        with a.plock:
            asked = a.zero_requested or a.zero_active
            a.zero_requested = False
            failed = dict(a.zero_failed)
            a.zero_failed = {}
            a.walks.clear()
        if not asked:
            return
        a.zero_active = False
        with self._lock:
            roles = self._roles_on(a.name)
            values = {role: self._out.get(role) for role in roles}
        report = []
        for role in roles:
            if role in failed:
                reason = failed[role]
            elif self._off(role, values[role]):
                reason = "lost"
            else:
                continue
            report.append(
                NotSafe(
                    role,
                    self._channel_text(role, a),
                    reason,
                    values[role],
                    self._unit_of(role),
                )
            )
        self._zero_done(a.name, report)

    def _zero_done(self, name: str, report: list[NotSafe]) -> None:
        with self._lock:
            self._zero_not_safe.extend(report)
            self._zero_open.discard(name)
            if self._zero_open:
                return
            self._zero_state = "idle"  # `not_safe` tells a failed one, in the view
            self._zero_event.set()
        self._mark("zero", "roles", "ready")

    # pausing, for the run screen

    def pause_live(self) -> threading.Event:
        """End the bench runs and stop the readings, the instruments left connected.

        Refused "busy" while a walk or a zero goes on, "output-not-zero" while a
        channel the bench set is not at zero, and "in-run" while the instruments are on
        loan. The event is set once no bench run is open or being begun.
        """
        event = threading.Event()
        with self._lock:
            self._check_not_closed()
            if self._loan is not None:
                raise BenchRefused("in-run")
            self._check_pausable()
            self._declare_pause(event)
        return event

    def _check_pausable(self, taking: Collection[str] = ()) -> None:
        """Refuse what `pause_live` refuses; caller holds the lock."""
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")
        for role in self._bound():
            if self._walking(role):
                raise BenchRefused("busy", role)
        for role in self._bound():
            if self._away(role) and (role not in taking or role in self._lost):
                raise BenchRefused("output-not-zero", (role, self._away_value(role)))

    def _declare_pause(self, event: threading.Event) -> None:
        """From here no bench run begins (`_rebind` looks again under the lock) and each
        agent ends its own; `event` is set when none is open. Caller holds the lock."""
        self._paused = True
        self._pause_event = event
        for agent in list(self._agents.values()):
            agent.wake.set()
        self._check_paused()
        self._mark("roles", "ready")

    def resume_live(self) -> None:
        """Begin the bench runs again and go on with the readings; refused "in-run"
        while the instruments are on loan (`Loan.give_back` ends that)."""
        with self._lock:
            if self._loan is not None:
                raise BenchRefused("in-run")
            self._resume()

    def _resume(self) -> None:
        with self._lock:
            self._paused = False
            self._pause_event = None
            agents = list(self._agents.values())
            for agent in agents:
                agent.wake.set()
            self._mark("roles", "ready")

    def _check_paused(self) -> None:
        with self._lock:
            event = self._pause_event
            if (
                event is not None
                and self._paused
                and all(
                    a.run_id is None and not a.beginning for a in self._agents.values()
                )
            ):
                event.set()

    # lending, for a run

    def lend(self, roles: Iterable[str], *, timeout: float = 10.0) -> Loan:
        """Hand the connected instruments of `roles` to a run, and stop using them.

        The bench's runs end, its readings stop and nothing of it begins again until
        `Loan.give_back` (or `reclaim`); the workers stay connected, so the run never
        connects. The gap a plain pause had (an agent already past its look at the pause
        beginning a run after it was declared) is closed in `_rebind`. Refused: "closed",
        "lent" (a loan is out), "not-bound" (a role), "not-connected" (its instrument),
        "busy" and "output-not-zero" (as `pause_live`; "busy" "paused" while paused),
        "busy" with the instrument when a connect, disconnect or replace of a lent
        instrument is wanted or under way (the check and the loan are one step under the
        lock, so none can be queued between), and "timeout" when the bench's runs did not
        end within `timeout` seconds (the bench then goes on as if nothing had happened).
        Anything else that goes wrong after the loan is declared (an interrupt in the
        wait included) undoes it before it propagates: a loan is never left abandoned.

        From the declare to the end of the loan the bench holds the lent instruments in
        `Instruments` (no idle check talks to a lent driver) and releases them once.
        While lent, the actions that touch a lent instrument or role are refused
        "in-run", `search` too (a scan may disturb a bus a run measures on). The whole
        bench is quiet: the readings of the instruments not lent stay stopped too. The
        run's readings (`run.readings` notices of runs that are not the bench's own)
        fill the same `RoleView` fields.

        `Runner._recover` reconnecting a lost borrowed instrument to bring it safe stays
        as it is: it is the safe path, the one place a run connects, and the bench's
        agents stay paused while it does.
        """
        asked = list(dict.fromkeys([roles] if isinstance(roles, str) else roles))
        event = threading.Event()
        with self._lock:
            self._check_not_closed()
            if self._loan is not None:
                raise BenchRefused("lent")
            if self._paused:
                raise BenchRefused("busy", "paused")
            bound = self._bound()
            if not asked:
                raise BenchRefused("not-bound", "")
            for role in asked:
                if role not in bound:
                    raise BenchRefused("not-bound", role)
            for role in asked:
                name = bound[role].instrument
                if self._state_of(name) is not State.CONNECTED:
                    raise BenchRefused("not-connected", name)
            taking = self._check_held(bound, asked)
            self._check_pausable(taking)
            self._check_no_operation({bound[role].instrument for role in asked})
            loan = _Lent(asked, {bound[role].instrument for role in asked})
            loan.taken = {bound[role].text: taking[role] for role in taking}
            loan.waiting = event
            self._hold_lent(loan)
            try:
                self._loan = loan
                self._readings.clear()  # the run's come in their place
                self._declare_pause(event)
            except BaseException:
                self._end_loan(loan, None)
                raise
        try:
            if not event.wait(timeout):
                raise BenchRefused("timeout", timeout)
            with self._lock:
                if loan.done:  # taken back (`reclaim`) before it was granted
                    raise BenchRefused("busy", "reclaimed")
                lent = Loan(
                    self._loan_bench(loan),
                    self._instruments,
                    frozenset(role for role in loan.roles if role in self._accepted),
                    self._simulated_among(loan.instruments),
                    lambda result=None, *, not_safe_unknown=(): self._give_back(
                        loan, result, not_safe_unknown
                    ),
                    lambda run_id: self._expect(loan, run_id),
                    dict(loan.taken),
                )
                loan.unlisten = self._instruments.listen(
                    on_notice=self._on_run_notice, on_request=self._on_run_request
                )
        except BaseException:
            self._end_loan(loan, None)
            raise
        return lent

    def _check_held(
        self, bound: Mapping[str, _Target], asked: Sequence[str]
    ) -> dict[str, tuple[float | None, str]]:
        """A start must use every channel a run left held: refuse "held" (role, channel text, value,
        unit) for one it leaves out. Returns `role -> (value, unit)` of those it takes over.
        Caller holds the lock."""
        taking = {}
        for role, target in bound.items():
            found = self._held_for(role)
            if found is None or not found.blocking:
                continue
            if role not in asked:
                raise BenchRefused("held", (role, target.text, found.value, found.unit))
            taking[role] = (found.value, found.unit)
        return taking

    def _check_no_operation(self, names: Iterable[str]) -> None:
        """Refuse "busy" while a connect, disconnect or replace of one of `names` is wanted
        or under way (`want` off on a connected instrument is a disconnect on its way).
        Caller holds the lock."""
        for name in sorted(names):
            agent = self._agents.get(name)
            if agent is None or agent.ops or not agent.want:
                raise BenchRefused("busy", name)

    def _hold_lent(self, loan: _Lent) -> None:
        """Hold the lent instruments in `Instruments` until the loan ends. Caller holds the lock."""
        names = [self._agents[name].iname for name in sorted(loan.instruments)]
        try:
            self._instruments.hold(names)
        except KeyError as error:
            raise BenchRefused("busy", str(error)) from None
        loan.held = names

    def _simulated_among(self, names: Iterable[str]) -> frozenset[str]:
        """The instruments of `names` whose driver is a simulated one. Caller holds the lock."""
        found = set()
        for name in names:
            entry, _, _ = self._lookup(self._file[name].driver)
            if entry is not None and entry.simulated:
                found.add(name)
        return frozenset(found)

    def _loan_bench(self, loan: _Lent) -> bench_module.Bench:
        """The bench for the lent roles: limits as `_bindings` would send them, except
        that a role whose limits are invalid or incomplete and was not accepted has none
        (the runner then refuses it), and an accepted one keeps the valid limits the
        user did set. Caller holds the lock."""
        instruments = {
            name: dataclasses.replace(item, limits={}, channel_limits={})
            for name, item in self._file.items()
            if name in loan.instruments
        }
        project: dict[str, ProjectRole] = {}
        for role in loan.roles:
            saved = self._entry(role) or ProjectRole()
            info = self._role_info(role)
            state = self._limits_state(info)[1]
            limits = dict(saved.limits)
            if state == "incomplete":
                if role in self._accepted:
                    limits = {
                        key: value
                        for key, value in limits.items()
                        if not _limit_error(key, value)
                    }
                else:
                    limits = {}
            if info.index is None:
                project[role] = ProjectRole(saved.channel, limits)
                loan.names[role] = role
            else:  # one channel of a list role: back into its list, in order
                held = project.get(info.role, ProjectRole()).channels
                item = bench_module.ProjectChannel(str(saved.channel), limits)
                project[info.role] = ProjectRole(None, {}, (*held, item))
                loan.names[f"{info.role}[{len(held)}]"] = role
        return bench_module.compose(
            instruments, bench_module.ProjectBench(project)
        ).bench

    def reclaim(self, reason: str = "") -> bool:
        """Take the loan back without its borrower; False when nothing is lent or the loan
        had already ended (a `give_back` won the race and recorded the ending, not this call).

        For a borrower that never returns. The caller must first have ended the
        borrower's run or killed its experiment worker: the bench starts reading and
        setting again at once. Every lent role is recorded not safe ("was in a run that
        did not end", with `reason` and the last value the readings gave, if any), the
        bench resumes, the loan's later `give_back` does nothing. `close()` then works as
        it does with any not-safe output."""
        with self._lock:
            loan = self._loan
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
        result: "RunResult | None",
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
        result: "RunResult | None",
        not_safe_unknown: Collection[str] = (),
        *,
        reclaimed: str | None = None,
    ) -> bool:
        """End the loan, once; True for the one call that did (the others return False
        at once). Recording what is known of the outputs may fail; the loan still ends:
        cleared, the bench resumed, the holds released, in that order."""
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
        result: "RunResult | None",
        not_safe_unknown: Collection[str],
        reclaimed: str | None,
    ) -> None:
        """What the bench believes of the lent outputs once the loan is over. A failure
        here is logged and marks every lent role not safe: the safe side."""
        try:
            with self._lock:
                if reclaimed is not None:
                    why = "was in a run that did not end"
                    for role in loan.roles:
                        self._lose_lent(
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
                            if (target := self._target(role)) is not None
                            and target.instrument in safed
                        }
                    if only is None or only:
                        if result.safe:
                            self._note_safe(loan, only)
                        else:
                            self._note_not_safe(loan, result.not_safe, only)
                        self._note_held(loan, result, only)
                named = (
                    {not_safe_unknown}
                    if isinstance(not_safe_unknown, str)
                    else set(not_safe_unknown)
                )
                for role in loan.roles:
                    target = self._target(role)
                    if target is not None and target.instrument in named:
                        self._lose_lent(role, None)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            with self._lock:
                for role in loan.roles:
                    self._lose_lent(role, None)

    def _note_held(
        self, loan: _Lent, result: "RunResult", only: Collection[str] | None = None
    ) -> None:
        """A run that began ended: its lent channels are held again only if its `safe`
        reply said so, else clear. A run not safe for some instruments still leaves the
        channels of the others held. `only` limits it to those roles. Caller holds the lock."""
        for role in loan.roles if only is None else only:
            for key in [k for k, h in self._held.items() if h.role == role]:
                del self._held[key]
        # a run not safe: only the instruments it did not name are properly held
        lost = set() if result.safe else self._unsafe_names(loan, result.not_safe)
        matched, unmatched = set(), []
        for binding, item in (getattr(result, "held", None) or {}).items():
            role = loan.names.get(binding)  # the run's name: not the bench's
            if role is None:
                unmatched.append(binding)
            target = self._target(role) if role is not None else None
            if role is None or target is None or not isinstance(item, Mapping):
                continue
            if only is not None and role not in only:
                continue
            if target.instrument in lost:  # `_note_not_safe` has marked it
                continue
            matched.add(role)
            value = _number(item.get("value"))
            kind = self._kind_for(role)
            unit = str(item.get("unit") or (kind.setting[1] if kind.setting else ""))
            self._held[(target.instrument, target.channel)] = _Held(
                role,
                target.instrument,
                target.channel,
                None if value is None else float(value),
                unit,
                result.run,
                blocking=not self._hold_only(role),
            )
            if value is None:
                self._lost[role] = self._out.get(role)
            else:
                self._set_out(role, float(value))
        if unmatched:
            # a hold the loan cannot name: which channel it is on is not known, so no
            # lent role it might be is believed at zero
            log.warning("a run held %s, which no lent channel has", sorted(unmatched))
            for role in loan.roles if only is None else only:
                if role not in matched:
                    self._lose_lent(role, None)

    def _lose_lent(self, role: str, why: str | None) -> None:
        """A lent role is not known to be at zero. Caller holds the lock."""
        self._lost[role] = self._out.get(role)
        if why is not None:
            self._lost_why[role] = why

    def _note_safe(self, loan: _Lent, only: Collection[str] | None = None) -> None:
        """A run ended safe: each lent role (of `only`, if given) is at its safe state, the
        value of the last notice after the run asked `safe` if there was one, else zero.
        Caller holds the lock."""
        for role in loan.roles if only is None else only:
            if self._target(role) is not None:
                self._set_out(role, loan.after_safe.get(role, self._zero_of(role)))

    def _finish_loan(self, loan: _Lent) -> None:
        try:
            with self._lock:
                if self._loan is loan:
                    self._loan = None
                    self._resume()
        finally:
            with self._lock:
                held, loan.held = loan.held, []
            try:
                if held:
                    self._instruments.release(held)
            finally:
                self._mark("roles", "zero", "ready")

    @staticmethod
    def _unsafe_names(loan: _Lent, texts: Iterable[str]) -> set[str]:
        """The lent instruments a not-safe run names (all of them when it names none)."""
        names: set[str] = set()
        for text in texts:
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
        self, loan: _Lent, texts: Iterable[str], only: Collection[str] | None = None
    ) -> None:
        """A run ended not safe: say, as for an instrument lost with an output up, that
        its channels are not known to be at zero. The value shown is the last one the
        run's readings gave. `texts` name the instruments (`m: ...`, `gate (m:a): ...`);
        one that names none of the lent ones counts for all of them. `only` limits it to
        those roles. Caller holds the lock."""
        names = self._unsafe_names(loan, texts)
        for role in loan.roles if only is None else only:
            target = self._target(role)
            if target is not None and target.instrument in names:
                self._lost[role] = self._out.get(role)

    def _on_run_notice(self, name: str, method: str, params: object) -> None:
        """`run.readings` of a lent instrument's driver: what the run set and read, shown
        like the bench's own. Anything else, anything malformed and the bench's own runs
        (`bench-N`) are ignored, and so is everything once the loan has ended."""
        if method != "run.readings" or not isinstance(params, dict):
            return
        run = params.get("run")
        if not isinstance(run, str) or not run or run.startswith("bench-"):
            return
        items = params.get("readings")
        if not isinstance(items, list):
            return
        changed = False
        with self._lock:
            loan = self._loan
            if loan is None or loan.done or name not in loan.instruments:
                return
            if run != loan.expected:  # not named yet, or another run's late notice
                return
            for item in items:
                changed = self._take_reading(loan, name, item) or changed
        if changed:
            self._mark("roles", "readings", "zero", "ready")

    def _on_run_request(self, name: str, method: str) -> None:
        """A request goes to a lent instrument: from the run's `safe`, the notices that
        come are what the outputs were left at."""
        if method != "safe":
            return
        with self._lock:
            loan = self._loan
            if loan is None or loan.done or name not in loan.instruments:
                return
            loan.asked_safe.add(name)
            for role in loan.roles:
                target = self._target(role)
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
            target = self._target(role)
            if (
                target is None
                or not target.usable
                or target.instrument != name
                or channel != target.channel
                or self._role_info(role).kind != cls
            ):
                continue
            changed = self._show_reading(role, item, loan) or changed
        return changed

    def _show_reading(self, role: str, item: dict, loan: _Lent) -> bool:
        kind = self._kind_for(role)
        age = item.get("age")
        age = float(age) if _number(age) is not None and age >= 0 else 0.0
        at = time.time() - age
        changed = False
        read = item.get("read")
        known = {quantity for quantity, _, _ in kind.readings}
        if isinstance(read, dict):
            for quantity, value in read.items():
                if quantity in known and (value is None or _number(value) is not None):
                    self._readings.setdefault(role, {})[quantity] = (
                        None if value is None else float(value),
                        at,
                    )
                    changed = True
        sent = item.get("set")
        if isinstance(sent, dict) and kind.setting is not None:
            value = _number(sent.get(kind.setting[0]))
            if value is not None:
                self._set_out(role, float(value))
                if self._target(role).instrument in loan.asked_safe:
                    loan.after_safe[role] = float(value)
                changed = True
        return changed

    def _check_lent_role(self, role: str) -> None:
        """Refuse "in-run" what touches a role on loan, or any role on a lent instrument."""
        loan = self._loan
        if loan is None:
            return
        target = self._target(role)
        if role in loan.roles or (
            target is not None and target.instrument in loan.instruments
        ):
            raise BenchRefused("in-run", role)

    def _check_lent(self, name: str | None) -> None:
        """Refuse "in-run" what touches instrument `name`; None means every instrument."""
        loan = self._loan
        if loan is not None and (name is None or name in loan.instruments):
            raise BenchRefused("in-run", name)

    # instruments

    def _check_not_closed(self) -> None:
        if (
            self._closing
            or self._closed
            or not self._opened
            or not self._open_done.is_set()
        ):
            raise BenchRefused("closed")

    def _save_instruments(self, before: dict[str, Instrument]) -> None:
        try:
            bench_module.save_instruments(self._instruments_path, self._file)
        except (BenchError, OSError) as error:
            self._file = before
            raise BenchRefused("not-saved", str(error)) from None

    def _save_project(self, before: dict[str, ProjectRole]) -> None:
        try:
            bench_module.save_project(
                self._bench_path, bench_module.ProjectBench(self._project)
            )
        except (BenchError, OSError) as error:
            self._project = before
            raise BenchRefused("not-saved", str(error)) from None

    def _instrument(self, name: str) -> Instrument:
        item = self._file.get(name) if isinstance(name, str) else None
        if item is None or self._hidden(item):
            raise BenchRefused("not-found", name)
        return item

    def _check_name(self, new: str, *, besides: str | None = None) -> str:
        text = new.strip() if isinstance(new, str) else ""
        if not text:
            raise BenchRefused("empty-name")
        if not _NAME.fullmatch(text):
            raise BenchRefused("bad-name", text)
        taken = {}
        for name, item in self._file.items():
            if name == besides:
                continue
            taken[name.casefold()] = name
            for alias in item.aliases:
                taken[alias.casefold()] = name
        if text.casefold() in taken:
            raise BenchRefused("exists", text)
        return text

    def _check_idle(self) -> None:
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")

    def _check_still(self, role: str) -> None:
        """The role may be changed: nothing walks it and nothing zeroes."""
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")
        if self._walking(role):
            raise BenchRefused("busy", role)

    def _check_detach(self, names: Sequence[str]) -> None:
        """Nothing is taken from the channels of these instruments while one is not
        at zero: "busy" while it walks, "output-not-zero" while it is away from zero."""
        roles = [role for name in names for role in self._roles_on(name)]
        for role in roles:
            if self._walking(role):
                raise BenchRefused("busy", role)
        for role in roles:
            if self._away(role):
                raise BenchRefused("output-not-zero", (role, self._away_value(role)))

    def _away(self, role: str) -> bool:
        """The role's channel is not known to be at zero: it was set away from zero, or a
        run left it not safe (`_lost`, whatever the last value known). Caller holds the lock."""
        if self._hold_only(role):  # a kind that only holds is never away
            return False
        return role in self._lost or self._off(role, self._out.get(role))

    def _hold_only(self, role: str) -> bool:
        """The role's kind ends only by "hold": it is always in that state, as Raw is."""
        try:
            ends = self._kind_for(role).at_end
        except BenchRefused:
            return False
        return bool(ends) and "zero" not in ends

    def _held_for(self, role: str) -> _Held | None:
        """What a run left the role's channel at, while it stays held. Caller holds the lock."""
        with self._lock:
            target = self._target(role)
            if target is None:
                return None
            return self._held.get((target.instrument, target.channel))

    def _clear_held(self, role: str) -> None:
        """The channel is not held any more: the bench owns its value again."""
        with self._lock:
            for key in [k for k, h in self._held.items() if h.role == role]:
                del self._held[key]
        self._mark("roles", "ready")

    def held(self) -> list[HeldChannel]:
        """The channels a run left held that the bench has not taken back, for the quit
        question; a kind that only holds is left out (it is always in that state)."""
        with self._lock:
            return sorted(
                (
                    HeldChannel(h.instrument, h.channel, h.value, h.unit, h.run, h.role)
                    for h in self._held.values()
                    if h.blocking
                ),
                key=lambda h: (h.instrument, h.channel or ""),
            )

    def _away_value(self, role: str) -> float | None:
        """The value to name for a role `_away` says is not at zero; None when unknown."""
        for value in (self._out.get(role), self._lost.get(role)):
            if self._off(role, value):
                return value
        return None

    def _forget(self, roles: Sequence[str]) -> None:
        """Roles whose channel changes or goes: what is known of them ends, except that
        a role not safe stays so until a zero reaches it (the callers refuse first)."""
        for role in roles:
            self._accepted.discard(role)
            self._warned.pop(role, None)
            self._readings.pop(role, None)
            self._out.pop(role, None)
            for key in [k for k, h in self._held.items() if h.role == role]:
                del self._held[key]

    def add_instrument(self, name: str, driver: str, address: str) -> None:
        """Add an instrument (name, driver, address) to this PC's file and to the bench."""
        with self._lock:
            self._check_not_closed()
            text = self._check_name(name)
            ref = driver.strip() if isinstance(driver, str) else ""
            entry, _, _ = self._lookup(ref) if ref else (None, None, None)
            if entry is None or (entry.simulated and not self._simulated):
                raise BenchRefused("unknown-driver", ref)
            place = address.strip() if isinstance(address, str) else ""
            if not place:
                raise BenchRefused("empty-address")
            self._check_address(text, ref, place)
            item = Instrument(text, ref, place, {}, {})
            before = dict(self._file)
            self._file[text] = item
            self._save_instruments(before)
            pending = self._removing.get(text)
            if pending is None:
                self._instruments.add(item)
                self._status[text] = self._instruments.status(text)
            else:  # the instrument of that name is still being ended: add behind it
                self._status[text] = Status(
                    text, State.NOT_CONNECTED, driver=item.driver, address=item.address
                )
        agent = self._start_agent(text)
        if pending is not None:
            agent.ready.clear()
            self._spawn(text, self._add_op, agent, item, pending)
        self._mark("instruments", "roles", "ready")

    def _check_address(self, name: str, driver: str, address: str) -> None:
        """Refuse an address another instrument of this PC has under the same driver,
        the hidden simulated ones included."""
        for other in self._file.values():
            if (
                other.name != name
                and other.driver == driver
                and other.address.strip() == address
            ):
                raise BenchRefused("address-in-use", other.name)

    def _add_op(
        self, agent: _Agent, item: Instrument, pending: threading.Event
    ) -> None:
        pending.wait(30)
        try:
            self._instruments.add(item)
        except Exception:
            pass
        agent.ready.set()
        agent.wake.set()

    def rename_instrument(self, name: str, new: str) -> None:
        """Rename an instrument; the roles bound to it follow, and the old name stays an alias."""
        with self._lock:
            self._check_not_closed()
            old = self._instrument(name)
            self._check_lent(name)
            self._check_idle()
            text = self._check_name(new, besides=name)
            if text == name:
                raise BenchRefused("exists", text)
            same = text.casefold() == name.casefold()
            aliases = tuple(a for a in old.aliases if a.casefold() != text.casefold())
            if not same:
                aliases += (name,)
            item = dataclasses.replace(old, name=text, aliases=aliases)
            before_file, before_project = dict(self._file), dict(self._project)
            known = {name.casefold(), *(a.casefold() for a in old.aliases)}
            self._file = {
                (text if key == name else key): (item if key == name else value)
                for key, value in self._file.items()
            }
            self._save_instruments(before_file)
            moved = {}
            for role, entry in self._project.items():
                written, colon, channel = (entry.channel or "").partition(":")
                if entry.channel is not None and written.casefold() in known:
                    entry = dataclasses.replace(entry, channel=text + colon + channel)
                if entry.channels:
                    entry = dataclasses.replace(
                        entry,
                        channels=tuple(
                            self._moved_channel(item, known, text)
                            for item in entry.channels
                        ),
                    )
                moved[role] = entry
            self._project = moved
            try:
                self._save_project(before_project)
            except BenchRefused:
                self._file = before_file
                raise
            self._held = {  # what runs left held follows the instrument
                (text if key[0] == name else key[0], key[1]): (
                    dataclasses.replace(held, instrument=text)
                    if key[0] == name
                    else held
                )
                for key, held in self._held.items()
            }
            agent = self._agents.pop(name)
            agent.name = text
            self._agents[text] = agent
            agent.ops += 1
            if name in self._status:
                self._status[text] = dataclasses.replace(
                    self._status.pop(name), name=text
                )
        self._spawn_op(agent, self._replace_op, agent, item, False, counted=True)
        self._mark("instruments", "roles", "ready")

    def set_address(self, name: str, address: str) -> None:
        """Give an instrument another address, saved at once; refused while a role on it is away from zero."""
        with self._lock:
            self._check_not_closed()
            old = self._instrument(name)
            self._check_lent(name)
            self._check_idle()
            place = address.strip() if isinstance(address, str) else ""
            if not place:
                raise BenchRefused("empty-address")
            if place == old.address:
                return
            self._check_address(name, old.driver, place)
            self._check_detach([name])
            item = dataclasses.replace(old, address=place)
            before = dict(self._file)
            self._file[name] = item
            self._save_instruments(before)
            self._forget(self._roles_on(name))  # another address, another instrument
            agent = self._agents[name]
            agent.ops += 1
        self._spawn_op(agent, self._replace_op, agent, item, True, counted=True)
        self._mark("instruments", "roles", "ready")

    def _replace_op(self, agent: _Agent, item: Instrument, reconnect: bool) -> None:
        """Give the live instrument its new settings; connect again if it was wanted."""
        with agent.lock:
            was = self._status_state(agent) is State.CONNECTED
            if reconnect:
                self._drop_run(agent, polite=True)
            try:
                self._instruments.replace(agent.iname, item)
                agent.iname = item.name
            except Exception:
                return
        if reconnect and (was or agent.want):
            self._want_connected(agent)

    def remove_instrument(self, name: str) -> None:
        """Take an instrument off this PC's file; refused while a role on it is away from zero."""
        with self._lock:
            self._check_not_closed()
            self._instrument(name)
            self._check_lent(name)
            self._check_idle()
            self._check_detach([name])
            before = dict(self._file)
            roles = self._roles_on(name)
            del self._file[name]
            self._save_instruments(before)
            self._forget(roles)
            agent = self._agents.pop(name)
            self._status.pop(name, None)
            gone = self._removing[name] = threading.Event()
        agent.want = False
        self._spawn(name, self._remove_op, agent, gone)
        self._mark("instruments", "roles", "ready")

    def _remove_op(self, agent: _Agent, gone: threading.Event) -> None:
        with agent.lock:
            agent.stop = agent.dead = True
            self._drop_run(agent, polite=True)
            try:
                self._instruments.remove(agent.iname)
            except Exception:
                pass
        gone.set()
        with self._lock:
            for key, value in list(self._removing.items()):
                if value is gone:
                    del self._removing[key]
        agent.wake.set()
        self._mark("instruments", "roles", "ready")

    def _want_connected(self, agent: _Agent) -> None:
        agent.want = True
        if self._state_of(agent.name) in (State.CONNECTING, State.PREPARING):
            return  # one is on its way; another would only queue behind it
        with self._lock:
            if self._loan is not None and agent.name in self._loan.instruments:
                return  # lent, so connected: nothing is queued for it
            agent.ops += 1
        self._spawn_op(agent, self._connect_op, agent, counted=True)

    def _connect_op(self, agent: _Agent) -> None:
        agent.ready.wait(30)
        for _ in range(3):
            if not agent.want or self._closing or agent.dead:
                return
            try:
                self._instruments.connect(agent.iname)
            except KeyError:
                continue
            except Exception:
                return
            break
        if not agent.want:
            try:
                self._instruments.disconnect(agent.iname)
            except Exception:
                pass

    def connect(self, name: str | None = None) -> None:
        """Connect one instrument, or every one in use; returns at once."""
        with self._lock:
            self._check_not_closed()
            if name is not None:
                self._instrument(name)
            self._check_lent(name)
            self._check_idle()
            names = [name] if name is not None else self._used_instruments()
            agents = [self._agents[n] for n in names]
        for agent in agents:
            if agent.broken is not None:
                with self._lock:
                    agent.broken = None  # a new try
                agent.wake.set()
                self._mark("instruments", "problems", "ready")
            if self._state_of(agent.name) is not State.CONNECTED:
                self._want_connected(agent)

    def disconnect(self, name: str | None = None) -> None:
        """Disconnect one instrument, or every one; returns at once.

        Refused "output-not-zero" while a channel of it is away from zero: bring the
        outputs to zero first.
        """
        with self._lock:
            self._check_not_closed()
            if name is not None:
                self._instrument(name)
            self._check_lent(name)
            self._check_idle()
            names = [name] if name is not None else list(self._agents)
            self._check_detach(names)
            agents = [self._agents[n] for n in names]
            for (
                agent
            ) in agents:  # with the check: `lend` sees the wish and the op, or neither
                agent.want = False
                agent.ops += 1
        for agent in agents:
            self._spawn_op(agent, self._disconnect_op, agent, counted=True)

    def _disconnect_op(self, agent: _Agent) -> None:
        try:
            self._instruments.disconnect(agent.iname)
        except Exception:
            pass

    # search

    def search(self) -> None:
        """Ask every installed driver which instruments it can find; results come to
        the view. Refused "in-run" while instruments are on loan: a driver's `discover()`
        may scan a bus a run is measuring on (`cancel_search` stays allowed)."""
        with self._lock:
            self._check_not_closed()
            self._check_lent(None)
            if self._searching:
                return
            self._searching = True
            self._found, self._searched = [], []
            current = search_module.Search(
                self._plugins,
                simulated=self._simulated,
                on_found=self._on_found,
                on_searched=self._on_searched,
                on_done=self._on_done,
                env=self._env,
            )
            self._search = current
        current.start()
        self._mark("search")

    def _on_found(self, found: search_module.Found) -> None:
        with self._lock:
            self._found.append(found)
        self._mark("search")

    def _on_searched(self, searched: search_module.Searched) -> None:
        with self._lock:
            self._searched.append(searched)
        self._mark("search")

    def _on_done(self) -> None:
        with self._lock:
            self._searching = False
        self._mark("search")

    def cancel_search(self) -> None:
        """End a running search for instruments; nothing happens when none runs."""
        with self._lock:
            current = self._search if self._searching else None
        if current is not None:
            self._spawn("cancel-search", current.cancel)

    # channels

    def bind(self, role: str, channel: str | None) -> None:
        """Choose the channel a role plays, saved at once; None leaves the role unbound.

        Refused "busy" while the role walks, and "output-not-zero" while its channel is
        away from zero. A list role's channels are changed with `add_channel`,
        `remove_channel` and `move_channel`: refused "not-found" here.
        """
        with self._lock:
            self._check_not_closed()
            info = self._role_info(role)
            self._check_lent_role(role)
            if info.index is not None:
                raise BenchRefused("not-found", role)
            self._check_not_placeholder(info)
            text = name = None
            if channel is not None:
                name, rest = self._resolve_channel(
                    self._kind_for(info.name), info.kind, channel, role
                )
                text = name if rest is None else f"{name}:{rest}"
            current = self._project.get(role, ProjectRole())
            if current.channel == text:
                return
            self._check_still(role)
            if self._away(role):
                raise BenchRefused("output-not-zero", (role, self._away_value(role)))
            previous = self._target(role)
            before = dict(self._project)
            self._project[role] = dataclasses.replace(current, channel=text)
            self._save_project(before)
            self._forget([role])
            touched = {previous.instrument} if previous is not None else set()
            touched.add(name)
            agents = [self._agents[n] for n in touched if n in self._agents]
            wanted = self._agents.get(name) if text is not None else None
        for agent in agents:
            agent.wake.set()
        if wanted is not None and self._state_of(name) is not State.CONNECTED:
            self._want_connected(wanted)
        self._mark("roles", "ready", "readings")

    def _check_not_placeholder(self, info: _RoleInfo) -> None:
        """Refuse "not-found" the one entry of a list role that has no channel yet."""
        if info.index is None and info.name in self._shapes:
            raise BenchRefused("not-found", info.name)

    def _resolve_channel(
        self, kind: _Kind, kind_name: str, channel: object, besides: str | None
    ) -> tuple[str, str | None]:
        """The instrument and the channel (None for a whole instrument) `channel` names,
        for a role of this kind; refused "unknown-channel", "wrong-kind", "in-run", or
        "taken" (by a role other than `besides`). Caller holds the lock."""
        if not isinstance(channel, str):
            raise BenchRefused("unknown-channel", channel)
        written, colon, rest = channel.strip().partition(":")
        name = self._names().get(written.casefold())
        item = self._file.get(name) if name else None
        if item is None or self._hidden(item):
            raise BenchRefused("unknown-channel", channel)
        entry, _, _ = self._lookup(item.driver)
        if entry is None:
            raise BenchRefused("unknown-channel", channel)
        if kind.whole:
            if colon:
                raise BenchRefused("unknown-channel", channel)
            rest = None
        else:
            offer = self._declares(entry)
            if offer is None or not colon or rest not in offer.channels:
                raise BenchRefused("unknown-channel", channel)
        offer = self._declares(entry)
        if offer is None or (
            offer.plays(None if kind.whole else rest, kind_name, ()) is not None
        ):
            raise BenchRefused("wrong-kind", name)
        self._check_lent(name)
        for other, target in self._bound().items():
            if (
                other != besides
                and target.instrument == name
                and target.channel == rest
            ):
                raise BenchRefused("taken", other)
        return name, rest

    def _store_limits(self, info: _RoleInfo, limits: dict[str, float]) -> None:
        """Put `limits` on the role's entry, or on its channel in a list. Caller saves."""
        if info.index is None:
            current = self._project.get(info.name, ProjectRole())
            self._project[info.name] = dataclasses.replace(current, limits=limits)
            return
        held = self._project[info.role]
        items = list(held.channels)
        items[info.index] = dataclasses.replace(items[info.index], limits=limits)
        self._project[info.role] = dataclasses.replace(held, channels=tuple(items))

    # list roles: the channels of a role that takes several

    def _list_role(self, role: str) -> tuple[str, str]:
        """The list role's name and kind; refused "not-found" for any other. Lock held."""
        found = self._declared.get(role) if isinstance(role, str) else None
        held = self._project.get(role) if found is not None else None
        if found is None or (
            role not in self._shapes and not (held is not None and held.channels)
        ):
            raise BenchRefused("not-found", role)
        return role, found[0]

    def _list_names(self, role: str) -> list[str]:
        held = self._project.get(role)
        return [f"{role}[{i}]" for i in range(len(held.channels) if held else 0)]

    def _check_list_free(self, role: str) -> None:
        """A list's channels shift places: refused "in-run" while any is on loan, "busy"
        while zeroing or while one walks."""
        loan = self._loan
        if loan is not None and any(r.startswith(f"{role}[") for r in loan.roles):
            raise BenchRefused("in-run", role)
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")
        for name in self._list_names(role):
            if self._walking(name):
                raise BenchRefused("busy", name)

    def add_channel(self, role: str, channel: str) -> None:
        """Append `channel` ("instrument:channel") to a list role, saved at once.

        Refused "not-found" for a role that is no list, "unknown-channel" and
        "wrong-kind" as `bind`, "taken" when another role has the channel, "in-run" on
        loan, "busy" while the list walks or zeroing goes on."""
        with self._lock:
            self._check_not_closed()
            role, kind_name = self._list_role(role)
            self._check_list_free(role)
            name, rest = self._resolve_channel(
                self._kinds.get(kind_name) or self._kind_declared(kind_name),
                kind_name,
                channel,
                None,
            )
            text = name if rest is None else f"{name}:{rest}"
            held = self._project.get(role, ProjectRole(is_list=True))
            items = (*held.channels, bench_module.ProjectChannel(text))
            woken = self._set_list(
                role, items, {i: i for i in range(len(held.channels))}
            )
            wanted = self._agents.get(name)
        for agent in woken:
            agent.wake.set()
        if wanted is not None and self._state_of(name) is not State.CONNECTED:
            self._want_connected(wanted)

    def remove_channel(self, role: str, index: int) -> None:
        """Remove channel number `index` of a list role, saved at once; the later ones
        move up and keep their limits, outputs and holds.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "output-not-zero" while that channel is away from zero, "held" while a run left
        it held, "in-run" and "busy" as `add_channel`."""
        with self._lock:
            self._check_not_closed()
            role, _ = self._list_role(role)
            names = self._list_names(role)
            if type(index) is not int or not 0 <= index < len(names):
                raise BenchRefused("not-found", f"{role}[{index}]")
            self._check_list_free(role)
            self._check_list_settled(role, names)
            gone = names[index]
            found = self._held_for(gone)
            if found is not None and found.blocking:
                target = self._target(gone)
                raise BenchRefused("held", (gone, target.text, found.value, found.unit))
            if self._away(gone):
                raise BenchRefused("output-not-zero", (gone, self._away_value(gone)))
            held = self._project[role]
            items = held.channels[:index] + held.channels[index + 1 :]
            moves = {i: i - (i > index) for i in range(len(names)) if i != index}
            woken = self._set_list(role, items, moves)
        for agent in woken:
            agent.wake.set()

    def move_channel(self, role: str, source: int, target: int) -> None:
        """Move channel number `source` of a list role to place `target`, saved at once;
        its limits, output and hold go with it.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "in-run" and "busy" as `add_channel`."""
        with self._lock:
            self._check_not_closed()
            role, _ = self._list_role(role)
            names = self._list_names(role)
            for number in (source, target):
                if type(number) is not int or not 0 <= number < len(names):
                    raise BenchRefused("not-found", f"{role}[{number}]")
            if source == target:
                return
            self._check_list_free(role)
            self._check_list_settled(role, names)
            order = list(range(len(names)))
            order.insert(target, order.pop(source))  # order[new] = old
            held = self._project[role]
            items = tuple(held.channels[old] for old in order)
            woken = self._set_list(
                role, items, {old: new for new, old in enumerate(order)}
            )
        for agent in woken:
            agent.wake.set()

    def _check_list_settled(self, role: str, names: Sequence[str]) -> None:
        """A channel the zero could not take to zero keeps its place: refused
        "output-not-zero" while any channel of the list is one."""
        for entry in self._zero_not_safe:
            if entry.role in names:
                raise BenchRefused("output-not-zero", (entry.role, entry.value))

    def _set_list(
        self,
        role: str,
        items: Sequence[bench_module.ProjectChannel],
        moves: Mapping[int, int],
    ) -> list[_Agent]:
        """Save the list's new channels and carry what the bench knows of each channel
        (`moves`: old place -> new place) to its new name. Caller holds the lock.

        Returns the agents of every instrument the list had or has, for the caller to
        wake once it lets go of the lock: they rebind to the new names."""
        before = dict(self._project)
        held = self._project.get(role, ProjectRole(is_list=True))
        self._project[role] = dataclasses.replace(
            held, channel=None, channels=tuple(items), is_list=True
        )
        self._save_project(before)
        old = {f"{role}[{i}]": f"{role}[{new}]" for i, new in moves.items()}

        def carried(table: dict) -> dict:
            kept = {k: v for k, v in table.items() if not k.startswith(f"{role}[")}
            kept.update({old[k]: v for k, v in table.items() if k in old})
            return kept

        self._out = carried(self._out)
        self._lost = carried(self._lost)
        self._lost_why = carried(self._lost_why)
        self._readings = carried(self._readings)
        self._warned = carried(self._warned)
        self._accepted = {
            old.get(r, r)
            for r in self._accepted
            if r in old or not r.startswith(f"{role}[")
        }
        self._held = {
            key: (dataclasses.replace(h, role=old[h.role]) if h.role in old else h)
            for key, h in self._held.items()
            if h.role in old or not h.role.startswith(f"{role}[")
        }
        for agent in self._agents.values():
            with agent.plock:
                for table in (agent.walk_errors, agent.zero_failed):
                    for key in [k for k in table if k.startswith(f"{role}[")]:
                        del table[key]
        self._expand_roles()
        self._mark("roles", "ready", "readings")
        names = {c.channel.partition(":")[0] for c in (*held.channels, *items)}
        return [a for n, a in self._agents.items() if n in names]

    # limits and the 10-second rule

    def set_limit(self, role: str, limit: str, text: str | None) -> None:
        """Set one limit of a role from what a user typed; None or "" clears it.

        Refused "busy" while the role walks or a zero goes on; "output-not-zero" to
        clear a limit while the channel is away from zero; "below-output" for a
        maximum voltage under the voltage the channel is at.
        """
        with self._lock:
            self._check_not_closed()
            info = self._role_info(role)
            self._check_lent_role(role)
            self._check_not_placeholder(info)
            names = [name for name, _ in self._kind_for(info.name).limits]
            if limit not in names:
                raise BenchRefused("not-found", limit)
            value = None
            if text is not None and not isinstance(text, str):
                raise BenchRefused("invalid", "not-a-number")
            if text is not None and text.strip():
                try:
                    value = _parse_limit(limit, text)
                except _Invalid as error:
                    raise BenchRefused(
                        "invalid",
                        error.args[0] if len(error.args) == 1 else error.args,
                    ) from None
            self._check_still(role)
            out = self._out.get(role)
            if value is None and self._away(role):
                raise BenchRefused("output-not-zero", (role, self._away_value(role)))
            if _below_output(self._kind_for(info.name), limit, value, out) or (
                out is None  # lost, level not known: no bound can be checked against it
                and role in self._lost
                and limit == self._kind_for(info.name).bound
                and value is not None
            ):
                raise BenchRefused("below-output", out)
            limits = dict((self._entry(role) or ProjectRole()).limits)
            if value is None:
                limits.pop(limit, None)
            else:
                limits[limit] = value
            before = dict(self._project)
            self._store_limits(info, limits)
            self._save_project(before)
            if self._limits_state(info)[1] == "set":
                self._accepted.discard(role)
                self._warned.pop(role, None)
            target = self._target(role)
            agent = self._agents.get(target.instrument) if target else None
        if agent is not None:
            agent.wake.set()
        self._mark("roles", "ready")

    def warn(self, role: str) -> None:
        """Start the countdown before working without limits is accepted."""
        with self._lock:
            self._check_not_closed()
            info = self._role_info(role)
            self._check_lent_role(role)
            self._check_still(role)
            limits, state = self._limits_state(info)
            for limit in limits:
                if limit.error:  # no way round a value the bench refuses
                    raise BenchRefused("invalid", (limit.error, _MAX_STEP_DELAY))
            if state in ("set", "not-needed"):
                raise BenchRefused("limits-set", role)
            if role in self._accepted:
                return  # accepted already: nothing to count down
            self._warned[role] = self._clock()
        self._mark("roles")

    def accept(self, role: str) -> None:
        """Accept working without limits, once `warning_seconds` have passed since `warn`."""
        with self._lock:
            self._check_not_closed()
            info = self._role_info(role)
            self._check_lent_role(role)
            self._check_still(role)
            started = self._warned.get(role)
            if started is None:
                raise BenchRefused("not-warned", role)
            if self._limits_state(info)[1] in ("set", "not-needed"):
                self._warned.pop(role, None)
                raise BenchRefused("limits-set", role)
            left = self._warning_seconds - (self._clock() - started)
            if left > 0:
                raise BenchRefused("too-early", left)
            del self._warned[role]
            self._accepted.add(role)
        self._mark("roles", "ready")

    def cancel_warning(self, role: str) -> None:
        """Drop the 10-second warning of a role that was asked to work without limits."""
        with self._lock:
            self._role_info(role)
            self._check_still(role)
            self._warned.pop(role, None)
        self._mark("roles")

    # setting a voltage by hand

    def set(self, role: str, text: str) -> None:
        """Walk the role's channel to a voltage, under its limits; returns at once."""
        with self._lock:
            self._check_not_closed()
            info = self._role_info(role)
            self._check_lent_role(role)
            why = self._why_not_set(info)
            if why is not None:
                raise BenchRefused(*why)
            try:
                value = _typed(text)
            except _Invalid as error:
                raise BenchRefused("invalid", error.args[0]) from None
            limits = (self._entry(role) or ProjectRole()).limits
            largest = _beyond(self._kind_for(info.name), limits, value)
            if largest is not None:
                raise BenchRefused("beyond-limit", largest)
            agent = self._agents[self._target(role).instrument]
            with (
                agent.plock
            ):  # under the model's lock: a zero or a rebind cannot slip in
                agent.walks[role] = _Walk(value, "walking", limits, takes_over=True)
                agent.walk_errors.pop(role, None)
        agent.wake.set()
        self._mark("roles", "problems")

    def stop(self, role: str) -> None:
        """Bring the channel back to zero: a walk ends and walks back; a channel the
        bench left away from zero is walked there; otherwise nothing is done."""
        with self._lock:
            self._check_not_closed()
            self._role_info(role)
            self._check_lent_role(role)
            if self._zero_state == "running" or self._paused:
                raise BenchRefused("busy", role)
            target = self._target(role)
            if target is None or not target.usable:
                return
            agent = self._agents.get(target.instrument)
            if agent is None:
                return
            with agent.plock:
                current = agent.walks.get(role)
                if current is not None:
                    agent.walks[role] = _Walk(
                        self._zero_of(role), "stopping", current.limits
                    )
                    acted = True
                else:
                    acted = False
            if not acted:
                if not self._away(role):  # a level not known is away: walked back
                    if self._out.get(role) is not None:
                        self._clear_held(role)  # already at zero: nothing to walk
                    return
                if self._state_of(target.instrument) is not State.CONNECTED:
                    raise BenchRefused("not-connected", target.instrument)
                limits = (self._entry(role) or ProjectRole()).limits
                with agent.plock:
                    agent.walks[role] = _Walk(self._zero_of(role), "stopping", limits)
        agent.wake.set()
        self._mark("roles")

    # closing

    @property
    def instruments(self) -> Instruments:
        """The instruments, for the run screen: it runs on the same connections."""
        return self._instruments

    def pids(self) -> list[int]:
        """The process ids of the driver workers running (for diagnostics and tests)."""
        return self._instruments.pids() if self._instruments is not None else []

    def close(self, timeout: float = 60.0) -> tuple[NotSafe, ...]:
        """Bring every output to zero, end the bench runs, disconnect, end the workers.

        Returns what could not be made safe, within about `timeout` seconds. May be
        called twice, from any thread (also from `on_change`), also during `open()`.
        `()` is only ever returned when everything is at zero. A call that finds another
        closing still running when its own `timeout` is up (or that is made from
        `on_change` while it runs) answers one `NotSafe` with the reason
        "close-still-running". If the closing itself raised an `Exception`, that error is
        raised again by every later call. A `KeyboardInterrupt` or `SystemExit` in the
        closing propagates once, to the caller it hit; later calls answer one `NotSafe`
        with the reason "close-failed" (it is not known that the outputs are at zero).
        After it returns nothing runs and `on_change` is never called again.
        """
        deadline = time.monotonic() + timeout
        with self._lock:
            if self._result is not None:
                return self._answer()
            if self._loan is not None and not self._closing:
                raise BenchRefused("in-run")  # the caller ends the run first
            waiter = self._closing
            self._closing = True
        if waiter:
            if threading.current_thread() is not self._notifier:
                self._closed_event.wait(max(0.0, deadline - time.monotonic()))
            if self._result is not None:
                return self._answer()
            return (NotSafe("", "", "close-still-running"),)
        report: list[NotSafe] = []
        try:
            report = self._shutdown(deadline)
        except Exception as error:
            self._close_error = error
            raise
        except BaseException:
            report = [
                NotSafe("", "", "close-failed")
            ]  # Ctrl+C is not the close's result
            raise
        finally:
            self._result = tuple(report)
            self._closed = True
            self._closed_event.set()
        return self._result

    def _answer(self) -> tuple[NotSafe, ...]:
        if self._close_error is not None:
            raise self._close_error
        assert self._result is not None
        return self._result

    def _left(self, deadline: float, least: float = 0.0) -> float:
        return max(least, deadline - time.monotonic())

    def _shutdown(self, deadline: float) -> list[NotSafe]:
        if not self._opened:
            return []
        self._open_done.wait(self._left(deadline))
        if self._instruments is None:
            return []
        with self._lock:
            self._paused = False
            self._pause_event = None
            self._accepted.clear()  # an acceptance ends with the bench
            self._warned.clear()
            current = self._search
        searching: list[threading.Thread] = []
        if current is not None:
            current.cancel()
            # cancelled, its threads end by themselves: they are waited for below
            searching = current.threads()
        agents = list(self._agents.values())
        for agent in agents:
            agent.want = False
        with self._lock:
            running = self._zero_state == "running"
        if not running:
            self._start_zero()
        self._zero_event.wait(self._left(deadline))
        with self._lock:
            report = self._not_safe()
            seen = {entry.role for entry in report}
            for name in sorted(self._zero_open):
                for role in self._roles_on(name):
                    if role not in seen:
                        text = self._target(role).text
                        report.append(
                            NotSafe(
                                role,
                                text,
                                "did not finish in time",
                                self._out.get(role),
                                self._unit_of(role),
                            )
                        )
        for agent in agents:
            agent.stop = True
            agent.wake.set()
        until = time.monotonic() + min(_AGENT_JOIN, self._left(deadline, 0.5))
        for agent in agents:
            if agent.thread is not None:
                agent.thread.join(max(0.0, until - time.monotonic()))
        self._instruments.close()  # also cuts a call that never answers
        with self._lock:
            threads = list(self._threads)
        for agent in agents:
            if agent.thread is not None:
                threads.append(agent.thread)
        threads += searching
        until = time.monotonic() + self._left(deadline, 1.0)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(max(0.0, until - time.monotonic()))
        self._silent = True
        self._notify_wake.set()
        if self._notify_lock.acquire(timeout=1.0):  # a call in progress ends first
            self._notify_lock.release()
        notifier = self._notifier
        if notifier is not None and notifier is not threading.current_thread():
            notifier.join(1.0)
        return report
