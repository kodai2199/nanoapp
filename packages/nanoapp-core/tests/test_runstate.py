"""The state machine of one run: every (state, action) pair, three stories, threads."""

from __future__ import annotations

import threading

import pytest
from nanoapp_core.runstate import FINAL, Change, IllegalTransition, RunMachine, RunState

S = RunState
RAISES = "raises"
NOOP = "noop"

ACTIONS = ("started", "pause", "resume", "stop", "body_ended", "made_safe")

# (state, action) -> new state, RAISES (IllegalTransition) or NOOP (nothing changes)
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
    S.ABORTED: {a: RAISES for a in ACTIONS} | {"stop": NOOP},
    S.FAILED: {a: RAISES for a in ACTIONS} | {"stop": NOOP},
}

FINAL_OF = {"done": S.DONE, "aborted": S.ABORTED, "failed": S.FAILED}


def make() -> tuple[RunMachine, list[Change]]:
    changes: list[Change] = []
    return RunMachine("r1", changes.append), changes


def drive(m: RunMachine, target: RunState) -> None:
    """Bring a fresh machine to ``target``; MAKING_SAFE and DONE come from a "done" body."""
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


def machine_in(state: RunState) -> tuple[RunMachine, list[Change]]:
    m, changes = make()
    if state is S.ABORTED:
        m.started()
        m.body_ended("aborted")
        m.made_safe()
    elif state is S.FAILED:
        m.started()
        m.body_ended("failed", "boom")
        m.made_safe()
    else:
        drive(m, state)
    assert m.state is state
    return m, changes


def call(m: RunMachine, action: str):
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
        with pytest.raises(
            IllegalTransition, match=f"r1: cannot .* while {state.value}"
        ):
            call(m, action)
        assert m.state is state
        assert len(changes) == before
    elif expected == NOOP:
        result = call(m, action)
        assert result is (False if action == "stop" else None)
        assert m.state is state
        assert len(changes) == before
    else:
        result = call(m, action)
        assert result is (True if action == "stop" else None)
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
    with pytest.raises(IllegalTransition) as info:
        m.pause()
    assert str(info.value) == "r1: cannot pause while starting"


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
@pytest.mark.parametrize("outcome", ["done", "aborted", "failed", "crashed"])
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
        expected = S.ABORTED if stopped else S.FAILED
    else:
        expected = FINAL_OF[outcome]
    final = changes[-1]
    assert (final.old, final.new) == (S.MAKING_SAFE, expected)
    assert final.error == "err"
    assert final.safe is True
    assert final.not_safe == ()
    assert m.state is expected
    assert m.state in FINAL


@pytest.mark.parametrize("outcome", ["done", "aborted", "failed", "crashed"])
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
    m.body_ended("aborted")
    m.made_safe()
    assert [(c.old, c.new) for c in changes] == [
        (None, S.STARTING),
        (S.STARTING, S.RUNNING),
        (S.RUNNING, S.PAUSED),
        (S.PAUSED, S.RUNNING),
        (S.RUNNING, S.PAUSED),
        (S.PAUSED, S.STOPPING),
        (S.STOPPING, S.MAKING_SAFE),
        (S.MAKING_SAFE, S.ABORTED),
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
        Change("r1", S.MAKING_SAFE, S.ABORTED, error="Traceback", safe=True),
    ]


def test_stop_while_starting_then_started_is_silent():
    m, changes = make()
    m.stop()
    m.started()
    assert m.state is S.STOPPING
    assert [c.new for c in changes] == [S.STARTING, S.STOPPING]


def test_callback_may_call_stop_and_read_state():
    seen: list[tuple[RunState, bool]] = []
    changes: list[Change] = []

    def on_change(change: Change) -> None:
        changes.append(change)
        if change.new is S.STARTING:
            return  # delivered inside the constructor, before ``machine`` is bound
        seen.append((machine.state, machine.stop_requested))
        if change.new is S.RUNNING:
            assert machine.stop() is True

    machine = RunMachine("r1", on_change)
    done = threading.Thread(target=machine.started)
    done.start()
    done.join(timeout=5)
    assert not done.is_alive(), "deadlock"
    assert [(c.old, c.new) for c in changes] == [
        (None, S.STARTING),
        (S.STARTING, S.RUNNING),
        (S.RUNNING, S.STOPPING),
    ]
    assert [stopped for _, stopped in seen] == [
        False,
        True,
    ]  # the second read follows the stop made inside the first
    assert machine.state is S.STOPPING


def test_concurrent_stops_emit_one_change():
    m, changes = make()
    m.started()
    n = 32
    barrier = threading.Barrier(n)
    results: list[bool] = []

    def worker() -> None:
        barrier.wait()
        results.append(m.stop())

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)
    assert results.count(True) == 1
    assert results.count(False) == n - 1
    assert [c.new for c in changes].count(S.STOPPING) == 1
    assert m.state is S.STOPPING
