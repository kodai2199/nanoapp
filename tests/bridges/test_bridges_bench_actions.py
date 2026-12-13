"""The bench bridge, slots: each calls the core with the right arguments and reports refusals."""

import logging
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import LimitView
from nanoapp_core.problems import words
from nanoapp_core.search import DriverInfo

from nanoapp.bridges.bench import feed as bench_module
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.bench import FakeLive, blank_view
from tests.bridges.test_bridges_bench_view import instrument, role
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)

# (slot, its arguments, the core's method, the arguments the core receives)
SLOTS = [
    ("addInstrument", ("smu1", "sim-source-meter", "SIM::1"), "add_instrument", ("smu1", "sim-source-meter", "SIM::1")),
    ("renameInstrument", ("smu1", "smu2"), "rename_instrument", ("smu1", "smu2")),
    ("setAddress", ("smu1", "SIM::9"), "set_address", ("smu1", "SIM::9")),
    ("removeInstrument", ("smu1",), "remove_instrument", ("smu1",)),
    ("connectInstrument", ("smu1",), "connect", ("smu1",)),
    ("disconnectInstrument", ("smu1",), "disconnect", ("smu1",)),
    ("connectAll", (), "connect", (None,)),
    ("disconnectAll", (), "disconnect", (None,)),
    ("search", (), "search", ()),
    ("cancelSearch", (), "cancel_search", ()),
    ("bind", ("gate", "smu1:a"), "bind", ("gate", "smu1:a")),
    ("bind", ("gate", ""), "bind", ("gate", None)),
    ("warn", ("gate",), "warn", ("gate",)),
    ("acceptNoLimits", ("gate",), "accept", ("gate",)),
    ("cancelWarning", ("gate",), "cancel_warning", ("gate",)),
    ("stop", ("gate",), "stop", ("gate",)),
    ("zero", (), "zero", ()),
]  # fmt: skip

# refusals the core gives: no facts, facts, a number, a reason
PROBLEMS = [
    Problem("closed"),
    Problem("busy", {"name": "gate"}),
    Problem("beyond-limit", {"value": 25.0}),
    Problem("invalid", {"reason": "not-a-number"}),
]


def seen(signal: Any) -> list[tuple[Any, ...]]:
    found: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: found.append(args))
    return found


def seen_problems(signal: Any) -> list[tuple[str, str, dict]]:
    """What a refusal signal tells: (action, code, facts) of each problem."""
    found: list[tuple[str, str, dict]] = []
    signal.connect(
        lambda action, problem: found.append(
            (action, problem["code"], problem["facts"])
        )
    )
    return found


def with_view(bench_set: Set, fake_live: FakeFactory, **changes: Any) -> FakeLive:
    view = blank_view(
        instruments=(instrument(),),
        roles=(role(walk=None),),
        ready=True,
        next="",
        waiting=(),
        **changes,
    )
    fake_live.setup = lambda live: setattr(live, "current", view)
    enter_project(bench_set)
    until(lambda: bench_set.bench.roles, what="the view")
    return fake_live.live


