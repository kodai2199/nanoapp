"""Readings: values and times arrive, nothing is set, failures stay apart, a flood is thinned."""

import importlib.util
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project
FULL = support.FULL


def put_voltage(folder, channel, volts):
    """Make the meter in `folder` hold `volts` on `channel`, as a test sets the stage."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "voltages.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps({"channel": channel, "volts": volts}) + "\n")


def values(view, role):
    (found,) = [r for r in view.roles if r.name == role]
    return {r.name: (r.value, r.at) for r in found.readings}


def read(rig, role, **expect):
    """Wait until the role's readings show the expected values."""
    return rig.wait_until(
        lambda v: {n: x[0] for n, x in values(v, role).items()} == expect,
        what=f"readings {expect}",
    )


def test_values_and_times_arrive_without_a_tick_at_first(make_rig, tmp_path):
    put_voltage(tmp_path / "m1", "a", 1.5)
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(gate=("m1:a", FULL))
    )
    assert values(rig.open().view(), "gate") == {
        "voltage": (None, None),
        "current": (None, None),
    }
    before = time.time()
    view = read(rig, "gate", voltage=1.5, current=1.5e-6)
    at = values(view, "gate")["voltage"][1]
    assert before - 1 <= at <= time.time() + 1


def test_a_tick_reads_again_and_the_time_moves(make_rig, tmp_path):
    put_voltage(tmp_path / "m1", "a", 1.0)
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(gate=("m1:a", FULL))
    ).open()
    first = values(read(rig, "gate", voltage=1.0, current=1e-6), "gate")
    put_voltage(tmp_path / "m1", "a", 2.0)
    time.sleep(0.01)  # the stamp is a wall clock: let it move
    rig.waits.tick()
    view = read(rig, "gate", voltage=2.0, current=2e-6)
    assert values(view, "gate")["voltage"][1] > first["voltage"][1]
    assert any("readings" in parts for _, parts in rig.changes.calls)


def test_reading_never_sets_anything(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL), drain=("m1:b", FULL)),
    ).open()
    read(rig, "gate", voltage=0.0, current=0.0)
    for _ in range(5):
        rig.waits.tick()
    time.sleep(0.2)
    assert rig.voltages("m1") == []  # not one set_voltage reached the instrument


def test_readings_go_blank_when_the_instrument_is_disconnected(make_rig, tmp_path):
    put_voltage(tmp_path / "m1", "a", 1.0)
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(gate=("m1:a", FULL))
    ).open()
    read(rig, "gate", voltage=1.0, current=1e-6)
    rig.live.disconnect("m1")
    view = read(rig, "gate", voltage=None, current=None)
    assert values(view, "gate")["voltage"][1] is None
    rig.live.connect("m1")  # and come back by themselves
    read(rig, "gate", voltage=1.0, current=1e-6)


def test_a_role_with_no_channel_has_no_readings(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], roles=project(gate=("m1:a", FULL))
    ).open()
    read(rig, "gate", voltage=0.0, current=0.0)
    assert values(rig.view(), "drain") == {
        "voltage": (None, None),
        "current": (None, None),
    }


def test_a_driver_that_stops_answering_is_not_responding_and_others_keep_reading(
    make_rig, tmp_path
):
    put_voltage(tmp_path / "m2", "a", 3.0)
    rig = make_rig(
        instruments=[
            instrument(tmp_path, "m1", call_timeout=2.0),
            instrument(tmp_path, "m2"),
        ],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    read(rig, "gate", voltage=0.0, current=0.0)
    read(rig, "drain", voltage=3.0, current=3e-6)
    support.filemeter.set_flags(tmp_path / "m1", hang=["measure_voltage"])
    put_voltage(tmp_path / "m2", "a", 4.0)
    rig.waits.tick()
    view = rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "not responding",
        what="the hung driver to be lost",
    )
    assert values(view, "gate")["voltage"] == (None, None)
    assert rig.instrument_view("m2").state == "connected"
    rig.waits.tick()
    read(rig, "drain", voltage=4.0, current=4e-6)
    assert view.next == "connect"


def test_a_flood_of_readings_is_at_most_about_twenty_calls_a_second(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
        waits=support.Waits(ticks="none"),
    ).open()
    rig.connected("m1", "m2")
    rig.wait_until(lambda v: rig.role("gate").readings[0].value is not None)
    start = time.monotonic()
    first = len(rig.changes.calls)
    time.sleep(1.0)
    calls = rig.changes.calls[first:]
    took = time.monotonic() - start
    assert 2 <= len(calls) <= 20 * took + 2, (len(calls), took)
    gaps = [b[0] - a[0] for a, b in zip(calls, calls[1:])]
    assert min(gaps) >= 0.04
    assert any("readings" in parts for _, parts in calls)
    assert all(isinstance(parts, frozenset) for _, parts in calls)
