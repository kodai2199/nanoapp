"""Random clients against one Runner: whatever order Start, Stop, Pause, Resume, close, a worker
crash and a lost instrument come in, nothing deadlocks and nothing is left behind.

The Runner is real; the experiment's worker process and the instruments are fakes with the
real surface (`worker_factory`, `instruments=`), so a run costs milliseconds and the machine can be
walked hundreds of times. Real processes stay in the other suites for fidelity.

Each iteration is one seed. The seed fixes what every client does and every script it starts
(not how the threads interleave): a failure names its seed, and `NANOAPP_STRESS_SEED=<seed>`
replays it. `NANOAPP_STRESS_N` sets how many iterations (default 300).
"""

import collections
import dataclasses
import importlib.util
import json
import os
import random
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path

import pytest

from nanoapp_core import bench
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import InstrumentLost, State, Status
from nanoapp_core.runner import Runner, RunSettings, SaveTo
from nanoapp_core.runstate import Phase
from nanoapp_core.worker import Hello, WorkerDied, WorkerRefused, WorkerTimeout
from nanoapp_sdk.transport.protocol import RemoteError

HERE = Path(__file__).resolve().parent
BASE_SEED = 20261209
WATCHDOG = 10.0
EXPERIMENT = "scenarios:scenarios:sweep"
USER = {"folder": "Giulio", "name": "Giulio"}
NAMES = ("m",)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_runner_helpers_stress", HERE / "test_runner.py")

# what a client may be told and shrug off; anything else is a bug the test reports
EXPECTED = (Refused, WorkerDied, WorkerTimeout, WorkerRefused, RemoteError)


# --- the fakes -----------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Script:
    """What one fake experiment worker does."""

    hello_delay: float = (
        0.0  # a delay past the hello timeout is a worker that never speaks
    )
    ignore_stop: bool = False  # keeps going after "run.stop" (the grace kills it)
    finish_after: int | None = 3  # points before it reports "done"; None: until stopped
    crash_at: int | None = None  # dies, saying nothing, at this point
    hang: bool = False  # never emits, never ends, ignores Stop

    @staticmethod
    def draw(rng: random.Random) -> "Script":
        return Script(
            hello_delay=0.5
            if rng.random() < 0.03
            else rng.choice([0, 0, 0, 0.001, 0.005, 0.02]),
            ignore_stop=rng.random() < 0.2,
            finish_after=rng.choice([1, 2, 3, 5, 8, None]),
            crash_at=rng.randrange(1, 5) if rng.random() < 0.1 else None,
            hang=rng.random() < 0.05,
        )


