"""Lending, how a loan ends: it never leaves anything undone, the bench believes only
the outputs it ends, and each ending is recorded once. Real workers on file
meters; events, not sleeps. Races are held on a seam (`Loans._record_end`),
never won by luck."""

from __future__ import annotations

import threading
import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import Instruments
from nanoapp_core.live.loans import Loans
from nanoapp_core.runstate import RunResult, RunState
from core_support import live as support
from core_support.lend import BOTH, bench_rig, connected, refusal, until
from core_support.lend_run import back_to_normal, end_driver_killed, two_rig
from core_support.live import WAIT
from core_support.runner import SLOW, exp, linux_only
from core_support.loans import NOT_SAFE, notice, tell
from nanoapp_sdk.problem import Problem


pytestmark = pytest.mark.usefixtures("short_waits")


OK = RunResult("r", RunState.DONE, None, None, True, ())


class Boom(BaseException):
    """What a Ctrl+C is to the code: not an `Exception`."""


def not_safe(rig):
    return [(e.role, e.reason, e.value) for e in rig.view().zero.not_safe]


def settled(rig):
    """The bench is as it was: not lent, not paused, reading again."""
    view = rig.view()
    assert not view.lent and not view.paused
    rig.wait_until(
        lambda v: rig.role("gate").readings[0].value is not None,
        what="the bench read again",
    )


def blocking(monkeypatch, rig, attribute):
    """Make `Connections.<attribute>` (an op the bench spawns) wait until `release`, then
    do its work. Returns (entered, release)."""
    entered, release = threading.Event(), threading.Event()
    real = getattr(rig.live.connections, attribute)

    def op(*args):
        entered.set()
        assert release.wait(WAIT)
        return real(*args)

    monkeypatch.setattr(rig.live.connections, attribute, op)
    return entered, release


# 1. nothing wanted or under way on a lent instrument


def test_lend_is_refused_busy_while_a_disconnect_is_queued(
    make_rig, tmp_path, monkeypatch
):
    rig = bench_rig(make_rig, tmp_path)
    entered, release = blocking(monkeypatch, rig, "_disconnect_op")
    rig.live.connections.disconnect("m")
    assert entered.wait(WAIT)
    assert rig.instrument_view("m").state == "connected"  # the op has not run yet
    with pytest.raises(Refused) as caught:
        rig.live.loans.lend(BOTH)
    assert caught.value.problem == Problem("busy", {"name": "m"})
    assert not rig.view().lent and not rig.view().paused
    release.set()
    rig.wait_until(lambda v: rig.instrument_view("m").state != "connected")
    assert refusal(rig.live.loans.lend, BOTH) == "not-connected"


def test_lend_is_refused_busy_while_a_replace_or_a_connect_is_queued(
    make_rig, tmp_path, monkeypatch
):
    rig = bench_rig(make_rig, tmp_path)
    entered, release = blocking(monkeypatch, rig, "_replace_op")
    rig.live.connections.rename_instrument("m", "m2")
    assert entered.wait(WAIT)
    with pytest.raises(Refused) as caught:
        rig.live.loans.lend(BOTH)
    assert caught.value.problem == Problem("busy", {"name": "m2"})
    release.set()
    until(lambda: rig.live.walks.agents["m2"].ops == 0, "the replace to end")
    rig.connected("m2")
    entered, release = blocking(monkeypatch, rig, "_connect_op")
    agent = rig.live.walks.agents["m2"]
    rig.live.connections.want_connected(
        agent
    )  # a connect wanted of a connected instrument
    assert entered.wait(WAIT) and agent.ops == 1
    assert refusal(rig.live.loans.lend, BOTH) == "busy"
    release.set()
    until(lambda: agent.ops == 0, "the connect to end")
    rig.live.loans.lend(BOTH).give_back(None)  # nothing wanted now: granted


