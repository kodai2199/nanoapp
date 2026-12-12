"""F3, F4, F17: the run object and the dev mode, on experiments that only compute."""

import os

import pytest

from nanoapp_sdk import Param, ParameterError, experiment, testing
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import execute


@experiment(name="Line", columns={"x": "V", "y": "A"})
def line(
    run,
    start: float = Param(0.0),
    stop: float = Param(1.0),
    step: float = Param(0.25, min=0),
):
    for x in run.sweep(start, stop, step):
        run.emit(x=x, y=2 * x)


def test_only_emitted_points_are_data():
    result = testing.start(line).wait()
    assert result.state == "done"
    assert result.error is None
    assert result.points == [{"x": x, "y": 2 * x} for x in (0.0, 0.25, 0.5, 0.75, 1.0)]
    assert result.progress == (5, 5)


def swept(start, stop, step):
    @experiment(name="Sweep", columns={"x": ""})
    def sweep(run):
        for x in run.sweep(start, stop, step):
            run.emit(x=x)

    result = testing.start(sweep).wait()
    assert result.state == "done", result.error
    return [point["x"] for point in result.points]


def test_a_sweep_includes_both_ends_in_either_direction():
    assert swept(0, 0.3, 0.1) == [0.0, 0.1, 0.2, 0.3]
    assert swept(20, -20, 10) == [20.0, 10.0, 0.0, -10.0, -20.0]
    assert swept(20, -20, -10) == [20.0, 10.0, 0.0, -10.0, -20.0]
    assert (
        swept(-20, 20, 1)[0] == -20.0
        and swept(-20, 20, 1)[-1] == 20.0
        and len(swept(-20, 20, 1)) == 41
    )
    assert swept(0, 1, 0.3) == [0.0, 0.3, 0.6, 0.9, 1.0]
    assert swept(2, 2, 1) == [2.0]
    assert all(type(x) is float for x in swept(0, 3, 1))


def test_a_sweep_with_a_step_of_zero_fails_the_run():
    result = testing.start(line, params={"step": 0.0}).wait()
    assert result.state == "failed"
    assert result.error.type == "ValueError"
    assert "step" in result.error.message


def test_a_wrong_parameter_is_refused_before_the_run_starts():
    with pytest.raises(ParameterError, match="step"):
        testing.start(line, params={"step": "fast"}).wait()
    with pytest.raises(ParameterError, match="speed"):
        testing.start(line, params={"speed": 1.0}).wait()


def test_stop_ends_the_run_at_the_next_checkpoint():
    result = testing.start(line, stop_after=2).wait()
    assert result.state == "aborted"
    assert result.error is None
    assert len(result.points) == 2


def test_except_exception_cannot_swallow_a_stop():
    cleaned = []

    @experiment(name="Hostile", columns={"n": ""})
    def hostile(run):
        n = 0
        try:
            while True:
                try:
                    run.emit(n=n)
                    n += 1
                except Exception:
                    pass
        finally:
            cleaned.append(True)

    result = testing.start(hostile, stop_after=3).wait()
    assert result.state == "aborted"
    assert len(result.points) == 3
    assert cleaned == [True]


def test_a_run_that_swallows_everything_is_still_reported_as_aborted():
    @experiment(name="Deaf", columns={"n": ""})
    def deaf(run):
        try:
            for n in range(10):
                run.emit(n=n)
        except BaseException:
            return

    assert testing.start(deaf, stop_after=1).wait().state == "aborted"


def line_of(func, text):
    """The line number, in this file, of the first line of ``func`` containing ``text``."""
    import inspect

    lines, first = inspect.getsourcelines(func)
    return first + next(i for i, source in enumerate(lines) if text in source)


def test_a_failed_run_reports_the_authors_file_and_line():
    @experiment(name="Divide", columns={"y": ""})
    def divide(run, by: float = Param(0.0)):
        run.log("about to divide")
        run.emit(y=1 / by)

    result = testing.start(divide).wait()
    assert result.state == "failed"
    assert result.points == []
    assert result.error.type == "ZeroDivisionError"
    assert os.path.basename(result.error.file) == "test_run.py"
    assert result.error.line == line_of(divide, "1 / by")
    assert "ZeroDivisionError" in result.error.traceback
    assert "test_run.py" in str(result.error) and str(result.error.line) in str(
        result.error
    )


