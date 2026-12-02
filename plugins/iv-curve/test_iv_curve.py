# --8<-- [start:test]
import pytest
from iv_curve import iv_curve
from nanoapp_sdk import testing
from nanoapp_sdk.errors import ParameterError


def test_the_sweep_goes_from_start_to_stop():
    result = testing.run(iv_curve, params={"start": -2, "stop": 2, "points": 9})
    assert result.state == "done"
    assert len(result.points) == 9
    assert result.points[0]["v"] == -2.0
    assert result.points[-1]["v"] == 2.0


def test_a_normal_sweep_stays_within_the_limit():
    result = testing.run(iv_curve, params={"limit": 1e-6})
    assert result.state == "done"
    assert len(result.points) == 21
    assert all(abs(point["i"]) <= 1e-6 for point in result.points)


def test_both_ends_are_exact():
    result = testing.run(iv_curve, params={"start": 0, "stop": 1, "points": 7})
    assert result.points[0]["v"] == 0.0
    assert result.points[-1]["v"] == 1.0


def test_stop_leaves_the_output_at_zero():
    smu = testing.SimSourceMeter()
    result = testing.run(iv_curve, roles={"smu": (smu, "a")}, stop_after=5)
    assert result.state == "aborted"
    assert len(result.points) == 5
    assert smu.voltages["a"] == 0.0


def test_a_parameter_out_of_limits_is_refused():
    with pytest.raises(ParameterError):
        testing.run(iv_curve, params={"points": 1})


def test_a_reading_over_the_limit_ends_the_sweep():
    class Over(testing.SimSourceMeter):
        def measure_current(self, channel):
            return 1.0

    smu = Over()
    result = testing.run(iv_curve, roles={"smu": (smu, "a")})
    assert result.state == "done"
    assert len(result.points) == 1
    assert result.points[-1]["i"] == 1.0
    assert "limit" in result.log[-1] and "1" in result.log[-1]
    assert smu.voltages["a"] == 0.0


# --8<-- [end:test]


def test_the_manifest_matches_the_code():
    testing.check_plugin()
