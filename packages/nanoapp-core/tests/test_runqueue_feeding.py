"""The queue feeds runs one after another: real control, real workers, fake meters.

Each entry is a run like any other (own record, own folder, own safe ending); the next
starts only after a run that ended done; every other way out holds the queue with its
reason and `proceed` goes on. The PC's hold is a fake and the bench reads zero in
between, counted on the fake meter.
"""

import threading

import pytest

from nanoapp_core import runcontrol
from nanoapp_core import runner as runner_module

from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.actor import LaneEffectors, Ticket
from nanoapp_core.problems import reason_text
from nanoapp_core.runstate import Reply, RunState
from core_support.queue_requests import hold
from nanoapp_sdk.problem import Problem
from nanoapp_core.runner import Runner

from core_support import filemeter
from core_support.lend import until
from core_support.lend_run import two_rig
from core_support.live import WAIT
from core_support.runcontrol_rig import Bundle, FakeAwake, long_run, tagged
from core_support.runner import exp


QUICK = {"stop": 1.0, "step": 0.5}
RUNS_WAIT = 3 * WAIT  # for whole runs to end, see `QueueOverControlRig.over`


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.02)


class QueueOverControlRig:
    """A real control on the bench plus a queue on it, and what both told."""

    def __init__(self, bundle):
        self.b = bundle
        self.order = []  # the queue's own hold, apart from the run's
        self.awake = FakeAwake(self.order)
        self.seen = []  # (on, position, total, held reason, waiting, holds, released)
        self.q = RunQueue(bundle.rc, on_change=self.on_change, keep_awake=self.awake)

    def on_change(self):
        view = self.q.view()
        released = sum(h.released for h in self.awake.holds)
        self.seen.append(
            (
                view.on,
                view.position,
                view.total,
                view.held[0] if view.held else None,
                len(view.entries),
                len(self.awake.holds),
                released,
            )
        )

    def wait(self, predicate, what, timeout=WAIT):
        try:
            until(lambda: predicate(self.q.view()), what, timeout)
        except AssertionError as error:  # say where the queue stood
            raise AssertionError(
                f"{error}; {self.q.view()}; seen {self.seen[-6:]}"
            ) from None
        return self.q.view()

    def positions(self):
        found = []
        for item in self.seen:
            if not found or found[-1] != item[:3]:
                found.append(item[:3])
        return found

    def effects_done(self):
        """The queue's effects so far carried out: the hold's release runs on the queue's own
        lane, after the model that asked for it, so a view that shows the queue off or held
        may come before it. A reply put on that lane comes back once the lane reaches it."""
        ticket = Ticket()
        # past `_Awake.run`, which answers a reply at once: this one waits its turn on the lane
        LaneEffectors.run(self.q._actor.effectors, Reply(ticket))
        assert ticket.wait(WAIT), "the queue's effects were not carried out"

    def over(self, runs):
        """The queue is off and `runs` runs have ended, every ending whole.

        The wait bounds whole runs (a long one walks for seconds, step by step), not a reaction:
        on a loaded runner whose short sleeps stretch, two take longer than `WAIT`."""
        self.wait(lambda v: not v.on, "the queue to switch off", RUNS_WAIT)
        until(lambda: len(self.b.spy.given) == runs, f"{runs} runs given back")
        until(lambda: self.b.order[-1:] == ["runner closed"], "the last ending")
        assert self.b.order == ["loan back", "released", "runner closed"] * runs
        until(lambda: not self.b.rig.view().lent, "the bench not to be lent")
        self.effects_done()

    def proceed(self):
        """Continue, once the control is out of the last run's ending. The queue's own ending
        listener shows a hold while the control still holds that run for the other listeners
        (`busy` already false): a Continue in that moment is told run-active. The core now
        retries on its own (`on_free`), and a test covers that window; this helper keeps the
        other tests' Continue presses away from it, so they stay deterministic."""
        until(
            lambda: self.b.rc.view().busy or not self.b.rc._active,
            "the run's ending listeners to return",
        )
        self.q.proceed()

    def held(self, reason):
        view = self.wait(
            lambda v: v.held and v.held.code == f"held-{reason}", f"hold {reason}"
        )
        assert not view.on and view.position is None and view.total is None
        self.effects_done()
        return view


