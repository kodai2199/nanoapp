"""What the jobs off the GUI thread share (`_Task`) and what they read: names in the instruments file, last-resort worker kill."""

from __future__ import annotations

import os
import signal
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from nanoapp_core import instrument_files as instrument_files_module
from nanoapp_core import plugins as plugins_module
from nanoapp_core.live import LiveInstruments
from nanoapp_core.settings import instruments_path, plugin_folders

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges.authors import Authors
from nanoapp.bridges.context import AppContext, log


class _Task:
    """What one step the bridge runs off the GUI thread (opening, zeroing or closing the
    live instruments) shares with its thread; the thread itself is the kit's `launch`.

    A task can be abandoned while it runs (a person left before the open ended): its result
    is not heard (`drop_launches`) and a set of instruments it opened is closed by its own thread.
    """

    def __init__(self, kind: str, key: tuple | None = None, gen: int = 0) -> None:
        self.kind = kind
        self.key = key  # an open's: what it opens
        self.gen = gen  # an open's: the core's calls of these instruments say so
        self.live: Any = None  # the live instruments, soon or already
        self.opened = False  # an open that came through: `live` is open
        self.names: set[str] = set()  # the names in this PC's instruments file
        self.waited: set[Path] = set()  # an open's: the plugins in use it waits for
        self.lock = threading.Lock()
        self.ended = False
        self.abandoned = False
        self.stop = threading.Event()  # ends an open's wait for the plugins

    def end(self) -> bool:
        """The thread's work is over; True when it was abandoned meanwhile."""
        with self.lock:
            self.ended = True
            return self.abandoned

    def abandon(self) -> bool:
        """Give the task up; False if it ended already (its result is on the way)."""
        with self.lock:
            if self.ended:
                return False
            self.abandoned = True
            self.stop.set()
            return True


ZERO_POLL = 0.02  # how often the wait for a zero looks at the view


def _file_names(path: Any) -> set[str]:
    """Every name and alias in this PC's instruments file, lower-cased (nothing on any failure)."""
    try:
        items = instrument_files_module.load_instruments(path)
    except OSError, instrument_files_module.InstrumentsError:
        return set()
    names = set()
    for name, item in items.items():
        names.add(name.casefold())
        names.update(alias.casefold() for alias in item.aliases)
    return names


def _await_readings(
    context: AppContext,
    authors: Authors,
    stop: threading.Event,
    waited: Callable[[set[Path]], None] | None = None,
) -> None:
    """Wait for the plugins being read; for one whose environment is being made only when an
    instrument of this PC uses it."""
    try:
        items = instrument_files_module.load_instruments(
            instruments_path(context.folders.settings)
        )
    except OSError, instrument_files_module.InstrumentsError:
        items = {}
    used = {str(item.driver).partition(":")[0] for item in items.values()}
    folders = plugin_folders(
        context.folders.settings, context.app_root, shipped=shipped_plugins()
    )
    names = {p.home: p.name for p in plugins_module.find(folders) if p.home}
    if waited is not None:  # for the window: the ones an instrument here uses
        waited({home for home, name in names.items() if name in used})

    reader = authors.reader
    if reader is None:
        return

    def read(home: Path) -> bool:
        state = reader.pending(home)
        return not state or (state == "preparing" and names.get(home) not in used)

    reader.wait(stop, lambda: all(map(read, authors.homes())))


def _end_workers(live: Any) -> None:
    """Last resort: end the worker processes `live` reports (the app is quitting)."""
    try:
        pids = list(live.pids())
    except Exception:  # last resort at quit: whatever the core says, go on without it
        return
    for pid in pids:
        try:
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
    log.warning("Instruments workers ended by pid at quit: %s", pids)


def open_work(
    context: AppContext,
    key: tuple,
    gen: int,
    notify: Callable[[int], None],
    changing: Callable[[], Iterable[str]],
    authors: Authors | None = None,
) -> Callable[[_Task], Any]:
    """The body of an open: find the plugins, make the live instruments and open it.

    `notify` is what the core's threads call (the notifier's, never the bridge's); the instruments
    of a plugin that `changing` names (asked after the wait) are not connected."""
    factory = context.live_factory or LiveInstruments
    names_path = instruments_path(context.folders.settings)

    def work(task: _Task) -> Any:
        def waited(homes: set[Path]) -> None:
            task.waited = homes
            notify(gen)  # what is already being prepared shows without a new event

        task.names = _file_names(names_path)
        if authors is not None:
            _await_readings(context, authors, task.stop, waited)
            if task.stop.is_set():  # the project was left: no instrument is touched
                return None
        held = set(changing())
        found = plugins_module.find(
            plugin_folders(
                context.folders.settings,
                context.app_root,
                shipped=shipped_plugins(),
            )
        )
        live = factory(
            instruments_path=names_path,
            plugins=found,
            simulated=key[2],
            on_change=lambda parts: notify(gen),
            changing=held,
        )
        task.live = live
        try:
            live.open()
        except BaseException:
            try:
                live.close()
            except Exception:  # the open's own failure is what is told
                log.exception("A set of instruments that failed to open did not close")
            raise
        task.opened = True
        return live

    return work


def zero_work(live: Any) -> Callable[[_Task], Any]:
    """The body of the first phase of leaving: every output to zero, waited for through the view."""

    def work(task: _Task) -> Any:
        live.zeroing.zero()
        while not task.abandoned:
            zero = live.view().zero
            if zero.state != "running":
                if zero.state == "failed" and not zero.not_safe:
                    raise RuntimeError("the zero failed")
                return zero.not_safe
            time.sleep(ZERO_POLL)
        return ()

    return work


def close_work(
    live: Any, ended: Callable[[], None], wait_connects: bool
) -> Callable[[_Task], Any]:
    """The body of the second phase: a going run ends first, then the instruments are closed."""

    def close(task: _Task) -> Any:
        ended()
        return live.close(wait_connects=wait_connects)

    return close
