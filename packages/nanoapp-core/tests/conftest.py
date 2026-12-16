"""Fixtures that several of the core's test files share."""

import os
import sys
import time
import uuid

import pytest

from core_support import live as support
from core_support.analyses import make_run, sweep
from core_support.analyses_run import FET
from core_support.analyses_run import AnalysisRig
from core_support.kept import Outcome
from core_support.lend import BOTH, until
from core_support.lend_run import two_rig
from core_support.live import FOLDERS, processes_with
from core_support.roles import InstrumentsRig
from core_support.queue_rig import FakeControl
from core_support.runcontrol_rig import Bundle
from core_support.runner import WAIT, RunnerRig, alive, instruments_data
from nanoapp_core import instruments
from nanoapp_core import runcontrol
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import Instruments
from nanoapp_core.runner import RunSettings, Runner, SaveTo
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.worker import WorkerProcess


@pytest.fixture
def make(tmp_path, monkeypatch):
    rigs, pids = [], []

    class Recorded(WorkerProcess):
        """Tell the pid of every worker started."""

        def start(self, hello_timeout=20.0):
            try:
                return super().start(hello_timeout)
            finally:
                if self.pid is not None:
                    pids.append((self.name, self.pid))

    monkeypatch.setattr(runner_module, "WorkerProcess", Recorded)
    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def build(data=None, **kwargs):
        rig = RunnerRig(
            instruments_data(tmp_path) if data is None else data, pids, **kwargs
        )
        rigs.append(rig)
        return rig

    yield build
    for rig in rigs:
        rig.runner.close()
    deadline = time.monotonic() + WAIT
    for _, pid in pids:
        while alive(pid):
            assert time.monotonic() < deadline, "a worker process is still running"
            time.sleep(0.02)


@pytest.fixture
def token(monkeypatch):
    """Marks every process a test starts; none may be left when it ends."""
    value = f"NANOAPP_LIVE_TEST_{uuid.uuid4().hex}"
    monkeypatch.setenv(value, "1")
    yield value
    deadline = time.monotonic() + 15
    left = processes_with(value)
    while left and time.monotonic() < deadline:
        time.sleep(0.1)
        left = processes_with(value)
    assert not left, f"processes left running: {left}"


@pytest.fixture
def make_rig(tmp_path, token):
    """Build rigs; each is closed when the test ends, and no worker may be left."""
    made = []

    def make(**kwargs):
        rig = support.LiveInstrumentsRig(kwargs.pop("tmp_path", tmp_path), **kwargs)
        made.append(rig)
        return rig

    yield make
    for rig in made:
        try:
            rig.close(timeout=30.0)
        except Exception:
            pass
        assert rig.live.pids() == [], "a driver worker was left"


@pytest.fixture
def run(tmp_path):
    """`run(rig, roles, experiment, params)`: lend, start (with what the loan holds), wait,
    give back; a refused start gives back what the refusal carries. Loans still out at the
    end are given back."""
    loans = []

    def go(rig, roles, experiment, params=None, *, save=True, meanwhile=None, **more):
        out = Outcome()
        out.loan = loan = rig.live.loans.lend(roles)
        loans.append(loan)
        runner = Runner(
            FOLDERS,
            loan.instrument_set,
            on_event=lambda e: (e.run and loan.expect(e.run), out.events.append(e)),
            instruments=loan.instruments,
            settings=RunSettings(env=support.ENV),
        )
        try:
            try:
                runner.start(
                    experiment,
                    params,
                    save=(
                        SaveTo(
                            tmp_path / "data" / "Project",
                            user={"folder": "Giulio", "name": "Giulio"},
                            project_name="Project",
                            name="e",
                        )
                        if save
                        else None
                    ),
                    kept=loan.kept,
                    **more,
                )
                if meanwhile is not None:  # while the run is going: `meanwhile(runner)`
                    meanwhile(runner)
                out.result = runner.wait(WAIT)
                assert out.result is not None, "the run did not end"
            except Refused as error:
                out.refused = error
                out.result = error.run_result
        finally:
            runner.close()
        loan.give_back(out.result)
        until(lambda: not rig.view().lent, "the loan to end")
        return out

    yield go
    for loan in loans:
        loan.give_back(None)


@pytest.fixture
def rig_for(monkeypatch):
    rigs, pids, protocols = [], [], []

    class Recorded(WorkerProcess):
        def start(self, hello_timeout=20.0):
            try:
                hello = super().start(hello_timeout)
                protocols.append((self.name, hello.protocol))
                return hello
            finally:
                if self.pid is not None:
                    pids.append((self.name, self.pid))

    monkeypatch.setattr(runner_module, "WorkerProcess", Recorded)
    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def build(built, folders, **settings):
        rig = InstrumentsRig(built, pids, folders, protocols, **settings)
        rigs.append(rig)
        return rig

    yield build
    for rig in rigs:
        rig.runner.close()
    deadline = time.monotonic() + WAIT
    for _, pid in pids:
        while alive(pid):
            assert time.monotonic() < deadline, "a worker process still running"
            time.sleep(0.02)


@pytest.fixture
def lend(make_rig):
    """`lend(rig, roles)`; every loan still out is given back before the rigs close."""
    loans = []

    def take(rig, roles, expect="r1", **kwargs):
        loan = rig.live.loans.lend(roles, **kwargs)
        if expect:  # the run the notices of these tests name
            loan.expect(expect)
        loans.append(loan)
        return loan

    yield take
    for loan in loans:
        loan.give_back(None)


