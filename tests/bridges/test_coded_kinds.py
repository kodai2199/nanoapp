"""A refusal or blocker of the wrong kind keeps what it knows across the bridge: the methods the driver lacks, and
each kind a channel plays, named in the app's language (not one text of a Python list)."""

from __future__ import annotations


from nanoapp.bridges.experiments import blocker_said
from nanoapp_sdk.problem import Problem

DC = {"en": "DC source", "it": "Sorgente DC"}


def test_a_wrong_kind_keeps_its_methods_and_names_each_kind_played() -> None:
    lacking = Problem(
        "wrong-kind",
        {"role": "src", "kind": "DCSource", "bound": "DCSource", "lacking": ("level",)},
    )
    told = blocker_said(lacking, {"DCSource": DC})
    assert told["facts"]["lacking"] == ["level"]
    assert told["words"]["it"] == (
        "Allo strumento per src manca quanto serve all’esperimento: level"
    )
    played = Problem(
        "wrong-kind",
        {"role": "src", "kind": "DCSource", "bound": ["Voltmeter", "DCSource"]},
    )
    assert blocker_said(played, {"DCSource": DC})["words"]["it"] == (
        "src richiede questo tipo di strumento: Sorgente DC (non Voltmeter, Sorgente DC)"
    )
