"""One run, controlled: `RunControl` on a live bench over file meters, with real workers.

Every ending owes the same: the loan back exactly once with the run's result, the PC
released exactly once, the runner closed (in that order), the bench reading again, and a
view that tells the truth. The keep-awake and the sleep watch are fakes; the clock is a
variable the tests move.
"""

import dataclasses
import importlib.util
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import record, runcontrol
from nanoapp_core import runner as runner_module
from nanoapp_core.jsonio import read_json
from nanoapp_core.errors import BenchRefused, RunRefused, Refused, StoppedBeforeStart
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runstate import RunState
from nanoapp_core.runner import SaveTo, Runner, RunSettings

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lending = load("test_lend_for_runcontrol", HERE / "test_lend.py")
support = lending.support
make_rig = lending.make_rig
token = lending.token
until = lending.until
project = lending.project
bench_rig = lending.bench_rig
WAIT = lending.WAIT
filemeter = support.filemeter

SLOW = {"max_voltage": 30.0, "max_step": 0.1, "step_delay": 0.02}
LONG = {"stop": 20, "step": 1}
USER = {"folder": "Giulio", "name": "Giulio"}
FOLDERS = [support.REPO / "plugins", support.PLUGINS]
ORDER = ["starting", "running", "paused", "stopping", "making safe"]
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    """A broken ending must fail a test in seconds, not hold it for a minute."""
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.02)


def ref(name):
    return f"scenarios:scenarios:{name}"


def two_rig(make_rig, tmp_path, limits=SLOW, **kwargs):
    roles = project(gate=("m:a", limits), drain=("n:a", limits))
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), roles=roles, **kwargs)
    rig.connected("m", "n")
    rig.wait_until(
        lambda v: rig.role("drain").readings[0].value is not None,
        what="the second reading",
    )
    return rig


# what stands in for the outside


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Hold:
    def __init__(self, order):
        self.order, self.released = order, 0

    def release(self):
        self.released += 1
        self.order.append("released")


class FakeAwake:
    def __init__(self, order, why=None):
        self.order, self.why = order, why
        self.calls, self.holds, self.on_lost = [], [], None

    def __call__(self, reason, *, on_lost=None, **kwargs):
        self.calls.append(reason)
        self.on_lost = on_lost
        if self.why:
            return None, self.why
        self.holds.append(Hold(self.order))
        return self.holds[-1], None


class Watch:
    def __init__(self, *answers):
        self.answers = list(answers)

    def slept(self):
        return self.answers.pop(0) if self.answers else None


class Spy:
    """The live bench, as the run control sees it, counting what a run owes it."""

    def __init__(self, live, order):
        self.live, self.order = live, order
        self.loans, self.given, self.kwargs, self.reclaims = [], [], [], []
        self.simulated = frozenset()
        self.refuse = None

    def view(self):
        return self.live.view()

    def lend(self, roles, **kwargs):
        if self.refuse is not None:
            raise self.refuse
        loan = self.live.lend(roles, **kwargs)
        self.loans.append(loan)

        def give_back(result=None, **more):
            self.given.append(result)
            self.kwargs.append(more)
            self.order.append("loan back")
            return loan.give_back(result, **more)

        return dataclasses.replace(
            loan, give_back=give_back, simulated=loan.simulated | self.simulated
        )

    def reclaim(self, reason=""):
        self.reclaims.append(reason)
        found = getattr(self.live, "reclaim", None)
        return found(reason) if found is not None else False


