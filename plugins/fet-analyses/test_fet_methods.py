"""The FET methods on the simulated transistor's exact curves, noise-free and with its default noise."""

import dataclasses
import math
import random

import numpy as np
import pytest
from nanoapp_sdk.tooling.simfet import FetModel, drain_current

import fet_methods as fm

KNEE = lambda m: 2 * m.ss / math.log(10)  # noqa: E731  (where square law meets exponential)
SEEDS = (0, 1, 2)
MU = 0.8  # cm2/Vs, FetModel.mobility


def curve(polarity=1, vds=1.0, direction="up", noise=0.0, seed=0, step=0.25):
    """``(model, vg, ids, vth)``: a gate sweep of the model at ``vds`` (a size, signed here)."""
    m = dataclasses.replace(FetModel(polarity=polarity), noise=noise)
    vg = np.arange(-20, 20 + 1e-9, step)
    vth = polarity * (m.vth_forward if direction == "up" else m.vth_backward)
    if direction == "down":
        vg = vg[::-1]
    rng = random.Random(seed)
    ids = np.array(
        [
            drain_current(m, v, polarity * vds, vth) * (1 + rng.gauss(0, noise))
            for v in vg
        ]
    )
    return m, vg, ids, vth


def cases(vds_list):
    """Every polarity, direction, drain voltage and noise (none, then default with seeds)."""
    return [
        (pol, vds, direction, noise, seed)
        for pol in (1, -1)
        for vds in vds_list
        for direction in ("up", "down")
        for noise, seed in [(0.0, 0)] + [(0.01, s) for s in SEEDS]
    ]


def ids_of(case):
    return "p{}-{}V-{}-n{}-s{}".format(*case)


@pytest.mark.parametrize("case", cases([0.1, 1, 5]), ids=ids_of)
def test_threshold_in_the_linear_regime_within_a_tenth_of_a_volt(case):
    pol, vds, direction, noise, seed = case
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed)
    found = fm.threshold_linear(vg, ids, pol * vds)
    assert abs(found.vth - vth) < 0.1
    # V_ext is V_th + V_DS/2, in the device's own sign.
    assert abs(found.vext - (vth + pol * vds / 2)) < 0.1
    assert fm.choose_regime(found, vds) == "linear"


@pytest.mark.parametrize("case", cases([10, 20]), ids=ids_of)
def test_threshold_in_saturation_within_a_tenth_of_a_volt(case):
    pol, vds, direction, noise, seed = case
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed)
    found = fm.threshold_saturation(vg, ids)
    assert abs(found.vth - vth) < 0.1
    assert (
        fm.choose_regime(fm.threshold_linear(vg, ids, pol * vds), vds) == "saturation"
    )


@pytest.mark.parametrize("case", cases([0.1, 1, 5]), ids=ids_of)
def test_linear_mobility_within_ten_percent(case):
    pol, vds, direction, noise, seed = case
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed)
    found = fm.threshold_linear(vg, ids, pol * vds)
    mu = fm.mobility_lin(found.slope, pol * vds, m.length, m.width, m.cox)
    assert mu == pytest.approx(MU, rel=0.1)


@pytest.mark.parametrize("case", cases([10, 20]), ids=ids_of)
def test_saturation_mobility_within_ten_percent(case):
    pol, vds, direction, noise, seed = case
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed)
    found = fm.threshold_saturation(vg, ids)
    mu = fm.mobility_sat(found.slope, m.length, m.width, m.cox)
    assert mu == pytest.approx(MU, rel=0.1)


@pytest.mark.parametrize("case", cases([0.1, 1, 5, 10, 20]), ids=ids_of)
def test_subthreshold_swing_within_ten_percent(case):
    pol, vds, direction, noise, seed = case
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed)
    assert fm.subthreshold_swing(vg, ids, vth) == pytest.approx(m.ss * 1e3, rel=0.1)
    # Finer steps show more of the exponential: still the same number.
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed, step=0.1)
    assert fm.subthreshold_swing(vg, ids, vth) == pytest.approx(m.ss * 1e3, rel=0.1)


@pytest.mark.parametrize("case", cases([0.1, 1, 5, 10, 20]), ids=ids_of)
def test_on_off_within_a_factor_two_of_the_models(case):
    pol, vds, direction, noise, seed = case
    m, vg, ids, vth = curve(pol, vds, direction, noise, seed)
    # The model's off current fades to zero below the knee voltage (no current at 0 V).
    expected_off = m.i_off * min(1.0, vds / KNEE(m))
    expected_on = abs(drain_current(m, pol * 20, pol * vds, vth))
    ratio, i_on, i_off = fm.on_off(ids)
    assert expected_on / expected_off / 2 <= ratio <= expected_on / expected_off * 2
    assert i_on == pytest.approx(expected_on, rel=0.1)
    assert i_off == pytest.approx(expected_off, rel=0.1)


