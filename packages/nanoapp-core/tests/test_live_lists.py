"""List roles on the bench (M6.4 D1): add, remove and move a channel, each saved at once
in the project's bench.toml; a limit per channel; the kinds each channel plays."""

import importlib.util
from pathlib import Path

import pytest
from nanoapp_core import bench
from nanoapp_core.live import BenchRefused

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fix3 = _load("lists_fix3_live", HERE / "test_fix3_live.py")
fix4 = _load("lists_fix4_live", HERE / "test_fix4_live.py")
make_rig, token, until = fix3.make_rig, fix3.token, fix3.until


def names(rig):
    return [r.name for r in rig.view().roles if r.role == "sources"]


def channels(rig):
    return [r.channel for r in rig.view().roles if r.role == "sources"]


def saved(rig):
    return [
        c.channel for c in bench.load_project(rig.bench_path).roles["sources"].channels
    ]


def refused(code, call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    assert caught.value.code == code, caught.value
    return caught.value


# add


def test_a_channel_is_added_to_the_list_and_saved(make_rig):
    rig = fix3.lock_rig(make_rig)
    rig.live.add_channel("sources", "lockin1:aux4")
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
        ("sources", "lockin1:nope", "unknown-channel"),
        ("sources", "nowhere:aux4", "unknown-channel"),
        ("sources", "lockin1", "unknown-channel"),
        ("sources", None, "unknown-channel"),
        ("sources", "lockin1:in1", "wrong-kind"),  # a Voltmeter, not a DCSource
        ("sources", "lockin1:aux1", "taken"),  # a role has it already
        ("sources", "lockin1:ref", "wrong-kind"),
        ("lockin", "lockin1:aux4", "not-found"),  # not a list role
        ("sources[0]", "lockin1:aux4", "not-found"),
        ("nobody", "lockin1:aux4", "not-found"),
    ],
)
def test_adding_a_channel_that_cannot_be_added_is_refused_and_changes_nothing(
    make_rig, role, channel, code
):
    rig = fix3.lock_rig(make_rig)
    before = saved(rig)
    refused(code, rig.live.add_channel, role, channel)
    assert saved(rig) == before and len(names(rig)) == 3


def test_a_channel_cannot_be_added_to_a_list_that_is_on_loan(make_rig):
    rig = fix3.lock_rig(make_rig)
    loan = rig.live.lend(["lockin", "sources[0]"])
    refused("in-run", rig.live.add_channel, "sources", "lockin1:aux4")
    refused("in-run", rig.live.remove_channel, "sources", 1)
    refused("in-run", rig.live.move_channel, "sources", 0, 1)
    fix3.finish(rig, loan, None)
    rig.live.add_channel("sources", "lockin1:aux4")
    assert len(names(rig)) == 4


def test_a_channel_is_not_added_while_a_list_role_walks(make_rig, monkeypatch):
    rig = fix3.lock_rig(make_rig)
    monkeypatch.setattr(rig.live, "_walking", lambda role: role == "sources[1]")
    refused("busy", rig.live.add_channel, "sources", "lockin1:aux4")
    refused("busy", rig.live.remove_channel, "sources", 2)
    refused("busy", rig.live.move_channel, "sources", 0, 2)
    assert len(names(rig)) == 3


def test_a_list_that_was_never_filled_takes_its_first_channel(make_rig):
    rig = fix3.lock_rig(make_rig)
    for index in (2, 1, 0):
        rig.live.remove_channel("sources", index)
    assert names(rig) == ["sources"]  # the empty list is one entry, no index
    assert saved(rig) == []
    assert bench.load_project(rig.bench_path).roles["sources"].is_list
    refused("not-found", rig.live.bind, "sources", "lockin1:aux1")
    refused("not-found", rig.live.set_limit, "sources", "max_level", "1")
    rig.live.add_channel("sources", "lockin1:aux2")
    assert names(rig) == ["sources[0]"] and channels(rig) == ["lockin1:aux2"]


# remove


def test_a_channel_is_removed_and_the_others_keep_their_limits(make_rig):
    rig = fix3.lock_rig(make_rig)
    rig.live.set_limit("sources[2]", "max_level", "3.5")
    rig.live.remove_channel("sources", 1)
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
    refused("not-found", rig.live.remove_channel, "sources", 5)
    refused("not-found", rig.live.remove_channel, "sources", -1)
    refused("not-found", rig.live.remove_channel, "lockin", 0)


def test_a_channel_away_from_zero_is_not_removed_and_the_others_keep_their_output(
    make_rig,
):
    rig = fix3.lock_rig(make_rig)
    rig.live.set("sources[1]", "0.3")
    until(lambda: rig.role("sources[1]").output == 0.3, "the set")
    until(lambda: rig.role("sources[1]").walk is None, "the walk to end")
    error = refused("output-not-zero", rig.live.remove_channel, "sources", 1)
    assert error.detail[0] == "sources[1]"
    rig.live.remove_channel("sources", 0)  # the output follows its channel
    assert rig.role("sources[0]").channel == "lockin1:aux2"
    assert rig.role("sources[0]").output == 0.3
    assert rig.role("sources[1]").output != 0.3
    refused("output-not-zero", rig.live.remove_channel, "sources", 0)


