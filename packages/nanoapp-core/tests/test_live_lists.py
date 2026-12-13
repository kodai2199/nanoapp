"""List roles on the bench (M6.4 D1): add, remove and move a channel, each saved at once
in the project's bench.toml; a limit per channel; the kinds each channel plays."""

import dataclasses
import threading

import pytest
from nanoapp_core import bench
from nanoapp_core.live.channels import Channels
from nanoapp_core.live.connections import Connections
from nanoapp_core.live.views import NotSafe, RoleView
from nanoapp_sdk.problem import Problem

from core_support import live
from core_support.lend import until
from core_support.live_kept import finish, keep_third, lock_rig
from core_support.roles import LIMITS, lockin, lockin_plugins
from nanoapp_core.errors import Refused


def names(rig):
    return [r.name for r in rig.view().roles if r.role == "sources"]


def channels(rig):
    return [r.channel for r in rig.view().roles if r.role == "sources"]


def saved(rig):
    return [
        c.channel for c in bench.load_project(rig.bench_path).roles["sources"].channels
    ]


def refused_with(code, call, *args):
    with pytest.raises(Refused) as caught:
        call(*args)
    assert caught.value.problem.code == code, caught.value
    return caught.value


# add


def test_a_channel_is_added_to_the_list_and_saved(make_rig):
    rig = lock_rig(make_rig)
    rig.live.channels.add_channel("sources", "lockin1:aux4")
    assert names(rig) == ["sources[0]", "sources[1]", "sources[2]", "sources[3]"]
    assert channels(rig)[-1] == "lockin1:aux4"
    assert saved(rig) == [
        "lockin1:aux1",
        "lockin1:aux2",
        "lockin1:aux3",
        "lockin1:aux4",
    ]
    assert (
        rig.role("sources[3]").index == 3 and rig.role("sources[3]").role == "sources"
    )
    # the file is format 2 and still carries the other roles
    project = bench.load_project(rig.bench_path)
    assert project.roles["lockin"].channel == "lockin1:ref"
    assert project.roles["sources"].channels[3].limits == {}


@pytest.mark.parametrize(
    "role, channel, code",
    [
        ("sources", "lockin1:nope", "no-such-channel"),
        ("sources", "nowhere:aux4", "no-such-channel"),
        ("sources", "lockin1", "no-such-channel"),
        ("sources", None, "no-such-channel"),
        ("sources", "lockin1:in1", "not-this-kind"),  # a Voltmeter, not a DCSource
        ("sources", "lockin1:aux1", "taken"),  # a role has it already
        ("sources", "lockin1:ref", "not-this-kind"),
        ("lockin", "lockin1:aux4", "not-found"),  # not a list role
        ("sources[0]", "lockin1:aux4", "not-found"),
        ("nobody", "lockin1:aux4", "not-found"),
    ],
)
def test_adding_a_channel_that_cannot_be_added_is_refused_and_changes_nothing(
    make_rig, role, channel, code
):
    rig = lock_rig(make_rig)
    before = saved(rig)
    refused_with(code, rig.live.channels.add_channel, role, channel)
    assert saved(rig) == before and len(names(rig)) == 3


def test_a_channel_cannot_be_added_to_a_list_that_is_on_loan(make_rig):
    rig = lock_rig(make_rig)
    loan = rig.live.loans.lend(["lockin", "sources[0]"])
    refused_with("in-run", rig.live.channels.add_channel, "sources", "lockin1:aux4")
    refused_with("in-run", rig.live.channels.remove_channel, "sources", 1)
    refused_with("in-run", rig.live.channels.move_channel, "sources", 0, 1)
    finish(rig, loan, None)
    rig.live.channels.add_channel("sources", "lockin1:aux4")
    assert len(names(rig)) == 4


