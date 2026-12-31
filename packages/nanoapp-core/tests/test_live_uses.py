"""`LiveInstruments.uses` (M10 R19): when is a driver's plugin in use."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from nanoapp_core import instrument_files
from nanoapp_core.instruments import State
from nanoapp_core.live import LiveInstruments
from nanoapp_core.problems import Problem

ROLE = "m:a"


def live_with(tmp_path: Path, monkeypatch, state: State, condition: str) -> object:
    path = tmp_path / "instruments.toml"
    item = instrument_files.Instrument("m", "meter:Meter", "x", {}, {})
    instrument_files.save_instruments(path, {"m": item})
    live = LiveInstruments(
        instruments_path=path, plugins=[], simulated=False, on_change=lambda parts: None
    )
    live.connections.load()
    channels = live.channels
    monkeypatch.setattr(live.connections, "state_of", lambda name: state)
    monkeypatch.setattr(channels, "roles_on", lambda name: [ROLE])
    monkeypatch.setattr(channels, "keep_only", lambda role: condition == "kept-only")
    monkeypatch.setattr(channels, "zero_of", lambda role, name=None: 0.0)
    if condition == "floored":  # a hand-set sine, up
        monkeypatch.setattr(channels, "keep_only", lambda role: True)
        kind = SimpleNamespace(zeroable=True)
        monkeypatch.setattr(channels, "kind_for", lambda role, name=None: kind)
        monkeypatch.setattr(channels, "kept_for", lambda role: None)
        channels._out[ROLE] = 0.5
    elif condition in ("lost", "kept-only"):
        channels._lost[ROLE] = None
    elif condition == "away":
        channels._out[ROLE] = 1.0
    elif condition == "zero":
        channels._out[ROLE] = 0.0
    elif condition == "hidden-lost":  # on a target the view shows no role for
        channels._lost[ROLE] = None
        monkeypatch.setattr(channels, "roles_on", lambda name: [])
        hidden = SimpleNamespace(instrument="m")
        monkeypatch.setattr(channels, "target", lambda role: hidden)
    elif condition == "left-on":
        channels._kept[("m", "a")] = object()
    return live


@pytest.mark.parametrize(
    "state, condition, used",
    [
        (State.CONNECTED, "", True),
        (State.CONNECTING, "", True),
        (State.PREPARING, "", True),
        (State.NOT_RESPONDING, "", True),
        (State.NOT_CONNECTED, "", False),
        (State.NOT_REACHABLE, "", False),
        (State.NOT_CONNECTED, "zero", False),
        (State.NOT_CONNECTED, "lost", True),
        (State.NOT_REACHABLE, "lost", True),
        (State.NOT_CONNECTED, "away", True),
        (State.NOT_CONNECTED, "floored", True),
        (State.NOT_CONNECTED, "left-on", True),
        (State.NOT_CONNECTED, "hidden-lost", True),
        (State.NOT_CONNECTED, "kept-only", True),  # a kind that only keeps, lost
    ],
)
def test_uses(tmp_path, monkeypatch, state, condition, used) -> None:
    live = live_with(tmp_path, monkeypatch, state, condition)
    assert live.uses("meter") is used
    assert live.uses("other") is False


def test_an_open_leaves_a_changing_plugins_instrument_and_says_why(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "instruments.toml"
    item = instrument_files.Instrument("m", "meter:Meter", "x", {}, {})
    other = instrument_files.Instrument("o", "other:Meter", "y", {}, {})
    instrument_files.save_instruments(path, {"m": item, "o": other})
    live = LiveInstruments(
        instruments_path=path,
        plugins=[],
        simulated=False,
        on_change=lambda parts: None,
        changing={"meter"},
    )
    asked = []
    monkeypatch.setattr(
        live.connections, "want_connected", lambda agent: asked.append(agent.name)
    )
    try:
        live.open()
        assert asked == ["o"]
        shown = live.view().instruments[0]
        assert shown.state == "not connected"
        assert shown.reason == Problem("plugin-changing", {"plugin": "meter"})
    finally:
        assert live.close() == ()
