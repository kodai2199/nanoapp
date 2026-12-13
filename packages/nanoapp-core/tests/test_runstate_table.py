"""The run model's table: every (phase, event) pair is a row or a declared refusal or ignore.

The pairs are generated from the `Phase` enum and the event classes, so an event added without its
rows (or a phase without a declaration) fails here. Seeded random walks hold the invariants of the
model: one live run, no `Finish` without a claim, the stop latch never lost, any suffix of the
ending's events reaches IDLE. The last tests are one row per phase of `test_stop_phases.py`.
"""

from __future__ import annotations

import dataclasses
import random

import pytest
from nanoapp_sdk.problem import Problem
from nanoapp_core.problems import sentence
from nanoapp_core import runstate as rs
from nanoapp_core.runstate import (
    FINAL,
    IGNORE,
    REFUSE,
    ROW,
    RULES,
    Denied,
    Machine,
    Phase,
    Reply,
    RunResult,
    RunState,
    transition,
)

TICKET = object()
RESULT = RunResult("r1", RunState.DONE, None, None, True, ())


def all_events() -> list[type]:
    found, todo = [], list(rs.Event.__subclasses__())
    while todo:
        cls = todo.pop()
        found.append(cls)
        todo.extend(cls.__subclasses__())
    return sorted(found, key=lambda cls: cls.__name__)


EVENTS = all_events()

# one sample of each event class, naming run r1; `ticketed` adds a ticket where the class has one
SAMPLES = {
    rs.StartRequested: lambda: rs.StartRequested(),
    rs.Reached: lambda: rs.Reached("r2"),
    rs.StartFailed: lambda: rs.StartFailed(None, "failed", "boom", False),
    rs.StartOver: lambda: rs.StartOver(),
    rs.StartEntered: lambda: rs.StartEntered(),
    rs.WorkerSpawned: lambda: rs.WorkerSpawned("r1"),
    rs.WorkerUp: lambda: rs.WorkerUp("r1"),
    rs.StopRequested: lambda: rs.StopRequested(),
    rs.PauseRequested: lambda: rs.PauseRequested(),
    rs.ResumeRequested: lambda: rs.ResumeRequested(),
    rs.CallRouted: lambda: rs.CallRouted("r1", "smu"),
    rs.CloseRequested: lambda: rs.CloseRequested(),
    rs.AbandonRequested: lambda: rs.AbandonRequested(),
    rs.Reclaimed: lambda: rs.Reclaimed(),
    rs.Wait: lambda: rs.Wait(rs.Cond.FINISHED),
    rs.WorkerReportedEnd: lambda: rs.WorkerReportedEnd("r1", "done"),
    rs.WorkerExited: lambda: rs.WorkerExited("r1", 1, "died"),
    rs.GraceOver: lambda: rs.GraceOver("r1"),
    rs.InstrumentLost: lambda: rs.InstrumentLost("r1", "gone"),
    rs.Observed: lambda: rs.Observed("r1", "points", 3),
    rs.BodyEnded: lambda: rs.BodyEnded("r1", "done"),
    rs.MadeSafe: lambda: rs.MadeSafe("r1"),
    rs.RecordClosed: lambda: rs.RecordClosed("r1"),
    rs.Ended: lambda: rs.Ended("r1", RESULT),
    rs.LoanBack: lambda: rs.LoanBack("r1"),
    rs.Exported: lambda: rs.Exported("r1"),
    rs.ListenersDone: lambda: rs.ListenersDone("r1"),
    rs.Contended: lambda: rs.Contended(),
    rs.GaveUp: lambda: rs.GaveUp(),
    rs.ControlBegan: lambda: rs.ControlBegan(rs.Shown(title="x")),
    rs.Annotated: lambda: rs.Annotated({"busy": True}),
    rs.Unshown: lambda: rs.Unshown(),
    rs.QAdd: lambda: rs.QAdd("exp"),
    rs.QAddMany: lambda: rs.QAddMany((("exp", None), ("exp", None)), True),
    rs.QAddHold: lambda: rs.QAddHold(99),
    rs.QRemove: lambda: rs.QRemove(99),
    rs.QMove: lambda: rs.QMove(99, 1),
    rs.QTake: lambda: rs.QTake(99),
    rs.QClear: lambda: rs.QClear(),
    rs.QHoldAfter: lambda: rs.QHoldAfter(True),
    rs.QRun: lambda: rs.QRun(),
    rs.QProceed: lambda: rs.QProceed(),
    rs.QStop: lambda: rs.QStop(),
    rs.QClose: lambda: rs.QClose(),
    rs.QFreed: lambda: rs.QFreed(),
    rs.QSettle: lambda: rs.QSettle(),
    rs.EntryOutcome: lambda: rs.EntryOutcome(99, "started"),
}