class Bundle:
    def __init__(self, rig, tmp_path, monkeypatch, *, why=None, watch=None, save=None):
        self.rig, self.tmp_path = rig, tmp_path
        self.order, self.views = [], []
        self.points, self.logs = [], []
        self.layouts = []
        self.cond = threading.Condition()
        self.clock = Clock()
        self.spy = Spy(rig.live, self.order)
        self.awake = FakeAwake(self.order, why)
        self.closed = []
        real = Runner.close
        order, closed = self.order, self.closed

        def close(runner):
            closed.append(runner)
            real(runner)
            order.append("runner closed")

        monkeypatch.setattr(Runner, "close", close)
        self.rc = RunControl(
            self.spy,
            FOLDERS,
            save=save or self.save,
            exports=lambda: ["csv"],
            on_change=self.on_change,
            on_points=lambda run, points: self.points.extend(points),
            on_layout=lambda run, layout: self.layouts.append((run, layout)),
            on_log=self.on_log,
            clock=self.clock,
            keep_awake=self.awake,
            sleep_watch=watch or Watch(),
            settings=RunSettings(env=support.ENV),
        )

    def save(self, request):
        return SaveTo(
            self.tmp_path / "data" / "Project",
            user=USER,
            project_name="Project",
            name=request.name,
            sample=request.sample,
            notes=request.notes,
        )

    def on_change(self):
        view = self.rc.view()
        with self.cond:
            self.views.append(view)
            self.cond.notify_all()

    def on_log(self, run, line):
        with self.cond:
            self.logs.append((run, line))
            self.cond.notify_all()

    def wait_view(self, predicate, what, timeout=WAIT):
        with self.cond:
            ok = self.cond.wait_for(
                lambda: predicate(self.rc.view()), timeout
            )  # on_change wakes it
        assert ok, f"timed out waiting for {what}: {self.rc.view()}"
        return self.rc.view()

    def wait_log(self, text, timeout=WAIT):
        with self.cond:
            ok = self.cond.wait_for(
                lambda: any(text in line["text"] for _, line in self.logs), timeout
            )
        assert ok, f"no log line with {text!r} in {self.logs}"

    def states(self):
        found = []
        for view in self.views:
            if not found or found[-1] != view.state:
                found.append(view.state)
        return found

    def voltage(self, name="m"):
        until(
            lambda: any(volts for _, volts in filemeter.voltages(self.tmp_path / name)),
            "the experiment to set a voltage",
        )

    def settled(self, *, held=True):
        """What every ending owes: once each, in order, and the bench reading again."""
        self.rc.wait(WAIT)
        until(lambda: self.order[-1:] == ["runner closed"], "the ending")
        expected = ["loan back"] + (["released"] if held else []) + ["runner closed"]
        assert self.order == expected
        assert len(self.spy.loans) == len(self.spy.given) == 1
        assert len(self.closed) == 1
        if held:
            assert [h.released for h in self.awake.holds] == [1]
        until(lambda: not self.rig.view().lent, "the loan to end")
        for role in ("gate", "drain"):
            self.rig.wait_until(
                lambda v, role=role: self.rig.role(role).readings[0].value is not None,
                what=f"the bench read {role} again",
            )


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


def tagged(**values):
    values = {"stop": "1", "step": "0,5", **values}
    return Request(ref("tagged"), values, name="S12", sample="A1", notes="first")


def long_run(name="sweep", **values):
    return Request(ref(name), {**LONG, **values})


# 1. a whole run


def test_a_run_from_start_to_the_loan_back(control):
    b = control()
    request = tagged(drain_v="0,25")
    before = b.rc.folder_name(request)
    assert b.rc.view().state == "idle" and b.rc.view().awake is None
    run = b.rc.start(request)
    result = b.rc.wait(WAIT)
    assert result.run == run and result.state is RunState.DONE and result.safe
    b.settled()
    view = b.rc.view()
    assert (view.state, view.run, view.safe, view.not_safe) == ("done", run, True, ())
    assert view.experiment == request.experiment and view.title == "Tagged"
    assert view.request == request and view.error is None and not view.simulated
    assert view.points == len(b.points) == 3
    assert (view.done, view.total) == (3, 3)
    assert view.started is not None and view.no_limits == () and view.awake is None
    # the folder is the one the name promised (the clock may have moved on a second)
    assert view.folder == result.folder
    assert view.folder.parent == b.tmp_path / "data" / "Project"
    assert view.folder.name[18:] == before[18:] and "drain_v=0.25V" in before
    assert [p["vg"] for p in b.points] == [0.0, 0.5, 1.0]
    states = b.states()
    assert states[0] == "starting" and states[-1] == "done" and "running" in states
    ranks = [ORDER.index(s) for s in states[:-1]]
    assert ranks == sorted(ranks)  # in order, never back
    assert len(view.exported) == 1 and view.exported[0].suffix == ".csv"
    assert view.exported[0].exists() and view.export_problems == ()
    assert b.awake.calls and "Tagged" in b.awake.calls[0]
    assert not {o.ref: o for o in b.rc.offers()}[ref("sweep")].blockers


def test_a_change_notice_follows_the_release_and_a_check_in_it_is_not_run_active(
    control,
):
    b = control()
    request = tagged(drain_v="0,25")
    seen, told_after_end = [], []
    freed = threading.Event()
    real = b.rc._on_change

    def notice():
        real()
        blockers = b.rc.check(request)[2]
        seen.append([x.code for x in blockers])
        if ended:
            told_after_end.append([x.code for x in blockers])
            if "run-active" not in told_after_end[-1]:
                freed.set()

    ended = []
    b.rc._on_change = notice
    b.rc.on_ended(lambda result: ended.append(result))
    b.rc.start(request)
    b.rc.wait(WAIT)
    assert freed.wait(WAIT), "no change notice freeing the control"
    assert ended and told_after_end, "no change notice after the ending"
    assert "run-active" not in told_after_end[-1]  # the control is free in the last one


