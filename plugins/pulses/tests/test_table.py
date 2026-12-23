"""The pulse file's reader: what it detects, what it refuses, and what it keeps."""

import io
import math

import pytest
from nanoapp_sdk import File

from pulses.table import TableError, _words, describe, read_table

pa = pytest.importorskip("pyarrow")


def csv(text, name="pulses.csv"):
    return File(name, text.encode())


def arrow(columns, kind):
    """A Feather or Parquet file holding `columns` (name -> values)."""
    table = pa.table(columns)
    out = io.BytesIO()
    if kind == "feather":
        import pyarrow.feather as feather

        feather.write_feather(table, out)
        return File("pulses.feather", out.getvalue())
    import pyarrow.parquet as parquet

    parquet.write_table(table, out)
    return File("pulses.parquet", out.getvalue())


# ---- detection --------------------------------------------------------------


def test_header_detected_when_the_first_row_is_not_all_numbers():
    table = read_table(csv("vg,ids\n1,2\n3,4\n"))
    assert table.header is True
    assert table.number_columns == ["vg", "ids"]
    assert table.values("vg") == [1.0, 3.0]


def test_no_header_when_the_first_row_is_all_numbers():
    table = read_table(csv("1,2\n3,4\n"))
    assert table.header is False
    assert table.values(table.number_columns[0]) == [1.0, 3.0]
    assert table.values(table.number_columns[1]) == [2.0, 4.0]


@pytest.mark.parametrize(
    ("text", "delimiter"),
    [("a,b\n1,2\n3,4\n", ","), ("a;b\n1;2\n3;4\n", ";"), ("a\tb\n1\t2\n3\t4\n", "\t")],
)
def test_delimiter_detected(text, delimiter):
    table = read_table(csv(text))
    assert table.delimiter == delimiter
    assert table.values("b") == [2.0, 4.0]


def test_decimal_comma_detected_with_a_semicolon():
    table = read_table(csv("v;w\n0,5;1\n-1,25;2\n"))
    assert (table.delimiter, table.decimal) == (";", ",")
    assert table.values("v") == [0.5, -1.25]


def test_decimal_point_when_the_delimiter_is_a_comma():
    table = read_table(csv("v,w\n0.5,1\n"))
    assert (table.delimiter, table.decimal) == (",", ".")


def test_decimal_point_when_no_value_holds_a_comma():
    assert read_table(csv("v;w\n0.5;1\n")).decimal == "."


def test_semicolons_with_decimal_commas_beat_commas():
    # split on commas this is 3 fields everywhere too; only the semicolons give numbers
    table = read_table(csv("1,5;2,5\n3,5;4,5\n"))
    assert (table.delimiter, table.decimal, table.header) == (";", ",", False)


def test_settings_given_are_used_not_guessed():
    table = read_table(csv("v;w\n1,5;2\n"), header=True, delimiter=";", decimal=",")
    assert table.values("v") == [1.5]
    first = read_table(csv("1;2\n3;4\n"), header=True, delimiter=";", decimal=".")
    assert first.header is True
    assert first.number_columns == ["1", "2"]
    assert first.values("1") == [3.0]


def test_the_same_mark_for_delimiter_and_decimal_is_refused():
    with pytest.raises(TableError):
        read_table(csv("v,w\n1,2\n"), delimiter=",", decimal=",")


def test_a_byte_order_mark_and_a_final_blank_line_are_harmless():
    table = read_table(File("p.csv", b"\xef\xbb\xbfvg\n1\n2\n\n"))
    assert table.values("vg") == [1.0, 2.0]


@pytest.mark.parametrize("name", ["p.txt", "p.tsv", "p.CSV"])
def test_csv_suffixes(name):
    assert read_table(csv("v\n1\n", name)).format == "csv"


def test_text_columns_are_not_number_columns():
    table = read_table(csv("sample,vg,note\nA,1,x\nB,2,y\n"))
    assert table.number_columns == ["vg"]


@pytest.mark.parametrize(
    ("text", "pulsed", "expected"),
    [
        ("a,b\n1,2\n", "gate", "a"),  # nothing named: the first number column
        ("t,vg,vds\n1,2,3\n", "gate", "vg"),
        ("t,vg,vds\n1,2,3\n", "drain", "vds"),
        ("t,V_G,Bias\n1,2,3\n", "gate", "V_G"),
        ("t,V_G,Bias\n1,2,3\n", "drain", "Bias"),
        ("t,Gate,Drain\n1,2,3\n", "gate", "Gate"),
        ("t,Gate,Drain\n1,2,3\n", "drain", "Drain"),
        ("t,Vds (V)\n1,2\n", "drain", "Vds (V)"),
        ("t,vds\n1,2\n", "gate", "t"),  # no gate-like name: the first number column
        ("only\n1\n", "drain", "only"),  # a single number column
        ("name,vg\nx,1\n", "drain", "vg"),  # the only number column wins
    ],
)
def test_pick_rule(text, pulsed, expected):
    assert read_table(csv(text)).pick(pulsed) == expected


