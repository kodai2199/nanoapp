"""A series over the instruments' temperature (M9.1 P16), on fake control: each step first sets
the controller and waits until the temperature holds, then starts its runs; no run is queued
for the wait. A wait that times out holds the queue with the sentence, and the step's run
waits first; a Stop ends it. The cap of 200 counts the series' runs only."""

import itertools
import time
from types import SimpleNamespace

from dataclasses import replace

import pytest

from nanoapp_core import runqueue
from nanoapp_core.runcontrol import Described, Pick
from nanoapp_core.errors import Refused, RunRefused
from nanoapp_core.runstate import RunState
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import RoleSpec

from core_support.lend import until
from core_support.queue_rig import FakeControl, sweep

FAST = {"tolerance": "0.5", "dwell": "0.05", "timeout": "30"}


class HeatControl(FakeControl):
    """The fake control, on a set of instruments with temperature controllers and a
    thermometer the test steers."""

    def __init__(self, channels=("cryo:sample",)):
        super().__init__()
        self.channels = channels
        self.heard = []  # the set points sent, in order
        self.stopped = []  # the channels whose walk was ended
        self.reading = 300.0
        self.refuses = None
        self.last_set = None  # the last set asked, by the queue or by hand

    def channels_of(self, kind):
        return self.channels if kind == "TemperatureController" else ()

    def set_temperature(self, channel, value, made_on):
        if self.refuses is not None:
            raise self.refuses
        self.heard.append((channel, value))
        self.last_set = object()
        return self.last_set

    def asked(self, channel):
        return self.last_set

    def walking(self, channel):
        return False

    def leave_temperature(self):
        pass

    def stop_temperature(self, channel, asked):
        self.stopped.append(channel)
        if self.refuses is not None:
            raise self.refuses

    def temperature(self, channel):
        return self.reading, time.monotonic()

    def unconnected(self, channel):
        return None


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(runqueue, "_SETTLE_EVERY", 0.01)


@pytest.fixture
def heat():
    return HeatControl()


@pytest.fixture
def queue(heat):
    built = runqueue.RunQueue(heat, keep_awake=lambda *a, **k: (None, None))
    yield built
    built.close()


def refs(queue):
    return [e.request.experiment for e in queue.view().entries if e.kind == "run"]


def test_the_instruments_temperature_is_offered_after_the_shared_parameters(
    heat, queue
):
    a, b = queue.add(sweep()), queue.add(sweep())
    assert queue.shared_targets([a.id, b.id])[-1] == "temperature"
    assert queue.shared_targets([a.id, b.id])[:-1] == (
        "start",
        "stop",
        "step",
        "vds",
        "points",
    )
    heat.channels = ()
    assert "temperature" not in queue.shared_targets([a.id, b.id])


def test_a_step_is_its_runs_and_the_first_carries_what_its_wait_needs(queue):
    entries = queue.add_series(
        sweep(), "temperature", "100; 200", controller="cryo:sample"
    )
    assert [e.request.experiment for e in entries] == [sweep().experiment] * 2
    assert entries[0].request.values == {}  # the run is left as it was
    block = entries[0].request.series
    assert block["value"] == {"name": "temperature", "unit": "K", "set": 100.0}
    assert block["settle"] == {
        "channel": "cryo:sample",
        "tolerance": 0.1,
        "dwell": 60.0,
        "timeout": 1800.0,
    }
    assert entries[1].request.series["step"] == 2


def test_every_run_of_a_step_carries_its_wait(queue):
    a, b = queue.add(sweep(stop="1")), queue.add(sweep(stop="2"))
    entries = queue.repeat_series(
        [a.id, b.id],
        "temperature",
        "100, 200",
        wait_between=True,
        settle=FAST,
        controller="cryo:sample",
    )
    assert [e.request.series["value"]["set"] for e in entries] == [100, 100, 200, 200]
    assert all("settle" in e.request.series for e in entries)
    assert entries[0].request.series["settle"]["dwell"] == 0.05
    view = queue.view().entries
    assert [e.kind for e in view] == ["run", "run", "hold", "run", "run"]