def test_points_and_log_lines_are_delivered_as_they_arrive(control):
    b = control()
    run = b.rc.start(Request(ref("prints"), {}))
    b.rc.wait(WAIT)
    b.settled()
    mine = [line for r, line in b.logs if r == run]
    hello = [line for line in mine if line["text"] == "hello from the experiment"]
    assert len(hello) == 1 and hello[0]["source"] == "experiment"
    assert set(hello[0]) == {"time", "level", "source", "text"}
    assert [p["vg"] for p in b.points] == [0.0]
    lines = record.read_log(b.rc.view().folder / record.LOG)
    assert any(line["message"] == "hello from the experiment" for line in lines)


def test_on_log_gets_every_line_of_the_saved_log_state_changes_too(control):
    b = control()
    run = b.rc.start(Request(ref("prints"), {}))
    b.rc.wait(WAIT)
    b.settled()
    told = [(line["level"], line["text"]) for r, line in b.logs if r == run]
    saved = record.read_log(b.rc.view().folder / record.LOG)
    assert told == [(line["level"], line["message"]) for line in saved]
    assert ("info", "State: starting") in told and ("info", "State: done") in told
    assert ("info", "hello from the experiment") in told


def test_on_log_carries_the_key_and_args_of_the_saved_lines(control):
    """The app words a keyed line live as in the saved run: `on_log` passes them on."""
    b = control()
    run = b.rc.start(Request(ref("prints"), {}))
    b.rc.wait(WAIT)
    b.settled()
    told = [(line.get("key"), line.get("args")) for r, line in b.logs if r == run]
    saved = record.read_log(b.rc.view().folder / record.LOG)
    assert told == [(line.get("key"), line.get("args")) for line in saved]
    assert ("state", {"state": "done"}) in told
    assert (None, None) in told  # the experiment's own line has none


def test_the_outputs_brought_to_zero_are_in_the_saved_log_and_told_to_on_log(control):
    b = control()
    run = b.rc.start(Request(ref("prints"), {}))
    b.rc.wait(WAIT)
    b.settled()
    zero = "Outputs brought to zero: gate 0.000 V, drain 0.000 V"
    told = [(line["source"], line["text"]) for r, line in b.logs if r == run]
    saved = [
        (line["source"], line["message"])
        for line in record.read_log(b.rc.view().folder / record.LOG)
    ]
    assert told.count(("core", zero)) == 1 and saved.count(("core", zero)) == 1
    states = [t for _, t in saved if t.startswith("State: ") or t == zero]
    assert states.index(zero) > states.index("State: making safe")
    assert states.index(zero) < states.index("State: done")


def test_elapsed_stops_at_the_ending_and_remaining_comes_from_the_rate(control):
    b = control()
    b.clock.now = 100.0
    b.rc.start(long_run())
    assert b.rc.view().remaining is None and b.rc.view().elapsed == 0.0
    first = b.wait_view(lambda v: (v.done or 0) >= 1, "a first report")
    assert first.remaining is None  # one report, or all at the same time
    b.clock.now = 107.0
    assert b.rc.view().elapsed == 7.0
    seen = b.rc.view().done
    view = b.wait_view(lambda v: (v.done or 0) > seen, "a later report")
    assert view.total == 21 and view.remaining is not None and view.remaining > 0
    assert b.rc.stop()
    b.rc.wait(WAIT)
    ended = b.rc.view().elapsed
    assert ended == 7.0
    b.clock.now = 500.0
    assert b.rc.view().elapsed == ended and b.rc.view().state == "aborted"
    b.settled()


def test_a_simulated_instrument_is_in_the_view(control):
    b = control()
    b.spy.simulated = frozenset({"m"})
    b.rc.start(tagged())
    assert b.rc.view().simulated
    b.rc.wait(WAIT)
    b.settled()
    assert b.rc.view().simulated


def test_the_offers_tell_what_is_going_while_a_run_goes(control):
    b = control()
    before = {o.ref: o for o in b.rc.offers()}
    assert not before[ref("sweep")].blockers
    b.rc.start(long_run())
    codes = [x.code for x in {o.ref: o for o in b.rc.offers()}[ref("sweep")].blockers]
    assert "run-active" in codes
    b.rc.stop()
    b.rc.wait(WAIT)
    b.settled()
    assert not {o.ref: o for o in b.rc.offers()}[ref("sweep")].blockers


# 2. every ending


def end_done(b):
    b.rc.start(Request(ref("sweep"), {"stop": 1.0, "step": 0.5}))
    return RunState.DONE