def test_a_held_channel_is_not_removed_and_its_hold_follows_it(make_rig):
    rig = fix3.lock_rig(make_rig)
    fix4._hold_third(rig)
    error = refused("held", rig.live.remove_channel, "sources", 2)
    assert error.detail[0] == "sources[2]"
    rig.live.remove_channel("sources", 0)
    assert rig.role("sources[1]").held == (0.7, "V")
    assert rig.role("sources[1]").channel == "lockin1:aux3"
    assert rig.role("sources[0]").held is None
    (held,) = rig.live.held()
    assert (held.channel, held.role) == ("aux3", "sources[1]")


# move


def test_a_channel_is_moved_and_the_order_is_saved(make_rig):
    rig = fix3.lock_rig(make_rig)
    rig.live.set_limit("sources[0]", "max_level", "2.5")
    rig.live.move_channel("sources", 0, 2)
    assert channels(rig) == ["lockin1:aux2", "lockin1:aux3", "lockin1:aux1"]
    assert saved(rig) == ["lockin1:aux2", "lockin1:aux3", "lockin1:aux1"]
    assert [
        x.value for x in rig.role("sources[2]").limits if x.name == "max_level"
    ] == [2.5]
    rig.live.move_channel("sources", 2, 0)
    assert saved(rig) == ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
    rig.live.move_channel("sources", 1, 1)  # nowhere: nothing changes
    assert saved(rig) == ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
    refused("not-found", rig.live.move_channel, "sources", 0, 3)
    refused("not-found", rig.live.move_channel, "sources", 3, 0)
    refused("not-found", rig.live.move_channel, "lockin", 0, 1)


def test_a_move_carries_the_output_and_the_hold_with_the_channel(make_rig):
    rig = fix3.lock_rig(make_rig)
    fix4._hold_third(rig)
    rig.live.move_channel("sources", 2, 0)  # a held channel may move
    assert rig.role("sources[0]").channel == "lockin1:aux3"
    assert rig.role("sources[0]").held == (0.7, "V")
    assert rig.role("sources[1]").held is None and rig.role("sources[2]").held is None
    (held,) = rig.live.held()
    assert (held.channel, held.role) == ("aux3", "sources[0]")


# limits per channel


def test_a_limit_is_set_per_channel_of_a_list_and_saved(make_rig):
    rig = fix3.lock_rig(make_rig)
    rig.live.set_limit("sources[1]", "max_level", "1.25")
    levels = {
        r.name: [x.value for x in r.limits if x.name == "max_level"][0]
        for r in rig.view().roles
        if r.role == "sources"
    }
    assert levels["sources[1]"] == 1.25 and levels["sources[0]"] != 1.25
    project = bench.load_project(rig.bench_path).roles["sources"]
    assert project.channels[1].limits["max_level"] == 1.25
    rig.live.set_limit("sources[1]", "max_level", None)
    assert (
        "max_level"
        not in bench.load_project(rig.bench_path).roles["sources"].channels[1].limits
    )
    refused("not-found", rig.live.set_limit, "sources[7]", "max_level", "1")


def test_a_failed_save_leaves_the_list_as_it_was(make_rig, monkeypatch):
    rig = fix3.lock_rig(make_rig)

    def fail(path, project):
        raise OSError("disk full")

    monkeypatch.setattr(bench, "save_project", fail)
    refused("not-saved", rig.live.add_channel, "sources", "lockin1:aux4")
    refused("not-saved", rig.live.remove_channel, "sources", 0)
    refused("not-saved", rig.live.move_channel, "sources", 0, 1)
    assert channels(rig) == ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]


# what the view says about lists and channels


def test_the_view_describes_each_list_role(make_rig):
    rig = fix3.lock_rig(make_rig)
    (one,) = rig.view().lists
    assert (one.role, one.kind, one.min, one.max, one.count) == (
        "sources",
        "DCSource",
        0,
        6,
        3,
    )
    assert one.needed_by
    rig.live.add_channel("sources", "lockin1:aux4")
    assert rig.view().lists[0].count == 4


def test_an_instrument_view_names_the_kinds_each_channel_plays(make_rig):
    rig = fix3.lock_rig(make_rig)
    kinds = dict(rig.instrument_view("lockin1").channel_kinds)
    assert kinds["ref"] == ("LockIn", "FrequencySource")
    assert kinds["aux3"] == ("DCSource",) and kinds["in4"] == ("Voltmeter",)
    assert list(kinds) == list(rig.instrument_view("lockin1").channels)


def test_kinds_carry_the_labels_their_driver_declares(make_rig):
    rig = fix3.lock_rig(make_rig)
    dc = {"en": "DC source", "it": "Sorgente DC"}
    assert rig.view().lists[0].kind_label == dc
    assert rig.role("sources[1]").kind_label == dc
    labels = dict(rig.instrument_view("lockin1").kind_labels)
    assert labels["DCSource"] == dc and labels["Voltmeter"]["en"] == "Voltmeter"
