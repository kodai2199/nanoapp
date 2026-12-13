"""The run request's picks (M6.4 F3, F4, R4): which channels, in which order, with which
settings and at_end; the problems come on the fields the SDK names. Then runs on real
workers: lock-in sweep with picks and settings, and `Runner.start(roles=...)`."""

import hashlib

import pytest
from nanoapp_core import bench, plugins, table
from nanoapp_core.formcheck import Pick, check_roles, roles_payload
from nanoapp_core.runner import SaveTo
from nanoapp_core.errors import Refused
from nanoapp_core.runstate import RunState
from nanoapp_sdk.tooling.manifest import RoleSpec

from core_support.roles import REAL_PLUGINS, TEST_PLUGINS, compose
from nanoapp_sdk.problem import Problem

SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
FOLDERS = (TEST_PLUGINS, REAL_PLUGINS)
SRC = ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
OFFERED = {"lockin": ["lockin1:ref"], "sources": SRC, "meter": []}
SRC_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


def _decls():
    (plugin,) = [p for p in plugins.find(list(FOLDERS)) if p.name == "lockin-sweep"]
    (entry,) = [e for e in plugin.entries if e.kind == "experiment"]
    return entry.spec.roles


def check(roles, offered=OFFERED, **keys):
    return check_roles(_decls(), offered, roles, at_ends=keys.get("at_ends"))


def fields(problems):
    return [p["field"] for p in problems]


def test_a_list_takes_a_subset_in_the_order_picked():
    chosen, problems = check({"sources": (Pick(SRC[2]), Pick(SRC[0]))})
    assert problems == []
    got = [(c.binding, c.channel) for c in chosen if c.role == "sources"]
    assert got == [("sources[0]", SRC[2]), ("sources[1]", SRC[0])]


def test_a_request_without_picks_for_a_role_takes_the_bench_channels_with_defaults():
    chosen, problems = check({})
    assert problems == []
    assert [c.binding for c in chosen] == [
        "lockin",
        "sources[0]",
        "sources[1]",
        "sources[2]",
    ]
    assert chosen[1].settings["use"] == "fixed" and chosen[1].at_end is None


def test_an_optional_role_is_none_or_a_pick():
    offered = {**OFFERED, "meter": ["lockin1:in1"]}
    chosen, problems = check({"meter": None}, offered)
    assert problems == [] and "meter" not in [c.role for c in chosen]
    chosen, problems = check({"meter": Pick("lockin1:in1")}, offered)
    assert problems == [] and [c.binding for c in chosen if c.role == "meter"] == [
        "meter"
    ]


def test_a_required_role_cannot_be_none():
    _, problems = check({"lockin": None})
    assert fields(problems) == ["lockin"]


def test_a_channel_the_bench_does_not_offer_is_a_problem_on_its_row():
    _, problems = check({"sources": (Pick(SRC[0]), Pick("lockin1:aux9"))})
    assert fields(problems) == ["sources[1]"]
    assert "aux9" in problems[0]["message"]


def test_one_channel_fills_one_role_only_across_the_whole_request():
    offered = {**OFFERED, "meter": ["lockin1:aux1"]}  # the same channel for two roles
    _, problems = check(
        {"sources": (Pick(SRC[0]),), "meter": Pick("lockin1:aux1")}, offered
    )
    assert fields(problems) == ["meter"]
    _, problems = check({"sources": (Pick(SRC[0]), Pick(SRC[0]))})
    assert fields(problems) == ["sources[1]"]


def test_counts_stay_within_min_and_max():
    many = [f"lockin1:aux{i}" for i in range(8)]
    _, problems = check(
        {"sources": tuple(Pick(c) for c in many[:7])}, {**OFFERED, "sources": many}
    )
    assert fields(problems) == ["sources"] and "at most 6" in problems[0]["message"]
    role = RoleSpec("s", "DCSource", (), shape="list", min=2)
    _, problems = check_roles([role], {"s": ["a", "b"]}, {"s": (Pick("a"),)})
    assert fields(problems) == ["s"] and "at least 2" in problems[0]["message"]


def test_the_at_end_must_be_one_the_role_or_the_driver_allows():
    allow = lambda role, channel: ("zero", "keep")  # noqa: E731
    # the role declares none: the driver's kind speaks
    chosen, problems = check({"sources": (Pick(SRC[0], at_end="keep"),)}, at_ends=allow)
    assert problems == [] and chosen[1].at_end == "keep"
    _, problems = check(
        {"sources": (Pick(SRC[0], at_end="keep"),)}, at_ends=lambda r, c: ("zero",)
    )
    assert fields(problems) == ["sources[0]"]
    # the role declares its own at_end values: they win over the driver's
    role = RoleSpec("gate", "SourceMeter", (), at_end=("keep",))
    _, problems = check_roles(
        [role], {"gate": ["m:a"]}, {"gate": Pick("m:a", at_end="zero")}, at_ends=allow
    )
    assert fields(problems) == ["gate"]
    _, problems = check_roles(
        [role],
        {"gate": ["m:a"]},
        {"gate": Pick("m:a", at_end="sideways")},
        at_ends=allow,
    )
    assert fields(problems) == ["gate"]


