"""The run queue's list logic, on a fake control: adding, series, order, differs, holds
and the thread seams. The feeding rules, on real workers, are in test_runqueue_feeding.py.
"""

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from nanoapp_core.experiments import Offer, check_parameters
from tests.harness.entries import experiment_entry
from nanoapp_core.errors import Blocker, RunRefused
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunState, RunResult

SWEEP = "p:sweep"
OTHER = "p:other"
PARAMETERS = {
    SWEEP: (
        {"name": "start", "type": "float", "default": 0.0, "unit": "V"},
        {"name": "stop", "type": "float", "default": 2.0, "unit": "V"},
        {"name": "step", "type": "float", "default": 0.5, "unit": "V", "min": 0.001},
        {
            "name": "vds",
            "type": "float",
            "default": 0.1,
            "unit": "V",
            "min": -1,
            "max": 1,
        },
        {"name": "points", "type": "int", "default": 5, "min": 1, "max": 100},
        {"name": "mode", "type": "str", "default": "a", "choices": ["a", "b"]},
    ),
    OTHER: ({"name": "gate", "type": "float", "default": 0.0, "unit": "V"},),
}
IN_NAME = {SWEEP: ("vds",), OTHER: ()}
TITLES = {SWEEP: "Sweep", OTHER: "Other"}


def offer(ref):
    return Offer(
        ref=ref,
        name=TITLES[ref],
        plugin="p",
        version="1",
        folder=Path("."),
        roles=(),
        parameters=PARAMETERS[ref],
        columns={},
        plots=(),
        in_name=IN_NAME[ref],
        blockers=(),
    )


class FakeControl:
    """What the queue asks of a control, with the ends a test steers."""

    def __init__(self):
        self.listeners = []
        self.free_listeners = []
        self.started = []
        self.blockers = ()
        self.last = None
        self.raises = None
        self.hold_start = None  # an Event `start` waits for
        self.in_start = threading.Event()
        self.offer_calls = 0

    def offers(self):
        self.offer_calls += 1
        return [offer(SWEEP), offer(OTHER)]

    def check(self, request):
        if request.experiment not in PARAMETERS:
            return {}, {}, (Blocker("unknown-experiment", (request.experiment,)),)
        entry = experiment_entry(*PARAMETERS[request.experiment])
        converted, problems = check_parameters(entry, request.values)
        return converted, problems, tuple(self.blockers)

    def view(self):
        return SimpleNamespace(request=self.last)

    def start(self, request):
        self.in_start.set()
        if self.hold_start is not None:
            assert self.hold_start.wait(10)
        if self.raises is not None:
            raise self.raises
        self.started.append(request)
        self.last = request
        return f"run-{len(self.started)}"

    def on_ended(self, listener):
        self.listeners.append(listener)

        def remove():
            if listener in self.listeners:
                self.listeners.remove(listener)

        return remove

    def on_free(self, listener):
        self.free_listeners.append(listener)

        def remove():
            if listener in self.free_listeners:
                self.free_listeners.remove(listener)

        return remove

    def end(self, state=RunState.DONE, error=None, safe=True):
        not_safe = () if safe else ("n: could not be zeroed",)
        result = RunResult("r", state, error, None, safe, not_safe, None)
        for listener in list(self.listeners):
            listener(result)


def sweep(**values):
    return Request(SWEEP, values)


@pytest.fixture
def fake():
    return FakeControl()


@pytest.fixture
def made(fake):
    queues = []

    def build(**kwargs):
        queue = RunQueue(fake, **kwargs)
        queues.append(queue)
        return queue

    yield build
    for queue in queues:
        queue.close()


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
    fake.blockers = (Blocker("no-limits", ("gate",)), Blocker("not-safe", ("a", "b")))
    queue = made()
    queue.add(sweep())
    assert len(queue.view().entries) == 1


def test_adding_works_while_on_and_while_kept(fake, made):
    queue = made()
    queue.add(sweep())
    queue.run()
    assert queue.view().on
    queue.add(sweep(vds="0.3"))
    fake.end(RunState.ABORTED)
    assert queue.view().held == ("stopped", ())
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
        ("", "empty"),
        ("  ", "empty"),
        ("1;abc", "not-a-number"),
        ("1;;2", "not-a-number"),
        ("1:2", "bad-range"),
        ("1:2:3:4", "bad-range"),
        ("1:x:1", "not-a-number"),
        ("0:1:0", "step-zero"),
        ("0:1:-0.1", "step-away"),
        ("1:0:0.1", "step-away"),
    ],
)
def test_a_series_that_cannot_be_read_is_a_problem(made, text, code):
    values, problem = made().series_values(sweep(), "stop", text)
    assert values == () and problem[0] == code


