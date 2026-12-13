"""The run's states through the pure transition function: every (state, action) pair, three stories.

The same stories, in the same `Change` lists, that the earlier, threaded state class was held to; no thread is
involved. The pairs of (phase, event) of the whole model are in `test_runstate_table.py`.
"""

from __future__ import annotations

import pytest
from nanoapp_sdk.problem import Problem
from nanoapp_core.problems import sentence
from nanoapp_core.runstate import (
    FINAL,
    BodyEnded,
    Change,
    Denied,
    Machine,
    MadeSafe,
    Notify,
    PauseRequested,
    Reached,
    Reply,
    ResumeRequested,
    RunState,
    StartRequested,
    StopRequested,
    WorkerUp,
    transition,
)

S = RunState
RAISES = "raises"
NOOP = "noop"

ACTIONS = ("started", "pause", "resume", "stop", "body_ended", "made_safe")

# (state, action) -> new state, RAISES (the event is denied) or NOOP (nothing changes)
TABLE = {
    S.STARTING: {
        "started": S.RUNNING,
        "pause": RAISES,
        "resume": RAISES,
        "stop": S.STOPPING,
        "body_ended": S.MAKING_SAFE,
        "made_safe": RAISES,
    },
    S.RUNNING: {
        "started": RAISES,
        "pause": S.PAUSED,
        "resume": RAISES,
        "stop": S.STOPPING,
        "body_ended": S.MAKING_SAFE,
        "made_safe": RAISES,
    },
    S.PAUSED: {
        "started": RAISES,
        "pause": RAISES,
        "resume": S.RUNNING,
        "stop": S.STOPPING,
        "body_ended": S.MAKING_SAFE,
        "made_safe": RAISES,
    },
    S.STOPPING: {
        "started": NOOP,
        "pause": RAISES,
        "resume": RAISES,
        "stop": NOOP,
        "body_ended": S.MAKING_SAFE,
        "made_safe": RAISES,
    },
    S.MAKING_SAFE: {
        "started": RAISES,
        "pause": RAISES,
        "resume": RAISES,
        "stop": NOOP,
        "body_ended": RAISES,
        "made_safe": S.DONE,  # with the body's outcome "done" and nothing unsafe
    },
    S.DONE: {a: RAISES for a in ACTIONS} | {"stop": NOOP},
    S.STOPPED: {a: RAISES for a in ACTIONS} | {"stop": NOOP},
    S.FAILED: {a: RAISES for a in ACTIONS} | {"stop": NOOP},
}

FINAL_OF = {"done": S.DONE, "stopped": S.STOPPED, "failed": S.FAILED}
TICKET = object()


class Drive:
    """The pure function with the verbs of a run; collects its `Change`s. `run` starts in STARTING."""

    def __init__(self) -> None:
        self.machine = Machine()
        self.changes: list[Change] = []
        self.send(StartRequested())
        self.send(Reached("r1"))

    def send(self, event):
        """Apply an event; the value of the answer (a `Denied` for a refusal), None without one."""
        self.machine, effects = transition(self.machine, event)
        value = None
        for effect in effects:
            if isinstance(effect, Notify) and effect.kind == "change":
                self.changes.append(effect.payload)
            elif isinstance(effect, Reply):
                value = effect.value
        return value

    @property
    def state(self) -> RunState:
        return self.machine.slot.run.state

    @property
    def stop_requested(self) -> bool:
        return self.machine.slot.run.stop_asked

    def started(self):
        return self.send(WorkerUp("r1", TICKET))

    def pause(self):
        return self.send(PauseRequested(TICKET))

    def resume(self):
        return self.send(ResumeRequested(TICKET))

    def stop(self) -> bool:
        return self.send(StopRequested(TICKET))

    def body_ended(self, outcome: str, error: str | None = None):
        return self.send(BodyEnded("r1", outcome, error, TICKET))

    def made_safe(self, not_safe=()):
        return self.send(MadeSafe("r1", tuple(not_safe), TICKET))


def make() -> tuple[Drive, list[Change]]:
    m = Drive()
    return m, m.changes


def drive(m: Drive, target: RunState) -> None:
    """Bring a fresh run to ``target``; MAKING_SAFE and DONE come from a "done" body."""
    if target is S.STOPPING:
        m.stop()
    elif target is not S.STARTING:
        m.started()
    if target is S.PAUSED:
        m.pause()
    elif target in (S.MAKING_SAFE, S.DONE):
        m.body_ended("done")
        if target is S.DONE:
            m.made_safe()


def machine_in(state: RunState) -> tuple[Drive, list[Change]]:
    m, changes = make()
    if state is S.STOPPED:
        m.started()
        m.body_ended("stopped")
        m.made_safe()
    elif state is S.FAILED:
        m.started()
        m.body_ended("failed", "boom")
        m.made_safe()
    else:
        drive(m, state)
    assert m.state is state
    return m, changes


def call(m: Drive, action: str):
    if action == "body_ended":
        return m.body_ended("done")
    return getattr(m, action)()


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("state", list(S))
def test_transition_table(state, action):
    m, changes = machine_in(state)
    before = len(changes)
    expected = TABLE[state][action]
    if expected == RAISES:
        denied = call(m, action)
        assert isinstance(denied, Denied)
        assert denied.problem.code == "wrong-state"
        text = sentence(denied.problem)
        assert text.startswith("r1: cannot ")
        assert text.endswith(f" while {state.value}")
        assert m.state is state
        assert len(changes) == before
    elif expected == NOOP:
        result = call(m, action)
        assert result is (False if action == "stop" else True)
        assert m.state is state
        assert len(changes) == before
    else:
        result = call(m, action)
        assert result is True
        assert m.state is expected
        assert len(changes) == before + 1
        assert (changes[-1].old, changes[-1].new) == (state, expected)


