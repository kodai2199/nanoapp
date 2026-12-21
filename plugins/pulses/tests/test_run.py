"""M9.2 D2 (R5-R7, U1-U6, U8, U12-U14): the pulses run on the simulated source meter."""

import io
import math
import threading

import pytest
from nanoapp_sdk import LimitError, testing

from pulses.form import pulses

WAIT = 20
LEVELS = (0.0, 1.0, 2.0, 0.0)


def file(*values, name="pulses.csv"):
    text = "vg\n" + "".join(f"{v:g}\n" for v in values)
    return {"name": name, "data": text.encode()}


class Meter(testing.SimSourceMeter):
    """The simulator, with every call that matters kept in order and hooks the tests wait on."""

    def __init__(self, **kw):
        super().__init__(noise=0, **kw)
        self.calls = []
        self.limit = None  # check_level refuses volts beyond it (the driver's envelope)
        self.reading = None  # measure_current gives this instead, when set
        self.sets = threading.Event()
        self.set_count = None  # sets after which `sets` is set

    def check_level(self, channel, volts):
        self.calls.append(("check", channel, volts))
        if self.limit is not None and abs(volts) > self.limit:
            raise LimitError(f"{volts:g} V is beyond the envelope, {self.limit:g} V")

    def set_voltage(self, channel, volts):
        self.calls.append(("set", channel, float(volts)))
        super().set_voltage(channel, volts)
        if self.set_count is not None and (
            sum(c[0] == "set" for c in self.calls) >= self.set_count
        ):
            self.sets.set()

    def measure_current(self, channel):
        if self.reading is not None:
            return self.reading
        return super().measure_current(channel)

    def sets_of(self, channel):
        return [c[2] for c in self.calls if c[:2] == ("set", channel)]


def params(*values, **more):
    return {"file": file(*(values or LEVELS)), "wait": 0.0, "other_wait": 0.0, **more}


def run(meter=None, *, values=(), at_end=None, limits=None, **more):
    meter = meter or Meter()
    handle = testing.start(
        pulses,
        params=params(*values, **more),
        roles={"gate": (meter, "a"), "drain": (meter, "b")},
        limits=limits,
        at_end=at_end,
    )
    return meter, handle.wait(WAIT)


def column(result, name):
    return [p[name] for p in result.points]


def no_output(meter):
    """Nothing but the safe state was sent: every check came first, and no level but 0 V was set."""
    return meter.calls[0][0] == "check" and all(
        c[2] == 0.0 for c in meter.calls if c[0] == "set"
    )


def test_u1_gate_pulses_drain_fixed():
    meter, result = run(other_value=0.5)
    assert result.state == "done", result.error
    assert column(result, "vg") == list(LEVELS)
    assert column(result, "vds") == [0.5] * 4
    assert column(result, "row") == [1, 2, 3, 4]
    assert column(result, "repeat") == [1] * 4
    assert column(result, "point") == [1, 2, 3, 4]
    # the readings are the meter's: read voltages follow the levels, the current is the drain's
    assert column(result, "vg_read") == list(LEVELS)
    assert column(result, "vds_read") == [0.5] * 4
    assert all(math.isfinite(v) for v in column(result, "ids") + column(result, "ig"))


def test_u2_gate_pulses_drain_swept():
    meter, result = run(
        other_use="swept", other_start=0.1, other_stop=0.3, other_points=3
    )
    assert result.state == "done", result.error
    assert len(result.points) == 12
    assert column(result, "repeat") == [1] * 4 + [2] * 4 + [3] * 4
    assert column(result, "row") == [1, 2, 3, 4] * 3
    assert column(result, "vg") == list(LEVELS) * 3
    assert [round(v, 6) for v in column(result, "vds")[::4]] == [0.1, 0.2, 0.3]
    assert column(result, "point") == list(range(1, 13))


def test_u3_drain_pulses_gate_fixed():
    meter, result = run(pulsed="drain", other_value=1.5)
    assert result.state == "done", result.error
    assert column(result, "vds") == list(LEVELS)
    assert column(result, "vg") == [1.5] * 4
    assert column(result, "vds_read") == list(LEVELS)
    # the drain current is the drain's own reading, not the gate's
    assert column(result, "ids")[1] != column(result, "ig")[1]


def test_u4_drain_pulses_gate_swept():
    meter, result = run(
        pulsed="drain",
        other_use="swept",
        other_start=0.0,
        other_stop=1.0,
        other_points=2,
    )
    assert result.state == "done", result.error
    assert column(result, "vds") == list(LEVELS) * 2
    assert column(result, "vg") == [0.0] * 4 + [1.0] * 4
    assert column(result, "repeat") == [1] * 4 + [2] * 4


def test_u5_ramped_edges_are_walked():
    meter, result = run(values=(0, 2, 0), limits={"max_step": 1.0})
    assert result.state == "done", result.error
    assert meter.sets_of("a")[:5] == [0.0, 0.0, 1.0, 2.0, 1.0]


