"""An experiment and a driver from different plugins, with list and optional roles (R1, R4)."""

from core_support.rolespec import Role, RoleChannel
from nanoapp_core import instrument_files
from nanoapp_core.runstate import RunState
from nanoapp_sdk.wire import PROTOCOL

from core_support.roles import REAL_PLUGINS, TEST_PLUGINS, compose

SRC_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
FOLDERS = (TEST_PLUGINS, REAL_PLUGINS)


def lockin_instruments(
    sources=("lockin1:aux1", "lockin1:aux2"), meter=None, max_frequency=102000.0
):
    instrument = instrument_files.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": Role("lockin1:ref", {"max_frequency": max_frequency}),
        "sources": Role(channels=tuple(RoleChannel(c, SRC_LIMITS) for c in sources)),
    }
    if meter is not None:
        roles["meter"] = Role(meter)
    return compose({"lockin1": instrument}, roles)


def run(rig_for, built, **kwargs):
    rig = rig_for(built, FOLDERS, env={"offline": False})
    result = rig.run(SWEEP, {"tau": 0.01}, **kwargs)
    assert result.state is RunState.DONE and result.safe, result
    return rig


def test_the_lock_in_sweep_runs_on_the_simulated_lock_in(rig_for):
    rig = run(rig_for, lockin_instruments())
    (point,) = rig.points()
    assert list(point) == ["aux1", "aux2", "X", "Y", "R", "phase"]
    assert len(rig.experiment_pids()) == 1
    names = {name for name, _ in rig.pids}
    assert names == {"experiment", "lockin1"}
    pids = {name: pid for name, pid in rig.pids}
    assert pids["experiment"] != pids["lockin1"]
    assert ("experiment", PROTOCOL) in rig.protocols


def test_a_list_of_no_sources_is_a_point_with_the_lock_in_alone(rig_for):
    rig = run(rig_for, lockin_instruments(sources=()))
    (point,) = rig.points()
    assert list(point) == ["X", "Y", "R", "phase"]


def test_the_optional_meter_left_out_and_given(rig_for):
    (point,) = run(rig_for, lockin_instruments()).points()
    assert "meter" not in point
    built = lockin_instruments(meter="lockin1:in1")
    rig = run(rig_for, built, accept_no_limits={"meter"})
    (point,) = rig.points()
    assert "meter" in point


def test_a_list_of_two_sources_sets_each(rig_for):
    rig = run(rig_for, lockin_instruments())
    (point,) = rig.points()
    assert point["aux1"] == 0.0 and point["aux2"] == 0.0


def test_the_frequency_goes_through_the_lock_in_role_under_its_limit(rig_for):
    for largest, state in ((102000.0, RunState.DONE), (100.0, RunState.FAILED)):
        built = lockin_instruments(max_frequency=largest)
        rig = rig_for(built, FOLDERS, env={"offline": False})
        result = rig.run(SWEEP, {"tau": 0.01, "frequency": 500.0})
        assert result.state is state, result