def test_first_change_is_starting_at_once():
    m, changes = make()
    assert m.state is S.STARTING
    assert changes == [Change("r1", None, S.STARTING)]
    assert m.stop_requested is False


def test_illegal_transition_message():
    m, _ = make()
    assert m.pause() == Denied(
        Problem("wrong-state", {"run": "r1", "action": "pause", "state": "starting"})
    )


def test_stop_sets_stop_requested():
    m, _ = make()
    m.started()
    assert m.stop() is True
    assert m.stop_requested is True
    assert m.stop() is False


def test_unknown_outcome_is_a_value_error():
    m, changes = make()
    with pytest.raises(ValueError):
        m.body_ended("exploded")
    assert m.state is S.STARTING
    assert len(changes) == 1


@pytest.mark.parametrize("stopped", [False, True])
@pytest.mark.parametrize("outcome", ["done", "stopped", "failed", "crashed"])
def test_outcomes_with_and_without_stop(outcome, stopped):
    m, changes = make()
    m.started()
    if stopped:
        m.stop()
    m.body_ended(outcome, "err")
    assert changes[-1].new is S.MAKING_SAFE
    assert changes[-1].error == "err"
    m.made_safe()
    if outcome == "crashed":
        expected = S.STOPPED if stopped else S.FAILED
    else:
        expected = FINAL_OF[outcome]
    final = changes[-1]
    assert (final.old, final.new) == (S.MAKING_SAFE, expected)
    assert final.error == "err"
    assert final.safe is True
    assert final.not_safe == ()
    assert m.state is expected
    assert m.state in FINAL


@pytest.mark.parametrize("outcome", ["done", "stopped", "failed", "crashed"])
def test_not_safe_forces_failed(outcome):
    m, changes = make()
    m.started()
    m.stop()
    m.body_ended(outcome)
    m.made_safe(["smu: output still on", "psu: no answer"])
    final = changes[-1]
    assert final.new is S.FAILED
    assert final.safe is False
    assert final.not_safe == ("smu: output still on", "psu: no answer")
    assert final.error is None


def test_safe_is_none_before_the_final_change():
    m, changes = make()
    m.started()
    m.body_ended("done")
    assert all(c.safe is None and c.not_safe == () for c in changes)


def test_story_plain_run():
    m, changes = make()
    m.started()
    m.body_ended("done")
    m.made_safe()
    assert changes == [
        Change("r1", None, S.STARTING),
        Change("r1", S.STARTING, S.RUNNING),
        Change("r1", S.RUNNING, S.MAKING_SAFE),
        Change("r1", S.MAKING_SAFE, S.DONE, safe=True),
    ]


def test_story_pause_resume_stop_while_paused():
    m, changes = make()
    m.started()
    m.pause()
    m.resume()
    m.pause()
    assert m.stop() is True
    m.body_ended("stopped")
    m.made_safe()
    assert [(c.old, c.new) for c in changes] == [
        (None, S.STARTING),
        (S.STARTING, S.RUNNING),
        (S.RUNNING, S.PAUSED),
        (S.PAUSED, S.RUNNING),
        (S.RUNNING, S.PAUSED),
        (S.PAUSED, S.STOPPING),
        (S.STOPPING, S.MAKING_SAFE),
        (S.MAKING_SAFE, S.STOPPED),
    ]
    assert changes[-1].safe is True


def test_story_crash_while_stopping():
    m, changes = make()
    m.started()
    m.stop()
    m.body_ended("crashed", "Traceback")
    m.made_safe()
    assert changes == [
        Change("r1", None, S.STARTING),
        Change("r1", S.STARTING, S.RUNNING),
        Change("r1", S.RUNNING, S.STOPPING),
        Change("r1", S.STOPPING, S.MAKING_SAFE, error="Traceback"),
        Change("r1", S.MAKING_SAFE, S.STOPPED, error="Traceback", safe=True),
    ]


def test_stop_while_starting_then_started_is_silent():
    m, changes = make()
    m.stop()
    m.started()
    assert m.state is S.STOPPING
    assert [c.new for c in changes] == [S.STARTING, S.STOPPING]


def test_the_same_event_twice_changes_once():
    """What a thread pool of stops comes to: the second Stop is told False and changes nothing."""
    m, changes = make()
    m.started()
    results = [m.stop() for _ in range(32)]
    assert results.count(True) == 1
    assert results.count(False) == 31
    assert [c.new for c in changes].count(S.STOPPING) == 1
    assert m.state is S.STOPPING


@pytest.mark.parametrize("stopped, final", [(True, S.STOPPED), (False, S.FAILED)])
def test_a_crash_after_stop_ends_the_run_stopped_and_a_crash_alone_failed(
    stopped, final
):
    """What decides whether kept channels stay on (they do only after DONE or STOPPED)."""
    m, _ = make()
    m.started()
    if stopped:
        assert m.stop()
    m.body_ended("crashed", "the process died")
    assert m.machine.slot.run.outcome is final
