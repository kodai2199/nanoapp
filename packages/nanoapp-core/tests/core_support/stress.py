"""What the stress tests and the shared-actor test share: a scripted experiment worker and a
fake instruments set with the real surface, so a run costs milliseconds."""

import collections
import dataclasses
import random
import threading

from nanoapp_core.instruments import InstrumentLost, State, Status
from nanoapp_core.worker import Hello, WorkerDied, WorkerTimeout
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import RemoteError

EXPERIMENT = "scenarios:scenarios:sweep"
NAMES = ("m",)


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

    def check_declared(self, expected, timeout=10.0, plugin=""):
        pass

    def refuse_start(self):
        self._die(-9)

    # life

    def start(self, hello_timeout=20.0):
        if self._ended.is_set():
            raise WorkerDied(Problem("ended-first", {"name": self.name}))
        delay = float("inf") if self.script.hang else self.script.hello_delay
        if self._ended.wait(min(delay, hello_timeout)):
            raise WorkerDied(Problem("ended-first", {"name": self.name}))
        if delay > hello_timeout:
            self._die(-9)
            raise WorkerTimeout(
                Problem("no-hello", {"name": self.name, "seconds": hello_timeout})
            )
        with self._lock:
            if self._ended.is_set():
                raise WorkerDied(Problem("ended-first", {"name": self.name}))
            self._started = True
        return Hello(1, "fake", "experiment", self._pid, "fake")

    def request(self, method, /, timeout=30.0, quiet=None, **params):
        if not self.alive:
            raise WorkerDied(
                Problem(
                    "not-running",
                    {
                        "name": self.name,
                        "exit_code": self.exit_code,
                        "tail": self.stderr_tail(),
                    },
                )
            )
        if method == "start":
            self._run = params["run"]
            self._spawn("body", self._body)

    def ask(self, message, timeout=30.0, quiet=None):
        return self.request(
            message.wire, timeout=timeout, quiet=quiet, **message.to_json()
        )

    def notify(self, method, /, **params):
        if not self.alive:
            raise WorkerDied(
                Problem(
                    "not-running",
                    {
                        "name": self.name,
                        "exit_code": self.exit_code,
                        "tail": self.stderr_tail(),
                    },
                )
            )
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
                self._report("stopped")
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
        self.lent: set[str] = set()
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

    def lend(self, names):
        with self._lock:
            for name in names:
                if name in self.lent:
                    self.problems.append(f"{name} lent twice")
                self.lent.add(name)

    def release(self, names):
        with self._lock:
            self.lent.difference_update(names)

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

    def send(self, name, message):
        self.notify(name, message.wire, **message.to_json())

    def ask(self, name, message, /, *, timeout=None, quiet=None):
        return self.request(name, message.wire, **message.to_json())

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
