"""M6.4 D4: ``testing.check``, ``testing.layout`` and ``testing.confirm``, and the role shapes."""

import pytest

from nanoapp_sdk import (
    Layout,
    Param,
    ParameterError,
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


@experiment(name="Bare", columns={"x": "V"})
def bare(run, out: kinds.SourceMeter):
    run.emit(x=0.0)


@experiment(name="Bad check", columns={"x": "V"}, check=lambda form: {"nowhere": "x"})
def bad_check(run, out: kinds.SourceMeter):
    run.emit(x=0.0)


def _raising(form):
    raise RuntimeError("check broke")


@experiment(name="Raising", columns={"x": "V"}, check=_raising)
def raising(run, out: kinds.SourceMeter):
    run.emit(x=0.0)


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


def test_check_is_empty_when_all_is_well(smu):
    assert testing.check(full, roles={"sources": [(smu, "a")]}) == []


def test_check_without_a_function_is_empty():
    assert testing.check(bare) == []


def test_roles_left_out_are_filled_in_as_for_run():
    assert testing.check(bare, roles=None) == []
    assert testing.layout(bare) is None
    assert testing.confirm(bare) == []


def test_layout_returns_the_layout_for_the_picks(smu):
    layout = testing.layout(full, roles={"sources": [(smu, "a"), (smu, "b")]})
    assert isinstance(layout, Layout)
    assert list(layout.columns) == ["v0", "v1", "i"]


def test_confirm_returns_the_lines_with_settings_and_channel_text(smu):
    roles = {"sources": [(smu, "a", {"value": 1.5}), (smu, "b")]}
    assert testing.confirm(full, roles=roles) == [
        "Simulated source meter:a at 1.5 V",
        "Simulated source meter:b at 0.0 V",
    ]


def test_a_driver_alone_with_several_channels_is_refused_as_for_run(smu):
    with pytest.raises(ParameterError, match="several channels"):
        testing.check(full, roles={"sources": [smu]})


def test_a_list_below_its_minimum_is_refused(smu):
    with pytest.raises(ParameterError, match="at least 1"):
        testing.layout(full, roles={"sources": []})


def test_a_bad_parameter_is_refused(smu):
    with pytest.raises(ParameterError, match="top"):
        testing.confirm(full, params={"top": "x"}, roles={"sources": [(smu, "a")]})


def test_an_unknown_field_from_check_is_an_error_naming_it():
    with pytest.raises(Exception, match="unknown field 'nowhere'"):
        testing.check(bad_check)


def test_an_exception_in_check_is_raised_as_it_is():
    with pytest.raises(RuntimeError, match="check broke"):
        testing.check(raising)


def test_run_takes_the_same_shapes_and_has_layout_and_kept(smu):
    roles = {"sources": [(smu, "a", {"value": 1.0}), (smu, "b")]}
    result = testing.start(full, roles=roles).wait()
    assert result.state == "done", result.error
    assert list(result.layout.columns) == ["v0", "v1", "i"]
    assert result.kept == {}
    assert smu.history[0] == ("a", 1.0)
