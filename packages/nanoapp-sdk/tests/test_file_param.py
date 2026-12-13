"""M6.4 F7: a File parameter, its plain data, and the rules that accept a file."""

import base64
import hashlib
from dataclasses import replace

import pytest

from nanoapp_sdk import (
    DeclarationError,
    File,
    Param,
    ParameterError,
    experiment,
    testing,
)
from nanoapp_sdk.spec import ParamSpec
from nanoapp_sdk.values import fill_values


def check_value(spec, value):
    """What `fill_values` makes of one given value: the converted value, or the refusal."""
    return fill_values([spec], {spec.name: value})[spec.name]


SPEC = ParamSpec.from_data(
    {
        "name": "voltages",
        "type": "file",
        "suffixes": [".csv"],
        "max_kb": 512,
    }
)


def test_a_file_parameter_is_plain_data_without_a_default():
    spec = (
        Param(suffixes=(".csv", ".txt"), max_kb=8, label="Voltages", help="One per row")
        .describe("voltages", File)
        .to_data()
    )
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
    spec = (
        Param(suffixes=(".csv",), group="Pulses", when=("mode", "file"))
        .describe("v", File)
        .to_data()
    )
    assert list(spec)[-2:] == ["group", "when"]
    assert spec["max_kb"] == 512


def test_a_file_parameter_has_no_default():
    with pytest.raises(DeclarationError) as caught:
        Param("a.csv", suffixes=(".csv",)).describe("voltages", File).to_data()
    assert (
        "argument 'voltages': a File parameter has no default; write Param(suffixes="
        in str(caught.value)
    )


def test_another_type_needs_a_default():
    with pytest.raises(DeclarationError, match="argument 'x': needs a default"):
        Param(unit="V").describe("x", float).to_data()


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
        Param(**kwargs).describe("v", File).to_data()
    assert word in str(caught.value)


def test_suffixes_and_max_kb_are_for_files_only():
    with pytest.raises(DeclarationError, match="suffixes"):
        Param(1.0, suffixes=(".csv",)).describe("x", float).to_data()
    with pytest.raises(DeclarationError, match="max_kb"):
        Param(1.0, max_kb=3).describe("x", float).to_data()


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
    spec = replace(SPEC, suffixes=(".csv", ".tsv"))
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
        fill_values([SPEC], None)
    got = fill_values([SPEC], {"voltages": File("v.csv", b"1")})
    assert isinstance(got["voltages"], File)


def test_a_file_parameter_in_an_experiment_declaration():
    @experiment(name="Pulses", columns={"v": "V"})
    def pulses(run, voltages: File = Param(suffixes=(".csv",), label="Voltages")):
        run.emit(v=float(voltages.text.split()[0]))

    assert pulses.__nanoapp__.spec.parameters[0].type == "file"
    with pytest.raises(ParameterError, match="needs a file"):
        testing.start(pulses).wait()


# Review fixes ---------------------------------------------------------------


def test_an_oversized_base64_payload_is_refused_from_its_length_before_decoding(
    monkeypatch,
):
    def never(*args, **kwargs):
        raise AssertionError("decoded an oversized payload")

    monkeypatch.setattr(base64, "b64decode", never)
    payload = base64.b64encode(b"x" * (512 * 1024 + 100)).decode()
    with pytest.raises(
        ParameterError, match=r"parameter 'voltages' is .*; the largest"
    ):
        check_value(SPEC, {"name": "v.csv", "data": payload})


def test_the_oversized_payload_message_is_the_one_of_the_decoded_check():
    data = b"x" * (512 * 1024 + 100)
    payload = base64.b64encode(data).decode()
    with pytest.raises(ParameterError) as early:
        check_value(SPEC, {"name": "v.csv", "data": payload})
    with pytest.raises(ParameterError) as late:
        check_value(SPEC, File("v.csv", data))
    assert str(early.value) == str(late.value)


def test_a_payload_just_inside_the_limit_is_accepted_with_or_without_padding():
    for size in (512 * 1024, 512 * 1024 - 1, 512 * 1024 - 2):
        payload = base64.b64encode(b"x" * size).decode()
        assert check_value(SPEC, {"name": "v.csv", "data": payload}).size == size


@pytest.mark.parametrize(
    "name",
    [
        "a/b.csv",
        "../x.csv",
        "..\\x.csv",
        "C:\\w\\x.csv",
        "c:x.csv",
        "a\nb.csv",
        "a\x00b.csv",
        "a\tb.csv",
        ".csv",
        "..",
    ],
)
def test_a_file_name_that_is_a_path_or_has_no_stem_is_refused(name):
    data = base64.b64encode(b"1\n").decode()
    with pytest.raises(ParameterError, match="parameter 'voltages'.*file name"):
        check_value(SPEC, {"name": name, "data": data})
    with pytest.raises(ParameterError, match="file name"):
        File(name, b"1\n")


def test_a_plain_name_with_dots_or_capitals_is_accepted():
    assert File("x.CSV", b"1").name == "x.CSV"
    assert check_value(SPEC, File("x.CSV", b"1")).name == "x.CSV"
    assert File("a.b.csv", b"1").name == "a.b.csv"
    assert File(".hidden.csv", b"1").name == ".hidden.csv"


def test_an_empty_file_is_accepted_when_the_name_fits():
    assert check_value(SPEC, File("v.csv", b"")).size == 0
    assert check_value(SPEC, {"name": "v.csv", "data": ""}).size == 0


def test_the_size_message_never_shows_two_numbers_that_read_the_same():
    spec = replace(SPEC, max_kb=1)
    with pytest.raises(ParameterError) as caught:
        check_value(spec, File("v.csv", b"x" * 1034))
    message = str(caught.value)
    assert "1034 bytes" in message and "1024 bytes" in message
    assert "1.0 kB" not in message
    assert "1 kB is 1024 bytes" in message
    with pytest.raises(ParameterError, match=r"is 1048586 bytes"):
        check_value(
            replace(SPEC, max_kb=1024), File("v.csv", b"x" * (1024 * 1024 + 10))
        )
    with pytest.raises(ParameterError, match=r"is 1\.1 MB; the largest is 1000 kB"):
        check_value(replace(SPEC, max_kb=1000), File("v.csv", b"x" * (1100 * 1024)))


def test_a_sha256_is_compared_in_any_case():
    digest = hashlib.sha256(b"1\n").hexdigest().upper()
    got = check_value(SPEC, {"name": "v.csv", "data": b"1\n", "sha256": digest})
    assert got.data == b"1\n"


@pytest.mark.parametrize("digest", [123, b"abc", ["0" * 64], True])
def test_a_sha256_that_is_not_text_says_what_it_must_be(digest):
    with pytest.raises(ParameterError, match=r"parameter 'voltages'.*64 hex digits"):
        check_value(SPEC, {"name": "v.csv", "data": b"1\n", "sha256": digest})
