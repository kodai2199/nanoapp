"""The instruments file of this PC and the plugins' drivers: what instruments the bench can name."""

import os
import threading
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from nanoapp_sdk.tooling.manifest import DriverSpec

from nanoapp_core import bench, plugins
from nanoapp_core.bench import BenchError, Instrument
from nanoapp_core.errors import Refused
from nanoapp_core.live.limits import (
    _NAME,
)
from nanoapp_core.plugins import Plugin, PluginEntry, PluginNotFound
from nanoapp_sdk.problem import Problem


class Registry:
    """The instruments of this PC (`instruments.toml`), the plugins that supply their drivers, and the problems found reading the bench's files. It calls no other part; the others read it."""

    def __init__(self, lock: threading.RLock, instruments_path, plugins, simulated):
        self._lock = lock
        self._instruments_path = Path(instruments_path)
        self._plugins = sorted(plugins, key=lambda p: p.name)
        self._simulated = simulated
        self._file: dict[str, Instrument] = {}
        self._problems: list[Problem] = []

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
            self._file = bench.load_instruments(self._instruments_path)
        except BenchError:
            self._file = {}
            self.set_aside("damaged-instruments", self._instruments_path)

    def put(
        self, item: Instrument, replacing: str | None = None
    ) -> dict[str, Instrument]:
        """Save `item` under its name, in place of the instrument `replacing` (a rename) or
        of one of its name; returns the file as it was, for `restore`. Refused "not-saved"
        (and nothing changes) when the file cannot be written."""
        before = dict(self._file)
        old = item.name if replacing is None else replacing
        if old in self._file:
            self._file = {
                (item.name if key == old else key): (item if key == old else value)
                for key, value in self._file.items()
            }
        else:
            self._file[item.name] = item
        self._save(before)
        return before

    def remove(self, name: str) -> None:
        """Take the instrument off the file; refused "not-saved" when it cannot be written."""
        before = dict(self._file)
        del self._file[name]
        self._save(before)

    def restore(self, before: dict[str, Instrument]) -> None:
        """Put the file back as `put` returned it (the file on disk is not rewritten)."""
        self._file = before

    def hidden(self, instrument: Instrument) -> bool:
        """A simulated instrument, while the simulated ones are off."""
        if self._simulated:
            return False
        entry, _, _ = self.lookup(instrument.driver)
        return entry is not None and entry.simulated

    def lookup(
        self, driver: str
    ) -> tuple[PluginEntry | None, Plugin | None, plugins.Coded | None]:
        """The entry and plugin a driver text names, else why not: a plain reason with its code
        and facts (`plugins.Problem`)."""
        try:
            entry = plugins.resolve(self._plugins, driver, "driver")
        except PluginNotFound as error:
            return None, None, plugins.Problem(str(error), error.code, **error.facts)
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
        for name, item in self._file.items():
            if name == besides:
                continue
            taken[name.casefold()] = name
            for alias in item.aliases:
                taken[alias.casefold()] = name
        if text.casefold() in taken:
            raise Refused(Problem("exists", {"name": text}))
        return text

    def _save(self, before: dict[str, Instrument]) -> None:
        try:
            bench.save_instruments(self._instruments_path, self._file)
        except (BenchError, OSError) as error:
            self._file = before
            raise Refused(Problem("not-saved", {"detail": str(error)})) from None

    def declares(self, entry: PluginEntry | None) -> DriverSpec | None:
        """What a driver entry declares, or None (no driver)."""
        return None if entry is None else entry.spec

    def set_aside(self, code: str, path: Path) -> None:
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
        self._problems.append(Problem(code, {"moved": str(moved) if moved else ""}))