def test_a_series_has_at_most_200_values(made):
    queue = made()
    values, problem = queue.series_values(sweep(), "stop", "0:199:1")
    assert problem is None and len(values) == 200
    values, problem = queue.series_values(sweep(), "stop", "0:200:1")
    assert values == () and problem == ("too-many", (201,))
    values, problem = queue.series_values(sweep(), "stop", "0:1e9:1")
    assert problem[0] == "too-many" and problem[1][0] > 200
    values, problem = queue.series_values(
        sweep(), "stop", ";".join(str(i) for i in range(201))
    )
    assert problem == ("too-many", (201,))
    with pytest.raises(RunRefused):
        queue.add_series(sweep(), "stop", "0:200:1")
    assert queue.view().entries == ()


def test_a_value_outside_the_bounds_is_named(made):
    values, problem = made().series_values(sweep(), "vds", "0.5; 1.5; 2.5; -3")
    assert values == floats(0.5, 1.5, 2.5, -3)
    assert problem == ("above-max", (1.5, 1, "V"))
    values, problem = made().series_values(sweep(), "vds", "-0.5:-1.5:-0.5")
    assert problem == ("below-min", (-1.5, -1, "V"))
    values, problem = made().series_values(sweep(), "step", "0.01;0")
    assert problem == ("below-min", (0.0, 0.001, "V"))


def test_an_int_parameter_takes_whole_values_only(made):
    queue = made()
    values, problem = queue.series_values(sweep(), "points", "1:9:2")
    assert problem is None and values == (1, 3, 5, 7, 9)
    assert all(type(v) is int for v in values)
    values, problem = queue.series_values(sweep(), "points", "3; 4.0; 5")
    assert problem is None and values == (3, 4, 5)
    values, problem = queue.series_values(sweep(), "points", "3; 4.5")
    assert values == () and problem == ("not-an-integer", (4.5,))
    values, problem = queue.series_values(sweep(), "points", "0.5:2.5:1")
    assert problem[0] == "not-an-integer"
    values, problem = queue.series_values(sweep(), "points", "50; 101")
    assert problem == ("above-max", (101, 100, ""))


def test_a_series_needs_a_numeric_parameter_that_exists(made):
    queue = made()
    assert queue.series_values(sweep(), "mode", "a;b") == (
        (),
        ("not-numeric", ("mode",)),
    )
    assert queue.series_values(sweep(), "colour", "1;2") == (
        (),
        ("unknown-parameter", ("colour",)),
    )
    values, problem = queue.series_values(Request("p:nothing", {}), "x", "1")
    assert problem[0] == "unknown-experiment"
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
    assert caught.value.problems["vds"][0] == "above-max"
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
    assert queue.view().held == ("failed", ("broke",))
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
        (RunState.ABORTED, None, True, ("stopped", ())),
        (RunState.FAILED, "It broke.", True, ("failed", ("It broke.",))),
        (RunState.FAILED, None, True, ("failed", ("The run failed.",))),
        (RunState.FAILED, "x", False, ("not-safe", ("n: could not be zeroed",))),
        (RunState.ABORTED, None, False, ("not-safe", ("n: could not be zeroed",))),
        (RunState.DONE, None, False, ("not-safe", ("n: could not be zeroed",))),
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
    fake.blockers = (Blocker("no-limits", ("gate",)),)
    fake.end()
    assert queue.view().held == ("refused", ((Blocker("no-limits", ("gate",)),), {}))
    assert [e.id for e in queue.view().entries] == [second.id]
    queue.proceed()
    assert queue.view().held == ("refused", ((Blocker("no-limits", ("gate",)),), {}))
    fake.blockers = (Blocker("not-safe", ("a", "b")),)
    queue.proceed()
    assert queue.view().held == ("not-safe", ((Blocker("not-safe", ("a", "b")),), {}))
    fake.blockers = ()
    queue.proceed()
    assert len(fake.started) == 2 and queue.view().on and queue.view().held is None


def test_a_run_going_is_never_a_hold_and_a_second_start_is_never_made(fake, made):
    queue = made()
    queue.add(sweep())
    fake.blockers = (Blocker("run-active", ("Sweep",)),)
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
    fake.check = lambda request: ({}, {"step": ("below-min", (0.0, 0.001, "V"))}, ())
    fake.end()
    held = queue.view().held
    assert held == ("refused", ((), {"step": ("below-min", (0.0, 0.001, "V"))}))
    assert [e.id for e in queue.view().entries] == [second.id]


def test_a_start_that_raises_holds_with_a_structured_error(fake, made):
    queue = made()
    queue.add(sweep())
    queue.add(sweep(vds="0.2"))
    queue.run()
    fake.raises = RuntimeError("boom")
    fake.end()
    assert queue.view().held == (
        "refused",
        ((), {"": ("error", ("RuntimeError: boom",))}),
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
    fake.blockers = (Blocker("run-active", ("Sweep",)),)  # the last run is still ending
    queue.run()
    assert queue.view().on and fake.started == []
    assert queue.stop() is True
    view = queue.view()
    assert view.held == ("stopped", ()) and not view.on and len(view.entries) == 2
    fake.blockers = ()
    fake.end()
    assert fake.started == [] and queue.view().held == ("stopped", ())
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
    assert fake.started == [] and view.held == ("stopped", ()) and not view.on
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
