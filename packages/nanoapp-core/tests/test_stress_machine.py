"""Random clients against one Runner, and against one RunControl: whatever order Start, Stop, Pause, Resume, close, a worker
crash and a lost instrument come in, nothing deadlocks and nothing is left behind.

The Runner is real; the experiment's worker process and the instruments are fakes with the
real surface (`worker_factory`, `instruments=`), so a run costs milliseconds and the machine can be
walked hundreds of times. Real processes stay in the other suites for fidelity.

Each iteration is one seed. The seed fixes what every client does and every script it starts
(not how the threads interleave): a failure names its seed, and `NANOAPP_STRESS_SEED=<seed>`
replays it (`NANOAPP_STRESS_SEED=1,2,3` replays several). `NANOAPP_STRESS_N` sets how many iterations
(default 300) and `NANOAPP_STRESS_BASE` the first seed.
"""

import collections
import dataclasses
import importlib.util
import itertools
import json
import os
import random
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

import pytest
from nanoapp_core import bench, environments
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import BenchRefused, Refused
from nanoapp_core.instruments import InstrumentLost, State, Status
from nanoapp_core.live.views import Loan
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runner import Runner, RunSettings, SaveTo
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import (
    Cond,
    Ended,
    EntryOutcome,
    Finish,
    Phase,
    QClear,
    QClose,
    QRemove,
    QTake,
    StartEntry,
    StartRequested,
    StopRequested,
    transition,
)
from nanoapp_core.worker import Hello, WorkerDied, WorkerRefused, WorkerTimeout
from nanoapp_sdk.transport.protocol import RemoteError

HERE = Path(__file__).resolve().parent
BASE_SEED = 20261209
WATCHDOG = 60.0  # an iteration ends in well under a second; a slow Windows runner is not a deadlock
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
LIVE_PHASES = (Phase.STARTING, Phase.RUNNING, Phase.PAUSED, Phase.STOPPING)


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
        self._spawning = threading.Lock()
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
        with self._spawning:
            threads = list(self._threads)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(5.0)

    def _spawn(self, what, target, *args):
        thread = threading.Thread(
            target=target, args=args, name=f"fake-{self.name}-{what}", daemon=True
        )
        with self._spawning:  # `_settle` never sees a thread that has not started
            thread.start()
            self._threads.append(thread)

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
        self.overlaps: list[str] = []  # a run began while another was open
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
                elif self.open[name]:
                    self.overlaps.append(
                        f"{name}: run.begin for {run} while {sorted(self.open[name])} is open"
                    )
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


def lingering(before: set) -> list[str]:
    """The `nanoapp-*` threads a scenario made and left (other tests' are not its own)."""
    deadline = time.monotonic() + 2.0
    while True:
        left = [
            t.name
            for t in threading.enumerate()
            if t.name.startswith("nanoapp-") and t not in before
        ]
        if not left or time.monotonic() > deadline:
            return left
        time.sleep(0.01)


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
        self.before = set(threading.enumerate())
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
        left = lingering(self.before)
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
        return [int(n) for n in os.environ["NANOAPP_STRESS_SEED"].split(",")]
    base = int(os.environ.get("NANOAPP_STRESS_BASE", BASE_SEED))
    return [base + i for i in range(int(os.environ.get("NANOAPP_STRESS_N", "300")))]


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


# --- the run control -----------------------------------------------------------------------------


def _role(name, channel):
    return SimpleNamespace(
        name=name,
        role=name,
        index=None,
        channel=channel,
        missing=None,
        kind="SourceMeter",
        kind_methods=None,
        accepted=True,
        limits_state="ok",
        kept=None,
        keep_only=False,
        output=None,
        zero=0,
        choices=(),
        walk=None,
    )


