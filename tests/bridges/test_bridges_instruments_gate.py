"""The gate of the project: every way out closes the instruments first, and is made only when it closed safely."""

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from nanoapp_core import instrument_files
from nanoapp_sdk.problem import Problem
from nanoapp_core.live.views import NotSafe
from nanoapp_core.settings import instruments_path

from nanoapp.bridges.instruments import feed as feed_module, life as life_module
from nanoapp.bridges import settings as settings_module
from tests.bridges.test_bridges_instruments_actions import seen, seen_problems
from tests.bridges_support import (
    FakeFactory,
    Set,
    enter_project,
    make_project,
    settle,
    until,
)

pytest_plugins = ("tests.bridges_support",)


def opened(bridges: Set, factory: FakeFactory) -> Any:
    enter_project(bridges, "g")
    until(lambda: bridges.instruments.active, what="the instruments to open")
    return factory.live


class Way(NamedTuple):
    """A way out of the project: asks it, and shows it was made."""

    name: str
    ask: Callable[[Set, Path], Any]
    made: Callable[[Set, Path], bool]
    project: bool = True

    def __repr__(self) -> str:
        return self.name


def other_user(bridges: Set) -> str:
    return next(
        u["folder"] for u in bridges.users.users if u["folder"] != bridges.shell.user
    )


def no_project(b: Set, tmp: Path) -> bool:
    return b.shell.project == ""


def in_h(b: Set, tmp: Path) -> bool:
    return b.shell.project == "h"


def other_user_chosen(b: Set, tmp: Path) -> bool:
    return b.shell.user == OTHER["user"]


WAYS = [
    Way("leave", lambda b, tmp: b.instruments.leave(), no_project),
    Way("leaveProject", lambda b, tmp: b.shell.leaveProject(), no_project),
    Way("chooseProject", lambda b, tmp: b.shell.chooseProject("h"), in_h),
    Way(
        "chooseUser",
        lambda b, tmp: b.shell.chooseUser(other_user(b)),
        other_user_chosen,
    ),
    Way(
        "leaveUser",
        lambda b, tmp: b.shell.leaveUser(),
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "finder-project",
        lambda b, tmp: b.finder.go(
            {"kind": "project", "user": b.shell.user, "project": "h"}
        ),
        in_h,
    ),
    Way(
        "finder-user",
        lambda b, tmp: b.finder.go({"kind": "user", "user": other_user(b)}),
        lambda b, tmp: other_user_chosen(b, tmp) and no_project(b, tmp),
    ),
    Way(
        "remove-user",
        lambda b, tmp: b.users.remove(b.shell.user, 0),
        lambda b, tmp: b.shell.user == "",
    ),
    Way("remove-project", lambda b, tmp: b.projects.remove("g", 0), no_project),
    Way(
        "data-folder",
        lambda b, tmp: b.settings.setDataFolder(str(tmp / "elsewhere")),
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "simulated",
        lambda b, tmp: b.settings.setShowSimulated(True),
        lambda b, tmp: b.settings.showSimulated is True,
        project=False,
    ),
]
OTHER = {}


def prepared(instruments_set: Set, fake_live: FakeFactory, trashed: Any = None) -> Any:
    """A user in project `g`, a second project and a second user, instruments open."""
    first = instruments_set.users.create("first")
    OTHER["user"] = instruments_set.users.create("second")
    assert instruments_set.shell.chooseUser(first)
    make_project(instruments_set, "h")
    enter_project(instruments_set, "g")
    until(lambda: instruments_set.instruments.active, what="the instruments to open")
    return fake_live.live


