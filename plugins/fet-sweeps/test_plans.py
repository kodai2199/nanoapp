"""The plans of the three experiments (M8.2 B, R9): exactly the levels a real run sets."""

from pathlib import Path

import pytest
from nanoapp_sdk import testing
from nanoapp_sdk.manifest import Manifest

from fet_core import legs, sets, values, walk
from fet_sweeps import gate_drain_map, output_curve, transfer_curve

SIM = {"gate": ("a",), "drain": ("b",)}
QUICK = {"settle": 0, "line_settle": 0}


class Recorder:
    """A stand-in for a role that notes the voltages it is set to."""

    def __init__(self):
        self.seen = []

    def set_voltage(self, volts):
        self.seen.append(volts)


class Clock:
    def sleep(self, seconds):
        pass

    def progress(self, done, total):
        pass


@pytest.mark.parametrize("serpentine", [False, True])
@pytest.mark.parametrize("walk_back", [False, True])
@pytest.mark.parametrize("levels", [[1.0], [0.0, 5.0, 10.0]])
def test_sets_are_what_walk_sets(levels, walk_back, serpentine):
    sweep = legs(0, 1, 0.4, back=True, cycles=2)
    stepper, swept = Recorder(), Recorder()
    points = list(
        walk(
            Clock(), stepper, swept, levels, sweep,
            settle=0, serpentine=serpentine, walk_back=walk_back,
        )
    )  # fmt: skip
    stepped, set_in_order = sets(levels, sweep, serpentine, walk_back)
    assert (stepped, set_in_order) == (stepper.seen, swept.seen)
    assert len(points) == len(levels) * len(sweep)


def run_levels(experiment, **params):
    """What a real run sets on each role, and what its plan says, for the same form."""
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    result = testing.start(experiment, params=params, roles=roles).wait()
    assert result.state == "done"
    planned = testing.plan(experiment, params=params, roles=roles)
    seen = {
        role: [v for channel, v in smu.history if channel == name]
        for role, name in (("gate", "a"), ("drain", "b"))
    }
    return seen, planned, result


def assert_plan_is_the_run(experiment, **params):
    seen, planned, result = run_levels(experiment, **params)
    for role, levels in planned["levels"].items():
        assert seen[role][: len(levels)] == levels, role
        assert set(seen[role][len(levels) :]) <= {0.0}, role  # the end brings them home
    assert planned["points"] == len(result.points)
    return planned


@pytest.mark.parametrize(
    "params",
    [
        {"step": 10.0},
        {"vg_start": 0, "vg_stop": 1, "step": 0.4},
        {"vg_start": 5, "vg_stop": -5, "step": 2.5, "vds": -0.3},
        {"step": 10.0, "sweep_back": True},
        {"vg_start": 0, "vg_stop": 1, "step": 0.4, "sweep_back": True, "cycles": 3},
    ],
)
def test_the_transfer_plan_is_what_the_run_sets(params):
    planned = assert_plan_is_the_run(transfer_curve, settle=0, **params)
    assert planned["levels"]["drain"] == [params.get("vds", 0.1)]


@pytest.mark.parametrize(
    "params",
    [
        {"vds_step": 10.0, "gate_voltages": "0, 5"},
        {"vds_start": 0, "vds_stop": 1, "vds_step": 0.4, "gate_voltages": "-1, 1, 2"},
        {"vds_stop": 1, "vds_step": 0.5, "gate_voltages": "3", "sweep_back": True},
        {
            "vds_stop": 1,
            "vds_step": 0.4,
            "gate_voltages": "0, 5",
            "sweep_back": True,
            "cycles": 2,
        },
    ],
)
def test_the_output_plan_is_what_the_run_sets(params):
    planned = assert_plan_is_the_run(output_curve, settle=0, **params)
    assert planned["levels"]["gate"] == [
        float(n) for n in params["gate_voltages"].split(",")
    ]


