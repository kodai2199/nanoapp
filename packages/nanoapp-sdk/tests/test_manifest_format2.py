"""Manifest format 2: kinds per channel, role shapes, and an out-of-date manifest."""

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
from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest import BEGIN, END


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


def test_an_experiment_block_is_format_2_with_methods_on_every_role():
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
        "in_name",
        "parameters",
    ]
    assert block["format"] == 2
    assert block["layout"] is block["check"] is block["confirm"] is True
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


def test_a_plain_required_role_and_a_fixed_experiment_keep_their_keys():
    @experiment(name="Plain", columns={"x": ""})
    def plain(run, gate: kinds.SourceMeter):
        pass

    block = manifest.block_of("m:plain", plain)
    assert list(block) == [
        "entry",
        "kind",
        "format",
        "name",
        "roles",
        "columns",
        "plots",
        "parameters",
    ]
    assert block["roles"] == [
        {
            "name": "gate",
            "kind": "SourceMeter",
            "methods": ["set_voltage", "measure_voltage", "measure_current"],
        }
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
    assert block["format"] == 2
    assert [k["name"] for k in block["kinds"]] == ["DC", "Volt", "Sine"]
    assert block["kinds"][0] == DC.describe()
    assert block["channels"] == [
        {"name": "ref", "kinds": ["Volt", "Sine"]},
        {"name": "aux1", "kinds": ["DC"]},
        {"name": "in1", "kinds": ["Volt"]},
    ]


def test_the_written_text_reads_back_equal():
    blocks = [
        manifest.block_of("m:everything", everything),
        manifest.block_of("m:plots", plots),
        manifest.block_of("m:Two", Two),
    ]
    text = manifest.render(blocks)
    assert tomllib.loads(text)["tool"]["nanoapp"]["declared"] == blocks
    assert text.splitlines()[0] == BEGIN and text.splitlines()[-1] == END


# --- sync and check of a manifest without format ------------------------------------------------------------

AUTHOR = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:demo"]
"""
CODE = """\
from nanoapp_sdk import experiment, kinds


@experiment(name="Demo", columns={"x": "V"})
def demo(run, gate: kinds.SourceMeter):
    pass
"""
NO_FORMAT = (
    AUTHOR
    + "\n"
    + BEGIN
    + """
[[tool.nanoapp.declared]]
entry = "demo_plugin:demo"
kind = "experiment"
name = "Demo"
roles = [
  { name = "gate", kind = "SourceMeter" },
]
columns = [
  { name = "x", unit = "V" },
]
plots = []
parameters = []
"""
    + END
    + "\n"
)


def project(tmp_path, toml):
    (tmp_path / "pyproject.toml").write_text(toml, encoding="utf-8", newline="\n")
    (tmp_path / "demo_plugin.py").write_text(CODE, encoding="utf-8", newline="\n")
    return tmp_path


def test_check_calls_a_manifest_without_format_out_of_date_and_sync_rewrites_it(
    tmp_path,
):
    folder = project(tmp_path, NO_FORMAT)
    problems = manifest.check(folder)
    assert any("format" in problem for problem in problems)
    assert any("sync" in problem for problem in problems)
    assert manifest.sync(folder) is True
    assert manifest.check(folder) == []
    assert read_table(folder)["declared"][0]["format"] == 2
    text = (folder / "pyproject.toml").read_text(encoding="utf-8")
    assert text.startswith(AUTHOR)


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
    (block,) = read_table(tmp_path)["declared"]
    assert block["channels"] == [
        {"name": "a", "kinds": ["SourceMeter", "Aux"]},
        {"name": "b", "kinds": ["Aux"]},
    ]
    assert [kind["name"] for kind in block["kinds"]] == ["SourceMeter", "Aux"]


@pytest.mark.parametrize("value", [[[1, 2], [3]], [{"a": [1, {"b": []}]}], {"a": [[]]}])
def test_render_writes_nested_lists_and_tables_that_read_back(value):
    block = {"entry": "m:f", "kind": "experiment", "format": 2, "x": value}
    text = manifest.render([block])
    assert tomllib.loads(text)["tool"]["nanoapp"]["declared"] == [block]
