"""The instruments of this PC: adding, renaming, readdressing, removing, connecting, and the search."""

import dataclasses
import threading
from collections.abc import Mapping
from typing import TYPE_CHECKING

from nanoapp_core import bench, search
from nanoapp_core.bench import Instrument
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import Instruments, State, Status
from nanoapp_core.live.walk import _Agent
from nanoapp_sdk.problem import Problem

if TYPE_CHECKING:
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.levels import Levels
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.registry import Registry
    from nanoapp_core.live.walk import Walks
    from nanoapp_core.live.zero import Zeroing


class Connections:
    """The instruments of the PC: the `Instruments` handle, the latest status of each, the search in progress and its findings, the drivers installed and the names being removed. It owns that state; the instrument threads report into it and the actions on instruments go through it."""

    def __init__(self, lock: threading.RLock, env: Mapping[str, object] | None):
        self._lock = lock
        self.env = dict(env or {})
        self.status: dict[str, Status] = {}
        self.current_search: search.Search | None = None
        self.searching = False
        self.found: list[search.Found] = []
        self.searched: list[search.Searched] = []
        self.drivers: tuple[search.DriverInfo, ...] = ()
        self.instruments: Instruments | None = None
        self.removing: dict[str, threading.Event] = {}  # names being removed

    def wire(
        self,
        *,
        channels: "Channels",
        levels: "Levels",
        life: "Lifecycle",
        loans: "Loans",
        notify: "Notifier",
        registry: "Registry",
        walks: "Walks",
        zeroing: "Zeroing",
    ) -> None:
        """The parts this one calls: set once, before `open`."""
        self._channels = channels
        self._levels = levels
        self._life = life
        self._loans = loans
        self._notify = notify
        self._registry = registry
        self._walks = walks
        self._zeroing = zeroing

    def open(self) -> dict[str, Instrument]:
        """Find the drivers, make the `Instruments` for the shown items of the file and
        read their first status; returns those items. Called once, by `open`."""
        self.drivers = tuple(
            search.drivers(self._registry.plugins, simulated=self._registry.simulated)
        )
        shown = {
            name: item
            for name, item in self._registry.file.items()
            if not self._registry.hidden(item)
        }
        self.instruments = Instruments(
            bench.Bench(shown, {}),
            self._registry.plugins,
            on_change=self.on_status,
            env=self.env,
        )
        self.status = dict(self.instruments.all())
        return shown

    def add_instrument(self, name: str, driver: str, address: str) -> None:
        """Add an instrument (name, driver, address) to this PC's file and to the bench."""
        with self._lock:
            self._life.check_open()
            text = self._registry.check_name(name)
            ref = driver.strip() if isinstance(driver, str) else ""
            entry, _, _ = self._registry.lookup(ref) if ref else (None, None, None)
            if entry is None or (entry.simulated and not self._registry.simulated):
                raise Refused(Problem("unknown-driver", {"driver": ref}))
            place = address.strip() if isinstance(address, str) else ""
            if not place:
                raise Refused(Problem("empty-address"))
            self._check_address(text, ref, place)
            item = Instrument(text, ref, place, {}, {})
            self._registry.put(item)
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
        for other in self._registry.file.values():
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

    def rename_instrument(self, name: str, new: str) -> None:
        """Rename an instrument; the roles bound to it follow, and the old name stays an alias."""
        with self._lock:
            self._life.check_open()
            old = self._registry.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            text = self._registry.check_name(new, besides=name)
            if text == name:
                raise Refused(Problem("exists", {"name": text, "what": "instrument"}))
            same = text.casefold() == name.casefold()
            aliases = tuple(a for a in old.aliases if a.casefold() != text.casefold())
            if not same:
                aliases += (name,)
            item = dataclasses.replace(old, name=text, aliases=aliases)
            known = {name.casefold(), *(a.casefold() for a in old.aliases)}
            before_file = self._registry.put(item, replacing=name)
            try:
                self._channels.rename_instrument(known, text)
            except Refused:
                self._registry.restore(before_file)
                raise
            self._levels.rename_instrument(name, text)  # what runs left on follows it
            agent = self._walks.rename_agent(name, text)
            if name in self.status:
                self.status[text] = dataclasses.replace(
                    self.status.pop(name), name=text
                )
        self._walks.spawn_op(agent, self._replace_op, agent, item, False, counted=True)
        self._notify.mark("instruments", "roles", "ready")

    def set_address(self, name: str, address: str) -> None:
        """Give an instrument another address, saved at once; refused while a role on it is away from zero."""
        with self._lock:
            self._life.check_open()
            old = self._registry.instrument(name)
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
            self._registry.put(item)
            self._levels.forget(
                self._channels.roles_on(name)
            )  # another address, another instrument
            agent = self._walks.agents[name]
            self._walks.count_op(agent)
        self._walks.spawn_op(agent, self._replace_op, agent, item, True, counted=True)
        self._notify.mark("instruments", "roles", "ready")

    def _replace_op(self, agent: _Agent, item: Instrument, reconnect: bool) -> None:
        """Give the live instrument its new settings; connect again if it was wanted."""
        with agent.lock:
            was = self._walks.status_state(agent) is State.CONNECTED
            if reconnect:
                self._walks.drop_run(agent, polite=True)
            try:
                self.instruments.replace(agent.iname, item)
                self._walks.instrument_renamed(agent, item.name)
            except Exception:
                return
        if reconnect and (was or agent.want):
            self.want_connected(agent)

    def remove_instrument(self, name: str) -> None:
        """Take an instrument off this PC's file; refused while a role on it is away from zero."""
        with self._lock:
            self._life.check_open()
            self._registry.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            self._channels.check_detach([name])
            roles = self._channels.roles_on(name)
            self._registry.remove(name)
            self._levels.forget(roles)
            agent = self._walks.take_agent(name)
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
        for _ in range(3):
            if not agent.want or self._life.closing or agent.dead:
                return
            try:
                self.instruments.connect(agent.iname)
            except KeyError:
                continue
            except Exception:
                return
            break
        if not agent.want:
            try:
                self.instruments.disconnect(agent.iname)
            except Exception:
                pass

    def connect(self, name: str | None = None) -> None:
        """Connect one instrument, or every one in use; returns at once."""
        with self._lock:
            self._life.check_open()
            if name is not None:
                self._registry.instrument(name)
            self._loans.check_lent(name)
            self._zeroing.check_idle()
            names = [name] if name is not None else self._channels.used_instruments()
            agents = [self._walks.agents[n] for n in names]
        for agent in agents:
            if agent.broken is not None:
                with self._lock:
                    self._walks.clear_broken(agent)  # a new try
                agent.wake.set()
                self._notify.mark("instruments", "problems", "ready")
            if self.state_of(agent.name) is not State.CONNECTED:
                self.want_connected(agent)

    def disconnect(self, name: str | None = None) -> None:
        """Disconnect one instrument, or every one; returns at once.

        Refused "output-not-zero" while a channel of it is away from zero: bring the
        outputs to zero first.
        """
        with self._lock:
            self._life.check_open()
            if name is not None:
                self._registry.instrument(name)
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
        for agent in agents:
            self._walks.spawn_op(agent, self._disconnect_op, agent, counted=True)

    def _disconnect_op(self, agent: _Agent) -> None:
        try:
            self.instruments.disconnect(agent.iname)
        except Exception:
            pass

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
                self._registry.plugins,
                simulated=self._registry.simulated,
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
            self.status[status.name] = status
            agents = [a for a in self._walks.agents.values() if a.iname == status.name]
            if status.state in (State.NOT_RESPONDING, State.NOT_REACHABLE):
                self.note_lost(status.name)
        for agent in agents:
            agent.wake.set()
        self._notify.mark("instruments", "ready")

    def note_lost(self, name: str) -> None:
        """An instrument was lost: say so for every channel it left away from zero."""
        for role in self._channels.roles_on(name):
            value = self._levels.out_of(role)
            if self._levels.off(role, value):
                self._levels.lose(role)
