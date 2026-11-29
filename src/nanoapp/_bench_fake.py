"""Private: a fake live bench for the bench pictures (`shots.py`) and the screen tests only; the app never imports it.

Fixed views and no worker. Nothing here opens an instrument or starts a process; every view is plain data
from `nanoapp_core.live`, and each one is a view the core could produce (`tests/test_bench_fake.py`).
"""

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

from nanoapp_core.live import (
    BenchView,
    Choice,
    InstrumentView,
    LimitView,
    NotSafe,
    Problem,
    ReadingView,
    Reason,
    RoleView,
    SearchView,
    SettingView,
    WalkView,
    ZeroView,
)
from nanoapp_core.search import DriverInfo, Found, Searched

READ_AT = time.mktime(datetime(2026, 5, 21, 13, 2, 14).timetuple())
ACTIONS = (
    "add_instrument",
    "rename_instrument",
    "set_address",
    "remove_instrument",
    "connect",
    "disconnect",
    "search",
    "cancel_search",
    "bind",
    "set_limit",
    "warn",
    "accept",
    "cancel_warning",
    "set",
    "stop",
)


class StillLive:
    """A live bench that shows one view, does nothing when asked and can be made to wait.

    `open_gate` and `close_gate` make `open` and `close` wait; `not_safe` is what `close` returns
    (the same on every call, as the core's) and `zero_not_safe` what a `zero()` ends with.
    """

    def __init__(self, view: BenchView, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.current = view
        self.calls: list[tuple[Any, ...]] = []
        self.open_gate: threading.Event | None = None
        self.close_gate: threading.Event | None = None
        self.not_safe: tuple[Any, ...] = ()
        self.zero_not_safe: tuple[Any, ...] = ()
        self.zero_gate: threading.Event | None = (
            None  # a zero stays "running" until set
        )
        self.zero_seconds: float | None = (
            None  # what a running zero says it still takes
        )
        self._zeroed: tuple[Any, ...] | None = None
        self._answer: tuple[Any, ...] | None = None

    def open(self) -> None:
        if self.open_gate is not None:
            self.open_gate.wait(60)

    def close(self, timeout: float = 60.0) -> tuple[Any, ...]:
        if self.close_gate is not None:
            self.close_gate.wait(60)
        if self._answer is None:
            self._answer = tuple(self.not_safe)
        return self._answer

    def zero(self) -> None:
        self.calls.append(("zero",))
        self._zeroed = tuple(self.zero_not_safe)
        if "on_change" in self.kwargs:  # the core says so when a zero begins
            self.kwargs["on_change"](frozenset({"zero"}))

    def view(self) -> BenchView:
        if self._zeroed is None or self.current.zero.state == "running":
            return self.current
        if self.zero_gate is not None and not self.zero_gate.is_set():
            # What the core says while a zero runs: not ready, and why.
            return replace(
                self.current,
                zero=ZeroView("running", remaining_seconds=self.zero_seconds),
                ready=False,
                next="",
                waiting=(Reason("zeroing"),),
            )
        # What zero could not bring to zero comes first, then what was lost (as the core does).
        notes = list(self._zeroed)
        seen = {entry.role for entry in notes}
        notes += [e for e in self.current.zero.not_safe if e.role not in seen]
        if notes == list(self.current.zero.not_safe):
            return self.current
        if not notes:
            return replace(self.current, zero=ZeroView("idle"))
        kept = tuple(r for r in self.current.waiting if r.code != "not-safe")
        added = tuple(Reason("not-safe", e.role) for e in notes)
        return replace(
            self.current,
            zero=ZeroView("failed", tuple(notes)),
            ready=False,
            waiting=kept + added,
        )

    def fire(self, *parts: str) -> None:
        self.kwargs["on_change"](frozenset(parts or ("roles",)))


def _action(name: str) -> Callable[..., None]:
    def method(self: StillLive, *args: Any) -> None:
        self.calls.append((name, *args))

    method.__name__ = name
    return method


for _name in ACTIONS:
    setattr(StillLive, _name, _action(_name))


def driver(**changes: Any) -> DriverInfo:
    base = DriverInfo(
        plugin="sim-source-meter",
        driver="sim-source-meter",
        name="Simulated source meter",
        channels=("a", "b"),
        roles=("SourceMeter",),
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
        channels=("smu1:a", "smu1:b"),
        in_use=True,
        problem=None,
    )
    return replace(base, **changes)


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
        needed_by=("Transfer curve",),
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


def view(**changes: Any) -> BenchView:
    """The bench of the reference picture: smu1 connected, gate on a, drain on b, limits set."""
    base = BenchView(
        instruments=(instrument(),),
        roles=(role("gate", "smu1:a"), role("drain", "smu1:b")),
        ready=True,
        next="",
        waiting=(),
        search=SearchView(False),
        drivers=(driver(),),
        zero=ZeroView("idle"),
        problems=(),
    )
    return replace(base, **changes)


# What a role reads on an instrument that is not connected: the core still lists the
# readings, with no value and no time.
DEAD = (
    ReadingView("voltage", "V", None, None),
    ReadingView("current", "A", None, None),
)


def attention_view() -> BenchView:
    """smu2 at SIM::7 is not reachable and gate has no limits."""
    lost = instrument(
        name="smu2",
        address="SIM::7",
        state="not reachable",
        reason="nothing answers at SIM::7",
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
        waiting=(Reason("not-connected", "smu2"), Reason("no-limits", "gate")),
    )


def empty_view() -> BenchView:
    return view(
        instruments=(),
        roles=(),
        ready=False,
        next="add-instrument",
        waiting=(Reason("no-instrument"), Reason("no-channel")),
    )


def nodriver_view() -> BenchView:
    return replace(empty_view(), drivers=())


def add_view() -> BenchView:
    found = (
        Found("sim", "sim-source-meter", "Simulated source meter", "SIM::1",
              "Simulated source meter", True),
        Found("sim", "sim-source-meter", "Simulated source meter", "SIM::2", None, True),
    )  # fmt: skip
    searched = (
        Searched("sim-source-meter", "Simulated source meter", "found", ""),
        Searched("visa-raw", "VISA instrument", "cannot-search", ""),
    )
    return view(
        instruments=(instrument(in_use=False),),
        roles=(),
        ready=False,
        next="choose-channels",
        waiting=(Reason("no-channel"),),
        search=SearchView(False, found, searched),
        drivers=(
            driver(),
            driver(driver="visa-raw", name="VISA instrument", simulated=False,
                   can_search=False, plugin="visa"),
        ),
    )  # fmt: skip


def walking_view() -> BenchView:
    walk = WalkView(2.0, "walking", 4.0)
    return view(
        roles=(
            role("gate", "smu1:a", walk=walk, output=0.8,
                 readings=(ReadingView("voltage", "V", 0.8, READ_AT),
                           ReadingView("current", "A", 1.24e-12, READ_AT))),
            role("drain", "smu1:b"),
        )
    )  # fmt: skip


def warning_view(seconds: float = 7.0) -> BenchView:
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
        waiting=(Reason("no-limits", "gate"),),
        next="",
    )


