"""Private: a fake live instruments for the instruments pictures (`tools/shots.py`) and the screen tests only; the app never imports it.

Fixed views and no worker. Nothing here opens an instrument or starts a process; every view is plain data
from `nanoapp_core.live`, and each one is a view the core could produce (`tests/core/test_instruments_fake.py`).

There is one fake live instruments, `FakeLive`: the bridge tests drive it (a view they set, gates, refusals).
`StillLive` is the same fake holding one frozen picture, for `tools/shots.py` and the screen tests.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from nanoapp_core.live.views import (
    InstrumentsView,
    Choice,
    InstrumentView,
    KeptChannel,
    LimitView,
    NotSafe,
    ReadingView,
    RoleView,
    SearchView,
    SettingView,
    WalkView,
    ZeroView,
)
from nanoapp_core.search import DriverInfo, Found, Searched
from nanoapp_sdk.problem import Problem

READ_AT = time.mktime(datetime(2026, 5, 21, 13, 2, 14).timetuple())
# The actions the fake records, by the part of the core that owns them.
ACTIONS = {
    "channels": (
        "bind_scope",
        "unbind_scope",
        "set_limit",
        "set_channel_limit",
        "warn",
        "accept",
        "cancel_warning",
    ),
    "connections": (
        "add_instrument",
        "rename_instrument",
        "set_address",
        "set_wired_to",
        "set_switch",
        "remove_instrument",
        "connect",
        "disconnect",
        "search",
        "cancel_search",
    ),
    "walks": ("set", "stop"),
}


def blank_view(**changes: Any) -> InstrumentsView:
    """The view of a set of instruments with nothing in it; `changes` are fields to replace."""
    base = InstrumentsView(
        instruments=(),
        roles=(),
        ready=False,
        next="add-instrument",
        waiting=(Problem("no-instrument"),),
        search=SearchView(False),
        drivers=(),
        zero=ZeroView("idle"),
        problems=(),
    )
    return replace(base, **changes)


class FakeLive:
    """A live instruments that records its calls, shows the view a test sets and can refuse.

    `open_gate`, `zero_gate` and `close_gate` (events) make `open`, a zero and `close` wait;
    `zero_seconds` is the estimate its running zero shows, `zero_waiting` the instruments it waits
    to connect; `waited` is whether the close was to wait for those; `refuse` maps an action name to the
    exception it raises; `fire` calls `on_change` as the core does. Like the core: `zero()` starts a zero that ends as `zero_not_safe` was when it
    began (the view says "running" until `zero_gate` is set, then "idle" or "failed"), and
    `close()` gives the answer of its first call (`close_error` raised, else `not_safe`) every time.
    """

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.calls: list[tuple[Any, ...]] = []
        self.current = blank_view()
        self.dynamic: Callable[[], InstrumentsView] | None = None
        self.refuse: dict[str, Exception] = {}
        self.kept_channels: list[
            Any
        ] = []  # what `kept()` answers (core's `KeptChannel`s)
        self.not_safe: tuple[Any, ...] = ()  # what the (first) close returns
        self.zero_not_safe: tuple[Any, ...] = ()  # what the next zero ends with
        self.zero_gate: threading.Event | None = None
        self.zero_seconds: float | None = (
            None  # what a running zero says it still takes
        )
        self.zero_waiting: tuple[str, ...] = ()
        self.waited: bool | None = None
        self._zero: tuple[tuple[Any, ...], threading.Event | None] | None = None
        self._answer: Any = None
        self.open_gate: threading.Event | None = None
        self.close_gate: threading.Event | None = None
        self.open_error: Exception | None = None
        self.close_error: Exception | None = None
        self.worker_pids: list[int] = []
        self.held: set[str] = set()  # instruments with a channel lost, away or left on
        self.opened = threading.Event()
        self.closed = threading.Event()
        self.closing = threading.Event()
        self.threads: dict[str, str] = {}
        for part, names in ACTIONS.items():
            setattr(self, part, SimpleNamespace(**{n: _action(self, n) for n in names}))
        # `kept` and `zero` do more than record, and `StillLive` changes them
        self.channels.kept = lambda: self.kept()
        self.zeroing = SimpleNamespace(zero=lambda: self.zero())
        # what `fitting(kind)` answers: kind -> [wiring.Candidate]; a channel is its own key
        self.fits: dict[str, list[Any]] = {}
        self.channels.fitting = lambda kind: list(self.fits.get(kind, ()))
        # the instruments as their file has them, by name; none: nothing is compared
        self.channels.defined = lambda: {}
        self.channels.channel_key = lambda text: text
        self.channels.scope_of = lambda scope: {}
        self.channels.release_scope = lambda scope: None
        self.connections.plugins = []  # as they were opened: none

    def open(self) -> None:
        self.threads["open"] = threading.current_thread().name
        self.calls.append(("open",))
        self.opened.set()
        if self.open_gate is not None:
            assert self.open_gate.wait(60)
        if self.open_error is not None:
            raise self.open_error

    def close(
        self, timeout: float = 60.0, *, wait_connects: bool = True
    ) -> tuple[Any, ...]:
        self.waited = wait_connects
        self.threads["close"] = threading.current_thread().name
        self.calls.append(("close",))
        self.closing.set()
        if self.close_gate is not None:
            assert self.close_gate.wait(60)
        if self._answer is None:
            self._answer = self.close_error or tuple(self.not_safe)
        if isinstance(self._answer, Exception):
            raise self._answer
        self.closed.set()
        return self._answer

    def zero(self) -> None:
        self.threads["zero"] = threading.current_thread().name
        self.calls.append(("zero",))
        if "zero" in self.refuse:
            raise self.refuse["zero"]
        if self._zero is None or self._zero[1] is None or self._zero[1].is_set():
            self._zero = (tuple(self.zero_not_safe), self.zero_gate)

    def kept(self) -> list[Any]:
        return list(self.kept_channels)

    def pids(self) -> list[int]:
        return list(self.worker_pids)

    def uses(self, plugin: str) -> bool:
        return any(
            i.driver.partition(":")[0] == plugin
            and (
                i.state in ("connected", "connecting", "preparing", "not responding")
                or i.name in self.held
            )
            for i in self.view().instruments
        )

    def peek(self, scope: str, roles: Any, decls: Any) -> InstrumentsView:
        """What the view would say with `scope` bound: the fake's own view says what it says."""
        return self.view()

    def view(self) -> InstrumentsView:
        view = self.dynamic() if self.dynamic is not None else self.current
        if self._zero is None or view.zero != ZeroView("idle"):
            return view  # a test that sets the view's zero itself has the last word
        report, gate = self._zero
        if gate is not None and not gate.is_set():
            return replace(
                view,
                zero=ZeroView(
                    "running",
                    remaining_seconds=self.zero_seconds,
                    waiting=self.zero_waiting,
                ),
            )
        return replace(view, zero=ZeroView("failed" if report else "idle", report))

    def fire(self, *parts: str) -> None:
        """Say a change happened, from the calling thread (a test calls it from its own)."""
        self.kwargs["on_change"](frozenset(parts or ("roles",)))

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [call[1:] for call in self.calls if call[0] == name]


