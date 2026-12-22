from nanoapp_sdk import testing
from peak_current import peak_current


def curve(name, v, i):
    return {"name": name, "columns": {"v": v, "i": i}}


def test_each_curve_gives_its_largest_current_with_its_sign():
    runs = [
        curve("resistor", [-1.0, 0.0, 0.9], [-1e-3, 0.0, 9e-4]),
        curve("diode", [-1.0, 0.0, 0.7], [-1e-9, 0.0, 2e-3]),
    ]
    result = testing.start(peak_current, runs=runs).wait()
    assert result.state == "done", result.error
    assert result.points == [
        {"run": "resistor", "v": -1.0, "peak": -1e-3},
        {"run": "diode", "v": 0.7, "peak": 2e-3},
    ]


def test_gaps_are_left_out_and_a_curve_with_nothing_else_gives_no_row():
    nan = float("nan")
    runs = [
        curve("gaps", [0.0, 1.0, nan, 2.0], [nan, 1e-3, 9e-3, None]),
        curve("only gaps", [0.0, 1.0], [nan, None]),
        curve("stopped", [], []),
    ]
    result = testing.start(peak_current, runs=runs).wait()
    assert result.state == "done", result.error
    assert result.points == [{"run": "gaps", "v": 1.0, "peak": 1e-3}]


def test_the_manifest_matches_the_code():
    testing.check_plugin()
