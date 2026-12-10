"""M6.4 fix 4: `started` is True once the function is called, whatever ends it; one file-name rule."""

import pytest
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import Result, play
from nanoapp_sdk.declare.params import file_name_problem


class _Sink:
    def layout(self, layout):
        pass


def _spec(func):
    return type(
        "Spec",
        (),
        {
            "columns": [],
            "log_columns": [],
            "layout": None,
            "parameters": [],
            "func": staticmethod(func),
        },
    )


@pytest.mark.parametrize("exc", [SystemExit(1), KeyboardInterrupt(), GeneratorExit()])
def test_a_function_that_ran_and_raised_a_base_exception_is_started(exc):
    calls = []

    def func(run):
        calls.append("moved an output")
        raise exc

    result = Result()
    with pytest.raises(type(exc)):
        play(_spec(func), {}, {}, Control(), _Sink(), result)
    assert calls == ["moved an output"]
    assert result.started is True


def test_a_function_that_raised_an_error_is_started():
    def func(run):
        raise RuntimeError("boom")

    result = Result()
    assert play(_spec(func), {}, {}, Control(), _Sink(), result) is True
    assert result.started is True and result.state == "failed"


def test_a_layout_that_raises_is_not_started():
    def layout(form):
        raise RuntimeError("no")

    spec = _spec(lambda run: None)
    spec.layout = staticmethod(layout)
    result = Result()
    assert play(spec, {}, {}, Control(), _Sink(), result) is False
    assert result.started is False


@pytest.mark.parametrize(
    "name",
    [".csv", "a\x85b", "CON.txt", "a.", "", "..", "C:x", "a.txt "],
)
def test_the_file_name_rule_refuses(name):
    assert file_name_problem(name)


@pytest.mark.parametrize("name", ["v.csv", "café.csv", "a.b.c", "x"])
def test_the_file_name_rule_accepts(name):
    assert file_name_problem(name) is None
