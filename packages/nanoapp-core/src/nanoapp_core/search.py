"""Ask every installed driver which instruments it can find.

`drivers` lists what a user can choose in "By address"; `Search` runs one short-lived
worker per driver, all at once, so a slow, hanging or crashing driver never delays or
loses what another found.
"""

import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from nanoapp_sdk.transport.protocol import RemoteError

from nanoapp_core import environments
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.names import plain_text
from nanoapp_core.plugins import (
    Plugin,
    Coded,
    PluginEntry,
    current_system,
    environment_problem,
    wrong_system,
)
from nanoapp_core.worker import (
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    said,
    worker_command,
)

__all__ = ["DriverInfo", "Found", "Search", "Searched", "drivers"]

_STOP_GRACE = 1.0
_CANCELLED = Coded("the search was cancelled", "cancelled")
_CANNOT_SEARCH = "This driver cannot search; add the instrument by its address."


@dataclass(frozen=True)
class Found:
    """An instrument a driver's `discover` reported, ready to be added."""

    plugin: str
    driver: str  # what goes in an instrument's `driver` key
    driver_name: str  # the driver's declared name, for people
    address: str
    description: str | None
    simulated: bool


@dataclass(frozen=True)
class Searched:
    """One per driver, when its search ends.

    `outcome` is "found", "nothing", "cannot-search", "failed", "preparing-failed",
    "timeout" or "unsupported-system"; `detail` is the reason in plain words, or "".
    """

    driver: str
    driver_name: str
    outcome: str
    detail: str


@dataclass(frozen=True)
class DriverInfo:
    """A driver a user can choose for an instrument, or a plugin that has none to offer.

    `problem` is a plain sentence when it cannot be used (the plugin has a problem, or is
    not for this system); `needs` lists what the plugin says must be installed.
    """

    plugin: str
    driver: str  # what goes in an instrument's `driver` key
    name: str
    channels: tuple[str, ...]
    kinds: tuple[str, ...]
    simulated: bool
    can_search: bool
    problem: str | None
    needs: tuple[str, ...] = ()


def _driver_key(plugin: Plugin, entry: PluginEntry) -> str:
    """The shortest reference `plugins.resolve` accepts for this driver."""
    count = sum(1 for e in plugin.entries if e.kind == "driver")
    return plugin.name if count == 1 else f"{plugin.name}:{entry.ref}"


def _needs(plugin: Plugin) -> tuple[str, ...]:
    needs = []
    for item in plugin.requires:
        text = str(item["name"])
        if item.get("why"):
            text += f": {item['why']}"
        if item.get("url"):
            text += f" ({item['url']})"
        needs.append(text)
    return tuple(needs)


def _entries(
    plugins: Sequence[Plugin], simulated: bool
) -> list[tuple[Plugin, PluginEntry | None]]:
    """The driver entries, with `None` for a plugin that is broken and has none to show."""
    found: list[tuple[Plugin, PluginEntry | None]] = []
    for plugin in plugins:
        if plugin.problem is not None:
            found.append((plugin, None))
            continue
        for entry in plugin.entries:
            if entry.kind != "driver" or (entry.simulated and not simulated):
                continue
            found.append((plugin, entry))
    found.sort(
        key=lambda pair: (
            plain_text(pair[1].name if pair[1] else pair[0].name).casefold(),
            pair[0].name,
            pair[1].ref if pair[1] else "",
        )
    )
    return found


def drivers(plugins: Sequence[Plugin], *, simulated: bool) -> list[DriverInfo]:
    """Every driver a user can choose, by driver name; simulated ones only if `simulated`."""
    system = current_system()
    infos = []
    for plugin, entry in _entries(plugins, simulated):
        if entry is None:
            infos.append(
                DriverInfo(
                    plugin=plugin.name,
                    driver=plugin.name,
                    name=plugin.name,
                    channels=(),
                    kinds=(),
                    simulated=False,
                    can_search=False,
                    problem=plugin.problem,
                    needs=_needs(plugin),
                )
            )
            continue
        offer = entry.spec
        infos.append(
            DriverInfo(
                plugin=plugin.name,
                driver=_driver_key(plugin, entry),
                name=entry.name,
                channels=tuple(c.name for c in offer.channels),
                kinds=tuple(k.name for k in offer.kinds),
                simulated=entry.simulated,
                can_search=entry.can_discover,
                problem=wrong_system(plugin, system),
                needs=_needs(plugin),
            )
        )
    return infos


