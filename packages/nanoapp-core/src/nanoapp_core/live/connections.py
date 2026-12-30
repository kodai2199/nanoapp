"""The instruments of this PC: adding, renaming, readdressing, removing, connecting, and the search."""

import contextlib
import dataclasses
import functools
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import MappingProxyType

from nanoapp_sdk.kinds import pace
from nanoapp_sdk.spec import DriverSpec

from nanoapp_core import instrument_files, plugins, search, store
from nanoapp_core.instrument_files import InstrumentsError, Instrument
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import Instruments, State, Status
from nanoapp_core.live.parts import Part
from nanoapp_core.live.limits import _limit_error, _NAME
from nanoapp_core.live.walk import _Agent
from nanoapp_core.plugins import Plugin, PluginEntry, PluginNotFound
from nanoapp_core.store import Store
from nanoapp_sdk.problem import Problem


def _placed(
    items: dict[str, Instrument], old: str, item: Instrument
) -> dict[str, Instrument]:
    """`items` with `item` in the place of `old`, or added."""
    if old not in items:
        return {**items, item.name: item}
    return {
        (item.name if key == old else key): (item if key == old else value)
        for key, value in items.items()
    }


def _moved(held: Instrument, disk: Mapping[str, Instrument]) -> bool:
    """The instrument of `held`'s name in `disk` is reached by another driver or address."""
    now = disk.get(held.name, held)
    return (now.driver, now.address) != (held.driver, held.address)


def _saves(change):
    """A change to the instruments file, made under `Connections.saving`."""

    @functools.wraps(change)
    def held(self, *args):
        with self.saving():
            return change(self, *args)

    return held


