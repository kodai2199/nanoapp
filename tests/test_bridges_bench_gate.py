"""The gate of the group: every way out closes the bench first, and is made only when it closed safely."""

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges import bench as bench_module
from nanoapp.bridges import settings as settings_module
from nanoapp_core import bench
from nanoapp_core.live import NotSafe
from nanoapp_core.settings import instruments_path

from tests.bridges_support import (
    FakeFactory,
    Set,
    enter_group,
    make_group,
    settle,
    until,
)

pytest_plugins = ("tests.bridges_support",)


def seen(signal: Any) -> list[tuple[Any, ...]]:
    found: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: found.append(args))
    return found


def opened(bridges: Set, factory: FakeFactory) -> Any:
    enter_group(bridges, "g")
    until(lambda: bridges.bench.active, what="the bench to open")
    return factory.live


class Way:
    """A way out of the group: what asks for it, and what shows it was made."""

    def __init__(
        self,
        name: str,
        ask: Callable[[Set, Path], Any],
        made: Callable[[Set, Path], bool],
        group: bool = True,
    ) -> None:
        self.name = name
        self.ask = ask
        self.made = made
        self.group = group

    def __repr__(self) -> str:
        return self.name


def other_user(bridges: Set) -> str:
    return next(
        u["folder"] for u in bridges.users.users if u["folder"] != bridges.shell.user
    )


WAYS = [
    Way("leave", lambda b, tmp: b.bench.leave(), lambda b, tmp: b.shell.group == ""),
    Way(
        "leaveGroup",
        lambda b, tmp: b.shell.leaveGroup(),
        lambda b, tmp: b.shell.group == "",
    ),
    Way(
        "chooseGroup",
        lambda b, tmp: b.shell.chooseGroup("h"),
        lambda b, tmp: b.shell.group == "h",
    ),
    Way(
        "chooseUser",
        lambda b, tmp: b.shell.chooseUser(other_user(b)),
        lambda b, tmp: b.shell.user == other_user_of(b),
    ),
    Way(
        "leaveUser",
        lambda b, tmp: b.shell.leaveUser(),
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "finder-group",
        lambda b, tmp: b.finder.go(
            {"kind": "group", "user": b.shell.user, "group": "h"}
        ),
        lambda b, tmp: b.shell.group == "h",
    ),
    Way(
        "finder-user",
        lambda b, tmp: b.finder.go({"kind": "user", "user": other_user(b)}),
        lambda b, tmp: b.shell.user == other_user_of(b) and b.shell.group == "",
    ),
    Way(
        "remove-user",
        lambda b, tmp: b.users.remove(b.shell.user, 0),
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "remove-group",
        lambda b, tmp: b.groups.remove("g", 0),
        lambda b, tmp: b.shell.group == "",
    ),
    Way(
        "data-folder",
        lambda b, tmp: b.settings.setDataFolder(str(tmp / "elsewhere")),
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "simulated",
        lambda b, tmp: b.settings.setShowSimulated(True),
        lambda b, tmp: b.settings.showSimulated is True,
        group=False,
    ),
]
OTHER = {}


def other_user_of(bridges: Set) -> str:
    return OTHER["user"]


