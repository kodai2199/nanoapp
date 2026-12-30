"""The Queue bridge and series over queued runs (M8.1 R5, R9): the targets a selection
shares, the repeat and its preview, the series block an entry shows, removing a series."""

from __future__ import annotations

import threading
from types import SimpleNamespace

from nanoapp_core.errors import RunRefused
from nanoapp_core.runcontrol import Pick, Request
from nanoapp_core.wiring import Candidate
from nanoapp_sdk.problem import Problem
from tests.bridges.test_bridges_queue import dones, refusals
from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import FORM_REF, make_entry

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

BLOCK = {
    "id": "2026-12-09T15-02-11",
    "step": 3,
    "of": 30,
    "value": {"name": "vds", "unit": "V", "set": 0.3},
}


def two_waiting(qs: QueueSet) -> None:
    ready(qs)
    qs.fake.show(entries=(make_entry(1), make_entry(2)))
    until(lambda: qs.queue.waiting == 2, what="the view")


def test_a_selection_offers_the_targets_it_shares_with_their_labels(
    queue_set: QueueSet,
) -> None:
    two_waiting(queue_set)
    queue_set.fake.say["shared_targets"] = ("vds",)
    assert queue_set.queue.sharedTargets([1, 2]) == [
        {"target": "vds", "label": "vds", "unit": "V"}
    ]
    assert queue_set.fake.called("shared_targets") == [((1, 2),)]
    queue_set.fake.say["shared_targets"] = ()
    assert queue_set.queue.sharedTargets([1, 2]) == []
    assert queue_set.queue.sharedTargets([]) == []


def test_a_stale_selection_offers_nothing(queue_set: QueueSet) -> None:
    two_waiting(queue_set)
    queue_set.fake.refuse["shared_targets"] = KeyError(9)
    assert queue_set.queue.sharedTargets([1, 9]) == []


def test_the_repeat_preview_counts_values_and_runs_in_all(queue_set: QueueSet) -> None:
    two_waiting(queue_set)
    assert queue_set.queue.repeatPreview([1, 2], "vds", "0.1:0.3:0.1") == {
        "count": 3,
        "runs": 6,
        "values": ["0.1", "0.2", "0.3"],
        "problem": {},
    }
    (request, parameter, text, settle) = queue_set.fake.called("series_values")[0]
    assert (request.experiment, parameter, text, settle) == (
        FORM_REF,
        "vds",
        "0.1:0.3:0.1",
        None,
    )


def test_the_repeat_preview_refuses_more_than_200_runs_in_all(
    queue_set: QueueSet,
) -> None:
    two_waiting(queue_set)
    queue_set.fake.say["series_values"] = (tuple(float(i) for i in range(101)), None)
    shown = queue_set.queue.repeatPreview([1, 2], "vds", "0:100:1")
    assert shown["problem"]["code"] == "series-too-many"
    assert shown["problem"]["facts"] == {"count": 202}
    queue_set.fake.say["series_values"] = ((), Problem("step-zero"))
    assert queue_set.queue.repeatPreview([1, 2], "vds", "1:2:0")["problem"]["code"] == (
        "step-zero"
    )
    assert queue_set.queue.repeatPreview([], "vds", "1")["problem"]["code"] == (
        "unknown-entry"
    )


def test_repeat_series_replaces_the_selected_runs_off_the_window_thread(
    queue_set: QueueSet,
) -> None:
    two_waiting(queue_set)
    queue_set.fake.say["series_values"] = ((1.0, 2.0), None)
    seen = dones(queue_set.queue)
    queue_set.queue.repeatSeries([1, 2], "vds", "1,2", True)
    until(lambda: seen, what="the series made")
    assert queue_set.fake.called("repeat_series") == [
        ((1, 2), "vds", "1,2", True, None)
    ]
    assert queue_set.fake.threads["repeat_series"] != threading.current_thread().name
    assert seen == [("repeatSeries", 4)]
    until(
        lambda: (
            [e["kind"] for e in queue_set.queue.entries]
            == ["run", "run", "hold", "run", "run"]
        ),
        what="the blocks",
    )


