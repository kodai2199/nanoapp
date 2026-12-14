"""Series over queued runs, on a fake control (M8.1 R5): repeat the selected waiting runs
once per value, the shared targets they offer, the series block each request carries, and
removing a series. A single form's series (`add_series`) is the case of one run."""

import re

import pytest

from nanoapp_core.errors import RunRefused
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import MAX_SERIES

from core_support.queue_rig import OTHER, sweep

ID = re.compile(r"^\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d(-\d+)?$")


def kinds(queue):
    return [e.kind for e in queue.view().entries]


def rows(queue):
    return [e for e in queue.view().entries if e.kind == "run"]


def test_the_selected_runs_become_one_block_per_value_in_their_order(made):
    queue = made()
    before = queue.add(sweep(stop="1"))
    a = queue.add(sweep(stop="2", vds="0.5"))
    b = queue.add(sweep(stop="3", vds="0.6"))
    after = queue.add(sweep(stop="4"))
    entries = queue.repeat_series([a.id, b.id], "vds", "0.1; 0.2")
    shown = rows(queue)
    assert [e.id for e in shown] == [before.id, *(e.id for e in entries), after.id]
    assert [(e.request.values["stop"], e.request.values["vds"]) for e in entries] == [
        ("2", 0.1),
        ("3", 0.1),
        ("2", 0.2),
        ("3", 0.2),
    ]
    assert a.id not in {e.id for e in shown} and b.id not in {e.id for e in shown}
    assert before.request.series is None and after.request.series is None


def test_each_request_carries_its_series_block(made):
    queue = made()
    a = queue.add(sweep())
    b = queue.add(sweep())
    entries = queue.repeat_series([a.id, b.id], "vds", "0.1; 0.2; 0.3")
    blocks = [e.request.series for e in entries]
    assert len({s["id"] for s in blocks}) == 1 and ID.match(blocks[0]["id"])
    assert [(s["step"], s["of"]) for s in blocks] == [
        (1, 3),
        (1, 3),
        (2, 3),
        (2, 3),
        (3, 3),
        (3, 3),
    ]
    assert blocks[2]["value"] == {"name": "vds", "unit": "V", "set": 0.2}


def test_a_series_on_one_form_is_the_case_of_one_run(made):
    queue = made()
    entries = queue.add_series(sweep(), "vds", "0.1; 0.2")
    assert [e.request.series["step"] for e in entries] == [1, 2]
    assert {e.request.series["of"] for e in entries} == {2}
    assert entries[1].request.series["value"] == {
        "name": "vds",
        "unit": "V",
        "set": 0.2,
    }
    assert queue.add(sweep()).request.series is None


def test_two_series_made_in_one_second_have_two_ids(made):
    queue = made()
    one = queue.add_series(sweep(), "vds", "0.1; 0.2")
    two = queue.add_series(sweep(), "vds", "0.1; 0.2")
    assert one[0].request.series["id"] != two[0].request.series["id"]


def test_only_the_targets_every_selected_run_has_are_offered(made):
    queue = made()
    a = queue.add(sweep())
    b = queue.add(sweep())
    other = queue.add(Request(OTHER, {"gate": 1.0}))
    both = queue.shared_targets([a.id, b.id])
    assert {"vds", "stop", "step", "points"} <= set(both)
    assert "mode" not in both  # text, not a number
    assert queue.shared_targets([a.id, other.id]) == ()
    assert queue.shared_targets([other.id]) == ("gate",)
    with pytest.raises(RunRefused) as caught:
        queue.repeat_series([a.id, other.id], "vds", "0.1; 0.2")
    assert caught.value.problems["vds"].code == "series-unknown-parameter"
    assert [e.id for e in rows(queue)] == [a.id, b.id, other.id]


def test_a_series_has_at_most_200_runs_in_all(made):
    queue = made()
    ids = [queue.add(sweep()).id for _ in range(3)]
    assert MAX_SERIES == 200
    with pytest.raises(RunRefused) as caught:
        queue.repeat_series(ids, "points", "1:67:1")  # 67 values x 3 runs = 201
    assert caught.value.problems["points"].code == "series-too-many"
    assert caught.value.problems["points"].facts["count"] == 201
    assert [e.id for e in rows(queue)] == ids
    assert len(queue.repeat_series(ids, "points", "1:66:1")) == 198


def test_a_value_a_run_refuses_adds_nothing(made):
    queue = made()
    a = queue.add(sweep())
    b = queue.add(sweep())
    with pytest.raises(RunRefused) as caught:
        queue.repeat_series([a.id, b.id], "vds", "0.1; 4")
    assert caught.value.problems["vds"].code == "series-above-max"
    assert [e.id for e in rows(queue)] == [a.id, b.id]


def test_a_stale_or_hold_id_refuses_everything(made):
    queue = made()
    a = queue.add(sweep())
    b = queue.add(sweep())
    point = queue.add_hold(b.id)
    for bad in (999, point.id):
        with pytest.raises(KeyError):
            queue.repeat_series([a.id, bad], "vds", "0.1; 0.2")
        with pytest.raises(KeyError):
            queue.shared_targets([a.id, bad])
    assert [e.id for e in queue.view().entries] == [a.id, point.id, b.id]


def test_wait_between_puts_a_hold_between_steps_not_between_runs(made):
    queue = made()
    a = queue.add(sweep())
    b = queue.add(sweep())
    entries = queue.repeat_series(
        [a.id, b.id], "vds", "0.1; 0.2; 0.3", wait_between=True
    )
    assert len(entries) == 6
    assert kinds(queue) == ["run", "run", "hold", "run", "run", "hold", "run", "run"]
    plain = made()
    c = plain.add(sweep())
    plain.repeat_series([c.id], "vds", "0.1; 0.2")
    assert kinds(plain) == ["run", "run"]


def test_removing_a_series_removes_its_waiting_rows_and_holds_only(made):
    queue = made()
    first = queue.add(sweep(stop="1"))
    a = queue.add(sweep())
    b = queue.add(sweep())
    last = queue.add(sweep(stop="9"))
    entries = queue.repeat_series([a.id, b.id], "vds", "0.1; 0.2", wait_between=True)
    other = queue.add_series(sweep(), "vds", "0.7; 0.8")
    series = entries[0].request.series["id"]
    assert queue.remove_series(series) == 4
    assert [e.id for e in queue.view().entries] == [
        first.id,
        last.id,
        *(e.id for e in other),
    ]
    with pytest.raises(KeyError):
        queue.remove_series(series)


def test_a_series_whose_first_steps_ran_removes_what_still_waits(fake, made):
    queue = made()
    entries = queue.add_series(sweep(), "vds", "0.1; 0.2; 0.3", wait_between=True)
    queue.run()
    assert fake.started[-1] == entries[0].request
    assert queue.remove_series(entries[0].request.series["id"]) == 2
    assert queue.view().entries == ()
    fake.end()