def test_a_channel_is_not_added_while_a_list_role_walks(make_rig, monkeypatch):
    rig = lock_rig(make_rig)
    monkeypatch.setattr(rig.live.walks, "walking", lambda role: role == "sources[1]")
    refused_with("busy", rig.live.channels.add_channel, "sources", "lockin1:aux4")
    refused_with("busy", rig.live.channels.remove_channel, "sources", 2)
    refused_with("busy", rig.live.channels.move_channel, "sources", 0, 2)
    assert len(names(rig)) == 3


def test_a_list_that_was_never_filled_takes_its_first_channel(make_rig):
    rig = lock_rig(make_rig)
    for index in (2, 1, 0):
        rig.live.channels.remove_channel("sources", index)
    assert names(rig) == ["sources"]  # the empty list is one entry, no index
    assert saved(rig) == []
    assert bench.load_project(rig.bench_path).roles["sources"].is_list
    refused_with("not-found", rig.live.channels.bind, "sources", "lockin1:aux1")
    refused_with("not-found", rig.live.channels.set_limit, "sources", "max_level", "1")
    rig.live.channels.add_channel("sources", "lockin1:aux2")
    assert names(rig) == ["sources[0]"] and channels(rig) == ["lockin1:aux2"]


# remove


def test_a_channel_is_removed_and_the_others_keep_their_limits(make_rig):
    rig = lock_rig(make_rig)
    rig.live.channels.set_limit("sources[2]", "max_level", "3.5")
    rig.live.channels.remove_channel("sources", 1)
    assert names(rig) == ["sources[0]", "sources[1]"]
    assert channels(rig) == ["lockin1:aux1", "lockin1:aux3"]
    assert saved(rig) == ["lockin1:aux1", "lockin1:aux3"]
    assert [
        x.value for x in rig.role("sources[1]").limits if x.name == "max_level"
    ] == [3.5]
    assert (
        bench.load_project(rig.bench_path)
        .roles["sources"]
        .channels[1]
        .limits["max_level"]
        == 3.5
    )
    refused_with("not-found", rig.live.channels.remove_channel, "sources", 5)
    refused_with("not-found", rig.live.channels.remove_channel, "sources", -1)
    refused_with("not-found", rig.live.channels.remove_channel, "lockin", 0)


def test_a_channel_away_from_zero_is_not_removed_and_the_others_keep_their_output(
    make_rig,
):
    rig = lock_rig(make_rig)
    rig.live.walks.set("sources[1]", "0.3")
    until(lambda: rig.role("sources[1]").output == 0.3, "the set")
    until(lambda: rig.role("sources[1]").walk is None, "the walk to end")
    error = refused_with(
        "output-not-zero", rig.live.channels.remove_channel, "sources", 1
    )
    assert error.problem.facts["role"] == "sources[1]"
    rig.live.channels.remove_channel("sources", 0)  # the output follows its channel
    assert rig.role("sources[0]").channel == "lockin1:aux2"
    assert rig.role("sources[0]").output == 0.3
    assert rig.role("sources[1]").output != 0.3
    refused_with("output-not-zero", rig.live.channels.remove_channel, "sources", 0)


def test_a_kept_channel_is_not_removed_and_its_kept_value_follows_it(make_rig):
    rig = lock_rig(make_rig)
    keep_third(rig)
    error = refused_with("kept", rig.live.channels.remove_channel, "sources", 2)
    assert error.problem.facts["role"] == "sources[2]"
    rig.live.channels.remove_channel("sources", 0)
    assert rig.role("sources[1]").kept == (0.7, "V")
    assert rig.role("sources[1]").channel == "lockin1:aux3"
    assert rig.role("sources[0]").kept is None
    (kept,) = rig.live.channels.kept()
    assert (kept.channel, kept.role) == ("aux3", "sources[1]")


# move


