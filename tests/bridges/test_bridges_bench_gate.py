"""The gate of the project: every way out closes the bench first, and is made only when it closed safely."""

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import bench
from nanoapp_sdk.problem import Problem
from nanoapp_core.live.views import NotSafe
from nanoapp_core.settings import instruments_path

from nanoapp.bridges.bench import feed as feed_module, life as life_module
from nanoapp.bridges import settings as settings_module
from tests.bridges.test_bridges_bench_actions import seen_problems
from tests.bridges_support import (
    FakeFactory,
    Set,
    enter_project,
    make_project,
    settle,
    until,
)
from tests.bridges_support import act, make_user

pytest_plugins = ("tests.bridges_support",)


def seen(signal: Any) -> list[tuple[Any, ...]]:
    found: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: found.append(args))
    return found


def opened(bridges: Set, factory: FakeFactory) -> Any:
    enter_project(bridges, "g")
    until(lambda: bridges.bench.active, what="the bench to open")
    return factory.live


class Way:
    """A way out of the project: what asks for it, and what shows it was made."""

    def __init__(
        self,
        name: str,
        ask: Callable[[Set, Path], Any],
        made: Callable[[Set, Path], bool],
        project: bool = True,
    ) -> None:
        self.name = name
        self.ask = ask
        self.made = made
        self.project = project

    def __repr__(self) -> str:
        return self.name


def other_user(bridges: Set) -> str:
    return next(
        u["folder"]
        for u in bridges.users.snapshot["users"]
        if u["folder"] != bridges.shell.user
    )


WAYS = [
    Way("leave", lambda b, tmp: b.bench.leave(), lambda b, tmp: b.shell.project == ""),
    Way(
        "leaveProject",
        lambda b, tmp: b.shell.leaveProject(),
        lambda b, tmp: b.shell.project == "",
    ),
    Way(
        "chooseProject",
        lambda b, tmp: b.shell.chooseProject("h"),
        lambda b, tmp: b.shell.project == "h",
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
        "finder-project",
        lambda b, tmp: b.finder.go(
            {"kind": "project", "user": b.shell.user, "project": "h"}
        ),
        lambda b, tmp: b.shell.project == "h",
    ),
    Way(
        "finder-user",
        lambda b, tmp: b.finder.go({"kind": "user", "user": other_user(b)}),
        lambda b, tmp: b.shell.user == other_user_of(b) and b.shell.project == "",
    ),
    Way(
        "remove-user",
        lambda b, tmp: act(b.users, "remove", folder=b.shell.user, expectedRuns=0),
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "remove-project",
        lambda b, tmp: act(b.projects, "remove", path="g", expectedRuns=0),
        lambda b, tmp: b.shell.project == "",
    ),
    Way(
        "data-folder",
        lambda b, tmp: act(b.settings, "setDataFolder", path=str(tmp / "elsewhere"))[
            "ok"
        ],
        lambda b, tmp: b.shell.user == "",
    ),
    Way(
        "simulated",
        lambda b, tmp: act(b.settings, "setShowSimulated", value=True),
        lambda b, tmp: b.settings.snapshot["showSimulated"] is True,
        project=False,
    ),
]
OTHER = {}


def other_user_of(bridges: Set) -> str:
    return OTHER["user"]


