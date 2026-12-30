"""One run, controlled: `RunControl` on a live instruments over file meters, with real workers.

Every ending owes the same: the loan back exactly once with the run's result, the PC
released exactly once, the runner closed (in that order), the instruments reading again, and a
view that tells the truth. The keep-awake and the sleep watch are fakes; the clock is a
variable the tests move.
"""

import os
import threading
from dataclasses import replace

import pytest

from nanoapp_core import record
from nanoapp_core import runner as runner_module
from nanoapp_core.store import read_json
from nanoapp_core.errors import Refused, RunRefused, StoppedBeforeStart
from nanoapp_core.instruments import Instruments
from nanoapp_core.runcontrol import Request
from nanoapp_core.runstate import RunState
from nanoapp_core.runner import Runner, RunSettings

from core_support import filemeter
from core_support import live as support
from core_support.crashes import LONG
from core_support.lend import until
from core_support.lend_run import two_rig
from core_support.live import FOLDERS, WAIT
from core_support.runner import exp, linux_only

from core_support.runcontrol_rig import long_run, tagged
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import RunEnd

pytestmark = pytest.mark.usefixtures("short_waits")


# what stands in for the outside


# 1. a whole run


def test_on_log_gets_every_line_of_the_saved_log_state_changes_too(control):
    b = control()
    run = b.rc.start(Request(exp("prints"), {}))
    b.rc.wait(WAIT)
    b.settled()
    told = [(line["level"], line["text"]) for r, line in b.logs if r == run]
    saved = record.read_log(b.rc.view().folder / record.LOG)
    assert told == [(line["level"], line["message"]) for line in saved]
    assert ("info", "State: starting") in told and ("info", "State: done") in told
    assert ("info", "hello from the experiment") in told


def test_the_outputs_brought_to_zero_are_in_the_saved_log_and_told_to_on_log(control):
    b = control()
    run = b.rc.start(Request(exp("prints"), {}))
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


def test_a_simulated_instrument_is_in_the_view(control):
    b = control()
    b.spy.simulated = frozenset({"m"})
    b.rc.start(tagged())
    assert b.rc.view().simulated
    b.rc.wait(WAIT)
    b.settled()
    assert b.rc.view().simulated


# 2. every ending


def end_done(b):
    b.rc.start(Request(exp("sweep"), {"stop": 1.0, "step": 0.5}))
    return RunState.DONE


def end_stop(b):
    b.rc.start(long_run())
    b.voltage()
    assert b.rc.stop()
    return RunState.STOPPED


def end_stop_paused(b):
    b.rc.start(long_run())
    b.voltage()
    b.rc.pause()
    b.wait_view(lambda v: v.state == "paused", "paused")
    assert b.rc.stop()
    return RunState.STOPPED


def end_raises(b):
    b.rc.start(Request(exp("divides"), {}))
    return RunState.FAILED


def end_close(b):
    b.rc.start(long_run())
    b.voltage()
    b.rc.close()
    return RunState.STOPPED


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


# 3. not safe