def test_only_the_controller_chosen_is_driven(heat, queue):
    heat.channels = ("cryo:sample", "other:sample")
    queue.add_series(
        sweep(),
        "temperature",
        "100",
        settle=FAST,
        controller="other:sample",
        made_on={"other": ("sim-cryostat", "CRYO::2")},
    )
    entry = queue.view().entries[0].request
    assert entry.series["settle"]["channel"] == "other:sample"
    assert entry.made_on == {"other": ("sim-cryostat", "CRYO::2")}
    queue.run()
    until(lambda: heat.heard, "the set point")
    assert heat.heard == [("other:sample", 100.0)]


@pytest.mark.parametrize(
    "channel, code",
    [("", "missing-role"), ("gone:sample", "not-on-instruments")],
)
def test_a_controller_is_never_picked_here(heat, queue, channel, code):
    with pytest.raises(RunRefused) as refused:
        queue.add_series(sweep(), "temperature", "100", controller=channel)
    assert refused.value.problems["temperature"].code == code
    assert not queue.view().entries and not heat.heard


@pytest.mark.parametrize(
    "role, kind, refused",
    [("controller", "TemperatureController", False), ("probe", "Raw", True)],
)
def test_only_the_runs_own_controller_shares_the_controllers_channel(
    heat, queue, role, kind, refused
):
    described = Described("Read", (), (), (RoleSpec(role, kind),))
    request = replace(sweep(), roles={role: Pick("cryo:sample")}, described=described)
    found = queue.controller_problem([request], "cryo:sample")
    assert (found is not None and found.code == "used-twice") is refused


def test_a_new_confirmation_releases_no_waiting_run(heat, queue):
    old = {"cryo": ("sim-cryostat", "CRYO::0")}
    waiting = queue.add(replace(sweep(), made_on=old))
    with pytest.raises(RunRefused) as refused:  # two instruments under one name
        queue.repeat_series(
            [waiting.id],
            "temperature",
            "100",
            controller="cryo:sample",
            made_on={"cryo": ("sim-cryostat", "CRYO::9")},
        )
    assert refused.value.problems["temperature"].code == "instrument-replaced"
    [entry] = queue.view().entries
    assert entry.request.made_on == old and not entry.request.series


def test_a_controller_gone_while_the_step_waited_in_line_is_not_set(heat, queue):
    queue.add_series(sweep(), "temperature", "100", controller="cryo:sample")
    heat.channels = ("other:sample",)
    queue.run()
    until(lambda: queue.view().held is not None, "a hold")
    assert "not-on-instruments" in str(queue.view().held.facts) and not heat.heard


def test_without_a_controller_temperature_is_no_parameter(heat, queue):
    heat.channels = ()
    assert queue.series_values(sweep(), "temperature", "100")[1] == Problem(
        "series-unknown-parameter", {"parameter": "temperature"}
    )
    assert not queue.sets_temperature(sweep(), "temperature")


def test_the_values_are_checked_against_the_targets_bounds(queue):
    assert (
        queue.series_values(sweep(), "temperature", "-5")[1].code == "series-below-min"
    )
    assert queue.series_values(sweep(), "temperature", "10:30:10") == (
        (10, 20, 30),
        None,
    )


@pytest.mark.parametrize("dwell", ["30", "40"])
def test_a_time_limit_no_longer_than_the_dwell_could_never_pass(queue, dwell):
    given = {"dwell": dwell, "timeout": "30"}
    found = queue.series_values(sweep(), "temperature", "100", given)[1]
    assert (found.code, found.facts["dwell"]) == ("settle-limit", float(dwell))


@pytest.mark.parametrize(
    "given, problem",
    [
        ({"tolerance": "-1"}, (0, "K")),
        ({"dwell": "-1"}, (0, "s")),
        ({"timeout": "0.5"}, (1, "s")),
    ],
)
def test_the_settle_settings_are_checked(queue, given, problem):
    found = queue.series_values(sweep(), "temperature", "100", given)[1]
    low, unit = problem
    assert found.code == "settle-below-min"
    assert (found.facts["min"], found.facts["unit"]) == (low, unit)
    with pytest.raises(RunRefused) as refused:
        queue.add_series(
            sweep(), "temperature", "100", settle=given, controller="cryo:sample"
        )
    assert refused.value.problems["temperature"] == found
    assert queue.view().entries == ()


def test_a_setting_that_is_no_number_is_said_so_and_other_series_ignore_them(queue):
    found = queue.series_values(sweep(), "temperature", "100", {"dwell": "x"})[1]
    assert found == Problem("series-not-a-number", {"value": "x"})
    assert queue.series_values(sweep(), "vds", "0.1", {"dwell": "x"})[1] is None