def test_a_connected_instrument_that_is_wanted_off_is_busy(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    rig.live.walks.agents["m"].want = False
    assert refusal(rig.live.loans.lend, BOTH) == "busy"
    rig.live.walks.agents["m"].want = True
    rig.live.loans.lend(BOTH).give_back(None)


def test_the_check_and_the_loan_are_one_step_under_the_lock(
    make_rig, tmp_path, monkeypatch, calls
):
    """A disconnect asked while `lend` is between its check and its declare waits for the
    lock and then finds the loan: refused in-run, never queued."""
    rig = bench_rig(make_rig, tmp_path)
    calls.clear()
    seen, racers = [], []
    real = Loans._lend_instruments

    def racer():
        try:
            rig.live.connections.disconnect("m")
        except Refused as error:
            seen.append(error.problem.code)

    def lend(self, loan):
        racers.append(threading.Thread(target=racer))
        racers[0].start()
        return real(self, loan)

    monkeypatch.setattr(Loans, "_lend_instruments", lend)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    racers[0].join(WAIT)
    assert seen == ["in-run"] and rig.live.walks.agents["m"].ops == 0
    assert rig.instrument_view("m").state == "connected" and calls == []
    loan.give_back(None)


def test_nothing_is_queued_for_a_lent_instrument(make_rig, tmp_path, lend, calls):
    rig = bench_rig(make_rig, tmp_path)
    lend(rig, BOTH)
    agent = rig.live.walks.agents["m"]
    calls.clear()
    rig.live.connections.want_connected(agent)  # what `bind` or a replace op would call
    assert agent.ops == 0 and calls == []
    assert rig.instrument_view("m").state == "connected"


# 2. a loan is never left declared and abandoned


@pytest.mark.parametrize(
    "where, error",
    [
        ("_loan_bench", RuntimeError("compose failed")),
        ("_loan_bench", Boom()),
        ("_declare_pause", Boom()),
        ("_simulated_among", KeyError("m")),
    ],
    ids=lambda x: x if isinstance(x, str) else type(x).__name__,
)
def test_whatever_fails_after_the_declare_undoes_the_loan(
    make_rig, tmp_path, monkeypatch, loan_lends, where, error
):
    rig = bench_rig(make_rig, tmp_path)

    def fail(self, *args):
        raise error

    monkeypatch.setattr(Loans, where, fail)
    with pytest.raises(type(error)):
        rig.live.loans.lend(BOTH)
    monkeypatch.undo()
    settled(rig)
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]
    assert rig.live.loans.lend(BOTH).give_back(None) is None  # and it can be done again


def test_a_listener_that_fails_leaves_no_loan(
    make_rig, tmp_path, monkeypatch, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)

    def listen(**callbacks):
        raise KeyError("closed")

    monkeypatch.setattr(rig.live.instruments, "listen", listen)
    with pytest.raises(KeyError):
        rig.live.loans.lend(BOTH)
    monkeypatch.undo()
    settled(rig)
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]
    assert rig.close() == ()  # and the bench can quit


def test_an_interrupt_in_the_wait_undoes_the_loan(
    make_rig, tmp_path, monkeypatch, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)
    real = threading.Event.wait

    def wait(self, timeout=None):
        if timeout == 7.5:  # the lend's own
            raise Boom()
        return real(self, timeout)

    monkeypatch.setattr(threading.Event, "wait", wait)
    with pytest.raises(Boom):
        rig.live.loans.lend(BOTH, timeout=7.5)
    monkeypatch.undo()
    settled(rig)
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]


def test_a_lend_that_times_out_releases_its_instruments(
    make_rig, tmp_path, monkeypatch, loan_lends
):
    held, release = threading.Event(), threading.Event()

    def seam(kind, name):
        if kind == "begun":
            held.set()
            assert release.wait(WAIT)

    rig = make_rig(
        instruments=[support.instrument(tmp_path, "m")],
        roles=support.project(gate=("m:a", support.FULL), drain=("m:b", support.FULL)),
        waits=support.Waits("real"),
    )
    rig.live.walks.seam = seam
    rig.open()
    try:
        assert held.wait(WAIT)
        connected(rig, "m")
        assert refusal(rig.live.loans.lend, BOTH, timeout=0.2) == "timeout"
    finally:
        release.set()
    settled(rig)
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]


# 2. the way out for a borrower that never returns


def test_reclaim_takes_the_loan_back_and_the_bench_can_close(
    make_rig, tmp_path, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)
    assert rig.live.loans.reclaim() is False  # nothing lent
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 1.5}))
    assert refusal(rig.live.close) == "in-run"  # still refused while lent
    assert rig.live.loans.reclaim("the run controller gave up") is True
    assert rig.live.loans.reclaim() is False
    settled(rig)
    entries = {e.role: e for e in rig.view().zero.not_safe}
    assert set(entries) == {"gate", "drain"}
    assert entries["gate"].value == 1.5 and entries["drain"].value is None
    assert entries["gate"].reason.startswith("was in a run that did not end")
    assert "the run controller gave up" in entries["gate"].reason
    loan.give_back(OK)  # the borrower turns up late: nothing
    tell(rig, notice(set={"voltage": 7.0}))  # and so does its notice
    assert rig.role("gate").output == 1.5
    assert not_safe(rig)[0][0] == "gate"
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]
    assert isinstance(rig.live.close(timeout=30.0), tuple)
    assert rig.live.pids() == []


