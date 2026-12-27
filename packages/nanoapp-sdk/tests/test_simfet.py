"""M8 step 3: the simulated transistor's known values."""

import math
from dataclasses import replace

import pytest

from nanoapp_sdk import testing
from nanoapp_sdk.tooling.simfet import FetModel, drain_current, gate_current

N = FetModel(noise=0)
P = replace(N, polarity=-1)
VTH = 2.5


def sweep(start, stop, step):
    count = round((stop - start) / step)
    return [start + i * step for i in range(count + 1)]


def test_linear_and_saturation_follow_the_square_law():
    k = N.mobility * N.cox * N.width / N.length
    for vg in (6.0, 10.0, 20.0):
        vov = vg - VTH
        for vds in (0.05, 0.5, vov / 2):  # linear
            assert drain_current(N, vg, vds, VTH) == pytest.approx(
                k * (vov * vds - vds**2 / 2), rel=0.01
            )
        for vds in (vov, vov * 2, 30.0):  # saturation
            assert drain_current(N, vg, vds, VTH) == pytest.approx(
                k * vov**2 / 2, rel=0.01
            )


def test_a_p_type_mirrors_the_n_type():
    for vg in (-5.0, 0.0, 2.0, 3.0, 8.0, 20.0):
        for vds in (-5.0, -0.1, 0.0, 0.1, 5.0):
            assert drain_current(P, -vg, -vds, -VTH) == -drain_current(N, vg, vds, VTH)
    assert drain_current(P, -20.0, -1.0, -VTH) < 0
    assert drain_current(N, 20.0, 1.0, VTH) > 0


def threshold(points):
    """Where sqrt(I) against VG, fitted well above threshold, reaches zero."""
    sel = [(vg, math.sqrt(i)) for vg, i in points]
    (x0, y0), (x1, y1) = sel[0], sel[-1]
    return x0 - y0 * (x1 - x0) / (y1 - y0)


def test_a_rising_then_a_falling_sweep_shift_the_threshold_by_the_hysteresis():
    meter = testing.SimSourceMeter(noise=0)
    meter.set_voltage("b", 30.0)
    window = [v for v in sweep(-5.0, 15.0, 0.25) if 8.0 <= v <= 15.0]

    def read(vgs):
        points = []
        for vg in vgs:
            meter.set_voltage("a", vg)
            points.append((vg, meter.measure_current("b")))
        return points

    meter.set_voltage("a", -5.0)
    rising = read(sweep(-5.0, 15.0, 0.25))
    falling = read(sweep(14.75, -5.0, -0.25))
    fit_up = threshold([p for p in rising if p[0] in window])
    fit_down = threshold([p for p in reversed(falling) if p[0] in window])
    assert fit_up == pytest.approx(N.vth_forward, abs=1e-6)
    assert fit_down - fit_up == pytest.approx(N.vth_backward - N.vth_forward, abs=1e-6)


def test_through_the_source_meter_a_gate_sweep_gives_the_models_currents():
    meter = testing.SimSourceMeter(noise=0)
    assert meter.FET == FetModel()
    meter.set_voltage("b", 1.0)
    for vg in sweep(-5.0, 20.0, 0.5):
        meter.set_voltage("a", vg)
        assert meter.measure_current("b") == drain_current(
            meter.FET, vg, 1.0, meter.FET.vth_forward
        )
        assert meter.measure_current("a") == gate_current(meter.FET, vg)
    assert meter.measure_current("c") == 0.0


def test_the_noise_is_relative_to_the_current_and_repeatable():
    def reading(seed):
        meter = testing.SimSourceMeter(seed=seed)
        meter.set_voltage("b", 1.0)
        meter.set_voltage("a", 20.0)
        return meter.measure_current("b")

    exact = drain_current(N, 20.0, 1.0, VTH)
    assert reading(3) == reading(3)
    assert reading(3) != reading(4)
    assert abs(reading(3) - exact) < 0.1 * exact
