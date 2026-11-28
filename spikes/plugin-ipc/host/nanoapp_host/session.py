"""Host core for the spike: starts workers, routes calls, runs one experiment at a time.

No Qt here. Everything the UI needs arrives on `Session.events`.
"""

import os
import queue
import sys
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .worker_process import WorkerDied, WorkerError, WorkerProcess, WorkerTimeout

SPIKE_SDK = Path(__file__).resolve().parents[2] / "sdk"
MONITOR_INTERVAL = 0.2
ABORT_GRACE = 3.0
CALL_TIMEOUT = 30.0
_TYPES = {"float": float, "int": int, "str": str, "bool": bool}


@dataclass
class _Instrument:
    name: str
    plugin_dir: Path
    entry: str
    address: str
    limits: dict


def _plugin_target(plugin_dir: Path, expected_kind: str) -> str:
    """The worker target (`module:object`) from `[tool.nanoapp]`, without importing the plugin."""
    with (plugin_dir / "pyproject.toml").open("rb") as f:
        section = tomllib.load(f).get("tool", {}).get("nanoapp", {})
    if section.get("kind") != expected_kind or "entry" not in section:
        raise ValueError(
            f"{plugin_dir}: [tool.nanoapp] must have kind = {expected_kind!r}, entry"
        )
    return section["entry"]


