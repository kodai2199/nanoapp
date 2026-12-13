"""The run queue's list logic, on a fake control: adding, series (over a parameter or a pick's
setting), order, differs, holds and the thread seams, an entry keeping the request whole with
the lines the user confirmed, and a kept channel holding the queue like any blocker. The
feeding rules, on real workers, are in test_runqueue_feeding.py."""

from __future__ import annotations

import threading
import pytest
from types import SimpleNamespace
from nanoapp_core.errors import RunRefused
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runstate import RunState
from core_support.queue_rig import OTHER, SWEEP, sweep
from nanoapp_core.runqueue import RunQueue, _hidden
from core_support.queue_requests import Control, FOLDERS, REF, request
from nanoapp_sdk.problem import Problem

NOT_ZEROED = Problem("held-not-safe", {"names": ["n: could not be zeroed"]})


def hold(blockers=(), problems=None, code="held-refused"):
    """The `held` problem of a start the check at its turn refused."""
    return Problem(
        code,
        {
            "blockers": [b.to_json() for b in blockers],
            "problems": {n: p.to_json() for n, p in (problems or {}).items()},
        },
    )


def floats(*values):
    return tuple(float(v) for v in values)


# 1. adding


def test_an_entry_is_added_at_the_end_with_a_stable_id_and_a_title(fake, made):
    changes = []
    queue = made(on_change=lambda: changes.append(1))
    first = queue.add(sweep(vds="0,2"))
    second = queue.add(Request(OTHER, {"gate": 1.0}, name="G"))
    assert first.title == "Sweep" and second.title == "Other"
    assert first.id != second.id and first.request.values == {"vds": "0,2"}
    view = queue.view()
    assert [e.id for e in view.entries] == [first.id, second.id]
    assert (view.on, view.position, view.total, view.held) == (False, None, None, None)
    assert view.hold_after is False and len(changes) == 2
    queue.move(second.id, -1)
    assert [e.id for e in queue.view().entries] == [second.id, first.id]
    assert {e.id for e in queue.view().entries} == {first.id, second.id}


def test_a_parameter_problem_refuses_the_add_and_adds_nothing(made):
    queue = made()
    with pytest.raises(RunRefused) as caught:
        queue.add(sweep(vds="5", step="abc"))
    assert set(caught.value.problems) == {"vds", "step"}
    with pytest.raises(RunRefused) as caught:
        queue.add(sweep(colour="red"))
    assert set(caught.value.problems) == {"colour"}
    with pytest.raises(RunRefused) as caught:
        queue.add(Request("p:nothing", {}))
    assert [b.code for b in caught.value.blockers] == ["unknown-experiment"]
    assert queue.view().entries == ()


def test_what_the_bench_lacks_does_not_refuse_an_add(fake, made):
    fake.blockers = (
        Problem("no-limits", {"role": "gate"}),
        Problem("not-safe", {"role": "a", "channel": "b"}),
    )
    queue = made()
    queue.add(sweep())
    assert len(queue.view().entries) == 1


def test_adding_works_while_on_and_while_kept(fake, made):
    queue = made()
    queue.add(sweep())
    queue.run()
    assert queue.view().on
    queue.add(sweep(vds="0.3"))
    fake.end(RunState.STOPPED)
    assert queue.view().held == Problem("held-stopped")
    queue.add(sweep(vds="0.4"))
    assert len(queue.view().entries) == 2


# 2. series


@pytest.mark.parametrize(
    "text, expected",
    [
        ("0,1; 0,2", floats(0.1, 0.2)),
        ("0.1, 0.2", floats(0.1, 0.2)),
        ("0,1, 0,2", floats(0, 1, 0, 2)),  # a list of four: that is what is counted
        ("0.1;0.2;0.3", floats(0.1, 0.2, 0.3)),
        ("-0.5, 0.5", floats(-0.5, 0.5)),
        ("0.1", floats(0.1)),
        ("0:0.5:0.1", floats(0, 0.1, 0.2, 0.3, 0.4, 0.5)),  # no 0.30000000000000004
        ("0,5:0:-0,1", floats(0.5, 0.4, 0.3, 0.2, 0.1, 0)),
        ("0:0.45:0.1", floats(0, 0.1, 0.2, 0.3, 0.4)),  # the end is not on a step
        ("0.9:0.3:-0.3", floats(0.9, 0.6, 0.3)),
        ("0.1:0.1:1", floats(0.1)),
        ("0:1:0.1", tuple(round(i / 10, 1) for i in range(11))),
    ],
)
def test_a_series_is_a_list_or_a_range(made, text, expected):
    values, problem = made().series_values(sweep(), "stop", text)
    assert problem is None and values == expected
    assert all(type(v) is float for v in values)


