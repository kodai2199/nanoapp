"""The manifest format: kinds per channel, role shapes, and an out-of-date manifest."""

import tomllib

import pytest

from nanoapp_sdk import (
    Layout,
    Map,
    Param,
    Plot,
    Role,
    Roles,
    Settings,
    driver,
    experiment,
    kinds,
)
from nanoapp_sdk.spec import FORMAT, ManifestError, spec_from_data
from nanoapp_sdk.tooling import manifest


class DC(kinds.Kind):
    label = {"en": "DC source", "it": "Sorgente DC"}
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    limits = ("max_level",)
    limit_units = {"max_level": "V"}
    at_end = ("zero", "keep")


class Volt(kinds.Kind):
    methods = ("read",)
    readings = (("voltage", "V", "read"),)


class Sine(kinds.Kind):
    methods = ("set_frequency",)
    at_end = ("keep",)


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


def lay(form):
    return Layout({"x": "V"})


@driver(name="Two kinds", channels={"ref": (Volt, Sine), "aux1": DC, "in1": Volt})
class Two(DC, Volt, Sine):
    def connect(self, address): ...
    def set_level(self, channel, value): ...
    def level(self, channel): ...
    def read(self, channel): ...
    def set_frequency(self, channel, value): ...


@experiment(
    name="Everything",
    layout=lay,
    check=lay,
    confirm=lay,
    plan=lay,
    in_name=("tau",),
)
def everything(
    run,
    lockin: Volt,
    sources: list[DC] = Roles(min=1, max=6, each=Source, at_end=("keep", "zero")),
    meter: Volt | None = Role(label="Meter", help="Optional."),
    fixed: DC = Role(at_end=("keep",)),
    tau: float = Param(0.1, unit="s"),
):
    pass


@experiment(
    name="Plots",
    columns={"x": "V", "y": "A", "z": "", "g": "V"},
    plots=[
        ("x", "y"),
        Plot("x", ["y", "z"]),
        Plot("x", "y", by="g", log_y=True),
        Map("x", "g", "y", scale="symmetric", xs=[0, 1], ys=[0.5, 1.5]),
        Map("x", "g", "z"),
    ],
)
def plots(run):
    pass


def test_an_experiment_block_carries_the_format_with_methods_on_every_role():
    block = manifest.block_of("m:everything", everything)
    assert list(block) == [
        "entry",
        "kind",
        "format",
        "name",
        "roles",
        "layout",
        "check",
        "confirm",
        "plan",
        "in_name",
        "parameters",
    ]
    assert block["format"] == FORMAT
    assert (
        block["layout"] is block["check"] is block["confirm"] is block["plan"] is True
    )
    assert "columns" not in block and "plots" not in block
    lockin, sources, meter, fixed = block["roles"]
    assert lockin == {"name": "lockin", "kind": "Volt", "methods": ["read"]}
    assert sources["shape"] == "list"
    assert (sources["min"], sources["max"]) == (1, 6)
    assert sources["at_end"] == ["keep", "zero"]
    assert sources["methods"] == ["set_level", "level"]
    assert [s["name"] for s in sources["settings"]] == ["use", "value"]
    assert "label" not in sources
    assert meter == {
        "name": "meter",
        "kind": "Volt",
        "methods": ["read"],
        "shape": "optional",
        "label": "Meter",
        "help": "Optional.",
    }
    assert fixed["at_end"] == ["keep"] and "shape" not in fixed
    assert list(sources) == [
        "name",
        "kind",
        "methods",
        "shape",
        "min",
        "max",
        "at_end",
        "settings",
    ]


def test_plots_with_curves_families_and_maps_are_written():
    block = manifest.block_of("m:plots", plots)
    assert block["plots"] == [
        ["x", "y"],
        {"x": "x", "y": ["y", "z"]},
        {"x": "x", "y": "y", "by": "g", "log_y": True},
        {
            "map": True,
            "x": "x",
            "y": "g",
            "z": "y",
            "scale": "symmetric",
            "xs": [0, 1],
            "ys": [0.5, 1.5],
        },
        {"map": True, "x": "x", "y": "g", "z": "z"},
    ]


def test_a_driver_block_lists_kinds_as_data_and_kinds_per_channel():
    block = manifest.block_of("m:Two", Two)
    assert list(block) == ["entry", "kind", "format", "name", "kinds", "channels"]
    assert block["format"] == FORMAT
    assert [k["name"] for k in block["kinds"]] == ["DC", "Volt", "Sine"]
    assert block["kinds"][0] == DC.describe()
    assert block["channels"] == [
        {"name": "ref", "kinds": ["Volt", "Sine"]},
        {"name": "aux1", "kinds": ["DC"]},
        {"name": "in1", "kinds": ["Volt"]},
    ]


# --- sync and check of a manifest without format ------------------------------------------------------------

AUTHOR = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:demo"]
"""


def test_sync_then_check_with_a_kind_per_channel_driver(tmp_path):
    code = """\
from nanoapp_sdk import driver, kinds


class Aux(kinds.Kind):
    methods = ("set_aux", "read_aux")
    setting = ("level", "V", "set_aux")
    level = "read_aux"
    at_end = ("keep", "zero")


@driver(name="Two", channels={"a": (kinds.SourceMeter, Aux), "b": Aux})
class Two(kinds.SourceMeter, Aux):
    def connect(self, address): pass
    def set_current_limit(self, channel, amps): pass
    def set_voltage(self, channel, volts): pass
    def measure_voltage(self, channel): return 0.0
    def measure_current(self, channel): return 0.0
    def set_aux(self, channel, value): pass
    def read_aux(self, channel): return 0.0
"""
    toml = AUTHOR.replace("demo_plugin:demo", "demo_plugin:Two")
    (tmp_path / "pyproject.toml").write_text(toml, encoding="utf-8", newline="\n")
    (tmp_path / "demo_plugin.py").write_text(code, encoding="utf-8", newline="\n")
    assert manifest.sync(tmp_path) is True
    assert manifest.check(tmp_path) == []


@pytest.mark.parametrize("value", [[[1, 2], [3]], [{"a": [1, {"b": []}]}], {"a": [[]]}])
def test_render_writes_nested_lists_and_tables_that_read_back(value):
    block = {"entry": "m:f", "kind": "experiment", "format": 4, "x": value}
    text = manifest.render([block])
    assert tomllib.loads(text)["tool"]["nanoapp"]["declared"] == [block]


def test_older_format_refused():
    assert FORMAT == 4
    block = {"entry": "m:x", "kind": "analysis", "format": 3, "name": "x"}
    with pytest.raises(ManifestError, match="out of date.*format 3"):
        spec_from_data(block)

    block = {"entry": "m:x", "kind": "analysis", "format": FORMAT - 1, "name": "x"}
    with pytest.raises(ManifestError, match=f"out of date.*format {FORMAT - 1}"):
        spec_from_data(block)
