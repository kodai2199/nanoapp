"""The control's ending in the model, as pure tables: who may take the slot while the ending
listeners run (`by_listener`), what `holds` and `contended` say, and when `Freed` is owed."""

from __future__ import annotations

import pytest

from nanoapp_core import runstate as rs
from nanoapp_core.runstate import Denied, Machine, Phase, Reply, transition

TICKET = object()


def apply(machine: Machine, *events):
    effects = []
    for event in events:
        machine, more = transition(machine, event)
        effects.extend(more)
    return machine, effects


def answers(effects) -> list:
    return [e.value for e in effects if isinstance(e, Reply)]


def released() -> Machine:
    """r1 ended and recorded; the control owes loan, exports and listeners."""
    machine, _ = apply(
        Machine(),
        rs.StartRequested(),
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.StartOver(),
        rs.BodyEnded("r1", "done"),
        rs.MadeSafe("r1"),
        rs.RecordClosed("r1", steps=rs.RELEASE_STEPS),
    )
    assert machine.slot.phase is Phase.RELEASING and machine.slot.holds
    return machine


def test_only_the_last_step_frees_the_slot_and_says_so():
    machine, effects = apply(
        released(),
        rs.LoanBack("r1", ticket=TICKET),
        rs.Exported("r1", ticket=TICKET),
    )
    assert answers(effects) == [False, False]
    assert machine.slot.holds and rs.Notify("freed") not in effects
    machine, effects = apply(machine, rs.ListenersDone("r1", ticket=TICKET))
    assert answers(effects) == [True]
    assert rs.Notify("freed") in effects
    assert machine.slot.phase is Phase.IDLE and not machine.slot.holds


def test_a_step_out_of_order_or_for_another_run_frees_nothing():
    machine = released()
    _, effects = apply(
        machine,
        rs.ListenersDone("r1", ticket=TICKET),
        rs.LoanBack("r0", ticket=TICKET),
    )
    assert answers(effects) == [False, False]
    assert apply(machine, rs.ListenersDone("r1"))[0] == machine


def test_a_start_that_is_not_the_listeners_own_is_refused_and_owed_a_free():
    machine, effects = apply(released(), rs.StartRequested(ticket=TICKET))
    (denied,) = answers(effects)
    assert isinstance(denied, Denied) and denied.problem.code == "run-active"
    assert machine.slot.contended and machine.slot.holds
    machine, effects = apply(
        machine,
        rs.LoanBack("r1"),
        rs.Exported("r1"),
        rs.ListenersDone("r1", ticket=TICKET),
    )
    assert answers(effects) == [True]
    assert machine.slot.contended  # the control reads it to call `on_free`
    assert effects.count(rs.Notify("freed")) == 1


def test_a_listeners_own_start_takes_the_slot_and_the_old_ending_frees_nothing():
    machine, effects = apply(
        released(),
        rs.LoanBack("r1"),
        rs.Exported("r1"),
        rs.StartRequested(by_listener=True, ticket=TICKET),
    )
    assert answers(effects) == [True]
    assert machine.slot.phase is Phase.CHECKING and not machine.slot.holds
    machine, effects = apply(machine, rs.ListenersDone("r1", ticket=TICKET))
    assert answers(effects) == [False]  # nothing freed: no `on_free`
    assert rs.Notify("freed") not in effects
    assert machine.slot.phase is Phase.CHECKING


def test_a_listener_may_not_take_the_slot_while_the_run_is_made_safe():
    machine, _ = apply(
        Machine(),
        rs.StartRequested(),
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.BodyEnded("r1", "done"),
    )
    machine, effects = apply(
        machine, rs.StartRequested(by_listener=True, ticket=TICKET)
    )
    (denied,) = answers(effects)
    assert denied.problem.code == "ending" and machine.slot.phase is Phase.MAKING_SAFE


def test_a_closing_control_refuses_a_listeners_start_too():
    machine, effects = apply(
        released(),
        rs.CloseRequested(begin_only=True),
        rs.StartRequested(by_listener=True, ticket=TICKET),
    )
    (denied,) = [v for v in answers(effects) if isinstance(v, Denied)]
    assert (
        denied.problem.code == "project-closing"
        and machine.slot.phase is Phase.RELEASING
    )


def test_a_new_start_clears_what_the_old_one_was_owed():
    machine, _ = apply(released(), rs.StartRequested())  # refused: owed a free
    assert machine.slot.contended
    machine, _ = apply(
        machine, rs.LoanBack("r1"), rs.Exported("r1"), rs.ListenersDone("r1")
    )
    machine, _ = apply(machine, rs.StartRequested())
    assert machine.slot.phase is Phase.CHECKING and not machine.slot.contended


