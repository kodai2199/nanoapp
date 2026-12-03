"""M6.4 F7: a File parameter, its plain data, and the rules that accept a file."""

import base64
import hashlib

import pytest

from nanoapp_sdk import (
    DeclarationError,
    File,
    Param,
    ParameterError,
    experiment,
    testing,
)
from nanoapp_sdk.params import check_value, check_values

SPEC = {
    "name": "voltages",
    "type": "file",
    "suffixes": [".csv"],
    "max_kb": 512,
}


def test_a_file_parameter_is_plain_data_without_a_default():
    spec = Param(
        suffixes=(".csv", ".txt"), max_kb=8, label="Voltages", help="One per row"
    ).describe("voltages", File)
    assert spec == {
        "name": "voltages",
        "type": "file",
        "suffixes": [".csv", ".txt"],
        "max_kb": 8,
        "label": "Voltages",
        "help": "One per row",
    }
    assert list(spec) == ["name", "type", "suffixes", "max_kb", "label", "help"]


def test_group_and_when_follow_help():
    spec = Param(suffixes=(".csv",), group="Pulses", when=("mode", "file")).describe(
        "v", File
    )
    assert list(spec)[-2:] == ["group", "when"]
    assert spec["max_kb"] == 512


def test_a_file_parameter_has_no_default():
    with pytest.raises(DeclarationError) as caught:
        Param("a.csv", suffixes=(".csv",)).describe("voltages", File)
    assert (
        "argument 'voltages': a File parameter has no default; write Param(suffixes="
        in str(caught.value)
    )


def test_another_type_needs_a_default():
    with pytest.raises(DeclarationError, match="argument 'x': needs a default"):
        Param(unit="V").describe("x", float)


@pytest.mark.parametrize(
    ("kwargs", "word"),
    [
        ({}, "suffixes"),
        ({"suffixes": ()}, "suffixes"),
        ({"suffixes": ".csv"}, "suffixes"),
        ({"suffixes": ("csv",)}, "suffixes"),
        ({"suffixes": (".CSV",)}, "suffixes"),
        ({"suffixes": (".csv", ".csv")}, "suffixes"),
        ({"suffixes": (".csv",), "max_kb": 0}, "max_kb"),
        ({"suffixes": (".csv",), "max_kb": 1025}, "max_kb"),
        ({"suffixes": (".csv",), "max_kb": 1.5}, "max_kb"),
        ({"suffixes": (".csv",), "max_kb": True}, "max_kb"),
        ({"suffixes": (".csv",), "unit": "V"}, "unit"),
        ({"suffixes": (".csv",), "min": 0}, "min"),
        ({"suffixes": (".csv",), "choices": [1]}, "choices"),
    ],
)
def test_wrong_file_parameters_are_refused(kwargs, word):
    with pytest.raises(DeclarationError, match="argument 'v'") as caught:
        Param(**kwargs).describe("v", File)
    assert word in str(caught.value)


def test_suffixes_and_max_kb_are_for_files_only():
    with pytest.raises(DeclarationError, match="suffixes"):
        Param(1.0, suffixes=(".csv",)).describe("x", float)
    with pytest.raises(DeclarationError, match="max_kb"):
        Param(1.0, max_kb=3).describe("x", float)


def test_a_file_exposes_name_data_text_sha256_and_size():
    file = File("v.csv", "1,2\n".encode())
    assert (file.name, file.data, file.size) == ("v.csv", b"1,2\n", 4)
    assert file.text == "1,2\n"
    assert file.sha256 == hashlib.sha256(b"1,2\n").hexdigest()
    assert File("b.csv", b"\xef\xbb\xbfa").text == "a"


def test_text_that_is_not_utf8_is_a_parameter_error():
    with pytest.raises(ParameterError, match="file 'x.csv' is not UTF-8 text"):
        File("x.csv", b"\xff\xfe\x00").text


def test_a_file_is_accepted_as_a_file_or_as_a_dict():
    file = File("V.CSV", b"1\n")
    assert check_value(SPEC, file) == file
    data = base64.b64encode(b"1\n").decode()
    got = check_value(SPEC, {"name": "v.csv", "data": data})
    assert isinstance(got, File) and got.data == b"1\n" and got.name == "v.csv"
    got = check_value(SPEC, {"name": "v.csv", "data": b"1\n"})
    assert got.data == b"1\n"
    digest = hashlib.sha256(b"1\n").hexdigest()
    assert (
        check_value(SPEC, {"name": "v.csv", "data": b"1\n", "sha256": digest}).data
        == b"1\n"
    )


def test_a_wrong_suffix_is_refused():
    with pytest.raises(
        ParameterError,
        match=r"parameter 'voltages' must be a \.csv file; got notes\.txt",
    ):
        check_value(SPEC, File("notes.txt", b""))
    spec = {**SPEC, "suffixes": [".csv", ".tsv"]}
    with pytest.raises(ParameterError, match=r"\.csv or \.tsv file"):
        check_value(spec, File("a.txt", b""))


def test_a_file_above_max_kb_is_refused():
    big = File("v.csv", b"x" * (2 * 1024 * 1024 + 150_000))
    with pytest.raises(ParameterError, match=r"is 2\.1 MB; the largest is 512 kB"):
        check_value(SPEC, big)
    assert check_value(SPEC, File("v.csv", b"x" * 512 * 1024)).size == 512 * 1024
    with pytest.raises(ParameterError, match=r"is 512\.1 kB; the largest is 512 kB"):
        check_value(SPEC, File("v.csv", b"x" * (512 * 1024 + 100)))


def test_a_sha256_that_does_not_match_is_refused():
    with pytest.raises(ParameterError, match="sha256"):
        check_value(SPEC, {"name": "v.csv", "data": b"1\n", "sha256": "0" * 64})


@pytest.mark.parametrize(
    "value",
    [
        "v.csv",
        None,
        3,
        {"name": "v.csv"},
        {"data": b""},
        {"name": 3, "data": b""},
        {"name": "v.csv", "data": 5},
        {"name": "v.csv", "data": "not base64!!"},
    ],
)
def test_what_is_not_a_file_is_refused_naming_the_parameter(value):
    with pytest.raises(ParameterError, match="parameter 'voltages'"):
        check_value(SPEC, value)


def test_a_file_parameter_without_a_value_needs_a_file():
    with pytest.raises(ParameterError, match="parameter 'voltages' needs a file"):
        check_values([SPEC], None)
    got = check_values([SPEC], {"voltages": File("v.csv", b"1")})
    assert isinstance(got["voltages"], File)


def test_a_file_parameter_in_an_experiment_declaration():
    @experiment(name="Pulses", columns={"v": "V"})
    def pulses(run, voltages: File = Param(suffixes=(".csv",), label="Voltages")):
        run.emit(v=float(voltages.text.split()[0]))

    assert pulses.__nanoapp__.parameters[0]["type"] == "file"
    with pytest.raises(ParameterError, match="needs a file"):
        testing.run(pulses)