class FakeLive:
    """The live bench as `RunControl` sees it: one loan at a time, each taken back once,
    by `give_back` (the run's ending) or `reclaim` (an abandon)."""

    def __init__(self, bench_, instruments):
        self._bench = bench_
        self._instruments = instruments
        self._lock = threading.Lock()
        self.out: list[int] = []  # loans not yet taken back
        self.lent = 0
        self.taken = 0
        self.reclaims = 0
        self.problems: list[str] = []

    def view(self):
        """The bench as a start reads it: two roles on one fake instrument, so a start
        lends and the run goes on to a worker."""
        return SimpleNamespace(
            roles=[_role("gate", "m:a"), _role("drain", "m:b")],
            instruments=[
                SimpleNamespace(name="m", state="connected", driver="file-source-meter")
            ],
            zero=SimpleNamespace(state="idle", not_safe=()),
            paused=False,
            lent=bool(self.out),
        )

    def lend(self, names, **kwargs):
        with self._lock:
            if self.out:
                self.problems.append("lend while a loan was out")
                raise BenchRefused("lent")
            self.lent += 1
            mine = self.lent
            self.out.append(mine)

        def give_back(result=None, **more):
            self._take(mine)

        return Loan(
            self._bench,
            self._instruments,
            frozenset(),
            frozenset(),
            give_back,
        )

    def _take(self, mine: int) -> bool:
        with self._lock:
            if mine not in self.out:
                return False
            self.out.remove(mine)
            self.taken += 1
            return True

    def reclaim(self, reason=""):
        with self._lock:
            found = list(self.out)
        for mine in found:
            if self._take(mine):
                self.reclaims += 1
        return bool(found)


