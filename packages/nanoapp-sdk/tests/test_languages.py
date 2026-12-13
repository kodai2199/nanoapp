"""M6: text for people in several languages, and ``Column`` with a label."""

import pytest

from nanoapp_sdk import Column, DeclarationError, Param, driver, experiment, kinds
from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk._text import plain

PYPROJECT = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:demo", "demo_plugin:Meter"]
"""

CODE = """\
from nanoapp_sdk import Column, Param, driver, experiment, kinds


@experiment(
    name={"en": "Demo", "it": "Prova"},
    columns={"vg": Column("V", label={"en": "Gate", "it": "Gate"}), "ids": "A"},
)
def demo(run, vds: float = Param(0.1, label={"en": "Drain", "it": "Drain it"}, help="Plain")):
    run.emit(vg=0.0, ids=1e-9)


@driver(name={"en": "Meter", "it": "Misuratore"}, channels=("a",))
class Meter(kinds.SourceMeter):
    def connect(self, address): ...
    def set_voltage(self, channel, volts): ...
    def measure_current(self, channel): ...
    def measure_voltage(self, channel): ...
    def set_current(self, channel, amps): ...
    def output(self, channel, on): ...
"""


def refused(build):
    with pytest.raises(DeclarationError) as caught:
        build()
    return str(caught.value)


def test_a_text_or_a_mapping_with_english_is_accepted_and_kept_as_written():
    @experiment(name={"en": "Up", "it": "Su"}, columns={"v": "V"})
    def up(run):
        pass

    @experiment(name="Down", columns={"v": "V"})
    def down(run):
        pass

    assert up.__nanoapp__.spec.name == {"en": "Up", "it": "Su"}
    assert down.__nanoapp__.spec.name == "Down"
    assert plain(up.__nanoapp__.spec.name) == "Up" and plain("Down") == "Down"


@pytest.mark.parametrize("bad", [{"it": "Su"}, {}, {"en": 1}, {"en": ""}, 5, ["Up"]])
def test_a_name_without_english_or_not_text_is_refused_with_a_sentence(bad):
    message = refused(
        lambda: experiment(name=bad, columns={"v": "V"})(lambda run: None)
    )
    assert "name" in message and ("en" in message or "text" in message)


def test_a_mapping_name_needs_english_in_a_driver_too():
    def build():
        @driver(name={"it": "Misuratore"}, channels=("a",))
        class Meter(kinds.Raw):
            def connect(self, address): ...
            def write(self, text): ...
            def query(self, text): ...

    assert '"en"' in refused(build)


def test_param_label_and_help_accept_text_or_a_mapping():
    spec = (
        Param(1, label={"en": "A", "it": "B"}, help="Plain")
        .describe("n", int)
        .to_data()
    )
    assert spec["label"] == {"en": "A", "it": "B"} and spec["help"] == "Plain"


@pytest.mark.parametrize("key", ["label", "help"])
def test_param_text_without_english_is_refused_naming_the_argument(key):
    message = refused(
        lambda: Param(1, **{key: {"it": "x"}}).describe("n", int).to_data()
    )
    assert "'n'" in message and key in message and '"en"' in message


def test_a_column_may_carry_a_label_and_the_plain_unit_still_works():
    @experiment(
        name="Demo",
        columns={"vg": "V", "ids": Column("A", label={"en": "Ids", "it": "Ids it"})},
    )
    def demo(run):
        pass

    spec = demo.__nanoapp__.spec
    assert spec.units == {"vg": "V", "ids": "A"}
    assert {c.name: c.label for c in spec.columns} == {
        "vg": "Vg",
        "ids": {"en": "Ids", "it": "Ids it"},
    }


def test_a_column_label_without_english_is_refused_naming_the_column():
    message = refused(
        lambda: experiment(name="D", columns={"x": Column("V", label={"it": "x"})})(
            lambda run: None
        )
    )
    assert "column 'x'" in message and '"en"' in message


def test_a_column_unit_must_still_be_text():
    assert "unit" in refused(
        lambda: experiment(name="D", columns={"x": Column(5)})(lambda run: None)
    )


def test_the_manifest_stores_text_as_written_and_sync_and_check_agree(tmp_path):
    (tmp_path / "demo_plugin.py").write_text(CODE, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert manifest.sync(tmp_path) is True
    assert manifest.sync(tmp_path) is False
    assert manifest.check(tmp_path) == []
    blocks = {b["entry"]: b for b in read_table(tmp_path)["declared"]}
    experiment_block = blocks["demo_plugin:demo"]
    assert experiment_block["name"] == {"en": "Demo", "it": "Prova"}
    assert experiment_block["columns"] == [
        {"name": "vg", "unit": "V", "label": {"en": "Gate", "it": "Gate"}},
        {"name": "ids", "unit": "A", "label": "Ids"},
    ]
    assert experiment_block["parameters"][0]["label"] == {
        "en": "Drain",
        "it": "Drain it",
    }
    assert experiment_block["parameters"][0]["help"] == "Plain"
    assert blocks["demo_plugin:Meter"]["name"] == {"en": "Meter", "it": "Misuratore"}


def test_check_names_a_label_that_changed(tmp_path):
    (tmp_path / "demo_plugin.py").write_text(CODE, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    manifest.sync(tmp_path)
    (tmp_path / "demo_plugin.py").write_text(
        CODE.replace('"it": "Prova"', '"it": "Altro"'), encoding="utf-8"
    )
    assert any("name differs" in problem for problem in manifest.check(tmp_path))