@pytest.fixture
def rig(make_rig, tmp_path, monkeypatch, token):
    made = []

    def build(bench=None, hook=None, **kwargs):
        bundle = Bundle(
            bench or two_rig(make_rig, tmp_path), tmp_path, monkeypatch, **kwargs
        )
        if hook is not None:
            hook(bundle)  # listens to the control before the queue does
        built = QueueOverControlRig(bundle)
        made.append(built)
        return built

    yield build
    for built in made:
        built.q.close()
        built.b.rc.close()


# 1. three in a row


def test_three_entries_run_one_after_another_each_ending_safe(rig):
    r = rig()
    q = r.q
    before = []  # what both meters read each time a run asks for the bench
    real = r.b.spy.lend

    def lend(roles, **kwargs):
        before.append(
            tuple(filemeter.last(r.b.tmp_path / name)["a"] for name in ("m", "n"))
        )
        return real(roles, **kwargs)

    r.b.spy.lend = lend
    for volt in ("0,1", "0,2", "0,3"):
        q.add(tagged(drain_v=volt))
    q.run()
    r.over(3)
    results = r.b.spy.given
    assert [x.state for x in results] == [RunState.DONE] * 3
    assert all(x.safe for x in results)
    folders = [x.folder for x in results]
    assert len(set(folders)) == 3 and all(f.exists() for f in folders)
    assert [
        ("drain_v=0.1V" in folders[0].name),
        ("drain_v=0.2V" in folders[1].name),
    ] == [
        True,
        True,
    ]
    assert all((f / "run.json").exists() for f in folders)
    # both outputs were at zero when each run took the bench, and are again at the end
    assert before == [(0.0, 0.0)] * 3
    assert filemeter.last(r.b.tmp_path / "m")["a"] == 0.0
    assert filemeter.last(r.b.tmp_path / "n")["a"] == 0.0
    # on and none begun, then "Run n of 3" at each moment, then off
    assert r.positions() == [
        (False, None, None),
        (True, 0, 3),
        (True, 1, 3),
        (True, 2, 3),
        (True, 3, 3),
        (False, None, None),
    ]
    view = q.view()
    assert view.entries == () and view.held is None and not view.hold_after


def test_the_pc_is_held_awake_across_the_runs_and_released_when_empty(rig):
    r = rig()
    for volt in ("0,1", "0,2"):
        r.q.add(tagged(drain_v=volt))
    r.q.run()
    r.over(2)
    assert len(r.awake.calls) == 1 and "queue" in r.awake.calls[0]
    assert [h.released for h in r.awake.holds] == [1]
    # the hold is taken and released on the queue's own lane, after the view that asks for it:
    # while the queue is on it is never released, and never taken twice
    for on, _, _, _, _, holds, released in r.seen:
        if on:
            assert holds <= 1 and released == 0
    # the release runs on the queue's own lane after the view shows it off: `over` waited for it
    assert r.seen[-1][:1] == (False,) and r.seen[-1][-2] == 1


# 2. one way of holding each


def test_a_run_that_was_stopped_holds_the_queue_and_continue_goes_on(rig):
    r = rig()
    r.q.add(long_run())
    waiting = r.q.add(tagged())
    r.q.run()
    r.b.voltage()
    assert (r.q.view().position, r.q.view().total) == (1, 2)
    assert r.b.rc.stop()
    view = r.held("stopped")
    assert view.held == Problem("held-stopped")
    assert [e.id for e in view.entries] == [waiting.id]
    r.b.rc.wait(WAIT)
    assert len(r.b.spy.lent) == 1
    assert [h.released for h in r.awake.holds] == [1]  # held only while it fed
    r.proceed()
    r.over(2)
    assert [x.state for x in r.b.spy.given] == [RunState.STOPPED, RunState.DONE]
    assert len(r.awake.calls) == 2 and [h.released for h in r.awake.holds] == [1, 1]
    assert r.q.view().held is None