class ControlIteration:
    """One seed: a `RunControl` over a shared actor, a real `Runner` per run on the fakes,
    clients (and ending listeners that start again) hammering it."""

    OPS = (
        ("start", 6),
        ("stop", 3),
        ("pause", 2),
        ("resume", 2),
        ("notes", 2),
        ("exports", 1),
        ("crash", 2),
        ("lose", 1),
        ("wait", 1.5),
        ("view", 2),
        ("close", 0.4),
        ("begin_close", 0.2),
        ("abandon", 0.6),
        ("unlisten", 0.5),
    )
    SHRUGGED = EXPECTED + (ValueError, TimeoutError)

    def __init__(self, seed: int, folder: Path, monkeypatch):
        self.before = set(threading.enumerate())
        self.seed = seed
        self.folder = folder
        self.rng = random.Random(seed)
        self.listen_rng = random.Random(seed ^ 0x5EED)
        self.workers: list[FakeWorkerProcess] = []
        self.instruments = FakeInstruments()
        self.unexpected: list[str] = []
        self.local = threading.local()
        self.counter = itertools.count(1)
        self.relaunch = self.rng.randrange(0, 12)  # starts the listeners may still make
        self.kinds: list[str] = []
        self.born: set[str] = set()  # every run id the runner made, where it makes it
        self.holds: list[
            tuple[int, bool]
        ] = []  # (key, by a listener) per accepted start
        self.finished: collections.Counter = collections.Counter()
        self.free_told: collections.Counter = collections.Counter()
        self.ended_told: collections.Counter = collections.Counter()
        data = helpers.bench_data(folder, limits=helpers.SLOW)
        self.live = FakeLive(bench.parse(data), self.instruments)
        monkeypatch.setattr(runner_module, "WorkerProcess", self.factory)
        monkeypatch.setattr(environments, "is_ready", lambda plugin, folder: True)
        remember = Runner._remember
        born = self.born

        def remembering(runner, run):
            born.add(run.id)
            return remember(runner, run)

        monkeypatch.setattr(Runner, "_remember", remembering)
        self.control = RunControl(
            self.live,
            [helpers.PLUGINS],
            save=self.save,
            exports=lambda: list(self.kinds),
            on_change=self.on_change,
            keep_awake=lambda reason, **kwargs: (None, "stress"),
            settings=RunSettings(
                env=helpers.ENV, hello_timeout=0.3, stop_grace=0.05, start_timeout=5.0
            ),
        )
        self.control._actor._step = self.step  # audited on the actor's own thread
        self.control.on_free(lambda: self.free_told.update([0]))
        self.control.on_free(lambda: self.free_told.update([1]))
        self.control.on_free(self.start_again)
        self.control.on_ended(self.ended)
        self.control.on_ended(self.start_again)
        self.removable = self.control.on_free(lambda: None)

    # the seams

    def factory(self, name, command, cwd, **callbacks):
        script = getattr(self.local, "script", None) or Script()
        return FakeWorkerProcess(
            name, command, cwd, script=script, registry=self.workers, **callbacks
        )

    def save(self, request):
        return SaveTo(
            self.folder / "data",
            user=USER,
            project_name="Project",
            name=request.name,
        )

    def on_change(self):
        self.look()

    def step(self, machine, event):
        """The model's step, audited: nothing the model must never do."""
        new, effects = transition(machine, event)
        try:
            self.audit(machine, event, new, effects)
        except Exception as error:
            self.unexpected.append(f"audit: {error!r}")
        return new, effects

    def audit(self, old, event, new, effects):
        for effect in effects:
            if isinstance(effect, Finish):
                run = new.slot.run
                if run is None or run.id != effect.run or run.claim is None:
                    self.unexpected.append(f"Finish for {effect.run} without its claim")
                self.finished[effect.run] += 1
                if self.finished[effect.run] > 1:
                    self.unexpected.append(f"Finish twice for {effect.run}")
        if isinstance(event, StartRequested) and new.slot.holder == event.key:
            # accepted: a takeover is told no free, its predecessor's ending went on
            self.holds.append((event.key, event.by_listener and old.slot.holds))
        before, after = old.slot.run, new.slot.run
        if (
            before is not None
            and after is not None
            and before.id == after.id
            and before.stop_asked
            and not after.stop_asked
        ):
            self.unexpected.append(f"the stop latch of {before.id} was cleared")
        if isinstance(event, StopRequested):
            was, now = old.slot, new.slot
            if was.starting or was.phase in (Phase.CHECKING, *LIVE_PHASES):
                kept = (
                    now.stop_early
                    or (now.run is not None and now.run.stop_asked)
                    or now.phase in (Phase.MAKING_SAFE, Phase.RELEASING, Phase.IDLE)
                )
                if not kept:
                    self.unexpected.append(f"a Stop was lost in {was.phase}")

    def look(self):
        """What a window may see, from one snapshot."""
        slot = self.control._actor.snapshot().slot
        if slot.phase is Phase.IDLE and not slot.starting:
            if slot.shown is not None and slot.shown.busy:
                self.unexpected.append("view busy with the slot idle")
        view = self.control.view()
        # a run has its id from the runner's `_remember`, before any worker hears it
        if view.run is not None and view.run not in self.born:
            self.unexpected.append(f"view shows run {view.run}, which no runner made")

    def runs(self) -> set[str]:
        return {w._run for w in list(self.workers) if w._run}

    def ended(self, result):
        if result is not None:
            self.ended_told.update([result.run])

    def start_again(self, *args):
        """A listener that starts the next run."""
        if self.relaunch <= 0 or self.listen_rng.random() < 0.5:
            return
        self.relaunch -= 1
        try:
            self.begin(self.listen_rng)
        except self.SHRUGGED:
            pass
        except BaseException as error:
            self.unexpected.append(f"listener start: {type(error).__name__}: {error}")

    def begin(self, rng: random.Random):
        self.local.script = Script.draw(rng)
        number = next(self.counter)
        return self.control.start(
            Request(
                EXPERIMENT,
                {"stop": 1, "step": 0.5},
                f"run{number}-{rng.randrange(10**6)}",
                "",
                "",
            )
        )

    # the clients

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
        self.drain()

    def drain(self) -> None:
        control = self.control
        control.begin_close()
        if not control.close(5.0):
            self.unexpected.append("close did not finish in 5 s")
            control.abandon("stress", force=True)
            control.close(2.0)
        # the finishers tell the free listeners after their last step: `close` may return
        # in between, and the counts below would be read too early
        for thread in threading.enumerate():
            if thread.name == "runcontrol-finish" and thread not in self.before:
                thread.join(5.0)
                if thread.is_alive():  # its runner never ended: say where it waits
                    frame = sys._current_frames().get(thread.ident)
                    where = "".join(traceback.format_stack(frame)[-3:]) if frame else ""
                    self.unexpected.append(
                        f"a finisher still waits for its runner's end: {where}"
                        f" slot {control._actor.snapshot().slot}"
                    )
        control._notifier.call(lambda: None)
        control._io.call(lambda: None)
        control._actor.close(2.0)
        control._close_lanes(2.0)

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
            except self.SHRUGGED:
                pass
            except BaseException as error:
                self.unexpected.append(f"{op}: {type(error).__name__}: {error}")

    def do(self, op: str, rng: random.Random) -> None:
        control = self.control
        if op == "start":
            self.begin(rng)
        elif op == "stop":
            control.stop()
        elif op == "pause":
            control.pause()
        elif op == "resume":
            control.resume()
        elif op == "notes":
            control.set_notes(f"notes {rng.randrange(1000)}")
        elif op == "exports":
            self.kinds = rng.choice([[], ["csv"], ["csv", "nothing-like-it"]])
        elif op == "crash":
            alive = [w for w in list(self.workers) if w.alive]
            if alive:
                rng.choice(alive).crash()
        elif op == "lose":
            self.instruments.lose(rng.choice(NAMES))
        elif op == "wait":
            control.wait(rng.choice([0, 0.005, 0.05]))
        elif op == "view":
            self.look()
        elif op == "close":
            control.close(rng.choice([0, 0.01, 0.2]))
        elif op == "begin_close":
            control.begin_close()
        elif op == "abandon":
            control.abandon("stress", force=rng.random() < 0.3)
        elif op == "unlisten":
            self.removable()

    # after the run

    def problems(self) -> list[str]:
        found = list(self.unexpected) + self.instruments.problems + self.live.problems
        control = self.control
        slot = control._actor.snapshot().slot
        if slot.phase is not Phase.IDLE or slot.starting:
            found.append(
                f"the slot is {slot.phase} (starting {slot.starting}), not idle"
            )
        if self.live.out or self.live.lent != self.live.taken:
            found.append(
                f"loans: lent {self.live.lent}, taken back {self.live.taken},"
                f" out {self.live.out}"
            )
        if self.instruments.overlaps and not self.live.reclaims:
            found.extend(self.instruments.overlaps)  # two live runs
        accepted = len(self.holds)
        freed = accepted - sum(1 for _, by_listener in self.holds if by_listener)
        for which in (0, 1):
            if self.free_told[which] != freed:
                found.append(
                    f"on_free listener {which} told {self.free_told[which]} times for"
                    f" {freed} freed slots ({accepted} accepted starts)"
                )
        if any(count > 1 for count in self.ended_told.values()):
            found.append(f"a run's ending told twice: {dict(self.ended_told)}")
        for worker in self.workers:
            if worker.alive:
                found.append(f"a fake worker still alive ({worker.name})")
            if not worker.finished():
                found.append(f"a fake worker's thread still running ({worker.name})")
        for run in self.runs() - self.born:
            found.append(f"a worker has run {run}, which no runner made")
        left = lingering(self.before)
        if left:
            found.append(f"threads left behind: {left}")
        if not self.live.reclaims:
            for name, open_runs in self.instruments.open.items():
                if open_runs:
                    found.append(
                        f"{name}: run.begin without run.end {sorted(open_runs)}"
                    )
        if self.instruments.held:
            found.append(f"instruments still held: {sorted(self.instruments.held)}")
        for path in (self.folder / "data").rglob("run.json"):
            if "ended" not in json.loads(path.read_text()):
                found.append(f"a record never closed: {path.parent.name}")
        if control.view().busy:
            found.append("the view is busy after the close")
        return found

    def dump(self, path: Path) -> None:
        """Where each thread is, and what the model thinks, in a hang."""
        names = {t.ident: t.name for t in threading.enumerate()}
        lines = [f"seed {self.seed}", ""]
        for ident, frame in sys._current_frames().items():
            lines.append(f"--- {names.get(ident, ident)}")
            lines.extend(traceback.format_stack(frame))
        actor = self.control._actor
        lines += [
            "",
            f"snapshot: {actor.snapshot()}",
            f"inbox length: {actor._inbox.qsize()}",
            f"_go: {self.control._go}",
            f"holds: {self.holds}",
            f"workers alive: {[w.name for w in self.workers if w.alive]}",
        ]
        path.write_text("\n".join(lines))