# ---- formats ----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["feather", "parquet"])
def test_each_format_gives_the_same_values(kind):
    columns = {"t": [0.0, 1.0, 2.0], "vg": [0.0, 5.0, 0.0], "label": ["a", "b", "c"]}
    table = read_table(arrow(columns, kind))
    reference = read_table(csv("t,vg,label\n0,0,a\n1,5,b\n2,0,c\n"))
    assert table.format == kind
    assert table.number_columns == reference.number_columns == ["t", "vg"]
    assert table.pick("gate") == "vg"
    assert table.values("vg") == reference.values("vg") == [0.0, 5.0, 0.0]


@pytest.mark.parametrize("name", ["p.arrow", "p.feather"])
def test_arrow_suffix_is_feather(name):
    file = arrow({"vg": [1.0]}, "feather")
    assert read_table(File(name, file.data)).format == "feather"


def test_integer_columns_are_number_columns():
    assert read_table(arrow({"vg": [1, 2, 3]}, "parquet")).values("vg") == [
        1.0,
        2.0,
        3.0,
    ]


def test_csv_never_imports_pyarrow(monkeypatch):
    import builtins

    real = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name.split(".")[0] == "pyarrow":
            raise AssertionError("a CSV imported pyarrow")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    assert read_table(csv("v\n1\n")).values("v") == [1.0]


# ---- order and repeats ------------------------------------------------------


def test_every_row_is_kept_in_order_with_repeats():
    values = [0, 5, 5, 0, 5, -5, -5, 0, 0]
    text = "vg\n" + "".join(f"{v}\n" for v in values)
    assert read_table(csv(text)).values("vg") == [float(v) for v in values]
    assert read_table(arrow({"vg": [float(v) for v in values]}, "parquet")).values(
        "vg"
    ) == [float(v) for v in values]


# ---- refusals ---------------------------------------------------------------


def test_non_numeric_value_names_the_row_and_the_value():
    lines = ["1"] * 40 + ["1,2x"] + ["1"] * 5
    table = read_table(
        csv("vg\n" + "\n".join(lines) + "\n", "pulses.csv"),
        header=True,
        delimiter=";",
        decimal=",",
    )
    with pytest.raises(TableError) as refused:
        table.values("vg")
    assert (
        str(refused.value)
        == "pulses.csv, row 41: '1,2x' is not a number. No row was skipped."
    )


def test_the_refusal_in_italian():
    table = read_table(csv("vg\n1\nabc\n"))
    with pytest.raises(TableError) as refused:
        table.values("vg")
    assert (
        refused.value.say("it")
        == "pulses.csv, riga 2: 'abc' non è un numero. Nessuna riga è stata saltata."
    )


def test_missing_value_names_the_row():
    table = read_table(csv("a;b\n1;2\n;3\n4;5\n"))
    with pytest.raises(TableError, match=r"row 2: .*missing"):
        table.values("a")


@pytest.mark.parametrize("mark", [",", ";", "\t"])
def test_ragged_file_is_refused_with_its_first_bad_row(mark):
    with pytest.raises(TableError, match=r"row 2: 1 fields against 2 in the first row"):
        read_table(csv(f"a{mark}b\n1{mark}2\n3\n"), delimiter=mark)
    with pytest.raises(TableError, match=r"row 3: 3 fields against 2"):
        read_table(
            csv("1,2\n3,4\n5,6,7\n".replace(",", mark)), header=False, delimiter=mark
        )


@pytest.mark.parametrize("word", ["inf", "-inf", "nan", "Infinity"])
def test_infinite_value_is_refused(word):
    table = read_table(csv(f"vg\n1\n{word}\n3\n"))
    with pytest.raises(TableError, match=rf"row 2: '{word}' is not finite"):
        table.values("vg")


def test_python_only_number_spellings_are_not_numbers():
    table = read_table(csv("vg\n1\n1_0\n"))
    with pytest.raises(TableError, match="row 2: '1_0' is not a number"):
        table.values("vg")


