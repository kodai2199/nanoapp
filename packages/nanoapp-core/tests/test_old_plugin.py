"""A plugin built with SDK 0.5 (format 1, protocol 2) still loads and runs (R13)."""

import importlib.util
from pathlib import Path

from nanoapp_core import bench
from nanoapp_core.runstate import RunState

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("roles_rig", HERE / "roles_rig.py")
rigs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rigs)
rig_for = rigs.rig_for

_meter = importlib.util.spec_from_file_location("filemeter_old", HERE / "filemeter.py")
filemeter = importlib.util.module_from_spec(_meter)
_meter.loader.exec_module(filemeter)

LIMITS = {"max_voltage": 10.0, "max_step": 0.5}
OLD = "sdk05:old_sweep:old_sweep"
FOLDERS = (rigs.TEST_PLUGINS, rigs.REAL_PLUGINS)


def test_an_sdk05_experiment_runs_on_the_simulated_source_meter(rig_for):
    sim = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    built = rigs.compose({"sim": sim}, {"gate": bench.ProjectRole("sim:a", LIMITS)})
    rig = rig_for(built, FOLDERS, env={"offline": False})
    result = rig.run(OLD, {"stop": 1.0, "step": 0.5})
    assert result.state is RunState.DONE and result.safe
    assert [p["vg"] for p in rig.points()] == [0.0, 0.5, 1.0]
    assert ("experiment", 2) in rig.protocols  # the vendored SDK speaks protocol 2
    assert ("sim", 3) in rig.protocols


def test_an_sdk05_experiment_ends_with_its_channel_at_zero(rig_for, tmp_path):
    meter = bench.Instrument(
        "m",
        "file-source-meter",
        str(tmp_path / "m"),
        {},
        {},
        check_every=0.0,
        connect_timeout=5.0,
    )
    built = rigs.compose({"m": meter}, {"gate": bench.ProjectRole("m:a", LIMITS)})
    rig = rig_for(built, FOLDERS)
    result = rig.run(OLD, {"stop": 1.0, "step": 0.5})
    assert result.state is RunState.DONE and result.safe
    assert filemeter.last(tmp_path / "m")["a"] == 0.0
