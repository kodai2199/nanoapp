"""Hold points in the run queue's list, on fake control: the list stays tidy, the queue
holds when it reaches one ("point"), Continue and Run drop it, "Hold after this run" is
a hold at the top. Real workers: test_runqueue_feeding.py."""

import threading

import pytest

from nanoapp_core.runstate import RunState

from core_support.queue_rig import sweep
from nanoapp_sdk.problem import Problem


def kinds(queue):
    return [e.kind for e in queue.view().entries]


def ids(queue):
    return [e.id for e in queue.view().entries]


def test_add_hold_above_a_hold_returns_the_same_hold(made):
    changes = []
    queue = made(on_change=lambda: changes.append(1))
    queue.add(sweep())
    b = queue.add(sweep())
    first = queue.add_hold(b.id)
    count = len(changes)
    assert queue.add_hold(b.id) == first
    assert kinds(queue) == ["run", "hold", "run"] and len(changes) == count


def test_add_hold_before_an_unknown_or_hold_id_is_a_key_error(made):
    queue = made()
    a = queue.add(sweep())
    hold = queue.add_hold(a.id)
    gone = queue.add(sweep())
    queue.remove(gone.id)
    for wrong in (999, hold.id, gone.id):
        with pytest.raises(KeyError):
            queue.add_hold(wrong)
    assert kinds(queue) == ["hold", "run"]


def _three(queue):
    """a, hold, b, hold, c: the ids by name."""
    a, b, c = (queue.add(sweep(vds=str(v))) for v in (0.1, 0.2, 0.3))
    h1, h2 = queue.add_hold(b.id), queue.add_hold(c.id)
    return {"a": a.id, "b": b.id, "c": c.id, "h1": h1.id, "h2": h2.id}


@pytest.mark.parametrize(
    "act, expected",
    [
        (lambda q, n: q.remove(n["b"]), ["a", "h1", "c"]),
        (lambda q, n: q.move(n["h2"], -1), ["a", "h1", "b", "c"]),
        (lambda q, n: q.move(n["h1"], 1), ["a", "b", "h1", "c"]),
        (lambda q, n: q.take(n["b"]), ["a", "h1", "c"]),
        (lambda q, n: q.remove(n["h1"]), ["a", "b", "h2", "c"]),
        (lambda q, n: q.move(n["b"], 1), ["a", "h1", "c", "h2", "b"]),
    ],
    ids=["remove-run", "move-up", "move-down", "take-run", "remove-hold", "move-run"],
)
def test_two_holds_moved_next_to_each_other_merge(made, act, expected):
    queue = made()
    names = _three(queue)
    act(queue, names)
    by_id = {v: k for k, v in names.items()}
    assert [by_id[i] for i in ids(queue)] == expected  # the first of two holds stays


def test_a_run_moved_down_and_back_up_leaves_every_hold_point(made):
    """Between two runs a sample is changed: a hold that went would start the next by itself."""
    queue = made()
    names = _three(queue)
    before = ids(queue)
    for by in (1, -1, -1, 1, 1, 1, -1):
        queue.move(names["b"], by)
        assert kinds(queue) == ["run", "hold", "run", "hold", "run"]
    assert ids(queue) == before


def test_when_no_run_waits_no_hold_stays(made):
    queue = made()
    a = queue.add(sweep())
    queue.add_hold(a.id)
    queue.remove(a.id)
    assert queue.view().entries == ()
    a = queue.add(sweep())
    queue.add_hold(a.id)
    queue.take(a.id)
    assert queue.view().entries == ()
    # a trailing hold is allowed while a run waits, and goes with the last run
    a, b = queue.add(sweep()), queue.add(sweep())
    hold = queue.add_hold(b.id)
    queue.move(hold.id, 1)
    assert kinds(queue) == ["run", "run", "hold"]
    queue.remove(b.id)
    assert kinds(queue) == ["run", "hold"]
    queue.remove(a.id)
    assert queue.view().entries == ()
    a = queue.add(sweep())
    queue.add_hold(a.id)
    queue.clear()
    assert queue.view().entries == ()


def test_the_differs_of_a_run_after_a_hold_compare_with_the_run_before_the_hold(
    fake, made
):
    queue = made()
    queue.add(sweep(vds="0,2", stop="1"))
    b = queue.add(sweep(vds="0,2", stop="2"))
    queue.add_hold(b.id)
    entries = queue.view().entries
    assert entries[1].differs == ()
    assert entries[2].differs == (("stop", 2.0, "V"),)
    # a hold at the top: the first run compares with the run going or last
    other = made()
    fake.last = sweep(vds="0,2", stop="1")
    c = other.add(sweep(vds="0,2", stop="2"))
    other.add_hold(c.id)
    assert other.view().entries[1].differs == (("stop", 2.0, "V"),)


@pytest.mark.parametrize("how", ["off", "failed", "stopped"])
def test_run_with_a_hold_at_the_top_removes_it_and_starts(fake, made, how):
    queue = made()
    queue.add(sweep(vds="0.1"))
    b = queue.add(sweep(vds="0.2"))
    if how == "off":
        queue.remove(queue.view().entries[0].id)
        queue.add_hold(b.id)
        assert kinds(queue) == ["hold", "run"]
    else:
        queue.run()
        fake.end(RunState.FAILED if how == "failed" else RunState.STOPPED, "x")
        assert queue.view().held is not None
        queue.hold_after(True)
        assert kinds(queue) == ["hold", "run"]
    queue.run(queue.view().hold)
    view = queue.view()
    assert fake.started[-1] == b.request and view.on and view.held is None
    assert view.entries == ()


