import tomllib
from pathlib import Path

import pytest
from nanoapp_core.instrument_files import (
    InstrumentSet,
    InstrumentsError,
    Instrument,
    load,
    load_instruments,
    parse,
)

EXAMPLE = """
[instruments.smu1]
plugin  = "sim-source-meter"
address = "SIM::1"
check_every     = 2
call_timeout    = 20.5
connect_timeout = 3

[instruments.smu1.limits]
max_voltage = 25.0
max_step    = 1.0

[instruments.smu1.limits.a]
max_step = 0.5

[instruments.dmm]
plugin  = "sim-dmm"
address = "DMM::1"

[roles]
gate  = "smu1:a"
drain = "smu1:b"
meter = "dmm"
"""


def example() -> dict:
    return tomllib.loads(EXAMPLE)


def instruments_of(**instrument) -> dict:
    """A one-instrument instruments data, with the given keys added to the instrument."""
    return {
        "instruments": {"smu1": {"plugin": "d", "address": "x", **instrument}},
    }


def test_example_round_trip(tmp_path: Path):
    path = tmp_path / "instruments.toml"
    path.write_text(EXAMPLE, encoding="utf-8")
    instruments = load(path)
    assert isinstance(instruments, InstrumentSet)
    assert list(instruments.instruments) == ["smu1", "dmm"]
    smu = instruments.instruments["smu1"]
    assert isinstance(smu, Instrument)
    assert (smu.name, smu.driver, smu.address) == ("smu1", "sim-source-meter", "SIM::1")
    assert (smu.check_every, smu.call_timeout, smu.connect_timeout) == (2.0, 20.5, 3.0)
    assert all(isinstance(v, float) for v in smu.limits.values())
    assert smu.limits == {"max_voltage": 25.0, "max_step": 1.0}
    assert smu.channel_limits == {"a": {"max_step": 0.5}}
    assert instruments.roles == {
        "gate": ("smu1", "a"),
        "drain": ("smu1", "b"),
        "meter": ("dmm", None),
    }
    assert list(instruments.roles) == ["gate", "drain", "meter"]


def test_defaults():
    instruments = parse(instruments_of())
    smu = instruments.instruments["smu1"]
    assert (smu.check_every, smu.call_timeout, smu.connect_timeout) == (5.0, 30.0, 10.0)
    assert smu.limits == {}
    assert smu.channel_limits == {}
    assert instruments.roles == {}


@pytest.mark.parametrize("data", [{}, {"instruments": {}}, {"roles": {}}])
def test_empty_instruments_are_valid(data):
    instruments = parse(data)
    assert instruments.instruments == {}
    assert instruments.roles == {}


def test_empty_file(tmp_path: Path):
    path = tmp_path / "instruments.toml"
    path.write_text("", encoding="utf-8")
    instruments = load(path)
    assert (dict(instruments.instruments), dict(instruments.roles)) == ({}, {})


def test_limits_for():
    smu = parse(example()).instruments["smu1"]
    assert smu.limits_for("a") == {"max_voltage": 25.0, "max_step": 0.5}
    assert smu.limits_for("b") == {"max_voltage": 25.0, "max_step": 1.0}
    assert smu.limits_for(None) == {"max_voltage": 25.0, "max_step": 1.0}


def test_channel_without_instrument_limits():
    data = instruments_of(limits={"a": {"max_step": 0.5}})
    smu = parse(data).instruments["smu1"]
    assert smu.limits == {}
    assert smu.limits_for("a") == {"max_step": 0.5}
    assert smu.limits_for("b") == {}


def test_without_limits():
    instruments = parse(example())
    # smu1 has instrument-wide limits, so only the whole-instrument role of dmm lacks them.
    roles = instruments.roles
    assert instruments.without_limits_at(
        [roles["gate"], roles["drain"], roles["meter"]]
    ) == ["dmm"]
    assert instruments.without_limits_at([roles["gate"], roles["drain"]]) == []
    assert instruments.without_limits_at([]) == []


def test_without_limits_lists_channel_texts_sorted_without_duplicates():
    data = {
        "instruments": {
            "smu1": {"plugin": "d", "address": "x", "limits": {"a": {"max_step": 1}}},
            "smu2": {"plugin": "d", "address": "y"},
        },
        "roles": {
            "r1": "smu2:b",
            "r2": "smu2:a",
            "r3": "smu2:b",
            "r4": "smu1:a",
            "r5": "smu1:c",
        },
    }
    instruments = parse(data)
    assert instruments.without_limits_at(instruments.roles.values()) == [
        "smu1:c",
        "smu2:a",
        "smu2:b",
    ]
    assert instruments.without_limits_at(iter([instruments.roles["r4"]])) == []


