# --8<-- [start:test]
import pytest

from iv_curve import iv_curve
from nanoapp_sdk import testing
from nanoapp_sdk.errors import ParameterError


def sweep(**params):
    # The simulated source meter's channel c is a diode: the IV curve of something real.
    smu = testing.SimSourceMeter(noise=0)
    params = {"settle": 0, **params}  # no need to wait for a simulated meter
    result = testing.run(iv_curve, roles={"smu": (smu, "c")}, params=params)
    return result, smu


def test_the_sweep_goes_from_start_to_stop():
    result, _ = sweep(start=-0.5, stop=1.0, points=7)
    assert result.state == "done"
    assert len(result.points) == 7
    assert result.points[0]["v"] == -0.5
    assert result.points[-1]["v"] == 1.0


def test_the_curve_of_a_diode_is_small_below_zero_and_steep_above():
    result, _ = sweep()
    amps = {round(point["v"], 2): point["i"] for point in result.points}
    assert len(result.points) == 39
    assert all(amps[v] < 0 for v in (-1.0, -0.5, -0.05))
    assert all(abs(amps[v]) < 1e-9 for v in (-1.0, -0.5, -0.05))
    assert amps[0.5] > 1e-6
    assert amps[0.7] > 100 * amps[0.5]  # steep, not a line
    assert amps[0.9] > 1e-3
    assert amps[0.9] < 0.01
    rising = [point["i"] for point in result.points]
    assert rising == sorted(rising)


def test_a_normal_sweep_stays_within_the_limit():
    result, _ = sweep()
    assert result.state == "done"
    assert len(result.points) == 39
    assert all(abs(point["i"]) <= 1e-2 for point in result.points)


def test_a_low_limit_ends_the_sweep_where_the_diode_conducts():
    result, _ = sweep(limit=1e-6)
    assert result.state == "done"
    assert 0.3 < result.points[-1]["v"] < 0.6
    assert abs(result.points[-1]["i"]) > 1e-6
    assert "limit" in result.log[-1]


def test_both_ends_are_exact():
    result, _ = sweep(start=0, stop=1, points=7)
    assert result.points[0]["v"] == 0.0
    assert result.points[-1]["v"] == 1.0


def test_stop_leaves_the_output_at_zero():
    smu = testing.SimSourceMeter()
    result = testing.run(iv_curve, roles={"smu": (smu, "c")}, stop_after=5)
    assert result.state == "aborted"
    assert len(result.points) == 5
    assert smu.voltages["c"] == 0.0


def test_a_parameter_out_of_limits_is_refused():
    with pytest.raises(ParameterError):
        testing.run(iv_curve, params={"points": 1})


def test_a_reading_over_the_limit_ends_the_sweep():
    class Over(testing.SimSourceMeter):
        def measure_current(self, channel):
            return 1.0

    smu = Over()
    result = testing.run(iv_curve, roles={"smu": (smu, "c")})
    assert result.state == "done"
    assert len(result.points) == 1
    assert result.points[-1]["i"] == 1.0
    assert "limit" in result.log[-1] and "1" in result.log[-1]
    assert smu.voltages["c"] == 0.0


# --8<-- [end:test]


def test_the_manifest_matches_the_code():
    testing.check_plugin()