def sample(cls: type, *, ticket: bool = False):
    event = SAMPLES[cls]()
    if ticket and any(f.name == "ticket" for f in dataclasses.fields(event)):
        event = dataclasses.replace(event, ticket=TICKET)
    return event


def apply(machine: Machine, *events):
    """Apply events in order; the final machine and every effect."""
    effects = []
    for event in events:
        machine, more = transition(machine, event)
        effects.extend(more)
    return machine, effects


def in_phase(phase: Phase) -> Machine:
    """A machine in `phase`, the run being r1 (IDLE: after r1 ended)."""
    start = (rs.StartRequested(), rs.Reached("r1"))
    ending = (rs.BodyEnded("r1", "done"), rs.MadeSafe("r1"))
    steps = {
        Phase.IDLE: (
            rs.StartRequested(),
            rs.Reached("r1"),
            rs.WorkerUp("r1"),
            rs.StartOver(),
        )
        + ending
        + (rs.RecordClosed("r1"),),
        Phase.CHECKING: (rs.StartRequested(),),
        Phase.STARTING: start,
        Phase.RUNNING: start + (rs.WorkerUp("r1"),),
        Phase.PAUSED: start + (rs.WorkerUp("r1"), rs.PauseRequested()),
        Phase.STOPPING: start + (rs.StopRequested(),),
        Phase.MAKING_SAFE: start + (rs.WorkerUp("r1"), rs.BodyEnded("r1", "done")),
        Phase.RELEASING: start
        + (rs.WorkerUp("r1"),)
        + ending
        + (rs.RecordClosed("r1", steps=rs.RELEASE_STEPS),),
    }
    machine, _ = apply(rs.Machine(), *steps[phase])
    assert machine.slot.phase is phase
    return machine


# --- the table ---------------------------------------------------------------------------------


def test_every_event_class_has_rules_a_handler_and_a_sample():
    assert set(RULES) == set(EVENTS), "an event without rows (or rows without an event)"
    assert set(rs._HANDLERS) == set(EVENTS)
    assert set(SAMPLES) == set(EVENTS)


@pytest.mark.parametrize("cls", EVENTS, ids=lambda cls: cls.__name__)
def test_every_phase_is_declared_for_every_event(cls):
    assert set(RULES[cls]) == set(Phase)
    assert set(RULES[cls].values()) <= {ROW, REFUSE, IGNORE}


@pytest.mark.parametrize("phase", list(Phase), ids=lambda phase: phase.name)
@pytest.mark.parametrize("cls", EVENTS, ids=lambda cls: cls.__name__)
def test_every_pair_is_a_row_a_refusal_or_an_ignore(cls, phase):
    declared = RULES[cls][phase]
    machine = in_phase(phase)
    answered, effects = transition(machine, sample(cls, ticket=True))
    replies = [e for e in effects if isinstance(e, Reply)]
    if declared == IGNORE:
        assert answered == machine, "an ignored event changed the state"
        assert [e for e in effects if not isinstance(e, Reply)] == []
        assert not any(isinstance(r.value, Denied) for r in replies)
    elif declared == REFUSE:
        slot = answered.slot
        # a refusal of a start asks for the slot to be handed over when it is freed
        assert dataclasses.replace(slot, contended=False) == dataclasses.replace(
            machine.slot, contended=False
        )
        assert answered.queue == machine.queue
        assert [e for e in effects if not isinstance(e, Reply)] == []
        assert replies and all(isinstance(r.value, Denied) for r in replies)
        assert all(r.value.problem.code and sentence(r.value.problem) for r in replies)
    else:
        assert declared == ROW