@pytest.mark.parametrize("kind", ["feather", "parquet"])
def test_empty_cell_is_refused_like_a_missing_csv_value(kind):
    table = read_table(arrow({"vg": [1.0, None, 3.0]}, kind))
    with pytest.raises(TableError, match=r"pulses\.\w+, row 2: .*missing"):
        table.values("vg")


def test_infinite_parquet_value_is_refused():
    table = read_table(arrow({"vg": [1.0, math.inf]}, "parquet"))
    with pytest.raises(TableError, match="row 2: 'inf' is not finite"):
        table.values("vg")


@pytest.mark.parametrize("kind", ["feather", "parquet"])
def test_no_number_column(kind):
    with pytest.raises(TableError) as refused:
        read_table(arrow({"label": ["a", "b"]}, kind))
    assert str(refused.value) == f"pulses.{kind} has no column of numbers"
    assert refused.value.say("it") == f"pulses.{kind} non ha colonne di numeri"


@pytest.mark.parametrize("text", ["", "name\nx\ny\n", "vg\n"])
def test_csv_without_a_number_column(text):
    with pytest.raises(TableError, match="has no column of numbers"):
        read_table(csv(text))


def test_file_over_10_mb():
    big = csv("vg\n" + "1\n" * (6 * 1024 * 1024))
    with pytest.raises(TableError) as refused:
        read_table(big)
    assert str(refused.value) == "pulses.csv is 12 MB; the largest file is 10 MB"


def test_unknown_suffix_and_unknown_column_and_bad_bytes():
    with pytest.raises(TableError):
        read_table(File("pulses.xlsx", b"x"))
    with pytest.raises(TableError):
        read_table(csv("vg\n1\n")).values("nope")
    with pytest.raises(TableError):
        read_table(File("p.csv", b"\xff\xfe\x00"))
    with pytest.raises(TableError):
        read_table(File("p.parquet", b"not parquet"))


# ---- the preview line -------------------------------------------------------


def test_describe_csv_in_both_languages():
    text = "t;V_g;ids\n0;0;1\n1;5;1\n2;0;1\n3;5;1\n4;0;1\n5;-5;1\n6;0;1\n"
    table = read_table(csv(text))
    assert describe(table, "V_g") == (
        "Read as a CSV: semicolons, decimal points, a header row. "
        "Column V_g (2 of 3), 7 values, −5 to 5 V; first: 0, 5, 0, 5, 0, −5, …"
    )
    assert describe(table, "V_g", "it") == (
        "Letto come CSV: punti e virgola, punti decimali, una riga di intestazione. "
        "Colonna V_g (2 di 3), 7 valori, da −5 a 5 V; primi: 0, 5, 0, 5, 0, −5, …"
    )


def test_describe_the_example_of_the_spec():
    values = [0, 5, 0, 5, 0, -5] + [0] * 194
    text = "t;V_g;ids\n" + "".join(f"{i};{v},0;1\n" for i, v in enumerate(values))
    table = read_table(csv(text))
    assert describe(table, "V_g") == (
        "Read as a CSV: semicolons, decimal commas, a header row. "
        "Column V_g (2 of 3), 200 values, \u22125 to 5 V; first: 0, 5, 0, 5, 0, \u22125, \u2026"
    )


def test_describe_short_file_has_no_ellipsis_and_tabs_and_no_header():
    table = read_table(csv("0.25\t1\n0.5\t2\n"))
    assert describe(table, "1") == (
        "Read as a CSV: tabs, decimal points, no header row. Column 1 (1 of 2), 2 values, 0.25 to 0.5 V; first: 0.25, 0.5"
    )


def test_describe_parquet_and_italian_keeps_the_decimal_point():
    table = read_table(arrow({"vg": [0.5, 1.5]}, "parquet"))
    assert (
        describe(table, "vg")
        == "Read as Parquet. Column vg (1 of 1), 2 values, 0.5 to 1.5 V; first: 0.5, 1.5"
    )
    assert (
        describe(table, "vg", "it")
        == "Letto come Parquet. Colonna vg (1 di 1), 2 valori, da 0.5 a 1.5 V; primi: 0.5, 1.5"
    )


def test_one_column_with_decimal_commas_is_not_read_as_two_columns():
    table = read_table(csv("vg\n0,5\n1,5\n"))
    assert (table.delimiter, table.decimal, table.header) == (";", ",", True)
    assert table.number_columns == ["vg"]
    assert table.values("vg") == [0.5, 1.5]