def test_u6_direct_edges_set_once_but_first_value_and_return_walk():
    meter, result = run(
        values=(0, 3, 0, 3), edges="direct", limits={"max_step": 1.0, "max_edge": 5.0}
    )
    assert result.state == "done", result.error
    sets = meter.sets_of("a")
    # 0 V first, row 1 walked (no change from 0 V), rows 2 to 4 one command each: 3 V in one step
    assert sets[:5] == [0.0, 0.0, 3.0, 0.0, 3.0]
    assert sets[5:] == [2.0, 1.0, 0.0]  # the end walks back in steps


def test_u8_two_waits():
    meter, result = run(wait=0.15, other_wait=0.3)
    assert result.state == "done", result.error
    times = result.times
    assert (
        times[0] >= 0.3 + 0.15 - 0.02
    )  # the other channel's wait, then the first level's
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert all(0.14 <= gap < 0.15 + 2.0 for gap in gaps)


def test_order_of_r5():
    meter, result = run(
        values=(1, 2),
        other_use="swept",
        other_start=0.0,
        other_stop=0.5,
        other_points=2,
    )
    assert result.state == "done", result.error
    calls = meter.calls
    first_set = next(i for i, c in enumerate(calls) if c[0] == "set")
    assert all(c[0] == "check" for c in calls[:first_set])
    checked = {(c[1], c[2]) for c in calls[:first_set]}
    assert checked == {("a", 0.0), ("a", 1.0), ("a", 2.0), ("b", 0.0), ("b", 0.5)}
    # per repeat: the pulsed channel walks to 0 V, the other to its value, then the rows
    sets = [c[1:] for c in calls if c[0] == "set"]
    assert sets[:6] == [
        ("a", 0.0),
        ("b", 0.0),
        ("a", 1.0),
        ("a", 2.0),  # repeat 1
        ("a", 0.0),
        ("b", 0.5),
    ]
    assert sets[6:8] == [("a", 1.0), ("a", 2.0)]  # repeat 2


def test_direct_within_edge_one_command():
    meter, result = run(
        values=(0, 1, 0), edges="direct", limits={"max_edge": 1.0, "max_step": 0.5}
    )
    assert result.state == "done", result.error
    # every row after the first is a single jump; no intermediate level appears
    assert meter.sets_of("a")[:4] == [0.0, 0.0, 1.0, 0.0]


def test_refused_at_start_before_any_output():
    meter = Meter()
    meter.limit = 1.5  # the driver's envelope: the form cannot see it
    meter, result = run(meter, values=(0, 1, 2, 0))
    assert result.state == "failed"
    assert "2 V" in str(result.error.message) or "envelope" in str(result.error.message)
    assert no_output(meter)
    assert result.points == []


def test_refused_other_channel_level_and_zero_before_any_output():
    meter = Meter()
    meter.limit = 0.5
    meter, result = run(meter, other_value=0.9)
    assert result.state == "failed"
    assert no_output(meter)


def test_stop_mid_walk():
    meter = Meter()
    meter.set_count = 5
    handle = testing.start(
        pulses,
        params=params(0, 40, 0, other_value=0.0),
        roles={"gate": (meter, "a"), "drain": (meter, "b")},
        limits={"max_step": 1.0, "step_delay": 0.05},
    )
    assert meter.sets.wait(WAIT)
    handle.stop()
    result = handle.wait(WAIT)
    assert result.state == "stopped"
    assert len(result.points) == 1  # row 1 measured; the walk to row 2 was cut
    assert meter.voltages["a"] == 0.0 and meter.voltages["b"] == 0.0
    assert max(meter.sets_of("a")) < 40.0


def test_stop_mid_wait():
    meter = Meter()
    meter.set_count = 3  # check done, 0 V and the first level set: now in the wait
    handle = testing.start(
        pulses,
        params=params(0, 1, 0, wait=60.0),
        roles={"gate": (meter, "a"), "drain": (meter, "b")},
    )
    assert meter.sets.wait(WAIT)
    handle.stop()
    result = handle.wait(WAIT)  # a wait of 60 s cut short, or the test times out
    assert result is not None and result.state == "stopped"
    assert result.points == []
    assert meter.voltages["a"] == 0.0


def test_overrange_stops():
    meter = Meter()
    meter.reading = 9.91e37  # an instrument's overrange
    meter, result = run(meter)
    assert result.state == "failed"
    assert (
        "overrange" in result.error.message.lower()
        or "9.91e+37" in result.error.message
    )
    assert result.points == []
    assert meter.voltages["a"] == 0.0


def test_nonfinite_reading_stops_and_keeps_earlier_points():
    meter = Meter()
    original = meter.measure_current
    count = []

    def read(channel):
        count.append(channel)
        return math.nan if len(count) > 4 else original(channel)

    meter.measure_current = read
    meter, result = run(meter)
    assert result.state == "failed"
    assert len(result.points) == 2


