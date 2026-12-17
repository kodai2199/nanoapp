"""The points of the three experiments, as the plugins they replace emitted them.

``pinned_points.json`` was captured by running transfer-curve, output-curve and gate-drain-map
as they were, on a noise-free simulator with a current limit of 0.1 A. Every case holds the form's
parameters, the points emitted and the voltages set, in order. The long ones hold a count and a
SHA-256 of the list as JSON. The shared core must reproduce all of it exactly.
"""

import hashlib
import json
from pathlib import Path

import pytest
from nanoapp_sdk import testing

import fet_sweeps

PINNED = json.loads((Path(__file__).parent / "pinned_points.json").read_text())
CASES = [(name, case) for name, cases in PINNED.items() for case in cases]


def digest(items):
    return {
        "count": len(items),
        "sha256": hashlib.sha256(
            json.dumps(items, separators=(",", ":")).encode()
        ).hexdigest(),
    }


@pytest.mark.parametrize(("name", "case"), CASES)
def test_the_points_and_the_voltages_are_those_of_the_old_plugins(name, case):
    pinned = PINNED[name][case]
    smu = testing.SimSourceMeter(noise=0)
    result = testing.start(
        getattr(fet_sweeps, name),
        params=pinned["params"],
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        limits={"current_limit": 0.1},
    ).wait()
    assert result.state == "done"
    history = [list(step) for step in smu.history]
    # the map's `leg` is empty on these runs: the old plugins' points had no such column
    points = [{k: v for k, v in p.items() if k != "leg"} for p in result.points]
    for found, wanted in (
        (points, pinned["points"]),
        (history, pinned["history"]),
    ):
        assert (digest(found) if isinstance(wanted, dict) else found) == wanted


def run_output(**params):
    smu = testing.SimSourceMeter(noise=0)
    result = testing.start(
        fet_sweeps.output_curve,
        params={"settle": 0, **params},
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        limits={"current_limit": 0.1},
    ).wait()
    return smu, result


def test_the_output_curve_runs_every_drain_sweep_there_and_back():
    _smu, result = run_output(
        gate_voltages="0, 5", vds_stop=2, vds_step=1, sweep_back=True
    )
    assert result.state == "done"
    # The turning point is measured once: the way back starts one step in.
    sweep = [0.0, 1.0, 2.0, 1.0, 0.0]
    assert [(p["vg"], p["vds"]) for p in result.points] == [
        (vg, vds) for vg in (0.0, 5.0) for vds in sweep
    ]


def test_the_output_curve_cycles_repeat_the_legs_for_each_gate():
    smu, result = run_output(
        gate_voltages="3", vds_stop=2, vds_step=1, sweep_back=True, cycles=2
    )
    assert [p["vds"] for p in result.points] == [
        0.0,
        1.0,
        2.0,
        1.0,
        0.0,
        1.0,
        2.0,
        1.0,
        0.0,
    ]
    drain = [volts for channel, volts in smu.history if channel == "b"]
    assert drain[:9] == [p["vds"] for p in result.points]


def test_the_output_curve_ignores_cycles_without_sweep_back():
    _smu, result = run_output(gate_voltages="3", vds_stop=2, vds_step=1, cycles=5)
    assert [p["vds"] for p in result.points] == [0.0, 1.0, 2.0]


def test_the_output_curve_sweeps_back_over_a_short_last_step():
    _smu, result = run_output(
        gate_voltages="3", vds_stop=1, vds_step=0.4, sweep_back=True
    )
    assert [p["vds"] for p in result.points] == [0.0, 0.4, 0.8, 1.0, 0.6, 0.2, 0.0]


def test_the_output_curve_declares_sweep_back_and_cycles_as_the_transfer_curve_does():
    def shown(experiment):
        params = {p.name: p for p in experiment.__nanoapp__.spec.parameters}
        return [
            (
                n,
                params[n].type,
                params[n].default,
                params[n].min,
                params[n].max,
                params[n].when,
            )
            for n in ("sweep_back", "cycles")
        ]

    assert shown(fet_sweeps.output_curve) == shown(fet_sweeps.transfer_curve)
    assert shown(fet_sweeps.output_curve)[1][2:5] == (1, 1, 50)
