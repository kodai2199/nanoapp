"""A fake live bench: fixed views and no worker, for the bench pictures (`shots.py`) and the screen tests.

Nothing here opens an instrument or starts a process; every view is plain data from `nanoapp_core.live`.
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

    def view(self) -> BenchView:
        if self._zeroed is None or self.current.zero != ZeroView("idle"):
            return self.current
        if self.zero_gate is not None and not self.zero_gate.is_set():
            return replace(self.current, zero=ZeroView("running"))
        state = "failed" if self._zeroed else "idle"
        return replace(self.current, zero=ZeroView(state, self._zeroed))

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


def role(
    name: str = "gate", channel: str | None = "smu1:a", **changes: Any
) -> RoleView:
    on_a = name == "gate"
    base = RoleView(
        name=name,
        kind="SourceMeter",
        needed_by=("Transfer curve",),
        channel=channel,
        choices=(
            Choice("smu1:a", "smu1", "a", "gate"),
            Choice("smu1:b", "smu1", "b", "drain"),
        ),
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
    choices = (
        Choice("smu1:a", "smu1", "a", "gate"),
        Choice("smu2:a", "smu2", "a", "drain"),
    )
    return view(
        instruments=(instrument(), lost),
        roles=(
            role("gate", "smu1:a", choices=choices, limits=NO_LIMITS, limits_state="none"),
            role("drain", "smu2:a", choices=choices, readings=(), can_set=False,
                 cannot_set_why="smu2 is not connected"),
        ),
        ready=False,
        next="connect",
        waiting=(Reason("not-connected", "smu2"), Reason("no-limits", "gate")),
    )  # fmt: skip


def empty_view() -> BenchView:
    return view(
        instruments=(),
        roles=(),
        ready=False,
        next="add-instrument",
        waiting=(Reason("no-instrument"),),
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
        instruments=(instrument(),),
        roles=(),
        ready=False,
        next="choose-channels",
        waiting=(Reason("no-channel"),),
        search=SearchView(False, found, searched),
        drivers=(
            driver(),
            driver(driver="visa-raw", name="VISA instrument", simulated=False, can_search=False,
                   plugin="visa"),
        ),
    )  # fmt: skip


def walking_view() -> BenchView:
    walk = WalkView(2.0, "walking")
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
            role("gate", "smu9:a", missing=("not-on-this-pc", "smu9"), readings=(), can_set=False,
                 cannot_set_why="smu9 is not on this PC", choices=()),
            role("drain", None, limits_state="not-needed", limits=(), readings=(), can_set=False,
                 cannot_set_why="no channel chosen", choices=()),
        ),
        ready=False,
        next="add-instrument",
        waiting=(Reason("missing", "gate", "smu9"),),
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