def accepted_view() -> BenchView:
    return view(
        roles=(
            role(
                "gate", "smu1:a", limits=NO_LIMITS, limits_state="none", accepted=True
            ),
            role("drain", "smu1:b"),
        )
    )


def missing_view() -> BenchView:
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
            Reason("no-instrument"),
            Reason("no-channel"),
            Reason("missing", "gate", "smu9"),
        ),
    )  # fmt: skip


def stuck_notes() -> tuple[NotSafe, ...]:
    return (
        NotSafe("gate", "smu1:a", "lost", 2.0),
        NotSafe("drain", "smu1:b", "failed"),
    )


def problem_view() -> BenchView:
    return view(
        problems=(Problem("damaged-bench", ("/data/Anna/bench.toml.damaged",)),)
    )


def away_view() -> BenchView:
    """gate was set to 2 V by hand and holds (not walking): the quiet line says "set to 2 V"."""
    return view(
        roles=(
            role("gate", "smu1:a", output=2.0,
                 readings=(ReadingView("voltage", "V", 2.0, READ_AT),
                           ReadingView("current", "A", 1.24e-12, READ_AT))),
            role("drain", "smu1:b"),
        )
    )  # fmt: skip


def incomplete_view() -> BenchView:
    """gate has a maximum but no step and no delay: its limits are incomplete."""
    partial = (
        LimitView("max_voltage", "V", 25.0),
        LimitView("max_step", "V", None),
        LimitView("step_delay", "s", None),
    )
    return view(
        roles=(
            role("gate", "smu1:a", limits=partial, limits_state="incomplete",
                 can_set=False, cannot_set_why="no-limits"),
            role("drain", "smu1:b"),
        ),
        ready=False,
        waiting=(Reason("limits-incomplete", "gate"),),
    )  # fmt: skip


