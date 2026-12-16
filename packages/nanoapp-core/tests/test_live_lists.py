"""List roles on the instruments (M6.4 D1): add, remove and move a channel, each saved at once
in the project's instruments.toml; a limit per channel; the kinds each channel plays."""

import dataclasses
import threading

import pytest
from nanoapp_core import instrument_files
from nanoapp_core.live.views import NotSafe
from nanoapp_sdk.problem import Problem

from core_support.lend import until
from core_support.live_kept import lock_rig
from core_support.roles import lockin, lockin_plugins
from nanoapp_core.errors import Refused


def saved(rig):
    return list(rig.roles["sources"])


def limits_at(rig, channel):
    """The limits the channel carries (they are the instrument's)."""
    return rig.live.channels.limits_of(channel)


def refused_with(code, call, *args):
    with pytest.raises(Refused) as caught:
        call(*args)
    assert caught.value.problem.code == code, caught.value
    return caught.value


# add


# remove


# move


# limits per channel


def test_a_limit_is_set_per_channel_of_a_list_and_saved(make_rig):
    rig = lock_rig(make_rig)
    rig.live.channels.set_limit("sources[1]", "max_level", "1.25")
    levels = {
        name: [x.value for x in rig.role(name).limits if x.name == "max_level"][0]
        for name in ("sources[0]", "sources[1]")
    }
    assert levels["sources[1]"] == 1.25 and levels["sources[0]"] != 1.25
    assert limits_at(rig, saved(rig)[1])["max_level"] == 1.25
    assert (
        instrument_files.load_instruments(rig.instruments_path)[
            "lockin1"
        ].channel_limits["aux2"]["max_level"]
        == 1.25
    )  # saved with the instrument
    rig.live.channels.set_limit("sources[1]", "max_level", None)
    assert "max_level" not in limits_at(rig, saved(rig)[1])
    refused_with(
        "not-found", rig.live.channels.set_limit, "sources[7]", "max_level", "1"
    )


# what the view says about lists and channels


def test_an_instrument_view_names_the_kinds_each_channel_plays(make_rig):
    rig = lock_rig(make_rig)
    kinds = dict(rig.instrument_view("lockin1").channel_kinds)
    assert kinds["ref"] == ("LockIn", "FrequencySource")
    assert kinds["aux3"] == ("DCSource",) and kinds["in4"] == ("Voltmeter",)
    assert list(kinds) == list(rig.instrument_view("lockin1").channels)


# review fixes (step 6, batch B)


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
    assert rig.live.channels.shapes["sources"] == (2, 6)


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


def test_b5_a_not_safe_channel_carries_the_unit_of_its_kind(make_rig):
    rig = lock_rig(make_rig)
    rig.live.walks.set("sources[1]", "0.3")
    until(lambda: rig.role("sources[1]").output == 0.3, "the set")
    until(lambda: rig.role("sources[1]").walk is None, "the walk to end")
    with rig.live._lock:
        rig.live.channels.lose("sources[1]")  # its value 0.3 stands
        shown = rig.live.zeroing.not_safe()
    (one,) = shown
    assert (one.role, one.value, one.unit) == ("lockin1:aux2", 0.3, "V")
    assert one == NotSafe(
        "lockin1:aux2", one.channel, Problem("lost"), 0.3
    )  # the unit is no key
    assert NotSafe("a", "b", Problem("lost")).unit == ""
