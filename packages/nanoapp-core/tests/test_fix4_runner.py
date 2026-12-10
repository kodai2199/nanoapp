"""The runner's second round of review fixes (M6.4 fix 4, G2): a run that ran is never reported
as unstarted, no folder is left by a failed record, a missing list item is a per-field problem,
no instrument call follows the end, a kept channel names its list item, one file-name rule."""

import base64
import hashlib
import importlib.util
from pathlib import Path

import pytest
from nanoapp_core import bench, experiments
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import Refused
from nanoapp_core.formcheck import Pick
from nanoapp_core.record import RecordError
from nanoapp_core.runner import SaveTo
from nanoapp_sdk.declare.params import file_name_problem
from nanoapp_sdk.transport.protocol import RemoteError

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rigs = _load("fix4_roles_rig", HERE / "roles_rig.py")
rig_for = rigs.rig_for
FOLDERS = (rigs.TEST_PLUGINS, rigs.REAL_PLUGINS)
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
PULSES = "pulses:pulses:pulses"
LIM = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 0.0}
SRC_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


# -- 1: a run that ran is started -----------------------------------------------------------


def test_a_worker_saying_never_started_cannot_hide_a_call_or_a_point():
    run = runner_module._Run("r1", {}, ["a"])
    run.live = True
    run.begun = ["a"]
    run.never_started = True
    assert run.unstarted() and run.safe_targets() == []
    run.routed.add("a")  # a call was routed: hardware may have moved
    assert not run.unstarted() and run.safe_targets() == ["a"]
    run.routed.clear()
    run.points_seen = True  # data arrived
    assert not run.unstarted() and run.safe_targets() == ["a"]


def test_a_start_not_accepted_stays_unstarted_even_with_a_routed_call():
    run = runner_module._Run("r1", {}, ["a"])
    run.begun = ["a"]
    run.routed.add("a")  # live is False: a start that timed out
    assert run.unstarted() and run.safe_targets() == ["a"]


# -- 2: no leftover run folder --------------------------------------------------------------


def _file(name, data=b"0.0\n1.0\n"):
    return {
        "name": name,
        "data": base64.b64encode(data).decode(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _pulses_rig(rig_for):
    smu = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    built = rigs.compose(
        {"sim": smu},
        {
            "gate": bench.ProjectRole("sim:a", LIM),
            "bias": bench.ProjectRole("sim:b", LIM),
        },
    )
    return rig_for(built, FOLDERS, env={"offline": False})


def _start_pulses(rig, project):
    return rig.runner.start(
        PULSES,
        {"voltages": _file("v.csv"), "bias_points": 2},
        save=SaveTo(project, user={"folder": "G", "name": "G"}, project_name="P"),
    )


def test_a_record_writer_that_fails_leaves_no_run_folder(
    rig_for, tmp_path, monkeypatch
):
    def refuse(folder, record):
        raise RecordError(folder / "run.json", OSError(28, "no room"))

    monkeypatch.setattr(runner_module, "RecordWriter", refuse)
    rig = _pulses_rig(rig_for)
    with pytest.raises(Refused, match="no room"):
        _start_pulses(rig, tmp_path / "project")
    assert list((tmp_path / "project").iterdir()) == []
    assert rig.experiment_pids() == []


def test_any_error_in_the_record_leaves_no_run_folder(rig_for, tmp_path, monkeypatch):
    def broken(*args):
        raise RecordError(Path("inputs/v.csv"), OSError(28, "cannot copy"))

    monkeypatch.setattr(runner_module.Runner, "_record_parameters", broken)
    rig = _pulses_rig(rig_for)
    with pytest.raises(Refused, match="cannot copy"):
        _start_pulses(rig, tmp_path / "project")
    assert list((tmp_path / "project").iterdir()) == []

    def surprising(*args):
        raise ValueError("odd")

    monkeypatch.setattr(runner_module.Runner, "_record_parameters", surprising)
    with pytest.raises(ValueError):
        _start_pulses(rig, tmp_path / "project")
    assert list((tmp_path / "project").iterdir()) == []


# -- 3, 5: a missing list item and a kept list item -----------------------------------------


def _ghost_rig(rig_for):
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": bench.ProjectRole(
            channels=(
                bench.ProjectChannel("lockin1:aux1", SRC_LIMITS),
                bench.ProjectChannel("ghost:aux2", SRC_LIMITS),
            )
        ),
    }
    return rig_for(rigs.compose({"lockin1": instrument}, roles), FOLDERS)


def test_a_pick_of_a_missing_list_item_is_a_problem_on_its_field(rig_for):
    rig = _ghost_rig(rig_for)
    with pytest.raises(Refused, match=r"sources\[1\] is bound to ghost") as caught:
        rig.runner.start(
            SWEEP,
            {"tau": 0.01},
            roles={"sources": (Pick("lockin1:aux1"), Pick("ghost:aux2"))},
        )
    (problem,) = caught.value.problems
    assert problem["field"] == "sources[1]"
    assert "ghost" in problem["message"] and problem["code"]
    assert rig.experiment_pids() == []


def test_a_kept_channel_no_role_uses_names_its_list_item(rig_for):
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "sources": bench.ProjectRole(
            channels=(
                bench.ProjectChannel("lockin1:aux1", SRC_LIMITS),
                bench.ProjectChannel("lockin1:aux2", SRC_LIMITS),
            )
        ),
    }
    rig = rig_for(rigs.compose({"lockin1": instrument}, roles), FOLDERS)
    with pytest.raises(Refused) as caught:
        rig.runner._take_over({}, {"lockin1:aux2": (0.5, "V")})
    assert caught.value.kept == ("sources[1]", "lockin1:aux2", 0.5, "V")


# -- 4: no call once the end began ----------------------------------------------------------


def test_a_call_arriving_once_the_run_is_ending_is_refused(rig_for):
    rig = _ghost_rig(rig_for)
    run = runner_module._Run("r1", {"gate": ("lockin1", "aux1")}, ["lockin1"])
    run.ending = True
    params = {"run": "r1", "name": "gate", "method": "set", "args": [0.1]}
    with pytest.raises(RemoteError) as caught:
        rig.runner._serve(run, "kind.call", params)
    assert caught.value.type == "StaleRun"
    assert run.routed == set()


# -- 6: one file-name rule ------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [".csv", "a\x85b", "CON.txt", "a.", "café.csv", "", "..", "C:x", "a.txt ", "v.csv"],
)
def test_the_core_and_the_sdk_judge_a_file_name_alike(name):
    problem = file_name_problem(name)
    _, refusal = experiments._file({}, {"name": name, "data": b"x"})
    assert (refusal == ("bad-name", (name,))) is (problem is not None)
    if problem is not None:
        with pytest.raises(OSError):
            runner_module._input_name(name, set())