def _action(live: FakeLive, name: str) -> Callable[..., None]:
    def method(*args: Any) -> None:
        live.threads[name] = threading.current_thread().name
        live.calls.append((name, *args))
        if name in live.refuse:
            raise live.refuse[name]

    return method


class StillLive(FakeLive):
    """A live instruments that shows one view, does nothing when asked and can be made to wait.

    It differs from `FakeLive` on purpose: the view is one frozen picture (`current`), and
    after `zero()` it only adds what the zero could not do, as the core would; nothing here
    is meant to be driven through transitions. `kept()` answers what the roles of the view show
    kept.
    """

    def __init__(self, view: InstrumentsView, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.current = view
        self.kept_channels = [
            KeptChannel(*role.channel.partition(":")[::2], *role.kept, "r11", role.name)
            for role in view.roles
            if role.kept is not None and role.channel
        ]

    def zero(self) -> None:
        super().zero()
        if "on_change" in self.kwargs:  # says so when a zero begins
            self.fire("zero")

    def view(self) -> InstrumentsView:
        if self._zero is None or self.current.zero.state == "running":
            return self.current
        zeroed, gate = self._zero
        if gate is not None and not gate.is_set():
            # The core says, while a zero runs: not ready, and why.
            return replace(
                self.current,
                zero=ZeroView(
                    "running",
                    remaining_seconds=self.zero_seconds,
                    waiting=self.zero_waiting,
                ),
                ready=False,
                next="",
                waiting=(Problem("zeroing"),),
            )
        # What a zero could not bring to zero comes first, then what was lost (as the core does).
        notes = list(zeroed)
        seen = {entry.role for entry in notes}
        notes += [e for e in self.current.zero.not_safe if e.role not in seen]
        if notes == list(self.current.zero.not_safe):
            return self.current
        if not notes:
            return replace(self.current, zero=ZeroView("idle"))
        kept = tuple(r for r in self.current.waiting if r.code != "not-safe")
        added = tuple(Problem("not-safe", {"role": e.role}) for e in notes)
        return replace(
            self.current,
            zero=ZeroView("failed", tuple(notes)),
            ready=False,
            waiting=kept + added,
        )


def driver(**changes: Any) -> DriverInfo:
    base = DriverInfo(
        plugin="sim-source-meter",
        driver="sim-source-meter",
        name="Simulated source meter",
        channels=("a", "b"),
        kinds=("SourceMeter",),
        simulated=True,
        can_search=True,
        problem=None,
    )
    return replace(base, **changes)


def instrument(**changes: Any) -> InstrumentView:
    base = InstrumentView(
        name="smu1",
        driver="sim-source-meter",
        driver_name="Simulated source meter",
        address="SIM::1",
        simulated=True,
        state="connected",
        reason=None,
        identity=None,
        channels=("a", "b"),
        in_use=True,
        problem=None,
        kind_labels=(("SourceMeter", "Source meter"),),
        channel_kinds=(("a", ("SourceMeter",)), ("b", ("SourceMeter",))),
        wired_to=(("a", "back gate"), ("b", "drain")),
        channel_limits=(("a", GATE_CHANNEL), ("b", DRAIN_CHANNEL)),
        channel_settings=(("a", "V"), ("b", "V")),
    )
    made = replace(base, **changes)
    if "limits" in changes:
        return made
    # the limits the channels carry, as the core reports them (what the page's lines read)
    carried = tuple(
        (channel, tuple((v.name, v.value) for v in views if v.value is not None))
        for channel, views in made.channel_limits
    )
    return replace(made, limits=carried)


def channel_limits(
    voltage: float, current: float, jump: float, wait: float
) -> tuple[LimitView, ...]:
    """What a source-meter channel may be limited in: the four limits a picture shows, the current
    limit with its kind's default (1 µA) behind an empty box."""
    return (
        LimitView("max_voltage", "V", voltage, None, 200.0),
        LimitView("current_limit", "A", current, None, 1e-6),
        LimitView("max_step", "V", jump),
        LimitView("step_delay", "s", wait),
    )


GATE_CHANNEL = channel_limits(25.0, 1e-6, 1.0, 0.3)
DRAIN_CHANNEL = channel_limits(1.0, 1e-4, 0.1, 0.3)
BLANK_CHANNEL = tuple(replace(item, value=None) for item in GATE_CHANNEL)


LIMITS = (
    LimitView("max_voltage", "V", 25.0),
    LimitView("max_step", "V", 1.0),
    LimitView("step_delay", "s", 0.01),
)
DRAIN_LIMITS = (
    LimitView("max_voltage", "V", 1.0),
    LimitView("max_step", "V", 0.1),
    LimitView("step_delay", "s", 0.01),
)
NO_LIMITS = (
    LimitView("max_voltage", "V", None),
    LimitView("max_step", "V", None),
    LimitView("step_delay", "s", None),
)


def choices_of(name: str, owners: dict[str, str]) -> tuple[Choice, ...]:
    """The channel box of role `name`: `owners` says which role holds each channel (the core
    leaves the role's own channel free)."""
    found = []
    for value, owner in owners.items():
        instrument_name, _, channel = value.partition(":")
        found.append(
            Choice(value, instrument_name, channel, owner if owner != name else None)
        )
    return tuple(found)


def role(
    name: str = "gate", channel: str | None = "smu1:a", **changes: Any
) -> RoleView:
    on_a = name == "gate"
    base = RoleView(
        name=name,
        kind="SourceMeter",
        channel=channel,
        choices=choices_of(name, {"smu1:a": "gate", "smu1:b": "drain"}),
        missing=None,
        limits=LIMITS if on_a else DRAIN_LIMITS,
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(
            ReadingView("voltage", "V", 0.0 if on_a else 0.1, READ_AT),
            ReadingView("current", "A", 1.24e-12 if on_a else 48.3e-9, READ_AT),
        ),
        setting=SettingView("voltage", "V"),
        can_set=True,
        cannot_set_why=None,
        walk=None,
        output=None,
    )
    return replace(base, **changes)


def view(**changes: Any) -> InstrumentsView:
    """The instruments of the reference picture: smu1 connected, gate on a, drain on b, limits set."""
    base = InstrumentsView(
        instruments=(instrument(),),
        roles=(role("gate", "smu1:a"), role("drain", "smu1:b")),
        ready=True,
        next="",
        waiting=(),
        search=SearchView(False),
        drivers=(driver(),),
        zero=ZeroView("idle"),
        problems=(),
        suggestions=("drain", "gate", "probe"),
    )
    return replace(base, **changes)


# What a role reads on an instrument that is not connected: the core still lists the
# readings, with no value and no time.
DEAD = (
    ReadingView("voltage", "V", None, None),
    ReadingView("current", "A", None, None),
)


def attention_view() -> InstrumentsView:
    """smu2 at SIM::7 is not reachable and gate has no limits."""
    lost = instrument(
        name="smu2",
        address="SIM::7",
        state="not reachable",
        reason=Problem("error", {"detail": "nothing answers at SIM::7"}),
        channels=(),
        in_use=True,
    )
    owners = {"smu1:a": "gate", "smu2:a": "drain"}
    return view(
        instruments=(instrument(), lost),
        roles=(
            role(
                "gate",
                "smu1:a",
                choices=choices_of("gate", owners),
                limits=NO_LIMITS,
                limits_state="none",
                can_set=False,
                cannot_set_why="no-limits",
            ),
            role(
                "drain",
                "smu2:a",
                choices=choices_of("drain", owners),
                readings=DEAD,
                can_set=False,
                cannot_set_why="not-connected",
            ),
        ),
        ready=False,
        next="connect",
        waiting=(
            Problem("not-connected", {"instrument": "smu2"}),
            Problem("no-limits", {"role": "gate"}),
        ),
    )


def empty_view() -> InstrumentsView:
    return view(
        instruments=(),
        roles=(),
        ready=False,
        next="add-instrument",
        waiting=(Problem("no-instrument"), Problem("no-channel")),
    )


def nodriver_view() -> InstrumentsView:
    return replace(empty_view(), drivers=())


def add_view() -> InstrumentsView:
    found = (
        Found("sim", "sim-source-meter", "Simulated source meter", "SIM::1",
              "Simulated source meter", True),
        Found("keithley", "keithley-2400", "Keithley 2400 / 2420 / 6430", "GPIB0::25::INSTR",
              None, False),
    )  # fmt: skip
    searched = (
        Searched("sim-source-meter", "Simulated source meter", "found", None),
        Searched("keithley-2400", "Keithley 2400 / 2420 / 6430", "found", None),
        Searched("visa-raw", "VISA instrument", "cannot-search", None),
    )
    return view(
        instruments=(instrument(in_use=False),),
        roles=(),
        ready=False,
        next="choose-channels",
        waiting=(Problem("no-channel"),),
        search=SearchView(False, found, searched),
        drivers=(
            driver(),
            driver(driver="keithley-2400", name="Keithley 2400 / 2420 / 6430", channels=("out",),
                   simulated=False, plugin="keithley"),
            driver(driver="visa-raw", name="VISA instrument", simulated=False,
                   can_search=False, plugin="visa"),
        ),
    )  # fmt: skip


def search_details_view() -> InstrumentsView:
    """The add sheet after a search where one driver found, one found nothing, one cannot
    search and one failed."""
    base = add_view()
    searched = (
        *base.search.searched,
        Searched("keithley-2612", "Keithley 2612", "nothing", None),
        Searched(
            "lock-in",
            "Lock-in amplifier",
            "failed",
            Problem("error", {"detail": "nothing answers at GPIB0::8"}),
        ),
    )
    return replace(base, search=replace(base.search, searched=searched))


def walking_view() -> InstrumentsView:
    walk = WalkView(2.0, "walking", 4.0)
    return view(
        roles=(
            role("gate", "smu1:a", walk=walk, output=0.8,
                 readings=(ReadingView("voltage", "V", 0.8, READ_AT),
                           ReadingView("current", "A", 1.24e-12, READ_AT))),
            role("drain", "smu1:b"),
        )
    )  # fmt: skip


def warning_view(seconds: float = 7.0) -> InstrumentsView:
    return replace(
        attention_view(),
        instruments=(instrument(),),
        roles=(
            role(
                "gate",
                "smu1:a",
                limits=NO_LIMITS,
                limits_state="none",
                warning_remaining=seconds,
                can_set=False,
                cannot_set_why="no-limits",
            ),
            role("drain", "smu1:b"),
        ),
        waiting=(Problem("no-limits", {"role": "gate"}),),
        next="",
    )


def accepted_view() -> InstrumentsView:
    return view(
        roles=(
            role(
                "gate", "smu1:a", limits=NO_LIMITS, limits_state="none", accepted=True
            ),
            role("drain", "smu1:b"),
        )
    )


def missing_view() -> InstrumentsView:
    """A role bound to an instrument this PC lacks."""
    return view(
        instruments=(),
        roles=(
            role("gate", None, missing=("not-on-this-pc", "smu9"), readings=DEAD,
                 can_set=False, cannot_set_why="not-bound", choices=()),
            role("drain", None, limits_state="not-needed", limits=(), readings=DEAD,
                 can_set=False, cannot_set_why="not-bound", choices=()),
        ),
        ready=False,
        next="add-instrument",
        waiting=(
            Problem("no-instrument"),
            Problem("no-channel"),
            Problem("missing", {"role": "gate", "instrument": "smu9"}),
        ),
    )  # fmt: skip


def stuck_notes() -> tuple[NotSafe, ...]:
    return (
        NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),
        NotSafe("drain", "smu1:b", Problem("error", {"detail": "failed"})),
    )