def prepared(bench_set: Set, fake_live: FakeFactory, trashed: Any = None) -> Any:
    """A user in project `g` with a second project and a second user, the bench open."""
    first = make_user(bench_set, "first")
    OTHER["user"] = make_user(bench_set, "second")
    assert bench_set.shell.chooseUser(first)
    make_project(bench_set, "h")
    enter_project(bench_set, "g")
    until(lambda: bench_set.bench.active, what="the bench to open")
    return fake_live.live


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_way_out_waits_for_the_close_and_is_made_after_it(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    live = prepared(bench_set, fake_live)
    where = (bench_set.shell.user, bench_set.shell.project)
    way.ask(bench_set, tmp_path)
    until(lambda: live.closing.is_set(), what="the close to start")
    assert (bench_set.shell.user, bench_set.shell.project) == where  # nothing yet
    assert bench_set.bench.closing and not way.made(bench_set, tmp_path)
    gate.set()
    until(lambda: way.made(bench_set, tmp_path), what="the way out")
    assert live.closed.is_set()


def gone_for_good(bench_set: Set, fake_live: FakeFactory, live: Any) -> None:
    """The bench is closed once, after its zero, and no other one is opened for the project."""
    assert live.called("close") == [()]
    assert live.calls.index(("zero",)) < live.calls.index(("close",))


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_way_out_zeroes_first_and_both_phases_are_closing(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    zero_gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "zero_gate", zero_gate)
    live = prepared(bench_set, fake_live)
    bench_ = bench_set.bench
    way.ask(bench_set, tmp_path)
    until(lambda: live.called("zero"), what="the zero start")
    settle()
    assert bench_.closing and bench_.active and not bench_.stuck
    assert live.called("close") == [] and not way.made(bench_set, tmp_path)
    zero_gate.set()
    until(lambda: way.made(bench_set, tmp_path), what="the way out")
    gone_for_good(bench_set, fake_live, live)
    assert not bench_.closing and bench_.notSafe == []


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_stuck_zero_keeps_the_bench_open_and_the_change_pending(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(bench_set, fake_live)
    live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    where = (bench_set.shell.user, bench_set.shell.project)
    bench_ = bench_set.bench
    stuck, left = seen(bench_.leaveStuck), seen(bench_.left)
    way.ask(bench_set, tmp_path)
    until(lambda: stuck, what="leaveStuck")
    settle()
    assert (bench_set.shell.user, bench_set.shell.project) == where
    assert not way.made(bench_set, tmp_path) and not left
    assert [e["problem"]["code"] for e in bench_.notSafe] == ["lost-at"]
    assert bench_.notSafe[0]["value"] == "2.000"
    # Open and connected: nothing was closed, released or opened again.
    assert bench_.active and bench_.stuck and not bench_.closing
    assert live.called("close") == [] and len(fake_live.made) == 1
    # Leave anyway: the bench closes (once) and the change is made.
    bench_.leaveAnyway()
    until(lambda: way.made(bench_set, tmp_path), what="the way out")
    gone_for_good(bench_set, fake_live, live)
    assert bench_.notSafe == [] and not bench_.stuck
    if way.project:
        until(lambda: left, what="left")
    else:  # the project stays and the bench opens with the new setting
        until(lambda: len(fake_live.made) == 2 and bench_.active)
        assert fake_live.made[1].kwargs["simulated"] is True


@pytest.mark.parametrize("way", WAYS[:3] + WAYS[-2:], ids=repr)
def test_a_zero_that_raises_is_stuck_too(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(bench_set, fake_live)
    live.refuse["zero"] = RuntimeError("the driver died")
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    way.ask(bench_set, tmp_path)
    until(lambda: stuck, what="leaveStuck")
    assert not way.made(bench_set, tmp_path) and bench_.active
    (entry,) = bench_.notSafe
    assert entry["problem"]["code"] == "zero-failed"
    assert entry["problem"]["facts"] == {"detail": "RuntimeError: the driver died"}
    assert live.called("close") == []
    bench_.leaveAnyway()
    until(lambda: way.made(bench_set, tmp_path), what="the way out")


def test_try_again_really_zeroes_again_and_leaves_when_it_works(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    bench_ = bench_set.bench
    stuck, left = seen(bench_.leaveStuck), seen(bench_.left)
    bench_.leave()
    until(lambda: stuck)
    bench_.leave()  # the same action: the zero is tried again, still stuck
    until(lambda: len(stuck) == 2)
    assert live.called("zero") == [(), ()] and live.called("close") == []
    assert bench_set.shell.project == "g" and bench_.active and bench_.stuck
    live.zero_not_safe = ()  # the channel can be made safe now
    bench_.leave()
    until(lambda: left, what="left")
    assert live.called("zero") == [(), (), ()] and live.called("close") == [()]
    assert bench_.notSafe == [] and len(stuck) == 2 and bench_set.shell.project == ""


def test_asking_for_another_way_while_stuck_tries_the_zero_with_that_change(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    make_project(bench_set, "h")
    live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    bench_set.shell.leaveProject()
    until(lambda: stuck)
    live.zero_not_safe = ()
    bench_set.shell.chooseProject("h")  # replaces "leave": zeroed again, then this
    until(lambda: bench_set.shell.project == "h", what="the other project")
    assert live.called("zero") == [(), ()] and live.called("close") == [()]


def test_leave_while_stuck_tries_again_for_the_change_that_is_pending(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    make_project(bench_set, "h")
    live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    bench_ = bench_set.bench
    stuck = seen(bench_.leaveStuck)
    bench_set.shell.chooseProject("h")
    until(lambda: stuck)
    live.zero_not_safe = ()
    bench_.leave()  # "Try again" on the sheet: the change asked for is still the one made
    until(lambda: bench_set.shell.project == "h", what="the other project")
    assert live.called("zero") == [(), ()] and live.called("close") == [()]


def test_stay_drops_the_change_and_goes_back_to_the_open_bench(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    bench_ = bench_set.bench
    stuck, left = seen(bench_.leaveStuck), seen(bench_.left)
    changes = seen(bench_.activeChanged)
    bench_.leave()
    until(lambda: stuck)
    bench_.cancelLeave()
    settle()
    # The same bench, connected: not reopened, not closed, nothing lost.
    assert [e["problem"]["code"] for e in bench_.notSafe] == [
        "lost-at"
    ]  # the bench's own truth
    assert bench_.active and not bench_.stuck and not bench_.closing
    assert bench_set.shell.project == "g" and not left and not changes
    assert len(fake_live.made) == 1 and live.called("close") == []
    assert live.called("open") == [()]
    # No change is pending any more: it is not made behind the user's back.
    live.fire("roles")
    settle()
    assert bench_set.shell.project == "g"
    # The user can try again later; this time it works.
    live.zero_not_safe = ()
    bench_.leave()
    until(lambda: left, what="left")
    assert live.called("close") == [()] and len(fake_live.made) == 1


def test_a_close_that_fails_after_a_clean_zero_is_said_once_after_the_change(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
        NotSafe(
            "drain", "smu1:b", Problem("driver-said", {"detail": "did not answer"})
        ),
    )
    bench_ = bench_set.bench
    told, left = seen_problems(bench_.refusedProblem), seen(bench_.left)
    order: list[str] = []
    bench_.left.connect(lambda: order.append("left"))
    bench_.refusedProblem.connect(lambda *args: order.append("refused"))
    bench_.leave()
    until(lambda: told, what="the message")
    settle()
    assert bench_set.shell.project == "" and len(left) == 1  # carried out anyway
    assert told == [
        ("leave", "close-unconfirmed", {"channels": ["gate smu1:a", "drain smu1:b"]})
    ]
    assert order == ["left", "refused"] and not bench_.stuck and not bench_.active
    assert bench_.notSafe == [] and len(fake_live.made) == 1


def test_a_close_that_raises_is_said_once_after_the_change(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.close_error = RuntimeError("the driver died")
    bench_ = bench_set.bench
    told = seen_problems(bench_.refusedProblem)
    bench_.leave()
    until(lambda: told, what="the message")
    settle()
    assert bench_set.shell.project == ""
    assert told == [
        ("leave", "close-failed", {"detail": "RuntimeError: the driver died"})
    ]


@pytest.mark.parametrize("way", WAYS, ids=repr)
def test_a_close_that_fails_is_said_once_for_every_way_out(
    bench_set: Set, fake_live: FakeFactory, trashed: Any, tmp_path: Path, way: Way
) -> None:
    live = prepared(bench_set, fake_live)
    live.not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    bench_ = bench_set.bench
    told = seen_problems(bench_.refusedProblem)
    way.ask(bench_set, tmp_path)
    until(lambda: way.made(bench_set, tmp_path), what="the way out")
    until(lambda: any(t[0] == "leave" for t in told), what="the message")
    settle()
    assert [t for t in told if t[0] == "leave"] == [
        ("leave", "close-unconfirmed", {"channels": ["gate smu1:a"]})
    ]
    assert not bench_.stuck and bench_.notSafe == []


def test_leave_anyway_with_a_close_that_fails_says_it_once(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    live.zero_not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    live.not_safe = (NotSafe("gate", "smu1:a", Problem("lost"), 2.0, "V"),)
    bench_ = bench_set.bench
    stuck, told = seen(bench_.leaveStuck), seen_problems(bench_.refusedProblem)
    bench_.leave()
    until(lambda: stuck)
    assert told == []  # stuck says it on the sheet, not as a message
    bench_.leaveAnyway()
    until(lambda: told, what="the message")
    settle()
    assert bench_set.shell.project == "" and len(told) == 1
    assert told[0] == ("leave", "close-unconfirmed", {"channels": ["gate smu1:a"]})


def test_the_last_request_wins_and_there_is_one_close(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    zero_gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "zero_gate", zero_gate)
    live = prepared(bench_set, fake_live)
    make_project(bench_set, "h")
    bench_set.shell.leaveProject()
    until(lambda: live.called("zero"))
    bench_set.shell.chooseProject(
        "h"
    )  # replaces leave; no second zero, no second close
    zero_gate.set()
    until(lambda: bench_set.shell.project == "h", what="the last request")
    settle()
    assert live.called("zero") == [()] and live.called("close") == [()]


def test_a_zero_that_never_ends_is_stuck_after_the_wait_and_can_be_tried_again(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "zero_gate", gate)
    live = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    stuck, left = seen(bench_.leaveStuck), seen(bench_.left)
    bench_.leave()
    until(lambda: stuck, what="the wait to end")
    assert bench_.notSafe[0]["problem"]["code"] == "zero-failed"
    assert bench_.notSafe[0]["problem"]["facts"] == {
        "detail": Problem("late").to_json()
    }
    assert bench_set.shell.project == "g" and bench_.active and not bench_.closing
    assert live.called("close") == []
    gate.set()  # the zero ends meanwhile
    bench_.leave()
    until(lambda: left, what="left")
    assert live.called("close") == [()]


def test_a_close_that_never_ends_leaves_after_the_wait_and_says_so(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    live = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    told, left = seen_problems(bench_.refusedProblem), seen(bench_.left)
    bench_.leave()
    until(lambda: told, what="the wait to end")
    assert told == [("leave", "close-failed", {"detail": Problem("late").to_json()})]
    assert bench_set.shell.project == "" and left and not bench_.closing
    gate.set()  # the thread's close ends; nothing comes of it
    until(lambda: live.closed.is_set())
    settle()
    assert bench_.notSafe == [] and bench_set.shell.project == "" and len(told) == 1


# Leaving while the bench opens.


def test_leaving_during_the_open_goes_at_once_and_the_bench_closes_behind(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    enter_project(bench_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    live = fake_live.live
    bench_ = bench_set.bench
    left = seen(bench_.left)
    bench_.leave()
    assert bench_set.shell.project == "" and left == [()]  # no wait for the open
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
    enter_project(bench_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    bench_set.bench.leave()
    gate.set()
    until(lambda: fake_live.live.called("close"), what="the failed open to close")
    settle()
    assert bench_set.bench.problems == []


def test_another_project_during_the_open_opens_that_one_and_closes_the_first(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    make_project(bench_set, "x") if bench_set.shell.user else None
    enter_project(bench_set, "g")
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    first = fake_live.live
    make_project(bench_set, "h")
    bench_set.shell.chooseProject("h")
    until(lambda: len(fake_live.made) == 2, what="the second bench")
    gate.set()
    until(lambda: first.closed.is_set() and bench_set.bench.active)
    assert fake_live.made[1].kwargs["bench_path"].parent.name == "h"


# A callback of a bench that is gone.


def test_a_late_callback_of_the_first_bench_does_not_touch_the_second(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    from dataclasses import replace

    from tests.bridges.test_bridges_bench_view import instrument

    first = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    bench_.leave()
    until(lambda: not bench_.active and bench_set.shell.project == "")
    enter_project(bench_set, "g")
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

    from tests.bridges.test_bridges_bench_view import instrument

    live = opened(bench_set, fake_live)
    bench_ = bench_set.bench
    live.current = replace(live.current, instruments=(instrument(),))
    live.fire("instruments")
    until(lambda: len(bench_.instruments) == 1)
    real = feed_module.convert

    def broken(*args: Any) -> Any:
        raise OverflowError("boom")

    monkeypatch.setattr(feed_module, "convert", broken)
    problems = seen(bench_.problemsChanged)
    live.fire("instruments")
    until(lambda: problems, what="the problem")
    assert [(p["code"], p["facts"]) for p in bench_.problems] == [
        ("internal", {"detail": "OverflowError: boom"})
    ]
    assert len(bench_.instruments) == 1  # the last good ones
    monkeypatch.setattr(feed_module, "convert", real)
    live.fire("instruments")
    until(lambda: bench_.problems == [], what="the problem to go")


def test_a_slot_that_fails_inside_is_logged_and_refused(
    bench_set: Set, fake_live: FakeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    opened(bench_set, fake_live)
    bench_ = bench_set.bench
    refused = seen_problems(bench_.refusedProblem)
    bench_._instruments._known_names = None  # type: ignore[assignment]  (a bug, as a test)
    assert bench_.suggestName("x") == ""
    assert [(a, c) for a, c, _ in refused] == [("suggestName", "internal")]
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
    refused = seen_problems(bench_.refusedProblem)
    changed = seen(bench_set.settings.snapshotChanged)

    def broken(*args: Any) -> None:
        raise PermissionError(13, "read-only")

    monkeypatch.setattr(settings_module, "write_settings", broken)
    act(bench_set.settings, "setShowSimulated", value=True)
    until(lambda: refused, what="the refusal")
    assert refused == [("setShowSimulated", "os-error", {"reason": "read-only"})]
    assert bench_set.settings.snapshot["showSimulated"] is False and not changed
    assert bench_set.context.settings.simulated is False
    until(
        lambda: len(fake_live.made) == 2 and bench_.active
    )  # the bench is back as it was
    assert fake_live.made[1].kwargs["simulated"] is False


def test_a_simulated_switch_that_cannot_be_saved_with_no_bench(
    bench_set: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = seen_problems(bench_set.bench.refusedProblem)

    def broken(*args: Any) -> None:
        raise OSError(28, "no space")

    monkeypatch.setattr(settings_module, "write_settings", broken)
    act(bench_set.settings, "setShowSimulated", value=True)
    assert refused == [("setShowSimulated", "os-error", {"reason": "no space"})]
    assert bench_set.context.settings.simulated is False


# Quitting.


def test_quitting_ends_the_workers_by_pid_when_a_job_does_not_end(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(life_module, "CLOSE_WAIT", 0.2)
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.open_gate = gate
        live.worker_pids = [sleeper.pid]

    fake_live.setup = setup
    try:
        enter_project(bench_set)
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