def test_the_cap_of_200_counts_the_runs_of_the_series_only(queue):
    assert queue.series_runs([sweep()], "temperature", 100) == 100
    assert queue.series_runs([sweep(), sweep()], "temperature", 100) == 200
    assert (
        len(
            queue.add_series(
                sweep(), "temperature", "1:200:1", controller="cryo:sample"
            )
        )
        == 200
    )
    queue.clear()
    with pytest.raises(RunRefused) as refused:
        queue.add_series(sweep(), "temperature", "1:201:1", controller="cryo:sample")
    assert refused.value.problems["temperature"] == Problem(
        "series-too-many", {"count": 201}
    )


def test_a_step_sets_the_controller_waits_and_starts_its_run(heat, queue):
    queue.add_series(
        sweep(), "temperature", "100; 200", settle=FAST, controller="cryo:sample"
    )
    heat.reading = 99.8
    queue.run()
    until(lambda: heat.started, "the first run")
    assert heat.heard == [("cryo:sample", 100.0)]
    assert [r.experiment for r in heat.started] == [sweep().experiment]
    heat.reading = 199.9
    heat.end(RunState.DONE)
    until(lambda: len(heat.started) == 2, "the second run")
    assert heat.heard == [("cryo:sample", 100.0), ("cryo:sample", 200.0)]
    heat.end(RunState.DONE)
    until(lambda: not queue.view().on, "the queue to end")
    assert queue.view().settling is None


def test_nothing_starts_while_the_temperature_is_away_and_the_queue_says_so(
    heat, queue
):
    queue.add_series(
        sweep(), "temperature", "80", settle=FAST, controller="cryo:sample"
    )
    heat.reading = 79.2
    queue.run()
    until(lambda: queue.view().settling is not None, "the wait to show")
    assert queue.view().settling == Problem(
        "settling", {"target": 80.0, "temperature": {"en": "79.2", "it": "79,2"}}
    )
    assert queue.view().on and heat.started == []
    heat.reading = 79.9
    until(lambda: heat.started, "the run, once the temperature holds")
    assert queue.view().settling is None


def test_a_reading_that_leaves_the_band_starts_the_dwell_again(heat, queue):
    queue.add_series(
        sweep(),
        "temperature",
        "80",
        settle={**FAST, "dwell": "0.3", "tolerance": "0.5"},
        controller="cryo:sample",
    )
    heat.reading = 80.0
    queue.run()
    until(lambda: queue.view().settling is not None, "the wait")
    heat.reading = 82.0  # out before the dwell is over
    until(
        lambda: queue.view().settling.facts["temperature"]["en"] == "82.0", "a reading"
    )
    assert heat.started == []
    heat.reading = 80.0
    until(lambda: heat.started, "the run")


def test_a_reading_that_is_gone_and_comes_back_by_itself_holds_nothing(heat, queue):
    queue.add_series(
        sweep(), "temperature", "80", settle=FAST, controller="cryo:sample"
    )
    heat.reading = None  # the link is up: there is just no value for now
    queue.run()
    until(lambda: queue.view().settling is not None, "the wait")
    assert queue.view().held is None and heat.started == []
    heat.reading = 80.0
    until(lambda: heat.started, "the run")
    assert queue.view().held is None


def test_a_timeout_holds_the_queue_with_the_sentence_and_the_run_waits(heat, queue):
    queue.add_series(
        sweep(),
        "temperature",
        "80",
        settle={**FAST, "timeout": "1"},
        controller="cryo:sample",
    )
    heat.reading = 79.2
    queue.run()
    until(lambda: queue.view().held is not None, "the hold")
    view = queue.view()
    assert view.held.code == "held-failed"
    assert view.held.facts["error"] == {
        "en": "79.2 K, not within 0.5 K of 80 K after 1 s",
        "it": "79,2 K, non entro 0,5 K da 80 K dopo 1 s",
    }
    assert not view.on and view.settling is None
    assert heat.started == [] and refs(queue) == [sweep().experiment]
    heat.reading = 80.0  # Continue tries the step again
    queue.proceed(queue.view().hold)
    until(lambda: heat.started, "the run after Continue")
    assert heat.heard == [("cryo:sample", 80.0)] * 2


