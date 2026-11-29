"""One rule for numbers a person types, and it is the same as the live bench's."""

from __future__ import annotations

import math

import pytest
from nanoapp_core import live
from nanoapp_core.numtext import parse_number

TABLE = [
    "25",
    "+5",
    "-5",
    "1e-3",
    "1E3",
    " 0,01 ",
    "0.5",
    ".5",
    "5.",
    ",5",
    "1,0",
    "1,000",
    "1,0,0",
    "1.0.0",
    "1_0",
    "1 000",
    "1 0",
    "",
    " ",
    "  ",
    "abc",
    "1e",
    "e5",
    "--1",
    "+-1",
    "0x10",
    "1e400",
    "-1e400",
    "1e-400",
    "inf",
    "-inf",
    "Infinity",
    "+nan",
    "nan",
    "NaN",
    "١٢",
    "٣.٥",
    " 1",
    "1 ",
    "\t7\n",
    "-0",
    "0",
    "-0.0",
    "1e+2",
    "1.5e-2",
    "1,5e1",
    "1.",
    "+",
    "-",
    ".",
    ",",
    "12abc",
    "٣",
    5,
    5.0,
    None,
    b"5",
    ["5"],
    True,
]


def live_answer(text):
    try:
        return live._parse_number(text)
    except live._Invalid:
        return None


@pytest.mark.parametrize("text", TABLE, ids=repr)
def test_it_answers_as_the_live_bench_does(text) -> None:
    mine, theirs = parse_number(text), live_answer(text)
    assert mine == theirs
    assert type(mine) is type(theirs)
    if mine is not None:
        assert math.copysign(1, mine) == math.copysign(1, theirs)  # no -0


def test_what_it_reads_and_what_it_refuses() -> None:
    assert parse_number("0,5") == 0.5
    assert parse_number(" 1e-3 ") == 0.001
    assert parse_number("-0") == 0.0 and math.copysign(1, parse_number("-0")) == 1
    for refused in ["1_0", "1 000", "1,0,0", "inf", "nan", "", "1e400", None, 5]:
        assert parse_number(refused) is None
