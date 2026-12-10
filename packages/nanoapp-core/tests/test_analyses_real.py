"""M8 4a: the real fet-analyses plugin on runs of the real transfer curve, on the simulated
source meter. Real worker processes in environments of their own, as the other real-plugin
tests: one xdist worker, and a stack dump if one hangs."""

import faulthandler
import importlib.util
from pathlib import Path

import pytest

from nanoapp_core import analyses, bench, table
from nanoapp_core.record import Inputs, read_record
from nanoapp_core.runner import Runner, SaveTo, RunSettings
from nanoapp_core.runstate import RunState

pytestmark = pytest.mark.xdist_group("real-plugins")

_spec = importlib.util.spec_from_file_location(
    "analyses_support_real", Path(__file__).with_name("analyses_support.py")
)
support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(support)
REAL = support.REAL_PLUGINS
SWEEP = "transfer-curve:transfer_curve:transfer_curve"
THRESHOLD = "fet-analyses:fet_analyses:threshold_voltage"
VTH = 2.5  # V, the simulated transistor's threshold on a rising gate sweep (FetModel)
LIMITS = {"max_voltage": 30, "max_step": 5}
SLOW = 240  # s: a stack dump when a test hangs


@pytest.fixture(autouse=True)
def _dump_stacks_when_hung():
    faulthandler.dump_traceback_later(SLOW, exit=False)
    yield
    faulthandler.cancel_dump_traceback_later()


@pytest.fixture
def real_runner():
    made = []

    def make(tmp_path):
        data = {
            "instruments": {
                "sim": {
                    "plugin": "sim-source-meter",
                    "address": "SIM::1",
                    "limits": LIMITS,
                    "check_every": 0,
                }
            },
            "roles": {"gate": "sim:a", "drain": "sim:b"},
        }
        runner = Runner(
            [REAL],
            bench.parse(data),
            settings=RunSettings(env={"offline": False}, hello_timeout=120.0),
        )
        made.append(runner)
        return runner

    yield make
    for runner in made:
        runner.close()


def test_threshold_voltage_on_two_transfer_curves_finds_the_models_threshold(
    real_runner, tmp_path
):
    project = tmp_path / "data" / "giulio" / "FETs"
    user = {"folder": "giulio", "name": "Giulio"}
    runner = real_runner(tmp_path)
    folders = []
    for vds in (0.1, 20.0):
        params = {
            "vds": vds,
            "vg_start": -5.0,
            "vg_stop": 15.0,
            "step": 0.25,
            "settle": 0.0,
        }
        runner.start(
            "transfer-curve",
            params,
            save=SaveTo(project, user, "FETs", f"Vds {vds:g}", "chip 1"),
        )
        result = runner.wait(240.0)
        assert result is not None and result.state is RunState.DONE, result
        folders.append(result.folder)

    # the analysis is offered for these two runs, from their manifests and records alone
    plugins = runner.plugins
    found = analyses.offers(plugins, folders)
    names = [o.name for o in found]
    assert names[0] == {"en": "Threshold voltage", "it": "Tensione di soglia"}
    assert found[0].suggested  # the transfer curve names it
    assert found[0].mapping == {"vg": "vg", "ids": "ids", "vds": "vds"}

    analyses.run_analysis(runner, THRESHOLD, folders)
    done = runner.wait(240.0)
    assert done is not None and done.state is RunState.DONE, done
    assert done.folder.parent == project

    record = read_record(done.folder)
    assert record.kind == "analysis" and isinstance(record.source, Inputs)
    assert [i.name for i in record.source.items] == ["Vds 0.1", "Vds 20"]
    rows = table.open_run(done.folder).table().to_pylist()
    forward = [r for r in rows if r["direction"] == "forward"]
    assert {r["run"] for r in forward} == {"Vds 0.1", "Vds 20"}
    for row in forward:
        assert row["vth"] == pytest.approx(VTH, abs=0.1), row
    # small VDS against the gate overdrive reads as the linear regime, a large one as saturation
    assert {r["run"]: r["regime"] for r in forward} == {
        "Vds 0.1": "linear",
        "Vds 20": "saturation",
    }
    assert read_record(done.folder).raw["sample"] == "chip 1"


def test_mobility_on_two_samples_uses_each_runs_own_channel_length(
    real_runner, tmp_path
):
    project = tmp_path / "data" / "giulio" / "FETs"
    user = {"folder": "giulio", "name": "Giulio"}
    runner = real_runner(tmp_path)
    folders = []
    for sample in ("chip 1", "chip 2"):
        params = {
            "vds": 0.1,
            "vg_start": -5.0,
            "vg_stop": 15.0,
            "step": 0.25,
            "settle": 0.0,
        }
        runner.start(
            "transfer-curve",
            params,
            save=SaveTo(project, user, "FETs", f"{sample} curve", sample),
        )
        result = runner.wait(240.0)
        assert result is not None and result.state == RunState.DONE, result
        folders.append(result.folder)
    device = {"channel_width": 1e-3, "oxide_capacitance": 1e-8}
    analyses.run_analysis(
        runner,
        THRESHOLD,
        folders,
        sample_values={
            "chip 1": {"channel_length": 5e-5, **device},
            "chip 2": {"channel_length": 1e-4, **device},
        },
    )
    done = runner.wait(240.0)
    assert done is not None and done.state == RunState.DONE, done
    rows = table.open_run(done.folder).table().to_pylist()
    mobility = {r["run"]: r["mu_lin"] for r in rows if r["direction"] == "forward"}
    assert set(mobility) == {"chip 1 curve", "chip 2 curve"}
    # the same sweep, so the mobility only differs by the length each sample gave
    assert mobility["chip 2 curve"] / mobility["chip 1 curve"] == pytest.approx(
        2.0, rel=0.1
    )
