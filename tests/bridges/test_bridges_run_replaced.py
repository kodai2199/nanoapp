"""An instrument removed and added again under the same name, or given another address or
driver, is another instrument: what was confirmed on the old one is to be confirmed again."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core import wiring
from nanoapp_core.errors import Refused
from nanoapp_core.instrument_files import Instrument
from nanoapp_core.wiring import Candidate

from tests.bridges.test_bridges_run_connections import LOCKIN, open_wired, two_roles
from tests.run_support import RunSet

pytest_plugins = ("tests.bridges_support", "tests.run_support")

FIRST = Instrument("smu1", "sim:smu", "SIM::1", {}, {})


def confirmed_form(
    rs: RunSet, roles: tuple[str, ...] = ("gate",), channels=("smu1:a",)
) -> Any:
    """`roles` confirmed on `channels`; the instruments are the fake's `defined`."""
    second = replace(FIRST, name="smu2", address="SIM::2")
    now: dict[str, Instrument] = {"smu1": FIRST}
    if len(roles) > 1:
        now["smu2"] = second
    marked = rs.live.setup

    def defined(live: Any) -> None:
        marked(live)
        live.channels.defined = lambda: dict(now)

    rs.live.setup = defined
    fits = {"DCSource": [Candidate(c) for c in ("smu1:a", "smu1:b", "smu2:b")]}
    open_wired(rs, fits, spec=two_roles(*((role, "one") for role in roles)))
    for role, channel in zip(roles, channels):
        rs.run.addPick(role, channel)
    rs.run.confirmConnections()
    assert rs.run.confirmed
    return now


@pytest.mark.parametrize(
    "other",
    [
        replace(FIRST, address="SIM::2"),
        replace(FIRST, driver="sim:other"),
    ],
)
def test_another_instrument_under_the_name_is_to_be_confirmed_again(
    run_set: RunSet, other: Instrument
) -> None:
    now = confirmed_form(run_set)
    now["smu1"] = other
    run_set.instruments.instrumentsChanged.emit()
    assert not run_set.run.confirmed and run_set.run.confirmable
    assert run_set.run.replaced["code"] == "instrument-replaced"
    [role] = run_set.connections.roles
    assert (role["choice"], role["how"], role["replaced"]) == ("smu1:a", "", "smu1")
    with pytest.raises(Refused) as error:
        run_set.run.run_request()
    assert error.value.problem.code == "instrument-replaced"
    run_set.run.confirmConnections()  # one press
    assert run_set.run.confirmed and not run_set.run.replaced
    assert run_set.run.run_request().made_on == {"smu1": (other.driver, other.address)}


def test_the_same_instrument_and_a_rename_stay_confirmed(run_set: RunSet) -> None:
    now = confirmed_form(run_set)
    now["smu1"] = replace(FIRST, address=" sim::1 ")
    run_set.instruments.instrumentsChanged.emit()
    assert run_set.run.confirmed and not run_set.run.replaced
    made_on = {"smu1": [FIRST.driver, FIRST.address]}
    renamed = {"rack": replace(FIRST, name="rack", aliases=("smu1",))}
    assert wiring.replaced(["rack:a"], made_on, renamed) == {}


def test_a_file_that_says_nothing_of_the_instrument_is_not_confirmed(
    run_set: RunSet,
) -> None:
    confirmed_form(run_set)
    path = run_set.base.context.data_folder.connections_path(
        run_set.shell.current_user(), run_set.shell.project
    )
    wiring.save(path, LOCKIN, {"gate": "smu1:a"})  # no record, as an older version
    run_set.instruments.instrumentsChanged.emit()
    run_set.connections.relabel()
    assert not run_set.run.confirmed and not run_set.run.replaced
    with pytest.raises(Refused) as error:
        run_set.run.run_request()
    assert error.value.problem.code == "connections-unconfirmed"


def test_a_request_carries_what_it_was_confirmed_on(run_set: RunSet) -> None:
    confirmed_form(run_set)
    request = run_set.run.run_request()
    assert request.made_on == {"smu1": (FIRST.driver, FIRST.address)}


def test_a_request_keeps_the_record_of_each_name_it_was_saved_under(
    run_set: RunSet,
) -> None:
    now = confirmed_form(run_set, ("gate", "drain"), ("smu1:a", "smu2:b"))
    old, other = (now[n] for n in ("smu1", "smu2"))
    made_on = run_set.run.run_request().made_on
    assert made_on == {n.name: (n.driver, n.address) for n in (old, other)}
    now.clear()  # smu1 removed, smu2 renamed to its name
    now["smu1"] = replace(other, name="smu1", aliases=("smu2",))
    run_set.instruments.instrumentsChanged.emit()
    assert not run_set.run.confirmed
    assert run_set.run.replaced["code"] == "instrument-replaced"
    assert wiring.replaced(made_on, made_on, now) == {"smu1": True}