def test_the_sentence_reads_in_minutes_from_a_minute_on():
    said = runqueue._not_settled(79.2, 80, {"tolerance": 0.1, "timeout": 1800})
    assert said == {
        "en": "79.2 K, not within 0.1 K of 80 K after 30 min",
        "it": "79,2 K, non entro 0,1 K da 80 K dopo 30 min",
    }


def test_a_stop_during_the_wait_holds_the_queue_and_the_run_waits(heat, queue):
    queue.add_series(
        sweep(), "temperature", "80", settle=FAST, controller="cryo:sample"
    )
    heat.reading = 70.0
    queue.run()
    until(lambda: queue.view().settling is not None, "the wait")
    assert queue.stop()
    until(lambda: queue.view().held is not None, "the hold")
    assert queue.view().held == Problem("held-stopped")
    assert queue.view().settling is None
    assert heat.started == [] and refs(queue) == [sweep().experiment]


def test_clearing_the_queue_ends_the_wait_and_starts_nothing(heat, queue):
    queue.add_series(
        sweep(), "temperature", "80", settle=FAST, controller="cryo:sample"
    )
    heat.reading = 70.0
    queue.run()
    until(lambda: queue.view().settling is not None, "the wait")
    queue.clear()
    until(lambda: not queue.view().on, "the queue to switch off")
    assert heat.started == [] and queue.view().settling is None


def test_hold_after_the_run_works_during_the_wait(heat, queue):
    queue.add_series(
        sweep(), "temperature", "80; 90", settle=FAST, controller="cryo:sample"
    )
    heat.reading = 70.0
    queue.run()
    until(lambda: queue.view().settling is not None, "the wait")
    queue.hold_after(True)
    heat.reading = 80.0
    until(lambda: heat.started, "the run")
    heat.end(RunState.DONE)
    assert queue.view().held == Problem("held-point")
    assert len(heat.started) == 1


def test_a_controller_that_refuses_holds_the_queue_with_its_reason(heat, queue):
    heat.refuses = Refused(Problem("beyond-limit", {"value": 400.0}))
    queue.add_series(
        sweep(), "temperature", "500", settle=FAST, controller="cryo:sample"
    )
    queue.run()
    held = queue.view().held
    assert held.code == "held-refused"
    assert held.facts["problems"][""]["code"] == "beyond-limit"
    assert heat.started == [] and refs(queue) == [sweep().experiment]


def test_a_series_over_another_parameter_does_not_take_a_steps_temperature(queue):
    steps = queue.add_series(
        sweep(), "temperature", "100; 200", controller="cryo:sample"
    )
    with pytest.raises(RunRefused) as refused:
        queue.repeat_series([e.id for e in steps], "stop", "1; 2")
    assert refused.value.problems["stop"].code == "series-temperature-step"
    assert [e.id for e in queue.view().entries] == [e.id for e in steps]


@pytest.mark.parametrize("away", [False, True])
def test_a_later_run_of_a_step_dwells_only_if_the_temperature_was_left(
    heat, queue, monkeypatch, away
):
    a, b = queue.add(sweep()), queue.add(sweep())
    queue.repeat_series(
        [a.id, b.id], "temperature", "80", settle=FAST, controller="cryo:sample"
    )
    waits = []
    real = queue._hold_temperature

    def counted(series, there):
        looks = []
        monkeypatch.setattr(
            heat,
            "temperature",
            lambda channel: (looks.append(1) or heat.reading, time.monotonic()),
        )
        if waits and away:  # it left the band during the run before
            monkeypatch.setattr(
                heat,
                "temperature",
                lambda channel: (
                    looks.append(1) or (90.0 if len(looks) == 1 else 80.0),
                    time.monotonic(),
                ),
            )
        try:
            return real(series, there)
        finally:
            waits.append(len(looks))

    monkeypatch.setattr(queue, "_hold_temperature", counted)
    heat.reading = 80.0
    queue.run()
    until(lambda: len(heat.started) == 1, "the first run")
    heat.end(RunState.DONE)
    until(lambda: len(heat.started) == 2, "the second run")
    assert heat.heard == [("cryo:sample", 80.0)] * 2
    assert waits[0] > 1
    assert (waits[1] > 2) is away and (waits[1] == 1) is not away