def problem_view() -> InstrumentsView:
    return view(
        problems=(
            Problem(
                "damaged-instruments", {"moved": "/data/Anna/instruments.toml.damaged"}
            ),
        )
    )


def away_view() -> InstrumentsView:
    """gate was set to 2 V by hand and holds (not walking): the quiet line says "set to 2 V"."""
    return view(
        roles=(
            role("gate", "smu1:a", output=2.0,
                 readings=(ReadingView("voltage", "V", 2.0, READ_AT),
                           ReadingView("current", "A", 1.24e-12, READ_AT))),
            role("drain", "smu1:b"),
        )
    )  # fmt: skip


def incomplete_view() -> InstrumentsView:
    """gate has a maximum but no step and no delay: its limits are incomplete."""
    partial = (
        LimitView("max_voltage", "V", 25.0),
        LimitView("max_step", "V", None),
        LimitView("step_delay", "s", None),
    )
    open_ends = tuple(
        replace(item, value=None) if item.name != "max_voltage" else item
        for item in GATE_CHANNEL
    )
    return view(
        instruments=(instrument(channel_limits=(("a", open_ends), ("b", DRAIN_CHANNEL))),),
        roles=(
            role("gate", "smu1:a", limits=partial, limits_state="incomplete",
                 can_set=False, cannot_set_why="no-limits"),
            role("drain", "smu1:b"),
        ),
        ready=False,
        waiting=(Problem("limits-incomplete", {"role": "gate"}),),
    )  # fmt: skip


