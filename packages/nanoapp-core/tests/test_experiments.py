"""What can run on a bench: offers, the first thing in the way, and the form's values."""

from __future__ import annotations

from pathlib import Path

import pytest
from nanoapp_core import plugins
from nanoapp_core.experiments import Blocker, blockers, check_parameters, offers
from nanoapp_core.live import (
    BenchView,
    Choice,
    InstrumentView,
    NotSafe,
    RoleView,
    SearchView,
    WalkView,
    ZeroView,
)
from nanoapp_sdk import manifest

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
        "entry": ref,
        "kind": "experiment",
        "name": name,
        "roles": [{"name": n, "role": k} for n, k in roles],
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
    (path / "pyproject.toml").write_text(text)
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


def view(roles=None, instruments=None, zero=None, paused=False) -> BenchView:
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
    )


@pytest.fixture
def entry(tmp_path) -> plugins.Entry:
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
    (bad / "pyproject.toml").write_text("[tool.nanoapp\nentries = nope\n")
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
    block = {"entry": "m:d", "kind": "driver", "name": "D", "roles": [], "channels": []}
    make(tmp_path, "drv", [block])
    assert offers([tmp_path], None, prepared=lambda _: True) == []


# the form's values


def test_good_values_and_no_values_are_fine(entry) -> None:
    assert check_parameters(entry, {}) == {}
    good = {"vds": 0.5, "n": 2, "mode": "b", "fast": True, "label": "x"}
    assert check_parameters(entry, good) == {}
    assert check_parameters(entry, {"vds": 1}) == {}  # a whole number is a number
    assert check_parameters(entry, {"vds": "0,5"}) == {}  # typed text, read as a number


def test_every_wrong_value_has_a_code_and_a_detail(entry) -> None:
    wrong = check_parameters(
        entry,
        {
            "vds": 5.0,
            "n": 0,
            "mode": "c",
            "fast": 1,
            "label": 3,
        },
    )
    assert wrong == {
        "vds": ("above-max", (1.0, "V")),
        "n": ("below-min", (1, "")),
        "mode": ("not-a-choice", (("a", "b"),)),
        "fast": ("wrong-type", ("bool",)),
        "label": ("wrong-type", ("str",)),
    }


def test_below_min_and_text_that_is_not_a_number(entry) -> None:
    assert check_parameters(entry, {"vds": -2.0}) == {"vds": ("below-min", (-1.0, "V"))}
    assert check_parameters(entry, {"vds": "abc"}) == {"vds": ("not-a-number", ())}
    assert check_parameters(entry, {"vds": ""}) == {"vds": ("not-a-number", ())}
    assert check_parameters(entry, {"vds": float("nan")}) == {
        "vds": ("not-a-number", ())
    }
    assert check_parameters(entry, {"vds": float("inf")}) == {
        "vds": ("not-a-number", ())
    }
    assert check_parameters(entry, {"vds": "inf"}) == {"vds": ("not-a-number", ())}


def test_a_boolean_is_not_a_number_and_a_fraction_is_not_an_int(entry) -> None:
    assert check_parameters(entry, {"vds": True}) == {"vds": ("wrong-type", ("float",))}
    assert check_parameters(entry, {"n": 1.5}) == {"n": ("wrong-type", ("int",))}
    assert check_parameters(entry, {"n": 2.0}) == {}


def test_a_name_that_is_not_a_parameter_is_reported(entry) -> None:
    assert check_parameters(entry, {"zzz": 1}) == {"zzz": ("unknown-parameter", ())}