def test_times_t_set_before_elapsed():
    meter, result = run(wait=0.1)
    assert result.state == "done", result.error
    for point, elapsed in zip(result.points, result.times):
        assert 0.0 <= point["t_set"] <= elapsed
        assert elapsed - point["t_set"] >= 0.09  # the wait sits between set and reading
    assert column(result, "t_set") == sorted(column(result, "t_set"))


def arrow_file(kind):
    pa = pytest.importorskip("pyarrow")
    out = io.BytesIO()
    table = pa.table({"vg": [0.0, 1.0, 2.0, 0.0]})
    if kind == "feather":
        import pyarrow.feather as feather

        feather.write_feather(table, out)
    else:
        import pyarrow.parquet as parquet

        parquet.write_table(table, out)
    return {"name": f"pulses.{kind}", "data": out.getvalue()}


def test_csv_feather_parquet_same_points():
    found = {}
    for name, given in (
        ("csv", file(*LEVELS)),
        ("feather", arrow_file("feather")),
        ("parquet", arrow_file("parquet")),
    ):
        meter = Meter()
        result = testing.start(
            pulses,
            params={"file": given, "wait": 0.0, "other_wait": 0.0, "other_value": 0.25},
            roles={"gate": (meter, "a"), "drain": (meter, "b")},
        ).wait(WAIT)
        assert result.state == "done", (name, result.error)
        assert ("delimiter" in "\n".join(result.log)) == (
            name == "csv"
        )  # no false line
        found[name] = [
            {k: v for k, v in p.items() if k != "t_set"} for p in result.points
        ]
    assert found["csv"] == found["feather"] == found["parquet"]
    assert len(found["csv"]) == 4


@pytest.mark.parametrize("pick", ["zero", "keep"])
def test_at_end_per_pick(pick):
    meter, result = run(
        values=(0, 2, 2), at_end={"gate": pick, "drain": "zero"}, other_value=0.5
    )
    assert result.state == "done", result.error
    assert meter.voltages["b"] == 0.0
    assert meter.voltages["a"] == (0.0 if pick == "zero" else 2.0)


def test_record_names_column_and_settings():
    meter, result = run()
    assert result.state == "done", result.error
    text = "\n".join(result.log)
    assert (
        "column vg" in text and "delimiter comma" in text and "header row yes" in text
    )
    assert (
        "Start: gate voltage source at 0 V, drain voltage source at 0 V" in text
    )  # R5


def plots_of(pulsed):
    return testing.layout(pulses, params=params(0, 1, pulsed=pulsed)).plots


def test_four_plots_and_pngs():
    """R7, Q16: the pulse and ids (two y axes) and ig, against the point and the time set; every
    plotted column is one the run emits. The PNGs are the core's (tests/core/test_pulses_png.py)."""
    plots = plots_of("gate")
    assert [(p.x, p.y, p.y2) for p in plots] == [
        ("point", "vg", "ids"),
        ("point", "ig", None),
        ("t_set", "vg", "ids"),
        ("t_set", "ig", None),
    ]
    assert all(p.last == 300 and p.by == "repeat" for p in plots)
    titles = [p.title for p in plots]
    assert (
        titles[0] == {"en": "V_g and i_ds", "it": "V_g e i_ds"}
        and titles[3]["it"] == "i_g, tempo"
    )
    _, result = run(values=(0, 1))
    assert result.state == "done", result.error
    used = {c for p in plots for c in (p.x, p.y, p.y2, p.by) if c}
    assert used <= set(result.points[0])


def test_a_drain_pulsed_run_plots_the_drain_voltage():
    """Q7 (b): the plots follow the Pulsed channel answer; titles name V_ds, options stay."""
    gate, drain = plots_of("gate"), plots_of("drain")
    assert [(p.x, p.y) for p in drain] == [
        ("point", "vds"),
        ("point", "ig"),
        ("t_set", "vds"),
        ("t_set", "ig"),
    ]
    assert [p.title for p in drain] == [
        {"en": "V_ds and i_ds", "it": "V_ds e i_ds"},
        "i_g",
        {"en": "V_ds and i_ds, time", "it": "V_ds e i_ds, tempo"},
        {"en": "i_g, time", "it": "i_g, tempo"},
    ]
    for a, b in zip(gate, drain):  # only the pulsed quantity and its title differ
        assert (a.y2, a.by, a.last, a.style, a.lines) == (
            b.y2,
            b.by,
            b.last,
            b.style,
            b.lines,
        )
    _, result = run(values=(0, 1), pulsed="drain")
    assert result.state == "done", result.error
    assert {c for p in drain for c in (p.x, p.y, p.y2, p.by) if c} <= set(
        result.points[0]
    )