def preparing_view() -> InstrumentsView:
    """smu1's driver builds its environment for the first time."""
    busy = instrument(state="preparing", channels=())
    return view(
        instruments=(busy,),
        roles=(
            role("gate", "smu1:a", readings=DEAD, can_set=False,
                 cannot_set_why="not-connected"),
            role("drain", "smu1:b", readings=DEAD, can_set=False,
                 cannot_set_why="not-connected"),
        ),
        ready=False,
        next="",
        waiting=(Problem("connecting", {"instrument": "smu1"}),),
    )  # fmt: skip


def lost_view(
    state: str, reason: Problem | None = None, **changes: Any
) -> InstrumentsView:
    """smu1 is not connected (`state`: connecting, not reachable, not connected...): its channels
    show all the same, editable, with nothing read."""
    lost = instrument(state=state, reason=reason, **changes)
    return view(
        instruments=(lost,),
        roles=(
            role("gate", "smu1:a", readings=DEAD, can_set=False,
                 cannot_set_why="not-connected"),
            role("drain", "smu1:b", readings=DEAD, can_set=False,
                 cannot_set_why="not-connected"),
        ),
        ready=False,
        next="" if state == "connecting" else "connect",
        waiting=(Problem("connecting" if state == "connecting" else "not-connected",
                         {"instrument": "smu1"}),),
    )  # fmt: skip