def test_the_delimiter_giving_most_fields_wins_among_even_ones():
    table = read_table(csv("a,b,c\n1,2,3\n4,5,6\n"))
    assert table.delimiter == "," and len(table.number_columns) == 3


@pytest.mark.parametrize("kind", ["feather", "parquet"])
def test_an_empty_arrow_column_is_refused_at_read(kind):
    with pytest.raises(TableError, match=r"pulses\.\w+: column vg has no values"):
        read_table(arrow({"vg": pa.array([], pa.float64())}, kind))


@pytest.mark.parametrize("text", ["1,2,\n3,4,\n", "1,\n3,4\n"])
def test_a_first_row_with_an_empty_cell_is_not_a_header(text):
    table = read_table(csv(text))
    assert table.header is False
    assert table.values("1")[0] == 1.0


def test_a_column_by_number_counts_number_columns_only():
    table = read_table(csv("name;vg;vds\nx;1;2\ny;3;4\n"))
    assert table.resolve("2") == "vds"
    assert table.values("1") == [1.0, 3.0]
    with pytest.raises(TableError, match="has no column '3'"):
        table.resolve("3")


def test_the_last_column_values_are_kept():
    table = read_table(csv("vg;vds\n1;2\n"))
    assert table.values("vg") is table.values("vg")


# ---- the first row decides (R2) ---------------------------------------------

# text -> (header, delimiter, decimal, {column: values}); a column that is a message is
# refused when its values are asked, a string for the file is refused at read.
_PROBES = {
    "1,5;2,5": (False, ";", ",", {"1": [1.5], "2": [2.5]}),
    "0,5;1,5": (False, ";", ",", {"1": [0.5], "2": [1.5]}),
    "vg;vds\n1.5;2,5": (True, ";", ",", {"vg": [1.5], "vds": [2.5]}),
    "Gate voltage, V\n0,5\n1,5": (
        True,
        ",",
        ".",
        {"Gate voltage": [0, 1], "V": [5, 5]},
    ),  # fmt: skip
    "vg\n0,5\n1,5": (True, ";", ",", {"vg": [0.5, 1.5]}),
    "vg\r\n0,5\r\n1,5\r\n": (True, ";", ",", {"vg": [0.5, 1.5]}),
    "﻿vg\n0,5\n1,5": (True, ";", ",", {"vg": [0.5, 1.5]}),
    "0,5\n1,5\n2\n": (False, ";", ",", {"1": [0.5, 1.5, 2]}),
    "1,2\n3,4\n5\n": (False, ";", ",", {"1": [1.2, 3.4, 5]}),
    "0,5\n1,5\n": (False, ",", ".", {"1": [0, 1], "2": [5, 5]}),
    "0,5\n": (False, ",", ".", {"1": [0], "2": [5]}),
    "0.5,1.5": (False, ",", ".", {"1": [0.5], "2": [1.5]}),
    "vg,vds\n1,2\n3,\n5,6\n": (
        True,
        ",",
        ".",
        {"vg": [1, 3, 5], "vds": "row 2: the value is missing"},
    ),  # fmt: skip
    "1,2\n3,\n": (
        False,
        ",",
        ".",
        {"1": [1, 3], "2": "row 2: the value is missing"},
    ),  # fmt: skip
    "1,\n3,4\n": (
        False,
        ",",
        ".",
        {"1": [1, 3], "2": "row 1: the value is missing"},
    ),  # fmt: skip
    "vg;vds\n1;2\n3;4\n5\n": "row 3: 1 fields against 2",
    "vg,vds\n1,2\n3,4\n5\n": "row 3: 1 fields against 2",
    "vg,vds\n1.5,2\n3,4\n5\n": "row 3: 1 fields against 2",
    "vg\tvds\n1\t2\n3\t4\n5\n": "row 3: 1 fields against 2",
    "vg,vds\n1,2\n3\n": "row 2: 1 fields against 2",
    "vg,vds\n1,2,3\n": "row 1: 3 fields against 2",
    "a,b,c\n1,2,3\n4,5\n6,7,8\n": "row 2: 2 fields against 3",
    "vg;vds\n1,5;2\n3,5\n": "row 2: 1 fields against 2",
    "1;2\n" * 1500 + "7\n": "row 1501: 1 fields against 2",
    "vg\tvds\n0,5\t1,5": (True, "\t", ",", {"vg": [0.5], "vds": [1.5]}),
    "0,5\t1,5": (False, "\t", ",", {"1": [0.5], "2": [1.5]}),
    'vg;vds\n"1,5";2': (True, ";", ",", {"vg": [1.5], "vds": [2]}),
    "V,g;I\n1;2": (True, ";", ".", {"V,g": [1], "I": [2]}),
    "vg,vds,\n1,2,\n": (True, ",", ".", {"vg": [1], "vds": [2]}),
    "vg,vds\n": "has no column of numbers",
    "vg\n1\n\n2\n": (True, ";", ".", {"vg": "row 2: the value is missing"}),
    "\n\nvg\n1\n": (True, ";", ".", {"vg": [1]}),
    "vg\n3,\n": "has no column of numbers",  # '3,' is not a number
    "a;b,c\n1,2\n": "row 1: 1 fields against 2",
}


