"""A series over the instruments' temperature (M8.1 R6, P5), on fake control: each step starts
with an ordinary queued Set temperature run, then the step's runs; the 200 cap counts them;
a Set temperature that failed holds the queue and goes back first (Continue retries it,
Remove skips it)."""

import pytest

from nanoapp_core.errors import RunRefused
from nanoapp_core.experiments import Offer, check_parameters
from nanoapp_core.runstate import RunState
from nanoapp_core.formcheck import Pick
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ParamSpec

from core_support.queue_rig import FakeControl, sweep
from tests.harness.entries import experiment_entry

HEAT = "temperature:set_temperature"
PARAMETERS = (
    ParamSpec.from_data(
        {"name": "target", "type": "float", "default": 300.0, "unit": "K", "min": 0}
    ),
    ParamSpec.from_data(
        {"name": "dwell", "type": "float", "default": 60.0, "unit": "s"}
    ),
)


class HeatControl(FakeControl):
    """The fake control, on a set of instruments with temperature controllers and the plugin."""

    def __init__(self, channels=("cryo:sample",), plugin=True):
        super().__init__()
        self.channels, self.plugin = channels, plugin

    def offers(self):
        found = super().offers()
        if self.plugin:
            found.append(
                Offer(
                    ref=HEAT,
                    name="Set temperature",
                    plugin="temperature",
                    version="1",
                    folder=found[0].folder,
                    roles=(("controller", "TemperatureController"),),
                    parameters=PARAMETERS,
                    columns={},
                    plots=(),
                    in_name=("target",),
                    blockers=(),
                )
            )
        return found

    def check(self, request):
        if request.experiment != HEAT:
            return super().check(request)
        converted, problems = check_parameters(
            experiment_entry(*PARAMETERS), request.values
        )
        return converted, problems, tuple(self.blockers)

    def channels_of(self, kind):
        return self.channels if kind == "TemperatureController" else ()


@pytest.fixture
def heat():
    return HeatControl()


@pytest.fixture
def queue(heat):
    from nanoapp_core.runqueue import RunQueue

    built = RunQueue(heat, keep_awake=lambda *a, **k: (None, None))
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


def test_each_step_starts_with_a_set_temperature_then_the_steps_runs(queue):
    entries = queue.add_series(sweep(), "temperature", "100; 200")
    assert [e.request.experiment for e in entries] == [HEAT, sweep().experiment] * 2
    first = entries[0].request
    assert first.values == {"target": 100.0}
    assert first.roles == {"controller": Pick("cryo:sample")}
    assert entries[2].request.values == {"target": 200.0}
    assert entries[1].request.values == {}  # the step's own run is left as it was
    block = {
        "id": entries[0].request.series["id"],
        "step": 1,
        "of": 2,
        "value": {"name": "temperature", "unit": "K", "set": 100.0},
    }
    assert first.series == entries[1].request.series == block
    assert entries[3].request.series["step"] == 2


def test_a_repeat_over_temperature_keeps_the_runs_of_a_step_after_its_set_temperature(
    queue,
):
    a, b = queue.add(sweep(stop="1")), queue.add(sweep(stop="2"))
    entries = queue.repeat_series(
        [a.id, b.id], "temperature", "100, 200", wait_between=True
    )
    assert [e.request.experiment for e in entries].count(HEAT) == 2
    view = queue.view().entries
    assert [e.kind for e in view] == ["run"] * 3 + ["hold"] + ["run"] * 3
    assert [e.request.values.get("stop") for e in view if e.kind == "run"] == [
        None,
        "1",
        "2",
        None,
        "1",
        "2",
    ]


def test_with_several_controllers_the_first_is_used(heat, queue):
    heat.channels = ("cryo:sample", "other:sample")
    assert queue.controllers() == ("cryo:sample", "other:sample")
    assert queue.series_note("temperature") == Problem(
        "temperature-first-controller", {"channel": "cryo:sample"}
    )
    assert queue.series_note("vds") is None
    entries = queue.add_series(sweep(), "temperature", "100")
    assert entries[0].request.roles == {"controller": Pick("cryo:sample")}