def test_polarity_is_the_gate_sign_at_the_largest_current():
    _, vg, ids, _ = curve(1)
    assert fm.polarity(vg, ids) == 1
    _, vg, ids, _ = curve(-1)
    assert fm.polarity(vg, ids) == -1
    assert fm.polarity(vg[::-1], ids[::-1]) == -1
    assert fm.polarity([], []) == 1


@pytest.mark.parametrize("pol", [1, -1])
@pytest.mark.parametrize("direction", ["up", "down"])
def test_gm_follows_the_input_order_and_is_positive_where_the_device_turns_on(
    pol, direction
):
    m, vg, ids, vth = curve(pol, 1.0, direction)
    g = fm.gm(vg, ids)
    assert g.shape == vg.shape
    at = np.argmin(np.abs(vg - pol * 15))
    assert g[at] == pytest.approx(
        m.k * 1.0, rel=0.02
    )  # gm = k * V_DS in the linear regime
    assert g[np.argmin(np.abs(vg + pol * 15))] < 1e-3 * g[at]  # off: flat
    assert np.isnan(fm.gm(vg[:2], ids[:2])).all()  # two points make no window


def test_the_window_is_a_setting():
    _, vg, ids, _ = curve(1, 5.0, noise=0.01)
    smooth = fm.gm(vg, ids, window=21)
    rough = fm.gm(vg, ids, window=3)
    at = slice(100, 150)
    assert np.std(np.diff(smooth[at])) < np.std(np.diff(rough[at]))


@pytest.mark.parametrize("noise, seed", [(0.0, 0)] + [(0.01, s) for s in SEEDS])
@pytest.mark.parametrize("pol", [1, -1])
def test_output_resistance_matches_the_linear_region(pol, noise, seed):
    m = dataclasses.replace(FetModel(polarity=pol), noise=noise)
    rng = random.Random(seed)
    vds = np.arange(0, 20 + 1e-9, 0.5)
    for vg in (10, 15, 20):
        vth = pol * m.vth_forward
        ids = np.array(
            [
                drain_current(m, pol * vg, pol * v, vth) * (1 + rng.gauss(0, noise))
                for v in vds
            ]
        )
        expected = 1 / (m.k * (vg - m.vth_forward))
        assert fm.r_on(pol * vds, ids) == pytest.approx(expected, rel=0.1)


def test_output_resistance_needs_the_slope():
    assert math.isnan(fm.r_on([0.0, 1.0, 2.0], [0.0, 0.0, 0.0]))
    assert math.isnan(fm.r_on([0.0], [1.0]))
    # A straight line of 1 kohm through two points (the whole range).
    assert fm.r_on([0.0, 1.0], [0.0, 1e-3], fraction=1.0) == pytest.approx(1000)


def test_mobility_is_nan_without_geometry_or_drain_voltage():
    nan = math.nan
    assert math.isnan(fm.mobility_lin(1e-6, 1.0, None, 1e-3, 1e-4))
    assert math.isnan(fm.mobility_lin(1e-6, None, 1e-5, 1e-3, 1e-4))
    assert math.isnan(fm.mobility_lin(nan, 1.0, 1e-5, 1e-3, 1e-4))
    assert math.isnan(fm.mobility_sat(1e-3, 1e-5, None, 1e-4))
    # L/(W Cox V) * gm, in cm2/Vs: 1e-5/(1e-3*1e-4*1) * 1e-6 m2/Vs = 1e-4 -> 1 cm2/Vs
    assert fm.mobility_lin(1e-6, 1.0, 1e-5, 1e-3, 1e-4) == pytest.approx(1.0)


def test_short_or_flat_sweeps_give_nothing_instead_of_failing():
    assert fm.threshold_linear([0.0, 1.0], [0.0, 1e-6], 1.0) is None
    assert fm.threshold_saturation([0.0, 1.0, 2.0], [0.0, 0.0, 0.0]) is None
    assert math.isnan(fm.subthreshold_swing([0.0, 1.0], [1e-9, 1e-8], 0.5))
    assert all(math.isnan(v) for v in fm.on_off([]))