class Connections(Part):
    """The instruments of the PC: the `Instruments` handle, the latest status of each, the search in progress and its findings, the drivers installed and the names being removed, the instruments file of the PC (`instruments.toml`), the plugins that supply their drivers and the problems found reading the instruments' files. It owns that state; the instrument threads report into it and the actions on instruments go through it."""

    def __init__(
        self,
        lock: threading.RLock,
        env: Mapping[str, object] | None,
        instruments_path,
        plugins,
        simulated,
    ):
        self._lock = lock
        self._instruments_path = Path(instruments_path)
        self._plugins = sorted(plugins, key=lambda p: p.name)
        self._simulated = simulated
        self._file: dict[str, Instrument] = {}
        self._problems: list[Problem] = []
        self.env = dict(env or {})
        self.status: dict[str, Status] = {}
        self.current_search: search.Search | None = None
        self.searching = False
        self.found: list[search.Found] = []
        self.searched: list[search.Searched] = []
        self.drivers: tuple[search.DriverInfo, ...] = ()
        self.instruments: Instruments | None = None
        self.removing: dict[str, threading.Event] = {}  # names being removed
        self._disk: dict[str, Instrument] = {}  # the file as last read
        self._writer = threading.RLock()  # one thread of this app writes the file
        self._writing = False  # and it holds the file against other apps

    def open(self) -> dict[str, Instrument]:
        """Find the drivers, make the `Instruments` for the shown items of the file and
        read their first status; returns those items. Called once, by `open`."""
        self.drivers = tuple(search.drivers(self.plugins, simulated=self.simulated))
        shown = {
            name: item for name, item in self.file.items() if not self.hidden(item)
        }
        self.instruments = Instruments(
            instrument_files.InstrumentSet(shown, {}),
            self.plugins,
            on_change=self.on_status,
            env=self.env,
        )
        self.status = dict(self.instruments.all())
        return shown

    def hold_back(self, name: str, reason: Problem) -> None:
        """Leave `name` not connected, with why."""
        with self._lock:
            self.status[name] = dataclasses.replace(self.status[name], reason=reason)

    @contextlib.contextmanager
    def saving(self) -> Iterator[None]:
        """Hold the file for one change: read again and written with no other save between.
        Taken before the instruments' lock, never under it, so that waiting for another app
        holds up no Stop."""
        with self._writer:
            if self._writing:  # a change made by way of another
                yield
                return
            try:
                with store.saving(self._instruments_path):
                    self._writing = True
                    try:
                        yield
                    finally:
                        self._writing = False
            except TimeoutError:
                raise Refused(Problem("saving-elsewhere")) from None

    @_saves
    def add_instrument(self, name: str, driver: str, address: str) -> None:
        """Add an instrument (name, driver, address) to this PC's file and to the instruments."""
        with self._lock:
            self._life.check_open()
            self.reread()
            text = self.check_name(name)
            ref = driver.strip() if isinstance(driver, str) else ""
            entry, _, _ = self.lookup(ref) if ref else (None, None, None)
            if entry is None or (entry.simulated and not self.simulated):
                raise Refused(Problem("unknown-driver", {"driver": ref}))
            place = address.strip() if isinstance(address, str) else ""
            if not place:
                raise Refused(Problem("empty-address"))
            self._check_address(text, ref, place)
            item = Instrument(text, ref, place, {}, {})
            self.put(item)
            pending = self.removing.get(text)
            if pending is None:
                self.instruments.add(item)
                self.status[text] = self.instruments.status(text)
            else:  # the instrument of that name is still being ended: add behind it
                self.status[text] = Status(
                    text, State.NOT_CONNECTED, driver=item.driver, address=item.address
                )
        agent = self._walks.start_agent(text)
        if pending is not None:
            self._walks.mark_unready(agent)
            self._walks.spawn(text, self._add_op, agent, item, pending)
        self._notify.mark("instruments", "roles", "ready")

    def _check_address(self, name: str, driver: str, address: str) -> None:
        """Refuse an address another instrument of this PC has under the same driver,
        the hidden simulated ones included."""
        for other in self._every():
            if (
                other.name != name
                and other.driver == driver
                and other.address.strip() == address
            ):
                raise Refused(Problem("address-in-use", {"instrument": other.name}))

    def _add_op(
        self, agent: _Agent, item: Instrument, pending: threading.Event
    ) -> None:
        pending.wait(30)
        try:
            self.instruments.add(item)
        except Exception:
            pass
        self._walks.mark_ready(agent)
        agent.wake.set()

    @_saves
    def rename_instrument(self, name: str, new: str) -> None:
        """Rename an instrument; the roles bound to it follow, and the old name stays an alias."""
        with self._lock:
            self._life.check_open()
            self.reread(name)
            old = self.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            text = self.check_name(new, besides=name)
            # the live instrument of that name is still there: it cannot be taken yet
            if any(gone.casefold() == text.casefold() for gone in self.removing):
                raise Refused(Problem("still-removing", {"name": text}))
            if text == name:
                raise Refused(Problem("exists", {"name": text, "what": "instrument"}))
            same = text.casefold() == name.casefold()
            aliases = tuple(a for a in old.aliases if a.casefold() != text.casefold())
            if not same:
                aliases += (name,)
            item = dataclasses.replace(old, name=text, aliases=aliases)
            known = {name.casefold(), *(a.casefold() for a in old.aliases)}
            # before the file: once it holds the new name, nothing seems to walk
            for role in self._channels.roles_on_names(known):
                self._walks.check_still(role)
            self.put(item, replacing=name)
            self._channels.rename_instrument(known, text)
            self._channels.rename_kept(name, text)  # what runs left on follows it
            agent = self._walks.rename_agent(name, text)
            if name in self.status:
                self.status[text] = dataclasses.replace(
                    self.status.pop(name), name=text
                )
        self._walks.spawn_op(agent, self._replace_op, agent, item, False, counted=True)
        self._notify.mark("instruments", "roles", "ready")

    @_saves
    def set_address(self, name: str, address: str) -> None:
        """Give an instrument another address, saved at once; refused while a role on it is away from zero."""
        with self._lock:
            self._life.check_open()
            self.reread(name)
            old = self.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            place = address.strip() if isinstance(address, str) else ""
            if not place:
                raise Refused(Problem("empty-address"))
            if place == old.address:
                return
            self._check_address(name, old.driver, place)
            self._channels.check_detach([name])
            item = dataclasses.replace(old, address=place)
            self.put(item)
            self._channels.forget(
                self._channels.roles_on(name)
            )  # another address, another instrument
            agent = self._walks.agents[name]
            agent.answered = agent.vanished = False
            self._walks.count_op(agent)
            self._walks.count_parting(agent)
        self._walks.spawn_op(agent, self._replace_op, agent, item, True, counted=True)
        self._notify.mark("instruments", "roles", "ready")

    def _replace_op(self, agent: _Agent, item: Instrument, reconnect: bool) -> None:
        """Give the live instrument its new settings; connect again if it was wanted."""
        with agent.lock:
            if reconnect:
                self._walks.drop_run(agent, polite=True)
            try:
                self.instruments.replace(agent.iname, item)
                self._walks.instrument_renamed(agent, item.name)
            except Exception:
                return
            finally:
                if reconnect:
                    self._walks.parted(agent)
        # not `want_connected`: a Disconnect asked meanwhile would be undone by its wish
        if reconnect and agent.want:
            self._connect_op(agent)

    @_saves
    def remove_instrument(self, name: str) -> None:
        """Take an instrument off this PC's file; refused while a role on it is away from zero."""
        with self._lock:
            self._life.check_open()
            self.reread()  # not `name`: one removed elsewhere can be removed here too
            self._check_same(name)
            self.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            self._channels.check_detach([name])
            roles = self._channels.roles_on(name)
            self.remove(name)
            self._channels.forget(roles)
            agent = self._walks.agents.pop(name)
            self.status.pop(name, None)
            gone = self.removing[name] = threading.Event()
        self._walks.wish_not_connected(agent)
        self._walks.spawn(name, self._remove_op, agent, gone)
        self._notify.mark("instruments", "roles", "ready")

    def _remove_op(self, agent: _Agent, gone: threading.Event) -> None:
        with agent.lock:
            self._walks.mark_dead(agent)
            self._walks.drop_run(agent, polite=True)
            try:
                self.instruments.remove(agent.iname)
            except Exception:
                pass
        gone.set()
        with self._lock:
            for key, value in list(self.removing.items()):
                if value is gone:
                    del self.removing[key]
        agent.wake.set()
        self._notify.mark("instruments", "roles", "ready")

    def want_connected(self, agent: _Agent) -> None:
        self._walks.wish_connected(agent)
        if self.state_of(agent.name) in (State.CONNECTING, State.PREPARING):
            return  # one is on its way; another would only queue behind it
        with self._lock:
            if (
                self._loans.loan is not None
                and agent.name in self._loans.loan.instruments
            ):
                return  # lent, so connected: nothing is queued for it
            self._walks.count_op(agent)
        self._walks.spawn_op(agent, self._connect_op, agent, counted=True)

    def _connect_op(self, agent: _Agent) -> None:
        agent.ready.wait(30)

        def wanted() -> bool:
            return agent.want and not self._life.closing and not agent.dead

        for _ in range(3):
            if not wanted():
                return
            try:
                self.instruments.connect(agent.iname, wanted=wanted)
            except KeyError:
                continue
            except Exception:
                return
            break
        with self._lock:  # counted like any disconnect: nothing is raised under it
            # a close that has begun zeroes it, says what it could not, then disconnects it
            if agent.want or self._life.closing:
                return
            self._walks.count_parting(agent)
        self._part(agent)

    def connect(self, name: str | None = None) -> None:
        """Connect one instrument, or every instrument of the instruments; returns at once."""
        with self._lock:
            self._life.check_open()
            if name is not None:
                self.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            names = [name] if name is not None else list(self._walks.agents)
            agents = [self._walks.agents[n] for n in names]
        for agent in agents:
            if agent.broken is not None:
                with self._lock:
                    self._walks.clear_broken(agent)  # a new try
                agent.wake.set()
                self._notify.mark("instruments", "problems", "ready")
            # still connected but not wanted: a disconnect is on its way, and this undoes it
            if self.state_of(agent.name) is not State.CONNECTED or not agent.want:
                self.want_connected(agent)

    def disconnect(self, name: str | None = None) -> None:
        """Disconnect one instrument, or every one; returns at once.

        Refused "output-not-zero" while a channel of it is away from zero: bring the
        outputs to zero first.
        """
        with self._lock:
            self._life.check_open()
            if name is not None:
                self.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            names = [name] if name is not None else list(self._walks.agents)
            self._channels.check_detach(names)
            agents = [self._walks.agents[n] for n in names]
            for (
                agent
            ) in agents:  # with the check: `lend` sees the wish and the op, or neither
                self._walks.wish_not_connected(agent)
                self._walks.count_op(agent)
                self._walks.count_parting(agent)
        self._notify.mark("roles", "ready")  # no channel of it can be set from now on
        for agent in agents:
            self._walks.spawn_op(agent, self._disconnect_op, agent, counted=True)

    def _disconnect_op(self, agent: _Agent) -> None:
        self._part(agent)

    def _part(self, agent: _Agent) -> None:
        """Make a disconnect counted in `parting`; connect again if wanted meanwhile."""
        try:
            self.instruments.disconnect(agent.iname)
        except Exception:
            pass
        try:
            with agent.lock:  # end the run: one on the next worker must not be this one
                self._walks.drop_run(agent, polite=True)
        finally:
            self._walks.parted(agent)
        if agent.want:  # a connect was asked while this one was on its way
            self._connect_op(agent)

    def search(self) -> None:
        """Ask every installed driver which instruments it can find; results come to
        the view. Refused "in-run" while instruments are on loan: a driver's `discover()`
        may scan a bus a run is measuring on (`cancel_search` stays allowed)."""
        with self._lock:
            self._life.check_open()
            self._loans.check_lent(None)
            if self.searching:
                return
            self.searching = True
            self.found, self.searched = [], []
            current = search.Search(
                self.plugins,
                simulated=self.simulated,
                on_found=self._on_found,
                on_searched=self._on_searched,
                on_done=self._on_done,
                env=self.env,
            )
            self.current_search = current
        current.start()
        self._notify.mark("search")

    def _on_found(self, found: search.Found) -> None:
        with self._lock:
            self.found.append(found)
        self._notify.mark("search")

    def _on_searched(self, searched: search.Searched) -> None:
        with self._lock:
            self.searched.append(searched)
        self._notify.mark("search")

    def _on_done(self) -> None:
        with self._lock:
            self.searching = False
        self._notify.mark("search")

    def cancel_search(self) -> None:
        """End a running search for instruments; nothing happens when none runs."""
        with self._lock:
            current = self.current_search if self.searching else None
        if current is not None:
            self._walks.spawn("cancel-search", current.cancel)

    def end_search(self) -> list[threading.Thread]:
        """Cancel the search, if one was started, and return its threads, which end by
        themselves: `close` waits for them."""
        with self._lock:
            current = self.current_search
        if current is None:
            return []
        current.cancel()
        return current.threads()

    def state_of(self, name: str) -> State:
        agent = self._walks.agents.get(name)
        if agent is not None and agent.broken is not None:
            return State.NOT_RESPONDING
        status = self.status.get(name)
        return status.state if status is not None else State.NOT_CONNECTED

    def on_status(self, status: Status) -> None:
        with self._lock:
            before = self.status.get(status.name)
            self.status[status.name] = status
            agents = [a for a in self._walks.agents.values() if a.iname == status.name]
            if status.state is State.CONNECTED and (
                before is None or before.state is not State.CONNECTED
            ):
                for agent in agents:
                    agent.link += 1
                    agent.answered, agent.vanished = True, False
                    self._channels.reconnected(agent.name)
            if status.state in (State.NOT_RESPONDING, State.NOT_REACHABLE):
                for agent in agents:
                    agent.vanished = True
                self.note_lost(status.name)
        for agent in agents:
            agent.wake.set()
        self._notify.mark("instruments", "ready")

    def note_lost(self, name: str) -> None:
        """An instrument was lost: say so for every channel it left away from zero."""
        for role in self._channels.roles_on(name):
            value = self._channels.out_of(role)
            if self._channels.off(role, value):
                self._channels.lose(role)

    # the instruments file of this PC and the plugins' drivers
    @property
    def file(self) -> Mapping[str, Instrument]:
        """The instruments of this PC by name, as the file has them (read-only)."""
        return MappingProxyType(self._file)

    @property
    def plugins(self) -> tuple[Plugin, ...]:
        """The installed plugins, by name."""
        return tuple(self._plugins)

    @property
    def simulated(self) -> bool:
        """The simulated instruments are on."""
        return self._simulated

    @property
    def problems(self) -> tuple[Problem, ...]:
        """What was wrong in the files when they were read."""
        return tuple(self._problems)

    def add_problem(self, problem: Problem) -> None:
        """Note a problem of the files, for the view."""
        self._problems.append(problem)

    def load(self) -> None:
        """Read the instruments file; a damaged one is kept as `.damaged`."""
        try:
            self._file = instrument_files.load_instruments(self._instruments_path)
        except InstrumentsError:
            self._file = {}
            self.set_aside("damaged-instruments", self._instruments_path)
        self._disk = dict(self._file)

    def reread(self, *names: str) -> dict[str, Instrument]:
        """The file as it is now, which another app may have changed: the instruments held
        here take its values, and a change is made on what this returns. One that has another
        driver or address there keeps what is held: those limits are for another device.
        Refused "unreadable-instruments" when the file cannot be read, so that an older copy
        is never written over it, and for one of `names` "not-found" when it is gone from the file,
        "changed-elsewhere" when it is another device there."""
        with self._lock:
            try:
                try:  # `exists` says no for a folder that cannot be entered
                    self._instruments_path.stat()
                except FileNotFoundError:
                    return dict(self._file)
                disk = instrument_files.load_instruments(self._instruments_path)
            except (InstrumentsError, OSError) as error:
                detail = {"detail": str(error)}
                raise Refused(Problem("unreadable-instruments", detail)) from None
            before = self._file
            self._file = {
                name: item if _moved(item, disk) else disk.get(name, item)
                for name, item in before.items()
            }
            if self._file != before:  # the page shows what was saved elsewhere
                self._notify.mark("instruments", "roles", "ready")
            self._disk = disk
            # removed or renamed there: not to be used or brought back
            for name in names:
                if name in self._file and name not in disk:
                    raise Refused(Problem("not-found", {"name": name}))
                self._check_same(name)
            return dict(disk)

    def tightened(self, name: str, channel: str | None, limits: Mapping) -> Mapping:
        """`limits` with the slower pace the file now holds for the channel: what takes an
        output down asks. Changes nothing and never raises: `limits` when it cannot tell."""
        held = self._file.get(name)
        try:
            disk = instrument_files.load_instruments(self._instruments_path)
            theirs = disk[name].limits_for(channel)
        except InstrumentsError, OSError, KeyError:
            return limits
        if held is None or _moved(held, disk):
            return limits
        if _limit_error("step_delay", theirs.get("step_delay")):  # no usable delay
            del theirs["step_delay"]
        (step, delay), (other, wait) = pace(limits), pace(theirs)
        steps = [one for one in (step, other) if one is not None]
        if (min(steps, default=None), max(delay, wait)) == (step, delay):
            return limits
        out = {key: value for key, value in limits.items() if key != "max_rate"}
        if steps:
            out["max_step"] = min(steps)
        return {**out, "step_delay": max(delay, wait)}

    def _check_same(self, name: str) -> None:
        """Refuse a change to an instrument that is another device in the file."""
        if name in self._file and _moved(self._file[name], self._disk):
            raise Refused(Problem("changed-elsewhere", {"name": name}))

    def put(
        self, item: Instrument, replacing: str | None = None
    ) -> dict[str, Instrument]:
        """Save `item` under its name, in place of the instrument `replacing` (a rename) or
        of one of its name; returns the file as it was, for `restore`. Refused "not-saved"
        (and nothing changes) when the file cannot be written."""
        disk = self.reread()
        before = dict(self._file)
        old = item.name if replacing is None else replacing
        self._file = _placed(self._file, old, item)
        self._save(_placed(disk, old, item), before)
        return before

    @_saves
    def set_limit(
        self, name: str, channel: str | None, limit: str, value: float | None
    ) -> None:
        """Set one limit of a channel of instrument ``name`` (None: the whole instrument);
        None clears it. A max_edge above the max_voltage is refused, whichever was
        written last, at either scope. Saved at once; refused "not-saved" (and nothing changes) when the
        file cannot be written."""
        self.reread(name)
        item = self._file[name]
        limits = dict(item.limits)
        table = {k: dict(v) for k, v in item.channel_limits.items()}
        own = limits if channel is None else table.setdefault(channel, {})
        own.pop(limit, None)
        if value is not None:
            own[limit] = value
        if not own and channel is not None:
            del table[channel]
        if limit in ("max_edge", "max_voltage"):
            for key in (None, *table):
                now = {**limits, **table.get(key, {})}
                edge, top = now.get("max_edge"), now.get("max_voltage")
                if edge and top and edge > top:
                    reason = "above-voltage" if limit == "max_edge" else "below-edge"
                    raise Refused(
                        Problem("invalid", {"reason": reason, "max": top, "min": edge})
                    )
        self.put(dataclasses.replace(item, limits=limits, channel_limits=table))

    @_saves
    def set_wired_to(self, name: str, channel: str, label: str) -> None:
        """Wire a channel of instrument ``name`` to ``label`` (free text; empty clears it).
        Saved at once; refused "not-saved" as `put`."""
        with self._lock:
            self._life.check_open()
            self.reread(name)
            item = self.instrument(name)
            if not isinstance(channel, str) or not isinstance(label, str):
                raise Refused(Problem("invalid", {"reason": "not-text"}))
            wired = {k: v for k, v in item.wired_to.items() if k != channel}
            if label.strip():
                wired[channel] = label.strip()
            self.put(dataclasses.replace(item, wired_to=wired))
            self._notify.mark("instruments", "roles", "ready")

    @_saves
    def set_switch(self, name: str, channel: str, switch: str, on: bool) -> None:
        """Set one declared switch of a channel; saved at once, refused as ``put`` does."""
        with self._lock:
            self._life.check_open()
            self.reread(name)
            item = self.instrument(name)
            spec = self.declares(self.lookup(item.driver)[0])
            if not spec or switch not in spec.switches:
                raise Refused(Problem("not-found", {"name": switch}))
            chosen = {**item.switches.get(channel, {}), switch: on}
            table = {**item.switches, channel: chosen}
            self.put(dataclasses.replace(item, switches=table))
        self._notify.mark("instruments", "roles", "ready")

    def remove(self, name: str) -> None:
        """Take the instrument off the file; refused "not-saved" when it cannot be written."""
        disk = self.reread()
        before = dict(self._file)
        del self._file[name]
        disk.pop(name, None)
        self._save(disk, before)

    def hidden(self, instrument: Instrument) -> bool:
        """A simulated instrument, while the simulated ones are off."""
        if self._simulated:
            return False
        entry, _, _ = self.lookup(instrument.driver)
        return entry is not None and entry.simulated

    def lookup(
        self, driver: str
    ) -> tuple[PluginEntry | None, Plugin | None, Problem | None]:
        """The entry and plugin a driver text names, else why not: a `Problem`."""
        try:
            entry = plugins.resolve(self._plugins, driver, "driver")
        except PluginNotFound as error:
            return None, None, error.problem
        plugin = next(p for p in self._plugins if p.name == entry.plugin)
        return entry, plugin, plugins.wrong_system(plugin, plugins.current_system())

    def names(self) -> dict[str, str]:
        """Every name and alias, lower case, to the instrument's current name."""
        names: dict[str, str] = {}
        for name in self._file:
            names[name.casefold()] = name
        for name, item in self._file.items():
            for alias in item.aliases:
                names.setdefault(alias.casefold(), name)
        return names

    def instrument(self, name: str) -> Instrument:
        item = self._file.get(name) if isinstance(name, str) else None
        if item is None or self.hidden(item):
            raise Refused(Problem("not-found", {"name": name}))
        return item

    def check_name(self, new: str, *, besides: str | None = None) -> str:
        text = new.strip() if isinstance(new, str) else ""
        if not text:
            raise Refused(Problem("empty-name"))
        if not _NAME.fullmatch(text):
            raise Refused(Problem("bad-name", {"name": text}))
        taken = {}
        for item in self._every():
            if item.name == besides:
                continue
            taken[item.name.casefold()] = item.name
            for alias in item.aliases:
                taken[alias.casefold()] = item.name
        if text.casefold() in taken:
            raise Refused(Problem("exists", {"name": text, "what": "instrument"}))
        return text

    def _every(self) -> tuple[Instrument, ...]:
        """The instruments of the file and the held ones: both, where they differ."""
        return (*self._disk.values(), *self._file.values())

    def _save(
        self, written: dict[str, Instrument], before: dict[str, Instrument]
    ) -> None:
        try:
            instrument_files.save_instruments(self._instruments_path, written)
            self._disk = written
        except (InstrumentsError, OSError) as error:
            self._file = before
            raise Refused(Problem("not-saved", {"detail": str(error)})) from None

    def declares(self, entry: PluginEntry | None) -> DriverSpec | None:
        """What a driver entry declares, or None (no driver)."""
        return None if entry is None else entry.spec

    def set_aside(self, code: str, path: Path) -> None:
        """Keep a file the instruments cannot read beside itself; say where it went."""
        try:
            moved = Store(path, None, "toml").set_aside()
        except OSError:
            moved = None
        self._problems.append(Problem(code, {"moved": str(moved) if moved else ""}))
