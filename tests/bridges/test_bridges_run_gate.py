"""The one gate of a run (lead's ruling of 2026-12-28): no request for a run or for the queue is made
while the connections are not confirmed, a role lacks a channel it needs or a pick is not on the
instruments; a request names every role. Fake control and instruments roles."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.errors import Refused

from tests.bridges_support import settle, until
from tests.queue_support import QueueSet
from tests.queue_support import ready as queue_ready
from tests.run_support import (
    LOCKIN_INSTRUMENTS,
    RunSet,
    collect_refusals,
    instruments_role,
    open_lockin,
    set_instruments_roles,
    wired,
)
from tools.fakes import run as run_fake

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

NO_METER = LOCKIN_INSTRUMENTS[:3]


def codes(seen: list) -> list[str]:
    return [code for _action, code, _facts in seen]


def started(rs: RunSet, control: Any) -> list:
    settle()
    until(lambda: not rs.run.launching("start"), what="the start over")
    return control.called("start")


def confirm(rs: RunSet) -> None:
    rs.run.confirmConnections()
    assert rs.run.confirmed


def refused_start(rs: RunSet, control: Any, code: str) -> None:
    seen = collect_refusals(rs.run.refusedProblem)
    rs.run.start()
    assert codes(seen) == [code]
    assert not rs.run.confirming and started(rs, control) == []


def test_nothing_starts_until_the_connections_are_confirmed(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    assert not run_set.run.confirmed
    refused_start(run_set, control, "connections-unconfirmed")
    confirm(run_set)
    # an Edit left open holds it, the saved choice unchanged
    run_set.run.editConnections()
    assert not run_set.run.confirmed
    refused_start(run_set, control, "connections-unconfirmed")


def test_a_pick_that_moved_since_the_confirm_is_not_confirmed(run_set: RunSet) -> None:
    """Break 2: "Use these parameters" puts old channels back; a confirmed card stayed confirmed."""
    control = open_lockin(run_set)
    run_set.run.removePick("sources", 1)
    confirm(run_set)
    run_set.run.useParameters(
        run_fake.LOCKIN,
        {
            "picks": {
                "lockin": [{"channel": "sr830:ref"}],
                "sources": [{"channel": "sr830:aux1"}, {"channel": "smu1:a"}],
                "meter": [{"channel": "dmm:v"}],
            }
        },
    )
    until(lambda: len(run_set.run.picks["sources"]) == 2, what="put back")
    assert not run_set.run.confirmed
    refused_start(run_set, control, "connections-unconfirmed")


def test_an_empty_form_does_not_start_on_the_last_confirmed_channels(
    run_set: RunSet,
) -> None:
    """Break 3: both boxes empty after channels were dropped, and Ctrl+Enter still started."""
    control = open_lockin(run_set)
    confirm(run_set)
    run_set.run.useParameters(
        run_fake.LOCKIN,
        {
            "picks": {
                "lockin": [{"channel": "gone:ref"}],
                "sources": [{"channel": "gone:a"}],
            }
        },
    )
    until(lambda: run_set.run.picks["lockin"] == [], what="dropped")
    refused_start(run_set, control, "not-on-instruments")


def test_a_role_left_empty_is_named_in_the_request(run_set: RunSet) -> None:
    """Break 4: a role left out of the request was filled from the page's binding at its turn."""
    control = open_lockin(run_set, NO_METER)
    confirm(run_set)
    run_set.run.removePick("sources", 0)
    run_set.run.removePick("sources", 0)
    confirm(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    run_set.run.start()
    until(lambda: run_set.run.confirmation, what="the summary")
    run_set.run.confirmStart()
    until(lambda: control.called("start"), what="the start")
    ((request,),) = control.called("start")
    assert request.roles["meter"] is None and request.roles["sources"] == ()
    assert list(request.roles) == ["lockin", "sources", "meter"]


def test_a_role_offered_no_channel_is_refused(run_set: RunSet) -> None:
    control = open_lockin(run_set, LOCKIN_INSTRUMENTS[1:])
    refused_start(run_set, control, "missing-role")


def test_a_role_offered_a_channel_and_left_empty_is_refused(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    confirm(run_set)
    # a record that names no channel for it: "Use these parameters" leaves the box empty
    record = {"picks": {"lockin": [], "sources": [{"channel": "sr830:aux1"}]}}
    run_set.run.useParameters(run_fake.LOCKIN, record)
    until(lambda: run_set.run.picks["lockin"] == [], what="left empty")
    refused_start(run_set, control, "not-bound")


def test_a_moved_pick_of_a_list_is_not_confirmed_until_moved_back(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    confirm(run_set)
    run_set.run.movePick("sources", 0, 1)
    assert not run_set.run.confirmed
    run_set.run.movePick("sources", 1, 0)
    assert run_set.run.confirmed


def test_a_pick_gone_from_the_instruments_is_refused(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    confirm(run_set)
    run_set.run.setPickSetting("sources", 0, "value", "0.1")  # the form is a person's
    set_instruments_roles(run_set, LOCKIN_INSTRUMENTS[:1] + LOCKIN_INSTRUMENTS[2:])
    refused_start(run_set, control, "not-on-instruments")


# The ways in.

WAYS = {
    "add": lambda rs: rs.queue.add(),
    "addSeries": lambda rs: rs.queue.addSeries("frequency", "1,2", False, {}),
}


@pytest.mark.parametrize("way", WAYS)
def test_every_way_into_the_queue_is_refused(queue_set: QueueSet, way: str) -> None:
    queue_ready(queue_set)
    queue_set.rs.run.editConnections()
    seen = collect_refusals(queue_set.queue.refusedProblem)
    WAYS[way](queue_set)
    assert codes(seen) == ["connections-unconfirmed"]
    settle()
    assert not [c for c in queue_set.fake.calls if c[0].startswith("add")]


# The guard: a new way to start or queue has to be written down here, with how it passes the gate.

BRIDGES = Path(__file__).parents[2] / "src" / "nanoapp" / "bridges"
ENTRIES = {
    ("control", "start"),
    ("queue", "add"),
    ("queue", "add_series"),
    ("queue", "repeat_series"),
}
ASKS = {"run_request", "present_request", "request", "_request"}
CALLS = {
    # the request comes from `RunStart.preflight`, which asks `Run.run_request`
    "run/start.py:begin:control.start",
    "run/start.py:job:control.start",
    # both ask `Queue._request`, which asks `Run.run_request`
    "queue.py:_add:queue.add",
    "queue.py:addSeries:queue.add_series",
    # requests already in the queue, made through the gate when added
    "queue.py:repeatSeries:queue.repeat_series",
    "queue.py:_put_back:queue.add",
    "queue.py:work:queue.add",  # `_put_back`'s job
    # who asks for a request: the gate, and what only looks at the form
    "run/__init__.py:run_request:request",  # the gate
    "run/__init__.py:present_request:request",  # for previews: never started or queued
    "run/start.py:preflight:_request",  # is `Run.run_request`
    "run/check.py:recheck:_request",
    "run/check.py:show:_request",
    "run/check.py:_preview:_request",
    "run/plan.py:ask:_request",
    "run/plan.py:_answered:_request",
    "run/confirm.py:accept:_request",  # compared with the one asked, never started
    "run/confirm.py:_answered:_request",
    "queue.py:_request:run_request",
    "queue.py:_request:present_request",  # the earlier refusals, before the gate
    "queue.py:add:_add",
    "queue.py:_add:_request",
    "queue.py:addSeries:_request",
    "queue.py:seriesPreview:present_request",
    "queue.py:_requests:present_request",  # the controller row of the series dialog
    "queue.py:_series_said:present_request",
}


def _calls() -> set[str]:
    found = set()
    for path in sorted(BRIDGES.rglob("*.py")):
        tree = ast.parse(path.read_text("utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef):
                continue
            for node in ast.walk(function):
                if not isinstance(node, ast.Call):
                    continue
                call = node.func
                if not isinstance(call, ast.Attribute):
                    continue
                owner = getattr(call.value, "attr", getattr(call.value, "id", ""))
                where = f"{path.relative_to(BRIDGES).as_posix()}:{function.name}"
                for thing, name in ENTRIES:
                    if call.attr == name and owner.lstrip("_") == thing:
                        found.add(f"{where}:{thing}.{name}")
                if call.attr in ASKS and owner in ("self", "_run", "_edit"):
                    found.add(f"{where}:{call.attr}")
    return found


def test_every_start_and_queue_entry_is_written_down_with_its_gate() -> None:
    assert _calls() - CALLS == set(), (
        "a new way to a run: send it through Run.run_request"
    )
    gated = {"run/__init__.py:run_request:request", "run/start.py:preflight:_request"}
    assert gated <= _calls()


def test_a_record_leaves_empty_the_roles_it_has_no_channel_for(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    run.setPickChannel("meter", 0, "dmm:v")
    run.addPick("sources", "keithley:a")
    record = {
        "experiment": run.experiment["ref"],
        "picks": {"lockin": [{"channel": "sr830:ref"}]},
    }
    run.useParameters(run.experiment["ref"], record)
    assert run.picks["meter"] == [] and run.picks["sources"] == []


@pytest.mark.parametrize("adds", [False, True], ids=["start", "add"])
def test_an_edit_opened_under_the_before_run_sheet_stops_it(
    queue_set: QueueSet, adds: bool
) -> None:
    """The summary's sheet starts (or queues) later than it was asked: the gate again."""
    rs = queue_set.rs
    control = open_lockin(rs)
    until(lambda: queue_set.queue._hub.queue is not None, what="the queue")
    wired(rs)
    until(lambda: rs.run.canStart, what="the form")
    queue_set.queue.add() if adds else rs.run.start()
    until(lambda: rs.run.confirmation, what="the lines")
    seen = collect_refusals(rs.run.refusedProblem)
    queued = collect_refusals(queue_set.queue.refusedProblem)
    rs.run.editConnections()
    rs.run.confirmStart()
    settle()
    assert codes(queued if adds else seen) == ["connections-unconfirmed"]
    assert control.called("start") == []
    assert not [c for c in queue_set.fake.calls if c[0].startswith("add")]


def test_a_confirmed_channel_that_leaves_the_instruments_is_confirmed_no_longer(
    run_set: RunSet,
) -> None:
    """The saved choice still equals the picks: it is the channel that is not there."""
    open_lockin(run_set)
    # the person's own pick: it stays in the form when the instruments lose the channel
    run_set.run.setPickChannel("lockin", 0, "sr830:ref")
    confirm(run_set)
    set_instruments_roles(run_set, LOCKIN_INSTRUMENTS[1:])
    until(lambda: not run_set.run.confirmed, what="the lost channel")


def saved_path(rs: RunSet) -> Path:
    shell, data = rs.base.shell, rs.base.context.data_folder
    return data.connections_path(shell.current_user(), shell.project)


def test_confirm_writes_what_is_shown_over_a_file_changed_elsewhere(
    run_set: RunSet,
) -> None:
    """Attack break 10: the cached choice looked equal, and nothing was written."""
    open_lockin(run_set)
    confirm(run_set)
    path = saved_path(run_set)
    mine = path.read_text()
    path.write_text(mine.replace("sr830:aux1", "smu1:b"))
    run_set.run.editConnections()
    confirm(run_set)
    assert path.read_text() == mine


def test_confirm_in_a_project_whose_folder_is_gone_makes_nothing(
    run_set: RunSet,
) -> None:
    """Attack break 6: Confirm made the old folder again and the run went into it."""
    control = open_lockin(run_set)
    confirm(run_set)
    folder = saved_path(run_set).parent
    folder.rename(folder.with_name("renamed-elsewhere"))
    refused_start(run_set, control, "save-folder")
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.confirmConnections()
    assert codes(seen) == ["save-folder"]
    assert not folder.exists()


def test_a_refused_binding_still_leaves_the_experiment_open(run_set: RunSet) -> None:
    open_lockin(run_set)
    live = run_set.live.live
    live.refuse["bind_scope"] = Refused(run_fake.Problem("busy", {"name": "x"}))
    ref = run_set.connections.experiment
    run_set.connections.close()
    seen = collect_refusals(run_set.connections.refusedProblem)
    run_set.connections.open(ref)
    assert codes(seen) == ["busy"]
    assert run_set.connections.experiment == ref and run_set.connections.roles


def test_a_waiting_run_names_the_channels_that_are_confirmed_no_longer(
    real_queue_set: QueueSet,
) -> None:
    """Attack break 3: the row did not say which channels the run would drive."""
    qs = real_queue_set
    queue_ready(qs)
    qs.queue.add()
    until(lambda: qs.queue.entries, what="the entry")

    def named() -> dict[str, list[str]]:
        rows = qs.queue.entries[0]["differs"]
        return {r["role"]: r["value"] for r in rows if r.get("kind") == "role"}

    assert named() == {}
    gate, drain = (qs.rs.run.picks[n][0]["channel"] for n in ("gate", "drain"))
    both = [(n, c) for n in ("gate", "drain") for c in (gate, drain)]
    set_instruments_roles(qs.rs, tuple(instruments_role(n, c) for n, c in both))
    qs.rs.run.setPickChannel("gate", 0, drain)
    qs.rs.run.setPickChannel("drain", 0, gate)
    assert named() == {}  # nothing confirmed yet: the run's channels still are
    confirm(qs.rs)
    until(lambda: named(), what="the channels named")
    assert named() == {"gate": [gate], "drain": [drain]}
    # every run of a series made of it keeps those channels, and its row says so
    qs.queue.repeatSeries([qs.queue.entries[0]["id"]], "vds", "0.2,0.3", False, {})
    until(lambda: len(qs.queue.entries) == 2, what="the series")
    for entry in qs.queue.entries:
        rows = {r["name"]: r["text"] for r in entry["differs"]}
        assert (rows["gate"], rows["drain"]) == (gate, drain)
