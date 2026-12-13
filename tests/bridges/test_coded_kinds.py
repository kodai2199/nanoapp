"""A refusal or blocker of the wrong kind keeps what it knows across the bridge: the methods the driver lacks, and
each kind a channel plays, named in the app's language (not one text of a Python list)."""

from __future__ import annotations


from nanoapp.bridges.experiments import blocker_detail
from nanoapp_sdk.problem import Problem

DC = {"en": "DC source", "it": "Sorgente DC"}


def test_a_wrong_kind_keeps_its_methods_and_names_each_kind_played() -> None:
    lacking = Problem(
        "wrong-kind",
        {"role": "src", "kind": "DCSource", "bound": "DCSource", "lacking": ("level",)},
    )
    assert blocker_detail(lacking, "it", {"DCSource": DC}) == [
        "src",
        "Sorgente DC",
        "Sorgente DC",
        ["level"],
    ]
    played = Problem(
        "wrong-kind",
        {"role": "src", "kind": "DCSource", "bound": ["Voltmeter", "DCSource"]},
    )
    assert blocker_detail(played, "it", {"DCSource": DC}) == [
        "src",
        "Sorgente DC",
        ["Voltmeter", "Sorgente DC"],
    ]
