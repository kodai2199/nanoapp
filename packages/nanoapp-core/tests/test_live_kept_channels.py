"""The live bench's kept channels and the keep of a lend: the list is a subset, not-safe
shows before a kept channel, renames and zero keep the binding, a kept blocker names
the picks, the keep lands on the channel picked, two locks keep one order, a hand set
leaves the channel kept until its first step, and a refused lend carries its own detail."""

from __future__ import annotations

import dataclasses
import functools
import threading
import pytest
import logging
import time
import traceback
from types import SimpleNamespace
from nanoapp_core import experiments, plugins
from nanoapp_core.errors import Refused, RunRefused
from nanoapp_core.live.channels import Channels
from core_support import live
from core_support.kept import exp
from core_support.lend import BOTH, until
from core_support.lend_run import two_rig
from core_support.live_kept import finish, lock_rig, result, keep_third
from core_support.roles import REAL_PLUGINS, TEST_PLUGINS, SWEEP, sweep
from nanoapp_core.runcontrol import Pick
from nanoapp_core.runstate import RunState
from core_support.live import WAIT
from core_support.runcontrol_rig import tagged
from nanoapp_sdk.problem import Problem


def kept_gate(make_rig, tmp_path, run, level=0.5):
    """A bench gate (m:a) kept at `level` by a finished run."""
    bench_ = two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("keeps_gate"), {"level": level})
    assert bench_.role("gate").kept == (level, "V")
    return bench_, out


def sweep_entry():
    found = plugins.find([TEST_PLUGINS, REAL_PLUGINS])
    (item,) = [
        e
        for p in found
        if p.name == "lockin-sweep"
        for e in p.entries
        if e.kind == "experiment"
    ]
    return item


def kept_codes(view, entry, **kwargs):
    found = experiments.blockers(entry, view, prepared=lambda _: True, **kwargs)
    return [b for b in found if b.code == "kept"]


def kept_problem(role, channel, value, unit):
    return Problem(
        "kept", {"role": role, "channel": channel, "value": value, "unit": unit}
    )


def pick(channel):
    return SimpleNamespace(channel=channel)


# 1: the run's binding names are not the bench's


@pytest.mark.parametrize(
    "asked", [["sources[2]", "sources[0]"], ["sources[0]", "sources[2]"]]
)
def test_a_list_subset_keeps_the_channel_the_run_meant(make_rig, asked):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.loans.lend(asked)
    # the run numbers its own list from zero, in the order the loan was composed
    run_name = f"sources[{asked.index('sources[2]')}]"
    finish(bench_, loan, result({run_name: {"value": 0.7, "unit": "V"}}))
    (kept,) = bench_.live.channels.kept()
    assert (kept.instrument, kept.channel, kept.value, kept.unit) == (
        "lockin1",
        "aux3",
        0.7,
        "V",
    )
    assert kept.role == "sources[2]"
    views = {r.name: r for r in bench_.view().roles}
    assert views["sources[2]"].kept == (0.7, "V") and views["sources[2]"].output == 0.7
    assert views["sources[0]"].kept is None and views["sources[0]"].output != 0.7
    assert views["sources[1]"].kept is None
    assert not views["sources[2]"].keep_only