def test_a_run_that_failed_holds_the_queue_with_its_sentence(rig):
    r = rig()
    r.q.add(Request(exp("divides"), {}))
    waiting = r.q.add(tagged())
    r.q.run()
    view = r.held("failed")
    result = r.b.rc.wait(WAIT)
    assert result.state is RunState.FAILED and result.error
    assert view.held == Problem("held-failed", {"error": reason_text(result.error)})
    assert [e.id for e in view.entries] == [waiting.id]
    assert len(r.b.spy.lent) == 1
    r.proceed()
    r.over(2)
    assert r.b.spy.given[1].state is RunState.DONE


def test_an_entry_the_core_refuses_at_its_turn_holds_the_queue_and_stays_first(
    make_rig, tmp_path, rig
):
    bench = two_rig(make_rig, tmp_path)
    drain = "drain"
    stop = []

    def hook(
        bundle,
    ):  # a limit is cleared as the first run ends, before the queue looks
        stop.append(
            bundle.rc.on_ended(
                lambda result: bench.live.channels.set_limit(drain, "max_voltage", None)
            )
        )

    r = rig(bench, hook=hook)
    r.q.add(tagged(drain_v="0,1"))
    second = r.q.add(tagged(drain_v="0,2"))
    r.q.run()
    view = r.held("refused")
    assert [e.id for e in view.entries] == [second.id]
    assert view.entries[0].request == second.request
    blockers = [Problem.from_json(b) for b in view.held.facts["blockers"]]
    assert blockers
    assert any(b.code in ("no-limits", "limits-incomplete") for b in blockers)
    assert any(drain in b.facts.values() for b in blockers)
    assert not view.held.facts["problems"]
    assert len(r.b.spy.lent) == 1
    # still refused: the same hold again, the entry still first
    r.proceed()
    view = r.held("refused")
    assert [e.id for e in view.entries] == [second.id] and len(r.b.spy.lent) == 1
    stop[0]()
    bench.live.channels.set_limit(drain, "max_voltage", "30")
    bench.wait_until(lambda v: bench.role(drain).limits_state == "set", what="limit")
    r.proceed()
    r.over(2)
    assert r.b.spy.given[1].state is RunState.DONE