def test_a_channel_is_moved_and_the_order_is_saved(make_rig):
    rig = lock_rig(make_rig)
    rig.live.channels.set_limit("sources[0]", "max_level", "2.5")
    rig.live.channels.move_channel("sources", 0, 2)
    assert channels(rig) == ["lockin1:aux2", "lockin1:aux3", "lockin1:aux1"]
    assert saved(rig) == ["lockin1:aux2", "lockin1:aux3", "lockin1:aux1"]
    assert [
        x.value for x in rig.role("sources[2]").limits if x.name == "max_level"
    ] == [2.5]
    rig.live.channels.move_channel("sources", 2, 0)
    assert saved(rig) == ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
    rig.live.channels.move_channel("sources", 1, 1)  # nowhere: nothing changes
    assert saved(rig) == ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
    refused_with("not-found", rig.live.channels.move_channel, "sources", 0, 3)
    refused_with("not-found", rig.live.channels.move_channel, "sources", 3, 0)
    refused_with("not-found", rig.live.channels.move_channel, "lockin", 0, 1)


def test_a_move_carries_the_output_and_the_kept_value_with_the_channel(make_rig):
    rig = lock_rig(make_rig)
    keep_third(rig)
    rig.live.channels.move_channel("sources", 2, 0)  # a kept channel may move
    assert rig.role("sources[0]").channel == "lockin1:aux3"
    assert rig.role("sources[0]").kept == (0.7, "V")
    assert rig.role("sources[1]").kept is None and rig.role("sources[2]").kept is None
    (kept,) = rig.live.channels.kept()
    assert (kept.channel, kept.role) == ("aux3", "sources[0]")


# limits per channel


def test_a_limit_is_set_per_channel_of_a_list_and_saved(make_rig):
    rig = lock_rig(make_rig)
    rig.live.channels.set_limit("sources[1]", "max_level", "1.25")
    levels = {
        r.name: [x.value for x in r.limits if x.name == "max_level"][0]
        for r in rig.view().roles
        if r.role == "sources"
    }
    assert levels["sources[1]"] == 1.25 and levels["sources[0]"] != 1.25
    project = bench.load_project(rig.bench_path).roles["sources"]
    assert project.channels[1].limits["max_level"] == 1.25
    rig.live.channels.set_limit("sources[1]", "max_level", None)
    assert (
        "max_level"
        not in bench.load_project(rig.bench_path).roles["sources"].channels[1].limits
    )
    refused_with(
        "not-found", rig.live.channels.set_limit, "sources[7]", "max_level", "1"
    )


def test_a_failed_save_leaves_the_list_as_it_was(make_rig, monkeypatch):
    rig = lock_rig(make_rig)

    def fail(path, project):
        raise OSError("disk full")

    monkeypatch.setattr(bench, "save_project", fail)
    refused_with("not-saved", rig.live.channels.add_channel, "sources", "lockin1:aux4")
    refused_with("not-saved", rig.live.channels.remove_channel, "sources", 0)
    refused_with("not-saved", rig.live.channels.move_channel, "sources", 0, 1)
    assert channels(rig) == ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]


# what the view says about lists and channels


def test_the_view_describes_each_list_role(make_rig):
    rig = lock_rig(make_rig)
    (one,) = rig.view().lists
    assert (one.role, one.kind, one.min, one.max, one.count) == (
        "sources",
        "DCSource",
        0,
        6,
        3,
    )
    assert one.needed_by
    rig.live.channels.add_channel("sources", "lockin1:aux4")
    assert rig.view().lists[0].count == 4


def test_an_instrument_view_names_the_kinds_each_channel_plays(make_rig):
    rig = lock_rig(make_rig)
    kinds = dict(rig.instrument_view("lockin1").channel_kinds)
    assert kinds["ref"] == ("LockIn", "FrequencySource")
    assert kinds["aux3"] == ("DCSource",) and kinds["in4"] == ("Voltmeter",)
    assert list(kinds) == list(rig.instrument_view("lockin1").channels)


