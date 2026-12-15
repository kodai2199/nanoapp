import pytest
from nanoapp_sdk import Param, experiment, testing

from fet_core import count, legs, values
from fet_sweeps import gate_drain_map, output_curve, transfer_curve


def test_the_values_include_both_ends_and_a_short_last_step():
    assert values(0, 0.3, 0.1) == [0.0, 0.1, 0.2, 0.3]
    assert values(1, -0.1, 0.4) == [1.0, 0.6, 0.2, -0.1]
    assert count(0, 1, 0.4) == len(values(0, 1, 0.4)) == 4


def test_the_values_are_those_of_run_sweep():
    @experiment(name="Ramp", columns={"x": "V"})
    def ramp(
        run, start: float = Param(0), stop: float = Param(1), step: float = Param(1)
    ):
        for x in run.sweep(start, stop, step):
            run.emit(x=x)

    for args in [(0, 0.3, 0.1), (-20, 20, 0.1), (5, -5, 0.7), (0, 1, 0.0001)]:
        params = dict(zip(("start", "stop", "step"), args))
        points = testing.start(ramp, params=params).wait().points
        assert values(*args) == [p["x"] for p in points]


def test_the_legs_skip_each_turning_point_and_the_cycles_repeat_them():
    assert legs(0, 2, 1) == [0.0, 1.0, 2.0]
    assert legs(0, 2, 1, True) == [0.0, 1.0, 2.0, 1.0, 0.0]
    assert legs(0, 2, 1, True, 2) == [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 1.0, 0.0]
    assert legs(0, 2, 1, False, 9) == [0.0, 1.0, 2.0]
    # the way back is a sweep of its own: the short step falls at the other end
    assert legs(0, 1, 0.4, True) == [0.0, 0.4, 0.8, 1.0, 0.6, 0.2, 0.0]


@pytest.mark.parametrize("experiment", [transfer_curve, output_curve, gate_drain_map])
def test_stop_leaves_both_outputs_at_zero(experiment):
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    result = testing.start(experiment, roles=roles, stop_after=5).wait()
    assert result.state == "stopped"
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_the_manifest_matches_the_code():
    testing.check_plugin()