def preparing_view() -> BenchView:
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
        waiting=(Reason("connecting", "smu1"),),
    )  # fmt: skip


NEEDS = ("NI-VISA: the vendor driver (https://www.ni.com/visa)",)


def needs_view() -> BenchView:
    """drain is bound to an instrument whose driver needs something installed: not reachable."""
    lost = instrument(
        name="smu2",
        driver="visa-raw",
        driver_name="VISA instrument",
        address="GPIB0::7::INSTR",
        simulated=False,
        state="not reachable",
        reason="NI-VISA is not installed",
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
        waiting=(Reason("not-connected", "smu2"),),
        drivers=(raw, driver()),
    )  # fmt: skip


def sim_off_view() -> BenchView:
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
            Reason("no-instrument"),
            Reason("no-channel"),
            Reason("missing", "gate", "smu1"),
        ),
    )  # fmt: skip


def not_safe_view() -> BenchView:
    """smu1 was lost while gate was at 2 V: gate is not safe, its last value stays on screen."""
    lost = instrument(state="not responding", reason="no answer", channels=())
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
        waiting=(Reason("not-connected", "smu1"), Reason("not-safe", "gate")),
        zero=ZeroView("failed", (NotSafe("gate", "smu1:a", "lost", 2.0),)),
    )  # fmt: skip


def back_view() -> BenchView:
    """smu1 was lost with gate at 2 V and answers again: the gate is still not known to be at zero."""
    return view(
        roles=(
            role("gate", "smu1:a", output=2.0),
            role("drain", "smu1:b"),
        ),
        ready=False,
        waiting=(Reason("not-safe", "gate"),),
        zero=ZeroView("failed", (NotSafe("gate", "smu1:a", "lost", 2.0),)),
    )


def stuck_view() -> BenchView:
    """The same bench when zero is asked for (the leaving sheet picture): the core already
    says "failed" for a lost channel, and `StillLive.zero` then adds what zero could not do."""
    return not_safe_view()


# Every state of the bench screen, by name. The pictures, the focus and the language tests
# all go through this list, so a state added here is drawn and tested everywhere, and
# `tests/test_bench_fake.py` holds each to what the core can say.
STATES: dict[str, Callable[[], BenchView]] = {
    "ready": view,
    "attention": attention_view,
    "empty": empty_view,
    "nodriver": nodriver_view,
    "add": add_view,
    "warning": warning_view,
    "accepted": accepted_view,
    "walking": walking_view,
    "away": away_view,
    "missing": missing_view,
    "incomplete": incomplete_view,
    "preparing": preparing_view,
    "needs": needs_view,
    "sim-off": sim_off_view,
    "notsafe": not_safe_view,
    "back": back_view,
    "stuck": stuck_view,
    "problem": problem_view,
}
