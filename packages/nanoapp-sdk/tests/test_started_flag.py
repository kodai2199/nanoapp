"""M6.4 fix 4: `started` is True once the function is called, whatever ends it; one file-name rule."""

import dataclasses

import pytest
from nanoapp_sdk.declare.experiment import DeclaredExperiment
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import Result, play
from nanoapp_sdk.spec import ExperimentSpec


class _Sink:
    def layout(self, layout):
        pass


def _spec(func):
    return DeclaredExperiment(ExperimentSpec(entry="", name=""), func, {})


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

    spec = dataclasses.replace(_spec(lambda run: None), layout=layout)
    result = Result()
    assert play(spec, {}, {}, Control(), _Sink(), result) is False
    assert result.started is False