def gone_for_good(instruments_set: Set, fake_live: FakeFactory, live: Any) -> None:
    """The instruments closed once, after zero, and no other one opened project."""
    assert live.called("close") == [()]
    assert live.calls.index(("zero",)) < live.calls.index(("close",))


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_way_out_waits_for_the_close_and_is_made_after_it(
    instruments_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    zero_gate, close_gate = threading.Event(), threading.Event()
    fake_live.setup = lambda live: (
        setattr(live, "zero_gate", zero_gate),
        setattr(live, "close_gate", close_gate),
    )
    live = prepared(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    where = (instruments_set.shell.user, instruments_set.shell.project)
    way.ask(instruments_set, tmp_path)
    until(lambda: live.called("zero"), what="the zero start")
    settle()
    assert instruments_.closing and instruments_.active and not instruments_.stuck
    assert live.called("close") == [] and not way.made(instruments_set, tmp_path)
    zero_gate.set()
    until(lambda: live.closing.is_set(), what="the close to start")
    assert (instruments_set.shell.user, instruments_set.shell.project) == where
    assert instruments_.closing and not way.made(instruments_set, tmp_path)
    close_gate.set()
    until(lambda: way.made(instruments_set, tmp_path), what="the way out")
    assert live.closed.is_set()
    gone_for_good(instruments_set, fake_live, live)
    assert not instruments_.closing and instruments_.notSafe == []


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_stuck_zero_keeps_the_instruments_open_and_the_change_pending(
    instruments_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(instruments_set, fake_live)
    live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    where = (instruments_set.shell.user, instruments_set.shell.project)
    instruments_ = instruments_set.instruments
    stuck, left = seen(instruments_.leaveStuck), seen(instruments_.left)
    way.ask(instruments_set, tmp_path)
    until(lambda: stuck, what="leaveStuck")
    settle()
    assert (instruments_set.shell.user, instruments_set.shell.project) == where
    assert not way.made(instruments_set, tmp_path) and not left
    assert [e["problem"]["code"] for e in instruments_.notSafe] == ["lost-at"]
    assert instruments_.notSafe[0]["value"] == "2.000"
    # Open and connected: nothing was closed, released or opened again.
    assert instruments_.active and instruments_.stuck and not instruments_.closing
    assert live.called("close") == [] and len(fake_live.made) == 1
    # Leave anyway: the instruments close (once) and the change is made. The simulated switch
    # opens the same project again, so it has no way past the zero: Try again.
    instruments_.leaveAnyway()
    if not way.project:
        assert live.called("close") == [] and instruments_.stuck
        live.zero_not_safe = ()
        instruments_.leave()
    until(lambda: way.made(instruments_set, tmp_path), what="the way out")
    gone_for_good(instruments_set, fake_live, live)
    assert instruments_.notSafe == [] and not instruments_.stuck
    if way.project:
        until(lambda: left, what="left")
    else:  # the project stays and the instruments open with the new setting
        until(lambda: len(fake_live.made) == 2 and instruments_.active)
        assert fake_live.made[1].kwargs["simulated"] is True


def test_a_zero_that_raises_is_stuck_too(
    instruments_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path
) -> None:
    way = WAYS[0]
    live = prepared(instruments_set, fake_live)
    live.refuse["zero"] = RuntimeError("the driver died")
    instruments_ = instruments_set.instruments
    stuck = seen(instruments_.leaveStuck)
    way.ask(instruments_set, tmp_path)
    until(lambda: stuck, what="leaveStuck")
    assert not way.made(instruments_set, tmp_path) and instruments_.active
    (entry,) = instruments_.notSafe
    assert entry["problem"]["code"] == "zero-failed"
    assert entry["problem"]["facts"] == {"detail": "RuntimeError: the driver died"}
    assert live.called("close") == []
    instruments_.leaveAnyway()
    until(lambda: way.made(instruments_set, tmp_path), what="the way out")


@pytest.mark.parametrize(
    "again", ["chooseProject-then-leave", "leaveProject-then-chooseProject"]
)
def test_asking_for_another_way_while_stuck_tries_the_zero_with_that_change(
    instruments_set: Set, fake_live: FakeFactory, again: str
) -> None:
    live = opened(instruments_set, fake_live)
    make_project(instruments_set, "h")
    live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    instruments_ = instruments_set.instruments
    stuck = seen(instruments_.leaveStuck)
    first, second = (
        (lambda: instruments_set.shell.chooseProject("h"), instruments_.leave)
        if again.startswith("chooseProject")
        else (
            instruments_set.shell.leaveProject,
            lambda: instruments_set.shell.chooseProject("h"),
        )
    )
    first()
    until(lambda: stuck)
    live.zero_not_safe = ()
    second()  # "Try again" on the sheet, or a new way: the change asked last is made
    until(lambda: instruments_set.shell.project == "h", what="the other project")
    assert live.called("zero") == [(), ()] and live.called("close") == [()]


def test_stay_drops_the_change_and_goes_back_to_the_open_instruments(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    instruments_ = instruments_set.instruments
    stuck, left = seen(instruments_.leaveStuck), seen(instruments_.left)
    changes = seen(instruments_.activeChanged)
    instruments_.leave()
    until(lambda: stuck)
    instruments_.cancelLeave()
    settle()
    # The same instruments, connected: not reopened, not closed, nothing lost.
    assert [e["problem"]["code"] for e in instruments_.notSafe] == [
        "lost-at"
    ]  # the instruments' own truth
    assert instruments_.active and not instruments_.stuck and not instruments_.closing
    assert instruments_set.shell.project == "g" and not left and not changes
    assert len(fake_live.made) == 1 and live.called("close") == []
    assert live.called("open") == [()]
    # No change is pending any more: it is not made behind the user's back.
    live.fire("roles")
    settle()
    assert instruments_set.shell.project == "g"
    # The user can try again later; this time it works.
    live.zero_not_safe = ()
    instruments_.leave()
    until(lambda: left, what="left")
    assert live.called("close") == [()] and len(fake_live.made) == 1


def test_a_close_that_raises_is_said_once_after_the_change(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    live.close_error = RuntimeError("the driver died")
    instruments_ = instruments_set.instruments
    told = seen_problems(instruments_.refusedProblem)
    instruments_.leave()
    until(lambda: told, what="the message")
    settle()
    assert instruments_set.shell.project == ""
    assert told == [
        ("leave", "close-failed", {"detail": "RuntimeError: the driver died"})
    ]


@pytest.mark.parametrize("way", WAYS[:3] + WAYS[-1:], ids=repr)
def test_a_close_that_fails_is_said_once_for_every_way_out(
    instruments_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(instruments_set, fake_live)
    live.not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    instruments_ = instruments_set.instruments
    told = seen_problems(instruments_.refusedProblem)
    way.ask(instruments_set, tmp_path)
    until(lambda: way.made(instruments_set, tmp_path), what="the way out")
    until(lambda: any(t[0] == "leave" for t in told), what="the message")
    settle()
    assert [t for t in told if t[0] == "leave"] == [
        ("leave", "close-unconfirmed", {"channels": ["gate smu1:a"]})
    ]
    assert not instruments_.stuck and instruments_.notSafe == []


def test_leave_anyway_with_a_close_that_fails_says_it_once(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    live.not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    instruments_ = instruments_set.instruments
    stuck, told = (
        seen(instruments_.leaveStuck),
        seen_problems(instruments_.refusedProblem),
    )
    instruments_.leave()
    until(lambda: stuck)
    assert told == []  # stuck says it on the sheet, not as a message
    instruments_.leaveAnyway()
    until(lambda: told, what="the message")
    settle()
    assert instruments_set.shell.project == "" and len(told) == 1
    assert told[0] == ("leave", "close-unconfirmed", {"channels": ["gate smu1:a"]})


def test_the_last_request_wins_and_there_is_one_close(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    zero_gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "zero_gate", zero_gate)
    live = prepared(instruments_set, fake_live)
    make_project(instruments_set, "h")
    instruments_set.shell.leaveProject()
    until(lambda: live.called("zero"))
    instruments_set.shell.chooseProject(
        "h"
    )  # replaces leave; no second zero, no second close
    zero_gate.set()
    until(lambda: instruments_set.shell.project == "h", what="the last request")
    settle()
    assert live.called("zero") == [()] and live.called("close") == [()]


def test_a_zero_that_never_ends_is_stuck_after_the_wait_and_can_be_tried_again(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "zero_gate", gate)
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    stuck, left = seen(instruments_.leaveStuck), seen(instruments_.left)
    instruments_.leave()
    until(lambda: stuck, what="the wait to end")
    assert instruments_.notSafe[0]["problem"]["code"] == "zero-failed"
    assert instruments_.notSafe[0]["problem"]["facts"] == {
        "detail": Problem("late").to_json()
    }
    assert (
        instruments_set.shell.project == "g"
        and instruments_.active
        and not instruments_.closing
    )
    assert live.called("close") == []
    gate.set()  # the zero ends meanwhile
    instruments_.leave()
    until(lambda: left, what="left")
    assert live.called("close") == [()]


def test_a_close_that_never_ends_leaves_after_the_wait_and_says_so(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    told, left = seen_problems(instruments_.refusedProblem), seen(instruments_.left)
    instruments_.leave()
    until(lambda: told, what="the wait to end")
    assert told == [("leave", "close-failed", {"detail": Problem("late").to_json()})]
    assert instruments_set.shell.project == "" and left and not instruments_.closing
    gate.set()  # the thread's close ends; nothing comes of it
    until(lambda: live.closed.is_set())
    settle()
    assert (
        instruments_.notSafe == []
        and instruments_set.shell.project == ""
        and len(told) == 1
    )


# Leaving while the instruments open.


def test_leaving_during_the_open_goes_at_once_and_the_instruments_close_behind(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    enter_project(instruments_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    live = fake_live.live
    instruments_ = instruments_set.instruments
    left = seen(instruments_.left)
    instruments_.leave()
    assert instruments_set.shell.project == "" and left == [()]  # no wait for the open
    assert (
        not instruments_.opening
        and not instruments_.active
        and not instruments_.closing
    )
    assert live.called("close") == []  # the open has not returned yet
    gate.set()
    until(lambda: live.closed.is_set(), what="the half-opened instruments to close")
    settle()
    assert live.called("close") == [()] and not instruments_.active
    assert len(fake_live.made) == 1


def test_another_project_during_the_open_opens_that_one_and_closes_the_first(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    make_project(instruments_set, "x") if instruments_set.shell.user else None
    enter_project(instruments_set, "g")
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    first = fake_live.live
    make_project(instruments_set, "h")
    instruments_set.shell.chooseProject("h")
    until(lambda: len(fake_live.made) == 2, what="the second instruments")
    gate.set()
    until(lambda: first.closed.is_set() and instruments_set.instruments.active)


# A callback of a set of instruments that is gone.


def test_a_late_callback_of_the_first_instruments_do_not_touch_the_second(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    from dataclasses import replace

    from tests.bridges.test_bridges_instruments_view import instrument

    first = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    instruments_.leave()
    until(lambda: not instruments_.active and instruments_set.shell.project == "")
    enter_project(instruments_set, "g")
    until(lambda: instruments_.active and len(fake_live.made) == 2)
    second = fake_live.live
    second.current = replace(second.current, instruments=(instrument(),))
    assert instruments_.instruments == []  # the second has not said anything yet
    thread = threading.Thread(target=first.fire, args=("instruments",))
    thread.start()
    thread.join()
    settle()
    assert instruments_.instruments == []  # the first's callback is not the second's
    second.fire("instruments")
    until(lambda: len(instruments_.instruments) == 1, what="the second's own callback")


# Unexpected failures.


def test_a_conversion_that_fails_keeps_the_last_good_data_and_says_so(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from tests.bridges.test_bridges_instruments_view import instrument

    live = opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    live.current = replace(live.current, instruments=(instrument(),))
    live.fire("instruments")
    until(lambda: len(instruments_.instruments) == 1)
    real = feed_module.convert

    def broken(*args: Any) -> Any:
        raise OverflowError("boom")

    monkeypatch.setattr(feed_module, "convert", broken)
    problems = seen(instruments_.problemsChanged)
    live.fire("instruments")
    until(lambda: problems, what="the problem")
    assert [(p["code"], p["facts"]) for p in instruments_.problems] == [
        ("internal", {"detail": "OverflowError: boom"})
    ]
    assert len(instruments_.instruments) == 1  # the last good ones
    monkeypatch.setattr(feed_module, "convert", real)
    live.fire("instruments")
    until(lambda: instruments_.problems == [], what="the problem to go")


# Names.


def test_a_name_hidden_in_the_file_is_never_suggested(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    path = instruments_path(instruments_set.context.folders.settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = {
        "instrument1": instrument_files.Instrument(
            "instrument1", "sim-source-meter", "SIM::1", {}, {}
        ),
        "x": instrument_files.Instrument(
            "x", "keithley-2400", "GPIB0::25::INSTR", {}, {}, aliases=("instrument2",)
        ),
    }
    instrument_files.save_instruments(path, kept)
    opened(
        instruments_set, fake_live
    )  # the fake shows none of them, as with simulated off
    assert instruments_set.instruments.instruments == []
    assert instruments_set.instruments.suggestName("sim-source-meter") == "instrument3"
    instruments_set.instruments.renameInstrument(
        "instrument3", "z"
    )  # it stays an alias of z
    assert instruments_set.instruments.suggestName("sim-source-meter") == "instrument4"


# The simulated switch.


def test_a_simulated_switch_that_cannot_be_saved_changes_nothing(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened(instruments_set, fake_live)
    instruments_ = instruments_set.instruments
    refused = seen_problems(instruments_.refusedProblem)
    changed = seen(instruments_set.settings.showSimulatedChanged)

    def broken(*args: Any) -> None:
        raise PermissionError(13, "read-only")

    monkeypatch.setattr(settings_module, "write_settings", broken)
    instruments_set.settings.setShowSimulated(True)
    until(lambda: refused, what="the refusal")
    assert refused == [("setShowSimulated", "os-error", {"reason": "read-only"})]
    assert instruments_set.settings.showSimulated is False and not changed
    assert instruments_set.context.settings.simulated is False
    until(
        lambda: len(fake_live.made) == 2 and instruments_.active
    )  # the instruments are back as it was
    assert fake_live.made[1].kwargs["simulated"] is False


# Quitting.


def test_quitting_ends_the_workers_by_pid_when_a_job_does_not_end(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.open_gate = gate
        live.worker_pids = [sleeper.pid]

    fake_live.setup = setup
    try:
        enter_project(instruments_set)
        until(lambda: fake_live.made and fake_live.live.opened.is_set())
        instruments_set.instruments.shutdown()  # the open is stuck: the worker is ended by its pid
        assert sleeper.wait(10) != 0  # ended by a signal (our child: reaped by wait)
        gate.set()
        until(
            lambda: fake_live.live.closed.is_set(), what="the late instruments to close"
        )
    finally:
        gate.set()
        if sleeper.poll() is None:
            sleeper.kill()
            sleeper.wait(10)
