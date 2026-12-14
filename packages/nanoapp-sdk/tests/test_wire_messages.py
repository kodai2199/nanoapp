"""A message whose fields have the wrong type is refused when it is read."""

import pytest

from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.wire import MESSAGES, RunLayout, RunProgress, RunState

FITTING = [
    ("run.progress", {"run": "r", "done": 3, "total": 10}),
    ("run.progress", {"run": 7, "done": 0.5, "total": 1.0}),
    ("run.log", {"run": "r", "text": "warming up"}),
    ("run.state", {"run": "r", "state": "failed", "error": {"type": "X"}}),
    ("run.state", {"run": "r", "state": "done"}),
    ("start", {"run": "r", "params": {"a": 1}, "roles": {"g": None}, "inputs": [{}]}),
    ("form", {"params": {"a": 1}}),
    ("run.begin", {"run": "r", "bindings": [{"name": "g"}]}),
    ("run.points", {"run": "r", "points": [{"x": 1.0}]}),
    ("run.layout", {"run": "r", "columns": [{"name": "x"}], "plots": [["x", "x"], {}]}),
    ("run.readings", {"run": "r", "readings": [{"kind": "K"}]}),
]
MALFORMED = [
    ("run.progress", {"run": "r", "done": "3", "total": 10}),
    ("run.progress", {"run": "r", "done": 3, "total": None}),
    ("run.progress", {"run": "r", "done": True, "total": 10}),
    ("run.log", {"run": "r", "text": 5}),
    ("run.state", {"run": "r", "state": "failed", "error": "boom"}),
    ("start", {"run": "r", "params": [1]}),
    ("start", {"run": "r", "roles": "g"}),
    ("start", {"run": "r", "inputs": {}}),
    ("form", {"params": "x"}),
    ("confirm", {"roles": 3}),
    ("run.begin", {"run": "r", "bindings": [3]}),
    ("run.points", {"run": "r", "points": {"x": 1.0}}),
    ("run.points", {"run": "r", "points": [1.0]}),
    ("run.layout", {"run": "r", "columns": [1], "plots": []}),
    ("run.layout", {"run": "r", "columns": [], "plots": ["xy"]}),
    ("run.readings", {"run": "r", "readings": ["x"]}),
]


def parse(method, params):
    return MESSAGES[method].from_json(params)


@pytest.mark.parametrize(("method", "params"), FITTING)
def test_a_message_with_the_right_types_is_read_back_whole(method, params):
    sent = parse(method, params).to_json()
    assert {key: sent[key] for key in params} == params


@pytest.mark.parametrize(("method", "params"), MALFORMED)
def test_a_message_with_a_field_of_the_wrong_type_is_refused(method, params):
    with pytest.raises(ParameterError):
        parse(method, params)


def test_the_refusal_names_the_field_and_what_it_must_be():
    with pytest.raises(ParameterError, match="'text' must be text"):
        parse("run.log", {"run": "r", "text": 5})
    assert RunProgress(run="r", done=1, total=2).to_json() == {
        "run": "r",
        "done": 1,
        "total": 2,
    }
    assert RunState(run="r", state="done").error is None
    assert RunLayout(run="r", columns=[], plots=[]).plots == []
