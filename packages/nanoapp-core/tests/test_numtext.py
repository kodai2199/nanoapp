"""One rule for the numbers a user types, pinned: the live bench and the experiments use it."""

from __future__ import annotations

import math

import pytest
from nanoapp_core.live import limits
from nanoapp_core.numtext import parse_number

# the text, and the number it is (None: refused)
ACCEPTED = [
    ("25", 25.0),
    ("+5", 5.0),
    ("-5", -5.0),
    ("1e-3", 0.001),
    ("1E3", 1000.0),
    (" 0,01 ", 0.01),
    ("0,5", 0.5),
    ("0.5", 0.5),
    (".5", 0.5),
    ("5.", 5.0),
    (",5", 0.5),
    ("1,0", 1.0),
    ("1,000", 1.0),  # the comma is a decimal separator, never a thousands one
    (" 1", 1.0),
    ("1 ", 1.0),
    ("\t7\n", 7.0),
    ("-0", 0.0),
    ("0", 0.0),
    ("-0.0", 0.0),
    ("1e+2", 100.0),
    ("1.5e-2", 0.015),
    ("1,5e1", 15.0),
    ("1.", 1.0),
    ("1e-400", 0.0),
]
REFUSED = [
    "1,0,0",
    "1.0.0",
    "1_0",
    "1 000",
    "1 0",
    "",
    " ",
    "abc",
    "1e",
    "e5",
    "--1",
    "+-1",
    "0x10",
    "1e400",
    "-1e400",
    "inf",
    "-inf",
    "Infinity",
    "+nan",
    "nan",
    "NaN",
    "+",
    "-",
    ".",
    ",",
    "12abc",
    # digits of other scripts are not digits here
    "١٢",
    "٣.٥",
    "٣",
    "१२",
    "１２",  # full-width
    "1e٣",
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
def test_the_live_bench_uses_it_and_says_why_not(text, code) -> None:
    with pytest.raises(limits._Invalid) as caught:
        limits._typed(text)
    assert caught.value.args[0] == code
    assert not hasattr(limits, "_parse_number")  # the one copy is `numtext`'s


def test_the_live_bench_reads_what_it_reads() -> None:
    assert limits._typed("0,5") == 0.5 and limits._typed("1,000") == 1.0
