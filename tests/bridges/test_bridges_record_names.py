"""A waiting run drives only the instrument that was confirmed, whatever the names did since:
the record speaks of the names of the request."""

from __future__ import annotations

from dataclasses import replace

import pytest
from nanoapp_core import wiring


from tests.bridges.test_bridges_queue_holds_real import SHORT, finish, line_up
from tests.bridges.test_bridges_run_replaced import confirmed_form
from tests.bridges.test_bridges_run_real import LIMITS, REF, fill, rig
from tests.bridges_support import until
from tests.queue_support import QueueSet

pytest_plugins = (
    "tests.bridges_support",
    "tests.run_support",
    "tests.queue_support",
)


@pytest.mark.parametrize("how", ["rename a spare onto it", "add it again elsewhere"])
def test_a_waiting_run_does_not_drive_another_meter(
    real_queue_set: QueueSet, worker_token: str, tmp_path, how: str
) -> None:
    qs = real_queue_set
    rs, queue = qs.rs, qs.queue
    instruments = rig(rs, limits=False)
    for name in ("rack", "smu2"):  # one meter plays both roles, smu2 is a spare
        instruments.addInstrument(name, "file-source-meter", str(tmp_path / name))
    instruments.setChannelLabel("rack", "a", "gate")
    instruments.setChannelLabel("rack", "b", "drain")

    def all_connected() -> None:
        until(
            lambda: all(i["state"] == "connected" for i in instruments.instruments),
            what="connected",
        )

    def limits(name: str) -> None:
        for channel in ("a", "b"):
            for limit, text in LIMITS.items():
                instruments.setChannelLimit(name, channel, limit, text)

    rs.experiments.open(REF)
    instruments.connectAll()
    all_connected()
    limits("rack")
    limits("smu2")
    until(lambda: rs.run.experiment.get("ref") == REF, what="the form")
    fill(rs, **SHORT)  # confirmed: gate = rack:a
    instruments.renameInstrument(
        "rack", "smu1"
    )  # still the same meter, still confirmed
    until(
        lambda: rs.run.confirmed and rs.run.canStart, what="confirmed after the rename"
    )
    queue.add()
    until(lambda: queue.waiting == 1, what="the entry waiting")
    live = rs.base.context.live_factory.live
    instruments.removeInstrument("smu1")
    until(lambda: not live.connections.removing, what="the removal over")
    if how == "rename a spare onto it":
        instruments.renameInstrument("smu2", "smu1")
        other = tmp_path / "smu2"
    else:
        other = tmp_path / "third"
        instruments.addInstrument("smu1", "file-source-meter", str(other))
        instruments.setChannelLabel("smu1", "a", "gate")
        instruments.setChannelLabel("smu1", "b", "drain")
        rs.experiments.open(REF)
        instruments.connectInstrument("smu1")
        all_connected()
        limits("smu1")
    all_connected()
    pids = list(live.pids())
    queue.run()
    until(lambda: queue.held or not queue.waiting, what="the answer")
    until(lambda: not queue.on and not rs.run.view["busy"], timeout=60, what="still")
    log = other / "voltages.jsonl"
    sent = log.read_text().replace("\n", " ") if log.exists() else ""
    pids += list(live.pids())
    finish(qs, pids)
    assert not sent, "a waiting run drove a meter nobody confirmed"


def test_a_waiting_series_does_not_drive_another_cryostat(
    real_queue_set: QueueSet, worker_token: str
) -> None:
    qs = real_queue_set
    rs, queue = qs.rs, qs.queue
    instruments = rig(rs)
    live = rs.base.context.live_factory.live

    def cryostat(name: str, address: str) -> None:
        instruments.addInstrument(name, "sim-cryostat", address)
        instruments.connectInstrument(name)
        until(
            lambda: any(
                i["name"] == name and i["state"] == "connected"
                for i in instruments.instruments
            ),
            timeout=30,
            what="the cryostat",
        )
        instruments.setChannelLimit(name, "sample", "max_temperature", "400")
        instruments.setChannelLimit(name, "sample", "max_rate", "100")

    cryostat("cold", "CRYO::0")
    line_up(qs, REF, **SHORT)
    ids = [e["id"] for e in queue.entries if e["kind"] == "run"]
    refused = []
    queue.refusedProblem.connect(lambda a, p: refused.append((a, p["code"])))
    queue.lookController(True, ids, "cold:sample")
    queue.confirmController()
    assert queue.controller["confirmed"], queue.controller["why"]
    queue.lookController(False, ids, "")
    instruments.renameInstrument("cold", "cryo")
    queue.lookController(True, ids, "")
    assert queue.controller["confirmed"], queue.controller["why"]  # same cryostat
    queue.repeatSeries(
        ids,
        "temperature",
        "300",
        False,
        {"tolerance": "50", "dwell": "0.2", "timeout": "60"},
    )
    until(
        lambda: refused or any(e.get("series") for e in queue.entries),
        timeout=30,
        what="answer",
    )
    assert not refused, refused
    queue.lookController(False, ids, "")
    instruments.removeInstrument("cryo")
    until(lambda: not live.connections.removing, what="the removal over")
    cryostat("cryo", "CRYO::9")  # another device under the name, confirmed by nobody
    pids = list(live.pids())
    sent, walk = [], live.walks.set
    live.walks.set = lambda channel, value: (
        sent.append((channel, value)) or walk(channel, value)
    )
    queue.run()
    until(lambda: queue.held or not queue.waiting, timeout=60, what="the answer")
    until(lambda: not queue.on and not rs.run.view["busy"], timeout=60, what="still")
    pids += list(live.pids())
    finish(qs, pids)
    assert not sent, "the series set the temperature of a cryostat nobody confirmed"


@pytest.mark.parametrize("removed", [True, False])
def test_two_instruments_queued_and_one_takes_the_others_name(
    run_set, removed: bool
) -> None:
    """gate=smu1, drain=smu2: smu1 is removed and smu2 renamed to its name. Each name the run
    carries is checked, not only the record's."""
    now = confirmed_form(run_set, ("gate", "drain"), ("smu1:a", "smu2:b"))
    request = run_set.run.run_request()
    other = now["smu2"]
    if removed:
        del now["smu1"]
        now.pop("smu2")
        now["smu1"] = replace(other, name="smu1", aliases=("smu2",))
    else:
        now.pop("smu2")
        now["smu3"] = replace(other, name="smu3", aliases=("smu2",))
    stale = wiring.at_turn(request.picked(), request.made_on, now)
    assert stale == ({"smu1": True} if removed else {})
