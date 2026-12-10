"""Lending the bench's instruments to a run: the bench's side.

A loan ends the bench's own runs and stops its readings, keeps every worker connected,
refuses what touches the lent instruments with `in-run`, shows the run's readings and
gives everything back. The runner's side is in `test_lend_run.py`.
"""

import importlib.util
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core.errors import BenchRefused
from nanoapp_core.instruments import Instruments

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project
FULL = support.FULL
WAIT = support.WAIT
BOTH = ["gate", "drain"]


# helpers


def until(predicate, what="the condition", timeout=WAIT):
    """Poll `predicate` until it holds (a deadline, never a fixed wait)."""
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.01)


def connected(rig, *names):
    """Wait for `names` to show connected and for their connect operations to end: a loan
    refuses "busy" an instrument whose operation is still under way, as it is just after."""
    rig.connected(*names)
    until(
        lambda: all(rig.live._walks.agents[n].ops == 0 for n in names),
        "the connect operations to end",
    )


def refusal(call, *args, **kwargs):
    """The code `call` is refused with."""
    with pytest.raises(BenchRefused) as caught:
        call(*args, **kwargs)
    return caught.value.code


def reads(tmp_path, name="m"):
    """How many voltage reads the meter `name` has seen (the bench's only: see the fake)."""
    return len(support.read_lines(tmp_path / name / "reads.jsonl"))


def log_reads(tmp_path, name="m"):
    (tmp_path / name).mkdir(parents=True, exist_ok=True)
    support.filemeter.set_flags(tmp_path / name, log_reads=True)


def bench_rig(make_rig, tmp_path, *, names=("m",), roles=None, used=None, **kwargs):
    """A live bench on file meters, connected, its readings really ticking."""
    kwargs.setdefault("waits", support.Waits("real"))
    if roles is None:
        roles = project(gate=("m:a", FULL), drain=("m:b", FULL))
    rig = make_rig(
        instruments=[instrument(tmp_path, name) for name in names],
        roles=roles,
        **kwargs,
    ).open()
    connected(rig, *(used or names))  # an instrument no role uses stays off
    rig.wait_until(
        lambda v: rig.role("gate").readings[0].value is not None, what="a first reading"
    )
    return rig


@pytest.fixture
def lend(make_rig):
    """`lend(rig, roles)`; every loan still out is given back before the rigs close."""
    loans = []

    def take(rig, roles, expect="r1", **kwargs):
        loan = rig.live.lend(roles, **kwargs)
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
def bench_traffic(monkeypatch):
    """Every (instrument, method) the bench's own runs (`bench-N`) send from now on."""
    made = []
    real = Instruments.request

    def request(self, name, method, /, **params):
        if str(params.get("run", "")).startswith("bench-"):
            made.append((name, method))
        return real(self, name, method, **params)

    monkeypatch.setattr(Instruments, "request", request)
    return made


def values(view, role):
    (found,) = [r for r in view.roles if r.name == role]
    return {r.name: r.value for r in found.readings}


# 1. listening to the instruments


