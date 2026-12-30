"""The live instruments' actions: instruments, channels, limits, pausing, and never blocking."""

import os
import subprocess
import sys
import threading
import time

import pytest
from nanoapp_core.wiring import save
from nanoapp_core import instrument_files, environments

from core_support import live as support
from core_support.live import bound, saved_limits, FULL, files, instrument, project
from core_support.lend import refused
from nanoapp_sdk.problem import Problem
from nanoapp_core.errors import Refused


def two_meters(make_rig, tmp_path, **kwargs):
    return make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=kwargs.pop("roles", project()),
        **kwargs,
    ).open()


# instruments


def test_add_instrument_saves_at_once_and_does_not_connect(make_rig, tmp_path):
    rig = make_rig().open()
    rig.live.connections.add_instrument(
        "smu1", "file-source-meter", str(tmp_path / "x")
    )
    (shown,) = rig.view().instruments
    assert (shown.name, shown.state, shown.address) == (
        "smu1",
        "not connected",
        str(tmp_path / "x"),
    )
    saved = instrument_files.load_instruments(rig.instruments_path)["smu1"]
    assert saved.driver == "file-source-meter" and saved.address == str(tmp_path / "x")
    assert rig.live.pids() == []
    assert rig.view().next == "choose-channels"


@pytest.mark.parametrize(
    "name, driver, address, code",
    [
        ("", "file-source-meter", "x", "empty-name"),
        ("a b", "file-source-meter", "x", "bad-name"),
        ("n" * 41, "file-source-meter", "x", "bad-name"),
        ("m1", "file-source-meter", "x", "exists"),
        ("new", "no-such-driver", "x", "unknown-driver"),
        ("new", "sim-source-meter", "SIM::1", "unknown-driver"),  # simulated are off
        ("new", "file-source-meter", "  ", "empty-address"),
    ],
)
def test_add_instrument_refuses_and_saves_nothing(
    make_rig, tmp_path, name, driver, address, code
):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    assert (
        refused(rig.live.connections.add_instrument, name, driver, address).code == code
    )
    assert files(rig) == before
    assert [i.name for i in rig.view().instruments] == ["m1", "m2"]


def test_add_instrument_accepts_a_simulated_driver_when_simulated_are_on(
    make_rig, tmp_path
):
    rig = make_rig(simulated=True).open()
    rig.live.connections.add_instrument("sim1", "sim-source-meter", "SIM::1")
    assert rig.instrument_view("sim1").simulated