def test_hold_after_puts_a_hold_at_the_top_and_off_removes_it(fake, made):
    changes = []
    queue = made(on_change=lambda: changes.append(1))
    queue.add(sweep(vds="0.1"))
    queue.add(sweep(vds="0.2"))
    queue.add(sweep(vds="0.3"))
    assert not queue.view().hold_after
    queue.run()
    assert not queue.view().hold_after
    count = len(changes)
    queue.hold_after(True)
    queue.hold_after(True)
    view = queue.view()
    assert view.hold_after and kinds(queue) == ["hold", "run", "run"]
    assert len(changes) == count + 1
    queue.hold_after(False)
    queue.hold_after(False)
    assert not queue.view().hold_after and kinds(queue) == ["run", "run"]
    # the same hold as a hold point put above the first waiting run
    queue.add_hold(queue.view().entries[0].id)
    assert queue.view().hold_after
    # off while the queue is off: the hold is there, the flag is not
    queue.hold_after(False)
    queue.stop()
    queue.hold_after(True)
    assert kinds(queue) == ["hold", "run", "run"] and not queue.view().hold_after
    # ends: the queue holds at the hold, which is no longer a flag
    queue.hold_after(False)
    queue.proceed(queue.view().hold)
    queue.hold_after(True)
    fake.end()
    view = queue.view()
    assert view.held == Problem("held-point") and not view.hold_after


def test_a_trailing_hold_is_dropped_when_the_last_run_ends_and_the_queue_finishes(
    fake, made
):
    queue = made()
    queue.add(sweep(vds="0.1"))
    b = queue.add(sweep(vds="0.2"))
    hold = queue.add_hold(b.id)
    queue.move(hold.id, 1)
    queue.move(hold.id, -1)
    queue.move(hold.id, 1)
    assert kinds(queue) == ["run", "run", "hold"]
    queue.run()
    fake.end()  # b starts: nothing but a hold would be left
    assert fake.started[-1] == b.request and queue.view().entries == ()
    fake.end()
    view = queue.view()
    assert not view.on and view.held is None and view.entries == ()


def test_add_series_wait_between_puts_holds_between_runs_only(made):
    queue = made()
    entries = queue.add_series(sweep(), "vds", "0.1; 0.2; 0.3", wait_between=True)
    assert [e.kind for e in entries] == ["run"] * 3
    assert kinds(queue) == ["run", "hold", "run", "hold", "run"]
    view = queue.view()
    assert [e.id for e in view.entries if e.kind == "run"] == [e.id for e in entries]
    assert view.waiting == 3
    other = made()
    assert len(other.add_series(sweep(), "vds", "0.1", wait_between=True)) == 1
    assert kinds(other) == ["run"]
    plain = made()
    plain.add_series(sweep(), "vds", "0.1; 0.2")
    assert kinds(plain) == ["run", "run"]


def test_run_while_on_with_a_hold_at_the_top_changes_nothing(fake, made):
    # Run pressed again while a run goes and "Hold after this run" is set: the hold is not
    # taken for a run, nothing is refused, and the ending still holds at it.
    queue = made()
    queue.add(sweep(vds="0.1"))
    queue.add(sweep(vds="0.2"))
    queue.add(sweep(vds="0.3"))
    queue.run()
    queue.hold_after(True)
    queue.run()
    view = queue.view()
    assert view.on and view.held is None and view.hold_after
    assert kinds(queue) == ["hold", "run", "run"]


class _Gated:
    """A keep-awake whose take and release each wait for the test: a slow spawn."""

    def __init__(self):
        self.take_gate, self.release_gate = threading.Event(), threading.Event()
        self.in_take, self.in_release = threading.Event(), threading.Event()
        self.taken = self.released = 0

    def __call__(self, reason, *, on_lost=None, **kwargs):
        self.in_take.set()
        assert self.take_gate.wait(10)
        self.taken += 1
        return self, None

    def release(self):
        self.in_release.set()
        assert self.release_gate.wait(10)
        self.released += 1


def _prompt(call):
    """Run `call` on a thread and return its value; fails when it does not return."""
    out, done = [], threading.Event()

    def go():
        try:
            out.append(call())
        finally:
            done.set()

    threading.Thread(target=go, daemon=True).start()
    assert done.wait(5), "a queue call waited on the keep-awake hold"
    return out[0] if out else None


def test_no_queue_call_waits_on_the_keep_awake_hold(fake, made):
    awake = _Gated()
    queue = made(keep_awake=awake)
    queue.add(sweep(vds="0.1"))
    _prompt(queue.run)  # the hold is being taken: the lane is stuck in the spawn
    assert awake.in_take.wait(10)
    d = _prompt(lambda: queue.add(sweep(vds="0.2")))
    e = _prompt(lambda: queue.add(sweep(vds="0.3")))
    _prompt(lambda: queue.hold_after(True))
    _prompt(lambda: queue.move(e.id, -1))
    _prompt(lambda: queue.remove(d.id))
    _prompt(queue.view)
    awake.take_gate.set()
    _prompt(
        fake.end
    )  # the queue holds at the point and releases the PC: the lane is stuck
    assert awake.in_release.wait(10)
    f = _prompt(lambda: queue.add(sweep(vds="0.4")))
    _prompt(lambda: queue.add_hold(f.id))
    _prompt(lambda: queue.hold_after(True))
    _prompt(lambda: queue.move(f.id, -1))
    _prompt(lambda: queue.remove(f.id))
    _prompt(queue.view)
    _prompt(queue.stop)
    assert awake.taken == 1 and awake.released == 0
    awake.release_gate.set()
    _prompt(queue.close)
    assert awake.taken == awake.released == 1