def test_a_repeat_the_core_refuses_says_why_and_changes_nothing(
    queue_set: QueueSet,
) -> None:
    two_waiting(queue_set)
    queue_set.fake.refuse["repeat_series"] = RunRefused(
        "no", problems={"vds": Problem("series-too-many", {"count": 250})}
    )
    seen = refusals(queue_set.queue)
    queue_set.queue.repeatSeries([1, 2], "vds", "1:2:1", False)
    until(lambda: seen, what="the refusal")
    assert seen == [("repeatSeries", "series-too-many", {"count": 250})]
    assert queue_set.queue.waiting == 2
    queue_set.fake.refuse["repeat_series"] = KeyError(2)
    queue_set.queue.repeatSeries([1, 2], "vds", "1", False)
    until(lambda: len(seen) == 2, what="the second refusal")
    assert seen[1][:2] == ("repeatSeries", "unknown-entry")


def test_an_entry_shows_its_series_block_and_a_single_run_none(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    request = Request(FORM_REF, {"vds": 0.3}, series=BLOCK)
    queue_set.fake.show(entries=(make_entry(1, request=request), make_entry(2)))
    until(lambda: len(queue_set.queue.entries) == 2, what="the view")
    first, second = queue_set.queue.entries
    assert first["series"] == BLOCK and second["series"] == {}


def test_remove_series_drops_the_waiting_rows_of_one_series(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    request = Request(FORM_REF, {"vds": 0.3}, series=BLOCK)
    queue_set.fake.show(entries=(make_entry(1, request=request), make_entry(2)))
    until(lambda: queue_set.queue.waiting == 2, what="the view")
    seen = dones(queue_set.queue)
    refused = refusals(queue_set.queue)
    queue_set.queue.removeSeries(BLOCK["id"])
    assert queue_set.fake.called("remove_series") == [(BLOCK["id"],)]
    assert seen == [("removeSeries", BLOCK["id"])]
    until(lambda: queue_set.queue.waiting == 1, what="the series gone")
    queue_set.queue.removeSeries(BLOCK["id"])
    assert [r[:2] for r in refused] == [("removeSeries", "unknown-entry")]


def test_the_instruments_temperature_is_offered_with_its_label_in_the_apps_language(
    queue_set: QueueSet,
) -> None:
    two_waiting(queue_set)
    queue_set.fake.say["shared_targets"] = ("vds", "temperature")
    assert queue_set.queue.sharedTargets([1, 2])[1] == {
        "target": "temperature",
        "label": "Temperature",
        "unit": "K",
    }
    queue_set.rs.base.context.language = "it"
    assert queue_set.queue.sharedTargets([1, 2])[1]["label"] == "Temperatura"


def test_a_series_over_temperature_says_each_step_waits(
    queue_set: QueueSet,
) -> None:
    two_waiting(queue_set)
    queue_set.rs.controls.control.channels_of = lambda kind: ("cryo:sample",)
    queue_set.fake.say["series_values"] = ((80.0, 120.0), None)
    shown = queue_set.queue.repeatPreview([1, 2], "temperature", "80, 120")
    assert (shown["count"], shown["runs"], shown["problem"]) == (2, 4, {})
    assert shown["settles"] is True  # the dialog asks what each step waits for
    assert "settles" not in queue_set.queue.repeatPreview([1, 2], "vds", "80, 120")
    queue_set.fake.say["series_values"] = (tuple(float(i) for i in range(1, 151)), None)
    assert queue_set.queue.repeatPreview([1], "temperature", "1:150:1")["runs"] == 150
    shown = queue_set.queue.repeatPreview([1, 2], "temperature", "1:150:1")
    assert shown["problem"]["code"] == "series-too-many"
    assert shown["problem"]["facts"] == {"count": 300}


def controllers(qs: QueueSet, *channels: str) -> None:
    """Two waiting runs, the instruments with `channels` as temperature controllers."""
    two_waiting(qs)
    qs.rs.live.live.fits["TemperatureController"] = [Candidate(c) for c in channels]
    qs.rs.controls.control.channels_of = lambda kind: channels


def test_no_series_over_temperature_before_its_controller_is_confirmed(
    queue_set: QueueSet,
) -> None:
    controllers(queue_set, "cryo:sample")
    seen = refusals(queue_set.queue)
    queue_set.queue.lookController(True, [1, 2], "")
    shown = queue_set.queue.controller  # one controller only: still not taken
    assert (shown["pick"], shown["confirmed"], shown["confirmable"]) == (
        None,
        False,
        False,
    )
    queue_set.queue.repeatSeries([1, 2], "temperature", "80", False, {})
    assert [code for _, code, *_ in seen] == ["connections-unconfirmed"]
    assert not queue_set.fake.called("repeat_series")


def test_the_confirmed_controller_goes_with_the_series(queue_set: QueueSet) -> None:
    controllers(queue_set, "cryo:sample", "other:sample")
    settle = {"tolerance": "0.2", "dwell": "30", "timeout": "600"}
    queue_set.queue.lookController(True, [1, 2], "other:sample")
    assert not queue_set.queue.controller["confirmed"]
    queue_set.queue.confirmController()
    assert queue_set.queue.controller["confirmed"]
    assert queue_set.queue.controller["why"] == {}
    queue_set.queue.lookController(True, [1, 2], "")  # saved: suggested again
    assert queue_set.queue.controller["pick"]["channel"] == "other:sample"
    seen = refusals(queue_set.queue)
    queue_set.queue.repeatSeries([1, 2], "temperature", "80", False, settle)
    until(lambda: queue_set.fake.called("repeat_series"), what="the series")
    [call] = queue_set.fake.called("repeat_series")
    assert call[:6] == ((1, 2), "temperature", "80", False, settle, "other:sample")
    assert seen == []
    queue_set.queue.repeatPreview([1, 2], "temperature", "80", settle)
    assert queue_set.fake.called("series_values")[-1][-1] == settle


def cryostat(address: str) -> SimpleNamespace:
    return SimpleNamespace(driver="sim-cryostat", address=address, aliases=())


def test_a_series_goes_to_no_other_controller_than_the_dialog_shows(
    queue_set: QueueSet,
) -> None:
    controllers(queue_set, "cryo:sample", "other:sample")
    queue, rs = queue_set.queue, queue_set.rs
    data = rs.base.context.data_folder
    path = data.connections_path(rs.shell.current_user(), rs.shell.project)
    queue.lookController(True, [1, 2], "other:sample")
    queue.confirmController()
    theirs = path.read_bytes()  # what another app will have confirmed
    queue.lookController(True, [1, 2], "cryo:sample")
    queue.confirmController()
    path.write_bytes(theirs)
    seen = refusals(queue)
    queue.repeatSeries([1, 2], "temperature", "80", False, {})
    assert [code for _, code, *_ in seen] == ["controller-changed"]
    assert not queue_set.fake.called("repeat_series")
    assert queue.controller["pick"]["channel"] == "other:sample"


def test_a_controller_replaced_since_it_was_confirmed_is_refused(
    queue_set: QueueSet,
) -> None:
    controllers(queue_set, "cryo:sample")
    channels = queue_set.rs.live.live.channels
    channels.defined = lambda: {"cryo": cryostat("CRYO::0")}
    queue_set.queue.lookController(True, [1, 2], "cryo:sample")
    queue_set.queue.confirmController()
    assert queue_set.queue.controller["confirmed"]
    channels.defined = lambda: {"cryo": cryostat("CRYO::1")}
    queue_set.queue.lookController(True, [1, 2], "")
    shown = queue_set.queue.controller
    assert (shown["confirmed"], shown["why"]["code"]) == (False, "instrument-replaced")
    seen = refusals(queue_set.queue)
    queue_set.queue.repeatSeries([1, 2], "temperature", "80", False, {})
    assert [code for _, code, *_ in seen] == ["instrument-replaced"]
    assert not queue_set.fake.called("repeat_series")


def test_an_empty_box_says_to_choose_and_a_taken_channel_cannot_be_confirmed(
    queue_set: QueueSet,
) -> None:
    controllers(queue_set, "cryo:sample", "smu1:a")
    queue_set.queue.lookController(True, [1, 2], "")
    shown = queue_set.queue.controller
    assert (shown["why"]["code"], shown["confirmable"]) == ("missing-role", False)
    busy = Request(FORM_REF, {}, roles={"gate": Pick("smu1:a")})
    queue_set.fake.show(entries=(make_entry(1, request=busy),))
    until(lambda: queue_set.queue.waiting == 1, what="the run with a gate")
    queue_set.fake.say["series_values"] = ((80.0,), None)
    queue_set.queue.lookController(True, [1], "smu1:a")
    shown = queue_set.queue.controller
    assert (shown["why"]["code"], shown["confirmable"]) == ("used-twice", False)


def test_the_pages_confirm_keeps_the_controllers_confirmation(
    queue_set: QueueSet,
) -> None:
    controllers(queue_set, "cryo:sample")
    queue_set.queue.lookController(True, [], "cryo:sample")
    queue_set.queue.confirmController()
    queue_set.rs.run.confirmConnections()
    queue_set.queue.lookController(True, [], "")
    assert queue_set.queue.controller["confirmed"]