@pytest.fixture
def calls(monkeypatch):
    """Every `Instruments.connect` and `disconnect` from now on."""
    made = []
    for name in ("connect", "disconnect"):

        def wrapper(self, *args, _name=name, _real=getattr(Instruments, name), **kw):
            made.append(_name)
            return _real(self, *args, **kw)

        monkeypatch.setattr(Instruments, name, wrapper)
    return made


@pytest.fixture
def requests(monkeypatch):
    """Every (instrument, method) sent through `Instruments.request` from now on."""
    made = []
    real = Instruments.request

    def request(self, name, method, /, **params):
        made.append((name, method))
        return real(self, name, method, **params)

    monkeypatch.setattr(Instruments, "request", request)
    return made


@pytest.fixture
def instruments_traffic(monkeypatch):
    """Every (instrument, method) the instruments' own runs (`instruments-N`) send from now on."""
    made = []
    real = Instruments.request

    def request(self, name, method, /, **params):
        if str(params.get("run", "")).startswith("instruments-"):
            made.append((name, method))
        return real(self, name, method, **params)

    monkeypatch.setattr(Instruments, "request", request)
    return made


@pytest.fixture
def short_waits(monkeypatch):
    """A broken ending must fail a test in seconds, not hold it for a minute.

    Not automatic: a test file asks for it with `usefixtures`."""
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.02)


@pytest.fixture
def borrow(make_rig, lend):
    """`borrow(rig, roles)` lends and builds a runner on the loan; runners are closed
    (the instruments stay) and every loan given back before the rigs close."""
    runners = []

    def take(rig, roles=BOTH, **settings):
        loan = lend(rig, roles, expect=None)
        runner = Runner(
            [support.REPO / "plugins", support.PLUGINS],
            loan.instrument_set,
            on_event=lambda event: event.run and loan.expect(event.run),
            instruments=loan.instruments,
            settings=RunSettings(env=support.ENV, **settings),
        )
        runners.append(runner)
        return loan, runner

    yield take
    for runner in runners:
        runner.close()


@pytest.fixture
def loan_lends(monkeypatch):
    """The lends and releases the loan itself makes (`lend` / `release` of `Instruments`
    called from the lending code), as (kind, names)."""
    made = []
    for kind in ("lend", "release"):

        def spy(self, names, _kind=kind, _real=getattr(Instruments, kind)):
            names = list(names)
            frame, callers = sys._getframe(1), set()
            while frame is not None:
                callers.add(frame.f_code.co_name)
                frame = frame.f_back
            if callers & {"_lend_instruments", "_finish_loan"}:
                made.append((_kind, names))
            return _real(self, names)

        monkeypatch.setattr(Instruments, kind, spy)
    return made


@pytest.fixture
def control(make_rig, tmp_path, monkeypatch, token):
    made = []

    def build(rig=None, **kwargs):
        rig = rig or two_rig(make_rig, tmp_path)
        bundle = Bundle(rig, tmp_path, monkeypatch, **kwargs)
        made.append(bundle)
        return bundle

    yield build
    for bundle in made:
        bundle.rc.close()


@pytest.fixture
def cli_token():
    """Marks every process a CLI test starts; none may be left when it ends."""
    value = f"NANOAPP_CLI_TEST_{uuid.uuid4().hex}"
    yield value
    deadline = time.monotonic() + 10
    left = processes_with(value)
    while left and time.monotonic() < deadline:
        time.sleep(0.1)
        left = processes_with(value)
    assert not left, f"processes left running: {left}"


@pytest.fixture
def env(cli_token):
    return {**os.environ, "UV_OFFLINE": "1", cli_token: "1"}


@pytest.fixture
def rig(monkeypatch):
    rigs_made, pids = [], []

    class Recorded(WorkerProcess):
        def start(self, hello_timeout=20.0):
            try:
                return super().start(hello_timeout)
            finally:
                if self.pid is not None:
                    pids.append((self.name, self.pid))

    monkeypatch.setattr(runner_module, "WorkerProcess", Recorded)
    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def make():
        found = AnalysisRig(pids)
        rigs_made.append(found)
        return found

    yield make
    for each in rigs_made:
        each.runner.close()
    deadline = time.monotonic() + WAIT
    for _, pid in pids:
        while alive(pid):
            assert time.monotonic() < deadline, "a worker process is still running"
            time.sleep(0.02)


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def project(data):
    return data / "giulio" / "Graphene"


@pytest.fixture
def runs(project):
    a = make_run(
        project,
        "run-a",
        sweep(4, scale=2.0),
        FET,
        run="a",
        name="Sweep A",
        sample="chip 4",
    )
    b = make_run(
        project,
        "run-b",
        sweep(4, scale=4.0),
        FET,
        run="b",
        name="Sweep B",
        sample="chip 4",
    )
    return a, b


@pytest.fixture
def fake():
    return FakeControl()


@pytest.fixture
def made(fake):
    queues = []

    def build(**kwargs):
        queue = RunQueue(fake, **kwargs)
        queues.append(queue)
        return queue

    yield build
    for queue in queues:
        queue.close()
