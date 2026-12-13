"""M6.4 step 10: ``Kind.field_labels`` and ``Param(choice_labels=)``."""

import json

import pytest

from nanoapp_sdk import DeclarationError, Param, Settings, kinds

from nanoapp_sdk.tooling import manifest


class Lab(kinds.Kind):
    label = "Lab"
    methods = ("set_level", "level", "read_x")
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    limits = ("max_level", "max_step")
    limit_units = {"max_level": "V", "max_step": "V"}
    readings = (("x", "V", "read_x"),)


def _kind(**attrs):
    return type("Lab2", (Lab,), attrs)


def test_kind_field_labels_in_the_block_after_label():
    labels = {
        "x": {"en": "In-phase", "it": "In fase"},
        "level": "Level",
        "max_level": {"en": "Largest level", "it": "Livello massimo"},
    }
    data = _kind(label="Lab", field_labels=labels).describe()
    assert data["field_labels"] == labels
    keys = list(data)
    assert keys.index("field_labels") == keys.index("label") + 1


def test_kind_without_field_labels_has_no_key():
    assert "field_labels" not in Lab.describe()


def test_kind_field_labels_round_trip_through_from_data():
    labels = {"x": "Signal", "max_step": {"en": "Step", "it": "Passo"}}
    data = _kind(field_labels=labels).describe()
    assert kinds.from_data(data).describe() == data


@pytest.mark.parametrize(
    "labels, word",
    [
        ({"nope": "X"}, "nope"),
        ({"x": 3}, "x"),
        ({"x": {"it": "Solo"}}, "en"),
        ("x", "field_labels"),
        ({1: "x"}, "field_labels"),
    ],
)
def test_kind_field_labels_refused(labels, word):
    with pytest.raises(DeclarationError, match=word) as error:
        _kind(field_labels=labels).describe()
    assert "Lab2" in str(error.value)


def test_from_data_refuses_a_bad_field_label_as_value_error():
    data = _kind().describe() | {"field_labels": {"nope": "X"}}
    with pytest.raises(ValueError, match="nope"):
        kinds.from_data(data)


def test_manifest_kind_block_carries_field_labels():
    labels = {"x": {"en": "In-phase", "it": "In fase"}}
    block = _kind(field_labels=labels).describe()
    assert block["field_labels"] == labels
    # the block is plain data: it survives json
    assert json.loads(json.dumps(block))["field_labels"] == labels
    assert manifest.BEGIN  # the manifest module still imports


def test_choice_labels_after_choices():
    spec = (
        Param(
            "a",
            choices=["a", "b"],
            choice_labels={"a": "Alpha", "b": {"en": "Beta", "it": "Beta it"}},
        )
        .describe("use", str)
        .to_data()
    )
    assert spec["choice_labels"] == {"a": "Alpha", "b": {"en": "Beta", "it": "Beta it"}}
    keys = list(spec)
    assert keys.index("choice_labels") == keys.index("choices") + 1


def test_choice_labels_keys_are_text_form_of_choices():
    spec = (
        Param(1.0, choices=[1, 2.5], choice_labels={1: "One", 2.5: "Two and a half"})
        .describe("g", float)
        .to_data()
    )
    assert spec["choice_labels"] == {"1.0": "One", "2.5": "Two and a half"}
    spec = (
        Param(True, choices=[True, False], choice_labels={True: "On", False: "Off"})
        .describe("g", bool)
        .to_data()
    )
    assert spec["choice_labels"] == {"true": "On", "false": "Off"}
    spec = (
        Param(2, choices=[1, 2], choice_labels={1: "Un", 2: "Due"})
        .describe("g", int)
        .to_data()
    )
    assert spec["choice_labels"] == {"1": "Un", "2": "Due"}


def test_choice_labels_may_miss_a_choice():
    spec = (
        Param("a", choices=["a", "b"], choice_labels={"a": "Alpha"})
        .describe("use", str)
        .to_data()
    )
    assert spec["choice_labels"] == {"a": "Alpha"}


def test_no_choice_labels_no_key():
    assert (
        "choice_labels" not in Param("a", choices=["a"]).describe("use", str).to_data()
    )


@pytest.mark.parametrize(
    "param",
    [
        Param("a", choice_labels={"a": "A"}),
        Param("a", choices=["a", "b"], choice_labels={"c": "C"}),
        Param("a", choices=["a", "b"], choice_labels={"a": 3}),
        Param("a", choices=["a", "b"], choice_labels={"a": {"it": "x"}}),
        Param("a", choices=["a", "b"], choice_labels=["A", "B"]),
    ],
)
def test_choice_labels_refused(param):
    with pytest.raises(DeclarationError, match="argument 'use'.*choice_labels"):
        param.describe("use", str).to_data()


def test_choice_labels_in_role_settings():
    class Source(Settings):
        use: str = Param(
            "fixed", choices=("fixed", "inner"), choice_labels={"fixed": "Fixed"}
        )

    assert Source.describe()[0].choice_labels == {"fixed": "Fixed"}