def test_reclaim_while_the_lend_still_waits_ends_that_lend(
    make_rig, tmp_path, monkeypatch
):
    reached, release = threading.Event(), threading.Event()

    def seam(kind, name):
        if kind == "begun":
            reached.set()
            assert release.wait(WAIT)

    rig = make_rig(
        instruments=[support.instrument(tmp_path, "m")],
        roles=support.project(gate=("m:a", support.FULL), drain=("m:b", support.FULL)),
        waits=support.Waits("real"),
    )
    rig.live.walks.seam = seam
    rig.open()
    caught = []

    def lend_it():
        try:
            rig.live.loans.lend(BOTH, timeout=WAIT)
        except BaseException as error:
            caught.append(error)

    thread = threading.Thread(target=lend_it)
    try:
        assert reached.wait(WAIT)
        connected(rig, "m")
        thread.start()
        rig.wait_until(lambda v: v.lent, what="the loan declared")
        assert rig.live.loans.reclaim() is True
    finally:
        release.set()
        thread.join(WAIT)
    assert len(caught) == 1 and isinstance(caught[0], Refused)
    assert caught[0].problem == Problem(
        "busy", {"name": "reclaimed"}
    )  # at once, not after its timeout
    assert not rig.view().lent and rig.live.instruments._listeners == []


# 3. give_back always ends the loan


def test_a_failure_recording_not_safe_still_ends_the_loan_and_marks_every_role(
    make_rig, tmp_path, monkeypatch, loan_lends, capsys
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 2.0}))

    def broken(self, *args):
        raise RuntimeError("bookkeeping broke")

    monkeypatch.setattr(Loans, "_note_not_safe", broken)
    loan.give_back(NOT_SAFE)  # never raises
    monkeypatch.undo()
    settled(rig)
    assert [(role, value) for role, _, value in not_safe(rig)] == [
        ("gate", 2.0),
        ("drain", None),
    ]
    assert "bookkeeping broke" in capsys.readouterr().err  # logged, not silent
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]


def test_a_failure_while_resuming_still_releases_the_instruments(
    make_rig, tmp_path, monkeypatch, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")

    def broken(self):
        raise RuntimeError("resume broke")

    monkeypatch.setattr(Loans, "_resume", broken)
    loan.give_back(None)  # never raises
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]
    assert not rig.view().lent


# 4. a result that is not there, and instruments not known to be safe


def test_give_back_none_with_nothing_named_means_nothing_began(
    make_rig, tmp_path, lend
):
    rig = bench_rig(make_rig, tmp_path)
    loan = lend(rig, BOTH)
    loan.give_back(None, not_safe_unknown=())
    assert not_safe(rig) == []


def test_instruments_named_unknown_are_recorded_not_safe_for_their_lent_roles(
    make_rig, tmp_path
):
    rig = two_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 2.0}), name="m")
    loan.give_back(None, not_safe_unknown=["n", "nobody"])
    assert [role for role, _, _ in not_safe(rig)] == ["drain"]
    assert not rig.view().ready
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle" and not v.zero.not_safe)

    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 2.0}), name="m")
    loan.give_back(None, not_safe_unknown="m")  # a plain name, not its letters
    assert [(role, value) for role, _, value in not_safe(rig)] == [("gate", 2.0)]
    assert rig.role("gate").output == 2.0  # the last value known
    assert refusal(rig.live.loans.lend, BOTH) == "output-not-zero"


def test_the_unknown_ones_are_not_cleared_by_a_safe_result(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    loan.give_back(OK, not_safe_unknown=["m"])
    assert {role for role, _, _ in not_safe(rig)} == {"gate", "drain"}


# 5. after a result that says safe, the bench believes the lent roles are at the safe state


def test_a_safe_result_with_no_final_notice_leaves_every_lent_role_at_zero(
    make_rig, tmp_path
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 5.0}))
    assert rig.role("gate").output == 5.0
    loan.give_back(OK)  # the last notice (zero) never came
    assert rig.role("gate").output == 0.0 and rig.role("drain").output == 0.0
    assert rig.view().zero.not_safe == ()
    rig.live.loans.lend(BOTH).give_back(None)  # not blocked by the stale 5 V
    rig.live.connections.disconnect("m")