def walk_control(
    tmp_path, monkeypatch, seeds_to_walk, iteration=ControlIteration
) -> collections.Counter:
    """Walk the seeds; the totals say what they exercised."""
    totals: collections.Counter = collections.Counter()
    for seed in seeds_to_walk:
        folder = tmp_path / f"ct{seed}"
        folder.mkdir()
        with monkeypatch.context() as patch:
            one = iteration(seed, folder, patch)
            thread = threading.Thread(
                target=one.run, name="fake-iteration", daemon=True
            )
            thread.start()
            thread.join(WATCHDOG)
            if thread.is_alive():
                report = tmp_path / f"stress-control-{seed}.txt"
                one.dump(report)
                pytest.fail(
                    f"deadlock: seed {seed} (replay: NANOAPP_STRESS_SEED={seed});"
                    f" frames in {report}"
                )
            found = one.problems()
            totals["loans"] += one.live.lent
            totals["workers run"] += len(one.runs())
            totals["endings told"] += len(one.ended_told)
        totals.update(getattr(one, "counted", lambda: {})())
        assert not found, (
            f"seed {seed} (replay: NANOAPP_STRESS_SEED={seed}): " + "; ".join(found)
        )
        shutil.rmtree(folder, ignore_errors=True)
    return totals


def test_random_clients_never_deadlock_a_run_control(tmp_path, monkeypatch):
    chosen = seeds()
    totals = walk_control(tmp_path, monkeypatch, chosen)
    if len(chosen) >= 20:  # a replay of one seed may refuse every start
        assert totals["loans"] > 0 and totals["workers run"] > 0, (
            f"the stress exercised nothing: {dict(totals)} over {len(chosen)} seeds"
        )
    print(f"run control stress: {dict(totals)} over {len(chosen)} seeds")