def test_a_single_role_still_keeps_by_its_own_name(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.loans.lend(["sources[1]"])
    finish(bench_, loan, result({"sources[0]": {"value": 0.3, "unit": "V"}}))
    (kept,) = bench_.live.channels.kept()
    assert kept.channel == "aux2" and kept.role == "sources[1]"
    assert bench_.role("sources[1]").kept == (0.3, "V")


# 2: not safe beats kept


def test_a_reclaimed_loan_that_took_a_kept_channel_cannot_take_it_again(
    make_rig, tmp_path, run
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    loan = bench_.live.loans.lend(["gate"])  # takes the kept gate over
    assert loan.kept == {"m:a": (0.5, "V")}
    assert bench_.live.loans.reclaim("owner died")
    assert [n.role for n in bench_.view().zero.not_safe] == ["gate"]
    with pytest.raises(Refused) as caught:
        bench_.live.loans.lend(["gate"])
    assert caught.value.problem.code == "output-not-zero"
    assert not bench_.view().lent


def test_a_refused_start_that_left_a_kept_channel_unknown_is_not_taken_over(
    make_rig, tmp_path, run
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    loan = bench_.live.loans.lend(["gate"])
    loan.give_back(None, not_safe_unknown=("m",))
    until(lambda: not bench_.view().lent, "the loan to end")
    assert [n.role for n in bench_.view().zero.not_safe] == ["gate"]
    with pytest.raises(Refused) as caught:
        bench_.live.loans.lend(["gate"])
    assert caught.value.problem.code == "output-not-zero"


# 3: a rename follows the kept channel


def test_renaming_the_instrument_keeps_the_channel_kept(make_rig, tmp_path, run):
    bench_, out = kept_gate(make_rig, tmp_path, run)
    bench_.live.connections.rename_instrument("m", "mm")
    bench_.wait_until(
        lambda v: (bench_.role("gate").channel or "").startswith("mm"),
        what="the rename",
    )
    assert bench_.role("gate").kept == (0.5, "V")
    (kept,) = bench_.live.channels.kept()
    assert (kept.instrument, kept.channel, kept.value) == ("mm", "a", 0.5)
    assert kept.run == out.result.run
    found = experiments.offers([live.PLUGINS], bench_.view(), prepared=lambda _: True)
    (offer,) = [o for o in found if o.ref == exp("uses_drain")]
    assert kept_problem("gate", "mm:a", 0.5, "V") in offer.blockers


# 4: stopping a channel that is kept at zero


def test_stop_clears_a_kept_channel_at_exactly_zero(make_rig, tmp_path, run):
    bench_, _ = kept_gate(make_rig, tmp_path, run, level=0.0)
    assert bench_.role("gate").output == 0.0
    bench_.live.walks.stop("gate")
    assert bench_.role("gate").kept is None and bench_.live.channels.kept() == []
    loan = bench_.live.loans.lend(["drain"])  # nothing kept any more: not refused
    loan.give_back(None)
    until(lambda: not bench_.view().lent, "the loan to end")


def test_a_kept_channel_whose_value_is_not_known_is_kept_as_such(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.loans.lend(["sources[0]"])
    finish(bench_, loan, result({"sources[0]": {"value": None, "unit": "V"}}))
    assert bench_.role("sources[0]").kept == (None, "V")


# 5: the kept blocker follows the request's picks


def test_a_kept_channel_the_request_leaves_out_blocks_by_role_and_channel(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.loans.lend(["sources[2]"])
    finish(bench_, loan, result({"sources[0]": {"value": 0.7, "unit": "V"}}))
    entry, view = sweep_entry(), bench_.view()
    left_out = {"sources": (pick("lockin1:aux1"),)}
    (blocker,) = kept_codes(view, entry, roles=left_out)
    assert blocker == kept_problem("sources[2]", "lockin1:aux3", 0.7, "V")
    both = {"sources": (pick("lockin1:aux1"), pick("lockin1:aux3"))}
    assert kept_codes(view, entry, roles=both) == []
    assert kept_codes(view, entry, roles=None) == []  # today's default: every channel
    assert kept_codes(view, entry) == []
    assert kept_codes(view, entry, roles={"lockin": pick("lockin1:ref")}) == []
    assert kept_codes(view, entry, roles={"sources": pick("lockin1:aux3")}) == []


def test_a_single_kept_role_the_request_leaves_out_still_blocks(
    make_rig, tmp_path, run
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    found = experiments.offers([live.PLUGINS], bench_.view(), prepared=lambda _: True)
    (offer,) = [o for o in found if o.ref == exp("uses_drain")]
    assert [b for b in offer.blockers if b.code == "kept"] == [
        kept_problem("gate", "m:a", 0.5, "V")
    ]


# 6: a kind with a zero of its own


def test_zero_walks_to_the_kinds_own_zero(make_rig, tmp_path, monkeypatch):
    for name in ("_kind_declared", "kind_for"):
        real = getattr(Channels, name)

        def own_zero(self, *args, _real=real):
            return dataclasses.replace(_real(self, *args), zero=0.25)

        monkeypatch.setattr(Channels, name, own_zero)
    bench_ = two_rig(make_rig, tmp_path)
    assert bench_.role("gate").zero == 0.25
    bench_.live.walks.set("gate", "1.0")
    bench_.wait_until(lambda v: bench_.role("gate").output == 1.0, what="the set")
    bench_.live.zeroing.zero()
    bench_.wait_until(
        lambda v: v.zero.state == "idle" and bench_.role("gate").output == 0.25,
        what="the zero to end",
    )
    assert bench_.view().zero.not_safe == ()
    assert bench_.role("gate").zero == 0.25


def test_an_unknown_role_or_binding_has_no_zero(make_rig):
    bench_ = lock_rig(make_rig)
    assert bench_.role("lockin").zero == 0.0
    with pytest.raises(Refused):
        bench_.live.channels.zero_of("nothing")
    with pytest.raises(KeyError):
        bench_.live.channels.zero_of("nothing", "NoSuchKind")


# 7: the model is read under its lock


@pytest.mark.parametrize("read", ["channels.kept_for", "channels.kind_for"])
def test_reading_the_model_waits_for_its_lock(make_rig, read):
    bench_ = lock_rig(make_rig)
    live = bench_.live
    taken, release, done = threading.Event(), threading.Event(), threading.Event()

    def hold():
        with live._lock:
            taken.set()
            release.wait(10)

    def reader():
        functools.reduce(getattr, read.split("."), live)("lockin")
        done.set()

    holder = threading.Thread(target=hold)
    holder.start()
    assert taken.wait(10)
    thread = threading.Thread(target=reader)
    thread.start()
    assert not done.wait(0.3)  # waits for the lock
    release.set()
    assert done.wait(10)
    holder.join(10)
    thread.join(10)


# 8: a kind that only keeps


def test_a_keep_only_channel_is_kept_for_display_and_blocks_nothing(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.loans.lend(["lockin", "sources[0]"])
    finish(bench_, loan, result({"lockin": {"value": 1000.0, "unit": "Hz"}}))
    lockin = bench_.role("lockin")
    assert lockin.kept == (1000.0, "Hz") and lockin.keep_only
    assert bench_.live.channels.kept() == []  # the quit question never lists it
    entry, view = sweep_entry(), bench_.view()
    assert kept_codes(view, entry, roles={"lockin": None}) == []  # left out: no blocker
    loan = bench_.live.loans.lend(
        ["sources[0]"]
    )  # a later start not using it: not refused
    loan.give_back(None)
    until(lambda: not bench_.view().lent, "the loan to end")
    assert bench_.role("lockin").kept == (1000.0, "Hz")


@pytest.mark.parametrize(
    "safed, gate_kept", [(("m",), None), (("n",), (0.5, "V")), ((), (0.5, "V"))]
)
def test_a_never_started_result_changes_only_the_roles_of_the_instruments_it_made_safe(
    make_rig, tmp_path, run, safed, gate_kept
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    loan = bench_.live.loans.lend(["gate", "drain"])
    outcome = dataclasses.replace(result({}), started=False, safed=safed)
    finish(bench_, loan, outcome)
    assert bench_.role("gate").kept == gate_kept


def test_a_run_not_safe_for_one_instrument_still_keeps_the_channels_of_another(
    make_rig, tmp_path
):
    bench_ = two_rig(make_rig, tmp_path)
    loan = bench_.live.loans.lend(["gate", "drain"])
    outcome = dataclasses.replace(
        result({"gate": {"value": 0.5, "unit": "V"}}, safe=False),
        not_safe=("n: the output was left up",),
    )
    finish(bench_, loan, outcome)
    assert [(h.instrument, h.channel) for h in bench_.live.channels.kept()] == [
        ("m", "a")
    ]
    assert bench_.role("gate").kept == (0.5, "V")
    assert [n.role for n in bench_.view().zero.not_safe] == ["drain"]


def run_through_control(b, request):
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    until(lambda: not b.rig.view().lent, "the loan to end")
    return result


# 1: the keep lands on the channel the pick named


def test_a_kept_third_channel_picked_first_lands_on_the_third_channel(
    make_rig, control
):
    rig = lock_rig(make_rig)
    b = control(rig)
    request = sweep(
        {
            "sources": (
                Pick("lockin1:aux3", {"use": "fixed", "value": 0.7}, "keep"),
                Pick("lockin1:aux1", {"use": "fixed", "value": 0.2}),
            )
        }
    )
    assert b.rc.check(request)[1:] == ({}, ())
    result = run_through_control(b, request)
    assert result.state == RunState.DONE and result.safe, result
    assert result.kept == {"sources[0]": {"value": 0.7, "unit": "V"}}
    (kept,) = rig.live.channels.kept()
    assert (kept.instrument, kept.channel, kept.value, kept.unit) == (
        "lockin1",
        "aux3",
        0.7,
        "V",
    )
    assert kept.role == "sources[2]"
    views = {r.name: r for r in rig.view().roles}
    assert views["sources[2]"].kept == (0.7, "V") and views["sources[2]"].output == 0.7
    assert views["sources[0]"].kept is None and views["sources[1]"].kept is None
    assert views["sources[0]"].output != 0.7
    # the kept blocker names the same channel: a run that leaves it out is refused
    (found,) = [e for p, e in [b.rc._find(SWEEP)]]
    blockers = experiments.blockers(
        found,
        rig.view(),
        prepared=lambda _: True,
        roles={"sources": (Pick("lockin1:aux1"),)},
    )
    assert [x for x in blockers if x.code == "kept"] == [
        kept_problem("sources[2]", "lockin1:aux3", 0.7, "V")
    ]


def test_the_lent_roles_follow_the_picks_and_single_and_optional_roles_are_unchanged(
    make_rig, control
):
    b = control(lock_rig(make_rig))
    _, entry = b.rc._find(SWEEP)
    picked = (Pick("lockin1:aux3"), Pick("lockin1:aux1"))
    names = b.rc._lend_names(entry, sweep({"sources": picked}))
    assert names == ["lockin", "sources[2]", "sources[0]"]  # pick order, not bench's
    more = {"lockin": Pick("lockin1:ref"), "sources": picked, "meter": None}
    assert b.rc._lend_names(entry, sweep(more)) == names
    assert b.rc._lend_names(entry, sweep(None)) == [
        "lockin",
        "sources[0]",
        "sources[1]",
        "sources[2]",
    ]
    one = {"sources": (Pick("lockin1:aux2"),)}
    assert b.rc._lend_names(entry, sweep(one)) == ["lockin", "sources[1]"]


# 2: one lock order, `_lock` before `plock`


def test_a_zero_beginning_does_not_deadlock_a_view_that_rebuilds(make_rig):
    rig = lock_rig(make_rig)
    live = rig.live
    original = Channels.kind_for
    in_begin, go = threading.Event(), threading.Event()

    def patched(self, role, name=None):
        if not in_begin.is_set() and any(
            f.name == "begin" for f in traceback.extract_stack()
        ):
            in_begin.set()  # the agent is inside `Zeroing.begin`
            go.wait(5)  # the view thread takes the model's lock meanwhile
        return original(self, role, name)

    done = threading.Event()

    def view():
        with live._lock:
            go.set()
            live._notify.bump()  # force a rebuild: `_role_view` takes the plock
            live._viewing.cache = None
            live.view()
        done.set()

    Channels.kind_for = patched
    try:
        live.zeroing.zero()
        assert in_begin.wait(WAIT)
        thread = threading.Thread(target=view, daemon=True)
        thread.start()
        assert done.wait(10), "view and zero deadlocked"
        assert live.zeroing.idle.wait(WAIT)
    finally:
        go.set()
        Channels.kind_for = original


def test_zero_against_view_from_another_thread_ends_in_bounded_time(make_rig):
    rig = lock_rig(make_rig)
    live = rig.live
    stop = threading.Event()
    errors = []

    def viewer():
        try:
            while not stop.is_set():
                with live._lock:
                    live._notify.bump()  # a rebuild each time
                live.view()
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    thread = threading.Thread(target=viewer, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    rounds = 0
    try:
        while rounds < 25 and time.monotonic() < deadline:
            live.zeroing.zero()
            assert live.zeroing.idle.wait(10), "a zero never ended: deadlock"
            rounds += 1
    finally:
        stop.set()
        thread.join(10)
    assert not thread.is_alive() and not errors, errors
    assert rounds == 25


# 3: a kept binding the loan cannot match is not believed at zero


def test_a_kept_binding_that_cannot_be_matched_marks_the_lent_roles_lost(
    make_rig, caplog
):
    rig = lock_rig(make_rig)
    loan = rig.live.loans.lend(["sources[1]", "sources[2]"])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.live"):
        finish(rig, loan, result({"sources[9]": {"value": 0.7, "unit": "V"}}))
    assert rig.live.channels.kept() == []
    lost = sorted(n.role for n in rig.view().zero.not_safe)
    assert lost == ["sources[1]", "sources[2]"]
    assert "sources[9]" in caplog.text


# 4: a hand set leaves the channel kept until it takes its first step


def _fail_sets(monkeypatch, live):
    broken = threading.Event()
    original = live.walks.call

    def call(a, role, method, *args):
        if method == "set_level" and not broken.is_set():
            raise RuntimeError("the instrument refused the set")
        return original(a, role, method, *args)

    monkeypatch.setattr(live.walks, "call", call)
    return broken


def test_a_set_whose_first_step_fails_leaves_the_channel_kept(make_rig, monkeypatch):
    rig = lock_rig(make_rig)
    keep_third(rig)
    broken = _fail_sets(monkeypatch, rig.live)
    agent = rig.live.walks.agents["lockin1"]
    rig.live.walks.set("sources[2]", "0.1")
    assert rig.role("sources[2]").kept == (0.7, "V")  # not before the walk begins
    until(lambda: "sources[2]" in agent.walk_errors, "the first step to fail")
    assert rig.role("sources[2]").kept == (0.7, "V")
    assert [h.channel for h in rig.live.channels.kept()] == ["aux3"]
    broken.set()  # the instrument answers now
    rig.live.walks.set("sources[2]", "0.1")
    until(lambda: rig.role("sources[2]").kept is None, "the kept channel to be taken")
    assert rig.live.channels.kept() == []


# 5: `safe` has the last word on a zero that failed


def test_a_zero_walk_that_failed_but_whose_safe_succeeded_clears_the_kept_channel(
    make_rig, monkeypatch
):
    rig = lock_rig(make_rig)
    keep_third(rig)
    _fail_sets(monkeypatch, rig.live)
    rig.live.walks.agents["lockin1"].last_set["sources[2]"] = (
        0.7  # the run left it there
    )
    rig.live.zeroing.zero()
    assert rig.live.zeroing.idle.wait(WAIT)
    assert rig.live.channels.kept() == []
    assert rig.role("sources[2]").kept is None
    # the failed walk stays flagged, with its real output (see test_live_walk)
    (entry,) = rig.view().zero.not_safe
    # the failed step may have been applied: the level is not known
    assert (entry.role, entry.value) == ("sources[2]", None)
    assert rig.role("sources[2]").output is None


# 6: a refused lend carries its own detail


@pytest.mark.parametrize(
    "refusal, blocker",
    [
        (
            Refused(Problem("output-not-zero", {"role": "gate", "value": 0.3})),
            Problem("output-not-zero", {"role": "gate", "value": 0.3}),
        ),
        (
            Refused(Problem("output-not-zero", {"role": "gate", "value": None})),
            Problem("output-not-zero", {"role": "gate", "value": None}),
        ),
        (
            Refused(Problem("not-bound", {"role": "drain"})),
            Problem("not-bound", {"role": "drain"}),
        ),
        (Refused(Problem("closed")), Problem("closed")),
        (Refused(Problem("lent")), Problem("bench-busy")),
    ],
)
def test_every_refused_lend_is_a_blocker_with_the_refusals_own_facts(
    control, refusal, blocker
):
    b = control()
    b.spy.refuse = refusal
    with pytest.raises(RunRefused) as caught:
        b.rc.start(tagged())
    assert caught.value.blockers == (blocker,)
    assert b.spy.lent == []