def end_stop(b):
    b.rc.start(long_run())
    b.voltage()
    assert b.rc.stop()
    return RunState.ABORTED


def end_stop_paused(b):
    b.rc.start(long_run())
    b.voltage()
    b.rc.pause()
    b.wait_view(lambda v: v.state == "paused", "paused")
    assert b.rc.stop()
    return RunState.ABORTED


def end_raises(b):
    b.rc.start(Request(ref("divides"), {}))
    return RunState.FAILED


def end_close(b):
    b.rc.start(long_run())
    b.voltage()
    b.rc.close()
    return RunState.ABORTED


def end_experiment_killed(b):
    b.rc.start(long_run())
    b.voltage()
    drivers = b.rig.live.pids()
    found = support.processes_with(b.token) or []
    for pid in [p for p in found if p not in drivers and p != os.getpid()]:
        support.kill(pid)
    return RunState.FAILED


def end_driver_killed(b):
    b.rc.start(long_run())
    b.voltage()
    support.kill(b.rig.live.pids()[0])
    return RunState.FAILED


@pytest.mark.parametrize(
    "ending",
    [
        end_done,
        end_stop,
        end_stop_paused,
        end_raises,
        end_close,
        pytest.param(end_experiment_killed, marks=linux_only),
        pytest.param(end_driver_killed, marks=linux_only),
    ],
    ids=lambda f: f.__name__,
)
def test_every_ending_gives_the_loan_back_once_and_the_view_tells_the_truth(
    control, token, ending
):
    b = control()
    b.token = token
    state = ending(b)
    result = b.rc.wait(WAIT)
    assert result is not None and result.state is state and result.safe
    b.settled()
    view = b.rc.view()
    assert view.state == state.value and view.safe is True and view.not_safe == ()
    assert view.run == result.run and view.folder == result.folder
    assert (view.error is None) == (state is not RunState.FAILED)
    if state is RunState.FAILED:
        assert view.error == result.error
    if ending is not end_driver_killed:
        for name in ("m", "n"):
            assert filemeter.last(b.tmp_path / name)["a"] == 0.0
    assert b.spy.given == [result]
    assert b.rc.view().exported  # the exports ran after every kind of ending
    with pytest.raises(Refused):
        b.rc.pause()  # nothing is going


def test_a_stop_during_the_start_leaves_nothing_began_and_the_loan_back(
    control, monkeypatch
):
    b = control()
    real = Runner._connect_used

    def connect_used(self, used):
        assert b.rc.stop()  # remembered by the runner
        return real(self, used)

    monkeypatch.setattr(Runner, "_connect_used", connect_used)
    with pytest.raises(StoppedBeforeStart):
        b.rc.start(long_run())
    monkeypatch.undo()
    b.settled()
    assert b.spy.given == [None]
    view = b.rc.view()
    assert view.state == "idle" and view.safe is None and view.not_safe == ()
    assert filemeter.voltages(b.tmp_path / "m") == []
    assert b.rc.wait(0) is None


def test_a_stop_before_the_runner_exists_is_honoured(control, monkeypatch):
    b = control()
    real = Runner.__init__

    def init(self, *args, **kwargs):
        # the stop arrives while `start` has lent and not yet made its runner
        assert b.rc.stop()
        real(self, *args, **kwargs)

    monkeypatch.setattr(Runner, "__init__", init)
    with pytest.raises(StoppedBeforeStart):
        b.rc.start(long_run())
    monkeypatch.undo()
    b.settled()
    assert b.spy.given == [None] and b.rc.view().state == "idle"


def test_an_exception_inside_save_ends_the_start_the_same_way(control):
    def save(request):
        raise RuntimeError("the project folder cannot be made")

    b = control(save=save)
    with pytest.raises(RuntimeError, match="project folder"):
        b.rc.start(tagged())
    b.settled()
    assert b.spy.given == [None]
    assert b.rc.view().state == "idle" and b.rc.view().awake is None
    assert filemeter.voltages(b.tmp_path / "m") == []


def test_a_refusal_of_the_runner_is_raised_and_the_loan_goes_back(control, monkeypatch):
    b = control()

    def start(self, *args, **kwargs):
        raise Refused("Instrument m refused the run: busy.")

    monkeypatch.setattr(Runner, "start", start)
    with pytest.raises(Refused, match="refused the run"):
        b.rc.start(tagged())
    monkeypatch.undo()
    b.settled()
    assert b.spy.given == [None] and b.spy.kwargs == [{}]