def test_a_safe_result_keeps_the_value_of_the_last_notice_after_safe(
    make_rig, tmp_path
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    ins = rig.live.instruments
    tell(rig, notice(set={"voltage": 5.0}))
    ins._asked("m", "safe")  # the run asks safe of the driver
    tell(rig, notice(set={"voltage": 0.25}))  # what it was left at
    tell(rig, notice(set={"voltage": 0.0}, channel="b"))
    loan.give_back(OK)
    assert rig.role("gate").output == 0.25 and rig.role("drain").output == 0.0
    assert refusal(rig.live.loans.lend, BOTH) == "output-not-zero"


def test_a_notice_after_give_back_decides_nothing(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 5.0}))
    rig.live.instruments._asked("m", "safe")
    loan.give_back(OK)
    tell(rig, notice(set={"voltage": 5.0}))  # late
    rig.live.instruments._asked("m", "safe")
    assert rig.role("gate").output == 0.0 and rig.view().zero.not_safe == ()
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 3.0}))
    loan.give_back(NOT_SAFE)
    tell(rig, notice(set={"voltage": 0.0}))  # late, and it would look safe
    assert [(r, v) for r, _, v in not_safe(rig)] == [("gate", 3.0), ("drain", 0.0)]


def test_the_request_hook_tells_before_a_request_goes(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    ins = rig.live.instruments
    told = []
    # the bench's own readings ask too, and when they do is not this test's business
    stop = ins.listen(
        on_request=lambda name, method: (
            told.append((name, method)) if method == "identify" else None
        )
    )
    ins.request("m", "identify")
    stop()
    ins.request("m", "identify")
    assert told == [("m", "identify")]
    stop = ins.listen(on_request=lambda name, method: 1 / 0)  # a bad listener
    ins.request("m", "identify")
    stop()


# 6. readings notices: only a loan's, only from runs that are not the bench's own


def test_a_notice_of_a_bench_run_or_without_a_run_is_ignored(make_rig, tmp_path, lend):
    rig = bench_rig(make_rig, tmp_path)
    lend(rig, BOTH)
    tell(rig, notice(run="r1", set={"voltage": 1.0}))
    for run in ("bench-7", "bench-", None, 5, ""):
        tell(rig, notice(run=run, set={"voltage": 9.0}, read={"voltage": 9.0}))
    params = notice(set={"voltage": 9.0})
    del params["run"]
    tell(rig, params)
    assert rig.role("gate").output == 1.0
    assert {r.name: r.value for r in rig.role("gate").readings}["voltage"] != 9.0


def test_a_notice_with_no_loan_out_is_ignored_and_reclaim_stops_them(
    make_rig, tmp_path
):
    rig = bench_rig(make_rig, tmp_path)
    tell(rig, notice(set={"voltage": 4.0}))
    assert rig.role("gate").output is None
    rig.live.loans.lend(BOTH)
    rig.live.loans.reclaim()
    tell(rig, notice(set={"voltage": 4.0}))
    assert rig.role("gate").output is None


# 7. lent marks


def test_the_bench_marks_the_lent_instruments_as_lent_from_the_declare_to_the_end(
    make_rig, tmp_path, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)
    ins = rig.live.instruments
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    assert loan_lends == [("lend", ["m"])]
    with ins._lock:
        assert ins._slots["m"].lent == 1 and not ins._checkable(ins._slots["m"])
    loan.give_back(None)
    loan.give_back(None)
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]


def test_the_lent_marks_overlap_with_the_runners_own(
    make_rig, tmp_path, borrow, loan_lends
):
    rig = two_rig(make_rig, tmp_path)
    ins = rig.live.instruments
    loan, runner = borrow(rig)
    with ins._lock:
        assert ins._slots["m"].lent == 1 and ins._slots["n"].lent == 1
    runner.start(exp("sweep"), {"stop": 1.0, "step": 0.5})
    result = runner.wait(WAIT)
    assert result.state == RunState.DONE
    runner.close()
    with ins._lock:  # the runner's marks are gone, the bench's remain
        assert ins._slots["m"].lent == 1 and ins._slots["n"].lent == 1
    loan.give_back(result)
    until(lambda: not rig.view().lent, "the loan to end")
    assert loan_lends[-1] == ("release", ["m", "n"])


