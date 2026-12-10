"""What can run on a bench: offers, the first thing in the way, and the form's parameters."""

from __future__ import annotations

from pathlib import Path

import pytest
from nanoapp_core import plugins
from nanoapp_core.errors import Blocker
from nanoapp_core.experiments import blockers, check_parameters, offers
from nanoapp_core.live.views import (
    BenchView,
    Choice,
    InstrumentView,
    NotSafe,
    RoleView,
    SearchView,
    WalkView,
    ZeroView,
)
from nanoapp_sdk.declare.params import ParameterError, check_values
from nanoapp_sdk.tooling import manifest

PARAMETERS = [
    {
        "name": "vds",
        "type": "float",
        "unit": "V",
        "default": 0.1,
        "min": -1.0,
        "max": 1.0,
    },
    {"name": "n", "type": "int", "default": 3, "min": 1},
    {"name": "mode", "type": "str", "default": "a", "choices": ["a", "b"]},
    {"name": "fast", "type": "bool", "default": False},
    {"name": "label", "type": "str", "default": ""},
]


def declare(ref: str, name: str, roles, parameters=()) -> dict:
    return {
        "format": manifest.FORMAT,
        "entry": ref,
        "kind": "experiment",
        "name": name,
        "roles": [{"name": n, "kind": k} for n, k in roles],
        "columns": [{"name": "vg", "unit": "V"}, {"name": "ids", "unit": "A"}],
        "plots": [["vg", "ids"]],
        "in_name": [],
        "parameters": list(parameters),
    }


def make(root: Path, folder: str, blocks: list[dict], sync: bool = True) -> Path:
    path = root / folder
    path.mkdir(parents=True)
    entries = ", ".join(f'"{b["entry"]}"' for b in blocks)
    text = f'[project]\nname = "{folder}"\nversion = "2.0"\n\n'
    text += f"[tool.nanoapp]\nentries = [{entries}]\n"
    if sync:
        text += "\n" + manifest.render(blocks)
    (path / "pyproject.toml").write_text(text, encoding="utf-8")
    return path


def role(name="gate", kind="SourceMeter", channel="smu1:a", **kw) -> RoleView:
    fields = dict(
        name=name,
        kind=kind,
        needed_by=("Demo",),
        channel=channel,
        choices=(Choice("smu1:a", "smu1", "a", name),),
        missing=None,
        limits=(),
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(),
        setting=None,
        can_set=True,
        cannot_set_why=None,
        walk=None,
        output=None,
    )
    fields.update(kw)
    return RoleView(**fields)


def instrument(name="smu1", state="connected") -> InstrumentView:
    return InstrumentView(
        name, "drv", "Driver", "addr", False, state, None, None, ("a",), True, None
    )


def view(
    roles=None, instruments=None, zero=None, paused=False, lent=False
) -> BenchView:
    return BenchView(
        instruments=tuple(instruments if instruments is not None else [instrument()]),
        roles=tuple(roles if roles is not None else [role()]),
        ready=True,
        next="",
        waiting=(),
        search=SearchView(False),
        drivers=(),
        zero=zero or ZeroView("idle"),
        problems=(),
        paused=paused,
        lent=lent,
    )


@pytest.fixture
def entry(tmp_path) -> plugins.PluginEntry:
    make(
        tmp_path,
        "demo",
        [declare("demo_mod:demo", "Demo", [("gate", "SourceMeter")], PARAMETERS)],
    )
    (found,) = plugins.find([tmp_path])
    return found.entries[0]


def codes(entry, v, **kw) -> list[str]:
    return [b.code for b in blockers(entry, v, prepared=lambda _: True, **kw)]


def test_a_ready_bench_leaves_nothing_in_the_way(entry) -> None:
    assert blockers(entry, view(), prepared=lambda _: True) == ()


def test_no_bench_means_every_role_is_missing(entry) -> None:
    assert blockers(entry, None, prepared=lambda _: True) == (
        Blocker("missing-role", ("gate", "SourceMeter")),
    )


def test_a_run_going_comes_first(entry) -> None:
    v = view(roles=[role(channel=None)])
    found = blockers(entry, v, running="Transfer curve", prepared=lambda _: False)
    assert found[0] == Blocker("run-active", ("Transfer curve",))
    assert [b.code for b in found] == ["run-active", "preparing", "missing-role"]


