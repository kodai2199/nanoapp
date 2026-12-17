"""M9.2 A3: a driver's switch on the channel card, and saved in the instruments file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nanoapp_core import instrument_files
from nanoapp_core.settings import instruments_path
from tests.bridges.test_bridges_instruments_actions import seen_problems
from tests.bridges.test_bridges_instruments_live import leave_and_check
from tests.bridges.test_bridges_instruments_threads import file_meters
from tests.bridges_support import Set, enter_project, real_factory, until

pytest_plugins = ("tests.bridges_support",)


def card(bridge: Any) -> list[dict]:
    shown = [i for i in bridge.instruments if i["name"] == "m1"][0]
    return [c for c in shown["channelKinds"] if c["name"] == "a"][0]["switches"]


def meters(bridges: Set, tmp_path: Path) -> Any:
    bridges.context.live_factory = real_factory()
    file_meters(bridges, tmp_path)
    enter_project(bridges)
    until(lambda: bridges.instruments.active, what="the instruments")
    until(lambda: len(bridges.instruments.instruments) == 2, what="both meters")
    return bridges.instruments


def test_switch_on_channel_card(
    instruments_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge = meters(instruments_set, tmp_path)
    (spare,) = card(bridge)
    assert (spare["name"], spare["label"], spare["on"]) == (
        "spare",
        "A test switch",
        False,
    )
    assert spare["help"] == "Does nothing; a test reads it."
    leave_and_check(instruments_set, bridge)


def test_switch_saved(instruments_set: Set, tmp_path: Path, worker_token: str) -> None:
    bridge = meters(instruments_set, tmp_path)
    bridge.setChannelSwitch("m1", "a", "spare", True)
    until(lambda: card(bridge)[0]["on"], what="the switch on")
    path = instruments_path(instruments_set.context.folders.settings)
    saved = instrument_files.load_instruments(path)["m1"]
    assert saved.switches["a"] == {"spare": True}
    bridge.setChannelSwitch("m1", "a", "spare", False)
    until(lambda: not card(bridge)[0]["on"], what="the switch off")
    assert instrument_files.load_instruments(path)["m1"].switches["a"] == {
        "spare": False
    }
    leave_and_check(instruments_set, bridge)


def test_a_switch_the_driver_does_not_declare_is_refused(
    instruments_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge = meters(instruments_set, tmp_path)
    refused = seen_problems(bridge.refusedProblem)
    bridge.setChannelSwitch("m1", "a", "nope", True)
    assert refused == [("setChannelSwitch", "not-found", {"name": "nope"})]
    path = instruments_path(instruments_set.context.folders.settings)
    assert instrument_files.load_instruments(path)["m1"].switches == {}
    leave_and_check(instruments_set, bridge)
