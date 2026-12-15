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
    ("setChannelLabel", ("smu1", "a", "gate"), "set_wired_to", ("smu1", "a", "gate")),
    ("setChannelLabel", ("smu1", "", ""), "set_wired_to", ("smu1", "", "")),
    ("setChannelLimit", ("smu1", "a", "max_voltage", "25"), "set_channel_limit", ("smu1", "a", "max_voltage", "25")),
    ("setChannelLimit", ("smu1", "", "max_voltage", ""), "set_channel_limit", ("smu1", None, "max_voltage", "")),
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
    until(lambda: bench_set.bench.instruments, what="the view")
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
    live.refuse["zero"] = Refused(Problem("no-limits", {"role": "gate"}))
    bench_set.bench.zero()
    assert told[-1]["words"] == words(
        Problem("no-limits", {"role": {"en": "gate", "it": "gate"}})
    )
    assert told[-1]["facts"] == {"role": "gate"}


def test_an_os_error_and_a_crash_are_refusals_and_are_logged(
    bench_set: Set, fake_live: FakeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    live = with_view(bench_set, fake_live)
    refused = seen_problems(bench_set.bench.refusedProblem)
    live.refuse["set_wired_to"] = PermissionError(13, "Permission denied")
    live.refuse["zero"] = KeyError("boom")
    with caplog.at_level(logging.WARNING, logger="nanoapp.app"):
        bench_set.bench.setChannelLabel("smu1", "a", "gate")
        bench_set.bench.zero()
    assert refused == [
        ("setChannelLabel", "os-error", {"reason": "Permission denied"}),
        ("zero", "internal", {"detail": "KeyError: 'boom'"}),
    ]
    assert "Bench zero failed" in caplog.text and "Bench set_wired_to failed" in caplog.text


def test_a_slot_without_a_bench_is_refused_as_closed(bench_set: Set) -> None:
    bench = bench_set.bench
    refused = seen_problems(bench.refusedProblem)
    bench.zero()
    bench.setChannelLabel("smu1", "a", "x")
    bench.setValue("gate", "1")
    assert refused == [("zero", "closed", {}), ("setChannelLabel", "closed", {})]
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


