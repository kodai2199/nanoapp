"""The bench's model: the state one `LiveBench` keeps under its lock, its two files, and the lookups
that read it."""

import dataclasses
import itertools
import os
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from nanoapp_sdk.tooling.manifest import DriverSpec, KindSpec

from nanoapp_core import bench, plugins, search
from nanoapp_core.bench import BenchError, Instrument, ProjectRole
from nanoapp_core.errors import BenchRefused
from nanoapp_core.instruments import Instruments, Status
from nanoapp_core.live.limits import (
    _NAME,
    _limit_error,
)
from nanoapp_core.live.loans import _Lent
from nanoapp_core.live.records import _Kept, _RoleInfo, _Target
from nanoapp_core.live.views import (
    BenchView,
    KeptChannel,
    NotSafe,
    Problem,
)
from nanoapp_core.live.walk import _Agent
from nanoapp_core.names import plain_text
from nanoapp_core.plugins import Plugin, PluginEntry, PluginNotFound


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
        self._kinds: dict[str, KindSpec] = {}
        self._status: dict[str, Status] = {}
        self._agents: dict[str, _Agent] = {}
        self._readings: dict[str, dict[str, tuple[float | None, float]]] = {}
        self._out: dict[str, float] = {}  # role -> the last voltage the bench set
        self._lost: dict[
            str, float | None
        ] = {}  # role -> its value when the instrument was lost (None: not known)
        self._lost_why: dict[str, str] = {}  # role -> why, when not just "lost"
        # (instrument, channel) -> what a run left on there (M6.4 D6)
        self._kept: dict[tuple[str, str | None], _Kept] = {}
        self._accepted: set[str] = set()
        self._warned: dict[str, float] = {}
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

        self._version = 0
        self._cache: BenchView | None = None
        self._cache_version = -1
        self._pending: set[str] = set()
        self._notify_wake = threading.Event()
        self._notify_lock = threading.RLock()
        self._silent = False
        self._notifier: threading.Thread | None = None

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
            self._file = bench.load_instruments(self._instruments_path)
        except BenchError:
            self._file = {}
            self._set_aside("damaged-instruments", self._instruments_path)
        try:
            bench.seed_project(self._bench_path, self._seed)
        except OSError:
            pass
        try:
            project = bench.load_project(self._bench_path)
            self._project = dict(project.roles)
        except BenchError:
            self._project = {}
            self._set_aside("damaged-bench", self._bench_path)
        self._read_roles()
        self._drivers = tuple(search.drivers(self._plugins, simulated=self._simulated))
        shown = {
            name: item for name, item in self._file.items() if not self._hidden(item)
        }
        self._instruments = Instruments(
            bench.Bench(shown, {}),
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
        moved = bench.keep_damaged(path)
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
                for item in entry.spec.roles:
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
                    channels=(bench.ProjectChannel(held.channel, held.limits),),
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

    def _kind_declared(self, name: str) -> KindSpec:
        """The kind as the first installed driver that declares it describes it.

        A role is read before any driver is bound, so the declaration of the driver that ends
        up bound is not known yet; a kind nobody declares is a bare name (nothing can bind it).
        """
        for plugin in self._plugins:
            for entry in plugin.entries:
                if entry.kind != "driver":
                    continue
                found = entry.spec.kind_named(name)
                if found is not None:
                    return found
        return KindSpec(name)

    def _bound_methods(
        self, info: _RoleInfo, target: _Target
    ) -> tuple[str, ...] | None:
        """The methods the bound instrument's driver declares for the role's kind."""
        item = self._file.get(target.instrument) if target.instrument else None
        offer = self._declares(self._lookup(item.driver)[0]) if item else None
        found = offer.kind_named(info.kind) if offer else None
        return found.methods if found is not None else None

    def _declares(self, entry: PluginEntry | None) -> DriverSpec | None:
        """What a driver entry declares, or None (no driver)."""
        return None if entry is None else entry.spec

    def _lookup(
        self, driver: str
    ) -> tuple[PluginEntry | None, Plugin | None, str | None]:
        """The entry and plugin a driver text names, else a plain reason why not."""
        try:
            entry = plugins.resolve(self._plugins, driver, "driver")
        except PluginNotFound as error:
            return None, None, str(error)
        plugin = next(p for p in self._plugins if p.name == entry.plugin)
        system = plugins.current_system()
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

    def _kind_for(self, role: str, name: str | None = None) -> KindSpec:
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
                found = found.kind_named(kind) if found is not None else None
                if found is not None:
                    return found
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
            and not self._keep_only(role)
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
            bench.save_instruments(self._instruments_path, self._file)
        except (BenchError, OSError) as error:
            self._file = before
            raise BenchRefused("not-saved", str(error)) from None

    def _save_project(self, before: dict[str, ProjectRole]) -> None:
        try:
            bench.save_project(self._bench_path, bench.ProjectBench(self._project))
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
        if self._keep_only(role):  # a kind that only keeps is never away
            return False
        return role in self._lost or self._off(role, self._out.get(role))

    def _keep_only(self, role: str) -> bool:
        """The role's kind ends only by "keep": it is always in that state, as Raw is."""
        try:
            ends = self._kind_for(role).at_end
        except BenchRefused:
            return False
        return bool(ends) and "zero" not in ends

    def _kept_for(self, role: str) -> _Kept | None:
        """What a run left the role's channel at, while it stays kept. Caller holds the lock."""
        with self._lock:
            target = self._target(role)
            if target is None:
                return None
            return self._kept.get((target.instrument, target.channel))

    def _clear_kept(self, role: str) -> None:
        """The channel is not kept any more: the bench owns its value again."""
        with self._lock:
            for key in [k for k, h in self._kept.items() if h.role == role]:
                del self._kept[key]
        self._mark("roles", "ready")

    def kept(self) -> list[KeptChannel]:
        """The channels a run left on that the bench has not taken back, for the quit
        question; a kind that only keeps is left out (it is always in that state)."""
        with self._lock:
            return sorted(
                (
                    KeptChannel(h.instrument, h.channel, h.value, h.unit, h.run, h.role)
                    for h in self._kept.values()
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
            for key in [k for k, h in self._kept.items() if h.role == role]:
                del self._kept[key]