@pytest.mark.parametrize("cls", EVENTS, ids=lambda cls: cls.__name__)
def test_an_event_without_a_ticket_never_replies(cls):
    for phase in Phase:
        _, effects = transition(in_phase(phase), sample(cls))
        assert not [e for e in effects if isinstance(e, Reply)]


def test_a_refusal_has_a_stable_code_and_the_old_sentence():
    idle = in_phase(Phase.IDLE)
    machine, effects = transition(idle, rs.StartRequested(ticket=TICKET))
    assert machine.slot.phase is Phase.CHECKING and effects == (Reply(TICKET, True),)
    _, effects = transition(machine, rs.StartRequested(ticket=TICKET))
    assert effects == (Reply(TICKET, Denied(Problem("run-active"))),)
    _, effects = transition(
        in_phase(Phase.MAKING_SAFE), rs.StartRequested(ticket=TICKET)
    )
    assert effects[0].value.problem.code == "ending"
    _, effects = transition(idle, rs.PauseRequested(TICKET))
    assert effects[0].value == Denied(Problem("no-run", {"action": "pause"}))
    closed, _ = transition(idle, rs.CloseRequested())
    _, effects = transition(closed, rs.StartRequested(ticket=TICKET))
    assert effects == (Reply(TICKET, Denied(Problem("project-closing"))),)


# --- random walks ------------------------------------------------------------------------------


def pool(rng: random.Random, machine: Machine, serial: int) -> rs.Event:
    """An event that may or may not make sense now: the model must hold either way."""
    slot = machine.slot
    run = slot.run.id if slot.run is not None and rng.random() < 0.9 else "stale"
    nxt = f"w{serial}"
    ids = [item.id for item in machine.queue.items] or [1]
    feeding = machine.queue.feeding
    kinds = ["started", "busy", "dropped", "stopped", "refused", "held"]
    makers = [
        lambda: rs.StartRequested(rng.random() < 0.3, TICKET),
        lambda: rs.Reached(nxt, TICKET),
        lambda: rs.StartFailed(
            run,
            rng.choice(["stopped", "failed", "interrupted"]),
            "x",
            rng.random() < 0.6,
        ),
        lambda: rs.StartOver(rng.random() < 0.5),
        lambda: rs.WorkerSpawned(run),
        lambda: rs.WorkerUp(run, TICKET),
        lambda: rs.StopRequested(TICKET),
        lambda: rs.PauseRequested(TICKET),
        lambda: rs.ResumeRequested(TICKET),
        lambda: rs.CallRouted(run, rng.choice(["smu", "psu"]), TICKET),
        lambda: rs.AbandonRequested(rng.random() < 0.5, TICKET),
        lambda: rs.Reclaimed(("smu: output on",) if rng.random() < 0.5 else ()),
        lambda: rs.Wait(rng.choice(list(rs.Cond)), TICKET),
        lambda: rs.WorkerReportedEnd(
            run,
            rng.choice(["done", "stopped", "failed", "odd"]),
            None,
            None,
            rng.random() < 0.9,
        ),
        lambda: rs.WorkerExited(run, 1, "died"),
        lambda: rs.GraceOver(run),
        lambda: rs.InstrumentLost(run, "gone"),
        lambda: rs.Observed(
            run, rng.choice(["points", "progress", "folder", "layout"]), (1, 2)
        ),
        lambda: rs.BodyEnded(
            run, rng.choice(["done", "stopped", "failed", "crashed"]), None, TICKET
        ),
        lambda: rs.MadeSafe(run, rng.choice([(), ("smu: output on",)]), TICKET),
        lambda: rs.RecordClosed(run, steps=rng.choice([(), rs.RELEASE_STEPS])),
        lambda: rs.Ended(run, RESULT),
        lambda: rs.LoanBack(run),
        lambda: rs.Exported(run),
        lambda: rs.ListenersDone(run),
        lambda: rs.QAdd("exp", TICKET),
        lambda: rs.QAddMany((("exp", None), ("exp", None)), rng.random() < 0.5, TICKET),
        lambda: rs.QFreed(TICKET),
        lambda: rs.QSettle(TICKET),
        lambda: rs.QAddHold(rng.choice(ids), TICKET),
        lambda: rs.QRemove(rng.choice(ids), TICKET),
        lambda: rs.QMove(rng.choice(ids), rng.choice([-1, 0, 1]), TICKET),
        lambda: rs.QTake(rng.choice(ids), TICKET),
        lambda: rs.QClear(),
        lambda: rs.QHoldAfter(rng.random() < 0.5),
        lambda: rs.QRun(),
        lambda: rs.QProceed(),
        lambda: rs.QStop(TICKET),
        lambda: rs.EntryOutcome(
            feeding.id if feeding is not None else 99, rng.choice(kinds), ()
        ),
    ]
    if rng.random() < 0.004:
        return rs.CloseRequested(rng.random() < 0.5, TICKET)
    if rng.random() < 0.004:
        return rs.QClose()
    if (
        rng.random() < 0.6
    ):  # mostly the life of a run, so the walks get past the first phases
        life = [m for m in makers if LIFE & set(m.__code__.co_names)]
        return rng.choice(life)()
    return rng.choice(makers)()