class FakeWorkerProcess:
    """The surface of `WorkerProcess`, in this process. Callbacks come from its own threads."""

    pids = iter(range(10_000, 10**9))

    def __init__(
        self,
        name,
        command,
        cwd,
        *,
        script,
        registry,
        on_notice=None,
        on_request=None,
        on_exit=None,
        on_stderr=None,
    ):
        self.name = name
        self.script = script
        self._on_notice = on_notice
        self._on_request = on_request
        self._on_exit = on_exit
        self._ended = threading.Event()  # the process is gone
        self._go = threading.Event()  # not paused
        self._go.set()
        self._stop_asked = False
        self._lock = threading.Lock()
        self._started = False
        self._code = None
        self._run = None
        self._threads: list[threading.Thread] = []
        self._pid = next(self.pids)
        registry.append(self)

    # state

    @property
    def alive(self) -> bool:
        return self._started and not self._ended.is_set()

    @property
    def pid(self):
        return self._pid if self._started else None

    @property
    def exit_code(self):
        return self._code

    def stderr_tail(self):
        return []

    def check_declared(self, expected, timeout=10.0):
        pass

    def refuse_start(self):
        self._die(-9)

    # life

    def start(self, hello_timeout=20.0):
        if self._ended.is_set():
            raise WorkerDied(f"{self.name}: killed before it started")
        delay = float("inf") if self.script.hang else self.script.hello_delay
        if self._ended.wait(min(delay, hello_timeout)):
            raise WorkerDied(f"{self.name}: died before its hello")
        if delay > hello_timeout:
            self._die(-9)
            raise WorkerTimeout(f"{self.name}: no hello")
        with self._lock:
            if self._ended.is_set():
                raise WorkerDied(f"{self.name}: died before its hello")
            self._started = True
        return Hello(1, "fake", "experiment", self._pid, "fake")

    def request(self, method, /, timeout=30.0, quiet=None, **params):
        if not self.alive:
            raise WorkerDied(f"{self.name}: not running")
        if method == "start":
            self._run = params["run"]
            self._spawn("body", self._body)

    def notify(self, method, /, **params):
        if not self.alive:
            raise WorkerDied(f"{self.name}: not running")
        if method == "run.stop":
            self._stop_asked = True
        elif method == "run.pause":
            self._go.clear()
        elif method == "run.resume":
            self._go.set()

    def stop(self, grace=2.0):
        self._die(0)
        self._settle()
        return self._code

    def kill(self):
        self._die(-9)
        self._settle()

    def crash(self):
        """The process dies on its own (a client's draw)."""
        self._die(1)

    def _die(self, code):
        with self._lock:
            if self._ended.is_set():
                return
            self._code = code
            self._ended.set()
            started = self._started
        self._go.set()
        if started and self._on_exit is not None:
            self._spawn("watch", self._on_exit, code)

    def _settle(self):
        for thread in list(self._threads):
            if thread is not threading.current_thread():
                thread.join(5.0)

    def _spawn(self, what, target, *args):
        thread = threading.Thread(
            target=target, args=args, name=f"fake-{self.name}-{what}", daemon=True
        )
        self._threads.append(thread)
        thread.start()

    def finished(self) -> bool:
        return not any(t.is_alive() for t in self._threads)

    # the experiment

    def _notice(self, method, **params):
        if self._on_notice is not None:
            try:
                self._on_notice(method, {"run": self._run, **params})
            except Exception:
                pass

    def _body(self):
        script = self.script
        if script.hang:
            self._ended.wait()
            return
        done = 0
        while not self._ended.is_set():
            if not self._go.wait(0.005):
                continue  # paused
            if self._stop_asked and not script.ignore_stop:
                self._report("aborted")
                return
            done += 1
            self._notice("run.points", points=[{"vg": done, "vd": 0.1, "i": 0.0}])
            if done % 2 == 0 and self._on_request is not None:
                try:
                    self._on_request(
                        "kind.call",
                        {
                            "run": self._run,
                            "name": "gate",
                            "method": "set_voltage",
                            "args": [0.1],
                        },
                    )
                except Exception:
                    pass
            if script.crash_at == done:
                self._die(1)
                return
            if script.finish_after is not None and done >= script.finish_after:
                self._report("done")
                return
            self._ended.wait(0.001)

    def _report(self, state):
        self._notice("run.state", state=state, error=None, started=True)
        self._ended.wait()  # the process stays until it is told to shut down


class FakeInstruments:
    """The part of `Instruments` a loaned Runner uses, counting each instrument's run life."""

    def __init__(self, names=NAMES):
        self._lock = threading.Lock()
        self.names = tuple(names)
        self.open: dict[str, set[str]] = {
            n: set() for n in names
        }  # run.begin without run.end
        self.held: set[str] = set()
        self.lost: set[str] = set()
        self.problems: list[str] = []
        self.log: list[
            tuple[str, str, str | None]
        ] = []  # (instrument, method, run), in order
        self.begun: collections.Counter = collections.Counter()
        self.ended: collections.Counter = collections.Counter()

    def listen(self, **callbacks):
        return lambda: None

    def status(self, name):
        if name not in self.open:
            raise KeyError(name)
        return Status(name, State.CONNECTED, None, "fake")

    def all(self):
        return {n: self.status(n) for n in self.names}

    def pids(self):
        return []

    def sdk_version(self, name):
        return "fake"

    def hold(self, names):
        with self._lock:
            for name in names:
                if name in self.held:
                    self.problems.append(f"{name} held twice")
                self.held.add(name)

    def release(self, names):
        with self._lock:
            self.held.difference_update(names)

    def lose(self, name):
        with self._lock:
            self.log.append((name, "lose", None))
            self.lost.add(name)
            self.open[name].clear()  # the driver is gone, and its runs with it

    def reconnect(self, name):
        with self._lock:
            self.log.append((name, "reconnect", None))
            self.lost.discard(name)
            self.open[name].clear()  # a new process: no run in it
        return self.status(name)

    def notify(self, name, method, /, **params):
        pass

    def close(self):
        pass

    def request(self, name, method, /, **params):
        run = params.get("run")
        with self._lock:
            self.log.append((name, method, run))
            if (
                name in self.lost
            ):  # as `Instruments.request`: not connected, nothing goes
                raise InstrumentLost(name, "the instrument stopped answering")
            if method == "run.begin":
                if run in self.open[name]:
                    self.problems.append(f"{name}: run.begin twice for {run}")
                self.open[name].add(run)
                self.begun[name, run] += 1
            elif method == "run.end":
                if run not in self.open[name]:
                    raise RemoteError("StaleRun", f"run {run!r} is not active")
                self.open[name].discard(run)
                self.ended[name, run] += 1
        if method == "safe":
            return {"results": {}, "kept": {}}
        return 0.0


