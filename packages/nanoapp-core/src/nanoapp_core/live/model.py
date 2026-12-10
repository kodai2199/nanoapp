"""The bench's model: the state one `LiveBench` keeps under its lock, its two files, and the lookups
that read it."""

import itertools
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from nanoapp_core import bench, search
from nanoapp_core.errors import BenchRefused
from nanoapp_core.instruments import Instruments, Status
from nanoapp_core.live.channels import Channels
from nanoapp_core.live.levels import Levels
from nanoapp_core.live.life import Lifecycle
from nanoapp_core.live.loans import _Lent
from nanoapp_core.live.notify import Notifier
from nanoapp_core.live.registry import Registry
from nanoapp_core.live.views import (
    BenchView,
    NotSafe,
)
from nanoapp_core.live.walk import _Agent
from nanoapp_core.plugins import Plugin


class _Model:
    """The state of a bench and what reads it: files, roles, bindings, the checks before an action."""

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
        self._read_every = read_every
        self._clock = clock
        self._env = dict(env or {})
        self._wait = wait or (lambda event, seconds: event.wait(seconds))

        self._lock = threading.RLock()  # the model; never held across a call out
        self._status: dict[str, Status] = {}
        self._agents: dict[str, _Agent] = {}
        self._search: search.Search | None = None
        self._searching = False
        self._found: list[search.Found] = []
        self._searched: list[search.Searched] = []
        self._drivers: tuple[search.DriverInfo, ...] = ()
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

        self._cache: BenchView | None = None
        self._cache_version = -1
        self._notify = Notifier(self._lock, on_change=on_change)
        self._life = Lifecycle(self._lock)
        self._registry = Registry(
            self._lock,
            instruments_path=instruments_path,
            plugins=plugins,
            simulated=simulated,
        )
        self._levels = Levels(self._lock, warning_seconds=warning_seconds)
        self._channels = Channels(self._lock, bench_path=bench_path, seed=seed)
        self._wire_parts()

    def open(self) -> None:
        """Load the two files (a damaged one is kept as `.damaged`), seed the project's,
        and connect what the project uses. Returns at once; connecting goes on behind."""
        self._life.begin_open()
        try:
            self._open()
        finally:
            self._life.end_open()

    def _open(self) -> None:
        self._registry.load()
        self._channels.load()
        self._channels.read_roles()
        self._drivers = tuple(
            search.drivers(self._registry.plugins, simulated=self._registry.simulated)
        )
        shown = {
            name: item
            for name, item in self._registry.file.items()
            if not self._registry.hidden(item)
        }
        self._instruments = Instruments(
            bench.Bench(shown, {}),
            self._registry.plugins,
            on_change=self._on_status,
            env=self._env,
        )
        self._status = dict(self._instruments.all())
        self._notify.start()
        for name in shown:
            self._start_agent(name)
        for name in self._channels.used_instruments():
            self._want_connected(self._agents[name])
        self._notify.mark("instruments", "roles", "ready", "problems")

    def _check_lent_role(self, role: str) -> None:
        """Refuse "in-run" what touches a role on loan, or any role on a lent instrument."""
        loan = self._loan
        if loan is None:
            return
        target = self._channels.target(role)
        if role in loan.roles or (
            target is not None and target.instrument in loan.instruments
        ):
            raise BenchRefused("in-run", role)

    def _check_lent(self, name: str | None) -> None:
        """Refuse "in-run" what touches instrument `name`; None means every instrument."""
        loan = self._loan
        if loan is not None and (name is None or name in loan.instruments):
            raise BenchRefused("in-run", name)

    def _check_idle(self) -> None:
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")

    def _check_still(self, role: str) -> None:
        """The role may be changed: nothing walks it and nothing zeroes."""
        if self._zero_state == "running":
            raise BenchRefused("busy", "zeroing")
        if self._walking(role):
            raise BenchRefused("busy", role)