def test_instruments_that_may_not_be_safe_are_told_to_the_loan(control, monkeypatch):
    b = control()

    def start(self, *args, **kwargs):
        error = Refused("Interrupted again and again: instruments may NOT be safe.")
        error.not_safe_unknown = True
        raise error

    monkeypatch.setattr(Runner, "start", start)
    with pytest.raises(Refused):
        b.rc.start(tagged())
    monkeypatch.undo()
    b.settled()
    (given,) = b.spy.kwargs
    assert set(given["not_safe_unknown"]) == {"m", "n"}
    view = b.rc.view()
    assert view.safe is False and view.not_safe and view.state == "failed"


def test_a_lend_the_bench_refuses_is_a_refusal_with_nothing_to_give_back(control):
    b = control()
    b.spy.refuse = BenchRefused("busy", "paused")
    with pytest.raises(RunRefused) as caught:
        b.rc.start(tagged())
    assert [x.code for x in caught.value.blockers] == ["bench-busy"]
    assert b.spy.given == [] and b.awake.calls == [] and b.rc.view().state == "idle"
    b.spy.refuse = None
    b.rc.start(tagged())  # the control is free again
    b.rc.wait(WAIT)
    b.settled()


# 3. not safe


def test_a_run_that_could_not_be_made_safe_reaches_the_view_and_the_bench(
    control, monkeypatch
):
    b = control()
    real = Runner._ask_safe

    def ask_safe(self, run, name):
        if name == "n":
            raise runner_module.RemoteError("Broken", "the output cannot be zeroed")
        return real(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", ask_safe)
    b.rc.start(long_run())
    b.rig.wait_until(lambda v: b.rig.role("drain").output == 0.1, what="drain up")
    assert b.rc.stop()
    result = b.rc.wait(WAIT)
    monkeypatch.undo()
    assert result.safe is False and result.not_safe
    until(lambda: b.order[-1:] == ["runner closed"], "the ending")
    view = b.rc.view()
    assert view.safe is False and view.not_safe == result.not_safe
    assert b.spy.given == [result]
    bench = b.rig.view()
    assert not bench.lent
    assert [(e.role, e.reason) for e in bench.zero.not_safe] == [("drain", "lost")]


# 4. keep awake and sleep


def lines_of(folder):
    return [line["message"] for line in record.read_log(folder / record.LOG)]


def test_a_pc_that_cannot_be_held_awake_is_said_and_the_run_goes_on(control):
    b = control(why="systemd-inhibit not found on this PC")
    b.rc.start(tagged())
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE
    b.settled(held=False)
    sentence = "Could not keep this PC awake: systemd-inhibit not found on this PC"
    assert b.rc.view().awake == sentence
    warned = [line for _, line in b.logs if line["level"] == "warning"]
    assert [line["text"] for line in warned] == [sentence]
    assert warned[0]["source"] == "core"
    assert lines_of(result.folder).count(sentence) == 1


def test_a_hold_lost_in_the_middle_is_said_and_the_run_goes_on(control):
    b = control()
    b.rc.start(long_run())
    b.voltage()
    assert b.rc.view().awake is None
    b.awake.on_lost("the helper ended")
    b.wait_log("the helper ended")
    view = b.rc.view()
    assert "the helper ended" in view.awake and view.state in ("running", "paused")
    assert b.rc.stop()
    result = b.rc.wait(WAIT)
    assert result.state is RunState.ABORTED and result.safe
    b.settled()
    assert sum("the helper ended" in line for line in lines_of(result.folder)) == 1


def test_a_sleep_is_one_warning_line_in_the_run_and_changes_nothing(control):
    b = control(watch=Watch(None, 720.0))
    b.rc.start(long_run())
    b.wait_log("This PC slept for 12 min during this run")
    assert b.rc.view().state == "running" and b.rc.view().awake is None
    assert b.rc.stop()
    result = b.rc.wait(WAIT)
    assert result.state is RunState.ABORTED
    b.settled()
    mine = [m for m in lines_of(result.folder) if "slept" in m]
    assert mine == ["This PC slept for 12 min during this run"]


# 5. notes


def test_notes_are_changed_during_a_run_and_after_it(control):
    b = control()
    request = tagged(**LONG)
    b.rc.start(request)
    b.voltage()
    folder = b.rc.view().folder
    b.rc.set_notes("while it ran")
    assert read_json(folder / "run.json")["notes"] == "while it ran"
    assert b.rc.view().request.notes == "while it ran"
    assert b.rc.stop()
    b.rc.wait(WAIT)
    b.settled()
    assert read_json(folder / "run.json")["notes"] == "while it ran"
    b.rc.set_notes("after")  # a small thread writes it: the call does not wait
    assert b.rc.view().request.notes == "after"
    until(
        lambda: read_json(folder / "run.json")["notes"] == "after",
        "the notes on disk",
    )
    assert read_json(folder / "run.json")["state"] == "aborted"


def test_notes_with_no_run_are_refused(control):
    b = control()
    with pytest.raises(ValueError):
        b.rc.set_notes("nothing to attach to")


# 6. check is what start enforces


def run_to_the_end(b, request):
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    b.settled()
    return result


@pytest.mark.parametrize(
    "request_, problem",
    [
        (tagged(), None),
        (tagged(stop="2,0", step="0.5"), None),
        (tagged(step="0"), "step"),
        (tagged(step="abc"), "step"),
        (tagged(drain_v="5"), "drain_v"),
        (tagged(stop=""), "stop"),
        (tagged(colour="red"), "colour"),
    ],
    ids=lambda x: x if isinstance(x, str) else None,
)
def test_check_and_start_agree_on_the_parameters(control, request_, problem):
    b = control()
    converted, problems, blockers = b.rc.check(request_)
    assert blockers == ()
    if problem is None:
        assert problems == {} and converted["stop"] in (1.0, 2.0)
        result = run_to_the_end(b, request_)
        assert result.state is RunState.DONE
        return
    assert set(problems) == {problem}
    with pytest.raises(RunRefused) as caught:
        b.rc.start(request_)
    assert dict(caught.value.problems) == dict(problems)
    assert b.spy.loans == [] and b.awake.calls == [] and b.rc.view().state == "idle"


def test_an_unknown_experiment_is_a_blocker(control):
    b = control()
    request = Request("scenarios:scenarios:nothing", {})
    converted, problems, blockers = b.rc.check(request)
    assert [x.code for x in blockers] == ["unknown-experiment"]
    with pytest.raises(RunRefused):
        b.rc.start(request)
    assert b.rc.folder_name(request) == ""
    assert b.spy.loans == []


def refused_codes(b, request, *codes):
    converted, problems, blockers = b.rc.check(request)
    assert problems == {} and blockers
    assert {x.code for x in blockers} & set(codes), blockers
    with pytest.raises(RunRefused) as caught:
        b.rc.start(request)
    assert caught.value.blockers == blockers
    assert b.spy.loans == [] and b.spy.given == [] and b.awake.calls == []
    assert b.rc.view().state == "idle" and b.rc.view().safe is None


def test_a_missing_role_refuses_the_start(make_rig, tmp_path, control):
    rig = bench_rig(
        make_rig,
        tmp_path,
        names=("m",),
        roles=project(gate=("m:a", SLOW)),
    )
    refused_codes(control(rig), tagged(), "missing-role")


def test_an_instrument_that_is_not_connected_refuses_the_start(
    make_rig, tmp_path, control
):
    roles = project(gate=("m:a", SLOW), drain=("n:a", SLOW))
    rig = bench_rig(make_rig, tmp_path, names=("m", "n"), roles=roles)
    rig.live.disconnect("n")
    rig.wait_until(lambda v: rig.instrument_view("n").state != "connected")
    refused_codes(control(rig), tagged(), "not-connected")


def test_a_role_without_limits_refuses_the_start_until_it_is_accepted(
    make_rig, tmp_path, control
):
    roles = project(gate=("m:a", SLOW), drain="m:b")
    rig = bench_rig(make_rig, tmp_path, names=("m",), roles=roles)
    b = control(rig)
    refused_codes(b, tagged(), "no-limits", "limits-incomplete")
    rig.live.warn("drain")
    rig.now += 11.0
    rig.wait_until(lambda v: rig.role("drain").warning_remaining == 0.0)
    rig.live.accept("drain")
    rig.wait_until(lambda v: rig.role("drain").accepted, what="the acceptance")
    assert b.rc.check(tagged())[2] == ()
    result = run_to_the_end(b, tagged())
    assert result.state is RunState.DONE
    assert b.rc.view().no_limits == ("drain",)
    assert read_json(result.folder / "run.json")["source"]["bench"]["no_limits"][
        "instruments"
    ]


def test_an_output_that_is_not_zero_refuses_the_start(make_rig, tmp_path, control):
    rig = two_rig(make_rig, tmp_path)
    rig.live.set("gate", "2")
    rig.wait_until(
        lambda v: rig.role("gate").output == 2.0 and rig.role("gate").walk is None,
        what="the output at 2 V",
    )
    refused_codes(control(rig), tagged(), "output-not-zero")


def test_a_second_start_while_a_run_goes_is_refused_and_check_says_why(control):
    b = control()
    b.rc.start(long_run())
    assert "run-active" in [x.code for x in b.rc.check(tagged())[2]]
    with pytest.raises(RunRefused) as caught:
        b.rc.start(tagged())
    assert [x.code for x in caught.value.blockers][0] == "run-active"
    assert len(b.spy.loans) == 1 and len(b.awake.calls) == 1
    assert b.rc.stop()
    b.rc.wait(WAIT)
    b.settled()


# 7. closing


def test_close_during_a_run_ends_it_safely_and_is_idempotent(control):
    b = control()
    b.rc.start(long_run())
    b.voltage()
    b.rc.close()
    b.rc.close()
    result = b.rc.wait(0)
    assert result.state is RunState.ABORTED and result.safe
    b.settled()
    with pytest.raises(RunRefused):
        b.rc.start(tagged())
    assert len(b.spy.loans) == 1


def test_abandon_kills_the_experiment_then_reclaims_while_the_runner_hangs(
    control, token, monkeypatch
):
    """The loan is truly out while the run hangs (the experiment ignores Stop and the
    grace is long); `close` neither ends it nor reclaims; `abandon` kills the experiment
    process first and only then reclaims."""
    b = control()
    b.rc._settings = RunSettings(env=support.ENV, stop_grace=60.0)
    hang, real_safe = threading.Event(), Runner._ask_safe

    def ask_safe(self, run, name):
        assert hang.wait(WAIT)  # the ending cannot get the loan back by itself
        return real_safe(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", ask_safe)
    b.rc.start(Request(ref("ignores_stop"), {}))
    b.wait_view(lambda v: v.points >= 1, "the first point")
    runner = b.rc._go.runner
    drivers = b.rig.live.pids()
    experiment = [p for p in runner.worker_pids() if p not in drivers]
    assert len(experiment) == 1 and support.alive(experiment[0])
    alive_at_reclaim = []
    real = b.spy.reclaim

    def reclaim(reason=""):
        alive_at_reclaim.append(support.alive(experiment[0]))
        return real(reason)

    b.spy.reclaim = reclaim
    assert b.rc.close(0.3) is False  # it does not end: nothing is reclaimed
    assert b.rc.view().busy and b.rig.view().lent and b.spy.reclaims == []
    assert support.alive(experiment[0])
    assert b.rc.abandon("The run would not end.") is True
    assert alive_at_reclaim == [False]  # the worker was gone before the reclaim
    assert b.spy.reclaims == ["The run would not end."]
    assert not b.rig.view().lent
    view = b.rc.view()
    assert (view.state, view.safe, view.busy) == ("failed", False, False)
    assert view.not_safe and view.error
    assert [h.released for h in b.awake.holds] == [1]
    assert b.rc.close(WAIT) is True  # nothing left to wait for
    until(lambda: not support.alive(experiment[0]), "the experiment to be gone")
    assert drivers == b.rig.live.pids()  # the bench's drivers were not touched
    hang.set()  # the runner's own ending goes on, and finds nothing left to do


def test_an_abandon_does_not_log_a_grace_that_never_ran_out(control):
    b = control()
    b.rc._settings = RunSettings(env=support.ENV, stop_grace=60.0)
    b.rc.start(Request(ref("ignores_stop"), {}))
    b.wait_view(lambda v: v.points >= 1, "the first point")
    assert b.rc.abandon("no") is True
    assert b.rc.close(WAIT) is True
    assert not [line for _, line in b.logs if line.get("key") == "stop-overdue"]


def test_abandon_that_cannot_confirm_the_kill_reclaims_nothing(control, monkeypatch):
    b = control()
    b.rc._settings = RunSettings(env=support.ENV, stop_grace=60.0)
    b.rc.start(Request(ref("ignores_stop"), {}))
    b.wait_view(lambda v: v.points >= 1, "the first point")
    real = Runner.kill_experiment
    monkeypatch.setattr(Runner, "kill_experiment", lambda self: False)
    assert b.rc.abandon("no") is False
    assert b.spy.reclaims == [] and b.rig.view().lent and b.rc.view().busy
    monkeypatch.setattr(Runner, "kill_experiment", real)
    assert b.rc.abandon("now") is True and not b.rig.view().lent


def _hanging_run(control, monkeypatch):
    """A run whose experiment ignores Stop and whose ending cannot get the loan back."""
    b = control()
    b.rc._settings = RunSettings(env=support.ENV, stop_grace=60.0)
    hang, real_safe = threading.Event(), Runner._ask_safe

    def ask_safe(self, run, name):
        assert hang.wait(WAIT)
        return real_safe(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", ask_safe)
    b.rc.start(Request(ref("ignores_stop"), {}))
    b.wait_view(lambda v: v.points >= 1, "the first point")
    return b, hang


def test_a_forced_abandon_reclaims_even_when_the_kill_cannot_be_confirmed(
    control, monkeypatch
):
    b, hang = _hanging_run(control, monkeypatch)
    told = []
    b.rc.on_ended(told.append)
    runner = b.rc._go.runner
    drivers = b.rig.live.pids()
    (experiment,) = [p for p in runner.worker_pids() if p not in drivers]
    assert b.rc.left_behind().workers == ()  # nothing yet
    real = Runner.kill_experiment
    monkeypatch.setattr(Runner, "kill_experiment", lambda self: False)
    assert b.rc.abandon("no") is False  # the plain one waits for the confirmation
    assert b.spy.reclaims == [] and b.rc.view().busy
    assert b.rc.abandon("The user left anyway.", force=True) is True
    assert b.spy.reclaims == ["The user left anyway."] and not b.rig.view().lent
    view = b.rc.view()
    assert (view.state, view.safe, view.busy) == ("failed", False, False)
    assert view.not_safe and view.error
    assert len(told) == 1 and told[0].safe is False
    left = b.rc.left_behind()  # what the window tells: the worker alive, what was lent
    assert left.workers == (experiment,) and left.instruments
    assert all(isinstance(name, str) for name in left.instruments)
    assert left.not_safe == tuple(view.not_safe)
    monkeypatch.setattr(Runner, "kill_experiment", real)
    assert real(b.rc._go.runner)  # the worker the abandon left alive: the bench's close
    hang.set()
    b.rc.close(WAIT)
    assert len(told) == 1


def test_a_forced_abandon_does_not_wait_for_a_kill_that_never_returns(
    control, monkeypatch
):
    b, hang = _hanging_run(control, monkeypatch)
    stuck, real = threading.Event(), Runner.kill_experiment
    monkeypatch.setattr(Runner, "kill_experiment", lambda self: stuck.wait(WAIT))
    monkeypatch.setattr(runcontrol, "_FORCE_WAIT", 0.3)
    started = time.monotonic()
    assert b.rc.abandon("left", force=True) is True
    assert time.monotonic() - started < 5.0  # not the kill's own 30 s
    assert b.spy.reclaims == ["left"] and not b.rig.view().lent
    assert b.rc.view().state == "failed" and b.rc.view().safe is False
    stuck.set()
    assert real(b.rc._go.runner)
    hang.set()
    b.rc.close(WAIT)


def test_a_forced_abandon_whose_kill_comes_late_leaves_no_thread_waiting_for_the_run(
    control, monkeypatch
):
    """The loan is reclaimed before the experiment's process dies: the model has left the
    run's phases by then, hears no end of the body and never claims the ending, so the
    runner's run is never finished. The thread that waits for it must not wait for ever."""
    b, hang = _hanging_run(control, monkeypatch)
    finisher = b.rc._go.finisher
    assert finisher is not None and finisher.is_alive()
    parked, real_overdue = threading.Event(), Runner._kill_overdue
    monkeypatch.setattr(
        Runner,
        "_kill_overdue",
        lambda self, run: (parked.wait(WAIT), real_overdue(self, run)),
    )
    stuck, real = threading.Event(), Runner.kill_experiment
    monkeypatch.setattr(Runner, "kill_experiment", lambda self: stuck.wait(WAIT))
    monkeypatch.setattr(runcontrol, "_FORCE_WAIT", 0.3)
    assert b.rc.abandon("left", force=True) is True
    assert b.spy.reclaims == ["left"] and not b.rig.view().lent  # before the kill
    runner = b.rc._go.runner
    parked.set()  # now the process dies, with the model past listening
    stuck.set()
    finisher.join(WAIT)
    alive = finisher.is_alive()
    assert real(runner)
    hang.set()
    b.rc.close(WAIT)
    assert not alive, "the finisher still waits for a run that nobody will finish"


def test_a_start_after_the_close_is_refused_with_the_code_closed(control):
    """The refusal is structured: a code the window turns into words, not a sentence."""
    b = control()
    b.rc.close()
    with pytest.raises(RunRefused) as caught:
        b.rc.start(Request(ref("ignores_stop"), {}))
    assert [x.code for x in caught.value.blockers] == ["closed"]
    assert b.spy.loans == []


# 8. the runner's two additions, with no run going


def test_a_runner_without_a_run_refuses_notes_and_log_lines_and_a_bad_level():
    from nanoapp_core.bench import Bench

    with Runner(
        FOLDERS, Bench({}, {}), settings=RunSettings(env=support.ENV)
    ) as runner:
        with pytest.raises(Refused):
            runner.set_notes("nothing going")
        with pytest.raises(Refused):
            runner.log("nothing going")
        with pytest.raises(ValueError):
            runner.log("bad", level="loud")