def test_names_keep_file_order():
    text = (
        '[instruments.zed]\nplugin = "d"\naddress = "1"\n'
        '[instruments.alpha]\nplugin = "d"\naddress = "2"\n'
        '[roles]\nz = "zed"\na = "alpha"\n'
    )
    instruments = parse(tomllib.loads(text))
    assert list(instruments.instruments) == ["zed", "alpha"]
    assert list(instruments.roles) == ["z", "a"]


def test_load_missing_file(tmp_path: Path):
    path = tmp_path / "absent.toml"
    with pytest.raises(InstrumentsError) as info:
        load(path)
    assert str(path) in str(info.value)


def test_load_invalid_toml(tmp_path: Path):
    path = tmp_path / "instruments.toml"
    path.write_text("[instruments\n", encoding="utf-8")
    with pytest.raises(InstrumentsError) as info:
        load(path)
    assert str(info.value).startswith(str(path))


def test_load_not_utf8(tmp_path: Path):
    path = tmp_path / "instruments.toml"
    path.write_bytes(b'[instruments.k]\nplugin = "\xff"\n')
    with pytest.raises(InstrumentsError) as info:
        load(path)
    assert str(info.value).startswith(str(path))


def test_a_bom_left_by_an_editor_is_read_past(tmp_path: Path):
    path = tmp_path / "instruments.toml"
    text = 'format = 2\n[instruments.k]\nplugin = "p"\naddress = "a"\n'
    path.write_bytes(text.encode("utf-8-sig"))
    assert list(load_instruments(path)) == ["k"]


def refused(mutate, *words: str, source: str = "instruments") -> None:
    data = example()
    mutate(data)
    with pytest.raises(InstrumentsError) as info:
        parse(data, source)
    message = str(info.value)
    assert message.startswith(source)
    for word in words:
        assert word in message, message


def set_instrument(**values):
    def mutate(data):
        data["instruments"]["smu1"].update(values)

    return mutate


def drop_instrument_key(key):
    def mutate(data):
        del data["instruments"]["smu1"][key]

    return mutate


def test_error_starts_with_source():
    refused(set_instrument(plugin=""), "smu1", "plugin", source="/lab/instruments.toml")


@pytest.mark.parametrize("key", ["plugin", "address"])
def test_required_text_missing(key):
    refused(drop_instrument_key(key), "smu1", key)


@pytest.mark.parametrize("key", ["plugin", "address"])
@pytest.mark.parametrize("value", ["", "  ", 5, True, None, ["a"]])
def test_required_text_bad(key, value):
    refused(set_instrument(**{key: value}), "smu1", key)


@pytest.mark.parametrize(
    "mutate, words",
    [
        (lambda d: d.update(extra=1), ("extra", "instruments", "roles")),
        (set_instrument(color="red"), ("smu1", "color", "plugin", "limits")),
    ],
)
def test_unknown_keys(mutate, words):
    refused(mutate, *words)


def test_instrument_must_be_a_table():
    refused(lambda d: d["instruments"].update(smu1="x"), "smu1")


def test_instruments_must_be_a_table():
    refused(lambda d: d.update(instruments=[1]), "instruments")


def test_roles_must_be_a_table():
    refused(lambda d: d.update(roles=["a"]), "roles")


@pytest.mark.parametrize("key", ["check_every", "call_timeout", "connect_timeout"])
@pytest.mark.parametrize(
    "value", ["5", True, None, float("nan"), float("inf"), -float("inf"), [1]]
)
def test_times_must_be_finite_numbers(key, value):
    refused(set_instrument(**{key: value}), "smu1", key)


@pytest.mark.parametrize("key", ["call_timeout", "connect_timeout"])
@pytest.mark.parametrize("value", [0, 0.0, -1, -0.5])
def test_timeouts_must_be_positive(key, value):
    refused(set_instrument(**{key: value}), "smu1", key)


def test_check_every_must_not_be_negative():
    refused(set_instrument(check_every=-1), "smu1", "check_every")


def test_check_every_zero_switches_it_off():
    data = instruments_of(check_every=0)
    assert parse(data).instruments["smu1"].check_every == 0.0