def test_with_one_controller_there_is_nothing_to_say(queue):
    assert queue.series_note("temperature") is None


def test_without_the_temperature_plugin_the_series_is_refused(heat, queue):
    heat.plugin = False
    values, problem = queue.series_values(sweep(), "temperature", "100")
    assert problem == Problem("temperature-plugin-missing")
    with pytest.raises(RunRefused) as refused:
        queue.add_series(sweep(), "temperature", "100")
    assert refused.value.problems == {
        "temperature": Problem("temperature-plugin-missing")
    }
    assert queue.view().entries == ()


def test_without_a_controller_temperature_is_no_parameter(heat, queue):
    heat.channels = ()
    assert queue.series_values(sweep(), "temperature", "100")[1] == Problem(
        "series-unknown-parameter", {"parameter": "temperature"}
    )


def test_the_values_are_checked_against_the_targets_bounds(queue):
    assert (
        queue.series_values(sweep(), "temperature", "-5")[1].code == "series-below-min"
    )
    assert queue.series_values(sweep(), "temperature", "10:30:10") == (
        (10, 20, 30),
        None,
    )


def test_the_cap_of_200_counts_the_set_temperature_runs(queue):
    assert queue.series_runs([sweep()], "temperature", 100) == 200
    assert queue.series_runs([sweep(), sweep()], "temperature", 100) == 300
    assert queue.series_runs([sweep()], "vds", 100) == 100
    assert len(queue.add_series(sweep(), "temperature", "1:100:1")) == 200
    with pytest.raises(RunRefused) as refused:
        queue.add_series(sweep(), "temperature", "1:101:1")
    assert refused.value.problems["temperature"] == Problem(
        "series-too-many", {"count": 202}
    )
    assert len(queue.view().entries) == 200


def test_a_failed_set_temperature_holds_the_queue_and_the_steps_runs_wait(heat, queue):
    queue.add_series(sweep(), "temperature", "100; 200")
    queue.run()
    assert [r.experiment for r in heat.started] == [HEAT]
    heat.end(RunState.FAILED, "79.2 K, not within 0.1 K of 80 K after 30 min")
    view = queue.view()
    assert view.held == Problem(
        "held-failed", {"error": "79.2 K, not within 0.1 K of 80 K after 30 min"}
    )
    assert [r.experiment for r in heat.started] == [HEAT]
    assert refs(queue) == [HEAT, sweep().experiment, HEAT, sweep().experiment]


def test_continue_retries_the_set_temperature_that_failed(heat, queue):
    queue.add_series(sweep(), "temperature", "100; 200")
    queue.run()
    heat.end(RunState.FAILED, "x")
    assert queue.view().position is None
    queue.proceed()
    assert [r.experiment for r in heat.started] == [HEAT, HEAT]
    assert heat.started[1].values == {"target": 100.0}
    heat.end(RunState.DONE)
    assert [r.experiment for r in heat.started][2:] == [sweep().experiment]


def test_remove_skips_the_set_temperature_that_failed(heat, queue):
    queue.add_series(sweep(), "temperature", "100; 200")
    queue.run()
    heat.end(RunState.FAILED, "x")
    queue.remove(queue.view().entries[0].id)
    queue.proceed()
    assert [r.experiment for r in heat.started] == [HEAT, sweep().experiment]


def test_a_stopped_set_temperature_goes_back_first_too(heat, queue):
    queue.add_series(sweep(), "temperature", "100")
    queue.run()
    heat.end(RunState.STOPPED, "x")
    assert queue.view().held == Problem("held-stopped")
    assert refs(queue) == [HEAT, sweep().experiment]


def test_a_run_that_failed_without_a_series_is_still_gone(heat, queue):
    a = queue.add(sweep())
    queue.add(sweep(stop="3"))
    queue.run()
    heat.end(RunState.FAILED, "x")
    assert a.id not in [e.id for e in queue.view().entries]