def test_a_clear_as_the_time_runs_out_gives_the_temperature_up(heat, queue):
    queue.add_series(
        sweep(),
        "temperature",
        "80",
        settle={**FAST, "timeout": "1"},
        controller="cryo:sample",
    )
    heat.reading = 70.0
    heat.leave_temperature = queue.clear  # the wait has its answer: a time-out
    queue.run()
    until(lambda: heat.stopped, "the walk ended")
    assert heat.stopped == ["cryo:sample"] and heat.started == []


def test_continue_after_a_dwell_that_was_not_finished_dwells_again(
    heat, queue, monkeypatch
):
    there = []
    real = queue._hold_temperature
    monkeypatch.setattr(
        queue,
        "_hold_temperature",
        lambda series, held: (there.append(held), real(series, held))[1],
    )
    settle = {**FAST, "dwell": "0.99", "timeout": "1"}
    queue.add_series(
        sweep(), "temperature", "80", settle=settle, controller="cryo:sample"
    )
    seen = itertools.cycle([80.0, 80.0, 300.0])  # it arrives and does not stay
    monkeypatch.setattr(
        heat, "temperature", lambda channel: (next(seen), time.monotonic())
    )
    queue.run()
    until(lambda: queue.view().held is not None, "the hold")
    queue.proceed(queue.view().hold)
    until(lambda: len(there) == 2, "the wait again")
    assert there == [False, False] and heat.started == []


def test_a_reading_that_comes_no_more_does_not_finish_the_dwell(heat, queue):
    """An instrument that hangs keeps its last reading on show."""
    heat.reading = 80.0
    heat.temperature = lambda channel: (heat.reading, 1.0)  # always the same one
    settle = {**FAST, "timeout": "1"}
    queue.add_series(
        sweep(), "temperature", "80", settle=settle, controller="cryo:sample"
    )
    queue.run()
    until(lambda: queue.view().held is not None, "the hold")
    assert queue.view().held.code == "held-failed" and heat.started == []


def test_a_set_point_typed_as_the_wait_ends_holds_the_queue(heat, queue, monkeypatch):
    real = queue._hold_temperature

    def then_by_hand(*told):
        answer = real(*told)
        heat.last_set = object()
        return answer

    monkeypatch.setattr(queue, "_hold_temperature", then_by_hand)
    heat.reading = 80.0
    queue.add_series(
        sweep(), "temperature", "80", settle=FAST, controller="cryo:sample"
    )
    queue.run()
    until(lambda: queue.view().held is not None, "the hold")
    found = queue.view().held.facts["problems"][""]
    assert found["code"] == "temperature-set" and heat.started == []


def test_continue_is_refused_while_another_channel_walks(heat, queue):
    """Only the step's own walk is waited for again."""
    settle = {**FAST, "timeout": "1"}
    queue.add_series(
        sweep(), "temperature", "80", settle=settle, controller="cryo:sample"
    )
    queue.run()
    until(lambda: queue.view().held is not None, "the time-out")
    heat.blockers = [Problem("instruments-busy")]
    hold = queue.view().hold
    queue.proceed(hold)
    until(lambda: queue.view().held and queue.view().hold != hold, "the refusal")
    assert queue.view().held.code == "held-refused" and len(heat.heard) == 1


@pytest.mark.parametrize("every", [1.0, 5.0])
@pytest.mark.parametrize("steady", [1, 10])
def test_time_with_no_new_reading_does_not_count_toward_the_dwell(
    heat, queue, monkeypatch, every, steady
):
    """A read that hangs, or a computer that sleeps, saw nothing. A slow controller is no gap."""
    now, seen = [0.0], [0.0]
    monkeypatch.setattr(
        runqueue, "_SETTLE_EVERY", 0
    )  # the clock here is not the wall's
    monkeypatch.setattr(
        runqueue, "time", SimpleNamespace(**{**vars(time), "monotonic": lambda: now[0]})
    )
    reads = iter([every] * steady + [700.0] + [every] * 1000)

    def temperature(channel):
        now[0] += next(reads)  # the next reading, that much later
        seen[0] += 1
        return 80.0, now[0]

    monkeypatch.setattr(heat, "temperature", temperature)
    settle = {"tolerance": "0.5", "dwell": "600", "timeout": "100000"}
    queue.add_series(
        sweep(), "temperature", "80", settle=settle, controller="cryo:sample"
    )
    queue.run()
    until(lambda: heat.started, "the start")
    assert 600 / every <= seen[0] <= 600 / every + 5