LIFE = {
    "StartRequested",
    "Reached",
    "StartOver",
    "WorkerUp",
    "StopRequested",
    "PauseRequested",
    "ResumeRequested",
    "BodyEnded",
    "MadeSafe",
    "RecordClosed",
    "WorkerExited",
    "WorkerReportedEnd",
    "LoanBack",
    "Exported",
    "ListenersDone",
}
_PHASE_STATE = {
    Phase.STARTING: RunState.STARTING,
    Phase.RUNNING: RunState.RUNNING,
    Phase.PAUSED: RunState.PAUSED,
    Phase.STOPPING: RunState.STOPPING,
}


def check_machine(machine: Machine) -> None:
    slot, queue = machine.slot, machine.queue
    run = slot.run
    if slot.phase in _PHASE_STATE:
        assert run is not None and run.state is _PHASE_STATE[slot.phase]
        assert run.claim is None, "a live run has no claim"
    if slot.phase is Phase.MAKING_SAFE:
        assert (
            run is not None
            and run.state is RunState.MAKING_SAFE
            or (run is not None and run.state in FINAL)
        )
    if slot.phase is Phase.CHECKING:
        assert slot.starting
    if slot.phase is not Phase.RELEASING:
        assert not slot.releasing
    ids = [item.id for item in queue.items]
    assert len(ids) == len(set(ids)), "an entry twice in the list"
    if queue.feeding is not None:
        assert queue.feeding.id not in ids
    kinds = [item.kind for item in queue.items]
    assert not any(a == b == "hold" for a, b in zip(kinds, kinds[1:]))
    assert not kinds or "run" in kinds, "a hold with nothing to hold"


@pytest.mark.parametrize("seed", range(300))
def test_random_walks_keep_the_invariants(seed):
    rng = random.Random(seed)
    machine = Machine()
    open_runs: set[str] = set()
    finished: set[str] = set()
    latched: dict[str, bool] = {}
    fed: dict[int, int] = {}
    for serial in range(80):
        event = pool(rng, machine, serial)
        before = machine
        machine, effects = transition(machine, event)
        check_machine(machine)
        slot = machine.slot
        run = slot.run
        # one live run: a run is opened only by `Reached` from CHECKING, and only one is open
        for effect in effects:
            if isinstance(effect, rs.Notify) and effect.kind == "change":
                change = effect.payload
                if change.old is None:
                    assert before.slot.phase is Phase.CHECKING
                    open_runs.add(change.run)
                elif change.new in FINAL:
                    open_runs.discard(change.run)
            if isinstance(effect, rs.Finish):
                # no Finish without a claim, once per run, for the run that is current
                assert run is not None and run.id == effect.run
                assert run.claim is not None and run.claim == effect.claim
                assert slot.phase is Phase.MAKING_SAFE
                assert effect.run not in finished
                finished.add(effect.run)
            if isinstance(effect, rs.StartEntry):
                assert machine.queue.feeding == effect.item
                fed[effect.item.id] = fed.get(effect.item.id, 0) + 1
        if slot.phase in (Phase.IDLE, Phase.RELEASING):
            # the ending is over (a run closed without a final change is a broken ending, and
            # leaves the slot too): the run is no longer open
            open_runs.clear()
        assert len(open_runs) <= 1, f"two runs open: {open_runs}"
        # the stop latch is never lost
        if run is not None:
            if latched.get(run.id):
                assert run.stop_asked, "the stop latch was lost"
            latched[run.id] = run.stop_asked
        if before.slot.stop_early and before.slot.phase is Phase.CHECKING:
            assert (
                slot.stop_early
                or slot.phase is not Phase.CHECKING
                or isinstance(event, (rs.StartRequested,))
            )
        # a Finish effect needs the transition to have made a claim: `claim` is the one assignment
        if (
            run is not None
            and before.slot.run is not None
            and before.slot.run.id == run.id
        ):
            if before.slot.run.claim is not None:
                assert run.claim == before.slot.run.claim, "a claim is made once"
    # every walk can be brought home by the ending's events
    assert_reaches_idle(machine)


