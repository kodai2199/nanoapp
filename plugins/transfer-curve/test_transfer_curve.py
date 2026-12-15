from pathlib import Path

import pytest
from nanoapp_sdk import ParameterError, testing
from nanoapp_sdk.manifest import Manifest
from nanoapp_sdk.spec import When

from transfer_curve import transfer_curve


def sim_roles():
    smu = testing.SimSourceMeter(noise=0)
    return smu, {"gate": (smu, "a"), "drain": (smu, "b")}


def legs_of(points):
    """The runs of rising or falling vg, as lists of vg."""
    vgs = [p["vg"] for p in points]
    legs = [[vgs[0]]]
    way = vgs[1] > vgs[0]
    for before, vg in zip(vgs, vgs[1:]):
        if (vg > before) != way:
            way = not way
            legs.append([])
        legs[-1].append(vg)
    return legs


def test_the_sweep_covers_the_range():
    result = testing.start(transfer_curve, params={"step": 1.0}).wait()
    assert result.state == "done"
    assert len(result.points) == 41
    assert result.points[0]["vg"] == -20.0
    assert result.points[-1]["vg"] == 20.0


def test_the_gate_current_is_recorded_beside_the_drain_current():
    smu, roles = sim_roles()
    result = testing.start(transfer_curve, params={"step": 20.0}, roles=roles).wait()
    assert set(result.points[0]) == {"vg", "vds", "ids", "ig"}
    leak = smu.FET.gate_leak
    assert [p["ig"] for p in result.points] == [leak * -20, 0.0, leak * 20]


def test_sweep_back_with_two_cycles_gives_four_legs_up_down_up_down():
    result = testing.start(
        transfer_curve,
        params={"step": 5.0, "sweep_back": True, "cycles": 2},
    ).wait()
    assert result.state == "done"
    vgs = [p["vg"] for p in result.points]
    up = [-20.0, -15.0, -10.0, -5.0, 0.0, 5.0, 10.0, 15.0, 20.0]
    down = up[::-1]
    # The turning points are measured once, so each later leg starts one step in.
    assert vgs == up + down[1:] + up[1:] + down[1:]
    legs = legs_of(result.points)
    assert len(legs) == 4
    assert [leg[0] < leg[-1] for leg in legs] == [True, False, True, False]


def test_cycles_is_hidden_and_ignored_without_sweep_back():
    result = testing.start(transfer_curve, params={"step": 20.0, "cycles": 5}).wait()
    assert [p["vg"] for p in result.points] == [-20.0, 0.0, 20.0]
    spec = transfer_curve.__nanoapp__.spec
    (cycles,) = [p for p in spec.parameters if p.name == "cycles"]
    assert cycles.when == When("sweep_back", (True,))
    assert (cycles.min, cycles.max, cycles.default) == (1, 50, 1)


def test_the_current_above_threshold_grows_with_the_gate():
    smu, roles = sim_roles()
    result = testing.start(
        transfer_curve,
        params={"vg_start": 0, "vg_stop": 20, "step": 2},
        roles=roles,
        limits={"current_limit": 0.1},  # the default, 1 uA, would clip the transistor
    ).wait()
    above = [p["ids"] for p in result.points if p["vg"] >= 6]
    assert len(above) == 8
    assert all(b > a > 0 for a, b in zip(above, above[1:]))


def test_the_way_back_is_shifted_by_the_hysteresis():
    smu, roles = sim_roles()
    result = testing.start(
        transfer_curve,
        params={"vg_start": 0, "vg_stop": 20, "step": 2, "sweep_back": True},
        roles=roles,
        limits={"current_limit": 0.1},
    ).wait()
    up, down = legs_of(result.points)
    forward = {p["vg"]: p["ids"] for p in result.points[: len(up)]}
    backward = {p["vg"]: p["ids"] for p in result.points[len(up) :]}
    shared = [vg for vg in backward if vg in forward and 4 < vg < 20]
    assert shared
    # n-type: the threshold is higher on the way down, so the same vg gives less current.
    assert all(abs(backward[vg]) < abs(forward[vg]) for vg in shared)


def test_stop_during_the_return_leg_ends_cleanly_at_zero():
    smu, roles = sim_roles()
    result = testing.start(
        transfer_curve,
        params={"step": 5.0, "sweep_back": True},
        roles=roles,
        stop_after=12,
    ).wait()
    assert result.state == "stopped"
    assert len(result.points) == 12
    assert result.points[-1]["vg"] < result.points[8]["vg"]  # it was on the way back
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_stop_leaves_both_outputs_at_zero():
    smu, roles = sim_roles()
    result = testing.start(transfer_curve, roles=roles, stop_after=5).wait()
    assert result.state == "stopped"
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_the_drain_voltage_reaches_forty_volts_and_no_further():
    assert (
        testing.start(transfer_curve, params={"vds": -40, "step": 20}).wait().state
        == "done"
    )
    with pytest.raises(ParameterError):
        testing.start(transfer_curve, params={"vds": 41}).wait()


def test_the_plots_and_the_analyses_are_declared():
    spec = transfer_curve.__nanoapp__.spec
    assert [
        (p["x"], p["y"], p.get("log_y", False), p["directions"]) for p in spec.plots
    ] == [
        ("vg", "ids", False, True),
        ("vg", "ids", True, True),
        ("vg", "ig", False, True),
    ]
    assert spec.analyses == (
        "fet-analyses:threshold_voltage",
        "fet-analyses:transconductance",
        "fet-analyses:gate_leakage",
    )


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_form_and_the_columns_are_labelled_in_english_and_italian():
    # the Italian texts are in strings.toml; the manifest carries both languages
    spec = Manifest.read(Path(__file__).parent).spec("transfer_curve:transfer_curve")
    assert spec.name == {"en": "Transfer curve", "it": "Curva di trasferimento"}
    params = {p.name: p for p in spec.parameters}
    assert params["vg_start"].label == {"en": "Gate from", "it": "Gate da"}
    assert params["settle"].label["it"] == "Tempo di assestamento"
    assert params["sweep_back"].help["en"] and params["cycles"].help["it"]
    assert {c.name for c in spec.columns} == {"vg", "vds", "ids", "ig"}