def test_not_safe_names_the_role_and_channel(entry) -> None:
    zero = ZeroView("failed", (NotSafe("gate", "smu1 channel a", "lost", 2.0),))
    found = blockers(entry, view(zero=zero), prepared=lambda _: True)
    assert found == (Blocker("not-safe", ("gate", "smu1 channel a")),)


def test_a_plugin_not_prepared_is_preparing(entry) -> None:
    found = blockers(entry, view(), prepared=lambda name: name != "demo")
    assert found == (Blocker("preparing", ("demo",)),)


def test_a_role_with_no_channel_is_missing(entry) -> None:
    assert codes(entry, view(roles=[role(channel=None)])) == ["missing-role"]
    assert codes(entry, view(roles=[])) == ["missing-role"]


def test_a_role_of_another_kind_is_wrong_kind(entry) -> None:
    found = blockers(entry, view(roles=[role(kind="Gate")]), prepared=lambda _: True)
    assert found == (Blocker("wrong-kind", ("gate", "SourceMeter", "Gate")),)


@pytest.mark.parametrize("state", ["not connected", "connecting", "not reachable"])
def test_an_instrument_not_connected_blocks(entry, state) -> None:
    v = view(instruments=[instrument(state=state)])
    assert blockers(entry, v, prepared=lambda _: True) == (
        Blocker("not-connected", ("gate", "smu1")),
    )


def test_a_channel_missing_on_this_pc_is_not_connected(entry) -> None:
    v = view(roles=[role(missing=("not-on-this-pc", "smu9"))], instruments=[])
    assert blockers(entry, v, prepared=lambda _: True) == (
        Blocker("not-connected", ("gate", "smu9")),
    )


def test_limits_incomplete_and_none(entry) -> None:
    assert codes(entry, view(roles=[role(limits_state="incomplete")])) == [
        "limits-incomplete"
    ]
    assert codes(entry, view(roles=[role(limits_state="none")])) == ["no-limits"]


def test_a_role_accepted_without_limits_does_not_block(entry) -> None:
    v = view(roles=[role(limits_state="none", accepted=True)])
    assert codes(entry, v) == []
    v = view(roles=[role(limits_state="incomplete", accepted=True)])
    assert codes(entry, v) == []


def test_an_output_away_from_zero_blocks_with_its_value(entry) -> None:
    found = blockers(entry, view(roles=[role(output=2.0)]), prepared=lambda _: True)
    assert found == (Blocker("output-not-zero", ("gate", 2.0)),)
    assert codes(entry, view(roles=[role(output=0.0)])) == []


def test_a_walk_a_zero_or_a_pause_makes_the_bench_busy(entry) -> None:
    walk = WalkView(0.0, "walking", 1.0)
    assert codes(entry, view(roles=[role(walk=walk)])) == ["bench-busy"]
    assert codes(entry, view(zero=ZeroView("running"))) == ["bench-busy"]
    assert codes(entry, view(paused=True)) == ["bench-busy"]


def test_a_walk_on_a_role_the_experiment_does_not_use_still_makes_the_bench_busy(
    entry,
) -> None:
    walk = WalkView(0.0, "walking", 1.0)
    v = view(roles=[role(), role(name="spare", channel="smu1:b", walk=walk)])
    assert codes(entry, v) == ["bench-busy"]


def test_a_not_safe_item_of_a_role_the_experiment_does_not_use_blocks(entry) -> None:
    zero = ZeroView("failed", (NotSafe("spare", "smu1 channel b", "lost", 2.0),))
    found = blockers(entry, view(zero=zero), prepared=lambda _: True)
    assert found == (Blocker("not-safe", ("spare", "smu1 channel b")),)


def test_a_lent_bench_is_run_active_with_the_name_given_or_empty(entry) -> None:
    lent = view(lent=True)
    found = blockers(entry, lent, running="Transfer curve", prepared=lambda _: True)
    assert found == (Blocker("run-active", ("Transfer curve",)),)
    found = blockers(entry, lent, prepared=lambda _: True)
    assert found == (Blocker("run-active", ("",)),)
    assert codes(entry, view(lent=False)) == []