def test_a_name_that_is_another_instruments_alias_is_taken(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    rig.live.connections.rename_instrument("m1", "first")
    assert (
        refused(
            rig.live.connections.add_instrument, "m1", "file-source-meter", "x"
        ).code
        == "exists"
    )


def test_rename_keeps_the_connection_writes_an_alias_and_the_project_follows(
    make_rig, tmp_path
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a", drain="m2:a"))
    rig.connected("m1", "m2")
    pids = sorted(rig.live.pids())
    other_before = rig.instrument_view("m2")
    rig.live.connections.rename_instrument("m1", "smu1")
    view = rig.wait_until(lambda v: "smu1" in rig.live.instruments.names())
    assert [i.name for i in view.instruments] == ["smu1", "m2"]
    assert rig.instrument_view("smu1").state == "connected"
    assert sorted(rig.live.pids()) == pids  # nothing was started again
    assert rig.role("gate").channel == "smu1:a"
    assert instrument_files.load_instruments(rig.instruments_path)["smu1"].aliases == (
        "m1",
    )
    assert bound(rig, "gate") == "smu1:a"
    assert rig.instrument_view("m2") == other_before
    rig.bind("drain", "m1:b")  # the old name still reaches it, as an alias
    assert rig.role("drain").channel == "smu1:b"
    assert support.filemeter.connects(tmp_path / "m1") == 1


def test_a_name_still_being_removed_cannot_be_renamed_onto(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    with rig.live.walks.agents["m1"].lock:  # the removal cannot finish
        rig.live.connections.remove_instrument("m1")
        before = files(rig)
        rename = rig.live.connections.rename_instrument
        assert refused(rename, "m2", "M1").code == "still-removing"
        assert files(rig) == before
    rig.wait_until(lambda v: not rig.live.connections.removing, what="the removal")
    rename("m2", "m1")
    rig.wait_until(lambda v: rig.live.instruments.names() == ["m1"], what="renamed")


@pytest.mark.parametrize(
    "name, new, code",
    [
        ("nope", "x", "not-found"),
        ("m1", "", "empty-name"),
        ("m1", "a b", "bad-name"),
        ("m1", "m2", "exists"),
        ("m1", "m1", "exists"),
    ],
)
def test_rename_refuses_and_saves_nothing(make_rig, tmp_path, name, new, code):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    assert refused(rig.live.connections.rename_instrument, name, new).code == code
    assert files(rig) == before


def test_set_address_reconnects_at_the_new_address(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.connected("m1")
    rig.connected("m2")  # every instrument connects by itself on open
    old = rig.live.pids()
    other = tmp_path / "elsewhere"
    rig.live.connections.set_address("m1", str(other))
    rig.wait_until(
        lambda v: (
            support.filemeter.connects(other) == 1
            and v.instruments[0].state == "connected"
        ),
        what="the new connection",
    )
    assert rig.instrument_view("m1").address == str(other)
    assert instrument_files.load_instruments(rig.instruments_path)["m1"].address == str(
        other
    )
    assert len([pid for pid in old if support.alive(pid)]) == 1  # m2's worker stays
    assert rig.instrument_view("m2").state == "connected"


def test_set_address_refuses(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    assert refused(rig.live.connections.set_address, "m1", " ").code == "empty-address"
    assert refused(rig.live.connections.set_address, "nope", "x").code == "not-found"
    assert files(rig) == before


def test_remove_instrument_ends_its_worker_and_leaves_the_other_alone(
    make_rig, tmp_path
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a", drain="m2:a"))
    rig.connected("m1", "m2")
    before = set(rig.live.pids())
    assert len(before) == 2
    rig.live.connections.remove_instrument("m1")
    rig.wait_until(lambda v: len(rig.live.pids()) == 1, what="its worker to end")
    (gone,) = before - set(rig.live.pids())
    deadline = time.monotonic() + 10
    while support.alive(gone) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not support.alive(gone)
    assert [i.name for i in rig.view().instruments] == ["m2"]
    assert rig.instrument_view("m2").state == "connected"
    assert list(instrument_files.load_instruments(rig.instruments_path)) == ["m2"]
    assert rig.role("gate").missing == ("not-on-this-pc", "m1")  # the file keeps it
    assert bound(rig, "gate") == "m1:a"
    assert refused(rig.live.connections.remove_instrument, "m1").code == "not-found"


def test_connect_and_disconnect_one_instrument_or_all(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.connected("m1")
    rig.live.connections.connect("m2")
    rig.connected("m1", "m2")
    rig.live.connections.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    assert rig.instrument_view("m2").state == "connected"
    rig.live.connections.disconnect("m2")
    rig.wait_until(lambda v: rig.instrument_view("m2").state == "not connected")
    rig.live.connections.connect()  # all of them, in use or not (m2 has no channel bound)
    rig.connected("m1", "m2")
    rig.live.connections.disconnect()
    rig.wait_until(
        lambda v: (
            all(i.state == "not connected" for i in v.instruments)
            and rig.live.pids() == []
        ),
        what="everything to disconnect",
    )
    assert refused(rig.live.connections.connect, "nope").code == "not-found"
    assert refused(rig.live.connections.disconnect, "nope").code == "not-found"


# channels


def test_choices_offer_only_channels_that_play_the_kind(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    fitting = rig.live.channels.fitting
    assert [c.channel for c in fitting("SourceMeter")] == [
        "m1:a",
        "m1:b",
        "m2:a",
        "m2:b",
    ]
    assert [c.channel for c in fitting("Raw")][:2] == ["m1", "m2"]
    assert fitting("Thermometer") == []  # no driver plays a Thermometer


def test_bind_saves_connects_and_refuses(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    rig.bind("gate", "m1:a")
    assert rig.role("gate").channel == "m1:a"
    assert bound(rig, "gate") == "m1:a"
    rig.connected("m1")
    rig.connected("m2")  # every instrument connects by itself on open
    before = files(rig)
    assert files(rig) == before


def test_a_whole_instrument_role_binds_the_instrument(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    rig.bind("inst", "m2")
    assert rig.role("inst").channel == "m2"


def test_unbinding_leaves_the_limits_on_the_channel(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=("m1:a", FULL)))
    rig.bind("gate", None)
    assert rig.role("gate").channel is None
    assert rig.role("gate").limits_state == "none"  # a role has none of its own
    kept = instrument_files.load_instruments(rig.instruments_path)["m1"]
    assert kept.limits_for("a")["max_voltage"] == 10.0
    rig.bind("gate", "m1:a")
    assert rig.role("gate").limits_state == "set"
    assert saved_limits(rig, "gate")["max_step"] == 0.5
    rig.bind("gate", "m1:b")  # another channel carries other limits
    assert rig.role("gate").limits_state == "none"


# limits


@pytest.mark.parametrize(
    "text, value",
    [
        ("25", 25.0),
        ("0.01", 0.01),
        ("1e-3", 0.001),
        ("  7  ", 7.0),
        (".5", 0.5),
    ],
)
def test_a_limit_is_accepted_however_a_user_spells_it(make_rig, tmp_path, text, value):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.channels.set_limit("gate", "max_voltage", text)
    saved = saved_limits(rig, "gate")["max_voltage"]
    assert saved == value
    shown = {limit.name: limit.value for limit in rig.role("gate").limits}
    assert shown["max_voltage"] == value


@pytest.mark.parametrize(
    "limit, text, reason",
    [
        ("max_voltage", "abc", "not-a-number"),
        ("max_voltage", "1,000.5", "not-a-number"),
        ("max_voltage", "-1", "negative"),
        ("step_delay", "-0.5", "negative"),
        ("max_step", "0", "zero-step"),
        ("max_voltage", "inf", "not-finite"),
        ("max_voltage", "nan", "not-finite"),
    ],
)
def test_a_bad_limit_is_refused_with_its_reason_and_nothing_is_saved(
    make_rig, tmp_path, limit, text, reason
):
    rig = two_meters(
        make_rig, tmp_path, roles=project(gate=("m1:a", {"max_voltage": 3.0}))
    )
    before = files(rig)
    assert refused(rig.live.channels.set_limit, "gate", limit, text) == Problem(
        "invalid", {"reason": reason}
    )
    assert files(rig) == before


def test_a_zero_delay_and_a_zero_maximum_are_allowed(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.channels.set_limit("gate", "step_delay", "0")
    rig.live.channels.set_limit("gate", "max_voltage", "0")
    assert saved_limits(rig, "gate") == {
        "step_delay": 0.0,
        "max_voltage": 0.0,
    }


def test_limits_refuse_what_is_not_there(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    assert (
        refused(rig.live.channels.set_limit, "nothing", "max_voltage", "1").code
        == "not-found"
    )
    assert (
        refused(rig.live.channels.set_limit, "gate", "max_current", "1").code
        == "not-found"
    )
    assert (
        refused(rig.live.channels.set_limit, "stage", "anything", "1").code
        == "not-found"
    )


def test_limits_state_goes_none_incomplete_set_and_clearing_goes_back(
    make_rig, tmp_path
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    assert rig.role("gate").limits_state == "none"
    rig.live.channels.set_limit("gate", "max_voltage", "10")
    assert rig.role("gate").limits_state == "incomplete"
    rig.live.channels.set_limit("gate", "max_step", "0.5")
    rig.live.channels.set_limit("gate", "step_delay", "0.1")
    assert rig.role("gate").limits_state == "set"
    rig.live.channels.set_limit("gate", "max_step", None)
    assert rig.role("gate").limits_state == "incomplete"
    rig.live.channels.set_limit("gate", "max_voltage", "")
    rig.live.channels.set_limit("gate", "step_delay", "   ")
    assert rig.role("gate").limits_state == "none"
    assert saved_limits(rig, "gate") == {}
    rig.bind("inst", "m2")
    assert rig.role("inst").limits_state == "not-needed"


def test_limits_are_saved_exactly_as_the_next_run_receives_them(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.channels.set_limit("gate", "max_voltage", "10")
    rig.live.channels.set_limit("gate", "max_step", "0,5")
    rig.live.channels.set_limit("gate", "step_delay", "0")
    composed = instrument_files.compose(
        instrument_files.load_instruments(rig.instruments_path), {"gate": "m1:a"}
    )
    assert composed.instruments.instruments["m1"].limits_for("a") == {
        "max_voltage": 10.0,
        "max_step": 0.5,
        "step_delay": 0.0,
    }


def test_the_command_line_run_on_the_saved_instruments_are_refused_beyond_the_limit(
    make_rig, tmp_path, token
):
    data = tmp_path / "data" / "Giulio" / "FETs"
    cfg = tmp_path / "cfg"
    rig = make_rig(
        instruments=[instrument(tmp_path, "m")],
        roles=project(gate="m:a", drain="m:b"),
        instruments_path=cfg / "instruments.toml",
        write=False,
    )
    instrument_files.save_instruments(
        cfg / "instruments.toml", {"m": instrument(tmp_path, "m")}
    )
    rig.open()
    for role in ("gate", "drain"):
        rig.live.channels.set_limit(role, "max_voltage", "10")
        rig.live.channels.set_limit(role, "max_step", "0,5")
        rig.live.channels.set_limit(role, "step_delay", "0.01")
    assert rig.close() == ()
    chosen = {"gate": "m:a", "drain": "m:b"}  # the project's choices
    on = instrument_files.load_instruments(cfg / "instruments.toml")
    save(data / "connections.toml", "scenarios:scenarios:sweep", chosen, on)
    env = {**os.environ, "UV_OFFLINE": "1"}

    def run(*more):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "nanoapp_core",
                "run",
                "scenarios:scenarios:sweep",
                "--settings",
                str(cfg),
                "--data",
                str(tmp_path / "data"),
                "--user",
                "Giulio",
                "--project",
                "FETs",
                "--plugins",
                str(support.PLUGINS),
                *more,
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
        )

    ok = run("--set", "stop=1")
    assert ok.returncode == 0, ok.stderr
    assert "gate: m:a\ndrain: m:b" in ok.stderr  # said before it runs
    refused_run = run("--set", "stop=20")
    assert refused_run.returncode != 0 and "max_voltage" in refused_run.stderr
    sent = [abs(v) for _, v in support.filemeter.voltages(tmp_path / "m")]
    assert sent and max(sent) <= 10


QUICK = 2.0  # a stall is 30 s: a bound far above the normal few ms, far below it


# pausing, for the run screen


def test_pause_ends_the_instruments_runs_and_resume_begins_them_again(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL), drain=("m1:b", FULL)),
    ).open()
    rig.connected("m1")
    rig.wait_until(lambda v: rig.role("gate").readings[0].value is not None)
    (pid,) = rig.live.pids()
    ended = rig.live.loans.pause_live()
    assert ended.wait(support.WAIT)
    view = rig.view()
    assert view.paused and not view.ready
    assert rig.instrument_view("m1").state == "connected"
    assert rig.live.pids() == [pid]  # connected, the same worker
    assert rig.role("gate").readings[0].value is None  # the readings stopped
    assert refused(rig.live.walks.set, "gate", "1") == Problem("busy", {"name": "m1:a"})
    assert refused(rig.live.zeroing.zero) == Problem("paused")
    # a run of someone else may begin now: the instrument has no run of ours
    run = [{"name": "m1:a", "channel": "a", "kind": "SourceMeter", "limits": FULL}]
    instruments = rig.live.instruments
    instruments.request("m1", "run.begin", run="theirs", bindings=run)
    instruments.request("m1", "run.end", run="theirs")
    rig.live.loans.resume_live()
    rig.wait_until(
        lambda v: not v.paused and rig.role("gate").readings[0].value is not None,
        what="the readings to come back",
    )
    assert rig.view().ready
    rig.live.walks.set("gate", "0.5")
    rig.wait_until(lambda v: rig.role("gate").walk is None)
    assert rig.voltages("m1") == [("a", 0.5)]


def test_a_pause_is_refused_while_a_walk_or_a_zero_goes_on_or_a_channel_is_off_zero(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
    ).open()
    rig.connected("m1")
    rig.wait_until(lambda v: rig.role("gate").readings[0].value is not None)
    rig.waits.hold(2)
    rig.live.walks.set("gate", "2")
    rig.waits.wait_for_steps(2)
    assert refused(rig.live.loans.pause_live) == Problem("busy", {"name": "m1:a"})
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("gate").walk is None)
    assert refused(rig.live.loans.pause_live) == Problem(
        "output-not-zero", {"role": "m1:a", "value": 2.0}
    )
    assert not rig.view().paused
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zeroing.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    assert refused(rig.live.loans.pause_live) == Problem("zeroing")
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero to end")
    assert rig.live.loans.pause_live().wait(support.WAIT)  # at zero: allowed
    rig.live.loans.resume_live()
    assert rig.voltages("m1")[-1] == ("a", 0.0)


# threads that never block


def timed(calls):
    """Run each (name, callable); none may take longer than QUICK."""
    for name, call in calls:
        start = time.monotonic()
        try:
            call()
        except Refused:
            pass
        took = time.monotonic() - start
        assert took < QUICK, f"{name} took {took:.2f} s"


def everything(rig, spare, with_zero=True):
    """Every public action, aimed at instruments that are not the stuck one."""
    live = rig.live
    return [
        ("view", live.view),
        (
            "add_instrument",
            lambda: live.connections.add_instrument(
                f"x{time.monotonic_ns()}", "file-source-meter", "a"
            ),
        ),
        ("set_limit", lambda: live.channels.set_limit("drain", "max_voltage", "5")),
        ("warn", lambda: live.channels.warn("drain")),
        ("cancel_warning", lambda: live.channels.cancel_warning("drain")),
        ("accept", lambda: live.channels.accept("drain")),
        ("set", lambda: live.walks.set("drain", "1")),
        ("stop", lambda: live.walks.stop("drain")),
        ("search", live.connections.search),
        ("cancel_search", live.connections.cancel_search),
        ("rename", lambda: live.connections.rename_instrument(spare, spare + "x")),
        (
            "set_address",
            lambda: live.connections.set_address(
                spare + "x", str(rig.tmp_path / "elsewhere")
            ),
        ),
        ("connect all", live.connections.connect),
        ("disconnect spare", lambda: live.connections.disconnect(spare + "x")),
        ("pause", live.loans.pause_live),
        ("resume", live.loans.resume_live),
    ] + ([("zero", live.zeroing.zero)] if with_zero else [])


def test_nothing_blocks_while_a_driver_never_answers_its_connect(make_rig, tmp_path):
    (tmp_path / "m1").mkdir()
    support.filemeter.set_flags(tmp_path / "m1", hang=["connect"])
    rig = make_rig(
        instruments=[
            instrument(tmp_path, "m1", connect_timeout=30.0),
            instrument(tmp_path, "m2"),
        ],
        roles=project(gate="m1:a", drain=("m2:a", FULL)),
    )
    start = time.monotonic()
    rig.open()
    assert time.monotonic() - start < QUICK
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "connecting", what="the connect"
    )
    rig.connected("m2")
    timed(everything(rig, "m2", with_zero=False))  # a zero would wait for m1
    start = time.monotonic()
    rig.live.connections.disconnect("m1")  # not refused: nothing is zeroing
    assert time.monotonic() - start < QUICK
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "not connected",
        what="the stuck connect to end when asked",
    )
    start = time.monotonic()
    rig.live.connections.remove_instrument("m1")
    assert time.monotonic() - start < QUICK


def test_nothing_blocks_while_another_instruments_environment_builds(
    make_rig, tmp_path, monkeypatch
):
    real = environments.ensure
    gate, started = threading.Event(), threading.Event()

    def slow(plugin, folder, **kwargs):
        if plugin == "sim-source-meter":
            started.set()
            assert gate.wait(support.WAIT * 2)
        return real(plugin, folder, **kwargs)

    monkeypatch.setattr(
        environments, "is_ready", lambda plugin, folder: plugin != "sim-source-meter"
    )
    monkeypatch.setattr(environments, "ensure", slow)
    sim = instrument_files.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig = make_rig(
        instruments=[sim, instrument(tmp_path, "m2")],
        roles=project(gate="sim1:a", drain=("m2:a", FULL)),
        simulated=True,
    ).open()
    rig.wait_until(lambda v: rig.instrument_view("sim1").state == "preparing")
    assert started.wait(support.WAIT)
    rig.connected("m2")
    timed(everything(rig, "m2"))
    assert rig.instrument_view("sim1").state == "preparing"
    gate.set()
    rig.connected("sim1")


def test_nothing_blocks_during_a_long_walk_and_a_stop_ends_it(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", {**FULL, "max_step": 0.01}), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    rig.waits.hold(5)
    rig.live.walks.set("gate", "9")
    rig.waits.wait_for_steps(5)
    timed(everything(rig, "m2", with_zero=False))
    rig.waits.release()
    rig.live.walks.stop("gate")
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the stop")
    assert rig.voltages("m1")[-1][1] == 0.0


@pytest.mark.parametrize("suffix", ["", "  ", "\t"])
def test_add_instrument_refuses_an_address_another_one_has(make_rig, tmp_path, suffix):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    taken = str(tmp_path / "m1") + suffix
    assert refused(
        rig.live.connections.add_instrument, "new", "file-source-meter", f" {taken}"
    ) == Problem("address-in-use", {"instrument": "m1"})
    assert files(rig) == before
    assert [i.name for i in rig.view().instruments] == ["m1", "m2"]


def test_a_hidden_simulated_instrument_holds_its_address_too(make_rig, tmp_path):
    sim = instrument_files.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), sim],
        roles=project(),
        simulated=False,
    ).open()
    assert [i.name for i in rig.view().instruments] == ["m1"]
    # the simulated driver is refused first while they are off, and nothing leaks
    assert refused(
        rig.live.connections.add_instrument, "x", "sim-source-meter", "SIM::1"
    ).code == ("unknown-driver")
    # and the check itself looks at the whole file, shown or not
    rig.live.connections.add_instrument("x", "file-source-meter", "SIM::1")
    assert rig.instrument_view("x").address == "SIM::1"


def test_set_address_refuses_an_address_another_one_has(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    assert refused(
        rig.live.connections.set_address, "m2", f"  {tmp_path / 'm1'} "
    ) == Problem("address-in-use", {"instrument": "m1"})
    assert files(rig) == before
    assert rig.instrument_view("m2").address == str(tmp_path / "m2")


def test_set_address_to_its_own_address_is_still_nothing(make_rig, tmp_path):
    rig = two_meters(make_rig, tmp_path)
    before = files(rig)
    rig.live.connections.set_address("m1", str(tmp_path / "m1"))
    assert files(rig) == before


def test_a_connect_asked_right_after_a_disconnect_wins(make_rig, tmp_path, monkeypatch):
    rig = two_meters(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.connected("m1")
    agent = rig.live.walks.agents["m1"]
    entered, let_go = hold_disconnect(rig, monkeypatch)
    rig.live.connections.disconnect("m1")
    assert entered.wait(support.WAIT)
    rig.live.connections.connect("m1")  # asked before the disconnect is done
    rig.wait_until(lambda v: agent.ops == 1, what="the connect to find it connected")
    let_go.set()
    rig.wait_until(lambda v: agent.ops == 0, what="both done")
    rig.connected("m1")


def hold_disconnect(rig, monkeypatch):
    """Make the next disconnects wait: (set once one is asked, set it to let them go)."""
    # not the first connect, which parts too if a disconnect is asked before it has ended
    agents = rig.live.walks.agents.values()
    rig.wait_until(lambda v: not any(a.ops for a in agents), what="connected")
    instruments = rig.live.connections.instruments
    real = instruments.disconnect
    entered, let_go = threading.Event(), threading.Event()

    def held(name):
        entered.set()
        assert let_go.wait(support.WAIT)
        real(name)

    monkeypatch.setattr(instruments, "disconnect", held)
    return entered, let_go


@pytest.mark.parametrize("way", ["disconnect", "address"])
def test_no_output_is_raised_while_the_instrument_is_parting(
    make_rig, tmp_path, monkeypatch, way
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=("m1:a", FULL)))
    rig.connected("m1")
    c, agent = rig.live.connections, rig.live.walks.agents["m1"]
    if way == "disconnect":
        entered, let_go = hold_disconnect(rig, monkeypatch)
        c.disconnect("m1")
        assert entered.wait(support.WAIT)
        c.connect("m1")  # wanted again, but the disconnect still comes first
    else:
        real = c.instruments.replace
        entered, let_go = threading.Event(), threading.Event()

        def held(*args):
            entered.set()
            assert let_go.wait(support.WAIT)
            real(*args)

        monkeypatch.setattr(c.instruments, "replace", held)
        c.set_address("m1", str(tmp_path / "other"))
        assert entered.wait(support.WAIT)
    assert refused(rig.live.walks.set, "gate", "1") == Problem(
        "not-connected", {"instrument": "m1"}
    )
    let_go.set()
    rig.wait_until(lambda v: agent.ops == 0, what="all done")
    rig.connected("m1")
    rig.wait_until(lambda v: agent.run_id is not None, what="the run")
    rig.live.walks.set("gate", "1")


def test_a_reconnect_does_not_keep_the_old_instruments_run(
    make_rig, tmp_path, monkeypatch
):
    rig = two_meters(make_rig, tmp_path, roles=project(gate=("m1:a", FULL)))
    rig.connected("m1")
    agent = rig.live.walks.agents["m1"]
    rig.wait_until(lambda v: agent.run_id is not None, what="the run")
    instruments = rig.live.connections.instruments
    real = instruments.connect
    reconnecting = threading.Event()
    runs = []

    def connect(name, **kwargs):
        runs.append(agent.run_id)
        reconnecting.set()
        real(name, **kwargs)

    entered, let_go = hold_disconnect(rig, monkeypatch)
    with agent.lock:  # the instrument's thread does not see the gap
        rig.live.connections.disconnect("m1")
        assert entered.wait(support.WAIT)
        rig.live.connections.connect("m1")
        rig.wait_until(lambda v: agent.ops == 1, what="the connect to be done")
        monkeypatch.setattr(instruments, "connect", connect)
        let_go.set()
        reconnecting.wait(2)  # it may not come before this lock is free
    assert reconnecting.wait(support.WAIT)
    assert runs == [None]