def test_settings_are_checked_where_the_when_applies():
    inner = {"use": "inner", "start": 0.0, "stop": 1.0, "points": 3}
    chosen, problems = check({"sources": (Pick(SRC[0], inner),)})
    assert problems == []
    assert chosen[1].settings == inner  # `value` is hidden under "inner": left out
    _, problems = check(
        {"sources": (Pick(SRC[0]), Pick(SRC[1], {**inner, "points": 1}))}
    )
    assert fields(problems) == ["sources[1].points"]
    _, problems = check({"sources": (Pick(SRC[0], {"use": "sideways"}),)})
    assert fields(problems) == ["sources[0].use"]
    _, problems = check({"sources": (Pick(SRC[0], {"nope": 1}),)})
    assert fields(problems) == [
        "sources[0]"
    ]  # an unknown setting is the pick's own fault
    _, problems = check({"lockin": Pick("lockin1:ref", {"x": 1})})
    assert fields(problems) == ["lockin"]  # a role without settings takes none


def test_every_problem_is_listed_and_an_unknown_role_is_one():
    _, problems = check(
        {
            "sources": (Pick("lockin1:nope"), Pick(SRC[0], {"use": "bad"})),
            "ghost": Pick("x"),
        }
    )
    assert sorted(fields(problems)) == ["ghost", "sources[0]", "sources[1].use"]


def test_the_payload_is_plain_data_in_the_picks_order():
    chosen, _ = check({"sources": (Pick(SRC[2], {"use": "fixed", "value": 1.0}),)})
    sent = roles_payload(
        _decls(), chosen, bindings=True, at_ends={"sources[0]": "zero"}
    )
    assert sent["meter"] is None
    assert sent["lockin"] == {
        "channel": "lockin1:ref",
        "kind": "LockIn",
        "settings": {},
        "binding": "lockin",
    }
    assert sent["sources"] == [
        {
            "channel": SRC[2],
            "kind": "DCSource",
            "settings": {"use": "fixed", "value": 1.0},
            "at_end": "zero",
            "binding": "sources[0]",
        }
    ]


# runs on real workers


def lockin_bench():
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": bench.ProjectRole(
            channels=tuple(bench.ProjectChannel(c, SRC_LIMITS) for c in SRC)
        ),
    }
    return compose({"lockin1": instrument}, roles)


def run(rig_for, **kwargs):
    rig = rig_for(lockin_bench(), FOLDERS, env={"offline": False})
    result = rig.run(SWEEP, {"tau": 0.01}, **kwargs)
    return rig, result


def test_a_run_with_picks_binds_them_in_order_with_their_settings(rig_for):
    rig, result = run(
        rig_for,
        roles={
            "sources": (
                Pick(
                    "lockin1:aux3",
                    {"use": "inner", "start": 0.0, "stop": 1.0, "points": 3},
                ),
                Pick("lockin1:aux1", {"use": "fixed", "value": 0.5}),
            )
        },
    )
    assert result.state == RunState.DONE and result.safe, result
    points = rig.points()
    assert [list(p) for p in points[:1]] == [["aux3", "aux1", "X", "Y", "R", "phase"]]
    assert [p["aux3"] for p in points] == [0.0, 0.5, 1.0]
    assert {p["aux1"] for p in points} == {0.5}


def test_a_run_can_keep_an_at_end_the_pick_names(rig_for):
    rig, result = run(
        rig_for,
        roles={"sources": (Pick("lockin1:aux2", {"value": 0.5}, at_end="keep"),)},
    )
    assert result.state == RunState.DONE and result.safe
    assert result.kept["sources[0]"]["value"] == 0.5


def test_a_pick_that_does_not_fit_refuses_the_start_with_its_problems(rig_for):
    rig = rig_for(lockin_bench(), FOLDERS, env={"offline": False})
    with pytest.raises(Refused) as caught:
        rig.runner.start(
            SWEEP,
            {"tau": 0.01},
            roles={"sources": (Pick("lockin1:aux1"), Pick("lockin1:aux1"))},
        )
    assert [p["field"] for p in caught.value.problems] == ["sources[1]"]
    assert rig.experiment_pids() == []  # nothing began


def test_pulses_follows_a_csv_file_on_two_source_meters(rig_for):
    smu = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    limits = {"max_voltage": 10.0, "max_step": 0.5}
    built = compose(
        {"sim": smu},
        {
            "gate": bench.ProjectRole("sim:a", limits),
            "bias": bench.ProjectRole("sim:b", limits),
        },
    )
    rig = rig_for(built, FOLDERS, env={"offline": False})
    data = b"gate\n0.0\n1.0\n2.0\n"
    result = rig.run(
        "pulses:pulses:pulses",
        {
            "voltages": {
                "name": "v.csv",
                "data": data,
                "sha256": hashlib.sha256(data).hexdigest(),
            },
            "bias_points": 2,
        },
        roles={"gate": Pick("sim:a"), "bias": Pick("sim:b")},
    )
    assert result.state == RunState.DONE and result.safe, result
    points = (
        rig.points()
    )  # saved: no; its record takes a file's name and hash in step 4c
    assert [(p["gate"], p["bias"]) for p in points] == [
        (g, b) for b in (0.0, 0.1) for g in (0.0, 1.0, 2.0)
    ]
    assert all(list(p) == ["gate", "bias", "current"] for p in points)