def test_a_lent_bench_with_other_trouble_has_run_active_first(entry) -> None:
    v = view(roles=[role(limits_state="none")], lent=True)
    assert codes(entry, v) == ["run-active", "no-limits"]


def test_a_pause_is_bench_busy_even_when_lent_is_false(entry) -> None:
    assert codes(entry, view(paused=True, lent=False)) == ["bench-busy"]


def test_a_view_without_the_lent_field_is_not_lent(entry) -> None:
    class Old:
        zero = ZeroView("idle")
        roles = (role(),)
        instruments = (instrument(),)
        paused = False

    assert blockers(entry, Old(), prepared=lambda _: True) == ()


def test_the_reasons_come_in_the_order_of_priority(entry) -> None:
    walk = WalkView(0.0, "walking", 1.0)
    v = view(
        roles=[role(limits_state="none", output=1.0, walk=walk)],
        instruments=[instrument(state="not connected")],
        zero=ZeroView("failed", (NotSafe("gate", "smu1 channel a", "lost", 1.0),)),
    )
    assert codes(entry, v, running="X") == [
        "run-active",
        "not-safe",
        "not-connected",
        "no-limits",
        "output-not-zero",
        "bench-busy",
    ]


def test_offers_list_every_experiment_with_what_the_manifest_says(tmp_path) -> None:
    make(
        tmp_path,
        "two",
        [
            declare("m:one", "One", [("gate", "SourceMeter")], PARAMETERS),
            declare("m:two", "Two", [("a", "SourceMeter"), ("b", "SourceMeter")]),
        ],
    )
    found = offers([tmp_path], view(), prepared=lambda _: True)
    assert [o.name for o in found] == ["One", "Two"]
    one, two = found
    assert one.plugin == "two" and one.version == "2.0"
    assert one.folder == (tmp_path / "two").resolve()
    assert one.roles == (("gate", "SourceMeter"),)
    assert two.roles == (("a", "SourceMeter"), ("b", "SourceMeter"))
    assert one.columns == {"vg": "V", "ids": "A"}
    assert one.plots == (["vg", "ids"],)
    assert [p["name"] for p in one.parameters] == [p["name"] for p in PARAMETERS]
    assert one.blockers == () and one.problem is None
    assert [b.detail[0] for b in two.blockers] == ["a", "b"]


def test_a_name_and_labels_in_several_languages_pass_through_an_offer(tmp_path) -> None:
    name = {"en": "One", "it": "Uno"}
    block = declare("m:one", name, [("gate", "SourceMeter")])
    parameters = [{"name": "vds", "type": "float", "default": 0.1, "label": name}]
    block["parameters"] = parameters
    block["columns"] = [{"name": "vg", "unit": "V", "label": name}]
    make(tmp_path, "langs", [block])
    (offer,) = offers([tmp_path], view(), prepared=lambda _: True)
    assert offer.problem is None
    assert offer.name == name
    assert offer.parameters[0]["label"] == name
    assert offer.column_labels == {"vg": name}  # a column without a label has none


def test_the_ref_of_an_offer_is_what_start_resolves(tmp_path) -> None:
    make(
        tmp_path,
        "two",
        [declare("m:one", "One", []), declare("m:two", "Two", [])],
    )
    found = offers([tmp_path], None, prepared=lambda _: True)
    (all_plugins,) = [plugins.find([tmp_path])]
    for offer in found:
        resolved = plugins.resolve(all_plugins, offer.ref, "experiment")
        assert resolved.name == offer.name


def test_a_plugin_that_cannot_be_read_is_offered_with_its_problem(tmp_path) -> None:
    make(tmp_path, "good", [declare("m:one", "One", [])])
    make(tmp_path, "unsynced", [declare("m:x", "X", [])], sync=False)
    bad = tmp_path / "broken"
    bad.mkdir()
    (bad / "pyproject.toml").write_text(
        "[tool.nanoapp\nentries = nope\n", encoding="utf-8"
    )
    found = offers([tmp_path], None, prepared=lambda _: True)
    by_plugin = {o.plugin: o for o in found}
    assert set(by_plugin) == {"good", "unsynced", "broken"}
    for name in ("unsynced", "broken"):
        offer = by_plugin[name]
        assert offer.problem is not None
        assert "pyproject.toml" in offer.problem
        assert offer.blockers == () and offer.roles == () and offer.parameters == ()
        assert offer.folder == (tmp_path / name).resolve()
    assert by_plugin["good"].problem is None


