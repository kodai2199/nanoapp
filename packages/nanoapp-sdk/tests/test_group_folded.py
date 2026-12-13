"""M6.4 F10: a group the author says starts folded; the manifest key `folded`."""

import pytest

from nanoapp_sdk import (
    DeclarationError,
    File,
    Group,
    Param,
    Roles,
    Settings,
    experiment,
    kinds,
)
from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.tooling import manifest


class DC(kinds.Kind):
    methods = ("set_level",)
    setting = ("level", "V", "set_level")
    at_end = ("zero",)


def test_a_plain_group_text_is_unchanged_and_has_no_folded_key():
    spec = Param(1.0, group="Sweep").describe("x", float).to_data()
    assert spec["group"] == "Sweep" and "folded" not in spec
    flagged = Param(1.0, group=Group("Sweep")).describe("x", float).to_data()
    assert flagged == spec


def test_a_folded_group_gives_the_key_right_after_group():
    spec = (
        Param(1.0, label="X", group=Group("Advanced", folded=True), when=("u", 1))
        .describe("x", float)
        .to_data()
    )
    assert spec["group"] == "Advanced" and spec["folded"] is True
    assert list(spec) == ["name", "type", "default", "label", "group", "folded", "when"]


def test_a_group_with_one_text_per_language_keeps_the_mapping():
    text = {"en": "Advanced", "it": "Avanzate"}
    spec = Param(1.0, group=Group(text, folded=True)).describe("x", float).to_data()
    assert spec["group"] == text and spec["folded"] is True


def test_a_file_parameter_takes_a_group():
    spec = (
        Param(suffixes=(".csv",), group=Group("Files", folded=True))
        .describe("v", File)
        .to_data()
    )
    assert list(spec)[-2:] == ["group", "folded"]


def test_a_role_setting_takes_a_group():
    class Source(Settings):
        level: float = Param(0.0, group=Group("Advanced", folded=True))

    (spec,) = Source.describe()
    assert spec.group == "Advanced" and spec.folded is True


@pytest.mark.parametrize(
    ("group", "word"),
    [
        (lambda: Group("", folded=True), "group"),
        (lambda: Group(3), "group"),
        (lambda: Group({"it": "x"}), "group"),
        (lambda: Group("A", folded="yes"), "folded"),
    ],
)
def test_a_wrong_group_is_refused(group, word):
    with pytest.raises(DeclarationError, match="argument 'x'") as caught:
        Param(1.0, group=group()).describe("x", float).to_data()
    assert word in str(caught.value)


def test_the_same_group_folded_and_not_in_one_experiment_is_refused_naming_it():
    with pytest.raises(DeclarationError, match="group 'Advanced'") as caught:

        @experiment(name="A", columns={"x": ""})
        def one(
            run,
            a: float = Param(1.0, group=Group("Advanced", folded=True)),
            b: float = Param(1.0, group="Advanced"),
        ):
            pass

    assert "folded" in str(caught.value)


def test_a_parameter_and_a_role_setting_must_agree_too():
    class Source(Settings):
        level: float = Param(0.0, group="Advanced")

    with pytest.raises(DeclarationError, match="group 'Advanced'"):

        @experiment(name="A", columns={"x": ""})
        def one(
            run,
            sources: list[DC] = Roles(each=Source),
            a: float = Param(1.0, group=Group("Advanced", folded=True)),
        ):
            pass


def test_the_same_group_folded_everywhere_is_fine():
    class Source(Settings):
        level: float = Param(0.0, group=Group("Advanced", folded=True))

    @experiment(name="A", columns={"x": ""})
    def one(
        run,
        sources: list[DC] = Roles(each=Source),
        a: float = Param(1.0, group=Group({"en": "Advanced"}, folded=True)),
        b: float = Param(1.0, group=Group("Other")),
    ):
        pass

    spec = one.__nanoapp__.spec
    assert [p.folded for p in spec.parameters] == [True, False]


CODE = """
from nanoapp_sdk import Group, Param, experiment


# --8<-- [start:folded]
@experiment(name="Folded", columns={"x": ""})
def folded(
    run,
    a: float = Param(1.0, group=Group("Advanced", folded=True)),
    b: float = Param(1.0, group="Basic"),
):
    pass
# --8<-- [end:folded]
"""

TOML = """[project]
name = "folded-plugin"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["folded_plugin:folded"]
"""


def test_the_manifest_round_trips_the_folded_key(tmp_path):
    (tmp_path / "pyproject.toml").write_text(TOML, "utf-8")
    (tmp_path / "folded_plugin.py").write_text(CODE, "utf-8")
    block = manifest.declared_from_code(tmp_path)[0]
    assert block["parameters"][0]["folded"] is True
    assert "folded" not in block["parameters"][1]
    manifest.sync(tmp_path)
    assert read_table(tmp_path)["declared"] == [block]
    assert manifest.check(tmp_path) == []