def test_a_range_lands_on_its_end_within_a_relative_1e_9(made):
    values, problem = made().series_values(sweep(), "stop", "0:0.3:0.1")
    assert problem is None and values[-1] == 0.3 and len(values) == 4
    values, problem = made().series_values(sweep(), "stop", "0:0.3000001:0.1")
    assert len(values) == 4


@pytest.mark.parametrize(
    "text, code",
    [
        ("", "series-empty"),
        ("  ", "series-empty"),
        ("1;abc", "series-not-a-number"),
        ("1;;2", "series-not-a-number"),
        ("1:2", "bad-range"),
        ("1:2:3:4", "bad-range"),
        ("1:x:1", "series-not-a-number"),
        ("0:1:0", "step-zero"),
        ("0:1:-0.1", "step-away"),
        ("1:0:0.1", "step-away"),
    ],
)
def test_a_series_that_cannot_be_read_is_a_problem(made, text, code):
    values, problem = made().series_values(sweep(), "stop", text)
    assert values == () and problem.code == code


def test_a_series_has_at_most_200_values(made):
    queue = made()
    values, problem = queue.series_values(sweep(), "stop", "0:199:1")
    assert problem is None and len(values) == 200
    values, problem = queue.series_values(sweep(), "stop", "0:200:1")
    assert values == () and problem == Problem("too-many", {"count": 201})
    values, problem = queue.series_values(sweep(), "stop", "0:1e9:1")
    assert problem.code == "too-many" and problem.facts["count"] > 200
    values, problem = queue.series_values(
        sweep(), "stop", ";".join(str(i) for i in range(201))
    )
    assert problem == Problem("too-many", {"count": 201})
    with pytest.raises(RunRefused):
        queue.add_series(sweep(), "stop", "0:200:1")
    assert queue.view().entries == ()


def test_a_value_outside_the_bounds_is_named(made):
    values, problem = made().series_values(sweep(), "vds", "0.5; 1.5; 2.5; -3")
    assert values == floats(0.5, 1.5, 2.5, -3)
    assert problem == Problem("series-above-max", {"value": 1.5, "max": 1, "unit": "V"})
    values, problem = made().series_values(sweep(), "vds", "-0.5:-1.5:-0.5")
    assert problem == Problem(
        "series-below-min", {"value": -1.5, "min": -1, "unit": "V"}
    )
    values, problem = made().series_values(sweep(), "step", "0.01;0")
    assert problem == Problem(
        "series-below-min", {"value": 0.0, "min": 0.001, "unit": "V"}
    )


def test_an_int_parameter_takes_whole_values_only(made):
    queue = made()
    values, problem = queue.series_values(sweep(), "points", "1:9:2")
    assert problem is None and values == (1, 3, 5, 7, 9)
    assert all(type(v) is int for v in values)
    values, problem = queue.series_values(sweep(), "points", "3; 4.0; 5")
    assert problem is None and values == (3, 4, 5)
    values, problem = queue.series_values(sweep(), "points", "3; 4.5")
    assert values == () and problem == Problem("series-not-an-integer", {"value": 4.5})
    values, problem = queue.series_values(sweep(), "points", "0.5:2.5:1")
    assert problem.code == "series-not-an-integer"
    values, problem = queue.series_values(sweep(), "points", "50; 101")
    assert problem == Problem(
        "series-above-max", {"value": 101, "max": 100, "unit": ""}
    )