@pytest.mark.parametrize(("slot", "args", "method", "expected"), SLOTS)
def test_a_slot_calls_the_core_with_its_arguments(
    bench_set: Set,
    fake_live: FakeFactory,
    slot: str,
    args: tuple,
    method: str,
    expected: tuple,
) -> None:
    live = with_view(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    getattr(bench_set.bench, slot)(*args)
    assert live.called(method) == [expected]
    assert refused == []


def test_setting_a_limit_and_a_value_call_the_core(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench_set.bench.setLimit("gate", "max_voltage", "25")
    bench_set.bench.setLimit("gate", "max_voltage", "")
    bench_set.bench.setValue("gate", "2,5")
    assert live.called("set_limit") == [
        ("gate", "max_voltage", "25"),
        ("gate", "max_voltage", ""),
    ]
    assert live.called("set") == [("gate", "2,5")]


def test_every_refusal_of_the_core_reaches_refused_with_its_action(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    for slot, args, method, _ in SLOTS:
        for problem in PROBLEMS:
            refused.clear()
            live.refuse[method] = Refused(problem)
            getattr(bench_set.bench, slot)(*args)
            assert refused == [(slot, problem.code, dict(problem.facts))], (
                slot,
                problem,
            )
            del live.refuse[method]


def test_a_refusal_says_its_words_in_both_languages_with_the_roles_as_the_screen_names_them(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    told: list[dict] = []
    bench_set.bench.refusedProblem.connect(
        lambda _action, problem: told.append(problem)
    )
    live.refuse["zero"] = Refused(Problem("taken", {"role": "gate"}))
    bench_set.bench.zero()
    assert told[-1]["words"] == words(
        Problem("taken", {"role": {"en": "gate", "it": "gate"}})
    )
    assert told[-1]["facts"] == {"role": "gate"}


def test_a_refused_limit_shows_in_the_field_and_keeps_the_typed_text(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = bench_set.bench
    refused = seen(bench.refusedProblem)
    changes = seen(bench.rolesChanged)
    for problem in PROBLEMS:
        live.refuse["set_limit"] = Refused(problem)
        bench.setLimit("gate", "max_step", "abc")
        field = bench.roles[0]["limits"][1]
        assert (field["text"], field["error"]["code"]) == ("abc", problem.code)
        assert (
            bench.roles[0]["limits"][0]["error"] == {}
        )  # the other limit is untouched
    assert refused == [] and changes
    # a refresh of the view (the core says something changed) keeps the typed text
    live.current = replace(live.current, ready=False)
    live.fire("ready")
    until(lambda: bench.ready is False)
    assert bench.roles[0]["limits"][1]["text"] == "abc"
    # a valid value clears the error and shows the saved number again
    del live.refuse["set_limit"]
    live.current = replace(
        live.current,
        roles=(
            replace(
                live.current.roles[0],
                limits=(
                    LimitView("max_voltage", "V", 25.0),
                    LimitView("max_step", "V", 0.5),
                ),
            ),
        ),
    )
    bench.setLimit("gate", "max_step", "0.5")
    field = bench.roles[0]["limits"][1]
    assert (field["text"], field["error"]) == ("0.5", {})


def test_clearing_a_field_is_a_valid_value(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = bench_set.bench
    live.refuse["set_limit"] = Refused(Problem("invalid", {"detail": "not-a-number"}))
    bench.setLimit("gate", "max_step", "x")
    assert bench.roles[0]["limits"][1]["error"]["code"] == "invalid"
    del live.refuse["set_limit"]
    bench.setLimit("gate", "max_step", "")
    assert bench.roles[0]["limits"][1]["text"] == ""
    assert bench.roles[0]["limits"][1]["error"] == {}


def test_a_refused_value_shows_in_the_field(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = bench_set.bench
    refused = seen(bench.refusedProblem)
    for problem in PROBLEMS:
        live.refuse["set"] = Refused(problem)
        bench.setValue("gate", "30")
        assert (bench.roles[0]["setText"], bench.roles[0]["setError"]["code"]) == (
            "30",
            problem.code,
        )
    assert refused == []
    del live.refuse["set"]
    bench.setValue("gate", "2")
    assert (bench.roles[0]["setText"], bench.roles[0]["setError"]) == ("", {})
    assert live.called("set")[-1] == ("gate", "2")


def test_the_typed_text_goes_with_the_bench(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    live.refuse["set"] = Refused(Problem("beyond-limit", {"value": 25.0}))
    bench_set.bench.setValue("gate", "30")
    bench_set.shell.leaveProject()
    until(lambda: not bench_set.bench.active)
    with_view(bench_set, fake_live)
    assert bench_set.bench.roles[0]["setText"] == ""


def test_an_os_error_and_a_crash_are_refusals_and_are_logged(
    bench_set: Set, fake_live: FakeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    live = with_view(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    live.refuse["bind"] = PermissionError(13, "Permission denied")
    live.refuse["zero"] = KeyError("boom")
    with caplog.at_level(logging.WARNING, logger="nanoapp.app"):
        bench_set.bench.bind("gate", "smu1:a")
        bench_set.bench.zero()
    assert refused == [
        ("bind", "os-error", {"reason": "Permission denied"}),
        ("zero", "internal", {"detail": "KeyError: 'boom'"}),
    ]
    assert "Bench zero failed" in caplog.text and "Bench bind failed" in caplog.text
    live.refuse["set_limit"] = OSError(28, "No space left")
    bench_set.bench.setLimit("gate", "max_step", "1")
    assert bench_set.bench.roles[0]["limits"][1]["error"]["code"] == "os-error"


def test_a_slot_without_a_bench_is_refused_as_closed(bench_set: Set) -> None:
    bench = bench_set.bench
    refused = seen_problems(bench.refusedProblem)
    bench.zero()
    bench.bind("gate", "x")
    bench.setValue("gate", "1")
    assert refused == [("zero", "closed", {}), ("bind", "closed", {})]
    assert bench.suggestName("sim-source-meter") == "instrument1"


def test_suggested_names(bench_set: Set, fake_live: FakeFactory) -> None:
    drivers = (
        DriverInfo(
            "p", "sim-source-meter", "Sim", ("a",), ("SourceMeter",), True, True, None
        ),
        DriverInfo("q", "dmm", "Dmm", ("x",), ("Raw",), False, False, None),
    )
    with_view(bench_set, fake_live, drivers=drivers)
    bench = bench_set.bench
    assert bench.suggestName("sim-source-meter") == "smu2"  # smu1 exists
    assert bench.suggestName("dmm") == "instrument1"
    assert bench.suggestName("nobody") == "instrument1"
    taken = tuple(instrument(name=n) for n in ("smu1", "SMU2", "instrument1"))
    live = fake_live.live
    live.current = replace(live.current, instruments=taken)
    bench.cancelSearch()  # an action reads the view again
    assert bench.suggestName("sim-source-meter") == "smu3"
    assert bench.suggestName("dmm") == "instrument2"


# The countdown.


def warned_view(state: dict, clock: list[float]) -> Any:
    def view() -> Any:
        started = state.get("at")
        remaining = None if started is None else max(0.0, 10.0 - (clock[0] - started))
        return blank_view(
            instruments=(instrument(),),
            roles=(role(walk=None, warning_remaining=remaining),),
            waiting=(Problem("no-limits", {"role": "gate"}),),
        )

    return view


def test_the_countdown_follows_the_cores_clock_and_the_bridge_decides_nothing(
    monkeypatch: pytest.MonkeyPatch, bench_set: Set, fake_live: FakeFactory
) -> None:
    monkeypatch.setattr(bench_module, "COUNTDOWN_MS", 5)
    clock, state = [100.0], {}
    fake_live.setup = lambda live: setattr(live, "dynamic", warned_view(state, clock))
    enter_project(bench_set)
    until(lambda: bench_set.bench.roles, what="the view")
    bench = bench_set.bench
    live = fake_live.live
    live.refuse["accept"] = Refused(Problem("too-early", {"seconds": 3.5}))
    refused = seen_problems(bench.refusedProblem)
    assert bench.roles[0]["warningRemaining"] == -1
    state["at"] = clock[0]  # the core opens the warning ...
    bench.warn("gate")  # ... when the window asks
    assert bench.roles[0]["warningRemaining"] == 10
    for left in range(9, -1, -1):
        clock[0] += 1.0
        until(
            lambda: bench.roles[0]["warningRemaining"] == left, what=f"{left} seconds"
        )
    bench.acceptNoLimits("gate")
    assert refused == [("acceptNoLimits", "too-early", {"seconds": 3.5})]
    assert live.called("accept") == [("gate",)]  # only the window's own call
    assert live.called("set") == [] and live.called("set_limit") == []
    del live.refuse["accept"]
    state["at"] = None  # the core ends the warning
    bench.cancelWarning("gate")
    assert bench.roles[0]["warningRemaining"] == -1


def refused_value(bench_set: Set, live: FakeLive) -> Any:
    live.refuse["set"] = Refused(
        Problem("output-not-zero", {"role": "gate", "value": 2.0})
    )
    bench_set.bench.setValue("gate", "5")
    assert bench_set.bench.roles[0]["setError"]["code"] == "output-not-zero"
    del live.refuse["set"]
    return bench_set.bench


@pytest.mark.parametrize(
    "act",
    [
        lambda bench: bench.bind("gate", "smu1:b"),
        lambda bench: bench.stop("gate"),
        lambda bench: bench.zero(),
    ],
    ids=["bind", "stop", "zero"],
)
def test_a_stale_set_error_goes_when_the_role_moves_on(
    bench_set: Set, fake_live: FakeFactory, act: Any
) -> None:
    live = with_view(bench_set, fake_live)
    bench = refused_value(bench_set, live)
    act(bench)
    assert (bench.roles[0]["setText"], bench.roles[0]["setError"]) == ("", {})


def test_a_refused_bind_keeps_the_set_error(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = refused_value(bench_set, live)
    live.refuse["bind"] = Refused(Problem("busy", {"name": "gate"}))
    bench.bind("gate", "smu1:b")
    assert bench.roles[0]["setError"]["code"] == "output-not-zero"