def prepared(bench_set: Set, fake_live: FakeFactory, trashed: Any = None) -> Any:
    """A user in group `g` with a second group and a second user, the bench open."""
    first = bench_set.users.create("first")
    OTHER["user"] = bench_set.users.create("second")
    assert bench_set.shell.chooseUser(first)
    make_group(bench_set, "h")
    enter_group(bench_set, "g")
    until(lambda: bench_set.bench.active, what="the bench to open")
    return fake_live.live


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_way_out_waits_for_the_close_and_is_made_after_it(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    live = prepared(bench_set, fake_live)
    where = (bench_set.shell.user, bench_set.shell.group)
    way.ask(bench_set, tmp_path)
    until(lambda: live.closing.is_set(), what="the close to start")
    assert (bench_set.shell.user, bench_set.shell.group) == where  # nothing yet
    assert bench_set.bench.closing and not way.made(bench_set, tmp_path)
    gate.set()
    until(lambda: way.made(bench_set, tmp_path), what="the way out")
    assert live.closed.is_set()


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_stuck_close_stops_the_way_out_until_leave_anyway(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(bench_set, fake_live)
    live.not_safe = (NotSafe("gate", "smu1:a", "did not answer"),)
    where = (bench_set.shell.user, bench_set.shell.group)
    bench_ = bench_set.bench
    stuck, left = seen(bench_.leaveStuck), seen(bench_.left)
    way.ask(bench_set, tmp_path)
    until(lambda: stuck, what="leaveStuck")
    settle()
    assert (bench_set.shell.user, bench_set.shell.group) == where
    assert not way.made(bench_set, tmp_path) and not left
    assert [e["reason"] for e in bench_.notSafe] == ["did not answer"]
    assert not bench_.active and not bench_.closing and len(fake_live.made) == 1
    bench_.leaveAnyway()
    assert way.made(bench_set, tmp_path)
    assert bench_.notSafe == []
    if way.group:
        until(lambda: left, what="left")
    else:  # the group stays and its bench opens again with the new setting
        until(lambda: len(fake_live.made) == 2 and bench_.active)
        assert fake_live.made[1].kwargs["simulated"] is True


@pytest.mark.parametrize("way", WAYS[:3] + WAYS[-2:], ids=repr)
def test_a_close_that_raises_is_not_safe(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(bench_set, fake_live)
    live.close_error = RuntimeError("the driver died")
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    way.ask(bench_set, tmp_path)
    until(lambda: stuck, what="leaveStuck")
    assert not way.made(bench_set, tmp_path)
    (entry,) = bench_.notSafe
    assert entry["reason"] == "close-failed"
    assert entry["detail"] == "RuntimeError: the driver died"
    bench_.leaveAnyway()
    assert way.made(bench_set, tmp_path)


def test_asking_again_after_a_stuck_close_tries_again(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.not_safe = (NotSafe("gate", "smu1:a", "did not answer"),)
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    bench_.leave()
    until(lambda: stuck)
    bench_.leave()  # the same action: the close is tried again, still stuck
    until(lambda: len(stuck) == 2)
    assert live.called("close") == [(), ()] and bench_set.shell.group == "g"
    live.not_safe = ()  # the channel was made safe meanwhile
    bench_.leave()
    until(lambda: bench_set.shell.group == "")
    assert bench_.notSafe == [] and len(stuck) == 2


def test_the_last_request_wins_and_a_stuck_one_is_replaced(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    live = prepared(bench_set, fake_live)
    make_group(bench_set, "h")
    bench_set.shell.leaveGroup()
    until(lambda: live.closing.is_set())
    bench_set.shell.chooseGroup("h")  # replaces the leave; no second close
    gate.set()
    until(lambda: bench_set.shell.group == "h", what="the last request")
    settle()
    assert live.called("close") == [()]


def test_cancel_leave_drops_the_change_and_opens_the_bench_again(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.not_safe = (NotSafe("gate", "smu1:a", "did not answer"),)
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    bench_.leave()
    until(lambda: stuck)
    bench_.cancelLeave()
    until(lambda: len(fake_live.made) == 2 and bench_.active, what="the new bench")
    assert bench_.notSafe == [] and bench_set.shell.group == "g"


def test_a_close_that_never_ends_is_stuck_after_the_wait(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bench_module, "CLOSE_WAIT", 0.2)
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    live = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    bench_.leave()
    until(lambda: stuck, what="the wait to end")
    assert bench_.notSafe[0]["reason"] == "close-failed"
    assert bench_.notSafe[0]["detail"] == "did not finish in time"
    assert bench_set.shell.group == "g" and not bench_.closing
    bench_.leaveAnyway()
    assert bench_set.shell.group == ""
    gate.set()  # the thread of the close ends; nothing comes of it
    until(lambda: live.closed.is_set())
    settle()
    assert bench_.notSafe == [] and bench_set.shell.group == ""


# Leaving while the bench opens.


def test_leaving_during_the_open_goes_at_once_and_the_bench_closes_behind(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    enter_group(bench_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    live = fake_live.live
    bench_ = bench_set.bench
    left = seen(bench_.left)
    bench_.leave()
    assert bench_set.shell.group == "" and left == [()]  # no wait for the open
    assert not bench_.opening and not bench_.active and not bench_.closing
    assert live.called("close") == []  # the open has not returned yet
    gate.set()
    until(lambda: live.closed.is_set(), what="the half-opened bench to close")
    settle()
    assert live.called("close") == [()] and not bench_.active
    assert len(fake_live.made) == 1


def test_leaving_during_an_open_that_fails_shows_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.open_gate = gate
        live.open_error = RuntimeError("boom")

    fake_live.setup = setup
    enter_group(bench_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    bench_set.bench.leave()
    gate.set()
    until(lambda: fake_live.live.called("close"), what="the failed open to close")
    settle()
    assert bench_set.bench.problems == []


def test_another_group_during_the_open_opens_that_one_and_closes_the_first(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    make_group(bench_set, "x") if bench_set.shell.user else None
    enter_group(bench_set, "g")
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    first = fake_live.live
    make_group(bench_set, "h")
    bench_set.shell.chooseGroup("h")
    until(lambda: len(fake_live.made) == 2, what="the second bench")
    gate.set()
    until(lambda: first.closed.is_set() and bench_set.bench.active)
    assert fake_live.made[1].kwargs["bench_path"].parent.name == "h"


# A callback of a bench that is gone.


def test_a_late_callback_of_the_first_bench_does_not_touch_the_second(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    from dataclasses import replace

    from tests.test_bridges_bench_view import instrument

    first = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    bench_.leave()
    until(lambda: not bench_.active and bench_set.shell.group == "")
    enter_group(bench_set, "g")
    until(lambda: bench_.active and len(fake_live.made) == 2)
    second = fake_live.live
    second.current = replace(second.current, instruments=(instrument(),))
    assert bench_.instruments == []  # the second has not said anything yet
    thread = threading.Thread(target=first.fire, args=("instruments",))
    thread.start()
    thread.join()
    settle()
    assert bench_.instruments == []  # the first's callback is not the second's
    second.fire("instruments")
    until(lambda: len(bench_.instruments) == 1, what="the second's own callback")


# Unexpected failures.


def test_a_conversion_that_fails_keeps_the_last_good_data_and_says_so(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from tests.test_bridges_bench_view import instrument

    live = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    live.current = replace(live.current, instruments=(instrument(),))
    live.fire("instruments")
    until(lambda: len(bench_.instruments) == 1)
    real = bench_module.convert

    def broken(*args: Any) -> Any:
        raise OverflowError("boom")

    monkeypatch.setattr(bench_module, "convert", broken)
    problems = seen(bench_.problemsChanged)
    live.fire("instruments")
    until(lambda: problems, what="the problem")
    assert bench_.problems == [{"code": "internal", "detail": ["OverflowError: boom"]}]
    assert len(bench_.instruments) == 1  # the last good ones
    monkeypatch.setattr(bench_module, "convert", real)
    live.fire("instruments")
    until(lambda: bench_.problems == [], what="the problem to go")


def test_a_slot_that_fails_inside_is_logged_and_shown(
    bench_set: Set, fake_live: FakeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    opened(bench_set, fake_live)
    bench_ = bench_set.bench
    bench_._known_names = None  # type: ignore[assignment]  (a bug, as a test)
    assert bench_.suggestName("x") == ""
    assert bench_.problems[0]["code"] == "internal"
    assert "suggestName" in caplog.text and "Traceback" in caplog.text
    bench_.zero()  # the bridge works on


# Names.


def test_a_name_hidden_in_the_file_is_never_suggested(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    path = instruments_path(bench_set.context.folders.settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = {
        "instrument1": bench.Instrument(
            "instrument1", "sim-source-meter", "SIM::1", {}, {}
        ),
        "x": bench.Instrument(
            "x", "sim-source-meter", "SIM::2", {}, {}, aliases=("instrument2",)
        ),
    }
    bench.save_instruments(path, kept)
    opened(bench_set, fake_live)  # the fake shows none of them, as with simulated off
    assert bench_set.bench.instruments == []
    assert bench_set.bench.suggestName("sim-source-meter") == "instrument3"
    bench_set.bench.renameInstrument("instrument3", "z")  # it stays an alias of z
    assert bench_set.bench.suggestName("sim-source-meter") == "instrument4"


# The simulated switch.


def test_a_simulated_switch_that_cannot_be_saved_changes_nothing(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened(bench_set, fake_live)
    bench_ = bench_set.bench
    refused = seen(bench_.refused)
    changed = seen(bench_set.settings.showSimulatedChanged)

    def broken(*args: Any) -> None:
        raise PermissionError(13, "read-only")

    monkeypatch.setattr(settings_module, "save_settings", broken)
    bench_set.settings.setShowSimulated(True)
    until(lambda: refused, what="the refusal")
    assert refused == [("setShowSimulated", "os-error", "read-only")]
    assert bench_set.settings.showSimulated is False and not changed
    assert bench_set.context.settings.simulated is False
    until(
        lambda: len(fake_live.made) == 2 and bench_.active
    )  # the bench is back as it was
    assert fake_live.made[1].kwargs["simulated"] is False


def test_a_simulated_switch_that_cannot_be_saved_with_no_bench(
    bench_set: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = seen(bench_set.bench.refused)

    def broken(*args: Any) -> None:
        raise OSError(28, "no space")

    monkeypatch.setattr(settings_module, "save_settings", broken)
    bench_set.settings.setShowSimulated(True)
    assert refused == [("setShowSimulated", "os-error", "no space")]
    assert bench_set.context.settings.simulated is False


# Quitting.


def test_quitting_ends_the_workers_by_pid_when_a_job_does_not_end(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bench_module, "CLOSE_WAIT", 0.2)
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.open_gate = gate
        live.worker_pids = [sleeper.pid]

    fake_live.setup = setup
    try:
        enter_group(bench_set)
        until(lambda: fake_live.made and fake_live.live.opened.is_set())
        bench_set.bench.shutdown()  # the open is stuck: the worker is ended by its pid
        assert sleeper.wait(10) != 0  # ended by a signal (our child: reaped by wait)
        gate.set()
        until(lambda: fake_live.live.closed.is_set(), what="the late bench to close")
    finally:
        gate.set()
        if sleeper.poll() is None:
            sleeper.kill()
            sleeper.wait(10)