# the no-limits gate judges the channels picked, not the bench's list order


def gated_bench(unlimited):
    """The sweep's bench with `unlimited` (channel texts) given no limits."""
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": bench.ProjectRole(
            channels=tuple(
                bench.ProjectChannel(c, {} if c in unlimited else SRC_LIMITS)
                for c in SRC
            )
        ),
    }
    return compose({"lockin1": instrument}, roles)


def test_an_unlimited_channel_picked_first_is_refused_whatever_its_place_on_the_bench(
    rig_for,
):
    rig = rig_for(gated_bench({SRC[2]}), FOLDERS, env={"offline": False})
    with pytest.raises(Refused, match="lockin1:aux3 has no limits"):
        rig.runner.start(SWEEP, {"tau": 0.01}, roles={"sources": (Pick(SRC[2]),)})
    assert rig.experiment_pids() == []


def test_a_pick_with_limits_is_not_refused_for_an_unpicked_channel_without(rig_for):
    rig = rig_for(gated_bench({SRC[0]}), FOLDERS, env={"offline": False})
    result = rig.run(SWEEP, {"tau": 0.01}, roles={"sources": (Pick(SRC[2]),)})
    assert result.state == RunState.DONE and result.safe, result


def test_the_record_names_the_picked_channels_accepted_without_limits(
    rig_for, tmp_path
):
    rig = rig_for(gated_bench({SRC[0], SRC[2]}), FOLDERS, env={"offline": False})
    result = rig.run(
        SWEEP,
        {"tau": 0.01},
        roles={"sources": (Pick(SRC[2]), Pick(SRC[1]))},
        accept_no_limits=True,
        save=SaveTo(
            tmp_path / "data" / "Project",
            user={"folder": "Giulio", "name": "Giulio"},
            project_name="Project",
        ),
    )
    assert result.state == RunState.DONE, result
    record = table.open_run(result.folder).record
    assert record["source"]["bench"]["no_limits"]["instruments"] == [SRC[2]]


def test_the_refusal_of_a_start_has_a_code_and_its_facts(rig_for):
    # the same code and facts as the blocker that says it, so the app words it once
    rig = rig_for(gated_bench({SRC[2]}), FOLDERS, env={"offline": False})
    with pytest.raises(Refused) as caught:
        rig.runner.start(SWEEP, {"tau": 0.01}, roles={"sources": (Pick(SRC[2]),)})
    assert caught.value.problem == Problem("no-limits", {"role": "lockin1:aux3"})
    assert rig.experiment_pids() == []


@pytest.mark.parametrize(
    "shape, roles, lists, code, facts",
    [
        ("list", {"x": ("a", "1")}, {}, "wrong-shape", {"role": "x", "shape": "list"}),
        (
            "single",
            {},
            {"x": [("a", "1")]},
            "wrong-shape",
            {"role": "x", "shape": "single"},
        ),
        (
            "list",
            {},
            {"x": [("a", "1")]},
            "list-too-short",
            {"role": "x", "have": 1, "min": 2},
        ),
        (
            "list",
            {},
            {"x": [("a", "1")] * 4},
            "list-too-long",
            {"role": "x", "have": 4, "max": 3},
        ),
        ("single", {}, {}, "missing-role", {"role": "x", "kind": "DCSource"}),
    ],
)
def test_a_bench_that_does_not_give_the_role_refuses_with_the_blockers_code(
    shape, roles, lists, code, facts
):
    from types import SimpleNamespace

    from nanoapp_core.runner import _bench_targets

    item = SimpleNamespace(name="x", shape=shape, min=2, max=3, kind="DCSource")
    bench_ = SimpleNamespace(roles=roles, lists=lists)
    with pytest.raises(Refused) as caught:
        _bench_targets(item, bench_)
    assert caught.value.problem == Problem(code, facts)


def test_the_experiments_own_refusal_is_quoted_without_the_sdks_prefix():
    from nanoapp_core.runner import _wrapped
    from nanoapp_sdk.transport.protocol import RemoteError

    problems = RemoteError(
        "ParameterError", "the form has problems: vg: too high; vd: negative"
    )
    wrapped = _wrapped(problems, "sentence")
    assert wrapped.problem == Problem(
        "experiment-refused", {"said": "vg: too high; vd: negative"}
    )
    assert str(wrapped) == "The experiment refused to start: vg: too high; vd: negative"
    # what the author's own code said stays as it was
    own = _wrapped(RemoteError("RuntimeError", "the form has problems: mine"), "s")
    assert own.problem == Problem(
        "experiment-refused", {"said": "the form has problems: mine"}
    )