def test_kinds_carry_the_labels_their_driver_declares(make_rig):
    rig = lock_rig(make_rig)
    dc = {"en": "DC source", "it": "Sorgente DC"}
    assert rig.view().lists[0].kind_label == dc
    assert rig.role("sources[1]").kind_label == dc
    labels = dict(rig.instrument_view("lockin1").kind_labels)
    assert labels["DCSource"] == dc and labels["Voltmeter"]["en"] == "Voltmeter"


# review fixes (step 6, batch B)


def single_channel_rig(make_rig):
    """A bench.toml where `sources` is one channel with limits; the experiment asks for a list."""
    roles = bench.ProjectBench(
        {
            "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 1000.0}),
            "sources": bench.ProjectRole("lockin1:aux1", dict(LIMITS)),
        }
    )
    rig = make_rig(
        instruments=[lockin()],
        roles=roles,
        simulated=True,
        plugins_=lockin_plugins(),
    ).open()
    rig.connected("lockin1")
    return rig


def test_b1_a_single_channel_role_that_experiments_ask_as_a_list_is_a_list(make_rig):
    rig = single_channel_rig(make_rig)
    assert names(rig) == ["sources[0]"] and channels(rig) == ["lockin1:aux1"]
    (one,) = rig.view().lists
    assert (one.role, one.count) == ("sources", 1)
    assert [x.value for x in rig.role("sources[0]").limits][:1] == [5.0]
    rig.live.channels.add_channel("sources", "lockin1:aux2")
    assert names(rig) == ["sources[0]", "sources[1]"]
    kept = bench.load_project(rig.bench_path).roles["sources"]
    assert kept.is_list and kept.channel is None and not kept.limits
    assert [c.channel for c in kept.channels] == ["lockin1:aux1", "lockin1:aux2"]
    assert dict(kept.channels[0].limits) == LIMITS
    assert kept.channels[1].limits == {}


def test_b1_a_single_channel_role_that_loses_its_channel_is_saved_as_an_empty_list(
    make_rig,
):
    rig = single_channel_rig(make_rig)
    rig.live.channels.remove_channel("sources", 0)
    assert (
        saved(rig) == [] and bench.load_project(rig.bench_path).roles["sources"].is_list
    )


def test_b1_a_move_after_the_first_add_keeps_the_first_channels_limits(make_rig):
    rig = single_channel_rig(make_rig)
    rig.live.channels.add_channel("sources", "lockin1:aux2")
    rig.live.channels.move_channel("sources", 0, 1)
    kept = bench.load_project(rig.bench_path).roles["sources"]
    assert [c.channel for c in kept.channels] == ["lockin1:aux2", "lockin1:aux1"]
    assert dict(kept.channels[1].limits) == LIMITS


def test_b1_removing_the_single_channel_is_checked_like_any_list_removal(make_rig):
    rig = single_channel_rig(make_rig)
    rig.live.walks.set("sources[0]", "0.3")
    until(lambda: rig.role("sources[0]").output == 0.3, "the set")
    until(lambda: rig.role("sources[0]").walk is None, "the walk to end")
    error = refused_with(
        "output-not-zero", rig.live.channels.remove_channel, "sources", 0
    )
    assert error.problem.facts["role"] == "sources[0]"
    # still the file as it was: nothing was saved
    assert bench.load_project(rig.bench_path).roles["sources"].channel == "lockin1:aux1"


def variant(**changes):
    """The sweep plugin plus one more experiment that asks `sources` differently."""
    base, *rest = lockin_plugins()
    entry = base.entries[0]
    roles = tuple(
        dataclasses.replace(role, **changes) if role.name == "sources" else role
        for role in entry.spec.roles
    )
    other = dataclasses.replace(
        entry,
        ref="odd",
        spec=dataclasses.replace(entry.spec, entry="odd", name="Odd", roles=roles),
    )
    return [base, dataclasses.replace(base, name="zzz", entries=(other,)), *rest]


def problems(rig, code):
    return [p for p in rig.view().problems if p.code == code]