def test_a_series_needs_a_numeric_parameter_that_exists(made):
    queue = made()
    assert queue.series_values(sweep(), "mode", "a;b") == (
        (),
        Problem("not-numeric", {"parameter": "mode"}),
    )
    assert queue.series_values(sweep(), "colour", "1;2") == (
        (),
        Problem("series-unknown-parameter", {"parameter": "colour"}),
    )
    values, problem = queue.series_values(Request("p:nothing", {}), "x", "1")
    assert problem.code == "unknown-experiment"
    for parameter in ("mode", "colour"):
        with pytest.raises(RunRefused) as caught:
            queue.add_series(sweep(), parameter, "1;2")
        assert set(caught.value.problems) == {parameter}
    assert queue.view().entries == ()


def test_a_series_adds_all_its_entries_in_order_or_none(made):
    queue = made()
    entries = queue.add_series(sweep(stop="1", step="0,5"), "vds", "0,1; 0,2; 0,3")
    assert tuple(e.request.values["vds"] for e in entries) == floats(0.1, 0.2, 0.3)
    assert all(e.request.values["stop"] == "1" for e in entries)
    assert [e.id for e in queue.view().entries] == [e.id for e in entries]
    assert len({e.id for e in entries}) == 3
    # a value outside the bounds, a bad other parameter: nothing is added
    with pytest.raises(RunRefused) as caught:
        queue.add_series(sweep(), "vds", "0.1; 4")
    assert set(caught.value.problems) == {"vds"}
    assert caught.value.problems["vds"].code == "series-above-max"
    with pytest.raises(RunRefused) as caught:
        queue.add_series(sweep(step="abc"), "vds", "0.1; 0.2")
    assert set(caught.value.problems) == {"step"}
    assert len(queue.view().entries) == 3


def test_a_series_keeps_the_name_sample_and_notes_of_the_request(made):
    queue = made()
    request = Request(SWEEP, {}, name="S12", sample="A1", notes="hello")
    entries = queue.add_series(request, "points", "1;2")
    for e in entries:
        assert (e.request.name, e.request.sample, e.request.notes) == (
            "S12",
            "A1",
            "hello",
        )


# 3. the list


def test_move_clamps_at_the_ends(made):
    queue = made()
    ids = [queue.add(sweep(vds=str(v))).id for v in (0.1, 0.2, 0.3)]

    def order():
        return [e.id for e in queue.view().entries]

    queue.move(ids[0], -1)
    queue.move(ids[2], 1)
    assert order() == ids
    queue.move(ids[0], 1)
    assert order() == [ids[1], ids[0], ids[2]]
    queue.move(ids[0], 5)
    assert order() == [ids[1], ids[2], ids[0]]
    queue.move(ids[0], -9)
    assert order() == [ids[0], ids[1], ids[2]]
    queue.move(ids[1], 0)
    assert order() == ids


def test_remove_and_take_and_clear(fake, made):
    queue = made()
    a, b, c = (queue.add(sweep(vds=str(v))) for v in (0.1, 0.2, 0.3))
    queue.remove(b.id)
    assert [e.id for e in queue.view().entries] == [a.id, c.id]
    assert queue.take(c.id) == c.request
    with pytest.raises(KeyError):
        queue.take(c.id)
    assert [e.id for e in queue.view().entries] == [a.id]
    d = queue.add(sweep())
    assert d.id not in (a.id, b.id, c.id)  # ids are never reused
    queue.clear()
    assert queue.view().entries == ()


def test_clear_with_a_hold_drops_the_hold_too(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep())
    queue.run()
    fake.end(RunState.FAILED, "broke")
    assert queue.view().held == Problem("held-failed", {"error": "broke"})
    queue.clear()
    view = queue.view()
    assert view.entries == () and view.held is None and not view.on


# 4. differs


def differs(queue):
    return [e.differs for e in queue.view().entries]


