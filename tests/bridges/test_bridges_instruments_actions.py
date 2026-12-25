"""The instruments bridge, slots: each calls the core with the right arguments and reports refusals."""

import logging
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.problems import words
from nanoapp_core.search import DriverInfo

from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.instruments import FakeLive, blank_view
from tests.bridges.test_bridges_instruments_view import instrument, role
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


def with_view(instruments_set: Set, fake_live: FakeFactory, **changes: Any) -> FakeLive:
    view = blank_view(
        instruments=(instrument(),),
        roles=(role(walk=None),),
        ready=True,
        next="",
        waiting=(),
        **changes,
    )
    fake_live.setup = lambda live: setattr(live, "current", view)
    enter_project(instruments_set)
    until(lambda: instruments_set.instruments.instruments, what="the view")
    return fake_live.live


@pytest.mark.parametrize(("slot", "args", "method", "expected"), SLOTS)
def test_a_slot_calls_the_core_with_its_arguments(
    instruments_set: Set,
    fake_live: FakeFactory,
    slot: str,
    args: tuple,
    method: str,
    expected: tuple,
) -> None:
    live = with_view(instruments_set, fake_live)
    refused = seen_problems(instruments_set.instruments.refusedProblem)
    getattr(instruments_set.instruments, slot)(*args)
    assert live.called(method) == [expected]
    assert refused == []


def test_every_refusal_of_the_core_reaches_refused_with_its_action(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(instruments_set, fake_live)
    refused = seen_problems(instruments_set.instruments.refusedProblem)
    for slot, args, method, _ in SLOTS:
        if (
            slot == "setChannelLimit"
        ):  # the field says it in place (see the explore tests)
            continue
        for problem in PROBLEMS:
            refused.clear()
            live.refuse[method] = Refused(problem)
            getattr(instruments_set.instruments, slot)(*args)
            assert refused == [(slot, problem.code, dict(problem.facts))], (
                slot,
                problem,
            )
            del live.refuse[method]


def test_a_refusal_says_its_words_in_both_languages_with_the_roles_as_the_screen_names_them(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(instruments_set, fake_live)
    told: list[dict] = []
    instruments_set.instruments.refusedProblem.connect(
        lambda _action, problem: told.append(problem)
    )
    live.refuse["zero"] = Refused(Problem("no-limits", {"role": "gate"}))
    instruments_set.instruments.zero()
    assert told[-1]["words"] == words(
        Problem("no-limits", {"role": {"en": "gate", "it": "gate"}})
    )
    assert told[-1]["facts"] == {"role": "gate"}


@pytest.mark.parametrize("refused", [False, True])
def test_a_zero_that_goes_holds_what_waits_in_the_queue(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch, refused: bool
) -> None:
    live = with_view(instruments_set, fake_live)
    stops: list[bool] = []
    queue = instruments_set.instruments.hub.queue
    monkeypatch.setattr(queue, "stop", lambda: stops.append(True))
    if refused:
        live.refuse["zero"] = Refused(Problem("no-limits", {"role": "gate"}))
    instruments_set.instruments.zero()
    assert stops == ([] if refused else [True])


def test_an_os_error_and_a_crash_are_refusals_and_are_logged(
    instruments_set: Set, fake_live: FakeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    live = with_view(instruments_set, fake_live)
    refused = seen_problems(instruments_set.instruments.refusedProblem)
    live.refuse["set_wired_to"] = PermissionError(13, "Permission denied")
    live.refuse["zero"] = KeyError("boom")
    with caplog.at_level(logging.WARNING, logger="nanoapp.app"):
        instruments_set.instruments.setChannelLabel("smu1", "a", "gate")
        instruments_set.instruments.zero()
    assert refused == [
        ("setChannelLabel", "os-error", {"reason": "Permission denied"}),
        ("zero", "internal", {"detail": "KeyError: 'boom'"}),
    ]
    assert (
        "Instruments zero failed" in caplog.text
        and "Instruments set_wired_to failed" in caplog.text
    )


def test_a_slot_without_a_set_of_instruments_is_refused_as_closed(
    instruments_set: Set,
) -> None:
    instruments = instruments_set.instruments
    refused = seen_problems(instruments.refusedProblem)
    instruments.zero()
    instruments.setChannelLabel("smu1", "a", "x")
    assert refused == [("zero", "closed", {}), ("setChannelLabel", "closed", {})]
    assert instruments.suggestName("sim-source-meter") == "instrument1"


def test_suggested_names(instruments_set: Set, fake_live: FakeFactory) -> None:
    drivers = (
        DriverInfo(
            "p", "sim-source-meter", "Sim", ("a",), ("SourceMeter",), True, True, None
        ),
        DriverInfo("q", "dmm", "Dmm", ("x",), ("Raw",), False, False, None),
    )
    with_view(instruments_set, fake_live, drivers=drivers)
    instruments = instruments_set.instruments
    assert instruments.suggestName("sim-source-meter") == "smu2"  # smu1 exists
    assert instruments.suggestName("dmm") == "instrument1"
    assert instruments.suggestName("nobody") == "instrument1"
    taken = tuple(instrument(name=n) for n in ("smu1", "SMU2", "instrument1"))
    live = fake_live.live
    live.current = replace(live.current, instruments=taken)
    instruments.cancelSearch()  # an action reads the view again
    assert instruments.suggestName("sim-source-meter") == "smu3"
    assert instruments.suggestName("dmm") == "instrument2"


# The countdown.