# --- one iteration -----------------------------------------------------------------------------


class Iteration:
    """One seed: a runner, its fakes, and the clients that hammer it."""

    OPS = (
        ("start", 6),
        ("stop", 3),
        ("pause", 2),
        ("resume", 2),
        ("crash", 2),
        ("lose", 1),
        ("close", 0.4),
    )

    def __init__(self, seed: int, folder: Path):
        self.seed = seed
        self.folder = folder
        self.rng = random.Random(seed)
        self.workers: list[FakeWorkerProcess] = []
        self.instruments = FakeInstruments()
        self.events: list = []
        self.unexpected: list[str] = []
        self.local = threading.local()
        self.counter = 0
        data = helpers.bench_data(folder, limits=helpers.SLOW)
        self.runner = Runner(
            [helpers.PLUGINS],
            bench.parse(data),
            on_event=self.events.append,
            settings=RunSettings(
                env=helpers.ENV, hello_timeout=0.3, stop_grace=0.05, start_timeout=5.0
            ),
            instruments=self.instruments,
            worker_factory=self.factory,
        )

    def factory(self, name, command, cwd, **callbacks):
        script = getattr(self.local, "script", None) or Script()
        return FakeWorkerProcess(
            name, command, cwd, script=script, registry=self.workers, **callbacks
        )

    def run(self) -> None:
        clients = [
            threading.Thread(
                target=self.client,
                args=(random.Random(self.rng.random()), self.rng.randrange(5, 16)),
                name=f"fake-client-{i}",
                daemon=True,
            )
            for i in range(self.rng.randrange(3, 5))
        ]
        for thread in clients:
            thread.start()
        for thread in clients:
            thread.join()
        self.runner.close()

    def client(self, rng: random.Random, count: int) -> None:
        ops, weights = zip(*self.OPS)
        for _ in range(count):
            for _ in range(rng.randrange(0, 4)):
                time.sleep(0)
            if rng.random() < 0.3:
                time.sleep(rng.uniform(0, 0.01))
            op = rng.choices(ops, weights)[0]
            try:
                self.do(op, rng)
            except EXPECTED:
                pass
            except BaseException as exc:
                self.unexpected.append(f"{op}: {type(exc).__name__}: {exc}")

    def do(self, op: str, rng: random.Random) -> None:
        runner = self.runner
        if op == "start":
            self.local.script = Script.draw(rng)
            self.counter += 1
            save = None
            if rng.random() < 0.5:
                save = SaveTo(
                    self.folder / "data",
                    user=USER,
                    project_name="Project",
                    name=f"run{self.counter}-{rng.randrange(10**6)}",
                )
            runner.start(EXPERIMENT, {"stop": 1, "step": 0.5}, save=save)
        elif op == "stop":
            runner.stop()
        elif op == "pause":
            runner.pause()
        elif op == "resume":
            runner.resume()
        elif op == "crash":
            alive = [w for w in list(self.workers) if w.alive]
            if alive:
                rng.choice(alive).crash()
        elif op == "lose":
            self.instruments.lose(rng.choice(NAMES))
        elif op == "close":
            runner.close()

    # after the run

    def problems(self) -> list[str]:
        found = list(self.unexpected) + self.instruments.problems
        runner = self.runner
        if runner._actor.snapshot().slot.phase is not Phase.IDLE:
            found.append(f"the slot is {runner._actor.snapshot().slot.phase}, not IDLE")
        for worker in self.workers:
            if worker.alive:
                found.append(f"a fake worker is still alive ({worker.name})")
            if not worker.finished():
                found.append(f"a fake worker's thread is still running ({worker.name})")
        left = self.lingering()
        if left:
            found.append(f"threads left behind: {left}")
        began = {
            e.run
            for e in self.events
            if e.kind == "run" and e.data["state"] == "starting"
        }
        final = {
            e.run
            for e in self.events
            if e.kind == "run" and e.data["state"] in ("done", "aborted", "failed")
        }
        if began != final:
            found.append(f"runs without a final state: {sorted(began - final)}")
        for name, open_runs in self.instruments.open.items():
            if open_runs:
                story = [(m, r and r[:4]) for _, m, r in self.instruments.log]
                found.append(
                    f"{name}: run.begin without run.end for {sorted(open_runs)}; calls: {story}"
                )
        if self.instruments.held:
            found.append(f"instruments still held: {sorted(self.instruments.held)}")
        for path in (self.folder / "data").rglob("run.json"):
            if "ended" not in json.loads(path.read_text()):
                found.append(f"a record was never closed: {path.parent.name}")
        return found

    @staticmethod
    def lingering() -> list[str]:
        deadline = time.monotonic() + 2.0
        while True:
            left = [
                t.name for t in threading.enumerate() if t.name.startswith("nanoapp-")
            ]
            if not left or time.monotonic() > deadline:
                return left
            time.sleep(0.01)

    def dump(self, path: Path) -> None:
        """Where every thread is, and what the machine thinks, for a hang."""
        names = {t.ident: t.name for t in threading.enumerate()}
        lines = [f"seed {self.seed}", ""]
        for ident, frame in sys._current_frames().items():
            lines.append(f"--- {names.get(ident, ident)}")
            lines.extend(traceback.format_stack(frame))
        actor = self.runner._actor
        lines += [
            "",
            f"snapshot: {actor.snapshot()}",
            f"inbox length: {actor._inbox.qsize()}",
        ]
        lines += [f"workers alive: {[w.name for w in self.workers if w.alive]}"]
        path.write_text("\n".join(lines))