def assert_reaches_idle(machine: Machine) -> None:
    slot = machine.slot
    if slot.phase is Phase.CHECKING:
        machine, _ = transition(machine, rs.StartOver())
    elif slot.phase is Phase.RELEASING:
        for step in (rs.LoanBack, rs.Exported, rs.ListenersDone):
            machine, _ = transition(machine, step(slot.run.id))
    elif slot.phase is not Phase.IDLE:
        for suffix in _suffixes(slot.run.id):
            got, _ = apply(machine, *suffix)
            assert got.slot.phase is Phase.IDLE, suffix
        return
    assert machine.slot.phase is Phase.IDLE or machine.slot.releasing == ()


def _suffixes(run: str):
    ending = [
        rs.WorkerExited(run, 1, "died"),
        rs.MadeSafe(run),
        rs.RecordClosed(run),
    ]
    return [ending[i:] for i in range(len(ending))]


@pytest.mark.parametrize(
    "phase",
    [Phase.STARTING, Phase.RUNNING, Phase.PAUSED, Phase.STOPPING, Phase.MAKING_SAFE],
    ids=lambda phase: phase.name,
)
def test_any_suffix_of_the_ending_reaches_idle(phase):
    machine = in_phase(phase)
    for suffix in _suffixes("r1"):
        got, _ = apply(machine, *suffix)
        assert got.slot.phase is Phase.IDLE, [type(e).__name__ for e in suffix]


def test_a_start_that_is_released_in_order_ends_idle_and_tells_the_queue():
    machine = in_phase(Phase.RELEASING)
    assert machine.slot.holds
    machine, effects = apply(
        machine, rs.ListenersDone("r1"), rs.Exported("r1"), rs.LoanBack("r1")
    )
    assert machine.slot.phase is Phase.RELEASING  # out of order: nothing moved
    machine, effects = apply(machine, rs.LoanBack("r1"), rs.Exported("r1"))
    assert machine.slot.phase is Phase.RELEASING
    machine, effects = apply(machine, rs.ListenersDone("r1"))
    assert machine.slot.phase is Phase.IDLE and not machine.slot.holds
    assert rs.Notify("freed") in effects


# --- one row per phase of test_stop_phases ----------------------------------------------------


def stop(machine: Machine):
    return apply(machine, rs.StopRequested(TICKET))


def test_stop_before_the_run_exists_is_latched_and_the_start_ends_before_it_begins():
    """Phases "before_folder" and "folder_made": the checks and the record are the caller's."""
    machine, effects = stop(in_phase(Phase.CHECKING))
    assert effects == [Reply(TICKET, True)] and machine.slot.stop_early
    machine, effects = apply(machine, rs.Reached("r2", TICKET))
    assert effects == [Reply(TICKET, rs.Gate.STOP_EARLY)]
    assert machine.slot.run == in_phase(Phase.CHECKING).slot.run  # no run was made
    machine, _ = apply(machine, rs.StartOver())
    assert machine.slot.phase is Phase.IDLE
    again, _ = apply(machine, rs.StartRequested())
    assert not again.slot.stop_early, "the latch belongs to one start"