def test_times_are_stored_as_float():
    smu = parse(
        instruments_of(check_every=1, call_timeout=2, connect_timeout=3)
    ).instruments["smu1"]
    for value in (smu.check_every, smu.call_timeout, smu.connect_timeout):
        assert isinstance(value, float)


def set_limit(name, value):
    def mutate(data):
        data["instruments"]["smu1"]["limits"][name] = value

    return mutate


def set_channel_limit(name, value):
    def mutate(data):
        data["instruments"]["smu1"]["limits"]["a"][name] = value

    return mutate


@pytest.mark.parametrize(
    "value", ["1", True, None, float("nan"), float("inf"), -1, -0.1, [1]]
)
def test_limit_values_instrument_wide(value):
    refused(set_limit("max_voltage", value), "smu1", "limits", "max_voltage")


@pytest.mark.parametrize(
    "value", ["1", True, None, float("nan"), float("inf"), -1, -0.1, [1]]
)
def test_limit_values_per_channel(value):
    refused(set_channel_limit("max_voltage", value), "smu1", "a", "max_voltage")


@pytest.mark.parametrize("value", [0, 0.0])
def test_max_step_must_be_positive_instrument_wide(value):
    refused(set_limit("max_step", value), "smu1", "max_step")


@pytest.mark.parametrize("value", [0, 0.0])
def test_max_step_must_be_positive_per_channel(value):
    refused(set_channel_limit("max_step", value), "smu1", "a", "max_step")


def test_limit_names_are_not_checked():
    smu = parse(instruments_of(limits={"anything": 3})).instruments["smu1"]
    assert smu.limits == {"anything": 3.0}


def test_channel_limits_nested_deeper_refused():
    refused(
        lambda d: d["instruments"]["smu1"]["limits"]["a"].update(deep={"x": 1}),
        "smu1",
        "a",
        "deep",
    )


def test_limits_must_be_a_table():
    refused(set_instrument(limits=3), "smu1", "limits")


@pytest.mark.parametrize("value", [3, None, ["smu1"], True, ""])
def test_role_must_be_text(value):
    refused(lambda d: d["roles"].update(gate=value), "gate")


@pytest.mark.parametrize("value", ["smu1:", ":a", ":", ""])
def test_role_parts_must_not_be_empty(value):
    refused(lambda d: d["roles"].update(gate=value), "gate")


def test_role_names_unknown_instrument():
    refused(lambda d: d["roles"].update(gate="nope:a"), "gate", "nope")


def test_role_whole_instrument_unknown():
    refused(lambda d: d["roles"].update(gate="nope"), "gate", "nope")


def test_role_splits_at_first_colon():
    data = instruments_of()
    data["roles"] = {"gate": "smu1:ch:1"}
    assert parse(data).roles == {"gate": ("smu1", "ch:1")}


def test_limits_for_returns_a_new_dict():
    smu = parse(example()).instruments["smu1"]
    got = smu.limits_for("a")
    got["max_voltage"] = 0.0
    smu.limits_for(None).clear()
    assert smu.limits_for("a") == {"max_voltage": 25.0, "max_step": 0.5}
    assert smu.limits == {"max_voltage": 25.0, "max_step": 1.0}


def test_limit_zero_is_allowed():
    data = instruments_of(limits={"max_voltage": 0, "a": {"max_voltage": 0}})
    smu = parse(data).instruments["smu1"]
    assert smu.limits == {"max_voltage": 0.0}
    assert smu.limits_for("a") == {"max_voltage": 0.0}


def test_switches_round_trip_and_default(tmp_path: Path):
    from nanoapp_core.instrument_files import load_instruments, save_instruments

    head = 'format = 2\n[instruments.smu1]\nplugin = "d"\naddress = "x"\n'
    path = tmp_path / "instruments.toml"
    path.write_text(
        head + "switches = { a = { output_check = true }, b = { x = false } }\n",
        encoding="utf-8",
    )
    item = load_instruments(path)["smu1"]
    assert item.switches["a"] == {"output_check": True}
    assert "c" not in item.switches  # a missing name means its default
    save_instruments(path, {"smu1": item})
    assert load_instruments(path)["smu1"].switches == item.switches
    for bad in ("{ a = { x = 1 } }", "{ a = true }", '"no"'):
        path.write_text(head + f"switches = {bad}\n", encoding="utf-8")
        with pytest.raises(InstrumentsError, match="switches"):
            load_instruments(path)