class Session:
    """One bench plus one experiment plugin.

    Events put on `events` as `(name, data)`:

    - `("run.state", {"state": "running" | "done" | "aborted" | "failed", "error": dict | None})`
      where error is `{"type", "message", "traceback"}`.
    - `("run.points", {"points": [{column: value, ...}, ...]})`
    - `("run.progress", {"done": int, "total": int})`
    - `("monitor", {"instrument": str, "channels": {name: {"voltage": float, "current": float}}})`
      about every 200 ms while the session is open, including during a run.
    - `("log", {"worker": str, "line": str})` for every stderr line of a worker.

    After every run, whatever its outcome, each instrument is made safe before
    `state` returns to "idle".
    """

    events: "queue.Queue[tuple[str, dict]]"

    def __init__(self, bench_path: Path, experiment_dir: Path, isolated: bool = True):
        """`isolated=True` launches each worker with `uv run --project <plugin dir>`.

        `isolated=False` uses the current interpreter with the sdk on PYTHONPATH (tests).
        """
        bench_path = Path(bench_path)
        self.events = queue.Queue()
        self._isolated = isolated
        self._experiment_dir = Path(experiment_dir)
        self._experiment_entry = _plugin_target(self._experiment_dir, "experiment")
        with bench_path.open("rb") as f:
            bench = tomllib.load(f)
        self._instruments: dict[str, _Instrument] = {}
        for name, section in bench.get("instruments", {}).items():
            plugin_dir = (bench_path.parent / section["plugin"]).resolve()
            self._instruments[name] = _Instrument(
                name,
                plugin_dir,
                _plugin_target(plugin_dir, "driver"),
                section["address"],
                dict(section.get("limits", {})),
            )
        self._roles: dict[str, tuple[str, str]] = {}
        for role, binding in bench.get("roles", {}).items():
            instrument, _, channel = binding.partition(":")
            if instrument not in self._instruments or not channel:
                raise ValueError(f"role {role!r}: bad binding {binding!r}")
            self._roles[role] = (instrument, channel)

        self._lock = threading.RLock()
        self._state = "idle"
        self._token = 0  # identifies the current run
        self._finishing = False
        self._closing = False
        self._timer: threading.Timer | None = None
        self._finalizer: threading.Thread | None = None
        self._drivers: dict[str, WorkerProcess] = {}
        self._exp: WorkerProcess | None = None
        self._manifest: dict | None = None
        self._monitor: threading.Thread | None = None
        self._stop_monitor = threading.Event()
        self._startup_timeout = 180.0 if isolated else 20.0

    @property
    def state(self) -> str:
        """ "idle", "running" or "aborting"."""
        return self._state

    def open(self) -> dict:
        """Start workers, connect instruments, return the experiment manifest."""
        try:
            for name, instrument in self._instruments.items():
                self._drivers[name] = self._spawn(
                    name, instrument.plugin_dir, instrument.entry
                )
            self._exp = self._spawn_experiment()
            for worker in (*self._drivers.values(), self._exp):
                worker.wait_hello(self._startup_timeout)
            self._manifest = self._exp.request("describe", timeout=10)
            self._check_bindings()
            for name, instrument in self._instruments.items():
                self._drivers[name].request(
                    "connect",
                    {"address": instrument.address, "limits": instrument.limits},
                    timeout=30,
                )
            self._monitor = threading.Thread(
                target=self._monitor_loop, name="monitor", daemon=True
            )
            self._monitor.start()
        except BaseException:
            self.close()
            raise
        return self._manifest

    def start(self, params: dict) -> None:
        """Start a run. Missing params take their defaults.

        Raises ValueError for an unknown name or a value outside min/max, and
        RuntimeError when a run is already active.
        """
        if self._manifest is None:
            raise RuntimeError("session is not open")
        full = self._validate(params)
        with self._lock:
            if self._closing:
                raise RuntimeError("session is closing")
            if self._state != "idle":
                raise RuntimeError("a run is already active")
            self._state = "running"
            self._finishing = False
            self._token += 1
        self.events.put(("run.state", {"state": "running", "error": None}))
        try:
            worker = self._ensure_experiment_worker()
            worker.request("start", {"params": full}, timeout=10)
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": str(exc), "traceback": ""}
            if isinstance(exc, WorkerError):
                error = exc.error
            self._run_over(None, "failed", error)

    def abort(self) -> None:
        """Ask the run to stop. If the worker ignores it for 3 s, kill the worker."""
        with self._lock:
            if self._state != "running" or self._finishing:
                return
            self._state = "aborting"
            token, worker = self._token, self._exp
            self._timer = threading.Timer(ABORT_GRACE, self._escalate, args=(token,))
            self._timer.daemon = True
            self._timer.start()
        try:
            worker.notify("abort")
        except WorkerDied, AttributeError:
            pass

    def worker_pids(self) -> list[int]:
        """Process ids from each worker's hello: drivers first, then the experiment worker.

        These are the Python workers' own ids, not the `uv` launcher's.
        """
        workers = [*self._drivers.values()]
        if self._exp is not None:
            workers.append(self._exp)
        return [w.hello["pid"] for w in workers if w.hello is not None]

    def kill_experiment_worker(self) -> None:
        """Spike only: simulate a crash of the experiment worker."""
        if self._exp is not None:
            self._exp.kill()

    def close(self) -> None:
        """Make instruments safe and stop every worker."""
        with self._lock:
            self._closing = True
            if self._timer is not None:
                self._timer.cancel()
        self._stop_monitor.set()
        if self._monitor is not None:
            self._monitor.join(5)
        exp = self._exp
        if exp is not None:
            # A run in progress must not outlive the session: stop() kills a worker that is busy.
            if self._state != "idle":
                exp.kill()
            exp.stop(1.0)
        finalizer = self._finalizer
        if finalizer is not None and finalizer is not threading.current_thread():
            finalizer.join(35)
        self._make_safe_all()
        for worker in self._drivers.values():
            worker.stop()

    # Launching.

    def _spawn(self, name: str, plugin_dir: Path, entry: str, **hooks):
        base = [sys.executable, "-m", "nanoapp_sdk.worker", entry]
        env = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1")
        if self._isolated:
            argv = ["uv", "run", "--project", str(plugin_dir), "python", *base[1:]]
            env.pop(
                "VIRTUAL_ENV", None
            )  # uv would warn that it does not match the plugin's venv
        else:
            argv = base
            env["PYTHONPATH"] = os.pathsep.join(
                filter(None, [str(SPIKE_SDK), env.get("PYTHONPATH")])
            )
        return WorkerProcess(name, argv, str(plugin_dir), env, self.events, **hooks)

    def _spawn_experiment(self) -> WorkerProcess:
        return self._spawn(
            "experiment",
            self._experiment_dir,
            self._experiment_entry,
            on_notification=self._on_notification,
            on_request=self._on_request,
            on_exit=self._on_exit,
        )

    def _ensure_experiment_worker(self) -> WorkerProcess:
        with self._lock:
            if self._exp is not None and self._exp.alive:
                return self._exp
        worker = self._spawn_experiment()
        worker.wait_hello(self._startup_timeout)
        with self._lock:
            self._exp = worker
        return worker

    def _check_bindings(self) -> None:
        for role in self._manifest["roles"]:
            if role["name"] not in self._roles:
                raise ValueError(
                    f"experiment role {role['name']!r} is not bound in bench.toml"
                )
        for role, (instrument, channel) in self._roles.items():
            channels = self._drivers[instrument].request("describe", timeout=10)[
                "channels"
            ]
            if channel not in channels:
                raise ValueError(
                    f"role {role!r}: {instrument} has no channel {channel!r}"
                )

    def _validate(self, params: dict) -> dict:
        """Defaults plus `params`, checked against the manifest. Raises ValueError."""
        specs = {p["name"]: p for p in self._manifest["params"]}
        unknown = set(params) - set(specs)
        if unknown:
            raise ValueError(f"unknown parameter(s): {', '.join(sorted(unknown))}")
        full = {}
        for name, spec in specs.items():
            value = params.get(name, spec["default"])
            wanted = _TYPES[spec["type"]]
            if (
                wanted is float
                and isinstance(value, int)
                and not isinstance(value, bool)
            ):
                value = float(value)
            if not isinstance(value, wanted) or (
                wanted is not bool and isinstance(value, bool)
            ):
                raise ValueError(f"{name}: expected {spec['type']}, got {value!r}")
            if spec.get("min") is not None and value < spec["min"]:
                raise ValueError(f"{name}: {value} is below the minimum {spec['min']}")
            if spec.get("max") is not None and value > spec["max"]:
                raise ValueError(f"{name}: {value} is above the maximum {spec['max']}")
            full[name] = value
        return full

    # Worker callbacks (reader threads: keep them quick).

    def _on_notification(
        self, worker: WorkerProcess, method: str, params: dict
    ) -> None:
        if worker is not self._exp:
            return
        if method in ("run.points", "run.progress"):
            self.events.put((method, params))
        elif method == "run.state" and params.get("state") != "running":
            self._run_over(worker, params["state"], params.get("error"))

    def _on_request(self, worker: WorkerProcess, method: str, params: dict):
        """Serve a `role.call` from the experiment by forwarding it to the bound driver."""
        if method != "role.call":
            raise ValueError(f"unknown method {method!r}")
        binding = self._roles.get(params.get("role"))
        if binding is None:
            raise ValueError(f"role {params.get('role')!r} is not bound")
        instrument, channel = binding
        call = {
            "channel": channel,
            "method": params["method"],
            "args": params.get("args", []),
        }
        return self._drivers[instrument].request("call", call, timeout=CALL_TIMEOUT)

    def _on_exit(self, worker: WorkerProcess) -> None:
        code = worker.exit_code
        if worker is self._exp and not self._closing:
            aborting = self._state == "aborting"
            error = (
                None
                if aborting
                else {
                    "type": "WorkerCrashed",
                    "message": f"experiment worker exited unexpectedly (code {code})",
                    "traceback": "",
                }
            )
            self._run_over(worker, "aborted" if aborting else "failed", error)

    # Run lifecycle.

    def _run_over(
        self, worker: WorkerProcess | None, state: str, error: dict | None
    ) -> None:
        """The run ended (worker said so, or died). Finish it exactly once, off the reader thread."""
        with self._lock:
            if self._state == "idle" or self._finishing:
                return
            if worker is not None and worker is not self._exp:
                return
            self._finishing = True
            if self._timer is not None:
                self._timer.cancel()
            dead = self._exp
            self._finalizer = threading.Thread(
                target=self._finalize,
                args=(dead, state, error),
                name="finalizer",
                daemon=True,
            )
            self._finalizer.start()

    def _finalize(
        self, exp: WorkerProcess | None, state: str, error: dict | None
    ) -> None:
        try:
            if exp is not None and not exp.alive:
                exp.reap()  # joins its handler, so no stale role call reaches a driver afterwards
            self._make_safe_all()
            if exp is not None and not exp.alive and not self._closing:
                try:
                    self._ensure_experiment_worker()
                except Exception as exc:  # start() will try again
                    self._log(f"could not restart the experiment worker: {exc}")
        finally:
            with self._lock:
                self._state = "idle"
                self._finishing = False
            # After the state change, so whoever sees the final event may start the next run.
            self.events.put(("run.state", {"state": state, "error": error}))

    def _escalate(self, token: int) -> None:
        with self._lock:
            if token != self._token or self._state != "aborting":
                return
            worker = self._exp
        self._log("experiment worker ignored abort; killing it")
        if worker is not None:
            worker.kill()

    def _make_safe_all(self) -> None:
        for name, worker in self._drivers.items():
            if not worker.alive:
                continue
            try:
                worker.request("make_safe", timeout=CALL_TIMEOUT)
            except (WorkerError, WorkerDied, WorkerTimeout) as exc:
                self._log(f"make_safe failed on {name}: {exc}")

    def _monitor_loop(self) -> None:
        while not self._stop_monitor.wait(MONITOR_INTERVAL):
            for name, worker in list(self._drivers.items()):
                if self._stop_monitor.is_set():
                    return
                try:
                    state = worker.request("state", timeout=2.0)
                except WorkerError, WorkerDied, WorkerTimeout:
                    continue
                self.events.put(
                    ("monitor", {"instrument": name, "channels": state["channels"]})
                )

    def _log(self, line: str) -> None:
        self.events.put(("log", {"worker": "host", "line": line}))
