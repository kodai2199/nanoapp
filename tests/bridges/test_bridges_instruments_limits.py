"""M9.2 A2: the largest direct edge on the Instruments page: its row, its hint, its refusal."""

from __future__ import annotations

from typing import Any

from tests.bridges.instruments_roles_support import bind
from tests.bridges.test_bridges_instruments_live import (
    leave_and_check,
    simulated_instruments,
)
from tests.bridges_support import Set, until

pytest_plugins = ("tests.bridges_support",)


def limit_rows(bridge: Any, channel: str) -> dict[str, dict]:
    (shown,) = bridge.instruments
    (entry,) = [c for c in shown["channelKinds"] if c["name"] == channel]
    return {row["name"]: row for row in entry["limits"]}


def meter(bridges: Set) -> Any:
    bridge = simulated_instruments(bridges)
    bridge.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: bridge.instruments, what="the instrument")
    return bridge


def test_max_edge_row_and_hint(instruments_set: Set, worker_token: str) -> None:
    bridge = meter(instruments_set)
    row = limit_rows(bridge, "a")["max_edge"]
    assert (row["unit"], row["text"]) == ("V", "")
    assert row["label"] == "Largest direct edge"
    assert row["hint"]["words"]["en"] == "No direct edges on this channel"
    assert row["hint"]["words"]["it"]
    bridge.setChannelLimit("smu1", "a", "max_edge", "1")
    until(lambda: limit_rows(bridge, "a")["max_edge"]["text"] == "1", what="the edge")
    assert limit_rows(bridge, "a")["max_edge"]["hint"] == {}
    leave_and_check(instruments_set, bridge)


def test_max_edge_above_max_voltage_refused(
    instruments_set: Set, worker_token: str
) -> None:
    bridge = meter(instruments_set)
    bridge.setChannelLimit("smu1", "a", "max_voltage", "60")
    until(lambda: limit_rows(bridge, "a")["max_voltage"]["text"] == "60", what="60 V")
    bridge.setChannelLimit("smu1", "a", "max_edge", "70")
    until(lambda: limit_rows(bridge, "a")["max_edge"]["error"], what="the refusal")
    row = limit_rows(bridge, "a")["max_edge"]
    assert row["error"]["words"]["en"].startswith(
        "At most 60 V, the channel's largest voltage"
    )
    assert row["text"] == "70"  # what was typed stays, as for any refused limit
    bind(bridge, "gate", "smu1:a")  # a bound channel is refused the same way
    bridge.setChannelLimit("smu1", "a", "max_edge", "61")
    until(lambda: limit_rows(bridge, "a")["max_edge"]["error"], what="the refusal")
    bridge.setChannelLimit("smu1", "a", "max_edge", "60")
    until(lambda: not limit_rows(bridge, "a")["max_edge"]["error"], what="accepted")
    leave_and_check(instruments_set, bridge)


def test_max_voltage_below_max_edge_refused(
    instruments_set: Set, worker_token: str
) -> None:
    bridge = meter(instruments_set)
    bridge.setChannelLimit("smu1", "a", "max_edge", "5")
    until(lambda: limit_rows(bridge, "a")["max_edge"]["text"] == "5", what="the edge")
    bridge.setChannelLimit("smu1", "a", "max_voltage", "4")
    until(lambda: limit_rows(bridge, "a")["max_voltage"]["error"], what="the refusal")
    row = limit_rows(bridge, "a")["max_voltage"]
    assert row["error"]["words"]["en"] == "At least 5 V, the largest direct edge"
    bridge.setChannelLimit("smu1", "a", "max_voltage", "5")
    until(lambda: not limit_rows(bridge, "a")["max_voltage"]["error"], what="accepted")
    leave_and_check(instruments_set, bridge)


def test_instrument_wide_limit_is_set(instruments_set: Set, worker_token: str) -> None:
    bridge = meter(instruments_set)
    bridge.setChannelLimit("smu1", "", "max_voltage", "50")
    until(
        lambda: bridge.instruments[0]["limits"].get("", {}).get("max_voltage") == 50.0,
        what="the instrument-wide limit",
    )
    leave_and_check(instruments_set, bridge)
