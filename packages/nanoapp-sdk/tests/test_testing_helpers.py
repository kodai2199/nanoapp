"""M6.4 D4: ``testing.check``, ``testing.layout`` and ``testing.confirm``, and the role shapes."""

import pytest

from nanoapp_sdk import (
    Layout,
    Param,
    Roles,
    Settings,
    experiment,
    kinds,
    testing,
)


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


def checked(form):
    found = {}
    if form.top > 5:
        found[form.field("top")] = "Too high"
    for pick in form.sources:
        if pick.settings.use == "inner":
            found[pick.field("use")] = {"en": "No inner", "it": "Niente inner"}
    if form.probe is not None:
        found[form.probe.field()] = f"probe on {form.probe.channel}"
    return found


def laid(form):
    names = [f"v{pick.index}" for pick in form.sources]
    return Layout({**{n: "V" for n in names}, "i": "A"}, plots=[(names[0], "i")])


def confirmed(form):
    return [f"{pick.channel} at {pick.settings.value} V" for pick in form.sources]


@experiment(name="Full", layout=laid, check=checked, confirm=confirmed)
def full(
    run,
    sources: list[kinds.SourceMeter] = Roles(min=1, max=3, each=Source),
    probe: kinds.SourceMeter | None = None,
    top: float = Param(1.0),
):
    for source in sources:
        source.set_voltage(source.settings.value)
    run.emit(**{f"v{i}": 0.0 for i in range(len(sources))}, i=1.0)


@pytest.fixture
def smu():
    return testing.SimSourceMeter(noise=0)


def test_check_returns_the_problems_with_the_pick_fields(smu):
    roles = {
        "sources": [(smu, "a", {"use": "inner"}), (smu, "b", {"value": 1.0})],
        "probe": (smu, "c"),
    }
    assert testing.check(full, params={"top": 9}, roles=roles) == [
        {"field": "top", "message": "Too high"},
        {
            "field": "sources[0].use",
            "message": {"en": "No inner", "it": "Niente inner"},
        },
        {"field": "probe", "message": "probe on Simulated source meter:c"},
    ]


def test_confirm_returns_the_lines_with_settings_and_channel_text(smu):
    roles = {"sources": [(smu, "a", {"value": 1.5}), (smu, "b")]}
    assert testing.confirm(full, roles=roles) == [
        "Simulated source meter:a at 1.5 V",
        "Simulated source meter:b at 0.0 V",
    ]
