"""How a run reaches the channels it names: each pick of a list role goes to its own channel,
an item on a missing instrument never starts, a pick of a missing item is a problem on its
field, and only the first layout before any point is accepted."""

from __future__ import annotations

import pytest
from nanoapp_sdk.problem import Problem
from core_support.roles import FOLDERS, LIMITS, SWEEP, ghost_rig, fake_run
from nanoapp_core import bench
from nanoapp_core.errors import Refused
from nanoapp_core.formcheck import Pick
from nanoapp_core.runstate import RunState
from core_support.roles import compose


def test_each_pick_of_a_list_role_reaches_its_own_channel(rig_for):
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": bench.ProjectRole(
            channels=tuple(
                bench.ProjectChannel(c, LIMITS)
                for c in ("lockin1:aux1", "lockin1:aux2", "lockin1:aux3")
            )
        ),
    }
    rig = rig_for(
        compose({"lockin1": instrument}, roles), FOLDERS, env={"offline": False}
    )
    result = rig.run(
        SWEEP,
        {"tau": 0.01},
        roles={
            "sources": (
                Pick("lockin1:aux3", {"use": "fixed", "value": 0.3}, at_end="keep"),
                Pick("lockin1:aux1", {"use": "fixed", "value": 0.5}, at_end="keep"),
            )
        },
    )
    assert result.state is RunState.DONE and result.safe, result
    # what each channel was left at, read back from the driver at the end of the run
    assert result.kept["sources[0]"]["value"] == 0.3  # the first pick: aux3
    assert result.kept["sources[1]"]["value"] == 0.5  # the second pick: aux1


def test_a_run_that_uses_a_list_item_on_a_missing_instrument_never_starts(rig_for):
    rig = ghost_rig(rig_for)
    with pytest.raises(Refused, match=r"sources\[1\] is bound to ghost"):
        rig.runner.start(SWEEP, {"tau": 0.01})
    with pytest.raises(Refused) as caught:
        rig.runner.start(
            SWEEP,
            {"tau": 0.01},
            roles={"sources": (Pick("lockin1:aux1"), Pick("ghost:aux2"))},
        )
    assert "sources[1] is bound to ghost" in caught.value.problems[0]["message"]
    assert rig.experiment_pids() == []


def test_a_run_whose_picks_leave_the_missing_item_out_starts(rig_for):
    rig = ghost_rig(rig_for)
    result = rig.run(SWEEP, {"tau": 0.01}, roles={"sources": (Pick("lockin1:aux1"),)})
    assert result.state is RunState.DONE and result.safe, result


def test_only_the_first_layout_before_any_point_is_accepted():
    runner, fake, events, drain = fake_run()
    try:
        layout = {"run": "r1", "columns": [{"name": "x", "unit": "V"}], "plots": []}
        runner._notice(None, "run.layout", layout)
        runner._notice(None, "run.layout", layout)  # repeated
        runner._notice(None, "run.points", {"run": "r1", "points": [{"x": 1}]})
        runner._notice(None, "run.layout", layout)  # late
        drain()
        kinds = [(e.kind, e.data.get("level")) for e in events]
        assert kinds == [
            ("layout", None),
            ("log", "warning"),
            ("points", None),
            ("log", "warning"),
        ]
        assert "layout" in events[1].data["text"]
    finally:
        fake.finished.set()
        runner.close()


def test_a_pick_of_a_missing_list_item_is_a_problem_on_its_field(rig_for):
    rig = ghost_rig(rig_for)
    with pytest.raises(Refused) as caught:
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
                bench.ProjectChannel("lockin1:aux1", LIMITS),
                bench.ProjectChannel("lockin1:aux2", LIMITS),
            )
        ),
    }
    rig = rig_for(compose({"lockin1": instrument}, roles), FOLDERS)
    with pytest.raises(Refused) as caught:
        rig.runner._take_over({}, {"lockin1:aux2": (0.5, "V")})
    assert caught.value.problem == Problem(
        "kept",
        {"role": "sources[1]", "channel": "lockin1:aux2", "value": 0.5, "unit": "V"},
    )