# 8. search, and the runner's safe path


def test_search_is_refused_while_lent_and_cancel_is_not(make_rig, tmp_path, lend):
    rig = bench_rig(make_rig, tmp_path)
    loan = lend(rig, BOTH)
    assert refusal(rig.live.connections.search) == "in-run"
    rig.live.connections.cancel_search()
    loan.give_back(None)
    rig.live.connections.search()
    rig.live.connections.cancel_search()


@linux_only
def test_a_driver_killed_in_a_borrowed_run_is_reconnected_by_the_runner_alone(
    make_rig, tmp_path, borrow, monkeypatch
):
    rig = two_rig(make_rig, tmp_path)
    loan, runner = borrow(rig)
    reconnected = []
    real = Instruments.reconnect

    def reconnect(self, name):
        reconnected.append((name, rig.view().lent, rig.view().paused))
        return real(self, name)

    monkeypatch.setattr(Instruments, "reconnect", reconnect)
    result = end_driver_killed(rig, tmp_path, runner, None)
    monkeypatch.undo()
    assert result.state == RunState.FAILED and result.safe
    assert reconnected and all(item == ("m", True, False) for item in reconnected)
    # the loan is still out: the bench's agents did not take the instrument back
    assert rig.view().lent
    back_to_normal(rig, loan, runner, result, same_pids=None)


# 9. a run's acceptance is per role, by the roles' names


def test_acceptance_names_roles_not_channels_and_a_string_is_not_a_collection(
    make_rig, tmp_path, borrow
):
    rig = bench_rig(
        make_rig,
        tmp_path,
        names=("m", "n"),
        roles=support.project(gate="m:a", drain=("n:a", SLOW)),
    )
    rig.connected("m", "n")
    loan, runner = borrow(rig)
    for accepted in (["m:a"], ["m"], "gate", "m:a"):
        with pytest.raises(Refused, match="m:a"):
            runner.start(
                exp("sweep"),
                {"stop": 1.0, "step": 0.5},
                accept_no_limits=accepted,
            )
    assert support.filemeter.voltages(tmp_path / "m") == []
    runner.close()
    assert (
        len(rig.live.instruments._listeners) == 1
    )  # the loan's own; the runner's is gone
    loan.give_back(None)
    assert rig.live.instruments._listeners == []


# 3. a not-safe record stays until a zero reaches it


def test_a_not_safe_role_blocks_detach_pause_and_bind_until_zero(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    tell(rig, notice(set={"voltage": 0.0}))  # the last set the readings delivered
    assert rig.live.loans.reclaim("the run was killed") is True
    settled(rig)
    assert {role for role, _, _ in not_safe(rig)} == {"gate", "drain"}
    assert rig.role("gate").output == 0.0 and rig.role("drain").output is None
    for action in (
        lambda: rig.live.connections.disconnect("m"),
        lambda: rig.live.connections.disconnect(),
        lambda: rig.live.connections.remove_instrument("m"),
        lambda: rig.live.channels.bind("gate", None),
        lambda: rig.live.channels.bind("drain", None),
        rig.live.loans.pause_live,
    ):
        assert refusal(action) == "output-not-zero"
    assert {role for role, _, _ in not_safe(rig)} == {"gate", "drain"}  # kept
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state == "idle" and not v.zero.not_safe)
    rig.live.channels.bind("gate", None)  # the zero reached it: free again


class Seam:
    """Holds the first call of `Loans._record_end` until `release` is set."""

    def __init__(self, monkeypatch):
        self.inside, self.release = threading.Event(), threading.Event()
        self.calls = []
        real = Loans._record_end
        seam = self

        def record(bench, loan, result, unknown, reclaimed):
            seam.calls.append((result, reclaimed))
            if len(seam.calls) == 1:
                seam.inside.set()
                assert seam.release.wait(WAIT)
            return real(bench, loan, result, unknown, reclaimed)

        monkeypatch.setattr(Loans, "_record_end", record)