def test_a_close_that_comes_while_a_start_gives_up_leaves_the_slot_free(
    tmp_path, monkeypatch
):
    # found by the stress: a `close` between `over` and the ending listeners' last
    # step closed the actor, the step was dropped and the slot stayed RELEASING
    walk_control(tmp_path, monkeypatch, [20261429])


# --- a run's ending, told once; a close from a listener ------------------------------------------


def one_control(tmp_path, monkeypatch, *, finish_after=None) -> ControlIteration:
    """A `ControlIteration` with no starts of its own: tests add their listeners."""
    folder = tmp_path / "one"
    folder.mkdir()
    one = ControlIteration(1, folder, monkeypatch)
    one.relaunch = 0
    one.local.script = Script(finish_after=finish_after)
    return one


def listened(one: ControlIteration) -> tuple[list, list]:
    """Add a test's ending and free listeners; return what they hear."""
    control = one.control
    told: list = []
    freed: list = []
    control.on_ended(lambda result: told.append(result))
    control.on_free(lambda: freed.append(1))
    return told, freed


def settled(one: ControlIteration) -> None:
    one.drain()
    found = [p for p in one.problems() if "told twice" not in p]
    assert not found, found


def test_a_listener_start_that_took_the_slot_keeps_the_control_open_for_its_ending(
    tmp_path, monkeypatch
):
    """Found by the queue stress: a run's ending listener starts the next run (it takes
    the slot over) and a close from the notify lane comes meanwhile. The first run's
    finisher, whose last step is no longer its own, must not wind the control up: the
    second run's ending has the last step, and it needs the actor."""
    one = one_control(tmp_path, monkeypatch, finish_after=1)
    control = one.control
    told, freed = listened(one)
    taken, go_on = threading.Event(), threading.Event()
    first_over, second_may_end = threading.Event(), threading.Event()
    free_told = threading.Event()
    control.on_free(free_told.set)
    real_end, real_notify = control._end, control._notify_ended

    def start(number: int) -> str:
        one.local.script = Script(finish_after=1)
        return control.start(
            Request(EXPERIMENT, {"stop": 1, "step": 0.5}, f"r{number}", "", "")
        )

    def relaunch(result):
        if result is None or relaunched:
            return
        relaunched.append(result.run)
        start(2)  # accepted while the first ending's listeners run: takes the slot over
        taken.set()
        assert go_on.wait(10)

    def end(go, result, unknown):
        if go.key == 2:
            assert second_may_end.wait(10)
        return real_end(go, result, unknown)

    def notify_ended(go, *args, **kwargs):
        try:
            return real_notify(go, *args, **kwargs)
        finally:
            if go.key == 1:
                first_over.set()

    relaunched: list[str] = []  # the first ending only starts the second run
    control.on_ended(relaunch)
    monkeypatch.setattr(control, "_end", end)
    monkeypatch.setattr(control, "_notify_ended", notify_ended)
    start(1)
    assert taken.wait(10), "the listener never started the second run"
    control.begin_close()
    # a close from a lane listener: the last step is not in, so the last step winds up
    control._notifier.call(lambda: control._close_when_over(None))
    go_on.set()
    assert first_over.wait(10)
    second_may_end.set()
    assert free_told.wait(10), "the second run's ending did not free the slot"
    control.wait(10)
    control._notifier.call(lambda: None)
    assert len(freed) == 1
    assert not control._actor.snapshot().slot.phase.name == "RELEASING"
    settled(one)


def test_an_aborted_start_that_is_the_last_step_winds_up_after_a_late_close(
    tmp_path, monkeypatch
):
    """Review of the queue: a start refused after it took the slot (nothing lent) frees the
    slot itself. A close from the notify lane that came before that last step set
    `_late_close`; that step must wind the control up, or its threads stay alive."""
    from nanoapp_core.errors import RunRefused

    one = one_control(tmp_path, monkeypatch)
    control = one.control
    told, freed = listened(one)
    at_mine, go_on = threading.Event(), threading.Event()
    real_mine = control._mine

    def mine(go):
        # the second `_mine` of `_abort`: the slot's `freed` is set by then
        if go.freed.is_set() and threading.current_thread().name == "starter":
            at_mine.set()
            assert go_on.wait(10)
        return real_mine(go)

    monkeypatch.setattr(control, "_mine", mine)
    refused: list[BaseException] = []

    def starter():
        try:  # an unknown experiment: `_start` raises after the slot is taken
            control.start(Request("scenarios:scenarios:nope", {}, "r", "", ""))
        except RunRefused as error:
            refused.append(error)

    thread = threading.Thread(target=starter, name="starter")
    thread.start()
    assert at_mine.wait(10)
    assert control._notifier.call(lambda: control.close(5))  # a close from the lane
    go_on.set()
    thread.join(10)
    assert refused, "the start was not refused"
    control._actor._thread.join(10)
    control._notifier._thread.join(10)
    assert not control._actor._thread.is_alive()
    assert not control._notifier._thread.is_alive()
    assert len(freed) == 1


