"""The core reads a plugin's manifest through the SDK's model: what a driver's kinds and
channels say, what an experiment's roles ask, and what a damaged block is refused for."""

import pytest

from nanoapp_core import experiments, plugins
from nanoapp_sdk import kinds as sdk_kinds
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.spec import KindSpec, ManifestError, ParamSpec, spec_from_data

LOCKIN = {
    "name": "LockIn",
    "label": {"en": "Lock-in", "it": "Lock-in"},
    "methods": ["set_frequency", "frequency", "measure_x"],
    "limits": ["max_frequency"],
    "limit_units": {"max_frequency": "Hz"},
    "readings": [["x", "V", "measure_x"]],
    "setting": ["frequency", "Hz", "set_frequency"],
    "level": "frequency",
    "bound": "max_frequency",
    "zero": 1000.0,
    "at_end": ["keep"],
}
KIND = {"name": "volt", "label": "V", "methods": ["set"]}


def _driver(**extra):
    block = {
        "entry": "mod:Drv",
        "kind": "driver",
        "format": 2,
        "name": "Drv",
        "kinds": [sdk_kinds.SourceMeter.describe(), LOCKIN],
        "channels": [
            {"name": "a", "kinds": ["SourceMeter", "LockIn"]},
            {"name": "b", "kinds": ["SourceMeter"]},
        ],
    }
    block.update(extra)
    return block


def _simple_driver(**extra):
    block = {
        "entry": "m:D",
        "kind": "driver",
        "format": 2,
        "name": "D",
        "kinds": [dict(KIND)],
        "channels": [{"name": "a", "kinds": ["volt"]}],
    }
    block.update(extra)
    return block


def _experiment(*roles):
    return {
        "entry": "m:E",
        "kind": "experiment",
        "format": 2,
        "name": "E",
        "roles": list(roles),
    }


def _role(**extra):
    return {"name": "x", "kind": "volt", "methods": [], **extra}


def test_driver_reads_kinds_and_channels():
    spec = spec_from_data(_driver())
    assert [k.name for k in spec.kinds] == ["SourceMeter", "LockIn"]
    assert spec.channel_kinds("a") == ("SourceMeter", "LockIn")
    assert spec.channel_kinds("b") == ("SourceMeter",)
    assert spec.channel_kinds("z") is None
    lockin = spec.kind_named("LockIn")
    assert lockin.methods == ("set_frequency", "frequency", "measure_x")
    assert lockin.setting == ("frequency", "Hz", "set_frequency")
    assert lockin.readings == (("x", "V", "measure_x"),)
    assert lockin.bound == "max_frequency"
    assert lockin.limit_pairs == (("max_frequency", "Hz"),)
    assert lockin.zero == 1000.0
    assert lockin.at_end == ("keep",)
    assert lockin.level == "frequency"
    assert lockin.whole_instrument is False
    assert spec.kind_named("SourceMeter").bound == "max_voltage"
    assert spec.kind_named("Nope") is None


def test_driver_without_kinds_or_channels():
    spec = spec_from_data({"entry": "m:D", "kind": "driver", "format": 2, "name": "D"})
    assert spec.kinds == () and spec.channels == ()


@pytest.mark.parametrize(
    "change, field",
    [
        ({"kinds": "SourceMeter"}, "kinds"),
        ({"kinds": [3]}, "kinds"),
        ({"kinds": [{"methods": []}]}, "name"),
        ({"channels": [{"kinds": []}]}, "channels"),
        ({"channels": [{"name": "a", "kinds": "x"}]}, "kinds"),
        ({"channels": [{"name": "a", "kinds": ["Nope"]}]}, "Nope"),
        ({"channels": 4}, "channels"),
    ],
)
def test_malformed_driver_blocks_name_the_field(change, field):
    with pytest.raises(ManifestError, match=field) as info:
        spec_from_data(_driver(**change))
    assert "mod:Drv" in str(info.value)


