"""One rule for the numbers a user types, pinned: the live instruments and the experiments use it."""

from __future__ import annotations

import math

import pytest
from nanoapp_core.live import limits
from nanoapp_sdk.values import parse_number

# the text, and the number it is (None: refused)
ACCEPTED = [
    ("25", 25.0),
    ("+5", 5.0),
    ("1E3", 1000.0),
    (" 0,01 ", 0.01),
    (".5", 0.5),
    ("5.", 5.0),
    (",5", 0.5),
    ("1,000", 1.0),  # the comma is a decimal separator, never a thousands one
    ("\t7\n", 7.0),
    ("-0", 0.0),
    ("-0.0", 0.0),
    ("1e+2", 100.0),
    ("1,5e1", 15.0),
    ("1e-400", 0.0),
]
REFUSED = [
    "1,0,0",
    "1.0.0",
    "1_0",
    "1 000",
    "",
    " ",
    "abc",
    "1e",
    "--1",
    "0x10",
    "1e400",
    "-1e400",
    "-inf",
    "Infinity",
    "NaN",
    "+",
    ".",
    "12abc",
    # digits of other scripts are not digits here
    "١٢",
    "१२",
    "１２",  # full-width
    "²",
    # not text
    5,
    5.0,
    None,
    b"5",
    ["5"],
    True,
]


@pytest.mark.parametrize("text, number", ACCEPTED, ids=[repr(t) for t, _ in ACCEPTED])
def test_it_reads_what_it_accepts(text, number) -> None:
    found = parse_number(text)
    assert found == number and type(found) is float
    assert math.copysign(1, found) == math.copysign(1, number)  # never -0


@pytest.mark.parametrize("text", REFUSED, ids=repr)
def test_it_refuses_everything_else(text) -> None:
    assert parse_number(text) is None


@pytest.mark.parametrize(
    "text, code",
    [
        ("abc", "not-a-number"),
        ("1_0", "not-a-number"),
        ("١٢", "not-a-number"),
        ("", "not-a-number"),
        (5, "not-a-number"),
        ("inf", "not-finite"),
        ("-Infinity", "not-finite"),
        ("nan", "not-finite"),
        ("1e999", "not-finite"),
    ],
    ids=repr,
)
def test_the_live_instruments_use_it_and_says_why_not(text, code) -> None:
    with pytest.raises(limits._Invalid) as caught:
        limits._typed(text)
    assert caught.value.args[0] == code
    assert not hasattr(limits, "_parse_number")  # the one copy is `numbers`'s


def test_the_live_instruments_read_what_it_reads() -> None:
    assert limits._typed("0,5") == 0.5 and limits._typed("1,000") == 1.0


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1 µA", 1e-6),
        ("1µA", 1e-6),
        ("1u", 1e-6),
        ("1 uA", 1e-6),
        ("1e-6", 1e-6),  # a plain number is in amps
        ("100 µA", 1e-4),  # exact, not 9.999999999999999e-05
        ("2,5 mA", 2.5e-3),
        ("5 A", 5.0),
        ("0.1", 0.1),
        ("10 nA", 1e-8),
    ],
)
def test_a_current_limit_takes_an_si_prefix_and_saves_amps(text, value) -> None:
    assert limits._parse_limit("current_limit", text, "A") == value


@pytest.mark.parametrize("text", ["5 V", "1 mm", "1 kA", "µ", "1 µ µA"])
def test_a_limit_refuses_the_wrong_unit_so_volts_never_become_amps(text) -> None:
    with pytest.raises(limits._Invalid):
        limits._parse_limit("current_limit", text, "A")


def test_a_limit_with_no_simple_unit_takes_the_plain_number_only() -> None:
    assert limits._parse_limit("max_rate", "2", "V/s") == 2.0
    with pytest.raises(limits._Invalid):
        limits._parse_limit("max_rate", "2 m", "V/s")
