"""The bench bridge for M6.4: kinds from declarations, channels with their kinds, list roles,
kept channels and the Zero a kept channel still allows."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import (
    KeptChannel,
    ListView,
    NotSafe,
    ReadingView,
    SearchView,
    SettingView,
    ZeroView,
)

from tools.fakes import bench as fake
from nanoapp.bridges.bench.convert import convert
from nanoapp_core.numbers import DASH
from tests.bridges.test_bridges_bench_actions import seen_problems
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.bench import FakeLive, blank_view
from tests.bridges.test_bridges_bench_view import instrument, role
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)

DC = {"en": "DC source", "it": "Sorgente DC"}


def shown_roles(view: Any, language: str = "en") -> dict[str, dict[str, Any]]:
    return {r["name"]: r for r in convert(view, {}, {}, language)["roles"]}


def live_with(bench_set: Set, fake_live: FakeFactory, view: Any = None) -> FakeLive:
    fake_live.setup = lambda live: setattr(live, "current", view or fake.lists_view())
    enter_project(bench_set)
    until(lambda: bench_set.bench.roles, what="the view")
    return fake_live.live


def seen(signal: Any) -> list[tuple[Any, ...]]:
    found: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: found.append(args))
    return found


# the role dict


def test_a_role_says_its_name_its_place_and_its_kind_label() -> None:
    (single,) = convert(blank_view(roles=(role(),)), {}, {})["roles"]
    assert single["role"] == "gate" and single["index"] == -1
    assert single["kindLabel"] == "SourceMeter"  # no label declared: the name
    assert single["kept"] is None and single["keepOnly"] is False
    assert single["zero"] == 0.0
    shown = shown_roles(fake.lists_view())
    assert (shown["sources[1]"]["role"], shown["sources[1]"]["index"]) == ("sources", 1)
    assert (shown["lockin"]["role"], shown["lockin"]["index"]) == ("lockin", -1)


def test_a_role_and_a_list_carry_the_experiments_label_in_the_apps_language() -> None:
    shown = shown_roles(fake.lists_view())
    assert (
        shown["sources[1]"]["label"] == "Sources"
        and shown["lockin"]["label"] == "Lock-in"
    )
    assert convert(fake.lists_view(), {}, {})["lists"]["sources"]["label"] == "Sources"
    view = blank_view(roles=(role(label={"en": "Gate", "it": "Porta"}),))
    assert convert(view, {}, {}, "it")["roles"][0]["label"] == "Porta"
    assert convert(view, {}, {}, "en")["roles"][0]["label"] == "Gate"
    # no label declared: the role's own name, as before
    assert convert(blank_view(roles=(role(),)), {}, {})["roles"][0]["label"] == "gate"


def test_the_kind_label_is_in_the_apps_language_else_the_kinds_name() -> None:
    view = blank_view(roles=(role(kind="DCSource", kind_label=DC),))
    assert convert(view, {}, {}, "en")["roles"][0]["kindLabel"] == "DC source"
    assert convert(view, {}, {}, "it")["roles"][0]["kindLabel"] == "Sorgente DC"
    plain = blank_view(roles=(role(kind="DCSource", kind_label="Plain"),))
    assert convert(plain, {}, {}, "it")["roles"][0]["kindLabel"] == "Plain"
    odd = blank_view(roles=(role(kind="DCSource", kind_label={"de": "Quelle"}),))
    assert convert(odd, {}, {}, "it")["roles"][0]["kindLabel"] in ("Quelle", "DCSource")


def test_a_kept_channel_says_what_it_was_left_at() -> None:
    shown = shown_roles(fake.lists_view())
    assert shown["sources[0]"]["kept"] == {"value": "0.500", "unit": "V"}
    assert shown["sources[1]"]["kept"] is None
    assert shown["lockin"]["keepOnly"] is True
    assert shown["sources[0]"]["keepOnly"] is False
    unknown = blank_view(roles=(role(kept=(None, "V")),))
    assert convert(unknown, {}, {})["roles"][0]["kept"] == {"value": DASH, "unit": "V"}
    hertz = blank_view(roles=(role(kept=(1500.0, "Hz")),))
    assert convert(hertz, {}, {})["roles"][0]["kept"] == {
        "value": "1.50",
        "unit": "kHz",
    }


def test_away_is_judged_against_the_zero_the_kind_declares() -> None:
    def away(**changes: Any) -> bool:
        return convert(blank_view(roles=(role(**changes),)), {}, {})["roles"][0]["away"]

    assert away(output=1.0) is True and away(output=0.0) is False
    assert away(output=None) is False
    assert away(output=-1.0, zero=-1.0) is False  # at its own zero
    assert away(output=0.0, zero=-1.0) is True
    assert (
        convert(blank_view(roles=(role(zero=-1.0),)), {}, {})["roles"][0]["zero"]
        == -1.0
    )
    picture = shown_roles(fake.zero_kind_view())["gate"]
    assert (picture["away"], picture["zero"]) == (False, -1.0)


def test_a_keep_only_channel_is_never_away_from_zero() -> None:
    shown = convert(
        blank_view(roles=(role(keep_only=True, output=500.0, zero=0.0),)), {}, {}
    )["roles"][0]
    assert shown["keepOnly"] is True and shown["away"] is False


def test_units_come_from_the_declaration_not_from_volts() -> None:
    hertz = role(
        setting=SettingView("frequency", "Hz"),
        output=1500.0,
        readings=(ReadingView("frequency", "Hz", 1500.0, None),),
    )
    (shown,) = convert(blank_view(roles=(hertz,)), {}, {})["roles"]
    assert shown["output"] == {"value": "1.50", "unit": "kHz"}
    assert shown["readings"][0]["unit"] == "kHz"
    volts = role(output=0.5)
    assert convert(blank_view(roles=(volts,)), {}, {})["roles"][0]["output"] == {
        "value": "0.500",
        "unit": "V",
    }
    none = role(setting=None, output=2.0)  # a kind that declares no unit: none shown
    (bare,) = convert(blank_view(roles=(none,)), {}, {})["roles"]
    assert bare["output"]["unit"] == ""


def test_what_could_not_be_made_safe_is_shown_in_the_unit_core_names() -> None:
    hertz = role(setting=SettingView("frequency", "Hz"))
    view = blank_view(
        roles=(hertz,),
        zero=ZeroView(
            "failed", (NotSafe("gate", "smu1:a", Problem("lost"), 1500.0, "Hz"),)
        ),
    )
    (entry,) = convert(view, {}, {})["notSafe"]
    assert (entry["value"], entry["unit"]) == ("1.50", "kHz")
    gone = NotSafe(
        "gone", "x:a", Problem("lost"), 0.5, "V"
    )  # a role the view no longer has
    view = blank_view(zero=ZeroView("failed", (gone,)))
    (entry,) = convert(view, {}, {})["notSafe"]
    assert (entry["value"], entry["unit"]) == ("0.500", "V")
    bare = blank_view(
        roles=(role(setting=None),),
        zero=ZeroView("failed", (NotSafe("gate", "smu1:a", Problem("lost"), 2.0),)),
    )
    (entry,) = convert(bare, {}, {})["notSafe"]
    assert entry["unit"] == ""  # a kind that declares no unit: none


# list roles and instruments


def test_each_list_role_is_one_block_with_its_facts() -> None:
    lists = convert(fake.lists_view(), {}, {}, "it")["lists"]
    assert set(lists) == {"sources"}
    one = lists["sources"]
    assert (one["kind"], one["kindLabel"]) == ("DCSource", "Sorgente DC")
    assert (one["min"], one["max"], one["count"]) == (1, 6, 2)
    assert one["neededBy"] == ["Lock-in sweep"]
    open_ended = replace(
        fake.lists_view(), lists=(ListView("s", "DCSource", 0, None, (), 0, None),)
    )
    block = convert(open_ended, {}, {})["lists"]["s"]
    assert (block["max"], block["kindLabel"]) == (-1, "DCSource")  # no maximum: -1
    assert convert(fake.view(), {}, {})["lists"] == {}


def test_the_channels_a_list_offers_are_those_of_its_kind_that_no_role_uses() -> None:
    one = convert(fake.lists_view(), {}, {})["lists"]["sources"]
    assert [c["value"] for c in one["choices"]] == ["lockin1:aux3", "lockin1:aux4"]
    assert all(c["instrument"] == "lockin1" and c["simulated"] for c in one["choices"])
    assert [c["channel"] for c in one["choices"]] == ["aux3", "aux4"]
    # a Voltmeter list takes the inputs, not the aux outputs
    meters = replace(
        fake.lists_view(), lists=(ListView("m", "Voltmeter", 0, None, (), 0, None),)
    )
    block = convert(meters, {}, {})["lists"]["m"]
    assert [c["value"] for c in block["choices"]] == [
        f"lockin1:in{n}" for n in range(1, 5)
    ]
    empty = convert(fake.lists_empty_view(), {}, {})["lists"]["sources"]
    assert [c["channel"] for c in empty["choices"]] == ["aux1", "aux2", "aux3", "aux4"]
    assert empty["count"] == 0


def test_an_instrument_lists_its_channels_with_their_kinds() -> None:
    (shown,) = convert(fake.lists_view(), {}, {}, "it")["instruments"]
    assert shown["channels"][0] == "ref"  # the names stay as they were
    kinds = {c["name"]: c["kinds"] for c in shown["channelKinds"]}
    assert [c["name"] for c in shown["channelKinds"]] == shown["channels"]
    assert kinds["ref"] == [
        {"name": "LockIn", "label": "Lock-in"},
        {"name": "FrequencySource", "label": "Sorgente di frequenza"},
    ]
    assert kinds["aux2"] == [{"name": "DCSource", "label": "Sorgente DC"}]
    assert kinds["in4"] == [{"name": "Voltmeter", "label": "Voltmetro"}]
    plain = instrument(channels=("a",), channel_kinds=(("a", ("SourceMeter",)),))
    (shown,) = convert(blank_view(instruments=(plain,)), {}, {})["instruments"]
    assert shown["channelKinds"] == [  # no label given: the kind's name
        {"name": "a", "kinds": [{"name": "SourceMeter", "label": "SourceMeter"}]}
    ]
    (none,) = convert(blank_view(instruments=(instrument(channels=("a",)),)), {}, {})[
        "instruments"
    ]
    assert none["channelKinds"] == []


def test_an_empty_list_does_not_hold_the_set_up_back() -> None:
    from nanoapp.bridges.bench import readiness as bench_module

    wants = fake.lists_empty_view()  # the picture's list asks for one channel at least
    assert "sources" in [r.name for r in bench_module._needed(wants)]
    free = replace(
        wants, lists=(ListView("sources", "DCSource", 0, 6, ("Lock-in sweep",), 0, DC),)
    )
    assert [r.name for r in bench_module._needed(free)] == ["lockin"]


def test_the_new_pictures_build_and_convert() -> None:
    for name in ("lists", "lists-empty", "zero-kind"):
        data = convert(fake.STATES[name](), {}, {})
        assert data["roles"], name
    lists = fake.lists_view()
    assert [r.name for r in lists.roles] == ["lockin", "sources[0]", "sources[1]"]
    assert [r.keep_only for r in lists.roles] == [True, False, False]
    assert lists.roles[1].kept == (0.5, "V")
    assert fake.zero_kind_view().roles[0].zero == -1.0
    (box,) = lists.instruments
    assert [name for name, _ in box.channel_kinds] == list(box.channels)
    assert len(box.channels) == 9


# slots


@pytest.mark.parametrize(
    ("slot", "args", "method", "expected"),
    [
        (
            "addChannel",
            ("sources", "lockin1:aux3"),
            "add_channel",
            ("sources", "lockin1:aux3"),
        ),
        ("removeChannel", ("sources", 1), "remove_channel", ("sources", 1)),
        ("moveChannel", ("sources", 0, 1), "move_channel", ("sources", 0, 1)),
    ],
)
def test_the_list_slots_call_the_core(
    bench_set: Set,
    fake_live: FakeFactory,
    slot: str,
    args: tuple,
    method: str,
    expected: tuple,
) -> None:
    live = live_with(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    done = seen(bench_set.bench.done)
    getattr(bench_set.bench, slot)(*args)
    assert live.called(method) == [expected]
    assert refused == [] and done == [(slot,)]


@pytest.mark.parametrize(
    ("slot", "args", "method"),
    [
        ("addChannel", ("sources", "lockin1:aux3"), "add_channel"),
        ("removeChannel", ("sources", 1), "remove_channel"),
        ("moveChannel", ("sources", 0, 1), "move_channel"),
    ],
)
@pytest.mark.parametrize(
    "problem",
    [
        Problem("not-found", {"name": "sources[7]"}),
        Problem("no-such-channel", {"channel": "lockin1:zz"}),
        Problem("not-this-kind", {"instrument": "lockin1"}),
        Problem("taken", {"role": "sources[0]"}),
        Problem("in-run", {"name": "sources"}),
        Problem("busy", {"name": "zeroing"}),
        Problem("kept", {"role": "sources[0]", "value": 0.5, "unit": "V"}),
        Problem("output-not-zero", {"role": "sources[0]", "value": 0.5}),
        Problem("not-saved", {"detail": "disk full"}),
    ],
)
def test_a_refused_list_change_reaches_refused_with_its_action(
    bench_set: Set,
    fake_live: FakeFactory,
    slot: str,
    args: tuple,
    method: str,
    problem: Problem,
) -> None:
    live = live_with(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    live.refuse[method] = Refused(problem)
    getattr(bench_set.bench, slot)(*args)
    assert refused == [(slot, problem.code, dict(problem.facts))]


def test_a_changed_list_forgets_the_text_typed_in_its_fields(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    """The places move when a channel is added, removed or moved: what a refused field
    still shows would then sit under another channel."""
    live = live_with(bench_set, fake_live)
    bench = bench_set.bench
    live.refuse["set_limit"] = Refused(Problem("invalid", {"detail": "not-a-number"}))
    bench.setLimit("sources[1]", "max_step", "abc")
    bench.setLimit("lockin", "max_frequency", "abc")
    assert bench.roles[2]["limits"][1]["text"] == "abc"
    del live.refuse["set_limit"]
    bench.removeChannel("sources", 0)
    assert bench.roles[2]["limits"][1]["text"] != "abc"
    assert bench.roles[0]["limits"][0]["text"] == "abc"  # another role: kept


def test_the_list_slots_say_closed_when_there_is_no_bench(bench_set: Set) -> None:
    refused = seen_problems(bench_set.bench.refusedProblem)
    bench_set.bench.addChannel("sources", "lockin1:aux3")
    bench_set.bench.removeChannel("sources", 0)
    bench_set.bench.moveChannel("sources", 0, 1)
    assert [r[:2] for r in refused] == [
        ("addChannel", "closed"),
        ("removeChannel", "closed"),
        ("moveChannel", "closed"),
    ]


# kept channels and leaving


def kept(**changes: Any) -> KeptChannel:
    base = KeptChannel("lockin1", "aux1", 0.5, "V", "r1", "sources[0]")
    return replace(base, **changes)


def test_the_kept_channels_are_a_property_read_from_the_core(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = live_with(bench_set, fake_live)
    bench = bench_set.bench
    assert bench.kept == []
    changes = seen(bench.keptChanged)
    live.kept_channels = [
        kept(),
        kept(channel=None, value=None, unit="Hz", run="r2", role="x"),
    ]
    live.fire("roles")
    until(lambda: bench.kept, what="the kept list")
    assert bench.kept == [
        {
            "instrument": "lockin1",
            "channel": "aux1",
            "role": "sources[0]",
            "value": "0.500",
            "unit": "V",
            "run": "r1",
        },
        {
            "instrument": "lockin1",
            "channel": "",
            "role": "x",
            "value": DASH,
            "unit": "Hz",
            "run": "r2",
        },
    ]
    assert changes
    live.kept_channels = []  # taken back (a Zero, or a hand set)
    live.fire("roles")
    until(lambda: bench.kept == [], what="the list to empty")


def test_a_zero_still_works_on_a_kept_role(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = live_with(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    bench_set.bench.zero()
    assert live.called("zero") == [()] and refused == []
    assert convert(fake.lists_view(), {}, {})["canZero"] is True


def test_leaving_asks_while_a_channel_is_kept(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = live_with(bench_set, fake_live)
    bench = bench_set.bench
    assert bench.kept_now() == []
    live.kept_channels = [kept()]
    live.fire("roles")
    until(lambda: bench.kept, what="the kept list")
    (entry,) = bench.kept_now()
    assert (entry["role"], entry["value"], entry["unit"]) == (
        "sources[0]",
        "0.500",
        "V",
    )
    live.kept_channels = []
    live.fire("roles")
    until(lambda: not bench.kept, what="the kept list to empty")
    assert bench.kept_now() == []


def test_nothing_is_kept_where_there_is_no_bench(bench_set: Set) -> None:
    assert bench_set.bench.kept == []
    assert bench_set.bench.kept_now() == []


# review fixes (step 6, batch B)


def test_a_list_of_a_whole_instrument_kind_offers_the_instruments_themselves() -> None:
    whole = replace(
        fake.lists_view(),
        lists=(ListView("raw", "Raw", 0, None, (), 0, None, ("lockin1",)),),
    )
    block = convert(whole, {}, {})["lists"]["raw"]
    assert block["choices"] == [
        {"value": "lockin1", "instrument": "lockin1", "channel": "", "simulated": True}
    ]
    taken = replace(whole, roles=(role(channel="lockin1"),))
    assert (
        convert(taken, {}, {})["lists"]["raw"]["choices"] == []
    )  # one already holds it


def test_a_not_safe_value_uses_the_unit_core_gives_it() -> None:
    gone = (NotSafe("freq", "smu1:a", Problem("lost"), 1000.0, "Hz"),)
    (one,) = convert(blank_view(zero=ZeroView("failed", gone)), {}, {})["notSafe"]
    assert one["unit"].endswith("Hz") and "V" not in one["unit"]
    unknown = (NotSafe("freq", "smu1:a", Problem("lost"), 3.0),)
    (blank,) = convert(blank_view(zero=ZeroView("failed", unknown)), {}, {})["notSafe"]
    assert blank["unit"] == ""


def test_the_found_instruments_and_the_searches_are_sorted_for_the_sheet() -> None:
    from nanoapp_core.search import Found, Searched

    view = blank_view(
        search=SearchView(
            True,
            (
                Found("b", "b", "beta", "ADDR::2", None, False),
                Found("a", "a", "Alpha", "ADDR::9", None, False),
                Found("a", "a", "Alpha", "ADDR::1", None, False),
            ),
            (
                Searched("b", "beta", "found", None),
                Searched("a", "Alpha", "found", None),
            ),
        )
    )
    data = convert(view, {}, {})
    assert [(f["driverName"], f["address"]) for f in data["found"]] == [
        ("Alpha", "ADDR::1"),
        ("Alpha", "ADDR::9"),
        ("beta", "ADDR::2"),
    ]
    assert [s["driverName"] for s in data["searched"]] == ["Alpha", "beta"]


def test_the_shape_conflicts_pass_as_problems_with_their_details() -> None:
    view = blank_view(
        problems=(
            Problem("list-shape-conflict", {"role": "sources", "low": 8, "high": 6}),
            Problem("role-shape-conflict", {"role": "sources"}),
        )
    )
    shown = convert(view, {}, {})["problems"]
    assert [(p["code"], p["facts"]) for p in shown] == [
        ("list-shape-conflict", {"role": "sources", "low": 8, "high": 6}),
        ("role-shape-conflict", {"role": "sources"}),
    ]


def test_c9_the_lists_carry_their_place_in_declaration_order() -> None:
    base = fake.lists_view()
    one = base.lists[0]
    two = (
        replace(one, role="zeta", label="Zeta"),
        replace(one, role="alpha", label="Alpha"),
    )
    lists = convert(replace(base, lists=two), {}, {})["lists"]
    assert (lists["zeta"]["order"], lists["alpha"]["order"]) == (0, 1)
    assert sorted(lists, key=lambda name: lists[name]["order"]) == ["zeta", "alpha"]


def test_c8_a_short_list_waits_with_its_role_name() -> None:
    view = fake.lists_empty_view()
    (waiting,) = convert(view, {}, {})["waiting"]
    assert (waiting["code"], waiting["facts"]) == ("short", {"role": "sources"})
    assert waiting["words"]["en"] == "Sources needs at least 1"


def test_readings_and_limits_carry_the_kinds_field_label_in_the_apps_language() -> None:
    labels = {
        "voltage": {"en": "Gate level", "it": "Livello gate"},
        "max_voltage": "Top",
    }
    view = blank_view(roles=(replace(role(), field_labels=labels),))
    (english,) = convert(view, {}, {}, "en")["roles"]
    (italian,) = convert(view, {}, {}, "it")["roles"]
    assert [i["label"] for i in english["readingsSi"]] == ["Gate level", ""]
    assert [i["label"] for i in italian["readingsSi"]] == ["Livello gate", ""]
    assert [i["label"] for i in english["limits"]] == ["Top", ""]
    assert [i["label"] for i in italian["limits"]] == ["Top", ""]


def test_a_kind_without_field_labels_gives_blank_labels() -> None:
    (shown,) = convert(blank_view(roles=(role(),)), {}, {})["roles"]
    assert {i["label"] for i in shown["readingsSi"] + shown["limits"]} == {""}