def connecting_view() -> InstrumentsView:
    """smu1 is being connected, as every instrument is when the app opens."""
    return lost_view("connecting")


def failed_view() -> InstrumentsView:
    """smu1 did not answer: the reason in words, and Connect again."""
    return lost_view(
        "not reachable",
        Problem("error", {"detail": "No answer at GPIB0::24"}),
        address="GPIB0::24",
        simulated=False,
    )


def disconnected_view() -> InstrumentsView:
    """smu1 was disconnected by the person: Not connected, and Connect."""
    return lost_view("not connected")


NEEDS = ("NI-VISA: the vendor driver (https://www.ni.com/visa)",)


def needs_view() -> InstrumentsView:
    """drain is bound to an instrument whose driver needs something installed: not reachable."""
    lost = instrument(
        name="smu2",
        driver="visa-raw",
        driver_name="VISA instrument",
        address="GPIB0::7::INSTR",
        simulated=False,
        state="not reachable",
        reason=Problem("error", {"detail": "NI-VISA is not installed"}),
        channels=(),
        needs=NEEDS,
    )
    raw = driver(
        driver="visa-raw", name="VISA instrument", simulated=False, can_search=False,
        plugin="visa", needs=NEEDS,
    )  # fmt: skip
    owners = {"smu1:a": "gate", "smu2:a": "drain"}
    return view(
        instruments=(instrument(), lost),
        roles=(
            role("gate", "smu1:a", choices=choices_of("gate", owners)),
            role("drain", "smu2:a", choices=choices_of("drain", owners), readings=DEAD,
                 can_set=False, cannot_set_why="not-connected"),
        ),
        ready=False,
        next="connect",
        waiting=(Problem("not-connected", {"instrument": "smu2"}),),
        drivers=(raw, driver()),
    )  # fmt: skip


def sim_off_view() -> InstrumentsView:
    """gate is bound to a simulated instrument that Settings hides."""
    return view(
        instruments=(),
        roles=(
            role("gate", None, missing=("simulated-off", "smu1"), readings=DEAD,
                 can_set=False, cannot_set_why="not-bound", choices=()),
            role("drain", None, limits_state="not-needed", limits=(), readings=DEAD,
                 can_set=False, cannot_set_why="not-bound", choices=()),
        ),
        ready=False,
        next="add-instrument",
        waiting=(
            Problem("no-instrument"),
            Problem("no-channel"),
            Problem("missing", {"role": "gate", "instrument": "smu1"}),
        ),
    )  # fmt: skip


def not_safe_view() -> InstrumentsView:
    """smu1 was lost while gate was at 2 V: gate is not safe, its last value stays on screen."""
    lost = instrument(
        state="not responding",
        reason=Problem("connect-timeout", {"seconds": 3.0}),
        channels=(),
    )
    return view(
        instruments=(lost,),
        roles=(
            role("gate", "smu1:a", output=2.0, readings=DEAD, can_set=False,
                 cannot_set_why="not-connected"),
            role("drain", "smu1:b", readings=DEAD, can_set=False,
                 cannot_set_why="not-connected"),
        ),
        ready=False,
        next="connect",
        waiting=(Problem("not-connected", {"instrument": "smu1"}), Problem("not-safe", {"role": "gate"})),
        zero=ZeroView("failed", (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)),
    )  # fmt: skip