def seeds() -> list[int]:
    if os.environ.get("NANOAPP_STRESS_SEED"):
        return [int(os.environ["NANOAPP_STRESS_SEED"])]
    return [
        BASE_SEED + i for i in range(int(os.environ.get("NANOAPP_STRESS_N", "300")))
    ]


def test_random_clients_never_deadlock_or_leave_anything_behind(tmp_path):
    for seed in seeds():
        folder = tmp_path / f"it{seed}"
        folder.mkdir()
        one = Iteration(seed, folder)
        thread = threading.Thread(target=one.run, name="fake-iteration", daemon=True)
        thread.start()
        thread.join(WATCHDOG)
        if thread.is_alive():
            report = tmp_path / f"stress-{seed}.txt"
            one.dump(report)
            pytest.fail(
                f"deadlock: seed {seed} (replay: NANOAPP_STRESS_SEED={seed}); frames in {report}"
            )
        found = one.problems()
        assert not found, (
            f"seed {seed} (replay: NANOAPP_STRESS_SEED={seed}): " + "; ".join(found)
        )
        shutil.rmtree(folder, ignore_errors=True)


def test_a_lost_fake_instrument_takes_no_request_and_holds_no_run():
    # Lost between `reconnect` and `run.begin` (what `_recover` does), the real
    # `Instruments.request` raises for every method; a fake that took the `run.begin` left a
    # run open that no `run.end` could ever close (the failure seen on Windows CI).
    fake = FakeInstruments(["a"])
    fake.request("a", "run.begin", run="r1")
    fake.lose("a")
    assert not fake.open["a"]
    for method in ("run.begin", "call", "safe", "run.end"):
        with pytest.raises(InstrumentLost):
            fake.request("a", method, run="r1")
    assert not fake.open["a"]
    fake.reconnect("a")
    fake.request("a", "run.begin", run="r1")
    fake.request("a", "run.end", run="r1")
    assert not fake.open["a"]
