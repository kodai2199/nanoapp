"""Every point of a long run reaches the saved table, in order (M6 step 10 Y3, F11).

A real session saving a real run (the test experiment `ignores_stop` emits one point and then
waits); 100,000 more points then arrive through the session's own point path, in batches as
the worker sends them. The run is stopped, its folder sealed and read back."""

import importlib.util
import time
from pathlib import Path

from nanoapp_core import table
from nanoapp_core.runstate import RunState
from nanoapp_core.session import SaveTo

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_session_helpers_every_point", HERE / "test_session.py")
crashes = load("test_crashes_helpers_every_point", HERE / "test_crashes.py")
exp = helpers.exp
make = helpers.make  # the fixture: a Rig over real workers

POINTS = 100_000
BATCH = 1_000


def test_every_point_of_a_long_run_reaches_the_saved_table_in_order(make, tmp_path):
    rig = make(crashes.bench(tmp_path))
    save = SaveTo(
        tmp_path / "data" / "Graphene FETs",
        user={"folder": "Giulio", "name": "Giulio"},
        group_name="Graphene FETs",
    )
    run = rig.session.start(exp("ignores_stop"), save=save)
    rig.wait_for(lambda events: rig.count_points() >= 1)  # the experiment's own point
    began = time.monotonic()
    for first in range(1, POINTS + 1, BATCH):
        batch = [
            {"vg": float(i), "elapsed": i * 1e-3} for i in range(first, first + BATCH)
        ]
        rig.session._emit("points", run, points=batch)
    assert time.monotonic() - began < 60
    rig.session.stop()
    result = rig.finish(60.0)
    assert result.state is RunState.ABORTED and result.safe
    stored = table.open_run(result.folder)
    assert not stored.interrupted_now and stored.record["points"] == POINTS + 1
    vg = stored.table().column("vg").to_pylist()
    assert len(vg) == POINTS + 1
    assert vg[0] == 0.0 and vg[1] == 1.0 and vg[-1] == float(POINTS)  # first and last
    assert vg == [float(i) for i in range(POINTS + 1)]  # none lost, none out of order
    crashes.wait_gone(rig.experiment_pids())