def back_view() -> InstrumentsView:
    """smu1 was lost with gate at 2 V and answers again: the gate is still not known to be at zero."""
    return view(
        roles=(
            role("gate", "smu1:a", output=2.0),
            role("drain", "smu1:b"),
        ),
        ready=False,
        waiting=(Problem("not-safe", {"role": "gate"}),),
        zero=ZeroView(
            "failed", (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
        ),
    )


def stuck_view() -> InstrumentsView:
    """The same instruments when zero is asked for (the leaving sheet picture): the core already
    says "failed" for a lost channel, and `StillLive.zero` then adds what zero could not do."""
    return not_safe_view()


# The simulated SR830 and 34401A: one instrument, each channel with the kinds it plays.
LOCKIN_KINDS = (
    ("ref", ("LockIn", "FrequencySource")),
    ("sine", ("SineOutput",)),
    *((f"aux{n}", ("DCSource",)) for n in range(1, 5)),
    *((f"in{n}", ("Voltmeter",)) for n in range(1, 5)),
    ("in", ("Multimeter",)),
)
KIND_LABELS = (
    ("LockIn", {"en": "Lock-in", "it": "Lock-in"}),
    ("FrequencySource", {"en": "Frequency source", "it": "Sorgente di frequenza"}),
    ("SineOutput", {"en": "Sine output", "it": "Uscita sinusoidale"}),
    ("DCSource", {"en": "DC source", "it": "Sorgente DC"}),
    ("Voltmeter", {"en": "Voltmeter", "it": "Voltmetro"}),
    ("Multimeter", {"en": "Multimeter", "it": "Multimetro"}),
)
DC = dict(KIND_LABELS)["DCSource"]
SOURCE_LIMITS = (
    LimitView("max_level", "V", 5.0),
    LimitView("max_step", "V", 0.1),
    LimitView("step_delay", "s", 0.05),
)


# What the lock-in kinds call their readings and limits (a name with no label is shown by name).
LOCKIN_FIELD_LABELS = {
    "frequency": {"en": "Frequency", "it": "Frequenza"},
    "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
}
SINE_FIELD_LABELS = {
    "amplitude": {"en": "Amplitude", "it": "Ampiezza"},
    "max_step": {"en": "Largest jump", "it": "Salto massimo"},
    "step_delay": {"en": "Wait between steps", "it": "Attesa tra i passi"},
}
DC_FIELD_LABELS = {
    "level": {"en": "Level", "it": "Livello"},
    "max_level": {"en": "Largest level", "it": "Livello massimo"},
}
# The limits the SR830's channels carry: the largest frequency, the SINE OUT's steps (2 mV
# every 0.1 s) and the AUX OUT's (10.5 V, 1 mV every 0.1 s), as the kinds declare them.
REF_LIMITS = (
    LimitView(
        "max_frequency",
        "Hz",
        102000.0,
        None,
        None,
        LOCKIN_FIELD_LABELS["max_frequency"],
    ),
)
SINE_LIMITS = (
    LimitView("max_step", "V", None, None, 0.002, SINE_FIELD_LABELS["max_step"]),
    LimitView("step_delay", "s", None, None, 0.1, SINE_FIELD_LABELS["step_delay"]),
)
AUX_LIMITS = (
    LimitView("max_level", "V", 10.5, None, None, DC_FIELD_LABELS["max_level"]),
    LimitView("max_step", "V", None, None, 0.001, SINE_FIELD_LABELS["max_step"]),
    LimitView("step_delay", "s", None, None, 0.1, SINE_FIELD_LABELS["step_delay"]),
)


def lockin(**changes: Any) -> InstrumentView:
    base = InstrumentView(
        name="lockin1",
        driver="sim-lock-in",
        driver_name="SR830 lock-in (simulated)",
        address="SIM830::1",
        simulated=True,
        state="connected",
        reason=None,
        identity=None,
        channels=tuple(name for name, _ in LOCKIN_KINDS),
        in_use=True,
        problem=None,
        channel_kinds=LOCKIN_KINDS,
        kind_labels=KIND_LABELS,
        channel_limits=(
            ("ref", REF_LIMITS),
            ("sine", SINE_LIMITS),
            *((f"aux{n}", AUX_LIMITS) for n in range(1, 5)),
        ),
        channel_settings=(
            ("ref", "Hz"),
            ("sine", "V"),
            *((f"aux{n}", "V") for n in range(1, 5)),
        ),
    )
    return replace(base, **changes)


def dc_choices(name: str, owners: dict[str, str]) -> tuple[Choice, ...]:
    """The channels of the lock-in a DC source may take (`owners`: channel -> role)."""
    return tuple(
        Choice(
            f"lockin1:aux{n}",
            "lockin1",
            f"aux{n}",
            owners.get(f"lockin1:aux{n}")
            if owners.get(f"lockin1:aux{n}") != name
            else None,
        )
        for n in range(1, 5)
    )


def lockin_ref(**changes: Any) -> RoleView:
    """The reference: a lock-in kind that only keeps, so it never blocks anything. It reads and
    sets the frequency (the lock-in kind carries it, or the frequency source beside it)."""
    base = RoleView(
        name="lockin",
        kind="LockIn",
        channel="lockin1:ref",
        choices=(Choice("lockin1:ref", "lockin1", "ref", None),),
        missing=None,
        limits=REF_LIMITS,
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(ReadingView("frequency", "Hz", 1000.0, READ_AT),),
        setting=SettingView("frequency", "Hz"),
        can_set=True,
        cannot_set_why=None,
        walk=None,
        kind_methods=("set_reference", "set_input", "input", "set_filter", "read_xy"),
        role="lockin",
        label="Lock-in",
        field_labels=LOCKIN_FIELD_LABELS,
        keep_only=True,
        at_ends=("keep",),
        kind_label=dict(KIND_LABELS)["LockIn"],
    )
    return replace(base, **changes)


def sine_role(**changes: Any) -> RoleView:
    """The SINE OUT: a keep-only kind with no zero, so its smallest amplitude (4 mV) is its floor."""
    base = replace(
        lockin_ref(),
        name="sine",
        kind="SineOutput",
        channel="lockin1:sine",
        choices=(Choice("lockin1:sine", "lockin1", "sine", None),),
        limits=SINE_LIMITS,
        readings=(ReadingView("amplitude", "V", 0.004, READ_AT),),
        setting=SettingView("amplitude", "V"),
        kind_methods=("set_amplitude", "amplitude"),
        role="sine",
        label="Sine output",
        field_labels=SINE_FIELD_LABELS,
        kind_label=dict(KIND_LABELS)["SineOutput"],
        output=0.004,
        zero=0.004,
    )
    return replace(base, **changes)


def source(number: int, /, **changes: Any) -> RoleView:
    """One channel of the `sources` list (sources[number], on aux<number + 1>)."""
    owners = {"lockin1:aux1": "sources[0]", "lockin1:aux2": "sources[1]"}
    name = f"sources[{number}]"
    value = 0.0
    base = RoleView(
        name=name,
        kind="DCSource",
        channel=f"lockin1:aux{number + 1}",
        choices=dc_choices(name, owners),
        missing=None,
        limits=SOURCE_LIMITS,
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(ReadingView("level", "V", value, READ_AT),),
        setting=SettingView("level", "V"),
        can_set=True,
        cannot_set_why=None,
        walk=None,
        kind_methods=("set_level", "level"),
        role="sources",
        label="Sources",
        field_labels=DC_FIELD_LABELS,
        index=number,
        kind_label=DC,
    )
    return replace(base, **changes)


def lists_view() -> InstrumentsView:
    """A list role of two sources, the first left on at 0.50 V by a run (it blocks), and
    a keep-only reference."""
    kept = source(
        0,
        output=0.5,
        kept=(0.5, "V"),
        readings=(ReadingView("level", "V", 0.5, READ_AT),),
    )
    return view(
        instruments=(
            lockin(
                wired_to=(
                    ("ref", "Lock-in"),
                    ("aux1", "Sources 1"),
                    ("aux2", "Sources 2"),
                )
            ),
        ),
        roles=(lockin_ref(), kept, source(1)),
        drivers=(
            driver(
                plugin="sim-lock-in",
                driver="sim-lock-in",
                name="SR830 lock-in (simulated)",
                channels=tuple(name for name, _ in LOCKIN_KINDS),
                kinds=(
                    "LockIn",
                    "FrequencySource",
                    "SineOutput",
                    "DCSource",
                    "Voltmeter",
                    "Multimeter",
                ),
            ),
        ),
    )


def voltmeter(**changes: Any) -> RoleView:
    """The optional `meter` of the lock-in sweep: the lock-in's first voltmeter channel, which only reads."""
    base = RoleView(
        name="meter",
        kind="Voltmeter",
        channel="lockin1:in1",
        choices=(Choice("lockin1:in1", "lockin1", "in1", None),),
        missing=None,
        limits=(),
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(ReadingView("voltage", "V", 0.031, READ_AT),),
        setting=None,
        can_set=False,
        cannot_set_why="no-setting",
        walk=None,
        kind_methods=("read_voltage",),
        role="meter",
        label="Meter",
        keep_only=True,
        at_ends=("keep",),
        kind_label=dict(KIND_LABELS)["Voltmeter"],
    )
    return replace(base, **changes)


def multimeter(**changes: Any) -> RoleView:
    """The 34401A beside the lock-in: its one channel `in`, only reads."""
    base = replace(
        voltmeter(),
        name="multimeter",
        kind="Multimeter",
        channel="lockin1:in",
        choices=(Choice("lockin1:in", "lockin1", "in", None),),
        kind_methods=("configure_voltage", "read_voltage"),
        role="multimeter",
        label="Multimeter",
        kind_label=dict(KIND_LABELS)["Multimeter"],
    )
    return replace(base, **changes)


def lockin_view() -> InstrumentsView:
    """The simulated SR830 and 34401A in use: the reference and the SINE OUT (at 0.50 V, so
    "All outputs to 0 V" has the SINE OUT's floor to say), an AUX OUT away from zero, an AUX IN
    and the multimeter. The drivers' words are the Wired-to labels."""
    away = source(
        0,
        output=0.5,
        readings=(ReadingView("level", "V", 0.5, READ_AT),),
        choices=dc_choices("sources[0]", {"lockin1:aux1": "sources[0]"}),
    )
    wired = (
        ("ref", "Reference"),
        ("sine", "SINE OUT"),
        ("aux1", "AUX OUT 1"),
        ("in1", "AUX IN 1"),
        ("in", "34401A"),
    )
    return replace(
        lists_view(),
        instruments=(lockin(wired_to=wired),),
        roles=(
            lockin_ref(),
            sine_role(
                output=0.5, readings=(ReadingView("amplitude", "V", 0.5, READ_AT),)
            ),
            away,
            voltmeter(),
            multimeter(),
        ),
    )


def lockin_form_view() -> InstrumentsView:
    """What the lock-in sweep's form is drawn against: the `lists` instruments with the voltmeter its optional
    meter may take."""
    base = lists_view()
    wired = (
        ("ref", "reference"),
        ("aux1", "inner"),
        ("aux2", "outer"),
        ("in1", "meter"),
    )
    return replace(
        base, instruments=(lockin(wired_to=wired),), roles=(*base.roles, voltmeter())
    )


def lockin_wires_view() -> InstrumentsView:
    """The same instruments with nothing left on by an earlier run: the real lock-in experiment's wires."""
    base = lockin_form_view()
    wired = (
        ("ref", "Reference"),
        ("aux1", "AUX OUT 1"),
        ("aux2", "AUX OUT 2"),
        ("in1", "AUX IN 1"),
    )
    return replace(
        base,
        instruments=(lockin(wired_to=wired),),
        roles=(lockin_ref(), source(0), source(1), voltmeter()),
    )


def lists_empty_view() -> InstrumentsView:
    """The same list with no channel yet: the role stands alone, without a place."""
    empty = source(
        0,
        name="sources",
        channel=None,
        index=None,
        limits=tuple(LimitView(n.name, n.unit, None) for n in SOURCE_LIMITS),
        limits_state="none",
        readings=(ReadingView("level", "V", None, None),),
        can_set=False,
        cannot_set_why="not-bound",
        choices=dc_choices("sources", {}),
    )
    return replace(
        lists_view(),
        ready=False,
        waiting=(Problem("short", {"role": "sources"}),),
        roles=(lockin_ref(), empty),
    )


def zero_kind_view() -> InstrumentsView:
    """A channel whose kind calls -1 V its zero: set there, it is not away from zero."""
    return view(
        roles=(
            role(
                "gate",
                "smu1:a",
                kind="BiasSource",
                output=-1.0,
                zero=-1.0,
                readings=(ReadingView("voltage", "V", -1.0, READ_AT),),
            ),
            role("drain", "smu1:b"),
        )
    )


def diode_view() -> InstrumentsView:
    """The source meter's diode channel, limited as the guide's first experiment says."""
    meter = instrument(
        channels=("c",),
        channel_kinds=(("c", ("SourceMeter",)),),
        wired_to=(),
        channel_limits=(("c", channel_limits(5.0, 0.01, 0.5, 0.05)),),
        channel_settings=(("c", "V"),),
    )
    limits = (
        LimitView("max_voltage", "V", 5.0),
        LimitView("current_limit", "A", 0.01),
        LimitView("max_step", "V", 0.5),
        LimitView("step_delay", "s", 0.05),
    )
    smu = role(
        "smu", "smu1:c", choices=choices_of("smu", {"smu1:c": "smu"}), limits=limits
    )
    return view(instruments=(meter,), roles=(smu,))


# Every state of the instruments screen, by name. The pictures, the focus and the language tests
# all go through this list, so a state added here is drawn and tested everywhere, and
# `tests/core/test_instruments_fake.py` holds each to what the core can say.
STATES: dict[str, Callable[[], InstrumentsView]] = {
    "diode": diode_view,
    "ready": view,
    "attention": attention_view,
    "empty": empty_view,
    "nodriver": nodriver_view,
    "add": add_view,
    "search-details": search_details_view,
    "warning": warning_view,
    "accepted": accepted_view,
    "walking": walking_view,
    "away": away_view,
    "missing": missing_view,
    "incomplete": incomplete_view,
    "preparing": preparing_view,
    "connecting": connecting_view,
    "failed": failed_view,
    "disconnected": disconnected_view,
    "needs": needs_view,
    "sim-off": sim_off_view,
    "notsafe": not_safe_view,
    "back": back_view,
    "stuck": stuck_view,
    "problem": problem_view,
    "lists": lists_view,
    "lists-empty": lists_empty_view,
    "lockin-form": lockin_form_view,
    "lockin-wires": lockin_wires_view,
    "lockin": lockin_view,
    "zero-kind": zero_kind_view,
}