def test_b3_a_minimum_above_another_experiments_maximum_is_a_problem(make_rig):
    rig = make_rig(
        instruments=[lockin()],
        roles=None,
        simulated=True,
        plugins_=variant(min=8, max=None),
    ).open()
    (found,) = problems(rig, "list-shape-conflict")
    assert found.facts == {"role": "sources", "low": 8, "high": 6}


def test_b3_shapes_that_agree_are_no_problem(make_rig):
    rig = make_rig(
        instruments=[lockin()],
        roles=None,
        simulated=True,
        plugins_=variant(min=2),
    ).open()
    assert problems(rig, "list-shape-conflict") == []
    assert (rig.view().lists[0].min, rig.view().lists[0].max) == (2, 6)


def test_b3_a_role_asked_as_one_channel_and_as_a_list_is_a_problem(make_rig):
    changes = {"shape": "one"}
    rig = make_rig(
        instruments=[lockin()],
        roles=None,
        simulated=True,
        plugins_=variant(**changes),
    ).open()
    (found,) = problems(rig, "role-shape-conflict")
    assert found.facts == {"role": "sources"}


def test_b1_a_single_channel_stays_single_while_an_experiment_asks_it_so(make_rig):
    roles = bench.ProjectBench(
        {
            "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 1000.0}),
            "sources": bench.ProjectRole("lockin1:aux1", dict(LIMITS)),
        }
    )
    rig = make_rig(
        instruments=[lockin()],
        roles=roles,
        simulated=True,
        plugins_=variant(shape="one"),
    ).open()
    (found,) = problems(rig, "role-shape-conflict")
    assert found.facts == {"role": "sources"}
    kept = rig.live.channels.project["sources"]
    assert kept.channel == "lockin1:aux1" and not kept.is_list


class Counting:
    """Counts how often an agent's own wake event is set (the agent may already wait on it,
    so the event itself must stay the same object)."""

    def __init__(self, event: threading.Event) -> None:
        self.sets = 0
        self._set = event.set
        event.set = self.set

    def set(self) -> None:
        self.sets += 1
        self._set()


def test_b4_every_instrument_on_a_list_is_woken_after_an_edit(make_rig):
    rig = lock_rig(make_rig)
    live = rig.live
    agent = live.walks.agents["lockin1"]
    rig.waits.wait_for_rounds(1)  # the agent idles in its reading pause
    woke = Counting(agent.wake)
    for edit in (
        lambda: live.channels.move_channel("sources", 0, 2),
        lambda: live.channels.remove_channel("sources", 0),
        lambda: live.channels.add_channel("sources", "lockin1:aux4"),
    ):
        before = woke.sets
        edit()
        assert woke.sets > before
        want = {
            r.name: r.channel.partition(":")[2]
            for r in rig.view().roles
            if r.role == "sources"
        }
        # no tick is given: a woken agent rebinds, one left to its pause would not
        until(
            lambda: (
                {k: v["channel"] for k, v in agent.bindings.items() if "[" in k} == want
            ),
            "the agent to rebind",
            5.0,
        )


def raw_list_rig(make_rig, tmp_path):
    """Two file meters and the `scenarios` experiment that takes a whole instrument,
    asking it as a list."""
    plugins = live.all_plugins()
    (scenarios,) = [p for p in plugins if p.name == "scenarios"]
    (entry,) = [
        e
        for e in scenarios.entries
        if e.kind == "experiment" and any(r.name == "inst" for r in e.spec.roles)
    ]
    roles = tuple(
        dataclasses.replace(r, shape="list") if r.name == "inst" else r
        for r in entry.spec.roles
    )
    changed = dataclasses.replace(
        entry, spec=dataclasses.replace(entry.spec, roles=roles)
    )
    scenarios = dataclasses.replace(
        scenarios,
        entries=tuple(changed if e is entry else e for e in scenarios.entries),
    )
    return make_rig(
        instruments=[live.instrument(tmp_path, n) for n in ("m1", "m2")],
        roles=live.project(),
        plugins_=[scenarios, *[p for p in plugins if p.name != "scenarios"]],
    ).open()


