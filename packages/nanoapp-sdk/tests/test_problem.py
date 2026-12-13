import json

import pytest

from nanoapp_sdk.problem import Problem


def test_a_problem_round_trips_through_json():
    problem = Problem("list-too-short", {"role": "sources", "have": 1, "min": 2})
    assert Problem.from_json(json.loads(json.dumps(problem.to_json()))) == problem


def test_a_problem_is_equal_by_code_and_facts():
    assert Problem("closed") == Problem("closed", {})
    assert Problem("kept", {"role": "a"}) != Problem("kept", {"role": "b"})
    assert Problem("kept", {"role": "a"}) != Problem("busy", {"role": "a"})


def test_the_facts_are_a_read_only_copy():
    facts = {"role": "gate"}
    problem = Problem("not-safe", facts)
    facts["role"] = "drain"
    assert problem.facts["role"] == "gate"
    with pytest.raises(TypeError):
        problem.facts["role"] = "drain"
    with pytest.raises(AttributeError):
        problem.code = "other"


def test_a_problem_can_be_a_dict_key():
    assert {Problem("closed"): 1}[Problem("closed")] == 1


@pytest.mark.parametrize(
    "data", [None, "closed", {}, {"code": 3}, {"code": "a", "facts": []}]
)
def test_from_json_refuses_what_is_not_a_problem(data):
    with pytest.raises(ValueError):
        Problem.from_json(data)


def test_the_facts_may_hold_lists_and_maps_and_are_frozen_all_the_way_down():
    facts = {"found": ["a", "b"], "cause": {"code": "x", "facts": {"names": ["c"]}}}
    problem = Problem("no-plugin", facts)
    facts["found"].append("c")
    assert problem.facts["found"] == ["a", "b"]
    with pytest.raises(TypeError):
        problem.facts["cause"]["facts"]["other"] = 1  # type: ignore[index]
    with pytest.raises(TypeError):
        problem.facts["found"].append("c")
    assert json.loads(json.dumps(dict(problem.facts)))["found"] == ["a", "b"]
    assert problem.to_json() == {
        "code": "no-plugin",
        "facts": {
            "found": ["a", "b"],
            "cause": {"code": "x", "facts": {"names": ["c"]}},
        },
    }
    assert Problem.from_json(json.loads(json.dumps(problem.to_json()))) == problem
    assert hash(problem) == hash(Problem("no-plugin"))


def test_the_facts_must_be_a_map():
    with pytest.raises(TypeError):
        Problem("no-plugin", ("a", "b"))  # type: ignore[arg-type]
