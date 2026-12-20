"""File parameters in the form's check (M6.4 D5, R8): suffix, size, sha256 and a missing file."""

import base64
import hashlib
from nanoapp_core import experiments
from tests.harness.entries import experiment_entry
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ParamSpec

CSV = b"0.0\n1.0\n"


def entry(**spec):
    spec = ParamSpec.from_data(
        {"name": "f", "type": "file", "suffixes": [".csv"], "max_kb": 1, **spec}
    )
    return experiment_entry(spec)


def value(data=CSV, name="v.csv", **more):
    return {
        "name": name,
        "data": data,
        "sha256": hashlib.sha256(data).hexdigest(),
        **more,
    }


def test_a_file_that_fits_is_converted_to_base64_text():
    converted, problems = experiments.check_parameters(entry(), {"f": value()})
    assert problems == {}
    assert converted["f"] == {
        "name": "v.csv",
        "data": base64.b64encode(CSV).decode(),
        "sha256": hashlib.sha256(CSV).hexdigest(),
    }


def test_the_path_the_bridge_keeps_is_ignored_and_a_missing_sha_is_not_a_change():
    given = value(path="/somewhere/v.csv")
    del given["sha256"]
    converted, problems = experiments.check_parameters(entry(), {"f": given})
    assert problems == {} and "path" not in converted["f"]


def test_the_suffix_must_be_one_the_parameter_names_in_either_case():
    _, problems = experiments.check_parameters(entry(), {"f": value(name="v.txt")})
    assert problems == {"f": Problem("wrong-suffix", {"suffixes": [".csv"]})}
    _, problems = experiments.check_parameters(entry(), {"f": value(name="V.CSV")})
    assert problems == {}


def test_the_size_stays_within_max_kb_and_the_hard_ceiling():
    _, problems = experiments.check_parameters(entry(), {"f": value(b"x" * 1025)})
    assert problems == {
        "f": Problem("too-large", {"name": "v.csv", "size": 1025, "max_kb": 1})
    }
    _, problems = experiments.check_parameters(entry(), {"f": value(b"x" * 1024)})
    assert problems == {}
    big = b"x" * (10_241 * 1024)  # asks for more than 10240 kB: the ceiling holds
    _, problems = experiments.check_parameters(entry(max_kb=20_000), {"f": value(big)})
    assert problems == {
        "f": Problem(
            "too-large", {"name": "v.csv", "size": 10_241 * 1024, "max_kb": 10_240}
        )
    }


def test_a_file_whose_data_no_longer_matches_its_sha_has_changed():
    given = {**value(), "sha256": hashlib.sha256(b"other").hexdigest()}
    _, problems = experiments.check_parameters(entry(), {"f": given})
    assert problems == {"f": Problem("changed")}


def test_no_file_is_a_missing_file_and_a_wrong_shape_a_wrong_type():
    _, problems = experiments.check_parameters(entry(), {})
    assert problems == {"f": Problem("missing-file", {"label": "f"})}
    _, problems = experiments.check_parameters(entry(), {"f": None})
    assert problems == {"f": Problem("missing-file", {"label": "f"})}
    _, problems = experiments.check_parameters(entry(), {"f": "v.csv"})
    assert problems == {"f": Problem("wrong-type", {"type": "file"})}
    _, problems = experiments.check_parameters(entry(), {"f": {"name": "v.csv"}})
    assert problems == {"f": Problem("wrong-type", {"type": "file"})}
