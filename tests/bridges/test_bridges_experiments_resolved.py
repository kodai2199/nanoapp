"""The Experiments list reads an experiment from its roles' resolution, not from a bound page."""

from dataclasses import replace
from typing import Any

from tests.bridges.test_bridges_run_real import LIMITS, REF, real_control
from tests.bridges_support import enter_project, gone, real_factory, settle, until
from tests.run_support import RunSet

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def wired(rs: RunSet, labels: dict[str, str]) -> Any:
    """A project on the simulated source meter, its channels labelled and limited, connected,
    with no experiment page opened."""
    context = rs.base.context
    context.settings = replace(context.settings, simulated=True)
    context.live_factory = real_factory()
    context.control_factory = real_control
    enter_project(rs.base)
    instruments = rs.base.instruments
    until(
        lambda: instruments.active and instruments.hub.control is not None,
        what="the instruments",
    )
    until(lambda: rs.experiments.offers, what="the offers")
    instruments.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: instruments.todo["code"] == "connect", what="the next step")
    for channel, label in labels.items():
        instruments.setChannelLabel("smu1", channel, label)
        for limit, text in LIMITS.items():
            instruments.setChannelLimit("smu1", channel, limit, text)
    instruments.connectAll()
    until(
        lambda: instruments.instruments[0]["state"] == "connected",
        what="the connection",
    )
    return instruments


def offer(rs: RunSet) -> dict[str, Any]:
    return next(o for o in rs.experiments.offers if o["ref"] == REF)


def roles_missing(rs: RunSet) -> list[str]:
    return [
        b["facts"]["role"] for b in offer(rs)["blockers"] if b["code"] == "missing-role"
    ]


def leave(rs: RunSet, pids: list[int]) -> None:
    rs.base.shell.leaveProject()
    until(lambda: not rs.base.instruments.active, what="the instruments closing")
    assert gone(pids)


def bound(rs: RunSet) -> dict[str, Any]:
    return dict(rs.base.context.live_factory.live.channels.scopes)


def test_a_label_match_makes_the_list_ready_without_opening_the_page(
    run_set: RunSet, worker_token: str
) -> None:
    wired(run_set, {"a": "gate", "b": "drain"})
    pids = list(run_set.base.context.live_factory.live.pids())
    until(lambda: offer(run_set)["canStart"], what="the list reading Ready")
    assert offer(run_set)["blockers"] == []
    assert bound(run_set) == {}  # reading the list bound nothing
    leave(run_set, pids)


def test_an_unresolved_role_still_says_it_needs_a_channel(
    run_set: RunSet, worker_token: str
) -> None:
    wired(run_set, {"a": "gate"})
    pids = list(run_set.base.context.live_factory.live.pids())
    until(lambda: roles_missing(run_set) == ["drain"], what="the list reading drain")
    assert not offer(run_set)["canStart"]
    assert offer(run_set)["blocker"]["code"] == "missing-role"
    assert bound(run_set) == {}
    leave(run_set, pids)


def test_opening_and_closing_the_page_does_not_change_what_the_list_says(
    run_set: RunSet, worker_token: str
) -> None:
    wired(run_set, {"a": "gate", "b": "drain"})
    pids = list(run_set.base.context.live_factory.live.pids())
    until(lambda: offer(run_set)["canStart"], what="the list reading Ready")
    before = offer(run_set)
    run_set.experiments.open(REF)
    until(lambda: bound(run_set), what="the page binding its roles")
    until(lambda: offer(run_set) == before, what="the list as before")
    assert offer(run_set)["canStart"]
    # the page lets go (the bridge itself opens again at once while the form shows it)
    assert run_set.base.instruments.attempt("channels.unbind_scope", REF) is None
    until(lambda: not bound(run_set), what="the page unbound")
    until(lambda: offer(run_set) == before, what="the list as before")
    settle(10)
    assert offer(run_set) == before and offer(run_set)["canStart"]
    leave(run_set, pids)