def test_two_abandons_of_one_run_tell_its_ending_once(tmp_path, monkeypatch):
    """The first to claim the ending tells it; the other, though it took the loan back,
    tells nothing."""
    one = one_control(tmp_path, monkeypatch)
    control = one.control
    told, freed = listened(one)
    first_at_claim = threading.Event()
    second_claimed = threading.Event()
    own_may_end = threading.Event()
    real_annotate = control._annotate
    real_end = control._end

    def annotate(go, expect=None, **facts):
        if not (facts.get("ended") and facts.get("abandoned")):
            return real_annotate(go, expect, **facts)
        if threading.current_thread().name == "abandon-first":
            first_at_claim.set()
            assert second_claimed.wait(10)
        claimed = real_annotate(go, expect, **facts)
        if threading.current_thread().name == "abandon-second":
            second_claimed.set()
        return claimed

    def end(go, result, unknown):
        own_may_end.wait(10)
        return real_end(go, result, unknown)

    monkeypatch.setattr(control, "_annotate", annotate)
    monkeypatch.setattr(control, "_end", end)
    one.begin(random.Random(1))
    answers: dict[str, bool] = {}

    def abandon(name):
        answers[name] = control.abandon("test", force=True)

    first = threading.Thread(target=abandon, args=("first",), name="abandon-first")
    first.start()
    assert first_at_claim.wait(10)
    second = threading.Thread(target=abandon, args=("second",), name="abandon-second")
    second.start()
    second.join(15)
    first.join(15)
    own_may_end.set()
    control.wait(5)
    control._notifier.call(lambda: None)
    assert answers == {"first": True, "second": True}
    assert [r.state.value for r in told] == ["failed"]
    assert told[0].error and "abandoned" in told[0].error
    assert len(freed) == 1
    settled(one)


def test_an_abandon_during_an_ending_tells_nothing_the_ending_tells_once(
    tmp_path, monkeypatch
):
    """The run's own ending claimed first (it waits in `give_back`): an abandon takes
    the loan back and frees the slot, but the ending's result is the one listeners get."""
    one = one_control(tmp_path, monkeypatch, finish_after=1)
    control = one.control
    told, freed = listened(one)
    entered, gate = threading.Event(), threading.Event()
    real_lend = one.live.lend

    def lend(names, **kwargs):
        loan = real_lend(names, **kwargs)
        give_back = loan.give_back

        def held(*args, **more):
            entered.set()
            gate.wait(10)
            return give_back(*args, **more)

        return dataclasses.replace(loan, give_back=held)

    monkeypatch.setattr(one.live, "lend", lend)
    one.begin(random.Random(1))
    assert entered.wait(10), "the ending never reached give_back"
    abandoned = threading.Thread(
        target=lambda: control.abandon("test", force=True), daemon=True
    )
    abandoned.start()
    abandoned.join(15)
    assert not abandoned.is_alive()
    assert told == []  # the abandon told nothing
    assert not control.view().busy
    assert control.close(
        5
    )  # the control is over before its own ending is: it ends on its own
    gate.set()
    deadline = time.monotonic() + 10
    while not told and time.monotonic() < deadline:
        time.sleep(0.01)
    control._notifier.call(lambda: None)
    assert [r.state.value for r in told] == ["done"]
    assert not any(r.error and "abandoned" in r.error for r in told)
    assert len(freed) == 1
    assert one.live.lent == one.live.taken == 1
    assert not control.view().busy
    settled(one)