def test_a_listener_is_told_after_the_owner_and_stops_when_removed(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    ins = rig.live.instruments
    told = []
    stop_a = ins.listen(on_notice=lambda n, m, p: told.append(("a", n, m)))

    def raises(n, m, p):
        raise RuntimeError("a bad listener")

    stop_b = ins.listen(on_notice=raises)
    stop_c = ins.listen(on_notice=lambda n, m, p: told.append(("c", n, m)))
    ins._noticed("m", "x", {})
    assert told == [
        ("a", "m", "x"),
        ("c", "m", "x"),
    ]  # one raising does not stop others
    stop_a()
    stop_a()  # twice is fine
    ins._noticed("m", "y", {})
    assert told[2:] == [("c", "m", "y")]
    stop_b()
    stop_c()
    ins._noticed("m", "z", {})
    assert len(told) == 3


def test_a_listener_removed_while_being_told_is_safe(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    ins = rig.live.instruments
    told = []
    stops = []

    def first(n, m, p):
        told.append("first")
        stops[0]()  # removes itself
        stops[1]()  # and the next, before it was told

    stops.append(ins.listen(on_notice=first))
    stops.append(ins.listen(on_notice=lambda n, m, p: told.append("second")))
    ins._noticed("m", "x", {})
    ins._noticed("m", "x", {})
    assert told == ["first"]


def test_a_listener_hears_the_state_changes(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    seen = []
    stop = rig.live.instruments.listen(on_change=lambda status: seen.append(status))
    rig.live.disconnect("m")
    until(lambda: any(s.name == "m" and s.state.value != "connected" for s in seen))
    stop()


# 2. what a loan is


def test_a_loan_stops_the_bench_and_a_give_back_starts_it_again(
    make_rig, tmp_path, lend, calls
):
    log_reads(tmp_path)
    rig = bench_rig(make_rig, tmp_path)
    until(lambda: reads(tmp_path) >= 2, "the bench's reads")
    pids = rig.live.pids()
    calls.clear()
    loan = lend(rig, BOTH)
    view = rig.view()
    assert view.lent and not view.paused
    assert "in-run" in [r.code for r in view.waiting]
    assert "paused" not in [r.code for r in view.waiting]
    during = reads(tmp_path)
    # a negative, counted: the agent goes round its loop (a tick, READ) several more
    # times and reads nothing
    rig.waits.wait_for_rounds(rig.waits.rounds + 3)
    assert reads(tmp_path) == during
    assert rig.live.pids() == pids and rig.live.instruments is loan.instruments
    assert [i.state for i in rig.view().instruments] == ["connected"]
    loan.give_back(None)
    loan.give_back(None)  # idempotent
    view = rig.view()
    assert not view.lent and not view.paused
    assert "in-run" not in [r.code for r in view.waiting]
    until(lambda: reads(tmp_path) > during, "the bench to read again")
    assert rig.live.pids() == pids
    assert calls == []  # nothing was connected or disconnected, from lend to now


def test_a_loan_is_composed_for_the_roles_asked(make_rig, tmp_path, lend):
    roles = project(gate=("m:a", FULL), drain=("n:b", dict(FULL, max_voltage=5.0)))
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), roles=roles)
    rig.connected("n")
    loan = lend(rig, ["drain"])
    assert dict(loan.bench.roles) == {"drain": ("n", "b")}
    assert list(loan.bench.instruments) == ["n"]
    assert loan.bench.instruments["n"].limits_for("b") == dict(FULL, max_voltage=5.0)
    assert loan.accepted == frozenset() and loan.simulated == frozenset()
    loan.give_back(None)
    loan = lend(rig, BOTH)  # a second loan, once the first is back
    assert dict(loan.bench.roles) == {"gate": ("m", "a"), "drain": ("n", "b")}
    assert loan.bench.instruments["m"].limits_for("a") == FULL


def test_a_role_with_incomplete_limits_has_none_and_one_accepted_without_is_named(
    make_rig, tmp_path, lend
):
    roles = project(
        gate=("m:a", {"max_voltage": 10.0}),  # incomplete
        drain="m:b",  # none, to be accepted
    )
    rig = bench_rig(make_rig, tmp_path, roles=roles)
    rig.live.warn("drain")
    rig.now += 11.0
    rig.wait_until(lambda v: rig.role("drain").warning_remaining == 0.0)
    rig.live.accept("drain")
    loan = lend(rig, BOTH)
    assert loan.accepted == frozenset({"drain"})
    for channel in ("a", "b"):
        assert loan.bench.instruments["m"].limits_for(channel) == {}
    assert loan.bench.without_limits_at([loan.bench.roles[name] for name in BOTH]) == [
        "m:a",
        "m:b",
    ]


def test_the_simulated_instruments_of_a_loan_are_named(make_rig, tmp_path, lend):
    sim = support.bench.Instrument(
        "sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0
    )
    roles = project(gate=("sim:a", FULL), drain=("m:b", FULL))
    rig = make_rig(
        instruments=[sim, instrument(tmp_path, "m")],
        roles=roles,
        simulated=True,
        waits=support.Waits("real"),
    ).open()
    connected(rig, "sim", "m")
    loan = lend(rig, BOTH)
    assert loan.simulated == frozenset({"sim"})


# 3. refusals of lend


def test_lend_is_refused_closed_and_not_bound(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path, roles=project(gate=("m:a", FULL)))
    assert refusal(rig.live.lend, ["drain"]) == "not-bound"  # known, not bound
    assert refusal(rig.live.lend, ["nobody"]) == "not-bound"
    assert refusal(rig.live.lend, ["gate", "drain"]) == "not-bound"
    assert refusal(rig.live.lend, []) == "not-bound"
    view = rig.view()
    assert not view.lent and not view.paused  # a refusal changes nothing
    rig.close(timeout=30.0)
    assert refusal(rig.live.lend, ["gate"]) == "closed"


def test_lend_is_refused_while_a_loan_is_out(make_rig, tmp_path, lend):
    rig = bench_rig(make_rig, tmp_path)
    lend(rig, ["gate"])
    assert refusal(rig.live.lend, ["drain"]) == "lent"
    assert refusal(rig.live.pause_live) == "in-run"
    assert refusal(rig.live.resume_live) == "in-run"


def test_lend_is_refused_while_an_instrument_is_not_connected(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    rig.live.disconnect("m")
    rig.wait_until(lambda v: rig.instrument_view("m").state != "connected")
    assert refusal(rig.live.lend, BOTH) == "not-connected"
    assert not rig.view().lent and not rig.view().paused


def test_lend_is_refused_when_a_walk_or_a_zero_goes_on_or_an_output_is_up(
    make_rig, tmp_path
):
    rig = bench_rig(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.set("gate", "2")
    rig.waits.wait_for_steps(2)
    assert refusal(rig.live.lend, BOTH) == "busy"
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("gate").walk is None)
    assert refusal(rig.live.lend, BOTH) == "output-not-zero"
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    assert refusal(rig.live.lend, BOTH) == "busy"
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero end")
    assert not rig.view().lent and not rig.view().paused
    rig.live.lend(BOTH).give_back(None)  # at zero, a loan is allowed


def test_lend_is_refused_while_the_bench_is_paused(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    assert rig.live.pause_live().wait(WAIT)
    assert refusal(rig.live.lend, BOTH) == "busy"
    rig.live.resume_live()


def test_a_lend_that_times_out_leaves_the_bench_as_it_was(make_rig, tmp_path, requests):
    held = threading.Event()
    release = threading.Event()

    def seam(kind, name):
        if kind == "begun":  # the run is begun on the driver, its agent is held
            held.set()
            assert release.wait(WAIT)

    rig = make_rig(
        instruments=[instrument(tmp_path, "m")],
        roles=project(gate=("m:a", FULL), drain=("m:b", FULL)),
        waits=support.Waits("real"),
    )
    rig.live._walks.seam = seam
    rig.open()
    try:
        assert held.wait(WAIT)
        connected(rig, "m")
        assert refusal(rig.live.lend, BOTH, timeout=0.3) == "timeout"
        view = rig.view()
        assert not view.lent and not view.paused
    finally:
        release.set()
    rig.wait_until(
        lambda v: rig.role("gate").readings[0].value is not None,
        what="the bench to read again",
    )
    assert ("m", "run.end") not in requests


# 4. the gap


def test_no_bench_run_begins_after_the_loan_is_declared(
    make_rig, tmp_path, lend, requests
):
    """An agent already past its look at the pause, held just before beginning a run,
    must not begin it once the loan is declared (it began one before the gap was closed)."""
    seen = []
    held = threading.Event()
    release = threading.Event()

    def seam(kind, name):
        seen.append(kind)
        if kind == "before":
            held.set()
            assert release.wait(WAIT)

    rig = make_rig(
        instruments=[instrument(tmp_path, "m")],
        roles=project(gate=("m:a", FULL), drain=("m:b", FULL)),
        waits=support.Waits("real"),
    )
    rig.live._walks.seam = seam
    rig.open()
    try:
        assert held.wait(WAIT)
        connected(rig, "m")
        loan = lend(rig, BOTH)  # no run is open: the loan is granted at once
        assert rig.view().lent
    finally:
        release.set()
    until(lambda: "held-off" in seen, "the agent to see the loan")
    # a round trip through the agent thread: nothing began, before or after
    assert [r for r in requests if r[1] == "run.begin"] == []
    assert "begun" not in seen
    assert rig.view().lent
    loan.give_back(None)
    rig.wait_until(
        lambda v: rig.role("gate").readings[0].value is not None,
        what="the bench to begin its run after the loan",
    )
    assert [r for r in requests if r[1] == "run.begin"] == [("m", "run.begin")]


def test_a_run_being_begun_when_the_loan_is_declared_is_ended_before_it_is_granted(
    make_rig, tmp_path, requests
):
    reached = threading.Event()
    release = threading.Event()

    def seam(kind, name):
        if kind == "begun":
            reached.set()
            assert release.wait(WAIT)

    rig = make_rig(
        instruments=[instrument(tmp_path, "m")],
        roles=project(gate=("m:a", FULL), drain=("m:b", FULL)),
        waits=support.Waits("real"),
    )
    rig.live._walks.seam = seam
    rig.open()
    granted = []
    errors = []

    def lend_it():
        try:
            granted.append(rig.live.lend(BOTH, timeout=WAIT))
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=lend_it)
    try:
        assert reached.wait(WAIT)
        connected(rig, "m")
        thread.start()
        rig.wait_until(lambda v: v.lent, what="the loan to be declared")
        assert thread.is_alive() and not granted  # a run is being begun: it waits
    finally:
        release.set()
    thread.join(WAIT)
    assert not errors and len(granted) == 1
    assert ("m", "run.end") in requests  # the run the agent was beginning was ended
    granted[0].give_back(None)


# 5. while lent


def test_what_touches_a_lent_instrument_is_refused_in_run_and_the_rest_works(
    make_rig, tmp_path, lend
):
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), used=("m",))
    live = rig.live
    loan = lend(rig, BOTH)
    actions = [
        ("set", lambda: live.set("gate", "1")),
        ("zero", live.zero),
        ("stop", lambda: live.stop("gate")),
        ("bind", lambda: live.bind("gate", "m:b")),
        ("bind away", lambda: live.bind("gate", None)),
        ("bind raw", lambda: live.bind("inst", "m")),
        ("set_limit", lambda: live.set_limit("gate", "max_voltage", "5")),
        ("warn", lambda: live.warn("gate")),
        ("accept", lambda: live.accept("gate")),
        ("connect", live.connect),
        ("connect m", lambda: live.connect("m")),
        ("disconnect", live.disconnect),
        ("disconnect m", lambda: live.disconnect("m")),
        ("remove", lambda: live.remove_instrument("m")),
        ("rename", lambda: live.rename_instrument("m", "m2")),
        ("set_address", lambda: live.set_address("m", str(tmp_path / "other"))),
        ("search", live.search),
        ("close", live.close),
    ]
    for label, action in actions:
        assert refusal(action) == "in-run", label
    view = rig.view()
    assert view.lent and [i.name for i in view.instruments] == ["m", "n"]
    assert rig.role("gate").channel == "m:a" and rig.role("drain").channel == "m:b"
    assert rig.instrument_view("m").state == "connected"
    # what does not touch them keeps working
    live.rename_instrument("n", "n2")
    live.set_address("n2", str(tmp_path / "n-elsewhere"))
    live.add_instrument("x", "file-source-meter", str(tmp_path / "x"))
    live.cancel_search()
    live.remove_instrument("x")
    live.remove_instrument("n2")
    assert loan.instruments is live.instruments
    loan.give_back(None)
    live.set_limit("gate", "max_voltage", "5")  # and now this one too


