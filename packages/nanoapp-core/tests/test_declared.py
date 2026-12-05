"""declared.py: one shape for a manifest block of format 1 and of format 2."""

import pytest
from nanoapp_sdk import kinds as sdk_kinds
from nanoapp_sdk import manifest

from nanoapp_core import declared, plugins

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
    "at_end": ["hold"],
}


def _driver2(**extra):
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


def test_format_of_defaults_to_one():
    assert declared.format_of({"kind": "driver"}) == 1
    assert declared.format_of({"format": 2}) == 2


@pytest.mark.parametrize("value", [3, 0, "2", True, None])
def test_format_of_refuses_other_numbers(value):
    with pytest.raises(ValueError, match="format"):
        declared.format_of({"format": value})


def test_driver_format_2_reads_kinds_and_channels():
    decl = declared.driver_decl(_driver2())
    assert list(decl.kinds) == ["SourceMeter", "LockIn"]
    assert decl.channels == {"a": ("SourceMeter", "LockIn"), "b": ("SourceMeter",)}
    lockin = decl.kinds["LockIn"]
    assert lockin.methods == ("set_frequency", "frequency", "measure_x")
    assert lockin.setting == ("frequency", "Hz", "set_frequency")
    assert lockin.readings == (("x", "V", "measure_x"),)
    assert lockin.bound == "max_frequency"
    assert lockin.limit_units == {"max_frequency": "Hz"}
    assert lockin.zero == 1000.0
    assert lockin.at_end == ("hold",)
    assert lockin.level == "frequency"
    assert lockin.whole_instrument is False
    assert decl.kinds["SourceMeter"].bound == "max_voltage"


def test_driver_format_1_uses_the_sdk_kinds():
    block = {
        "entry": "m:D",
        "kind": "driver",
        "kinds": ["SourceMeter", "Odd"],
        "channels": ["a", "b"],
    }
    decl = declared.driver_decl(block)
    assert list(decl.kinds) == ["SourceMeter", "Odd"]
    assert decl.kinds["SourceMeter"].setting == ("voltage", "V", "set_voltage")
    assert decl.kinds["Odd"] == declared.KindDecl.named("Odd")
    assert decl.channels == {
        "a": ("SourceMeter", "Odd"),
        "b": ("SourceMeter", "Odd"),
    }


def test_driver_without_kinds_or_channels():
    decl = declared.driver_decl({"entry": "m:D", "kind": "driver"})
    assert decl.kinds == {} and decl.channels == {}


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
    with pytest.raises(ValueError, match=field) as info:
        declared.driver_decl(_driver2(**change))
    assert "mod:Drv" in str(info.value)


def test_malformed_kind_fields_are_refused():
    bad = dict(LOCKIN, readings=[["x", "V"]])
    with pytest.raises(ValueError, match="readings"):
        declared.driver_decl(_driver2(kinds=[bad]))
    bad = dict(LOCKIN, zero="no")
    with pytest.raises(ValueError, match="zero"):
        declared.driver_decl(_driver2(kinds=[bad]))


def test_plays_outcomes():
    decl = declared.driver_decl(_driver2())
    assert decl.plays("a", "LockIn", ["set_frequency", "measure_x"]) is None
    assert decl.plays(None, "SourceMeter", []) is None
    unknown = decl.plays("z", "SourceMeter", [])
    assert unknown.code == "unknown-channel"
    wrong = decl.plays("b", "LockIn", [])
    assert wrong.code == "wrong-kind"
    assert wrong.detail == ("SourceMeter",)
    nothing = decl.plays(None, "Raw", [])
    assert nothing.code == "wrong-kind"
    missing = decl.plays("a", "LockIn", ["measure_x", "set_phase", "level"])
    assert missing.code == "missing-methods"
    assert missing.detail == ("set_phase", "level")


def test_plays_with_per_channel_kinds_and_no_channel():
    decl = declared.driver_decl(_driver2())
    # No channel asked: the instrument plays a kind when some channel does.
    assert decl.plays(None, "LockIn", []) is None