def test_a_close_from_an_on_change_listener_does_not_wait_for_the_exports(
    tmp_path, monkeypatch
):
    """`on_change` runs on the notifier lane, which the ending's listeners are read
    from: a `close` there that waited for the ending to be over would wait out its grace."""
    one = one_control(tmp_path, monkeypatch, finish_after=1)
    control = one.control
    listened(one)
    took: list[float] = []

    def on_change():
        view = control.view()
        if view.state == "done" and not view.busy and not took:
            began = time.monotonic()
            took.append(0.0)
            control.close(None)
            took[0] = time.monotonic() - began

    control._on_change = on_change
    one.begin(random.Random(1))
    deadline = time.monotonic() + 10
    while not took and time.monotonic() < deadline:
        time.sleep(0.01)
    assert took, "on_change never saw the end"
    control.wait(5)
    assert took[0] < 1.0, f"close took {took[0]:.1f} s inside on_change"
    # nothing left behind once the wind-up has run
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not control._notifier.threads() and not control._io.threads():
            break
        time.sleep(0.01)
    assert not control._notifier.threads() and not control._io.threads()
    assert not control._actor._thread.is_alive()
    settled(one)


# --- a queue over the run control ----------------------------------------------------------------


class FakeAwake:
    """The queue's `keep_awake`: counts the holds taken and let go (its own lane's thread)."""

    def __init__(self):
        self.taken = 0
        self.released = 0

    def __call__(self, reason, **kwargs):
        self.taken += 1
        return SimpleNamespace(release=self.release), None

    def release(self):
        self.released += 1


