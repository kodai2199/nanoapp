"""The queue's life in the hub, the notifier, and the core's own queue over a fake control
(M6 step 8b)."""

import threading
from types import SimpleNamespace


from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunState

from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import FORM_REF
from tests.run_support import open_project
from tests.bridges.test_bridges_bench_notifier import reaches_qobject
from tests.bridges.test_bridges_queue import dones, refusals
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def ended(
    state: RunState = RunState.DONE, safe: bool = True, **more: object
) -> SimpleNamespace:
    fields = {"state": state, "safe": safe, "not_safe": (), "error": None}
    fields.update(more)
    return SimpleNamespace(**fields)


# The hub's lifetime of the queue.


def test_the_queue_is_made_after_the_control_and_closed_before_it(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    assert queue_set.rs.controls.order == ["live opened", "control made", "queue made"]
    assert queue_set.queue._hub.queue is queue_set.fake
    assert queue_set.fake.control is queue_set.rs.controls.control
    queue_set.rs.base.shell.leaveProject()
    until(lambda: queue_set.rs.live.live.closed.is_set(), what="the close")
    assert queue_set.rs.controls.order == [
        "live opened",
        "control made",
        "queue made",
        "queue closed",
        "control begin_close",
        "control closed",
        "live closing",
    ]
    assert queue_set.queue._hub.queue is None


def test_quitting_closes_the_queue_before_the_control(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.rs.base.bench.shutdown(30.0)
    order = queue_set.rs.controls.order
    assert order.index("queue closed") < order.index("control closed")
    assert order.index("control closed") < order.index("live closing")


def test_a_queue_that_will_not_close_does_not_keep_the_control_open(
    queue_set: QueueSet,
) -> None:
    queue_set.queues.setup = lambda q: q.refuse.update(close=RuntimeError("stuck"))
    ready(queue_set)
    queue_set.rs.base.shell.leaveProject()
    until(lambda: queue_set.rs.live.live.closed.is_set(), what="the close")
    assert "control closed" in queue_set.rs.controls.order


def test_a_queue_that_cannot_be_made_is_told_to_the_window(
    queue_set: QueueSet,
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise RuntimeError("no queue")

    queue_set.rs.base.context.queue_factory = refuse
    open_project(queue_set.rs)
    assert queue_set.queue._hub.queue is None
    queue_set.rs.experiments.open(FORM_REF)
    run = queue_set.rs.run
    until(lambda: run.unavailable == "no queue", what="the sentence told")
    seen = refusals(queue_set.queue)
    queue_set.queue.add()
    # M6 step 8 fix X4: not silent, and nothing can start without its queue
    assert seen == [("add", "unavailable", {"detail": "no queue"})]
    assert run.canStart is False
    assert run.blocker["code"] == "unavailable"
    assert run.blocker["facts"] == {"detail": "no queue"}


def test_the_callback_the_queue_holds_reaches_no_qobject(queue_set: QueueSet) -> None:
    ready(queue_set)
    assert not reaches_qobject(queue_set.fake.on_change)


def test_a_queue_that_changes_on_a_thread_is_heard_on_the_window_thread(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    heard: list[int] = []
    queue_set.queue._feed.queue.connect(lambda: heard.append(threading.get_ident()))
    worker = threading.Thread(target=queue_set.fake.on_change)
    worker.start()
    worker.join()
    until(lambda: heard, what="the signal")
    assert heard == [threading.get_ident()]


def test_a_change_after_the_bridge_is_released_does_nothing(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.queue.release()
    worker = threading.Thread(target=queue_set.fake.on_change)
    worker.start()
    worker.join()
    assert queue_set.queue.waiting == 0


def test_the_hub_has_no_leftover_thread_of_the_queue_after_shutdown(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.queue.add()
    until(lambda: queue_set.fake.called("add"), what="the add")
    queue_set.queue.shutdown()
    assert not [t for t in threading.enumerate() if t.name == "nanoapp-run-add"]


# The core's own queue over the fake control.


def test_the_real_queue_is_made_by_default_and_feeds_the_control(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    hub_queue = real_queue_set.queue._hub.queue
    assert isinstance(hub_queue, RunQueue)
    run, queue = real_queue_set.rs.run, real_queue_set.queue
    seen = dones(queue)
    run.setName("first")
    queue.add()
    run.setName("second")
    run.setValue("vds", "0.5")
    queue.add()
    until(lambda: queue.waiting == 2, what="two entries")
    first, second = queue.entries
    assert (first["id"], first["next"], second["next"]) == (1, True, False)
    assert second["differs"] == [
        {
            "name": "vds",
            "label": "vds",
            "value": 0.5,
            "unit": "V",
            "text": "0.5",
            "kind": "parameter",
        }
    ]
    queue.run()
    until(lambda: control.called("start"), what="the first start")
    assert control.called("start")[0][0].name == "first"
    until(lambda: queue.on, what="the queue on")  # the view reaches the bridge later
    # (1, 2) already holds before the first entry is taken: waiting tells the views apart
    until(
        lambda: (queue.position, queue.total, queue.waiting) == (1, 2, 1),
        what="run 1 of 2",
    )
    control.end(ended())
    until(lambda: len(control.called("start")) == 2, what="the second start")
    assert control.called("start")[1][0].name == "second"
    control.end(ended())
    until(lambda: not queue.on, what="the queue done")
    assert (queue.waiting, queue.total, queue.held) == (0, 0, {})
    assert [d[0] for d in seen].count("add") == 2


def test_the_real_queue_holds_after_a_stop_and_goes_on_at_proceed(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue = real_queue_set.queue
    for name in ("a", "b"):
        real_queue_set.rs.run.setName(name)
        queue.add()
    until(lambda: queue.waiting == 2, what="two entries")
    queue.run()
    until(lambda: control.called("start"), what="the start")
    control.end(ended(RunState.STOPPED))
    until(lambda: queue.held.get("code") == "held-stopped", what="the hold")
    assert (queue.on, queue.waiting) == (False, 1)
    queue.proceed()
    until(lambda: len(control.called("start")) == 2, what="the next start")
    assert control.called("start")[1][0].name == "b"


def test_the_real_queue_holds_not_safe_with_the_instruments_left(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue = real_queue_set.queue
    queue.add()
    queue.add()
    until(lambda: queue.waiting == 2, what="two entries")
    queue.run()
    until(lambda: control.called("start"), what="the start")
    control.end(ended(RunState.DONE, safe=False, not_safe=("drain",)))
    until(lambda: queue.held.get("code") == "held-not-safe", what="the hold")
    assert queue.held["facts"]["names"] == ["drain"]


def test_a_series_through_the_real_queue_previews_and_adds(
    real_queue_set: QueueSet,
) -> None:
    ready(real_queue_set)
    queue = real_queue_set.queue
    assert queue.seriesPreview("vds", "0.1:0.3:0.1") == {
        "count": 3,
        "values": ["0.1", "0.2", "0.3"],
        "problem": {},
    }
    over = queue.seriesPreview("vds", "0:2:1")
    assert (over["count"], over["problem"]["code"]) == (3, "series-above-max")
    assert queue.seriesPreview("vds", "1:2:0")["problem"]["code"] == "step-zero"
    assert queue.seriesPreview("n", "1.5")["problem"]["code"] == "series-not-an-integer"
    seen = dones(queue)
    refused = refusals(queue)
    queue.addSeries("vds", "0.1:0.3:0.1")
    until(lambda: seen, what="the series")
    assert seen == [("addSeries", 3)]
    until(lambda: queue.waiting == 3, what="three entries")
    assert [e["differs"][0]["text"] for e in queue.entries] == ["0.1", "0.2", "0.3"]
    queue.addSeries("vds", "0:2:1")
    until(lambda: refused, what="the refusal")
    assert refused[0][:2] == ("addSeries", "series-above-max")
    assert queue.waiting == 3


def test_the_real_queues_refusals_of_a_field_and_of_an_unknown_experiment(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue = real_queue_set.queue
    refused = refusals(queue)
    control.problems = {
        "vds": Problem("above-max", {"value": 5.0, "max": 1.0, "unit": "V"})
    }
    queue.add()
    until(lambda: refused, what="the refusal")
    assert [r[:2] for r in refused] == [("add", "field")]
    assert refused[0][2]["field"] == "vds"
    assert queue.waiting == 0


def test_nothing_waits_on_the_window_thread_for_a_slow_check(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue = real_queue_set.queue
    gate = threading.Event()
    original = control.check

    def slow(request: object) -> object:
        if threading.current_thread() is not threading.main_thread():
            assert gate.wait(30)
        return original(request)

    control.check = slow  # type: ignore[method-assign]
    queue.add()  # the check cannot end before `gate.set()`: add did not wait for it
    assert queue.waiting == 0
    gate.set()
    until(lambda: queue.waiting == 1, what="the entry")


def test_a_stop_in_the_gap_between_two_runs_holds_the_real_queue_as_stopped(
    real_queue_set: QueueSet,
) -> None:
    control = ready(real_queue_set)
    queue, run = real_queue_set.queue, real_queue_set.rs.run
    for name in ("a", "b"):
        run.setName(name)
        queue.add()
    until(lambda: queue.waiting == 2, what="two entries")
    control.blockers = (
        Problem("run-active", {"experiment": "a"}),
    )  # the last run is still ending
    control.stop = lambda: False  # type: ignore[method-assign]  # nothing to stop
    seen = refusals(run)
    queue.run()
    until(lambda: queue.on, what="the queue on")
    run.stop()
    until(lambda: queue.held.get("code") == "held-stopped", what="the hold")
    assert not queue.on and queue.waiting == 2 and control.called("start") == []
    assert ("stop", "no-run", {}) not in seen
    control.blockers = ()
    control.end(ended())
    assert control.called("start") == []  # the next run never starts
