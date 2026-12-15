"""The four analyses, run on curves the simulated source meter draws (the transfer curve's own)."""

import importlib.util
import math
import sys
from pathlib import Path

import pytest
from nanoapp_sdk import testing
from nanoapp_sdk.manifest import Manifest
from nanoapp_sdk.tooling.simfet import FetModel, drain_current, gate_current
from nanoapp_sdk.spec import AnalysisSpec

from fet_analyses import (
    gate_leakage,
    output_resistance,
    threshold_voltage,
    transconductance,
)

PLUGINS = Path(__file__).resolve().parent.parent
VDS = (1, 5, 10, 20)
DIRECTIONS = ["forward", "backward", "forward", "backward"]
CYCLES = [1, 1, 2, 2]


def sibling(folder, module):
    """A neighbouring plugin's module, loaded by path (plugins are not installed side by side)."""
    path = PLUGINS / folder / f"{module}.py"
    if not path.exists():
        pytest.skip(f"{folder} is not beside this plugin")
    spec = importlib.util.spec_from_file_location(f"_sibling_{module}", path)
    loaded = importlib.util.module_from_spec(spec)
    sys.path.insert(
        0, str(path.parent)
    )  # for the modules it imports from its own folder
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.path.remove(str(path.parent))
    return loaded


# --8<-- [start:feed]
def recorded(result, name, vds=None):
    """A run for ``runs=[...]``: the experiment's points as columns, and its Vds as a parameter."""
    assert result.state == "done", result.error
    keys = result.points[0]
    return {
        "name": name,
        "columns": {key: [p[key] for p in result.points] for key in keys},
        "parameters": {} if vds is None else {"vds": vds},
    }
    # --8<-- [end:feed]


def transfer(vds, polarity=1, noise=1e-9, step=0.25):
    """The transfer curve itself, sweep back and two cycles, on the simulated meter."""
    smu = testing.SimSourceMeter(seed=int(abs(vds)), noise=noise)
    smu.FET = FetModel(polarity=polarity)
    result = testing.start(
        sibling("fet-sweeps", "fet_sweeps").transfer_curve,
        params={
            "vds": polarity * vds,
            "step": step,
            "sweep_back": True,
            "cycles": 2,
            "settle": 0,
        },
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        limits={"current_limit": 0.1},  # the default, 1 uA, would clip the transistor
    ).wait()
    return recorded(result, f"Vds {polarity * vds} V", polarity * vds)


def output_curve(vgs, polarity=1, noise=1e-9, step=0.5):
    """The output curve itself: one drain sweep per gate voltage."""
    smu = testing.SimSourceMeter(noise=noise)
    smu.FET = FetModel(polarity=polarity)
    result = testing.start(
        sibling("fet-sweeps", "fet_sweeps").output_curve,
        params={
            "gate_voltages": ", ".join(str(polarity * g) for g in vgs),
            "vds_start": 0,
            "vds_stop": polarity * 20,
            "vds_step": step,
            "settle": 0,
        },
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        limits={"current_limit": 0.1},  # the default, 1 uA, would clip the transistor
    ).wait()
    return recorded(result, "Output")


def geometry(m):
    return {
        "channel_length": m.length,
        "channel_width": m.width,
        "oxide_capacitance": m.cox,
    }


def rows_of(result):
    assert result.state == "done", result.error
    return result.points


def only(rows, **where):
    found = [r for r in rows if all(r[k] == v for k, v in where.items())]
    assert len(found) == 1, (where, found)
    return found[0]


@pytest.fixture(scope="module", params=[1, -1], ids=["n-type", "p-type"])
def sweeps(request):
    pol = request.param
    return pol, FetModel(polarity=pol), [transfer(v, pol, noise=1e-9) for v in VDS]


