"""The instruments bridge, a channel set by hand: `setValue`, `discardSet` and `stop` call the
core's walks, a refusal stays in the channel's entry (words and the text typed) until the next
try, a stop or `discardSet`, and the entry says whether the channel can be set and why not."""

from dataclasses import replace
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_sdk.problem import Problem

from tests.bridges.test_bridges_instruments_actions import seen_problems
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes import instruments as instruments_fake
from tools.fakes.instruments import FakeLive

pytest_plugins = ("tests.bridges_support",)


def with_view(instruments_set: Set, fake_live: FakeFactory, **changes: Any) -> FakeLive:
    """The instruments open on the fakes' smu1 (channels a and b, both settable)."""
    view = instruments_fake.view(**changes)
    fake_live.setup = lambda live: setattr(live, "current", view)
    enter_project(instruments_set)
    until(lambda: instruments_set.instruments.instruments, what="the view")
    return fake_live.live


def entry(instruments: Any, channel: str = "a") -> dict[str, Any]:
    (smu,) = instruments.instruments
    return next(c for c in smu["channelKinds"] if c["name"] == channel)


def test_set_value_walks_the_channel_by_its_key_and_says_done(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(instruments_set, fake_live)
    instruments = instruments_set.instruments
    done: list[str] = []
    instruments.done.connect(done.append)
    instruments.setValue("smu1:a", "1")
    assert live.called("set") == [("smu1:a", "1")]
    assert done == ["setValue"] and entry(instruments)["setText"] == ""


def test_a_refused_value_stays_in_its_entry_until_it_is_tried_again_or_discarded(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(instruments_set, fake_live)
    instruments = instruments_set.instruments
    told = seen_problems(instruments.refusedProblem)
    live.refuse["set"] = Refused(Problem("beyond-limit", {"value": 25.0}))
    instruments.setValue("smu1:a", "30")
    shown = entry(instruments)
    assert (shown["setText"], shown["setError"]["code"]) == ("30", "beyond-limit")
    assert (
        entry(instruments, "b")["setText"] == ""
    )  # another channel's field is its own
    assert told == []  # the field says it in place, not the banner
    instruments.discardSet("smu1:a")
    assert (entry(instruments)["setText"], entry(instruments)["setError"]) == ("", {})
    instruments.setValue("smu1:a", "30")
    del live.refuse["set"]
    instruments.setValue("smu1:a", "2")
    assert entry(instruments)["setError"] == {}


def test_stop_calls_the_core_and_forgets_a_refused_text(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(instruments_set, fake_live)
    instruments = instruments_set.instruments
    live.refuse["set"] = Refused(Problem("invalid", {"reason": "not-a-number"}))
    instruments.setValue("smu1:a", "x")
    instruments.stop("smu1:a")
    assert live.called("stop") == [("smu1:a",)] and entry(instruments)["setText"] == ""


def test_the_entry_says_what_can_be_set_and_why_not(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(instruments_set, fake_live)
    instruments = instruments_set.instruments
    assert (entry(instruments)["setUnit"], entry(instruments)["cannotSet"]) == ("V", {})
    live.current = replace(
        live.current,
        instruments=(instruments_fake.instrument(channel_settings=(("a", "V"),)),),
    )
    live.fire()
    until(lambda: not entry(instruments, "b")["settable"], what="b a meter")
    assert entry(instruments)["settable"] and entry(instruments, "b")["setUnit"] == ""
    live.current = replace(live.current, lent=True)
    live.fire()
    until(lambda: entry(instruments)["cannotSet"], what="the reason of a run")
    assert entry(instruments)["cannotSet"]["code"] == "in-run"
    live.current = replace(
        live.current,
        lent=False,
        instruments=(instruments_fake.instrument(state="not reachable"),),
    )
    live.fire()
    until(
        lambda: entry(instruments)["cannotSet"].get("code") == "not-connected",
        what="the reason of a lost instrument",
    )