def test_a_run_that_could_not_be_made_safe_reaches_the_view_and_the_instruments(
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
    instruments = b.rig.view()
    assert not instruments.lent
    assert [(e.role, e.reason) for e in instruments.zero.not_safe] == [
        ("n:a", Problem("lost"))
    ]


# 4. keep awake and sleep


# 5. notes


def test_notes_are_changed_during_a_run_only(control):
    b = control()
    request = tagged(**LONG)
    b.rc.start(request)
    b.voltage()
    folder = b.rc.view().folder
    with pytest.raises(Refused, match="no run is active"):  # another run's
        b.rc.set_notes(folder.with_name("before"), "not this one's")
    b.rc.set_notes(folder, "while it ran")
    assert read_json(folder / "run.json")["notes"] == "while it ran"
    assert b.rc.view().request.notes == "while it ran"
    assert b.rc.stop()
    b.rc.wait(WAIT)
    b.settled()
    assert read_json(folder / "run.json")["notes"] == "while it ran"
    with pytest.raises(Refused, match="no run is active"):  # its record is on the disk
        b.rc.set_notes(folder, "after")
    assert b.rc.view().request.notes == "while it ran"


def test_the_last_run_is_followed_to_the_folder_it_was_moved_to(control, tmp_path):
    b = control()
    b.rc.start(tagged())
    b.rc.wait(WAIT)
    b.settled()
    old = b.rc.view().folder
    new = old.with_name("named-in-runs")
    b.rc.follow(tmp_path / "another-run", tmp_path / "elsewhere")
    assert b.rc.view().folder == old
    old.rename(new)
    b.rc.follow(old, new)
    assert b.rc.view().folder == new


# 6. check is what start enforces


def refused_codes(b, request, *codes):
    converted, problems, blockers = b.rc.check(request)
    assert problems == {} and blockers
    assert {x.code for x in blockers} & set(codes), blockers
    with pytest.raises(RunRefused) as caught:
        b.rc.start(request)
    assert caught.value.blockers == blockers
    assert b.spy.lent == [] and b.spy.given == [] and b.awake.calls == []
    assert b.rc.view().state == "idle" and b.rc.view().safe is None


def test_an_output_that_is_not_zero_refuses_the_start(make_rig, tmp_path, control):
    rig = two_rig(make_rig, tmp_path)
    rig.live.walks.set("gate", "2")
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
    assert len(b.spy.lent) == 1 and len(b.awake.calls) == 1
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
    assert result.state is RunState.STOPPED and result.safe
    b.settled()
    with pytest.raises(RunRefused):
        b.rc.start(tagged())
    assert len(b.spy.lent) == 1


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
    b.rc.start(Request(exp("ignores_stop"), {}))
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
    assert drivers == b.rig.live.pids()  # the instruments' drivers were not touched
    hang.set()  # the runner's own ending goes on, and finds nothing left to do


def test_abandon_that_cannot_confirm_the_kill_reclaims_nothing(control, monkeypatch):
    b = control()
    b.rc._settings = RunSettings(env=support.ENV, stop_grace=60.0)
    b.rc.start(Request(exp("ignores_stop"), {}))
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
    b.rc.start(Request(exp("ignores_stop"), {}))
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
    assert real(
        b.rc._go.runner
    )  # the worker the abandon left alive: the instruments' close
    hang.set()
    b.rc.close(WAIT)
    assert len(told) == 1


def test_a_start_after_the_close_is_refused_with_the_code_closed(control):
    """The refusal is structured: a code the window turns into words, not a sentence."""
    b = control()
    b.rc.close()
    with pytest.raises(RunRefused) as caught:
        b.rc.start(Request(exp("ignores_stop"), {}))
    assert [x.code for x in caught.value.blockers] == ["project-closing"]
    assert b.spy.lent == []


# 8. the runner's two additions, with no run going


def test_a_runner_without_a_run_refuses_notes_and_log_lines_and_a_bad_level():
    from nanoapp_core.instrument_files import InstrumentSet

    with Runner(
        FOLDERS, InstrumentSet({}, {}), settings=RunSettings(env=support.ENV)
    ) as runner:
        with pytest.raises(Refused):
            runner.set_notes("nothing going")
        with pytest.raises(Refused):
            runner.log("nothing going")
        with pytest.raises(ValueError):
            runner.log("bad", level="loud")


@pytest.mark.parametrize("field", ["name", "sample"])
def test_a_name_or_sample_too_long_blocks_the_start(control, field):
    b = control()
    said = [
        [p.code for p in b.rc.check(replace(tagged(), **{field: "x" * n}))[2]]
        for n in (80, 81)
    ]
    assert said == [[], ["bad-details"]]


@pytest.mark.parametrize("readable", [True, False])
def test_after_an_abandon_a_zero_reads_the_outputs_back(control, monkeypatch, readable):
    b, hang = _hanging_run(control, monkeypatch)
    assert b.rc.abandon("The run would not end.") is True
    assert b.rig.view().zero.not_safe  # not known, until something reads them
    meters = [b.rig.tmp_path / name for name in ("m", "n")]
    for meter in meters:
        support.filemeter.set_flags(meter, fail=[] if readable else ["measure_voltage"])
    b.rig.live.zeroing.zero()
    view = b.rig.wait_until(lambda v: v.zero.state != "running", what="zero")
    assert bool(view.zero.not_safe) is not readable, view.zero.not_safe
    for meter in meters:
        support.filemeter.set_flags(meter)
    hang.set()


def test_an_abandoned_run_is_ended_in_each_driver_whatever_the_others_do(
    control, monkeypatch, caplog
):
    b, hang = _hanging_run(control, monkeypatch)
    never, runners = threading.Event(), []
    real, end = Instruments.ask, Runner.end_driver_runs

    def ask(self, name, message, **more):
        run = isinstance(message, RunEnd) and not message.run.startswith("instruments-")
        if run and name == "m":
            never.wait(WAIT)
        return real(self, name, message, **more)

    monkeypatch.setattr(Instruments, "ask", ask)
    monkeypatch.setattr(
        Runner, "end_driver_runs", lambda self: (runners.append(self), end(self))
    )
    assert b.rc.abandon("x") is True
    b.rig.live.zeroing.zero()
    view = b.rig.wait_until(lambda v: v.zero.state != "running", what="zero")
    assert "n:a" not in [n.role for n in view.zero.not_safe]  # only m's driver hangs
    never.set()
    caplog.clear()
    end(runners[0])  # every run has ended by now: nothing to report
    assert "run.end" not in caplog.text
    hang.set()
