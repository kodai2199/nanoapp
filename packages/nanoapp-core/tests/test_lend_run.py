"""Lending the bench's instruments to a run: the runner's side.

A runner built on a loan's instruments borrows them: it never connects, disconnects or
closes one, every way a run can end leaves them connected, and `give_back(result)` brings
the bench back (with what the run could not make safe). Each loan is made from a live bench
over file meters, and the run is a real experiment in a real worker.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest
from nanoapp_core import bench, errors
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import Refused
from nanoapp_core.runner import Runner, RunSettings, SaveTo
from nanoapp_core.runstate import RunResult, RunState
from nanoapp_sdk.transport.protocol import RemoteError

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lending = load("test_lend_for_run", HERE / "test_lend.py")
support = lending.support
make_rig = lending.make_rig
token = lending.token
lend = lending.lend
calls = lending.calls
requests = lending.requests
bench_traffic = lending.bench_traffic
bench_rig = lending.bench_rig
until = lending.until
project = lending.project
instrument = lending.instrument
FULL = lending.FULL
BOTH = lending.BOTH
WAIT = lending.WAIT
filemeter = support.filemeter

SLOW = {"max_voltage": 30.0, "max_step": 0.1, "step_delay": 0.02}
LONG = {"stop": 20, "step": 1}
ZERO = {"a": 0.0, "b": 0.0}
USER = {"folder": "Giulio", "name": "Giulio"}
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    """A broken ending must fail a test in seconds, not hold it for a minute."""
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)


def exp(name):
    return f"scenarios:scenarios:{name}"


def save_to(tmp_path, name="e"):
    return SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name=name
    )


def two_rig(make_rig, tmp_path, limits=SLOW, **kwargs):
    """gate on meter m, drain on meter n: both connected, the bench reading."""
    roles = project(gate=("m:a", limits), drain=("n:a", limits))
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), roles=roles, **kwargs)
    rig.connected("m", "n")
    rig.wait_until(
        lambda v: rig.role("drain").readings[0].value is not None,
        what="the second reading",
    )
    return rig


@pytest.fixture
def borrow(make_rig, lend):
    """`borrow(rig, roles)` lends and builds a runner on the loan; runners are closed
    (the instruments stay) and every loan given back before the rigs close."""
    runners = []

    def take(rig, roles=BOTH, **settings):
        loan = lend(rig, roles, expect=None)
        runner = Runner(
            [support.REPO / "plugins", support.PLUGINS],
            loan.bench,
            on_event=lambda event: event.run and loan.expect(event.run),
            instruments=loan.instruments,
            settings=RunSettings(env=support.ENV, **settings),
        )
        runners.append(runner)
        return loan, runner

    yield take
    for runner in runners:
        runner.close()


def wait_for_voltage(tmp_path, name="m"):
    until(
        lambda: any(volts for _, volts in filemeter.voltages(tmp_path / name)),
        "the experiment to set a voltage",
    )


def back_to_normal(
    rig, loan, runner, result, *, same_pids, calls_=None, names=("m", "n")
):
    """What every ending owes the bench: the instruments connected, the bench reading."""
    runner.close()  # a borrowed runner leaves them open
    for name in names:
        until(
            lambda: rig.instrument_view(name).state == "connected", f"{name} connected"
        )
    loan.give_back(result)
    until(lambda: not rig.view().lent, "the loan to end")
    for role in BOTH:
        rig.wait_until(
            lambda v, role=role: rig.role(role).readings[0].value is not None,
            what=f"the bench to read {role} again",
        )
    if same_pids is not None:
        assert rig.live.pids() == same_pids
    if calls_ is not None:
        assert calls_ == []


# 1. a run through a loan


def test_a_run_through_a_loan_connects_nothing_and_the_bench_reads_after(
    make_rig, tmp_path, borrow, calls, requests, bench_traffic
):
    rig = two_rig(make_rig, tmp_path)
    until(lambda: len(bench_traffic) >= 4, "the bench's reads")
    pids = rig.live.pids()
    calls.clear()
    loan, runner = borrow(rig)
    at_lend = list(bench_traffic)
    first = len(requests)
    runner.start(exp("sweep"), {"stop": 1.0, "step": 0.5}, save=save_to(tmp_path))
    result = runner.wait(WAIT)
    assert result.state is RunState.DONE and result.safe and not result.not_safe
    assert bench_traffic == at_lend  # the bench sent nothing from lend to the end
    assert rig.live.pids() == pids and calls == []
    assert [
        m for n, m in requests[first:] if n == "m" and m in ("run.begin", "run.end")
    ] == [
        "run.begin",
        "run.end",
    ]  # one run on the driver: the run's, not the bench's
    assert filemeter.last(tmp_path / "m") == ZERO
    back_to_normal(rig, loan, runner, result, same_pids=pids, calls_=calls)
    until(lambda: len(bench_traffic) > len(at_lend), "the bench to read again")
    assert not rig.view().problems


@linux_only
def test_the_readings_of_a_real_run_reach_the_view(make_rig, tmp_path, borrow):
    rig = two_rig(make_rig, tmp_path)
    loan, runner = borrow(rig)
    runner.start(exp("sweep"), LONG)
    rig.wait_until(
        lambda v: (
            (rig.role("gate").output or 0.0) > 0.0 and rig.role("drain").output == 0.1
        ),
        what="the run's settings in the view",
    )
    rig.wait_until(  # 1 uA per volt on the meter: the run read it
        lambda v: (
            {r.name: r.value for r in rig.role("drain").readings}["current"]
            not in (None, 0.0)
        ),
        what="the run's readings in the view",
    )
    assert rig.view().lent
    assert runner.stop()
    result = runner.wait(WAIT)
    assert result.state is RunState.ABORTED and result.safe
    rig.wait_until(  # the last notice, after safe: everything at zero
        lambda v: rig.role("gate").output == 0.0 and rig.role("drain").output == 0.0,
        what="the outputs back at zero in the view",
    )
    back_to_normal(rig, loan, runner, result, same_pids=None)


# 2. every ending leaves the instruments connected


def end_done(rig, tmp_path, runner, token_):
    runner.start(exp("sweep"), {"stop": 1.0, "step": 0.5})
    return runner.wait(WAIT)


def end_stop(rig, tmp_path, runner, token_):
    runner.start(exp("sweep"), LONG)
    wait_for_voltage(tmp_path)
    assert runner.stop()
    return runner.wait(WAIT)


def end_error(rig, tmp_path, runner, token_):
    runner.start(exp("divides"))
    return runner.wait(WAIT)


def end_close(rig, tmp_path, runner, token_):
    runner.start(exp("sweep"), LONG)
    wait_for_voltage(tmp_path)
    runner.close()
    return runner.wait(WAIT)


def end_experiment_killed(rig, tmp_path, runner, token_):
    runner.start(exp("sweep"), LONG)
    wait_for_voltage(tmp_path)
    drivers = rig.live.pids()
    found = support.processes_with(token_) or []
    for pid in [p for p in found if p not in drivers and p != os.getpid()]:
        support.kill(pid)
    return runner.wait(WAIT)


def end_driver_killed(rig, tmp_path, runner, token_):
    runner.start(exp("sweep"), LONG)
    wait_for_voltage(tmp_path)
    support.kill(rig.live.pids()[0])
    return runner.wait(WAIT)


@pytest.mark.parametrize(
    "ending, state",
    [
        (end_done, RunState.DONE),
        (end_stop, RunState.ABORTED),
        (end_error, RunState.FAILED),
        (end_close, RunState.ABORTED),
        pytest.param(end_experiment_killed, RunState.FAILED, marks=linux_only),
        pytest.param(end_driver_killed, RunState.FAILED, marks=linux_only),
    ],
    ids=lambda x: getattr(x, "__name__", None) or getattr(x, "value", None),
)
def test_every_ending_of_a_borrowed_run_leaves_the_instruments_connected(
    make_rig, tmp_path, borrow, calls, token, ending, state
):
    rig = two_rig(make_rig, tmp_path)
    pids = rig.live.pids()
    calls.clear()
    loan, runner = borrow(rig)
    result = ending(rig, tmp_path, runner, token)
    assert result is not None and result.state is state
    assert result.safe and not result.not_safe
    killed = ending is end_driver_killed
    back_to_normal(
        rig,
        loan,
        runner,
        result,
        same_pids=None if killed else pids,
        calls_=None if killed else calls,
    )
    for name in ("m", "n"):
        assert filemeter.last(tmp_path / name)["a"] == 0.0


def test_a_stop_during_the_start_of_a_borrowed_run_leaves_the_instruments_alone(
    make_rig, tmp_path, borrow, calls, monkeypatch
):
    rig = two_rig(make_rig, tmp_path)
    pids = rig.live.pids()
    calls.clear()
    loan, runner = borrow(rig)
    real = Runner._connect_used

    def connect_used(self, used):
        assert self.stop()  # remembered: the start ends with StoppedBeforeStart
        return real(self, used)

    monkeypatch.setattr(Runner, "_connect_used", connect_used)
    with pytest.raises(errors.StoppedBeforeStart) as caught:
        runner.start(exp("sweep"))
    monkeypatch.undo()
    result = getattr(caught.value, "run_result", None)
    assert filemeter.voltages(tmp_path / "m") == []
    back_to_normal(rig, loan, runner, result, same_pids=pids, calls_=calls)


# 3. not safe


def test_a_driver_that_cannot_be_made_safe_is_listed_by_the_bench_until_zero(
    make_rig, tmp_path, borrow, monkeypatch
):
    rig = two_rig(make_rig, tmp_path)
    loan, runner = borrow(rig)
    real = Runner._ask_safe

    def ask_safe(self, run, name):
        if name == "n":
            raise RemoteError("Broken", "the output cannot be set to zero")
        return real(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", ask_safe)
    runner.start(exp("sweep"), LONG)
    rig.wait_until(  # the last values the run told: what the bench will show
        lambda v: rig.role("drain").output == 0.1, what="drain at 0.1 in the view"
    )
    assert runner.stop()
    result = runner.wait(WAIT)
    monkeypatch.undo()
    assert result.safe is False and result.not_safe
    assert any("n" in text for text in result.not_safe)
    loan.give_back(result)
    view = rig.view()
    assert not view.lent
    assert [(e.role, e.reason, e.value) for e in view.zero.not_safe] == [
        ("drain", "lost", 0.1)
    ]  # only the driver that failed: the other was made safe
    assert "not-safe" in [r.code for r in view.waiting] and not view.ready
    assert rig.role("drain").output == 0.1  # the last value known
    rig.live.zero()
    rig.wait_until(
        lambda v: v.zero.state == "idle" and not v.zero.not_safe,
        what="the zero to clear it",
    )
    assert filemeter.last(tmp_path / "n")["a"] == 0.0
    assert "not-safe" not in [r.code for r in rig.view().waiting]


def test_a_result_that_is_safe_or_missing_changes_nothing_in_the_bench(
    make_rig, tmp_path, lend
):
    rig = two_rig(make_rig, tmp_path)
    loan = lend(rig, BOTH)
    loan.give_back(None)  # the run never began
    assert rig.view().zero.not_safe == ()
    loan = lend(rig, BOTH)
    ok = RunResult("r", RunState.DONE, None, None, True, ())
    loan.give_back(ok)
    assert rig.view().zero.not_safe == () and not rig.view().lent


# 4. acceptance per role


def test_a_role_accepted_without_limits_runs_and_is_recorded_and_another_is_refused(
    make_rig, tmp_path, borrow
):
    roles = project(gate="m:a", drain=("n:a", SLOW))
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), roles=roles)
    rig.connected("m", "n")
    loan, runner = borrow(rig)
    assert loan.accepted == frozenset()
    params = {"stop": 1.0, "step": 0.5}
    # nobody accepted it: refused, naming the channel; nor does accepting another help
    for accepted in (False, [], ["drain"]):
        with pytest.raises(Refused, match="m:a"):
            runner.start(exp("sweep"), params, accept_no_limits=accepted)
    assert filemeter.voltages(tmp_path / "m") == []
    runner.start(
        exp("sweep"), params, accept_no_limits=["gate"], save=save_to(tmp_path, "one")
    )
    result = runner.wait(WAIT)
    assert result.state is RunState.DONE and result.safe
    record = json.loads((result.folder / "run.json").read_text(encoding="utf-8"))
    assert record["source"]["bench"]["no_limits"]["instruments"] == [
        "m:a"
    ]  # drain had limits
    runner.start(exp("sweep"), params, accept_no_limits=True)
    assert runner.wait(WAIT).state is RunState.DONE
    back_to_normal(rig, loan, runner, result, same_pids=None)


def test_a_role_accepted_with_incomplete_limits_runs_under_the_limits_it_has(
    make_rig, tmp_path, borrow
):
    roles = project(gate=("m:a", {"max_voltage": 1.0}), drain=("n:a", SLOW))
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), roles=roles)
    rig.connected("m", "n")
    rig.live.warn("gate")
    rig.now += 11.0
    rig.wait_until(lambda v: rig.role("gate").warning_remaining == 0.0)
    rig.live.accept("gate")
    loan, runner = borrow(rig)
    assert loan.accepted == frozenset({"gate"})
    assert loan.bench.instruments["m"].limits_for("a") == {"max_voltage": 1.0}
    runner.start(
        exp("sweep"),
        {"stop": 2.0, "step": 0.5},
        accept_no_limits=loan.accepted,
        save=save_to(tmp_path, "partial"),
    )
    result = runner.wait(WAIT)
    # what the bench's own run does with a 2 V ask under a 1 V cap: nothing above 1 V
    assert all(abs(volts) <= 1.0 for _, volts in filemeter.voltages(tmp_path / "m"))
    record = json.loads((result.folder / "run.json").read_text(encoding="utf-8"))
    assert record["source"]["bench"]["no_limits"]["instruments"] == [
        "m:a"
    ]  # still named as without
    back_to_normal(rig, loan, runner, result, same_pids=None)


def test_the_run_record_says_which_instruments_are_simulated(
    make_rig, tmp_path, borrow
):
    sim = support.bench.Instrument(
        "sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0
    )
    rig = make_rig(
        instruments=[sim, instrument(tmp_path, "m")],
        roles=project(gate=("sim:a", FULL), drain=("m:b", FULL)),
        simulated=True,
        waits=support.Waits("real"),
    ).open()
    lending.connected(rig, "sim", "m")
    loan, runner = borrow(rig)
    assert loan.simulated == frozenset({"sim"})
    runner.start(
        exp("sweep"), {"stop": 1.0, "step": 0.5}, save=save_to(tmp_path, "simulated")
    )
    result = runner.wait(WAIT)
    assert result.state is RunState.DONE
    record = json.loads((result.folder / "run.json").read_text(encoding="utf-8"))
    rows = {row["name"]: row for row in record["source"]["bench"]["instruments"]}
    assert rows["sim"]["simulated"] is True and rows["m"]["simulated"] is False
    back_to_normal(rig, loan, runner, result, same_pids=None, names=("sim", "m"))


# 5. a borrowing runner


def test_a_borrowing_runner_never_connects_and_names_an_instrument_not_connected(
    make_rig, tmp_path, calls
):
    rig = bench_rig(make_rig, tmp_path)
    rig.live.disconnect("m")
    rig.wait_until(lambda v: rig.instrument_view("m").state != "connected")
    calls.clear()
    data = {
        "instruments": {
            "m": {
                "plugin": "file-source-meter",
                "address": str(tmp_path / "m"),
                "limits": SLOW,
            }
        },
        "roles": {"gate": "m:a", "drain": "m:b", "inst": "m"},
    }
    runner = Runner(
        [support.REPO / "plugins", support.PLUGINS],
        bench.parse(data),
        instruments=rig.live.instruments,
        settings=RunSettings(env=support.ENV),
    )
    try:
        with pytest.raises(Refused, match="m"):
            runner.start(exp("sweep"))
        with pytest.raises(Refused):
            runner.connect("m")
        with pytest.raises(Refused):
            runner.disconnect("m")
        assert calls == []
        assert rig.instrument_view("m").state != "connected"
    finally:
        runner.close()
    assert calls == []  # closing it closed nothing of the bench's
    assert rig.live.instruments.status("m").name == "m"


def test_a_runner_without_instruments_still_records_simulated(tmp_path, token):
    runner_tests = load("test_runner_for_lend", HERE / "test_runner.py")
    runner = Runner(
        [support.PLUGINS],
        bench.parse(runner_tests.bench_data(tmp_path)),
        settings=RunSettings(env=support.ENV),
    )
    try:
        runner.start(
            exp("sweep"), {"stop": 1.0, "step": 0.5}, save=save_to(tmp_path, "plain")
        )
        result = runner.wait(WAIT)
        record = json.loads((result.folder / "run.json").read_text(encoding="utf-8"))
        assert [
            row["simulated"] for row in record["source"]["bench"]["instruments"]
        ] == [False]
    finally:
        runner.close()