def test_a_bench_that_is_not_safe_holds_the_queue_and_nothing_starts(
    make_rig, tmp_path, rig, monkeypatch
):
    bench = two_rig(make_rig, tmp_path)
    r = rig(bench)
    real = Runner._ask_safe

    def ask_safe(self, run, name):
        if name == "n":
            raise runner_module.RemoteError("Broken", "the output cannot be zeroed")
        return real(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", ask_safe)
    r.q.add(tagged(drain_v="0,1"))
    second = r.q.add(tagged(drain_v="0,2"))
    r.q.run()
    result = r.b.rc.wait(WAIT)
    assert result.safe is False and result.not_safe
    view = r.held("not-safe")
    assert view.held == Problem(
        "held-not-safe", {"names": [reason_text(n) for n in result.not_safe]}
    )
    assert [e.id for e in view.entries] == [second.id]
    monkeypatch.setattr(Runner, "_ask_safe", real)
    until(lambda: bool(bench.view().zero.not_safe), "the bench to know it")
    # the bench still lists the output: Continue tests it and holds again, starting nothing
    r.proceed()
    view = r.held("not-safe")
    assert view.held.code == "held-not-safe" and not view.held.facts["problems"]
    blockers = [Problem.from_json(b) for b in view.held.facts["blockers"]]
    assert any("drain" in b.facts.values() for b in blockers if b.code == "not-safe")
    assert [e.id for e in view.entries] == [second.id] and len(r.b.spy.lent) == 1
    # outputs brought to zero and confirmed: Continue goes on
    until(lambda: not bench.view().lent, "the bench to be free")
    bench.live.zeroing.zero()
    bench.wait_until(
        lambda v: v.zero.state == "idle" and not v.zero.not_safe, what="the zero end"
    )
    r.proceed()
    r.over(2)
    assert r.b.spy.given[1].state is RunState.DONE and len(r.b.spy.lent) == 2


# 3. things around the run


def test_a_hold_after_this_run_asks_for_it_and_continue_goes_on(rig):
    r = rig()
    for volt in ("0,1", "0,2", "0,3"):
        r.q.add(tagged(drain_v=volt))
    r.q.run()
    r.q.hold_after(True)  # a hold point at the top, while the first run goes
    assert r.q.view().hold_after
    view = r.held("point")
    assert view.held == Problem("held-point") and [e.kind for e in view.entries] == [
        "hold",
        "run",
        "run",
    ]
    assert not view.hold_after
    until(lambda: len(r.b.spy.given) == 1, "the first run to end")
    assert len(r.b.spy.lent) == 1
    r.proceed()
    r.over(3)
    assert [x.state for x in r.b.spy.given] == [RunState.DONE] * 3


def test_clear_during_a_run_drops_what_waits_and_never_touches_the_run(rig):
    r = rig()
    r.q.add(long_run())
    r.q.add(tagged())
    r.q.add(tagged())
    r.q.run()
    r.b.voltage()
    r.q.clear()
    view = r.q.view()
    assert view.entries == () and view.on and (view.position, view.total) == (1, 1)
    assert r.b.rc.view().state in ("running", "starting")
    r.over(1)
    assert r.b.spy.given[0].state is RunState.DONE
    assert len(r.b.spy.lent) == 1 and r.q.view().held is None


def test_an_entry_added_during_a_run_is_run_after_it(rig):
    r = rig()
    r.q.add(long_run())
    r.q.run()
    r.b.voltage()
    r.q.add(tagged())
    assert (r.q.view().position, r.q.view().total) == (1, 2)
    r.over(2)
    assert [x.state for x in r.b.spy.given] == [RunState.DONE] * 2
    assert (True, 2, 2) in r.positions()


def test_run_while_another_run_goes_waits_for_it_to_end_done(rig):
    r = rig()
    r.b.rc.start(long_run())
    r.b.voltage()
    r.q.add(tagged())
    r.q.run()
    assert r.q.view().on and len(r.b.spy.lent) == 1  # never two at once
    r.over(2)
    assert [x.state for x in r.b.spy.given] == [RunState.DONE] * 2


def test_run_while_another_run_goes_and_it_is_stopped_holds_the_queue(rig):
    r = rig()
    r.b.rc.start(long_run())
    r.b.voltage()
    r.q.add(tagged())
    r.q.run()
    assert r.b.rc.stop()
    r.held("stopped")
    assert len(r.b.spy.lent) == 1 and len(r.q.view().entries) == 1


def test_a_run_started_directly_while_the_queue_is_off_does_not_switch_it_on(rig):
    r = rig()
    r.q.add(tagged())
    r.b.rc.start(tagged(drain_v="0,3"))
    r.b.rc.wait(WAIT)
    until(lambda: r.b.order[-1:] == ["runner closed"], "the ending")
    view = r.q.view()
    assert not view.on and len(view.entries) == 1 and len(r.b.spy.lent) == 1
    assert r.awake.calls == []


def test_a_start_that_raises_is_a_refused_hold_not_an_exception(rig, monkeypatch):
    r = rig()
    r.q.add(tagged(drain_v="0,1"))
    second = r.q.add(tagged(drain_v="0,2"))
    real = r.b.rc.start
    calls = []

    def start(request):
        calls.append(request)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return real(request)

    monkeypatch.setattr(r.b.rc, "start", start)
    r.q.run()
    view = r.held("refused")
    assert view.held == hold(
        problems={"": Problem("error", {"detail": "RuntimeError: boom"})}
    )
    assert [e.id for e in view.entries] == [second.id]
    monkeypatch.setattr(r.b.rc, "start", real)
    r.proceed()
    r.over(2)


def test_a_continue_in_the_endings_window_is_not_lost(rig, monkeypatch):
    r = rig()
    r.q.add(tagged(drain_v="0,1"))
    r.q.add(tagged(drain_v="0,2"))
    real = r.b.rc.start
    calls = []

    def start(request):
        calls.append(request)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return real(request)

    monkeypatch.setattr(r.b.rc, "start", start)
    hold_open, entered = threading.Event(), threading.Event()

    def linger(result):  # after the queue's listener: the control is still held
        entered.set()
        hold_open.wait(WAIT)

    r.b.rc.on_ended(linger)
    try:
        r.q.run()
        r.held("refused")
        assert entered.wait(WAIT)
        monkeypatch.setattr(r.b.rc, "start", real)
        r.q.proceed()  # told run-active: the control frees later, with no ending
        assert r.b.rc._active and not r.b.rc.view().busy
    finally:
        hold_open.set()
    r.over(2)


def test_close_during_a_run_drops_the_queue_and_leaves_the_run_to_the_control(rig):
    r = rig()
    r.q.add(long_run())
    r.q.add(tagged())
    r.q.run()
    r.b.voltage()
    r.q.close()
    view = r.q.view()
    assert view.entries == () and not view.on and view.held is None
    assert [h.released for h in r.awake.holds] == [1]
    assert r.b.rc.view().state in ("running", "starting")  # not stopped by the queue
    assert r.b.rc.stop()
    result = r.b.rc.wait(WAIT)
    until(lambda: r.b.order[-1:] == ["runner closed"], "the ending")
    assert result.state is RunState.STOPPED and len(r.b.spy.lent) == 1
    assert r.q.view().held is None and not r.q.view().on


def test_the_control_tells_each_ending_once_when_everything_is_back(rig):
    r = rig()
    seen = []
    drop = r.b.rc.on_ended(
        lambda result: seen.append(
            (result, r.b.rig.view().lent, r.b.rc.check(tagged())[2])
        )
    )
    r.b.rc.start(tagged())
    result = r.b.rc.wait(WAIT)
    until(lambda: len(seen) == 1, "the listener")
    assert seen[0][0] == result and seen[0][1] is False
    assert not [b for b in seen[0][2] if b.code == "run-active"]
    drop()
    drop()
    r.b.rc.start(tagged())
    r.b.rc.wait(WAIT)
    until(lambda: len(r.b.spy.given) == 2, "the second loan back")
    until(lambda: r.b.order[-1:] == ["runner closed"], "the second ending")
    assert len(seen) == 1


def test_a_series_with_waits_holds_between_runs_and_finishes_after_two_continues(rig):
    r = rig()
    r.q.add_series(tagged(), "drain_v", "0,1; 0,2; 0,3", wait_between=True)
    assert [e.kind for e in r.q.view().entries] == ["run", "hold", "run", "hold", "run"]
    r.q.run()
    view = r.held("point")
    until(lambda: len(r.b.spy.given) == 1, "the first run to end")
    assert [e.kind for e in view.entries] == ["hold", "run", "hold", "run"]
    r.proceed()
    view = r.held("point")
    until(lambda: len(r.b.spy.given) == 2, "the second run to end")
    assert [e.kind for e in view.entries] == ["hold", "run"]
    r.proceed()
    r.over(3)
    assert [x.state for x in r.b.spy.given] == [RunState.DONE] * 3
    view = r.q.view()
    assert view.entries == () and view.held is None and not view.on
    assert [h.released for h in r.awake.holds] == [1, 1, 1]