def test_an_error_in_a_helper_of_the_author_points_at_the_helper():
    def helper():
        raise RuntimeError("no signal")

    @experiment(name="Helped", columns={"y": ""})
    def helped(run):
        run.emit(y=helper())

    result = testing.start(helped).wait()
    assert result.error.message == "no signal"
    assert result.error.line == line_of(helper, "raise RuntimeError")


@pytest.mark.parametrize(
    ("emit", "kind", "word"),
    [
        ("run.emit(x=1.0)", "ValueError", "y"),
        ("run.emit(x=1.0, y=2.0, z=3.0)", "ValueError", "z"),
        ("run.emit(x=1.0, y=[1, 2])", "TypeError", "y"),
        ("run.emit(x=1.0, y=None)", "TypeError", "y"),
    ],
)
def test_a_wrong_point_fails_the_run_at_the_authors_line(emit, kind, word):
    namespace = {"experiment": experiment}
    source = f"@experiment(name='Bad', columns={{'x': 'V', 'y': 'A'}})\ndef bad(run):\n    run.log('before')\n    {emit}\n"
    exec(compile(source, "bad_plugin.py", "exec"), namespace)
    result = testing.start(namespace["bad"]).wait()
    assert result.state == "failed"
    assert result.points == []
    assert result.error.type == kind
    assert word in result.error.message
    assert (result.error.file, result.error.line) == ("bad_plugin.py", 4)


def test_a_point_may_hold_numbers_text_and_true_or_false():
    @experiment(name="Mixed", columns={"n": "", "v": "V", "label": "", "ok": ""})
    def mixed(run):
        run.emit(n=1, v=0.5, label="first", ok=True)

    assert testing.start(mixed).wait().points == [
        {"n": 1, "v": 0.5, "label": "first", "ok": True}
    ]


def test_log_progress_check_and_sleep():
    @experiment(name="Chatty", columns={"n": ""})
    def chatty(run):
        run.log("warming up")
        run.progress(3, 10)
        run.check()
        run.sleep(0)
        run.log(42)

    result = testing.start(chatty).wait()
    assert result.state == "done"
    assert result.log == ["warming up", "42"]
    assert result.progress == (3, 10)


def test_a_negative_wait_fails_the_run():
    @experiment(name="Back", columns={"n": ""})
    def back(run):
        run.sleep(-1)

    result = testing.start(back).wait()
    assert (result.state, result.error.type) == ("failed", "ValueError")


def test_the_engine_reports_each_event_as_it_happens():
    events = []

    @experiment(name="Two", columns={"n": ""})
    def two(run):
        run.log("go")
        for n in run.sweep(0, 1, 1):
            run.emit(n=n)

    result = execute(
        two.__nanoapp__,
        None,
        {},
        None,
        Control(),
        on_event=lambda kind, payload: events.append((kind, payload)),
    )
    assert result.state == "done"
    assert events == [
        ("log", "go"),
        ("point", {"n": 0.0}),
        ("progress", (1, 2)),
        ("point", {"n": 1.0}),
        ("progress", (2, 2)),
    ]


def test_each_point_has_its_time_in_seconds_since_the_run_began():
    result = testing.start(line).wait()
    assert len(result.times) == len(result.points) == 5
    assert all(isinstance(t, float) and t >= 0 for t in result.times)
    assert result.times == sorted(result.times)
    assert all("elapsed" not in point for point in result.points)


def test_the_time_of_a_point_includes_a_wait():
    @experiment(name="Slow", columns={"n": ""})
    def slow(run):
        run.emit(n=1)
        run.sleep(0.05)
        run.emit(n=2)

    first, second = testing.start(slow).wait().times
    assert second - first >= 0.04