@pytest.mark.parametrize("phase_events", [(), (rs.StartRequested(),)])
def test_contended_marks_a_held_slot_only(phase_events):
    machine, _ = apply(Machine(), *phase_events)
    marked, _ = apply(machine, rs.Contended())
    assert marked.slot.contended is bool(phase_events)


def test_a_start_that_made_no_run_winds_down_held_and_frees_once():
    machine, _ = apply(Machine(), rs.StartRequested())
    machine, effects = apply(machine, rs.GaveUp(ticket=TICKET))
    assert machine.slot.phase is Phase.RELEASING and machine.slot.holds
    assert machine.slot.run is None
    machine, effects = apply(
        machine,
        rs.LoanBack(""),
        rs.Exported(""),
        rs.ListenersDone("", ticket=TICKET),
    )
    assert answers(effects) == [True]
    assert machine.slot.phase is Phase.IDLE and effects.count(rs.Notify("freed")) == 1


def test_a_gave_up_start_lets_a_listeners_own_start_through():
    machine, _ = apply(Machine(), rs.StartRequested(), rs.GaveUp())
    machine, effects = apply(
        machine, rs.StartRequested(by_listener=True, ticket=TICKET)
    )
    assert answers(effects) == [True] and machine.slot.phase is Phase.CHECKING


_BEGUN = (rs.StartRequested(), rs.Reached("r1"), rs.WorkerUp("r1"))
_HELD = {
    Phase.CHECKING: (rs.StartRequested(),),
    Phase.STARTING: (rs.StartRequested(), rs.Reached("r1")),
    Phase.RUNNING: _BEGUN,
    Phase.STOPPING: (*_BEGUN, rs.StopRequested()),
    Phase.MAKING_SAFE: (*_BEGUN, rs.BodyEnded("r1", "done")),
    Phase.RELEASING: (
        *_BEGUN,
        rs.BodyEnded("r1", "done"),
        rs.MadeSafe("r1"),
        rs.RecordClosed("r1", steps=rs.RELEASE_STEPS),
    ),
}


@pytest.mark.parametrize("phase", list(_HELD), ids=lambda phase: phase.name)
def test_a_refused_start_is_owed_a_free_whatever_the_phase_held(phase):
    machine, _ = apply(Machine(), *_HELD[phase])
    assert machine.slot.phase is phase and not machine.slot.contended
    machine, effects = apply(machine, rs.StartRequested(ticket=TICKET))
    (denied,) = answers(effects)
    assert isinstance(denied, Denied) and denied.problem.code in (
        "run-active",
        "ending",
    )
    assert machine.slot.contended and machine.slot.phase is phase


def test_a_runner_entering_start_sets_aside_a_stop_that_came_before():
    machine, effects = apply(
        Machine(),
        rs.StartRequested(),
        rs.StopRequested(),
        rs.StartEntered(ticket=TICKET),
    )
    assert answers(effects)[-1] is True and not machine.slot.stop_early
    machine, effects = apply(machine, rs.StartEntered(ticket=TICKET))
    assert answers(effects) == [False]  # nothing to set aside the second time
    _, effects = apply(machine, rs.StopRequested(), rs.Reached("r1", ticket=TICKET))
    assert rs.Gate.STOP_EARLY in answers(effects)  # a Stop after it is held


def live() -> Machine:
    machine, _ = apply(
        Machine(),
        rs.StartRequested(),
        rs.Reached("r1"),
        rs.WorkerUp("r1"),
        rs.StartOver(),
    )
    return machine


def test_an_abandon_kills_and_the_reclaim_moves_the_slot_on_and_says_so():
    machine, effects = apply(live(), rs.AbandonRequested(ticket=TICKET))
    assert rs.Kill("r1") in effects and rs.Reclaim("abandon") in effects
    machine, effects = apply(machine, rs.Reclaimed(("smu",), ticket=TICKET))
    assert answers(effects)[-1] is True
    assert machine.slot.phase is Phase.RELEASING and machine.slot.abandoned
    assert machine.slot.holds and machine.slot.releasing == rs.RELEASE_STEPS
    # a second reclaim finds the slot moved on already
    _, effects = apply(machine, rs.Reclaimed(("smu",), ticket=TICKET))
    assert answers(effects) == [False]


def test_a_reclaim_with_nothing_live_changes_nothing_and_says_so():
    machine, effects = apply(Machine(), rs.Reclaimed(ticket=TICKET))
    assert machine == Machine() and answers(effects) == [False]


def test_the_loan_is_told_the_run_once():
    machine, _ = apply(Machine(), rs.ControlBegan(rs.Shown(key=1)))
    claim = rs.Annotated({"expected": True}, {"key": 1, "expected": False}, TICKET)
    machine, effects = apply(machine, claim)
    assert answers(effects) == [True] and machine.slot.shown.expected
    _, effects = apply(machine, claim)
    assert answers(effects) == [False]