def test_differs_names_what_changes_from_the_entry_before(fake, made):
    queue = made()
    queue.add(sweep(vds="0,2", stop="1"))
    queue.add(sweep(vds="0,3", stop="1"))
    queue.add(sweep(vds="0,3", stop="2", points="7"))
    assert differs(queue) == [
        (("vds", 0.2, "V"),),  # nothing before: the in_name parameter
        (("vds", 0.3, "V"),),
        (("stop", 2.0, "V"), ("points", 7, None)),
    ]


def test_the_first_entry_differs_from_the_run_going_or_last(fake, made):
    queue = made()
    fake.last = sweep(vds="0.1", stop="1")
    queue.add(sweep(vds="0.1", stop="3"))
    queue.add(sweep(vds="0.1", stop="3"))
    assert differs(queue) == [
        (("stop", 3.0, "V"),),
        (("vds", 0.1, "V"),),  # nothing differs: the in_name parameters
    ]


def test_a_default_counts_as_its_value_when_comparing(fake, made):
    queue = made()
    fake.last = sweep(stop="2")
    queue.add(sweep(stop="2,0", vds="0.1", step="0.5"))
    queue.add(sweep(step="0.25"))
    assert differs(queue) == [(("vds", 0.1, "V"),), (("step", 0.25, "V"),)]


def test_differs_of_mixed_experiments_and_after_a_move(fake, made):
    queue = made()
    queue.add(sweep(vds="0.2"))
    other = queue.add(Request(OTHER, {"gate": "1"}))
    queue.add(Request(OTHER, {"gate": "1"}))
    queue.add(sweep(vds="0.2", stop="3"))
    assert differs(queue) == [
        (("vds", 0.2, "V"),),
        (("gate", 1.0, "V"),),  # another experiment: its own first parameter
        (("gate", 1.0, "V"),),  # same as before: still never empty
        (("vds", 0.2, "V"),),  # after another experiment: the in_name one
    ]
    queue.move(other.id, -1)
    assert differs(queue)[0] == (("gate", 1.0, "V"),)
    assert all(each for each in differs(queue))


def test_the_entry_add_returns_carries_its_differs(fake, made):
    queue = made()
    queue.add(sweep(vds="0.2"))
    entry = queue.add(sweep(vds="0.2", points="9"))
    assert entry.differs == (("points", 9, None),)
    fake.offer_calls = 0
    queue.view()
    queue.view()
    assert fake.offer_calls == 0  # a view does not look at the plugins again


# 5. close, hold flag


def test_hold_after_is_a_flag_in_the_view(made):
    changes = []
    queue = made(on_change=lambda: changes.append(1))
    queue.add(sweep())
    queue.add(sweep())
    queue.run()  # the flag is a hold point at the top: it needs a run to wait
    changes.clear()
    queue.hold_after(True)
    queue.hold_after(True)
    assert queue.view().hold_after and len(changes) == 1
    queue.hold_after(False)
    assert not queue.view().hold_after


def test_close_drops_everything_and_stops_feeding(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep())
    queue.run()
    queue.close()
    queue.close()
    view = queue.view()
    assert view.entries == () and not view.on
    assert fake.listeners == []
    fake.end()
    assert len(fake.started) == 1
    queue.run()
    assert len(fake.started) == 1


def test_a_callback_that_raises_changes_nothing(made):
    def boom():
        raise RuntimeError("window gone")

    queue = made(on_change=boom)
    queue.add(sweep())
    assert len(queue.view().entries) == 1


# 6. thread seams


def test_edits_while_a_run_ends_and_the_next_starts_lose_nothing(fake, made):
    """The ending hands the first entry to `start`, which is held; the list is edited
    meanwhile: nothing is lost, nothing starts twice, the order is kept."""
    queue = made()
    first = queue.add(sweep(vds="0.1"))
    second = queue.add(sweep(vds="0.2"))
    third = queue.add(sweep(vds="0.3"))
    queue.run()
    assert fake.started == [first.request]
    fake.hold_start = threading.Event()
    fake.in_start.clear()
    ending = threading.Thread(target=fake.end)  # the run ends: the second is started
    ending.start()
    assert fake.in_start.wait(10)
    # the second is being started; edit the rest and ask for more starts meanwhile
    added = queue.add(sweep(vds="0.4"))
    queue.move(added.id, -1)
    with pytest.raises(KeyError):
        queue.remove(second.id)  # too late: it is already on its way
    with pytest.raises(KeyError):
        queue.take(second.id)
    queue.run()  # a second feeder meets the first one: no second start
    queue.proceed()
    view = queue.view()
    assert view.on and (view.position, view.total) == (2, 4)
    assert [e.id for e in view.entries] == [added.id, third.id]
    fake.hold_start.set()
    ending.join(10)
    assert not ending.is_alive()
    assert fake.started == [first.request, second.request]
    fake.end()
    assert len(fake.started) == 3 and fake.started[2] == added.request


