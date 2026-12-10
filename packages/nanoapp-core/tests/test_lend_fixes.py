"""Lending, after the second look: a loan only reads the run it expects, and exactly
one of `give_back` and `reclaim` records the ending. Races are kept on a seam
(`LiveBench._record_end`), never won by luck."""

from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path

import pytest
from nanoapp_core.errors import BenchRefused
from nanoapp_core.live import LiveBench

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


review = _load("test_lend_review_for_fixes", HERE / "test_lend_review.py")
make_rig = review.make_rig
token = review.token
lend = review.lend
short_waits = review.short_waits
loan_holds = review.loan_holds
bench_rig = review.bench_rig
tell = review.tell
notice = review.notice
BOTH = review.BOTH
WAIT = review.WAIT
NOT_SAFE = review.NOT_SAFE


class Seam:
    """Holds the first call of `LiveBench._record_end` until `release` is set."""

    def __init__(self, monkeypatch):
        self.inside, self.release = threading.Event(), threading.Event()
        self.calls = []
        real = LiveBench._record_end
        seam = self

        def record(bench, loan, result, unknown, reclaimed):
            seam.calls.append((result, reclaimed))
            if len(seam.calls) == 1:
                seam.inside.set()
                assert seam.release.wait(WAIT)
            return real(bench, loan, result, unknown, reclaimed)

        monkeypatch.setattr(LiveBench, "_record_end", record)


def test_a_notice_of_a_run_the_loan_does_not_expect_is_ignored(make_rig, tmp_path):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.lend(BOTH)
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
    loan = rig.live.lend(BOTH)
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
        loan = rig.live.lend(BOTH)
        loan.expect("r1")
        if end == "give_back":
            loan.give_back(None)
        else:
            assert rig.live.reclaim("gone") is True
        loan.expect("r1")  # harmless
        rig.live.zero()  # the loan ended with no result: lent again only once at zero
        rig.wait_until(lambda v: v.zero.state == "idle" and not v.zero.not_safe)
        again = rig.live.lend(BOTH)  # the next loan has its own expectation
        tell(rig, notice(run="r1", set={"voltage": 4.0}))
        assert rig.role("gate").output == 0.0  # the zero's, not the 4 V
        again.give_back(None)


def test_a_give_back_that_won_the_race_is_not_a_reclaim(
    make_rig, tmp_path, monkeypatch
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.lend(BOTH)
    seam = Seam(monkeypatch)
    thread = threading.Thread(target=loan.give_back, args=(NOT_SAFE,))
    thread.start()
    assert seam.inside.wait(WAIT)  # give_back owns the ending, not yet recorded
    assert rig.live.reclaim("too late") is False
    seam.release.set()
    thread.join(WAIT)
    assert [reclaimed for _, reclaimed in seam.calls] == [None]  # one record: its
    assert (
        not rig.live._levels.has_lost_reasons()
    )  # no "run that did not end" on a run that did
    assert not rig.view().lent


def test_a_reclaim_that_won_the_race_leaves_a_later_give_back_nothing(
    make_rig, tmp_path, monkeypatch
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.lend(BOTH)
    seam = Seam(monkeypatch)
    answers = []
    thread = threading.Thread(
        target=lambda: answers.append(rig.live.reclaim("it hung"))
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
    make_rig, tmp_path, monkeypatch, loan_holds
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.lend(BOTH)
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
    assert loan_holds == [("hold", ["m"]), ("release", ["m"])]
    assert not rig.view().lent


def test_a_close_meeting_a_give_back_in_the_middle_is_refused_then_goes_through(
    make_rig, tmp_path, monkeypatch, loan_holds
):
    rig = bench_rig(make_rig, tmp_path)
    loan = rig.live.lend(BOTH)
    seam = Seam(monkeypatch)
    thread = threading.Thread(target=loan.give_back, args=(None,))
    thread.start()
    assert seam.inside.wait(WAIT)
    with pytest.raises(BenchRefused) as caught:
        rig.live.close(timeout=30.0)  # the ending is half done: the loan is still out
    assert caught.value.code == "in-run"
    seam.release.set()
    thread.join(WAIT)
    result = rig.live.close(timeout=30.0)
    assert isinstance(result, tuple)
    assert loan_holds.count(("release", ["m"])) == 1
