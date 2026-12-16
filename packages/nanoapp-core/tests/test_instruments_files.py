"""The instruments file of this PC (``instruments.toml``): channels with their Wired-to label and
limits; and how roles are composed onto the instruments."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

import pytest

from nanoapp_core.instrument_files import (
    InstrumentsError,
    Instrument,
    compose,
    label_suggestions,
    load_instruments,
    save_instruments,
)

HOSTILE = 'a "quoted" \\ back\\slash é ü 日本 \t tab\nnew line [x] = #'


def meter(
    name="smu1",
    driver="sim-source-meter",
    address="SIM::1",
    limits=None,
    channel_limits=None,
    **keys,
):
    return Instrument(name, driver, address, limits or {}, channel_limits or {}, **keys)


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# round trips


def test_a_missing_file_is_empty(tmp_path):
    assert load_instruments(tmp_path / "instruments.toml") == {}


@pytest.mark.parametrize(
    "instruments",
    [
        {},
        {"smu1": meter()},
        {
            "smu1": meter(),
            "Meter-2": meter(
                "Meter-2",
                address="GPIB0::7::INSTR",
                check_every=0.0,
                call_timeout=12.5,
                connect_timeout=1.0,
            ),
            "x": meter("x", driver=HOSTILE, address=HOSTILE),
        },
        {"meter": meter("meter", aliases=("smu1", "old-name"))},
    ],
)
def test_instruments_round_trip_byte_identical(tmp_path, instruments):
    path = tmp_path / "instruments.toml"
    save_instruments(path, instruments)
    assert load_instruments(path) == instruments
    first = path.read_bytes()
    save_instruments(path, load_instruments(path))
    assert path.read_bytes() == first
    assert tomllib.loads(first.decode("utf-8"))["format"] == 2


def test_the_documented_shape_of_the_file(tmp_path):
    save_instruments(tmp_path / "i.toml", {"smu1": meter()})
    assert text(tmp_path / "i.toml") == (
        'format = 2\n\n[instruments.smu1]\nplugin = "sim-source-meter"\naddress = "SIM::1"\n'
    )


def test_a_label_and_the_limits_of_a_channel_round_trip(tmp_path):
    path = tmp_path / "instruments.toml"
    instruments = {
        "smu1": meter(
            "smu1",
            wired_to={"a": "back gate", "b": "drain"},
            channel_limits={
                "a": {
                    "max_voltage": 25.0,
                    "max_step": 1.0,
                    "step_delay": 0.01,
                    "current_limit": 1e-06,
                },
                "b": {"max_voltage": 2.0},
            },
        ),
        "dmm": meter("dmm", address="SIM::2", limits={"max_voltage": 5.0}),
        "hostile": meter("hostile", wired_to={HOSTILE: HOSTILE}),
    }
    save_instruments(path, instruments)
    assert load_instruments(path) == instruments
    first = path.read_bytes()
    save_instruments(path, load_instruments(path))
    assert path.read_bytes() == first
    assert tomllib.loads(first.decode("utf-8"))["format"] == 2


def test_a_file_written_by_hand_loads(tmp_path):
    path = tmp_path / "instruments.toml"
    path.write_text(
        'format = 2\n[instruments.smu1]\nplugin = "d"\naddress = "a"\n'
        'wired_to = { a = " gate " }\n[instruments.smu1.limits.a]\nmax_voltage = 25\n',
        encoding="utf-8",
    )
    item = load_instruments(path)["smu1"]
    assert item.wired_to == {"a": "gate"}
    assert item.limits_for("a") == {"max_voltage": 25.0}
    assert item.limits_for("b") == {}


@pytest.mark.parametrize(
    "old",
    ["format = 1\n", 'format = 1\n[instruments.smu1]\nplugin = "d"\naddress = "a"\n'],
)
def test_a_format_1_file_is_refused_saying_to_add_the_instruments_again(tmp_path, old):
    path = tmp_path / "instruments.toml"
    path.write_text(old, encoding="utf-8")
    with pytest.raises(InstrumentsError) as error:
        load_instruments(path)
    assert str(path) in str(error.value)
    assert "add the instruments again" in str(error.value)


# refusals name the file and the key


def refused(tmp_path, loader, body, *words):
    path = tmp_path / "file.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(InstrumentsError) as error:
        loader(path)
    message = str(error.value)
    assert str(path) in message
    for word in words:
        assert word in message, message


INSTRUMENT = 'format = 2\n[instruments.smu1]\nplugin = "d"\naddress = "a"\n'


@pytest.mark.parametrize(
    "body, words",
    [
        ("format = 2\nextra = 1\n", ("extra",)),
        (INSTRUMENT + "colour = 1\n", ("colour", "instruments.smu1")),
        (
            INSTRUMENT + "[instruments.smu1.limits]\nmax_voltage = -1\n",
            ("limits.max_voltage",),
        ),
        (INSTRUMENT + "wired_to = 1\n", ("wired_to",)),
        (INSTRUMENT + "wired_to = { a = 1 }\n", ("wired_to.a",)),
        ("format = 2\nroles = {}\n", ("roles",)),
        ("format = 3\n", ("format",)),
        ("format = 0\n", ("format",)),
        ('format = "1"\n', ("format",)),
        ("format = true\n", ("format",)),
        ("", ("format",)),
        ("instruments = {}\n", ("format",)),
        (
            'format = 2\n[instruments."bad name"]\nplugin = "d"\naddress = "a"\n',
            ("bad name",),
        ),
        ('format = 2\n[instruments."é"]\nplugin = "d"\naddress = "a"\n', ("é",)),
        (
            f'format = 2\n[instruments.{"x" * 41}]\nplugin = "d"\naddress = "a"\n',
            ("x" * 41,),
        ),
        (
            'format = 2\n[instruments.""]\nplugin = "d"\naddress = "a"\n',
            ("instruments",),
        ),
        (
            INSTRUMENT + '[instruments.SMU1]\nplugin = "d"\naddress = "a"\n',
            ("SMU1", "instruments.smu1"),
        ),
        (
            'format = 2\n[instruments.smu1]\nplugin = "d"\n',
            ("instruments.smu1.address",),
        ),
        (INSTRUMENT + "check_every = -1\n", ("instruments.smu1.check_every",)),
        (INSTRUMENT + "call_timeout = 0\n", ("instruments.smu1.call_timeout",)),
        (INSTRUMENT + 'aliases = "old"\n', ("instruments.smu1.aliases",)),
        (INSTRUMENT + "aliases = [1]\n", ("instruments.smu1.aliases",)),
        (INSTRUMENT + 'aliases = ["bad name"]\n', ("bad name", "aliases[0]")),
        (INSTRUMENT + 'aliases = ["smu1"]\n', ("smu1", "aliases[0]")),
        (INSTRUMENT + 'aliases = ["Old", "old"]\n', ("old", "aliases[1]")),
        (
            INSTRUMENT
            + '[instruments.b]\nplugin = "d"\naddress = "a"\naliases = ["SMU1"]\n',
            ("SMU1", "instruments.b.aliases[0]"),
        ),
        ("format = 2\n[", ("TOML",)),
    ],
)
def test_instruments_file_refusals(tmp_path, body, words):
    refused(tmp_path, load_instruments, body, *words)


def test_a_file_that_is_not_utf8_or_not_a_file_is_refused_naming_it(tmp_path):
    path = tmp_path / "instruments.toml"
    path.write_bytes(b"format = 2\n# \xff\xfe\n")
    with pytest.raises(InstrumentsError, match="UTF-8"):
        load_instruments(path)
    with pytest.raises(InstrumentsError) as error:
        load_instruments(tmp_path)  # a folder is not a file
    assert str(tmp_path) in str(error.value)


def test_saving_refuses_what_could_not_be_loaded_and_writes_nothing(tmp_path):
    path = tmp_path / "instruments.toml"
    save_instruments(path, {"smu1": meter()})
    before = path.read_bytes()
    bad = [
        {"bad name": meter("bad name")},
        {"a": meter("a"), "A": meter("A")},
        {"a": meter("b")},  # the key is not the name
        {"a": Instrument("a", "d", "x", {"max_voltage": -1.0}, {})},
        {"a": Instrument("a", "d", "x", {}, {"a": {"max_step": 0.0}})},
        {"a": meter("a", aliases=("a",))},
        {"a": meter("a", check_every=-1.0)},
    ]
    for instruments in bad:
        with pytest.raises(InstrumentsError, match="instruments.toml"):
            save_instruments(path, instruments)
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["instruments.toml"]


def test_a_failing_replace_keeps_the_old_file_and_leaves_no_temp_file(
    tmp_path, monkeypatch
):
    path = tmp_path / "file.toml"
    save_instruments(path, {"smu1": meter(address="SIM::1")})
    before = path.read_bytes()

    def broken(source, target):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError, match="disk gone"):
        save_instruments(path, {"smu1": meter(address="SIM::2")})
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["file.toml"]


def test_saving_creates_the_folder(tmp_path):
    save_instruments(tmp_path / "a" / "b" / "instruments.toml", {"smu1": meter()})
    assert [p.name for p in (tmp_path / "a" / "b").iterdir()] == ["instruments.toml"]


# compose


def test_roles_land_on_their_channels_and_the_limits_are_the_channels():
    instruments = {
        "smu1": meter(channel_limits={"a": {"max_voltage": 25.0, "max_step": 1.0}}),
        "dmm": meter("dmm", address="SIM::2", limits={"max_voltage": 5.0}),
    }
    composed = compose(
        instruments, {"gate": "smu1:a", "drain": "smu1:b", "meter": "dmm", "idle": None}
    )
    assert composed.missing == {} and composed.renamed == {}
    result = composed.instruments
    assert result.roles == {
        "gate": ("smu1", "a"),
        "drain": ("smu1", "b"),
        "meter": ("dmm", None),
    }
    assert list(result.instruments) == ["smu1", "dmm"]
    assert result.instruments["smu1"].limits_for("a") == {
        "max_voltage": 25.0,
        "max_step": 1.0,
    }
    assert result.instruments["smu1"].limits_for("b") == {}
    assert result.instruments["dmm"].limits_for(None) == {"max_voltage": 5.0}


def test_an_instrument_this_pc_lacks_is_reported_and_the_rest_composes():
    composed = compose({"smu1": meter()}, {"gate": "ghost:a", "drain": "smu1:b"})
    assert composed.missing == {"gate": "ghost"}
    assert composed.instruments.roles == {"drain": ("smu1", "b")}


def test_two_roles_on_one_channel_are_refused_naming_both():
    with pytest.raises(InstrumentsError, match="gate.*drain.*smu1:a"):
        compose({"smu1": meter()}, {"gate": "smu1:a", "drain": "smu1:a"})
    with pytest.raises(InstrumentsError, match="gate.*drain.*smu1"):
        compose({"smu1": meter()}, {"gate": "smu1", "drain": "smu1"})
    compose({"smu1": meter()}, {"gate": "smu1:a", "drain": "smu1"})  # they differ


def test_a_role_resolves_through_an_alias_to_the_current_name():
    instruments = {"meter": meter("meter", aliases=("smu1", "old"))}
    composed = compose(
        instruments, {"gate": "smu1:a", "drain": "OLD", "free": "meter:c"}
    )
    assert composed.missing == {}
    assert composed.instruments.roles == {
        "gate": ("meter", "a"),
        "drain": ("meter", None),
        "free": ("meter", "c"),
    }
    assert composed.renamed == {"gate": "meter:a", "drain": "meter"}


def test_missing_only_when_neither_a_name_nor_an_alias_matches():
    instruments = {"meter": meter("meter", aliases=("smu1",))}
    composed = compose(instruments, {"a": "smu1:a", "b": "smu2:a", "c": "meter:b"})
    assert composed.missing == {"b": "smu2"}
    assert set(composed.instruments.roles) == {"a", "c"}


def test_two_roles_on_one_channel_are_refused_through_an_alias_too():
    instruments = {"meter": meter("meter", aliases=("smu1",))}
    with pytest.raises(InstrumentsError, match="a and b"):
        compose(instruments, {"a": "smu1:a", "b": "meter:a"})


# a name that cannot be UTF-8 text, hostile text and floats


def test_text_that_cannot_be_utf8_is_refused_naming_file_and_key_and_writes_nothing(
    tmp_path,
):
    bad = "x\ud800"
    folder = tmp_path / "out"
    cases = [
        ({bad: meter(bad)}, "instruments.x"),
        ({"a": meter("a", address=bad)}, "instruments.a.address"),
        ({"a": meter("a", driver=bad)}, "instruments.a.plugin"),
        ({"a": meter("a", aliases=(bad,))}, "instruments.a.aliases[0]"),
        ({"a": meter("a", wired_to={"c": bad})}, "instruments.a.wired_to"),
    ]
    for value, key in cases:
        path = folder / "file.toml"
        with pytest.raises(InstrumentsError) as error:
            save_instruments(path, value)
        assert str(path) in str(error.value) and key in str(error.value)
        assert not path.exists()
        assert not folder.exists() or list(folder.iterdir()) == []


HOSTILE_TEXTS = [
    "\x00\x01\x1f\x7f",
    "\b\f\r\n\t",
    "\U0001f600 astral \U00010348",
    '"',
    "\\",
    "[x] = # y",
]


@pytest.mark.parametrize("text_", HOSTILE_TEXTS)
def test_hostile_text_round_trips_in_instrument_values_and_labels(tmp_path, text_):
    path = tmp_path / "instruments.toml"
    instruments = {
        "a": meter(
            "a", driver=text_, address=text_, wired_to={"c": text_.strip() or "x"}
        )
    }
    save_instruments(path, instruments)
    assert load_instruments(path) == instruments
    # aliases and names must be plain names, so a hostile one is refused with the key
    with pytest.raises(InstrumentsError, match="aliases"):
        save_instruments(path, {"a": meter("a", aliases=(text_,))})


def test_empty_text_is_refused_where_a_value_may_not_be_empty(tmp_path):
    path = tmp_path / "instruments.toml"
    with pytest.raises(InstrumentsError, match="plugin"):
        save_instruments(path, {"a": meter("a", driver="")})
    assert not path.exists()


@pytest.mark.parametrize(
    "value", [1e-07, 1e22, 0.1, -0.0, 5.0, 0.0, 1.7976931348623157e308]
)
def test_float_limits_round_trip_and_stay_floats(tmp_path, value):
    path = tmp_path / "instruments.toml"
    save_instruments(
        path, {"smu1": meter(channel_limits={"a": {"max_voltage": value}})}
    )
    (loaded,) = load_instruments(path)["smu1"].channel_limits["a"].values()
    assert type(loaded) is float and loaded == value
    assert str(loaded) == str(value)  # even the sign of -0.0
    first = path.read_bytes()
    save_instruments(path, load_instruments(path))
    assert path.read_bytes() == first


# the suggestions for a Wired-to label


class _Plugin:
    def __init__(self, *entries):
        self.entries = entries


class _Entry:
    def __init__(self, kind, *roles):
        self.kind = kind
        self.spec = type(
            "Spec", (), {"roles": tuple(type("R", (), {"name": r}) for r in roles)}
        )


def test_suggestions_are_the_role_names_and_the_labels_in_use_sorted_once():
    found = [
        _Plugin(_Entry("experiment", "gate", "drain"), _Entry("driver", "ignored")),
        _Plugin(_Entry("experiment", "Gate", "probe"), _Entry("analysis", "nope")),
    ]
    instruments = {
        "a": meter("a", wired_to={"x": "back gate", "y": "drain"}),
        "b": meter("b", wired_to={"x": "Probe"}),
    }
    assert label_suggestions(found, instruments) == [
        "back gate",
        "drain",
        "gate",
        "probe",
    ]
    assert label_suggestions([], {}) == []