def test_a_run_that_ends_while_the_queue_is_still_starting_it_is_not_missed(fake, made):
    queue = made()
    queue.add(sweep(vds="0.1"))
    queue.add(sweep(vds="0.2"))
    queue.add(sweep(vds="0.3"))
    original = fake.start

    def quick(request):
        run = original(request)
        fake.end()  # over before `start` returns, as a fast run can be
        return run

    fake.start = quick
    queue.run()
    assert [r.values["vds"] for r in fake.started] == ["0.1", "0.2", "0.3"]
    view = queue.view()
    assert not view.on and view.held is None and view.entries == ()


def test_starting_is_true_exactly_while_an_entry_is_being_checked(fake, made):
    queue = made()
    queue.add(sweep())
    checking, release = threading.Event(), threading.Event()
    real = fake.check

    def slow_check(request):
        checking.set()
        assert release.wait(10)
        return real(request)

    fake.check = slow_check
    assert queue.starting is False
    runner = threading.Thread(target=queue.run)
    runner.start()
    try:
        assert checking.wait(10)  # popped, its start not yet answered
        assert queue.starting is True
    finally:
        release.set()
        runner.join(10)
    assert queue.starting is False


@pytest.mark.parametrize(
    "state, error, safe, held",
    [
        (RunState.STOPPED, None, True, Problem("held-stopped")),
        (
            RunState.FAILED,
            "It broke.",
            True,
            Problem("held-failed", {"error": "It broke."}),
        ),
        (
            RunState.FAILED,
            None,
            True,
            Problem("held-failed", {"error": "The run failed."}),
        ),
        (RunState.FAILED, "x", False, NOT_ZEROED),
        (RunState.STOPPED, None, False, NOT_ZEROED),
        (RunState.DONE, None, False, NOT_ZEROED),
    ],
)
def test_every_ending_but_a_safe_done_holds_the_queue_with_its_reason(
    fake, made, state, error, safe, held
):
    queue = made()
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    queue.run()
    fake.end(state, error, safe)
    assert queue.view().held == held and not queue.view().on
    assert len(fake.started) == 1 and len(queue.view().entries) == 1


def test_a_refusal_at_the_turn_keeps_the_entry_first_and_proceed_tries_again(
    fake, made
):
    queue = made()
    queue.add(sweep())
    second = queue.add(sweep(vds="0.2"))
    queue.run()
    fake.blockers = (Problem("no-limits", {"role": "gate"}),)
    fake.end()
    assert queue.view().held == hold((Problem("no-limits", {"role": "gate"}),))
    assert [e.id for e in queue.view().entries] == [second.id]
    queue.proceed()
    assert queue.view().held == hold((Problem("no-limits", {"role": "gate"}),))
    fake.blockers = (Problem("not-safe", {"role": "a", "channel": "b"}),)
    queue.proceed()
    assert queue.view().held == hold(
        (Problem("not-safe", {"role": "a", "channel": "b"}),), code="held-not-safe"
    )
    fake.blockers = ()
    queue.proceed()
    assert len(fake.started) == 2 and queue.view().on and queue.view().held is None


def test_a_run_going_is_never_a_hold_and_a_second_start_is_never_made(fake, made):
    queue = made()
    queue.add(sweep())
    fake.blockers = (Problem("run-active", {"experiment": "Sweep"}),)
    queue.run()
    view = queue.view()
    assert view.on and view.held is None and fake.started == []
    assert len(view.entries) == 1 and (view.position, view.total) == (
        0,
        1,
    )  # the run going is not the queue's
    fake.blockers = ()
    fake.end()
    assert len(fake.started) == 1


