"""The Queue bridge and hold points (M6.3 step 3): entries of kind `hold`, `waiting` counts
runs, `addHold` / `removeHold`, a series that waits between its runs, the `point` hold."""

from __future__ import annotations

from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import make_entry, make_hold
from tests.bridges.test_bridges_queue import dones, refusals

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def show_three_with_a_hold(qs: QueueSet) -> None:
    """Run 1, a hold (id 9), run 2, run 3."""
    ready(qs)
    qs.fake.show(entries=(make_entry(1), make_hold(9), make_entry(2), make_entry(3)))
    until(lambda: len(qs.queue.entries) == 4, what="the view")


def test_a_hold_entry_has_kind_hold_and_no_title(queue_set: QueueSet) -> None:
    show_three_with_a_hold(queue_set)
    entries = queue_set.queue.entries
    assert entries[1] == {
        "id": 9,
        "kind": "hold",
        "title": "",
        "experiment": "",
        "differs": [],
        "confirmation": [],
        "next": False,
    }
    assert entries[0]["kind"] == entries[2]["kind"] == "run"


def test_next_marks_the_first_run_not_a_hold(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_hold(9), make_entry(1), make_entry(2)))
    until(lambda: len(queue_set.queue.entries) == 3, what="the view")
    assert [e["next"] for e in queue_set.queue.entries] == [False, True, False]


def test_waiting_counts_runs_only(queue_set: QueueSet) -> None:
    show_three_with_a_hold(queue_set)
    assert queue_set.queue.waiting == 3


def test_add_hold_and_remove_hold_by_the_run_below(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1), make_entry(2)))
    until(lambda: queue_set.queue.waiting == 2, what="the view")
    seen = dones(queue_set.queue)
    queue_set.queue.addHold(2)
    assert queue_set.fake.called("add_hold") == [(2,)]
    until(
        lambda: [e["kind"] for e in queue_set.queue.entries] == ["run", "hold", "run"],
        what="the hold",
    )
    hold_id = queue_set.queue.entries[1]["id"]
    queue_set.queue.removeHold(2)
    assert queue_set.fake.called("remove") == [(hold_id,)]
    until(lambda: len(queue_set.queue.entries) == 2, what="the hold gone")
    assert seen == [("addHold", 2), ("removeHold", 2)]


def test_remove_hold_with_none_above_does_nothing(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1), make_entry(2)))
    until(lambda: queue_set.queue.waiting == 2, what="the view")
    refused = refusals(queue_set.queue)
    queue_set.queue.removeHold(2)
    queue_set.queue.removeHold(1)
    assert queue_set.fake.called("remove") == []
    assert refused == []


def test_add_hold_before_a_gone_entry_is_refused_like_move(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    refused = refusals(queue_set.queue)
    queue_set.queue.addHold(7)
    queue_set.queue.removeHold(7)
    queue_set.queue.move(7, 1)
    assert refused == [
        ("addHold", "unknown-entry", {"entry": 7}),
        ("move", "unknown-entry", {"entry": 7}),
    ]


def test_holds_are_refused_without_a_project(queue_set: QueueSet) -> None:
    refused = refusals(queue_set.queue)
    queue_set.queue.addHold(1)
    queue_set.queue.removeHold(1)
    assert [r[:2] for r in refused] == [
        ("addHold", "closed"),
        ("removeHold", "closed"),
    ]


def test_edit_of_a_hold_is_refused_hold(queue_set: QueueSet) -> None:
    show_three_with_a_hold(queue_set)
    refused = refusals(queue_set.queue)
    queue_set.queue.edit(9)
    assert [r[:2] for r in refused] == [("edit", "internal")]
    assert queue_set.fake.called("take") == []
    assert len(queue_set.queue.entries) == 4


def test_add_series_passes_wait_between(queue_set: QueueSet) -> None:
    ready(queue_set)
    seen = dones(queue_set.queue)
    queue_set.queue.addSeries("vds", "1,2,3", True)
    until(lambda: seen, what="the series added")
    (call,) = queue_set.fake.called("add_series")
    assert call[1:] == ("vds", "1,2,3", True)
    assert seen == [("addSeries", 3)]
    until(
        lambda: (
            [e["kind"] for e in queue_set.queue.entries]
            == ["run", "hold", "run", "hold", "run"]
        ),
        what="the holds between",
    )
    assert queue_set.queue.waiting == 3


def test_held_point_reads_code_point(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(
        entries=(make_hold(9), make_entry(1)), on=False, held=Problem("held-point")
    )
    until(lambda: queue_set.queue.held, what="the hold")
    assert queue_set.queue.held["code"] == "held-point"


def test_a_point_hold_keeps_the_place_the_queue_stood_at(queue_set: QueueSet) -> None:
    """The core turns the queue off at a hold point: the run that reached it is still where the
    queue stands, so the numbers do not drop to 0 and back (the tag flickered)."""
    ready(queue_set)
    queue = queue_set.queue
    queue_set.fake.show(
        entries=(make_entry(2), make_entry(3)), on=True, position=1, total=3
    )
    until(lambda: (queue.position, queue.total) == (1, 3), what="run 1 of 3")
    queue_set.fake.show(on=False, position=None, total=None, held=Problem("held-point"))
    until(
        lambda: queue.held.get("code") == "held-point" and not queue.on, what="the hold"
    )
    assert (queue.position, queue.total) == (1, 3)
    queue_set.fake.show(on=True, position=1, total=3, held=None)
    until(lambda: queue.on and not queue.held, what="Continue")
    assert (queue.position, queue.total) == (1, 3)


def test_any_other_hold_or_the_end_of_the_queue_resets_the_place(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue = queue_set.queue
    queue_set.fake.show(entries=(make_entry(2),), on=True, position=1, total=2)
    until(lambda: queue.position == 1, what="run 1 of 2")
    queue_set.fake.show(
        on=False, position=None, total=None, held=Problem("held-stopped")
    )
    until(lambda: queue.held.get("code") == "held-stopped", what="the hold")
    assert (queue.position, queue.total) == (0, 0)
    queue_set.fake.show(held=Problem("held-point"))
    until(lambda: queue.held.get("code") == "held-point", what="a point after a stop")
    assert (queue.position, queue.total) == (0, 0)  # no run went since: nothing to keep