@pytest.mark.parametrize("lines", ["raster", "serpentine"])
@pytest.mark.parametrize(
    "grid",
    [
        {"vg_start": 0, "vg_stop": 2, "vg_step": 1, "vds_stop": 1, "vds_step": 0.25},
        {"vg_start": 1, "vg_stop": -1, "vg_step": 0.7, "vds_stop": 1, "vds_step": 0.4},
        {
            "vg_start": 0,
            "vg_stop": 0.1,
            "vg_step": 0.1,
            "vds_stop": 0.5,
            "vds_step": 0.5,
        },
    ],
)
def test_the_map_plan_is_what_the_run_sets(lines, grid):
    planned = assert_plan_is_the_run(gate_drain_map, lines=lines, **QUICK, **grid)
    stepped = values(grid["vg_start"], grid["vg_stop"], grid["vg_step"])
    assert planned["levels"]["gate"] == stepped
    walk_backs = len(stepped) - 1 if lines == "raster" else 0
    assert len(planned["levels"]["drain"]) == planned["points"] + walk_backs


def test_the_plans_count_the_points_and_the_settling_time():
    form = {"step": 10.0, "settle": 0.5}
    planned = testing.plan(transfer_curve, params=form)
    assert planned["points"] == 5 and planned["seconds"] == 2.5
    form = {"vds_step": 10.0, "gate_voltages": "0, 5", "settle": 0.1}
    planned = testing.plan(output_curve, params=form)
    # three drain values on each of two lines; every set settles, and so does each line
    assert planned["points"] == 6
    assert planned["seconds"] == pytest.approx(0.1 * 6 + 0.1 * 2)
    form = {**QUICK, "vg_step": 20.0, "vds_step": 0.5, "settle": 0.1, "line_settle": 1}
    planned = testing.plan(gate_drain_map, params=form)
    assert planned["points"] == 9 and planned["seconds"] == pytest.approx(0.9 + 3)


def test_a_form_the_run_would_not_take_has_no_plan():
    assert testing.plan(output_curve, params={"gate_voltages": "0, x"})["levels"] == {}
    big = {"vg_step": 0.001, "vds_step": 0.0001}
    assert testing.plan(gate_drain_map, params=big)["levels"] == {}


# --- headings ----------------------------------------------------------------------------

HEADINGS = {
    "transfer_curve": {
        "Drain": ("Drain", ["vds"]),
        "Gate sweep": ("Sweep del gate", ["vg_start", "vg_stop", "step"]),
        "Direction": ("Direzione", ["sweep_back", "cycles"]),
        "Timing": ("Tempi", ["settle"]),
    },
    "output_curve": {
        "Drain": ("Drain", ["vds_start", "vds_stop", "vds_step"]),
        "Gate sweep": ("Sweep del gate", ["gate_voltages"]),
        "Direction": ("Direzione", ["sweep_back", "cycles"]),
        "Timing": ("Tempi", ["settle"]),
    },
    "gate_drain_map": {
        "Gate": ("Gate", ["vg_start", "vg_stop", "vg_step"]),
        "Drain": ("Drain", ["vds_start", "vds_stop", "vds_step"]),
        "Lines": ("Linee", ["lines"]),
        "Timing": ("Tempi", ["settle", "line_settle"]),
    },
}


@pytest.mark.parametrize("name", HEADINGS)
def test_every_field_sits_under_a_heading_with_english_and_italian_labels(name):
    spec = Manifest.read(Path(__file__).parent).spec(f"fet_sweeps:{name}")
    assert spec.plan is True
    wanted = HEADINGS[name]
    heads = list(dict.fromkeys(plain(p.heading) for p in spec.parameters))
    assert heads == list(wanted)  # in the order of the fields
    for heading, (italian, fields) in wanted.items():
        under = [
            p for p in spec.parameters if p.heading and plain(p.heading) == heading
        ]
        assert [p.name for p in under] == fields
        assert {p.heading["it"] for p in under} == {italian}
        assert {p.heading["en"] for p in under} == {heading}


def plain(heading):
    return heading["en"]