def test_b2_a_list_of_a_whole_instrument_kind_names_the_instruments_that_play_it(
    make_rig, tmp_path
):
    rig = raw_list_rig(make_rig, tmp_path)
    (one,) = [x for x in rig.view().lists if x.role == "inst"]
    assert one.kind == "Raw" and one.whole == ("m1", "m2")
    rig.live.channels.add_channel("inst", "m2")
    (one,) = [x for x in rig.view().lists if x.role == "inst"]
    assert one.count == 1


def test_b2_a_list_of_channels_has_no_whole_instruments(make_rig):
    rig = lock_rig(make_rig)
    assert rig.view().lists[0].whole == ()


def test_b5_a_not_safe_channel_carries_the_unit_of_its_kind(make_rig):
    rig = lock_rig(make_rig)
    rig.live.walks.set("sources[1]", "0.3")
    until(lambda: rig.role("sources[1]").output == 0.3, "the set")
    until(lambda: rig.role("sources[1]").walk is None, "the walk to end")
    with rig.live._lock:
        rig.live.channels.lose("sources[1]")  # its value 0.3 stands
        shown = rig.live.zeroing.not_safe()
    (one,) = shown
    assert (one.role, one.value, one.unit) == ("sources[1]", 0.3, "V")
    assert one == NotSafe(
        "sources[1]", one.channel, Problem("lost"), 0.3
    )  # the unit is no key
    assert NotSafe("a", "b", Problem("lost")).unit == ""


def test_a_role_view_carries_the_at_ends_its_kind_declares(make_rig):
    rig = lock_rig(make_rig)
    assert rig.role("sources[1]").at_ends == ("zero", "keep")
    assert rig.role("lockin").at_ends == ("keep",)
    assert rig.role("meter").at_ends == ("keep",)


def test_c8_a_list_below_its_minimum_is_a_reason_the_bench_is_not_ready(
    make_rig, monkeypatch
):
    rig = lock_rig(make_rig)
    monkeypatch.setitem(rig.live.channels.shapes, "sources", (2, 6))
    assert rig.view().ready and not [w for w in rig.view().waiting if w.code == "short"]
    rig.live.channels.remove_channel("sources", 2)
    rig.live.channels.remove_channel("sources", 1)
    view = rig.view()
    assert not view.ready
    assert Problem("short", {"role": "sources"}) in view.waiting
    rig.live.channels.remove_channel("sources", 0)  # none at all is below it too
    assert Problem("short", {"role": "sources"}) in rig.view().waiting


def test_c8_a_list_at_its_minimum_is_no_reason(make_rig, monkeypatch):
    rig = lock_rig(make_rig)
    monkeypatch.setitem(rig.live.channels.shapes, "sources", (2, 6))
    rig.live.channels.remove_channel("sources", 2)
    assert rig.view().ready


def test_a_role_view_carries_the_field_labels_its_kind_declares(make_rig, monkeypatch):
    labels = {"x": {"en": "In phase"}}
    real_declares = Connections.declares
    real_kind = Channels._kind_declared

    def labelled(spec):
        kinds = tuple(dataclasses.replace(k, field_labels=labels) for k in spec.kinds)
        return dataclasses.replace(spec, kinds=kinds)

    # only the bench's reading changes: the worker still hello's the real spec
    def declares(self, entry):
        found = real_declares(self, entry)
        return None if found is None else labelled(found)

    def kind_declared(self, name):
        return dataclasses.replace(real_kind(self, name), field_labels=labels)

    monkeypatch.setattr(Connections, "declares", declares)
    monkeypatch.setattr(Channels, "_kind_declared", kind_declared)
    rig = lock_rig(make_rig)
    assert rig.role("lockin").field_labels == {"x": {"en": "In phase"}}
    assert RoleView.__dataclass_fields__["field_labels"].default_factory is dict