def test_stop_before_the_worker_exists_is_kept_until_it_is_up():
    """Phase "before_worker": STOPPING at once, no grace yet; the worker is told when it is up."""
    machine, effects = stop(in_phase(Phase.STARTING))
    kinds = [type(e) for e in effects]
    assert machine.slot.phase is Phase.STOPPING and machine.slot.run.stop_asked
    assert rs.ArmGrace not in kinds and rs.Signal in kinds
    machine, effects = apply(machine, rs.WorkerUp("r1", TICKET))
    assert machine.slot.phase is Phase.STOPPING, "the latch is kept"
    assert rs.Signal("r1", "run.stop") in effects and rs.ArmGrace("r1") in effects
    assert machine.slot.run.live


def test_stop_with_the_worker_up_but_start_not_returned_arms_the_grace_once():
    """Phase "worker_up": the process exists, `start` has not returned."""
    machine, _ = apply(in_phase(Phase.STARTING), rs.WorkerSpawned("r1"))
    machine, effects = stop(machine)
    assert [e for e in effects if isinstance(e, rs.ArmGrace)] == [rs.ArmGrace("r1")]
    machine, effects = apply(machine, rs.WorkerUp("r1", TICKET))
    assert not [e for e in effects if isinstance(e, rs.ArmGrace)]
    assert machine.slot.phase is Phase.STOPPING


def test_stop_once_points_flow_ends_stopped():
    """Phase "first_point": a running experiment, stopped, ends "stopped"."""
    machine, _ = apply(in_phase(Phase.RUNNING), rs.Observed("r1", "points", 1))
    machine, _ = stop(machine)
    machine, effects = apply(machine, rs.BodyEnded("r1", "stopped"), rs.MadeSafe("r1"))
    final = [e.payload for e in effects if isinstance(e, rs.Notify)][-1]
    assert final.new is RunState.STOPPED and final.safe is True


def test_stop_while_made_safe_changes_nothing_and_the_run_ends_as_it_was_ending():
    """Phase "making_safe": Stop is told False, no change; the outcome is the body's."""
    before = in_phase(Phase.MAKING_SAFE)
    machine, effects = stop(before)
    assert machine == before and effects == [Reply(TICKET, False)]
    machine, effects = apply(machine, rs.MadeSafe("r1"))
    final = [e.payload for e in effects if isinstance(e, rs.Notify)][-1]
    assert final.new is RunState.DONE


# --- rows the runner's ending relies on -----------------------------------------------


def final_of(effects):
    return [e.payload for e in effects if isinstance(e, rs.Notify)][-1]


def test_made_safe_failed_makes_a_safe_run_failed_with_the_reason():
    machine, effects = apply(
        in_phase(Phase.MAKING_SAFE), rs.MadeSafe("r1", failed="the data was not kept")
    )
    final = final_of(effects)
    assert final.new is RunState.FAILED and final.safe is True and not final.not_safe
    assert final.error == "the data was not kept"
    assert machine.slot.run.state is RunState.FAILED


def test_made_safe_failed_does_not_hide_an_instrument_left_unsafe():
    _, effects = apply(
        in_phase(Phase.MAKING_SAFE),
        rs.MadeSafe("r1", ("m: stuck",), failed="the data was not kept"),
    )
    final = final_of(effects)
    assert final.new is RunState.FAILED and final.safe is False
    assert final.not_safe == ("m: stuck",) and final.error == "the data was not kept"


def test_an_instrument_lost_while_made_safe_is_kept_for_the_verdict():
    before = in_phase(Phase.MAKING_SAFE)
    machine, effects = apply(before, rs.InstrumentLost("r1", "m went away"))
    assert effects == [] and machine.slot.phase is Phase.MAKING_SAFE
    assert machine.slot.run.lost == "m went away"
    machine, _ = apply(machine, rs.InstrumentLost("r1", "n went away"))
    assert machine.slot.run.lost == "m went away", "the first loss is the one kept"
    _, effects = apply(machine, rs.MadeSafe("r1"))
    final = final_of(effects)
    assert final.new is RunState.FAILED and final.error == "m went away"


def test_an_instrument_lost_with_no_run_going_is_ignored():
    machine = in_phase(Phase.IDLE)
    assert apply(machine, rs.InstrumentLost("r1", "gone")) == (machine, [])