@pytest.mark.parametrize("text", _PROBES)
def test_the_first_row_decides_the_reading(text):
    want = _PROBES[text]
    if isinstance(want, str):
        with pytest.raises(TableError, match=want):
            read_table(csv(text)).values("vg")
        return
    header, delimiter, decimal, columns = want
    table = read_table(csv(text))
    assert (table.header, table.delimiter, table.decimal) == (
        header,
        delimiter,
        decimal,
    )
    for name, values in columns.items():
        if isinstance(values, str):
            with pytest.raises(TableError, match=values):
                table.values(name)
        else:
            assert table.values(name) == values


def test_a_comma_file_with_a_header_and_the_wrong_row_count_names_the_row():
    with pytest.raises(TableError, match=r"row 2: 1 fields against 2"):
        read_table(csv("vg,vds\n1,2\n3\n"), delimiter=",")


def test_the_worst_ten_mb_file_costs_little_more_than_parsing_it():
    """The hook that reads it has a time limit: held against a calibration on the same
    machine, not against seconds. The reader costs 4 to 5.6 calibrations, by machine and
    Python (7 before the all-number pass)."""
    import time

    # headerless, one column of decimal commas, ending in an integer: two full splits
    body = "".join(
        f"{(i % 2001 - 1000) / 200:.4f}\n".replace(".", ",") for i in range(1_350_000)
    )
    file = csv(body + "7\n")
    assert 9 * 2**20 < file.size < 10 * 2**20

    def seconds(work):
        start = time.perf_counter()
        work()
        return time.perf_counter() - start

    def parse():
        [float(x.replace(",", ".")) for x in body.split()]

    calibrations, reads = [], []
    for _ in range(3):  # interleaved, the best of each: one stall does not count
        calibrations.append(seconds(parse))
        reads.append(seconds(lambda: read_table(file)))
    assert min(reads) < 6.5 * min(calibrations)
    assert read_table(file).values("1")[-1] == 7


def test_every_refusal_has_the_fields_its_word_needs():
    import re

    words = _words()
    refusals = {
        "too_large": csv("a\n" + "1\n" * (6 * 2**20)),
        "no_numbers": csv("vg,vds\n"),
        "not_csv": csv("vg\r1\r"),
        "ragged": csv("a,b\n1\n"),
        "bad_suffix": File("a.xyz", b""),
        "not_text": File("a.csv", b"\xff\xfe\x00"),
    }
    for key, file in refusals.items():
        with pytest.raises(TableError) as error:
            read_table(file)
        assert error.value.key == key
        for lang in ("en", "it"):
            need = set(re.findall(r"{(\w+)}", words[lang][key]))
            assert need <= set(error.value.fields), (key, lang)
            error.value.say(lang)
    table = read_table(csv("vg\n1\nx\n\n"))
    for call in (lambda: table.values("zz"), lambda: table.values("vg")):
        with pytest.raises(TableError) as error:
            call()
        for lang in ("en", "it"):
            error.value.say(lang)


@pytest.mark.parametrize("mark", [".", ","])
def test_a_whole_column_is_read_at_once_only_as_cell_by_cell_would(mark):
    from pulses.table import _floats, _is_number

    cells = [
        "1", "-1.5", "+.5", "5.", " 2e-3 ", "1e999", "1,5", "5,", "5,e3", ",5",
        "1.000,5", "1,2,3", "1_000", "inf", "nan", "\u0661", "1 2", "", ".", "e5",
        "0x1", "--1", "a",
    ]  # fmt: skip
    for cell in cells:
        found = _floats([cell, "1"], mark)
        if found is not None:
            assert _is_number(cell, mark), cell
            assert found[0] == float(cell.replace(",", ".")), cell
    assert _floats(["1", None], mark) is None
