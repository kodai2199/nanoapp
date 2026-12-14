"""M8.1 F3, R8: the simulated cryostat, and the temperature kind driven end to end."""

import math

import pytest

from nanoapp_sdk import ParameterError, experiment, kinds, testing


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def cryostat(**kwargs):
    clock = Clock()
    return testing.SimCryostat(noise=0, clock=clock, **kwargs), clock


def test_it_starts_at_300_kelvin_and_plays_the_temperature_kind():
    cold, _ = cryostat()
    assert issubclass(testing.SimCryostat, kinds.TemperatureController)
    assert cold.read_temperature("sample") == 300.0
    assert cold.history == []


def test_the_temperature_follows_the_set_point_with_a_first_order_lag():
    cold, clock = cryostat(time_constant=10.0)
    cold.set_temperature("sample", 100.0)
    assert cold.history == [("sample", 100.0)]
    assert cold.read_temperature("sample") == 300.0  # no time has passed
    clock.now = 10.0  # one time constant: 63.2 % of the way
    assert cold.read_temperature("sample") == pytest.approx(
        100.0 + 200.0 * math.exp(-1)
    )
    clock.now = 1000.0
    assert cold.read_temperature("sample") == pytest.approx(100.0)


def test_a_new_set_point_starts_from_where_the_temperature_is():
    cold, clock = cryostat(time_constant=10.0)
    cold.set_temperature("sample", 100.0)
    clock.now = 10.0
    middle = cold.read_temperature("sample")
    cold.set_temperature("sample", 200.0)
    assert cold.read_temperature("sample") == pytest.approx(middle)
    clock.now = 20.0
    assert cold.read_temperature("sample") == pytest.approx(
        200.0 + (middle - 200.0) * math.exp(-1)
    )


def test_a_zero_time_constant_follows_at_once():
    cold, _ = cryostat(time_constant=0)
    cold.set_temperature("sample", 80.0)
    assert cold.read_temperature("sample") == 80.0


def test_noise_is_small_and_repeatable_by_seed():
    first = testing.SimCryostat(seed=3, time_constant=0)
    second = testing.SimCryostat(seed=3, time_constant=0)
    for meter in (first, second):
        meter.set_temperature("sample", 80.0)
    readings = [first.read_temperature("sample") for _ in range(20)]
    assert readings == [second.read_temperature("sample") for _ in range(20)]
    assert len(set(readings)) > 1 and all(abs(r - 80.0) < 0.1 for r in readings)


def test_a_channel_it_does_not_have_is_refused():
    cold, _ = cryostat()
    with pytest.raises(ValueError, match="sample"):
        cold.read_temperature("b")


@experiment(name="Cool", columns={"t": "K"})
def cool(run, controller: kinds.TemperatureController):
    controller.set_temperature(303.0)
    run.emit(t=controller.read_temperature())


def test_a_run_sets_the_point_under_its_limits_and_keeps_it_at_the_end():
    cold = testing.SimCryostat(noise=0, time_constant=0)
    result = testing.start(
        cool,
        roles={"controller": (cold, "sample")},
        limits={"max_rate": 600.0, "max_temperature": 350.0},  # 10 K a second
    ).wait()
    assert result.state == "done"
    assert cold.history == [("sample", 303.0)]  # 3 K is under one step of 10 K
    assert result.points == [{"t": 303.0}]  # kept: nothing walked it back


def test_a_run_above_max_temperature_fails_and_the_cryostat_is_not_touched():
    cold = testing.SimCryostat(noise=0)
    result = testing.start(
        cool,
        roles={"controller": (cold, "sample")},
        limits={"max_temperature": 301.0},
    ).wait()
    assert (result.state, result.error.type) == ("failed", "LimitError")
    assert cold.history == []


def test_a_max_rate_of_zero_is_refused_before_the_run_starts():
    with pytest.raises(ParameterError, match="max_rate"):
        testing.start(
            cool,
            roles={"controller": (testing.SimCryostat(), "sample")},
            limits={"max_rate": 0},
        ).wait()
