"""The instruments of this PC: adding, renaming, readdressing, removing, connecting, and the search."""

import dataclasses
import threading

from nanoapp_core import search
from nanoapp_core.bench import Instrument
from nanoapp_core.errors import BenchRefused
from nanoapp_core.instruments import State, Status
from nanoapp_core.live.walk import _Agent


class _Instrumenting:
    """Actions on the instruments and the search for new ones."""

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
        self._notify.mark("instruments", "roles", "ready")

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
            self._kept = {  # what runs left on follows the instrument
                (text if key[0] == name else key[0], key[1]): (
                    dataclasses.replace(kept, instrument=text)
                    if key[0] == name
                    else kept
                )
                for key, kept in self._kept.items()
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
        self._notify.mark("instruments", "roles", "ready")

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
        self._notify.mark("instruments", "roles", "ready")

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
        self._notify.mark("instruments", "roles", "ready")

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
        self._notify.mark("instruments", "roles", "ready")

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
                self._notify.mark("instruments", "problems", "ready")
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
            current = search.Search(
                self._plugins,
                simulated=self._simulated,
                on_found=self._on_found,
                on_searched=self._on_searched,
                on_done=self._on_done,
                env=self._env,
            )
            self._search = current
        current.start()
        self._notify.mark("search")

    def _on_found(self, found: search.Found) -> None:
        with self._lock:
            self._found.append(found)
        self._notify.mark("search")

    def _on_searched(self, searched: search.Searched) -> None:
        with self._lock:
            self._searched.append(searched)
        self._notify.mark("search")

    def _on_done(self) -> None:
        with self._lock:
            self._searching = False
        self._notify.mark("search")

    def cancel_search(self) -> None:
        """End a running search for instruments; nothing happens when none runs."""
        with self._lock:
            current = self._search if self._searching else None
        if current is not None:
            self._spawn("cancel-search", current.cancel)