def test_threshold_gives_a_row_per_run_and_segment_with_directions_and_cycles(sweeps):
    pol, m, runs = sweeps
    result = testing.start(threshold_voltage, runs=runs, params=geometry(m)).wait()
    rows = rows_of(result)
    assert len(rows) == 4 * len(VDS)
    assert [r["run"] for r in rows] == [r["name"] for r in runs for _ in range(4)]
    for number in range(len(VDS)):
        mine = rows[4 * number : 4 * number + 4]
        assert [r["direction"] for r in mine] == DIRECTIONS
        assert [r["cycle"] for r in mine] == CYCLES
        assert {r["vds"] for r in mine} == {pol * VDS[number]}
    assert set(rows[0]) == set(threshold_voltage.__nanoapp__.spec.units)


# --8<-- [start:test]
def test_threshold_ss_on_off_and_mobility_find_the_models_values(sweeps):
    pol, m, runs = sweeps
    rows = rows_of(
        testing.start(threshold_voltage, runs=runs, params=geometry(m)).wait()
    )
    for r in rows:
        truth = pol * (m.vth_forward if r["direction"] == "forward" else m.vth_backward)
        assert abs(r["vth"] - truth) < 0.1, r
        assert r["ss"] == pytest.approx(m.ss * 1e3, rel=0.1), r
        assert 0 < r["i_off"] < r["i_on"] and r["gm_max"] > 0
        want = "linear" if abs(r["vds"]) < 8 else "saturation"
        assert r["regime"] == want
        mu, other = ("mu_lin", "mu_sat") if want == "linear" else ("mu_sat", "mu_lin")
        assert r[mu] == pytest.approx(0.8, rel=0.1), r
        assert math.isnan(r[other])
        assert math.isnan(r["vext"]) == (want != "linear")
        off = m.i_off * min(1.0, abs(r["vds"]) / (2 * m.ss / math.log(10)))
        on = abs(drain_current(m, pol * 20, r["vds"], pol * m.vth_forward))
        assert on / off / 2 <= r["on_off"] <= on / off * 2
        # --8<-- [end:test]


def test_dvth_is_backward_minus_forward_of_the_same_cycle_and_empty_otherwise(sweeps):
    pol, m, runs = sweeps
    rows = rows_of(
        testing.start(threshold_voltage, runs=runs, params=geometry(m)).wait()
    )
    for number in range(len(VDS)):
        fwd1, bwd1, fwd2, bwd2 = rows[4 * number : 4 * number + 4]
        for fwd, bwd in ((fwd1, bwd1), (fwd2, bwd2)):
            assert bwd["dvth"] == pytest.approx(bwd["vth"] - fwd["vth"])
            assert abs(bwd["dvth"] - pol * (m.vth_backward - m.vth_forward)) < 0.1
            assert math.isnan(fwd["dvth"])


def test_the_threshold_is_found_with_the_models_noise_too():
    m = FetModel()
    runs = [transfer(v, noise=1e-9) for v in (1, 20)]
    # The simulated meter's default noise is on: its currents differ from the exact ones.
    exact = transfer(1, noise=0)["columns"]["ids"]
    assert runs[0]["columns"]["ids"] != exact
    rows = rows_of(
        testing.start(threshold_voltage, runs=runs, params=geometry(m)).wait()
    )
    assert all(abs(r["dvth"] - 1.5) < 0.1 for r in rows if r["direction"] == "backward")


def test_without_geometry_mobility_is_nan_and_the_log_says_so(sweeps):
    pol, m, runs = sweeps
    result = testing.start(threshold_voltage, runs=runs[:2]).wait()
    rows = rows_of(result)
    assert all(math.isnan(r["mu_lin"]) and math.isnan(r["mu_sat"]) for r in rows)
    assert all(abs(r["vth"]) > 0 for r in rows)
    assert any(
        "Mobility left out" in line and "channel length" in line for line in result.log
    )


