"""The form's check: a parameter its `when` hides, and file names (M6.4 review fixes)."""

import hashlib
from dataclasses import replace

import pytest

from nanoapp_core import experiments
from tests.harness.entries import experiment_entry
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ParamSpec, When

CSV = b"0.0\n1.0\n"


def entry(*specs):
    return experiment_entry(*specs)


def file_value(name="v.csv", data=CSV):
    return {"name": name, "data": data, "sha256": hashlib.sha256(data).hexdigest()}


USE = ParamSpec.from_data(
    {"name": "use", "type": "str", "default": "fixed", "choices": ["fixed", "file"]}
)
LEVEL = ParamSpec.from_data(
    {
        "name": "level",
        "type": "float",
        "default": 0.1,
        "min": 0.0,
        "max": 1.0,
        "when": {"name": "use", "values": ["fixed"]},
    }
)
TABLE = ParamSpec.from_data(
    {
        "name": "table",
        "type": "file",
        "suffixes": [".csv"],
        "when": {"name": "use", "values": ["file"]},
    }
)


def test_a_hidden_number_is_neither_checked_nor_converted():
    converted, problems = experiments.check_parameters(
        entry(USE, LEVEL), {"use": "file", "level": 99.0}
    )
    assert problems == {} and converted == {"use": "file"}


def test_a_shown_number_is_still_checked():
    _, problems = experiments.check_parameters(
        entry(USE, LEVEL), {"use": "fixed", "level": 99.0}
    )
    assert problems == {"level": Problem("above-max", {"max": 1.0, "unit": ""})}


def test_the_condition_reads_the_default_of_the_other_parameter():
    converted, problems = experiments.check_parameters(entry(USE, LEVEL), {})
    assert problems == {} and converted == {"use": "fixed", "level": 0.1}
    converted, problems = experiments.check_parameters(
        entry(LEVEL, USE), {"level": 99.0}
    )  # the condition may come later in the declaration
    assert problems == {"level": Problem("above-max", {"max": 1.0, "unit": ""})}


def test_a_hidden_file_is_not_required_and_a_bad_hidden_one_does_not_block():
    converted, problems = experiments.check_parameters(entry(USE, TABLE), {})
    assert problems == {} and converted == {"use": "fixed"}
    converted, problems = experiments.check_parameters(
        entry(USE, TABLE), {"use": "fixed", "table": file_value("CON.txt")}
    )
    assert problems == {} and converted == {"use": "fixed"}
    _, problems = experiments.check_parameters(entry(USE, TABLE), {"use": "file"})
    assert problems == {"table": Problem("missing-file")}


def test_a_parameter_hidden_behind_a_hidden_one_is_hidden_too():
    far = replace(LEVEL, name="far", when=When("level", (0.1,)))
    converted, problems = experiments.check_parameters(
        entry(USE, LEVEL, far), {"use": "file", "far": "nonsense"}
    )
    assert problems == {} and converted == {"use": "file"}


@pytest.mark.parametrize(
    "name",
    [
        "CON",
        "con.csv",
        "Prn.csv",
        "AUX.tar.csv",
        "nul.csv",
        "COM1.csv",
        "com9",
        "LPT3.csv",
        "lpt1.csv",
        "a<b.csv",
        "a>b.csv",
        "a:b.csv",
        'a"b.csv',
        "a/b.csv",
        "a\\b.csv",
        "a|b.csv",
        "a?b.csv",
        "a*b.csv",
        "a\x00b.csv",
        "a\tb.csv",
        "a\x7fb.csv",
        "v.csv.",
        "v.csv ",
        "",
    ],
)
def test_a_bad_file_name_is_refused(name):
    spec = ParamSpec.from_data({"name": "f", "type": "file", "suffixes": [".csv"]})
    _, problems = experiments.check_parameters(
        entry(spec), {"f": file_value(name or "x.csv") | {"name": name}}
    )
    assert problems == {"f": Problem("bad-file-name", {"name": name})}


@pytest.mark.parametrize("name", ["v.csv", "console.csv", "com10.csv", "a b.csv"])
def test_a_plain_file_name_is_taken(name):
    spec = ParamSpec.from_data({"name": "f", "type": "file", "suffixes": [".csv"]})
    _, problems = experiments.check_parameters(entry(spec), {"f": file_value(name)})
    assert problems == {}
