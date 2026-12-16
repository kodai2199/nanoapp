"""Each conversion's numbers: the values below come from the old app's SignalConversions.py
(``validate_conversion`` and ``converted_reading``) run on the same inputs, pinned here."""

import math

import pytest

from lock_in import conversions
from rig import Rig, aux, expected, go, lockin


class S:
    """A pick's conversion settings as the form holds them."""

    def __init__(self, conversion, **more):
        self.conversion, self.sensitivity, self.polarity = conversion, 1e-6, 1
        self.multiplier, self.voltage_zero, self.current_correction = 1.0, 0.0, 0.0
        self.__dict__.update(more)


SCALAR = [  # (settings, ac, raw, old app's converted reading)
    (S("sr570", polarity=-1, voltage_zero=0.002, current_correction=5e-9), False, 0.0123, -5.2999999999999995e-09),
    (S("sr570", sensitivity=2e-7), False, 0.5, 1e-07),
    (S("voltage", multiplier=10.0, voltage_zero=0.001), False, 0.0345, 0.335),
    (S("sr570", polarity=-1), True, 0.02, 2e-08),  # rms has no sign
    (S("voltage", multiplier=100.0), True, 0.0123, 1.23),
    (S("none"), False, 0.7, 0.7),
]  # fmt: skip


@pytest.mark.parametrize("settings, ac, raw, old", SCALAR)
def test_scalar_conversions_equal_the_old_apps(settings, ac, raw, old):
    assert conversions.convert(settings, raw, ac) == pytest.approx(
        old, rel=1e-12, abs=0
    )


PHASOR = [  # (settings, the old app's (x, y, r, phase) for raw (0.003, -0.004))
    (S("sr570", polarity=-1), (-3e-09, 4e-09, 5e-09, 126.86989764584402)),
    (S("sr570"), (3e-09, -4e-09, 5e-09, -53.13010235415599)),
    (S("voltage", multiplier=10.0), (0.03, -0.04, 0.05, -53.13010235415599)),
]


@pytest.mark.parametrize("settings, old", PHASOR)
def test_phasor_conversions_equal_the_old_apps(settings, old):
    assert conversions.convert_phasor(settings, 0.003, -0.004) == pytest.approx(
        old, rel=1e-12
    )


def test_a_conversion_gives_its_unit():
    assert conversions.unit(S("sr570"), "V") == "A"
    assert conversions.unit(S("voltage"), "V") == "V"
    assert conversions.unit(S("none"), "A") == "A"


def divider_run(settings):
    rig = Rig()
    roles = {
        "aux": [aux(rig, 1, value=0.5)],
        "aux_in": [(rig, "in1", {"name": "i", **settings})],
    }
    return go(roles).points[0]


def test_sr570_numbers():
    point = divider_run(
        {"conversion": "sr570", "sensitivity": 1e-6, "polarity": -1, "voltage_zero": 0.002,
         "current_correction": 5e-9}
    )  # fmt: skip
    raw = 0.98 * 0.5 + 0.001  # the simulated AUX IN 1
    assert point["i_raw"] == pytest.approx(raw)
    assert point["i"] == pytest.approx(-(raw - 0.002) * 1e-6 + 5e-9)


def test_divider_numbers():
    point = divider_run(
        {"conversion": "voltage", "multiplier": 10.0, "voltage_zero": 0.001}
    )
    assert point["i_raw"] == pytest.approx(0.491)
    assert point["i"] == pytest.approx((0.491 - 0.001) * 10.0)  # 4.9 V


def test_raw_and_converted_columns():
    plain = divider_run({})
    assert "i" in plain and "i_raw" not in plain  # nothing converted, nothing doubled
    both = divider_run({"conversion": "voltage", "multiplier": 2.0})
    assert both["i"] == pytest.approx(2 * both["i_raw"])


def test_a_conversion_on_the_lockin_scales_x_and_y_and_computes_r_and_phase_again():
    rig = Rig()
    roles = {"aux": [aux(rig, 1, value=1.0)]}
    roles["lockin"] = lockin(
        rig, name="li", conversion="sr570", sensitivity=2e-7, polarity=1
    )
    point = go(roles, {"frequency": 1000.0}).points[0]
    x, y, r, phase = expected(1000.0, 1, (1.0, 0, 0, 0))
    assert point["li_X_raw"] == pytest.approx(x) and point["li_Y_raw"] == pytest.approx(
        y
    )
    assert point["li_X"] == pytest.approx(x * 2e-7) and point["li_Y"] == pytest.approx(
        y * 2e-7
    )
    assert point["li_R"] == pytest.approx(r * 2e-7)
    assert point["li_phase"] == pytest.approx(phase)


def test_negative_polarity_turns_phase():
    rig = Rig()
    roles = {"aux": [aux(rig, 1, value=1.0)]}
    roles["lockin"] = lockin(
        rig, name="li", conversion="sr570", sensitivity=1e-6, polarity=-1
    )
    point = go(roles, {"frequency": 1000.0}).points[0]
    assert point["li_R"] == pytest.approx(point["li_R_raw"] * 1e-6)
    turned = (point["li_phase_raw"] + 180.0 + 180.0) % 360.0 - 180.0
    assert point["li_phase"] == pytest.approx(turned)
    assert math.copysign(1, point["li_X"]) == -math.copysign(1, point["li_X_raw"])


def test_an_ac_multimeter_takes_the_size_of_the_factor():
    rig = Rig()
    roles = {
        "multimeters": [
            (rig, "in", {"name": "ac", "mode": "ac", "conversion": "sr570", "polarity": -1,
                         "sensitivity": 1e-6}),
        ]
    }  # fmt: skip
    point = go(roles).points[0]
    assert point["ac_raw"] == pytest.approx(0.004)
    assert point["ac"] == pytest.approx(0.004 * 1e-6) and point["ac"] > 0