def test_a_plugin_without_a_built_environment_is_preparing(tmp_path) -> None:
    make(tmp_path, "demo", [declare("m:one", "One", [])])
    (offer,) = offers([tmp_path], view())
    assert offer.blockers == (Blocker("preparing", ("demo",)),)


def test_a_driver_plugin_gives_no_offer(tmp_path) -> None:
    block = {
        "format": manifest.FORMAT,
        "entry": "m:d",
        "kind": "driver",
        "name": "D",
        "kinds": [],
        "channels": [],
    }
    make(tmp_path, "drv", [block])
    assert offers([tmp_path], None, prepared=lambda _: True) == []


# the form's parameters


def sdk_accepts(entry, values) -> bool:
    specs = entry.spec.parameters
    try:
        check_values(specs, values)
    except ParameterError:
        return False
    return True


def test_good_values_and_no_values_are_fine(entry) -> None:
    converted, problems = check_parameters(entry, {})
    assert problems == {}
    assert converted == {"vds": 0.1, "n": 3, "mode": "a", "fast": False, "label": ""}
    good = {"vds": 0.5, "n": 2, "mode": "b", "fast": True, "label": "x"}
    assert check_parameters(entry, good) == (good, {})


def test_a_whole_number_for_a_float_comes_back_as_a_float(entry) -> None:
    converted, problems = check_parameters(entry, {"vds": 1})
    assert problems == {} and type(converted["vds"]) is float


def test_typed_text_is_read_by_the_one_rule_for_numbers(entry) -> None:
    for text, number in [("0,5", 0.5), (" 1 ", 1.0), ("1e-1", 0.1), ("+.5", 0.5)]:
        converted, problems = check_parameters(entry, {"vds": text})
        assert problems == {} and converted["vds"] == number
        assert type(converted["vds"]) is float
    for text in ["1_0", "1 000", "abc", "1,0,0", "0x1", "1.5.2"]:
        assert check_parameters(entry, {"vds": text})[1] == {
            "vds": ("not-a-number", ())
        }


def test_empty_text_is_empty(entry) -> None:
    for text in ["", "   "]:
        assert check_parameters(entry, {"vds": text})[1] == {"vds": ("empty", ())}
        assert check_parameters(entry, {"n": text})[1] == {"n": ("empty", ())}


def test_every_wrong_value_has_a_code_and_a_detail(entry) -> None:
    converted, wrong = check_parameters(
        entry,
        {"vds": 5.0, "n": 0, "mode": "c", "fast": 1, "label": 3},
    )
    assert wrong == {
        "vds": ("above-max", (1.0, "V")),
        "n": ("below-min", (1, "")),
        "mode": ("not-a-choice", (("a", "b"),)),
        "fast": ("wrong-type", ("bool",)),
        "label": ("wrong-type", ("str",)),
    }
    assert converted == {}  # no parameter without a problem was given


def test_converted_holds_only_what_has_no_problem(entry) -> None:
    converted, wrong = check_parameters(entry, {"vds": "0,5", "n": 0, "mode": "b"})
    assert list(wrong) == ["n"]
    assert converted == {"vds": 0.5, "mode": "b", "fast": False, "label": ""}


def test_below_min_not_a_number_and_not_finite(entry) -> None:
    nan, inf = float("nan"), float("inf")
    assert check_parameters(entry, {"vds": -2.0})[1] == {
        "vds": ("below-min", (-1.0, "V"))
    }
    for bad in [nan, inf, -float("inf"), "inf", "-inf", "nan", "NaN", "1e400", 10**400]:
        assert check_parameters(entry, {"vds": bad})[1] == {
            "vds": ("not-a-number", ())
        }, bad
    assert check_parameters(entry, {"n": nan})[1] == {"n": ("not-a-number", ())}