def test_a_given_regime_is_obeyed_and_a_missing_vds_reads_saturation():
    m = FetModel()
    run = transfer(1)
    forced = rows_of(
        testing.start(
            threshold_voltage, runs=[run], params={"regime": "saturation"}
        ).wait()
    )
    assert {r["regime"] for r in forced} == {"saturation"}
    bare = {"name": "no vds", "columns": {k: run["columns"][k] for k in ("vg", "ids")}}
    result = testing.start(threshold_voltage, runs=[bare], params=geometry(m)).wait()
    rows = rows_of(result)
    assert {r["regime"] for r in rows} == {"saturation"}
    assert all(math.isnan(r["vds"]) and math.isnan(r["mu_lin"]) for r in rows)
    assert any("no drain voltage" in line for line in result.log)
    linear = rows_of(
        testing.start(
            threshold_voltage, runs=[bare], params={"regime": "linear"}
        ).wait()
    )
    assert all(math.isnan(r["vth"]) and r["vext"] == r["vext"] for r in linear)


def test_transconductance_gives_a_row_per_point_and_the_mobility_curve(sweeps):
    pol, m, _ = sweeps
    # Noise-free: one point's gm rests on five points, so noise would move it by a few percent.
    runs = [transfer(1, pol, noise=0), transfer(5, pol, noise=0)]
    result = testing.start(transconductance, runs=runs, params=geometry(m)).wait()
    rows = rows_of(result)
    assert len(rows) == 2 * len(runs[0]["columns"]["vg"])
    first = rows[: len(rows) // 2]
    assert {r["run"] for r in first} == {runs[0]["name"]}
    assert [r["direction"] for r in first][0] == "forward"
    assert first[-1]["direction"] == "backward" and first[-1]["cycle"] == 2
    # Vds = 1 V, 15 V on the gate, going up: gm = k Vds and mu is the model's.
    at = only(first, direction="forward", cycle=1, vg=pol * 15.0)
    assert at["gm"] == pytest.approx(m.k * 1.0, rel=0.02)
    assert at["mu"] == pytest.approx(0.8, rel=0.1)


def test_transconductance_leaves_mobility_nan_without_geometry():
    result = testing.start(transconductance, runs=[transfer(1)]).wait()
    rows = rows_of(result)
    assert all(math.isnan(r["mu"]) for r in rows)
    assert any(r["gm"] > 0 for r in rows)
    assert any("Mobility left out" in line for line in result.log)


@pytest.mark.parametrize("noise", [0, 1e-9])
@pytest.mark.parametrize("pol", [1, -1])
def test_output_resistance_per_gate_voltage_matches_the_linear_region(pol, noise):
    m = FetModel(polarity=pol)
    gates = (10, 15, 20)
    result = testing.start(
        output_resistance, runs=[output_curve(gates, pol, noise)]
    ).wait()
    rows = rows_of(result)
    assert [r["vg"] for r in rows] == [pol * g for g in gates]
    # The gate is stepped away from zero: rising for n-type, falling (so the backward
    # threshold) for p-type.
    vth = m.vth_forward if pol == 1 else m.vth_backward
    for r, g in zip(rows, gates):
        assert r["ron"] == pytest.approx(1 / (m.k * (g - vth)), rel=0.1)
        assert r["run"] == "Output"


def test_the_regime_choices_are_captioned_in_both_languages():
    spec = Manifest.read(Path(__file__).parent).spec("fet_analyses:threshold_voltage")
    (field,) = [p for p in spec.parameters if p.name == "regime"]
    assert field.choices == ("auto", "linear", "saturation")
    assert field.choice_labels == {
        "auto": {"en": "Auto", "it": "Automatico"},
        "linear": {"en": "Linear", "it": "Lineare"},
        "saturation": {"en": "Saturation", "it": "Saturazione"},
    }


def test_output_resistance_range_is_a_fraction_of_the_drain_sweep():
    run = output_curve((20,), noise=0)
    spec = output_resistance.__nanoapp__.spec
    (field,) = [p for p in spec.parameters if p.name == "range"]
    assert (field.default, field.min, field.max) == (0.1, 0.01, 0.5)
    narrow = rows_of(
        testing.start(output_resistance, runs=[run], params={"range": 0.03}).wait()
    )
    assert narrow[0]["ron"] == pytest.approx(1 / (FetModel().k * (20 - 2.5)), rel=0.1)
    assert spec.plots[0]["log_y"]


def test_gate_leakage_is_the_largest_gate_current_and_the_ratio_at_the_largest_drain_current():
    m = FetModel()
    runs = [transfer(v, noise=0) for v in (1, 20)]
    result = testing.start(gate_leakage, runs=runs).wait()
    rows = rows_of(result)
    assert [r["vds"] for r in rows] == [1.0, 20.0]
    for r, v in zip(rows, (1, 20)):
        assert r["ig_max"] == pytest.approx(abs(gate_current(m, 20.0)))
        on = abs(drain_current(m, 20.0, v, m.vth_forward))
        assert r["ratio"] == pytest.approx(on / abs(gate_current(m, 20.0)))


def test_gate_leakage_ratio_is_nan_when_no_gate_current_flows():
    run = {"columns": {"vg": [0.0, 1.0], "ids": [0.0, 1e-6], "ig": [0.0, 0.0]}}
    (row,) = rows_of(testing.start(gate_leakage, runs=[run]).wait())
    assert row["ig_max"] == 0 and math.isnan(row["ratio"]) and math.isnan(row["vds"])


def test_the_four_analyses_are_declared_as_the_curves_suggest_them():
    shown = Manifest.read(Path(__file__).parent)  # the Italian names: strings.toml
    names = {
        shown.spec(f"fet_analyses:{fn.__name__}").name["en"]: fn
        for fn in (threshold_voltage, transconductance, output_resistance, gate_leakage)
    }
    assert set(names) == {
        "Threshold voltage",
        "Transconductance and mobility",
        "Output resistance",
        "Gate leakage",
    }
    assert all(isinstance(fn.__nanoapp__.spec, AnalysisSpec) for fn in names.values())
    threshold = shown.spec("fet_analyses:threshold_voltage")
    assert threshold.name["it"] == "Tensione di soglia"
    runs = threshold_voltage.__nanoapp__.spec.runs
    assert (runs.columns, runs.optional, runs.min) == (
        {"vg": "V", "ids": "A", "vds": "V"},
        ("vds",),
        1,
    )
    plots = transconductance.__nanoapp__.spec.plots
    assert [(p["x"], p["y"], p["by"], p["directions"]) for p in plots] == [
        ("vg", "gm", "run", True),
        ("vg", "mu", "run", True),
    ]


def test_gate_leakage_uses_the_points_that_have_numbers():
    # one point whose gate current could not be read, one whose drain current could not
    run = {
        "columns": {
            "vg": [0.0, 1.0, 2.0, 3.0],
            "ids": [0.0, 1e-6, math.nan, 4e-6],
            "ig": [1e-12, math.nan, 5e-12, 2e-12],
        }
    }
    (row,) = rows_of(testing.start(gate_leakage, runs=[run]).wait())
    assert row["ig_max"] == pytest.approx(5e-12)
    assert row["ratio"] == pytest.approx(
        4e-6 / 2e-12
    )  # at the largest I_D that has a gate current


def test_output_resistance_skips_a_gate_voltage_that_is_a_gap():
    run = {
        "columns": {
            "vds": [0.0, 1.0, 2.0, 0.0, 1.0, 2.0],
            "ids": [0.0, 1e-6, 2e-6, 0.0, 1e-6, 2e-6],
            "vg": [5.0, 5.0, 5.0, math.nan, math.nan, math.nan],
        }
    }
    rows = rows_of(testing.start(output_resistance, runs=[run]).wait())
    assert [r["vg"] for r in rows] == [5.0]


def test_a_gap_in_the_gate_voltage_makes_no_extra_segment_rows(sweeps):
    clean = sweeps[2][0]
    cols = {k: list(v) for k, v in clean["columns"].items()}
    cols["vg"][3] = math.nan
    gap = {**clean, "columns": cols}
    base = rows_of(testing.start(threshold_voltage, runs=[clean]).wait())
    holed = rows_of(testing.start(threshold_voltage, runs=[gap]).wait())
    assert [(r["direction"], r["cycle"]) for r in holed] == [
        (r["direction"], r["cycle"]) for r in base
    ]
