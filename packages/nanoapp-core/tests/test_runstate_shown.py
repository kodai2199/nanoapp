"""The control's view facts on the model: set once the loan is out, annotated, cleared.

Pure: no thread, no worker."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from nanoapp_core import runstate as rs
from nanoapp_core.runstate import Machine, Phase, transition


def apply(machine: Machine, *events):
    effects: list = []
    for event in events:
        machine, more = transition(machine, event)
        effects.extend(more)
    return machine, effects


_START = (rs.StartRequested(), rs.Reached("r1"))
_ENDING = (rs.BodyEnded("r1", "done"), rs.MadeSafe("r1"))
_TO = {
    Phase.IDLE: _START
    + (rs.WorkerUp("r1"), rs.StartOver())
    + _ENDING
    + (rs.RecordClosed("r1"),),
    Phase.CHECKING: (rs.StartRequested(),),
    Phase.STARTING: _START,
    Phase.RUNNING: _START + (rs.WorkerUp("r1"),),
    Phase.PAUSED: _START + (rs.WorkerUp("r1"), rs.PauseRequested()),
    Phase.STOPPING: _START + (rs.StopRequested(),),
    Phase.MAKING_SAFE: _START + (rs.WorkerUp("r1"),) + _ENDING,
    Phase.RELEASING: _START
    + (rs.WorkerUp("r1"),)
    + _ENDING
    + (rs.RecordClosed("r1", steps=rs.RELEASE_STEPS),),
}


def in_phase(phase: Phase) -> Machine:
    machine, _ = apply(Machine(), *_TO[phase])
    assert machine.slot.phase is phase
    return machine


SHOWN = rs.Shown(title="Sweep", started=12.5, t0=3.0, no_limits=("smu",), busy=True)


def test_nothing_is_shown_before_the_control_says():
    assert Machine().slot.shown is None
    assert rs.Shown() == rs.Shown(title="", started=None, t0=0.0, busy=False, notes="")


def test_the_control_begins_to_show_a_run_while_it_checks():
    machine, effects = apply(Machine(), rs.StartRequested(), rs.ControlBegan(SHOWN))
    assert machine.slot.phase is Phase.CHECKING
    assert machine.slot.shown == SHOWN
    assert effects == []


def test_annotations_change_only_the_named_facts():
    machine, _ = apply(
        Machine(),
        rs.StartRequested(),
        rs.ControlBegan(SHOWN),
        rs.Annotated({"t_end": 9.0, "keep_zeroed": ("gate",), "exporting": True}),
        rs.Annotated({"exported": (Path("a.csv"),), "exporting": False}),
    )
    assert machine.slot.shown == dataclasses.replace(
        SHOWN,
        t_end=9.0,
        keep_zeroed=("gate",),
        exported=(Path("a.csv"),),
        exporting=False,
    )


def test_an_annotation_with_nothing_shown_is_dropped():
    machine, effects = transition(Machine(), rs.Annotated({"busy": True}))
    assert machine == Machine() and effects == ()


def test_an_unknown_fact_is_a_bug_not_a_silent_drop():
    machine, _ = apply(Machine(), rs.ControlBegan(SHOWN))
    with pytest.raises(ValueError):
        transition(machine, rs.Annotated({"colour": "red"}))


def test_unshown_clears_the_facts_and_a_new_begin_replaces_them():
    machine, _ = apply(Machine(), rs.ControlBegan(SHOWN), rs.Unshown())
    assert machine.slot.shown is None
    other = rs.Shown(title="Other")
    machine, _ = apply(machine, rs.ControlBegan(SHOWN), rs.ControlBegan(other))
    assert machine.slot.shown == other


@pytest.mark.parametrize("phase", list(Phase), ids=lambda phase: phase.name)
def test_the_facts_never_move_the_slot(phase):
    machine = in_phase(phase)
    shown, _ = apply(machine, rs.ControlBegan(SHOWN), rs.Annotated({"busy": False}))
    gone, _ = apply(shown, rs.Unshown())
    assert dataclasses.replace(shown.slot, shown=None) == machine.slot
    assert gone.slot == machine.slot
    assert shown.queue == machine.queue


def test_the_facts_outlive_the_slot_going_idle():
    machine, _ = apply(in_phase(Phase.RELEASING), rs.ControlBegan(SHOWN))
    machine, _ = apply(
        machine, rs.LoanBack("r1"), rs.Exported("r1"), rs.ListenersDone("r1")
    )
    assert machine.slot.phase is Phase.IDLE
    assert machine.slot.shown == SHOWN


def _showing(key):
    machine, _ = apply(
        Machine(),
        rs.StartRequested(),
        rs.ControlBegan(dataclasses.replace(SHOWN, key=key)),
    )
    return machine


def test_an_annotation_expecting_other_facts_is_dropped_and_says_so():
    machine = _showing(7)
    answers = []
    for event in (
        rs.Annotated({"ended": True}, expect={"key": 7, "ended": False}),
        rs.Annotated({"title": "late"}, expect={"ended": False}),  # the claim is made
        rs.Annotated({"title": "older"}, expect={"key": 6}),  # another run's writer
    ):
        machine, effects = transition(machine, dataclasses.replace(event, ticket="t"))
        answers += [e.value for e in effects if isinstance(e, rs.Reply)]
    assert answers == [True, False, False]
    assert machine.slot.shown.ended and machine.slot.shown.title == SHOWN.title
    with pytest.raises(ValueError):
        transition(machine, rs.Annotated({"title": "x"}, expect={"colour": 1}))


def test_unshown_goes_only_for_the_run_it_names():
    machine, _ = transition(_showing(7), rs.Unshown(key=6))
    assert machine.slot.shown is not None
    machine, _ = transition(machine, rs.Unshown(key=7))
    assert machine.slot.shown is None