class QueueIteration(ControlIteration):
    """`ControlIteration` with a `RunQueue` on its control, the lending on: clients also
    add, remove, take, move, clear, run, hold-after, proceed and stop the queue, while
    runs end by every road (abandon, crash, lost instrument, a Stop of the control).

    Audited on the queue actor's own thread: no entry lost (an entry leaves only by a
    remove, a take, a clear, a close or the answer of its start), none started twice, a
    held, off or closed queue hands nothing over, a stopped last run holds nothing (PR #90).
    Looked at from the clients: position and total always agree with the entries; the
    control starts only what the model handed over."""

    OPS = ControlIteration.OPS + (
        ("qadd", 6),
        ("qseries", 1.5),
        ("qremove", 2),
        ("qtake", 1),
        ("qmove", 1.5),
        ("qhold", 1),
        ("qclear", 1),
        ("qrun", 5),
        ("qhold_after", 1.5),
        ("qproceed", 3),
        ("qstop", 2),
        ("qview", 2),
        ("qclose", 0.15),
    )

    def __init__(self, seed: int, folder: Path, monkeypatch):
        super().__init__(seed, folder, monkeypatch)
        self.awake = FakeAwake()
        self.qproblems: list[str] = []
        self.qstarted: collections.Counter = (
            collections.Counter()
        )  # id -> started answers
        self.qnames = itertools.count(1)
        self.queue = RunQueue(
            self.control, on_change=self.look_queue, keep_awake=self.awake
        )
        self.queue._actor._step = self.queue_step  # audited on the actor's own thread
        real_start = self.control.start

        def start(request):
            if request.name.startswith("q"):
                feeding = self.queue._actor.snapshot().queue.feeding
                if feeding is None or feeding.request is not request:
                    self.qproblems.append(f"{request.name} started, not handed over")
            return real_start(request)

        self.control.start = start

    # audit

    def queue_step(self, machine, event):
        new, effects = transition(machine, event)
        try:
            self.queue_audit(machine, event, new, effects)
        except Exception as error:
            self.qproblems.append(f"audit: {error!r}")
        return new, effects

    @staticmethod
    def runs_of(queue) -> set[int]:
        found = {i.id for i in queue.items if i.kind == "run"}
        if queue.feeding is not None:
            found.add(queue.feeding.id)
        return found

    def queue_audit(self, old, event, new, effects):
        before, after = old.queue, new.queue
        for effect in effects:
            if isinstance(effect, StartEntry) and (
                after.held is not None or not after.on or after.closed
            ):
                self.qproblems.append(
                    "a held, off or closed queue handed an entry over"
                )
            if isinstance(effect, StartEntry) and effect.item != after.feeding:
                self.qproblems.append("an entry handed over that is not in hand")
        lost = self.runs_of(before) - self.runs_of(after)
        allowed: set[int] = set()
        if isinstance(event, (QRemove, QTake)):
            allowed = {event.id}
        elif isinstance(event, (QClear, QClose)):
            allowed = {i.id for i in before.items}
        elif isinstance(event, EntryOutcome) and before.feeding is not None:
            if event.id == before.feeding.id and (
                event.kind == "started" or before.dropped or before.closed
            ):
                allowed = {event.id}
        if lost - allowed:
            self.qproblems.append(
                f"entries lost by {type(event).__name__}: {lost - allowed}"
            )
        if (
            isinstance(event, EntryOutcome)
            and before.feeding is not None
            and event.id == before.feeding.id
            and event.kind == "started"
        ):
            self.qstarted[event.id] += 1
            if self.qstarted[event.id] > 1:
                self.qproblems.append(f"entry {event.id} started twice")
        if (
            after.held == ("stopped", ())
            and not after.items
            and before.held != after.held
            and isinstance(event, (Ended, EntryOutcome))
        ):
            self.qproblems.append("a stopped last run holds the queue")

    def look_queue(self):
        """What a window may see of the queue, one snapshot."""
        view = self.queue.view()
        waiting = sum(1 for e in view.entries if e.kind == "run")
        if view.waiting != waiting:
            self.qproblems.append(f"waiting {view.waiting} for {waiting} entries")
        if view.on:
            if view.position is None or view.total is None:
                self.qproblems.append("on without a position")
            elif view.position < 0 or view.total != view.position + waiting:
                self.qproblems.append(
                    f"position {view.position} of {view.total} for {waiting} waiting"
                )
            if view.held is not None:
                self.qproblems.append("on and held")
        elif view.position is not None or view.total is not None:
            self.qproblems.append("off with a position")

    # clients

    def request(self, rng: random.Random) -> Request:
        name = f"q{next(self.qnames)}-{rng.randrange(10**6)}"
        return Request(EXPERIMENT, {"stop": 1, "step": 0.5}, name, "", "")

    def entry_id(self, rng: random.Random):
        entries = self.queue.view().entries
        return rng.choice(entries).id if entries and rng.random() < 0.9 else 10**6

    def do(self, op: str, rng: random.Random) -> None:
        if not op.startswith("q"):
            return super().do(op, rng)
        queue = self.queue
        self.local.script = Script.draw(rng)
        try:
            if op == "qadd":
                queue.add(self.request(rng))
            elif op == "qseries":
                queue.add_series(
                    self.request(rng), "stop", "1,2,3", wait_between=rng.random() < 0.3
                )
            elif op == "qremove":
                queue.remove(self.entry_id(rng))
            elif op == "qtake":
                queue.take(self.entry_id(rng))
            elif op == "qmove":
                queue.move(self.entry_id(rng), rng.choice([-1, 1]))
            elif op == "qhold":
                queue.add_hold(self.entry_id(rng))
            elif op == "qclear":
                queue.clear()
            elif op == "qrun":
                queue.run()
            elif op == "qhold_after":
                queue.hold_after(rng.random() < 0.6)
            elif op == "qproceed":
                queue.proceed()
            elif op == "qstop":
                queue.stop()
            elif op == "qview":
                self.look_queue()
            elif op == "qclose":
                queue.close()
        except KeyError:
            pass  # an entry another client took first

    # run

    def drain(self) -> None:
        self.queue.close()
        super().drain()
        self.queue._actor.wait(Cond.UNFED, 5.0)  # a feed on a listener's thread
        self.queue._shut()  # what the last start in hand does itself
        left = self.queue._actor.threads()
        if left:
            self.qproblems.append(f"queue threads left: {[t.name for t in left]}")
        self.queue._actor.close(2.0)

    def problems(self) -> list[str]:
        found = super().problems() + self.qproblems
        state = self.queue._actor.snapshot().queue
        if state.feeding is not None:
            found.append(f"an entry still in hand: {state.feeding}")
        if state.on:
            found.append("the queue still on after close")
        if self.awake.taken != self.awake.released:
            found.append(
                f"the PC held awake {self.awake.taken} times, let go {self.awake.released}"
            )
        return found

    def counted(self) -> dict[str, int]:
        return {
            "queue starts": sum(self.qstarted.values()),
            "queue holds taken": self.awake.taken,
        }

    def dump(self, path: Path) -> None:
        super().dump(path)
        actor = self.queue._actor
        path.write_text(
            path.read_text()
            + f"\n\nqueue snapshot: {actor.snapshot().queue}\n"
            + f"queue inbox length: {actor._inbox.qsize()}\n"
        )


def test_random_clients_never_deadlock_a_queue_over_a_run_control(
    tmp_path, monkeypatch
):
    chosen = seeds()
    totals = walk_control(tmp_path, monkeypatch, chosen, QueueIteration)
    if len(chosen) >= 20:  # replaying one seed may refuse every start
        assert totals["loans"] > 0 and totals["workers run"] > 0, dict(totals)
        assert totals["queue starts"] > 0, (
            f"the queue started nothing: {dict(totals)} over {len(chosen)} seeds"
        )
    print(f"queue stress: {dict(totals)} over {len(chosen)} seeds")