def test_role_decls_format_2_fills_defaults():
    block = {
        "entry": "m:e",
        "kind": "experiment",
        "format": 2,
        "name": "E",
        "roles": [
            {"name": "out", "kind": "SourceMeter", "methods": ["set_voltage"]},
            {
                "name": "lock",
                "kind": "LockIn",
                "methods": ["measure_x"],
                "shape": "list",
                "min": 1,
                "max": 3,
                "at_end": ["hold"],
                "settings": [{"name": "f"}],
                "label": "Lock",
                "help": "h",
            },
        ],
    }
    out, lock = declared.role_decls(block)
    assert (out.name, out.kind, out.methods) == ("out", "SourceMeter", ("set_voltage",))
    assert (out.shape, out.min, out.max, out.at_end) == ("one", 0, None, None)
    assert out.settings == () and out.label is None and out.help is None
    assert (lock.shape, lock.min, lock.max) == ("list", 1, 3)
    assert lock.at_end == ("hold",)
    assert lock.settings == ({"name": "f"},)
    assert (lock.label, lock.help) == ("Lock", "h")


def test_role_decls_format_1_takes_methods_from_the_sdk():
    block = {
        "entry": "m:e",
        "kind": "experiment",
        "roles": [
            {"name": "out", "kind": "SourceMeter"},
            {"name": "x", "kind": "Odd"},
        ],
    }
    out, odd = declared.role_decls(block)
    assert out.methods == tuple(sdk_kinds.SourceMeter.methods)
    assert odd.methods == ()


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
    ],
)
def test_malformed_roles_name_the_field(role, field):
    block = {"entry": "m:e", "kind": "experiment", "format": 2, "roles": [role]}
    with pytest.raises(ValueError, match=field) as info:
        declared.role_decls(block)
    assert "m:e" in str(info.value)


def test_sdk_kind_label_gives_the_label_of_a_shipped_kind_else_none():
    assert declared.sdk_kind_label("SourceMeter") == {
        "en": "Source meter",
        "it": "Source meter",
    }
    assert declared.sdk_kind_label("Odd") is None


def driver_plugins(tmp_path, kinds):
    """A found driver plugin declaring `kinds` (format 2), written into `tmp_path`."""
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


def test_kind_label_finds_the_label_a_driver_plugin_declares_for_its_own_kind(tmp_path):
    found = driver_plugins(
        tmp_path, [{"name": "DCSource", "label": DC, "methods": ["level"]}]
    )
    assert declared.sdk_kind_label("DCSource") is None
    assert declared.kind_label("DCSource", found) == DC
    assert declared.driver_kind_labels(found) == {"DCSource": DC}


def test_kind_label_prefers_the_sdk_label_and_gives_none_for_an_unknown_kind(tmp_path):
    other = {"en": "Mine", "it": "Mio"}
    found = driver_plugins(
        tmp_path,
        [
            {"name": "SourceMeter", "label": other, "methods": ["measure"]},
            {"name": "Bare", "methods": ["go"]},
        ],
    )
    assert declared.kind_label("SourceMeter", found) == declared.sdk_kind_label(
        "SourceMeter"
    )
    assert declared.kind_label("Bare", found) is None  # declared, but without a label
    assert declared.kind_label("Odd", found) is None
    assert declared.kind_label("Odd", []) is None


def test_field_labels_are_read_from_a_kind_and_absent_ones_are_empty():
    labelled = dict(
        LOCKIN,
        field_labels={"x": {"en": "In phase", "it": "In fase"}, "max_frequency": "Top"},
    )
    decl = declared.driver_decl(
        _driver2(kinds=[sdk_kinds.SourceMeter.describe(), labelled])
    )
    assert decl.kinds["LockIn"].field_labels == {
        "x": {"en": "In phase", "it": "In fase"},
        "max_frequency": "Top",
    }
    plain = declared.driver_decl(_driver2())
    assert plain.kinds["LockIn"].field_labels == {}
    assert declared.KindDecl.named("X").field_labels == {}


@pytest.mark.parametrize("bad", [["x"], {"x": 3}, "x"])
def test_malformed_field_labels_are_refused(bad):
    with pytest.raises(ValueError, match="field_labels"):
        declared.driver_decl(
            _driver2(
                kinds=[sdk_kinds.SourceMeter.describe(), dict(LOCKIN, field_labels=bad)]
            )
        )