def test_malformed_kind_fields_are_refused():
    bad = dict(LOCKIN, readings=[["x", "V"]])
    with pytest.raises(ManifestError, match="readings"):
        spec_from_data(_driver(kinds=[bad]))
    bad = dict(LOCKIN, zero="no")
    with pytest.raises(ManifestError, match="zero"):
        spec_from_data(_driver(kinds=[bad]))


def test_a_kind_without_methods_is_damaged():
    block = _simple_driver(kinds=[{"name": "volt", "label": "V"}])
    with pytest.raises(ManifestError, match="volt.*methods"):
        spec_from_data(block)


def test_duplicate_channel_and_kind_names_are_refused():
    twice = [{"name": "a", "kinds": ["volt"]}] * 2
    with pytest.raises(ManifestError, match="twice|duplicate"):
        spec_from_data(_simple_driver(channels=twice))
    with pytest.raises(ManifestError, match="twice|duplicate"):
        spec_from_data(_simple_driver(kinds=[dict(KIND), dict(KIND)]))


@pytest.mark.parametrize("key", ["whole_instrument", "by_methods"])
@pytest.mark.parametrize("value", ["false", "true", 1, "", []])
def test_a_flag_must_be_a_boolean(key, value):
    with pytest.raises(ManifestError, match=key):
        spec_from_data(_simple_driver(kinds=[{**KIND, key: value}]))


def test_boolean_flags_are_kept():
    block = _simple_driver(
        kinds=[{**KIND, "whole_instrument": True, "by_methods": False}]
    )
    kind = spec_from_data(block).kind_named("volt")
    assert kind.whole_instrument is True and kind.by_methods is False


def test_plays_outcomes():
    spec = spec_from_data(_driver())
    assert spec.plays("a", "LockIn", ["set_frequency", "measure_x"]) is None
    assert spec.plays(None, "SourceMeter", []) is None
    unknown = spec.plays("z", "SourceMeter", [])
    assert unknown.code == "unknown-channel"
    wrong = spec.plays("b", "LockIn", [])
    assert wrong.code == "wrong-kind"
    assert wrong.facts["kinds"] == ["SourceMeter"]
    nothing = spec.plays(None, "Raw", [])
    assert nothing.code == "wrong-kind"
    missing = spec.plays("a", "LockIn", ["measure_x", "set_phase", "level"])
    assert missing.code == "missing-methods"
    assert missing.facts["lacking"] == ["set_phase", "level"]


def test_plays_with_per_channel_kinds_and_no_channel():
    spec = spec_from_data(_driver())
    # No channel asked: the instrument plays a kind if some channel does.
    assert spec.plays(None, "LockIn", []) is None


def test_roles_are_read_with_their_defaults():
    block = _experiment(
        {"name": "out", "kind": "SourceMeter", "methods": ["set_voltage"]},
        {
            "name": "lock",
            "kind": "LockIn",
            "methods": ["measure_x"],
            "shape": "list",
            "min": 1,
            "max": 3,
            "at_end": ["keep"],
            "settings": [{"name": "f", "type": "float", "default": 0.0}],
            "label": "Lock",
            "help": "h",
        },
    )
    out, lock = spec_from_data(block).roles
    assert (out.name, out.kind, out.methods) == ("out", "SourceMeter", ("set_voltage",))
    assert (out.shape, out.min, out.max, out.at_end) == ("one", 0, None, None)
    assert out.settings == () and out.label is None and out.help is None
    assert (lock.shape, lock.min, lock.max) == ("list", 1, 3)
    assert lock.at_end == ("keep",)
    assert lock.settings == (ParamSpec("f", "float", default=0.0),)
    assert (lock.label, lock.help) == ("Lock", "h")


def test_a_good_list_role_is_read():
    block = _experiment(_role(name="src", shape="list", min=1, max=3))
    (item,) = spec_from_data(block).roles
    assert (item.name, item.shape, item.min, item.max) == ("src", "list", 1, 3)