def test_a_role_not_lent_but_on_a_lent_instrument_is_refused_in_run(
    make_rig, tmp_path, lend
):
    rig = bench_rig(make_rig, tmp_path)  # gate m:a and drain m:b, one instrument m
    live = rig.live
    lend(rig, ["gate"])  # only the gate is lent: the drain shares its instrument
    for label, action in [
        ("set", lambda: live.set("drain", "1")),
        ("stop", lambda: live.stop("drain")),
        ("bind", lambda: live.bind("drain", "m:a")),
        ("set_limit", lambda: live.set_limit("drain", "max_voltage", "5")),
        ("warn", lambda: live.warn("drain")),
    ]:
        assert refusal(action) == "in-run", label


def test_an_instrument_lost_during_a_loan_is_still_reported(make_rig, tmp_path, lend):
    rig = bench_rig(make_rig, tmp_path)
    lend(rig, BOTH)
    (pid,) = rig.live.pids()
    support.kill(pid)
    rig.wait_until(
        lambda v: rig.instrument_view("m").state != "connected",
        what="the loss to be reported",
    )
    assert rig.view().lent


# 6. the run's readings


def notice(cls, channel, **fields):
    return {"run": "r1", "readings": [{"kind": cls, "channel": channel, **fields}]}


def test_the_readings_of_a_run_reach_the_view_and_a_bad_notice_is_ignored(
    make_rig, tmp_path, lend
):
    rig = bench_rig(make_rig, tmp_path)
    loan = lend(rig, BOTH)
    tell = lambda params, method="run.readings", name="m": (  # noqa: E731
        rig.live.instruments._noticed(name, method, params)
    )
    before = time.time()
    tell(
        notice(
            "SourceMeter",
            "a",
            set={"voltage": 1.5},
            read={"voltage": 1.5, "current": 3e-6},
            age=0.25,
        )
    )
    view = rig.view()
    assert values(view, "gate") == {"voltage": 1.5, "current": 3e-6}
    assert rig.role("gate").output == 1.5
    (at,) = [r.at for r in rig.role("gate").readings if r.name == "voltage"]
    assert before - 1 <= at <= time.time()
    assert values(view, "drain") == {"voltage": None, "current": None}
    # a later notice replaces the values
    tell(notice("SourceMeter", "a", set={"voltage": 2.0}, read={"voltage": 2.0}))
    assert values(rig.view(), "gate")["voltage"] == 2.0
    assert rig.role("gate").output == 2.0
    # none of these changes anything, or raises
    bad = [
        None,
        [],
        "readings",
        {},
        {"readings": "x"},
        {"readings": [1, "x", None, [], {"kind": 5}, {"kind": "gate"}]},
        notice(
            "SourceMeter", "zzz", read={"voltage": 9.0}, set={"voltage": 9.0}
        ),  # channel
        notice("Thermometer", "a", read={"voltage": 9.0}),  # a class not on it
        notice("gate", "a", read={"voltage": 9.0}),  # a role name is not a class
        notice("SourceMeter", "a", read={"voltage": float("nan"), "current": "x"}),
        notice(
            "SourceMeter",
            "a",
            read={"voltage": True, "bogus": 9.0},
            set={"voltage": "y"},
        ),
        notice("SourceMeter", "a", read="voltage", set=[1]),
        notice("SourceMeter", None, read={"voltage": 9.0}),  # whole instrument
    ]
    for params in bad:
        tell(params)
    tell(notice("SourceMeter", "a", read={"voltage": 9.0}), method="run.points")
    tell(
        notice("SourceMeter", "a", read={"voltage": 9.0}), name="n"
    )  # not a lent instrument
    assert values(rig.view(), "gate")["voltage"] == 2.0
    assert rig.role("gate").output == 2.0
    assert values(rig.view(), "drain") == {"voltage": None, "current": None}
    loan.give_back(None)
    tell(notice("SourceMeter", "a", read={"voltage": 7.0}, set={"voltage": 7.0}))
    assert values(rig.view(), "gate")["voltage"] != 7.0  # nobody is listening now
    assert rig.role("gate").output != 7.0
