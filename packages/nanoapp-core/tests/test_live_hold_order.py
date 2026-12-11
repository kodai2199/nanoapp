"""The live bench and run control, second review round (M6.4): a hold lands on the channel
the pick named, the two locks keep one order, a kept binding that cannot be matched is
not believed at zero, a hand set keeps the hold until it takes its first step, a zero
that `safe` finished clears the hold, and a refused lend carries its own detail."""

import importlib.util
import logging
import threading
import time
import traceback
from pathlib import Path

import pytest
from nanoapp_core import experiments
from nanoapp_core.errors import BenchRefused, RunRefused
from nanoapp_core.live.channels import Channels
from nanoapp_core.runcontrol import Pick, Request
from nanoapp_core.runstate import RunState

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fix3 = _load("fix4_live_fix3", HERE / "test_live_kept_channels.py")
base = _load("fix4_live_runcontrol", HERE / "test_runcontrol.py")
make_rig, token, until = fix3.make_rig, fix3.token, fix3.until
control, short_waits = base.control, base.short_waits
WAIT = base.WAIT
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"


def sweep(roles, **values):
    return Request(SWEEP, {"tau": 0.01, **values}, roles=roles)


def run_through_control(b, request):
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    until(lambda: not b.rig.view().lent, "the loan to end")
    return result


# 1: the hold lands on the channel the pick named


def test_a_hold_on_the_third_channel_picked_first_lands_on_the_third_channel(
    make_rig, control
):
    rig = fix3.lock_rig(make_rig)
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
    (kept,) = rig.live.kept()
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
    assert [x.detail for x in blockers if x.code == "kept"] == [
        ("sources[2]", "lockin1:aux3", 0.7, "V")
    ]


def test_the_lent_roles_follow_the_picks_and_single_and_optional_roles_are_unchanged(
    make_rig, control
):
    b = control(fix3.lock_rig(make_rig))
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
    rig = fix3.lock_rig(make_rig)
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
        live.zero()
        assert in_begin.wait(WAIT)
        thread = threading.Thread(target=view, daemon=True)
        thread.start()
        assert done.wait(10), "view and zero deadlocked"
        assert live._zeroing.wait(WAIT)
    finally:
        go.set()
        Channels.kind_for = original


def test_zero_against_view_from_another_thread_ends_in_bounded_time(make_rig):
    rig = fix3.lock_rig(make_rig)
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
            live.zero()
            assert live._zeroing.wait(10), "a zero never ended: deadlock"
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
    rig = fix3.lock_rig(make_rig)
    loan = rig.live.lend(["sources[1]", "sources[2]"])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.live"):
        fix3.finish(rig, loan, fix3.result({"sources[9]": {"value": 0.7, "unit": "V"}}))
    assert rig.live.kept() == []
    lost = sorted(n.role for n in rig.view().zero.not_safe)
    assert lost == ["sources[1]", "sources[2]"]
    assert "sources[9]" in caplog.text


# 4: a hand set keeps the hold until it takes its first step


def _hold_third(rig, value=0.7):
    """A finished run says it left aux3 kept at `value` (the instrument is not moved)."""
    loan = rig.live.lend(["sources[2]"])
    fix3.finish(rig, loan, fix3.result({"sources[0]": {"value": value, "unit": "V"}}))
    assert rig.role("sources[2]").kept == (value, "V")


def _fail_sets(monkeypatch, live):
    broken = threading.Event()
    original = live._walks.call

    def call(a, role, method, *args):
        if method == "set_level" and not broken.is_set():
            raise RuntimeError("the instrument refused the set")
        return original(a, role, method, *args)

    monkeypatch.setattr(live._walks, "call", call)
    return broken


def test_a_set_whose_first_step_fails_keeps_the_hold(make_rig, monkeypatch):
    rig = fix3.lock_rig(make_rig)
    _hold_third(rig)
    broken = _fail_sets(monkeypatch, rig.live)
    agent = rig.live._walks.agents["lockin1"]
    rig.live.set("sources[2]", "0.1")
    assert rig.role("sources[2]").kept == (0.7, "V")  # not before the walk begins
    until(lambda: "sources[2]" in agent.walk_errors, "the first step to fail")
    assert rig.role("sources[2]").kept == (0.7, "V")
    assert [h.channel for h in rig.live.kept()] == ["aux3"]
    broken.set()  # the instrument answers now
    rig.live.set("sources[2]", "0.1")
    until(lambda: rig.role("sources[2]").kept is None, "the hold to be taken")
    assert rig.live.kept() == []


# 5: `safe` has the last word on a zero that failed


def test_a_zero_walk_that_failed_but_whose_safe_succeeded_clears_the_hold(
    make_rig, monkeypatch
):
    rig = fix3.lock_rig(make_rig)
    _hold_third(rig)
    _fail_sets(monkeypatch, rig.live)
    rig.live._walks.agents["lockin1"].last_set["sources[2]"] = (
        0.7  # the run left it there
    )
    rig.live.zero()
    assert rig.live._zeroing.wait(WAIT)
    assert rig.live.kept() == []
    assert rig.role("sources[2]").kept is None
    # the failed walk stays flagged, with its real output (see test_live_mutations)
    (entry,) = rig.view().zero.not_safe
    # the failed step may have been applied: the level is not known
    assert (entry.role, entry.value) == ("sources[2]", None)
    assert rig.role("sources[2]").output is None


# 6: a refused lend carries its own detail


@pytest.mark.parametrize(
    "refusal, code, detail",
    [
        (
            BenchRefused("output-not-zero", ("gate", 0.3)),
            "output-not-zero",
            ("gate", 0.3),
        ),
        (
            BenchRefused("output-not-zero", ("gate", None)),
            "output-not-zero",
            ("gate", None),
        ),
        (BenchRefused("not-bound", "drain"), "not-bound", ("drain",)),
        (BenchRefused("closed"), "closed", ()),
        (BenchRefused("lent"), "bench-busy", ()),
    ],
)
def test_every_refused_lend_is_a_blocker_with_the_refusals_own_detail(
    control, refusal, code, detail
):
    b = control()
    b.spy.refuse = refusal
    with pytest.raises(RunRefused) as caught:
        b.rc.start(base.tagged())
    (blocker,) = caught.value.blockers
    assert (blocker.code, blocker.detail) == (code, detail)
    assert b.spy.loans == []