def test_a_notice_of_a_run_the_loan_does_not_expect_is_ignored(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    tell(rig, notice(run="r1", set={"voltage": 5.0}))  # nobody named a run yet
    assert rig.role("gate").output is None
    loan.expect("r1")
    tell(rig, notice(run="r-other", set={"voltage": 9.0}, read={"voltage": 9.0}))
    assert rig.role("gate").output is None  # a forged, or a late, run
    tell(rig, notice(run="r1", set={"voltage": 1.0}))
    assert rig.role("gate").output == 1.0
    tell(rig, notice(run="r-other", set={"voltage": 9.0}))
    assert rig.role("gate").output == 1.0
    loan.give_back(None)


def test_the_first_run_named_stays_the_run_of_the_loan(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    loan.expect("r1")
    loan.expect("r2")  # a later name changes nothing
    tell(rig, notice(run="r2", set={"voltage": 9.0}))
    assert rig.role("gate").output is None
    tell(rig, notice(run="r1", set={"voltage": 2.0}))
    assert rig.role("gate").output == 2.0
    loan.give_back(None)


def test_nothing_is_expected_or_taken_after_the_loan_ended(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    for end in ("give_back", "reclaim"):
        loan = rig.live.loans.lend(BOTH)
        loan.expect("r1")
        if end == "give_back":
            loan.give_back(None)
        else:
            assert rig.live.loans.reclaim("gone") is True
        loan.expect("r1")  # harmless
        rig.live.zeroing.zero()  # the loan ended with no result: lent again only once at zero
        rig.wait_until(lambda v: v.zero.state == "idle" and not v.zero.not_safe)
        again = rig.live.loans.lend(BOTH)  # the next loan has its own expectation
        tell(rig, notice(run="r1", set={"voltage": 4.0}))
        assert rig.role("gate").output == 0.0  # the zero's, not the 4 V
        again.give_back(None)


def test_a_give_back_that_won_the_race_is_not_a_reclaim(
    make_rig, tmp_path, monkeypatch
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    seam = Seam(monkeypatch)
    thread = threading.Thread(target=loan.give_back, args=(NOT_SAFE,))
    thread.start()
    assert seam.inside.wait(WAIT)  # give_back owns the ending, not yet recorded
    assert rig.live.loans.reclaim("too late") is False
    seam.release.set()
    thread.join(WAIT)
    assert [reclaimed for _, reclaimed in seam.calls] == [None]  # one record: its
    assert (
        not rig.live.channels.has_lost_reasons()
    )  # no "run that did not end" on a run that did
    assert not rig.view().lent


def test_a_reclaim_that_won_the_race_leaves_a_later_give_back_nothing(
    make_rig, tmp_path, monkeypatch
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    seam = Seam(monkeypatch)
    answers = []
    thread = threading.Thread(
        target=lambda: answers.append(rig.live.loans.reclaim("it hung"))
    )
    thread.start()
    assert seam.inside.wait(WAIT)
    loan.give_back(None)  # returns at once: the reclaim owns the ending
    seam.release.set()
    thread.join(WAIT)
    assert answers == [True]
    assert [reclaimed for _, reclaimed in seam.calls] == ["it hung"]
    assert not rig.view().lent


def test_two_give_backs_end_it_once_even_when_the_first_is_slow(
    make_rig, tmp_path, monkeypatch, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    seam = Seam(monkeypatch)
    first = threading.Thread(target=loan.give_back, args=(NOT_SAFE,))
    first.start()
    assert seam.inside.wait(WAIT)
    second = threading.Thread(target=loan.give_back, args=(NOT_SAFE,))
    second.start()
    second.join(WAIT)
    assert not second.is_alive()  # it did not wait for, or repeat, the first
    assert len(seam.calls) == 1
    seam.release.set()
    first.join(WAIT)
    assert loan_lends == [("lend", ["m"]), ("release", ["m"])]
    assert not rig.view().lent


def test_a_close_meeting_a_give_back_in_the_middle_is_refused_then_goes_through(
    make_rig, tmp_path, monkeypatch, loan_lends
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.loans.lend(BOTH)
    seam = Seam(monkeypatch)
    thread = threading.Thread(target=loan.give_back, args=(None,))
    thread.start()
    assert seam.inside.wait(WAIT)
    with pytest.raises(Refused) as caught:
        rig.live.close(timeout=30.0)  # the ending is half done: the loan is still out
    assert caught.value.problem.code == "in-run"
    seam.release.set()
    thread.join(WAIT)
    result = rig.live.close(timeout=30.0)
    assert isinstance(result, tuple)
    assert loan_lends.count(("release", ["m"])) == 1