def test_the_bounds_are_inclusive_at_the_edge(entry) -> None:
    for edge in [-1.0, 1.0, "1", "-1", "1,0"]:
        assert check_parameters(entry, {"vds": edge})[1] == {}
    assert check_parameters(entry, {"n": 1})[1] == {}
    assert check_parameters(entry, {"n": "1"})[1] == {}
    assert check_parameters(entry, {"vds": 1.0000001})[1] != {}
    assert check_parameters(entry, {"vds": "-1.0000001"})[1] != {}


def test_an_int_takes_whole_text_and_refuses_a_fraction(entry) -> None:
    converted, problems = check_parameters(entry, {"n": "3"})
    assert problems == {} and converted["n"] == 3 and type(converted["n"]) is int
    assert check_parameters(entry, {"n": " +4 "})[0]["n"] == 4
    for bad in ["3.0", "3,0", "3.5", "1e1", 3.5, -0.5]:
        assert check_parameters(entry, {"n": bad})[1] == {
            "n": ("not-an-integer", ())
        }, bad
    assert check_parameters(entry, {"n": "x"})[1] == {"n": ("not-a-number", ())}
    big = check_parameters(entry, {"n": 10**30})
    assert big == ({**big[0], "n": 10**30}, {})


def test_a_whole_float_for_an_int_is_taken_as_an_int(entry) -> None:
    converted, problems = check_parameters(entry, {"n": 2.0})
    assert problems == {} and converted["n"] == 2 and type(converted["n"]) is int


def test_a_boolean_is_not_a_number(entry) -> None:
    assert check_parameters(entry, {"vds": True})[1] == {
        "vds": ("wrong-type", ("float",))
    }
    assert check_parameters(entry, {"n": False})[1] == {"n": ("wrong-type", ("int",))}
    assert check_parameters(entry, {"fast": "true"})[1] == {
        "fast": ("wrong-type", ("bool",))
    }


def test_a_name_that_is_not_a_parameter_is_reported(entry) -> None:
    converted, wrong = check_parameters(entry, {"zzz": 1, "n": 2})
    assert wrong == {"zzz": ("unknown-parameter", ())}
    assert "zzz" not in converted and converted["n"] == 2


RAW = {
    "vds": [
        0.5,
        1,
        -1,
        1.0,
        1.0000001,
        True,
        None,
        [1],
        "0,5",
        " 1 ",
        "1_0",
        "1,000",
        "abc",
        "",
        "  ",
        "inf",
        "-inf",
        "nan",
        "1e400",
        "1",
        "-1",
        "-1.0000001",
        "\u0661",
        float("nan"),
        float("inf"),
        10**400,
        2**70,
    ],
    "n": [
        3,
        1,
        0,
        "3",
        " 3 ",
        "+3",
        "3.0",
        "3,0",
        3.5,
        3.0,
        True,
        None,
        "",
        "1e3",
        "x",
        "0",
        "1",
        10**30,
        float("nan"),
        float("-inf"),
        -2.0,
    ],
    "mode": ["a", "b", "c", "", 1, None, ["a"]],
    "fast": [True, False, 1, 0, "true", None],
    "label": ["", "x", "0,5", 3, None, b"x"],
}


@pytest.mark.parametrize("name", list(RAW))
def test_no_problem_exactly_when_the_sdk_accepts_what_start_is_given(
    entry, name
) -> None:
    kinds = {p["name"]: p["type"] for p in PARAMETERS}
    for raw in RAW[name]:
        converted, problems = check_parameters(entry, {name: raw})
        if problems == {}:
            assert sdk_accepts(entry, converted), (name, raw)
            assert (
                type(converted[name])
                is {"float": float, "int": int, "bool": bool, "str": str}[kinds[name]]
            ), (name, raw)
        else:
            assert list(problems) == [name]
            assert not sdk_accepts(entry, {**converted, name: raw}), (name, raw)


def test_a_form_that_passes_is_accepted_at_start_in_every_combination(entry) -> None:
    for vds in RAW["vds"]:
        for n in RAW["n"]:
            converted, problems = check_parameters(
                entry, {"vds": vds, "n": n, "mode": "b"}
            )
            if problems == {}:
                assert sdk_accepts(entry, converted), (vds, n)
            else:
                assert converted.keys() <= {"vds", "n", "mode", "fast", "label"}