@pytest.mark.parametrize(
    "role, field",
    [
        ({"kind": "A"}, "name"),
        ({"name": "x"}, "kind"),
        ({"name": "x", "kind": "A", "methods": "m"}, "methods"),
        ({"name": "x", "kind": "A", "methods": [], "shape": "many"}, "shape"),
        ({"name": "x", "kind": "A", "methods": [], "min": "1"}, "min"),
        ({"name": "x", "kind": "A", "methods": [], "max": True}, "max"),
        ({"name": "x", "kind": "A", "methods": [], "settings": {}}, "settings"),
        (_role(min=5, max=1), "min"),
        (_role(min=-1), "min"),
        (_role(max=-1), "max"),
        (_role(shape=["one"]), "shape"),
        (_role(name="x[0]"), "name"),
        (_role(name="x]"), "name"),
        (_role(name="[x"), "name"),
    ],
)
def test_damaged_roles_name_the_field(role, field):
    with pytest.raises(ManifestError, match=field) as info:
        spec_from_data(_experiment(role))
    assert "m:E" in str(info.value)


def test_duplicate_role_names_are_refused():
    with pytest.raises(ManifestError, match="twice|duplicate"):
        spec_from_data(_experiment(_role(), _role()))


def test_a_kind_shipped_by_the_sdk_has_its_label_else_none():
    assert experiments.sdk_kind_label("SourceMeter") == {
        "en": "Source meter",
        "it": "Source meter",
    }
    assert experiments.sdk_kind_label("Odd") is None


def _driver_plugins(tmp_path, kinds):
    """A found driver plugin declaring `kinds`, written into `tmp_path`."""
    block = {
        "entry": "drv:Drv",
        "kind": "driver",
        "format": 2,
        "name": "Drv",
        "kinds": kinds,
        "channels": [{"name": "a", "kinds": [k["name"] for k in kinds]}],
    }
    folder = tmp_path / "drv"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "drv"\nversion = "1.0"\n\n[tool.nanoapp]\n'
        f'entries = ["drv:Drv"]\n\n{manifest.render([block])}'
    )
    return plugins.find([tmp_path])


DC = {"en": "DC source", "it": "Sorgente DC"}


def test_a_driver_plugin_gives_the_label_it_declares_for_its_own_kind(tmp_path):
    found = _driver_plugins(
        tmp_path, [{"name": "DCSource", "label": DC, "methods": ["level"]}]
    )
    assert experiments.sdk_kind_label("DCSource") is None
    assert experiments.driver_kind_labels(found) == {"DCSource": DC}


def test_a_kind_without_a_label_is_left_out_of_the_driver_labels(tmp_path):
    other = {"en": "Mine", "it": "Mio"}
    found = _driver_plugins(
        tmp_path,
        [
            {"name": "SourceMeter", "label": other, "methods": ["measure"]},
            {"name": "Bare", "methods": ["go"]},
        ],
    )
    assert experiments.driver_kind_labels(found) == {"SourceMeter": other}
    assert experiments.driver_kind_labels([]) == {}


def test_field_labels_are_read_from_a_kind_and_absent_ones_are_empty():
    labelled = dict(
        LOCKIN,
        field_labels={"x": {"en": "In phase", "it": "In fase"}, "max_frequency": "Top"},
    )
    spec = spec_from_data(_driver(kinds=[sdk_kinds.SourceMeter.describe(), labelled]))
    assert spec.kind_named("LockIn").field_labels == {
        "x": {"en": "In phase", "it": "In fase"},
        "max_frequency": "Top",
    }
    assert spec_from_data(_driver()).kind_named("LockIn").field_labels == {}
    assert KindSpec("X").field_labels == {}


@pytest.mark.parametrize("bad", [["x"], {"x": 3}, "x"])
def test_malformed_field_labels_are_refused(bad):
    with pytest.raises(ManifestError, match="field_labels"):
        spec_from_data(
            _driver(
                kinds=[
                    sdk_kinds.SourceMeter.describe(),
                    dict(LOCKIN, field_labels=bad),
                ]
            )
        )