def test_a_hold_by_a_parameter_problem_keeps_the_checks_own_mapping(fake, made):
    queue = made()
    queue.add(sweep())
    second = queue.add(sweep(vds="0.2"))
    queue.run()
    fake.check = lambda request: (
        {},
        {"step": Problem("below-min", {"min": 0.001, "unit": "V"})},
        (),
    )
    fake.end()
    held = queue.view().held
    assert held == hold(
        problems={"step": Problem("below-min", {"min": 0.001, "unit": "V"})}
    )
    assert [e.id for e in queue.view().entries] == [second.id]


def test_a_start_that_raises_holds_with_a_structured_error(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    queue.run()
    fake.raises = RuntimeError("boom")
    fake.end()
    assert queue.view().held == hold(
        problems={"": Problem("error", {"detail": "RuntimeError: boom"})}
    )


def test_an_unknown_id_is_a_key_error_for_take_remove_and_move(made):
    queue = made()
    first = queue.add(sweep())
    for call in (queue.take, queue.remove, lambda i: queue.move(i, 1)):
        with pytest.raises(KeyError):
            call(999)
    queue.remove(first.id)
    for call in (queue.take, queue.remove, lambda i: queue.move(i, 0)):
        with pytest.raises(KeyError):
            call(first.id)  # gone: the caller's list was stale


def test_the_next_entry_starts_only_when_the_control_is_not_busy(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    busy = [False]
    fake.view = lambda: SimpleNamespace(request=fake.last, busy=busy[0])
    queue.run()
    busy[0] = True  # the first run's ending is not over: loan or PC still out
    fake.end()
    assert len(fake.started) == 1 and queue.view().on and queue.view().held is None
    busy[0] = False
    fake.end()  # the listener of the real ending, now over
    assert len(fake.started) == 2


# a Stop pressed in the gap between two runs


def test_a_stop_in_the_gap_holds_the_queue_as_stopped_and_the_next_run_never_starts(
    fake, made
):
    queue = made()
    assert queue.stop() is False  # off: nothing to hold
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    fake.blockers = (
        Problem("run-active", {"experiment": "Sweep"}),
    )  # the last run is still ending
    queue.run()
    assert queue.view().on and fake.started == []
    assert queue.stop() is True
    view = queue.view()
    assert (
        view.held == Problem("held-stopped") and not view.on and len(view.entries) == 2
    )
    fake.blockers = ()
    fake.end()
    assert fake.started == [] and queue.view().held == Problem("held-stopped")
    queue.proceed()  # Continue still goes on from it
    assert len(fake.started) == 1


def test_a_stop_while_the_turn_is_checked_holds_before_the_start(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    checking, release = threading.Event(), threading.Event()
    real = fake.check

    def slow_check(request):
        checking.set()
        assert release.wait(10)
        return real(request)

    fake.check = slow_check
    runner = threading.Thread(target=queue.run)
    runner.start()
    try:
        assert checking.wait(10)  # the entry is popped, `start` not yet asked
        assert queue.stop() is True
    finally:
        release.set()
        runner.join(10)
    view = queue.view()
    assert fake.started == [] and view.held == Problem("held-stopped") and not view.on
    assert len(view.entries) == 2  # the entry is kept


# leaving: a clear while an entry is being checked


def test_a_clear_while_the_turn_is_checked_starts_nothing_and_keeps_nothing(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    checking, release = threading.Event(), threading.Event()
    real = fake.check

    def slow_check(request):
        checking.set()
        assert release.wait(10)
        return real(request)

    fake.check = slow_check
    runner = threading.Thread(target=queue.run)
    runner.start()
    try:
        assert checking.wait(10)  # the entry is popped, `start` not yet asked
        queue.clear()
    finally:
        release.set()
        runner.join(10)
    view = queue.view()
    assert fake.started == []
    assert view.entries == () and not view.on and view.held is None
    queue.run()  # nothing waits: nothing starts
    assert fake.started == []


@pytest.fixture
def control():
    return Control()


@pytest.fixture
def queue(control):
    built = RunQueue(control)
    yield built
    built.close()


def test_an_entry_keeps_the_request_whole_and_the_lines_confirmed_at_the_add(
    control, queue
):
    given = request("fixed", "fixed")
    entry = queue.add(given)
    assert entry.confirmation == ("Sources go to 1 V",)
    kept = entry.request
    assert kept.roles == given.roles and (kept.name, kept.sample) == ("n", "s")
    assert kept.confirmation == entry.confirmation and len(control.confirmed) == 1
    queue.run()
    assert control.started == [kept]  # the start carries the lines for the record


def test_a_confirm_that_fails_refuses_the_add_and_adds_nothing(control, queue):
    control.confirm_raises = RuntimeError("worker gone")
    with pytest.raises(RunRefused, match="worker gone"):
        queue.add(request("fixed"))
    assert queue.view().entries == ()


def test_a_series_confirms_each_value_and_stores_that_runs_own_request(control, queue):
    entries = queue.add_series(request("fixed", "fixed"), "sources[0].value", "0:1:0.5")
    assert len(entries) == 3 and len(control.confirmed) == 3
    asked = [r.roles["sources"][0].settings["value"] for r in control.confirmed]
    assert asked == [0.0, 0.5, 1.0]
    assert {e.confirmation for e in entries} == {("Sources go to 1 V",)}


class ValueControl(Control):
    """The author's check refuses a source above 0.75; the lines name the value."""

    @staticmethod
    def _value(request):
        return request.roles["sources"][0].settings.get("value")

    def check(self, request):
        converted, problems, blockers = super().check(request)
        if self._value(request) is not None and self._value(request) > 0.75:
            problems = {"sources[0].value": Problem("above-max", {"max": 0.75})}
        return converted, problems, blockers

    def confirm(self, request):
        self.confirmed.append(request)
        return type("Confirmed", (), {"lines": (f"value {self._value(request)}",)})()


def test_a_series_whose_last_value_is_refused_adds_nothing_and_names_it():
    control = ValueControl()
    queue = RunQueue(control)
    try:
        with pytest.raises(RunRefused, match=r"= 1\.0") as refused:
            queue.add_series(request("fixed"), "sources[0].value", "0:1:0.5")
        assert refused.value.problems == {
            "sources[0].value": Problem("above-max", {"max": 0.75})
        }
        assert queue.view().entries == () and control.confirmed == []
    finally:
        queue.close()


def test_a_series_stores_each_runs_own_confirmation_lines():
    control = ValueControl()
    queue = RunQueue(control)
    try:
        entries = queue.add_series(request("fixed"), "sources[0].value", "0:0.5:0.25")
        assert [e.confirmation for e in entries] == [
            ("value 0.0",),
            ("value 0.25",),
            ("value 0.5",),
        ]
        assert [e.request.confirmation for e in entries] == [
            e.confirmation for e in entries
        ]
    finally:
        queue.close()


def test_a_series_whose_confirm_refuses_one_value_adds_nothing():
    class Picky(ValueControl):
        def confirm(self, request):
            if self._value(request) == 0.5:
                raise RuntimeError("worker gone")
            return super().confirm(request)

    queue = RunQueue(Picky())
    try:
        with pytest.raises(RunRefused, match="worker gone"):
            queue.add_series(request("fixed"), "sources[0].value", "0:0.5:0.25")
        assert queue.view().entries == ()
    finally:
        queue.close()


def test_a_taken_entry_comes_back_without_the_lines(queue):
    entry = queue.add(request("fixed"))
    assert queue.take(entry.id).confirmation == ()


def test_a_series_over_a_setting_changes_that_pick_only_and_keeps_the_rest(queue):
    given = request("fixed", "fixed", tau=0.01)
    entries = queue.add_series(given, "sources[0].value", "0.1;0.2;0.3")
    assert [e.request.roles["sources"][0].settings["value"] for e in entries] == [
        0.1,
        0.2,
        0.3,
    ]
    for entry in entries:
        sent = entry.request
        assert sent.roles["sources"][1] == given.roles["sources"][1]
        assert sent.roles["sources"][0].channel == "lockin1:aux1"
        assert sent.roles["sources"][0].settings["use"] == "fixed"
        assert (sent.values, sent.name, sent.notes) == (given.values, "n", "notes")
    assert given.roles["sources"][0].settings == {
        "use": "fixed"
    }  # the request itself is not touched


def test_a_series_over_a_setting_checks_its_bounds_like_a_parameter(queue):
    values, problem = queue.series_values(request("inner"), "sources[0].points", "1,5")
    assert problem is not None and problem.code == "series-below-min"
    values, problem = queue.series_values(request("inner"), "sources[0].points", "3,5")
    assert values == (3, 5) and problem is None


@pytest.mark.parametrize(
    "uses, target, code",
    [
        (
            ("fixed",),
            "sources[0].start",
            "hidden",
        ),  # start shows for inner and outer only
        (("inner",), "sources[0].value", "hidden"),
        (("fixed",), "sources[0].nothing", "unknown-setting"),
        (("fixed",), "nothing[0].value", "unknown-setting"),
        (("fixed",), "sources.value", "unknown-setting"),  # a list role needs its index
        (("fixed",), "sources[3].value", "not-picked"),
        (("fixed",), "sources[0].use", "not-numeric"),
    ],
)
def test_a_target_that_is_hidden_unknown_or_not_a_number_is_refused_with_its_reason(
    queue, uses, target, code
):
    with pytest.raises(RunRefused) as caught:
        queue.add_series(request(*uses), target, "0:1:0.5")
    assert caught.value.problems[target].code == code
    assert queue.view().entries == ()


def test_a_role_nobody_picked_is_not_a_target(queue):
    given = Request(REF, {})
    with pytest.raises(RunRefused) as caught:
        queue.add_series(given, "sources[0].value", "0,1")
    assert caught.value.problems["sources[0].value"].code == "not-picked"


def test_a_parameter_its_when_hides_is_refused_and_a_shown_one_is_not():
    parameters = (
        {"name": "use", "type": "str", "default": "fixed"},
        {
            "name": "v",
            "type": "float",
            "default": 1.0,
            "when": {"name": "use", "values": ["fixed"]},
        },
    )
    assert _hidden(parameters, {"use": "inner"}, "v") is True
    assert _hidden(parameters, {"use": "fixed"}, "v") is False
    assert _hidden(parameters, {}, "v") is False


def test_the_series_over_a_parameter_still_works_as_before(fake, made):
    queue = made()
    entries = queue.add_series(sweep(), "vds", "0.1; 0.2")
    assert [e.request.values["vds"] for e in entries] == [0.1, 0.2]
    assert all(e.confirmation == () for e in entries)  # this control cannot confirm


def test_a_kept_channel_holds_the_queue_with_its_blocker(control, queue):
    kept = Problem(
        "kept", {"role": "gate", "channel": "m:a", "value": 0.5, "unit": "V"}
    )
    control.blockers = (kept,)
    queue.add(request("fixed"))
    queue.run()
    assert control.started == []
    assert queue.view().held == hold((kept,))
    assert len(queue.view().entries) == 1  # nothing dropped
    control.blockers = ()
    queue.proceed()
    assert len(control.started) == 1


def test_the_control_gives_the_manifest_the_queue_reads_roles_from():
    control = RunControl(object(), FOLDERS, save=None, exports=lambda: [])
    try:
        found = control.spec(REF)
        assert [r.name for r in found.roles][:2] == ["lockin", "sources"]
        assert control.spec("nothing:nothing:nothing") is None
    finally:
        control.close()


def test_a_series_rescans_the_offers_not_once_per_value(control, queue):
    scans = []
    offers = control.offers
    control.offers = lambda: scans.append(1) or offers()
    queue.add_series(request("fixed", "fixed"), "sources[0].value", "0:1:0.25")
    assert len(scans) <= 2  # reading the values, and the first value's fresh look