class Search:
    """One search over the installed drivers; `start` it once.

    The callbacks run on background threads, never while a lock is held (so they may
    call `cancel`) and never started after `cancel` has returned; one that was already
    running then may finish. `on_found(Found)` comes as soon as a driver answers,
    `on_searched(Searched)` when a driver's search ends, `on_preparing(driver)` before a
    driver's environment is built and `on_done()` once, after every driver ended or on
    `cancel`. `timeout` is how long a driver has to answer `discover`; `hello_timeout` is
    how long its worker has to start.
    """

    def __init__(
        self,
        plugins: Sequence[Plugin],
        *,
        simulated: bool,
        on_found: Callable[[Found], None],
        on_searched: Callable[[Searched], None],
        on_done: Callable[[], None],
        on_preparing: Callable[[str], None] | None = None,
        timeout: float = 15.0,
        env: Mapping[str, object] | None = None,
        hello_timeout: float = 20.0,
    ):
        self._jobs = _entries(plugins, simulated)
        self._on_found = on_found
        self._on_searched = on_searched
        self._on_done = on_done
        self._on_preparing = on_preparing
        self._timeout = timeout
        self._hello_timeout = hello_timeout
        self._builds = environments.Builds(**dict(env or {}))
        self._system = current_system()
        self._lock = threading.Lock()  # state only; never held across a call out
        self._workers: list[WorkerProcess] = []
        self._threads: list[threading.Thread] = []
        self._wakes: list[threading.Event] = []  # what the build waits sleep on
        self._env_locks: dict[str, threading.Lock] = {}
        self._build_failed: dict[str, EnvironmentProblem] = {}
        self._started = False
        self._cancelled = False
        self._open = len(self._jobs)
        self._finished = False
        self._done = threading.Event()

    def start(self) -> None:
        """Begin at once: one thread per driver. Raises RuntimeError the second time.

        After `cancel` it does nothing.
        """
        with self._lock:
            if self._cancelled:
                return
            if self._started:
                raise RuntimeError("this search was started already")
            self._started = True
            if not self._jobs:
                self._threads.append(
                    threading.Thread(
                        target=self._finish, name="search-done", daemon=True
                    )
                )
            for plugin, entry in self._jobs:
                self._env_locks.setdefault(plugin.name, threading.Lock())
                self._threads.append(
                    threading.Thread(
                        target=self._search,
                        args=(plugin, entry),
                        name=f"search-{plugin.name}",
                        daemon=True,
                    )
                )
            threads = list(self._threads)
        for thread in threads:
            thread.start()

    def cancel(self) -> None:
        """End every worker and build started; `on_done` is called, and no callback after.

        Returns at once: a build is stopped in the background, and the search threads
        end by themselves without calling anything.
        """
        with self._lock:
            if self._cancelled:
                return
            self._cancelled = True
            workers = list(self._workers)
            wakes = list(self._wakes)
        for wake in wakes:
            wake.set()
        for worker in workers:
            worker.refuse_start()  # one still about to launch must not
            worker.kill()
        self._finish()

    def wait(self, timeout: float | None = None) -> bool:
        """Wait until `on_done` was called; False if `timeout` seconds passed first."""
        return self._done.wait(timeout)

    def threads(self) -> list[threading.Thread]:
        """The threads this search started, for a caller that must see them end."""
        with self._lock:
            return list(self._threads)

    # one driver

    def _search(self, plugin: Plugin, entry: PluginEntry | None) -> None:
        try:
            if entry is None:
                key = name = plugin.name
                outcome, detail = "failed", plugin.problem or "the plugin has a problem"
            else:
                key, name = _driver_key(plugin, entry), entry.name
                outcome, detail = self._ask(plugin, entry, key)
        except Exception as exc:  # a bug here must not leave `on_done` waiting
            key = _driver_key(plugin, entry) if entry else plugin.name
            name = entry.name if entry else plugin.name
            outcome, detail = "failed", f"{type(exc).__name__}: {exc}"
        self._say(self._on_searched, Searched(key, name, outcome, detail))
        with self._lock:
            self._open -= 1
            last = self._open == 0
        if last:
            self._finish()

    def _ask(self, plugin: Plugin, entry: PluginEntry, key: str) -> tuple[str, str]:
        """Search with `entry`; returns the outcome and its detail."""
        problem = wrong_system(plugin, self._system)
        if problem is not None:
            return "unsupported-system", problem
        if not entry.can_discover:
            return "cannot-search", _CANNOT_SEARCH
        try:
            python = self._prepare(plugin, key)
        except EnvironmentProblem as exc:
            if exc.cause == "cancelled":
                return "failed", _CANCELLED
            return "preparing-failed", environment_problem(exc)
        worker = WorkerProcess(
            f"{plugin.name} search",
            worker_command(python, entry.ref),
            plugin.folder,
        )
        with self._lock:
            if self._cancelled:
                return "failed", _CANCELLED
            self._workers.append(worker)
        try:
            return self._discover(worker, plugin, entry, key)
        finally:
            if self._cancelled:
                worker.kill()
            else:
                worker.stop(_STOP_GRACE)

    def _prepare(self, plugin: Plugin, key: str) -> Path:
        """The interpreter of the plugin, built first if need be, once per plugin."""
        if not environments.is_ready(plugin.name, plugin.folder):
            self._say(self._on_preparing, key)  # also the drivers waiting for the build
        with self._env_locks[plugin.name]:
            with self._lock:
                failed = self._build_failed.get(plugin.name)
                wake = threading.Event()
                if self._cancelled:
                    wake.set()
                self._wakes.append(wake)
            if failed is not None:
                raise failed
            try:
                return self._builds.wait(plugin.name, plugin.folder, wake)
            except EnvironmentProblem as exc:
                if exc.cause != "cancelled":
                    with self._lock:
                        self._build_failed[plugin.name] = exc
                raise

    def _discover(
        self, worker: WorkerProcess, plugin: Plugin, entry: PluginEntry, key: str
    ) -> tuple[str, str]:
        try:
            try:
                worker.start(self._hello_timeout)
            except WorkerTimeout:
                worker.kill()
                return (
                    "failed",
                    Coded(
                        f"the worker did not start within {self._hello_timeout:g} s",
                        "start-timeout",
                        seconds=self._hello_timeout,
                    ),
                )
            if self._cancelled:
                return "failed", _CANCELLED
            answer = worker.request("discover", timeout=self._timeout)
        except WorkerTimeout:
            worker.kill()
            return "timeout", Coded(
                f"no answer within {self._timeout:g} s",
                "search-timeout",
                seconds=self._timeout,
            )
        except RemoteError as exc:
            if exc.type == "NotSupported":
                return "cannot-search", exc.message
            return "failed", Coded(exc.message, "driver-said", detail=exc.message)
        except (WorkerDied, WorkerRefused) as exc:
            return "failed", said(exc)
        items = answer.get("found", []) if isinstance(answer, dict) else []
        for item in items:
            description = item.get("description")
            self._say(
                self._on_found,
                Found(
                    plugin=plugin.name,
                    driver=key,
                    driver_name=entry.name,
                    address=str(item["address"]),
                    description=None if description is None else str(description),
                    simulated=entry.simulated,
                ),
            )
        return ("found", "") if items else ("nothing", "")

    # telling

    def _say(self, callback: Callable | None, *args: object) -> None:
        """Call back unless cancelled; the call is made outside the lock."""
        if callback is None:
            return
        with self._lock:
            if self._cancelled:
                return
        try:
            callback(*args)
        except Exception:
            pass

    def _finish(self) -> None:
        """Tell `on_done` once, outside the lock."""
        with self._lock:
            if self._finished:
                return
            self._finished = True
        try:
            self._on_done()
        except Exception:
            pass
        self._done.set()
