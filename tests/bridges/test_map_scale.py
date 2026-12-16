"""A map and a family of curves at scale (M8.1, R4): 4 000 000 cells in flat arrays, and every curve of
a family kept (M8.2, C16)."""

from __future__ import annotations

import threading
import time
import tracemalloc
from typing import Any

from PySide6.QtCore import QTimer

from nanoapp.mapfeed import MapFeed
from nanoapp.mapitem import MapItem
from nanoapp.plot import BuiltPlot, CurvesFeed
from nanoapp_core.plotmodel import MAX_CELLS, MAX_CURVES, plot_spec
from tests.bridges.test_plot_feeds import REF, begin, family_rows, LAYOUT
from tests.bridges_support import until
from tests.run_support import ready, RunSet
from tools.fakes.run import make_offer
from tests.speed_support import budget

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.runs_support")

SIDE = 2000
MEMORY_BOUND = (
    120 * 1024 * 1024
)  # the cells take 8 bytes each: 32 MB, and a little over
FLUSH_BOUND = 1.0  # seconds, to flush and read the range of the full map


def test_the_cap_is_four_million_cells() -> None:
    assert MAX_CELLS == 4_000_000


def test_a_2000_by_2000_map_fed_point_by_point_fills_every_cell(qapp: Any) -> None:
    feed = MapFeed(xs=range(SIDE), ys=range(SIDE))
    for i in range(SIDE):  # a serpentine, as a sweep goes
        order = range(SIDE) if i % 2 == 0 else range(SIDE - 1, -1, -1)
        for j in order:
            feed.append([float(i)], [float(j)], [float(i * SIDE + j)])
    began = time.monotonic()
    feed.flush()
    assert feed.filled == SIDE * SIDE and feed.zRange == [0.0, float(SIDE * SIDE - 1)]
    assert time.monotonic() - began < FLUSH_BOUND
    assert (feed.columns, feed.rows) == (SIDE, SIDE) and not feed.skipped
    assert feed.cell(0, 0) == 0.0 and feed.cell(SIDE - 1, SIDE - 1) == SIDE * SIDE - 1.0
    assert feed.cell(5, 7) == 5.0 * SIDE + 7


def test_a_2000_by_2000_map_stays_within_the_memory_bound(qapp: Any) -> None:
    tracemalloc.start()
    try:
        feed = MapFeed(xs=range(SIDE), ys=range(SIDE))
        row = [float(j) for j in range(SIDE)]
        for i in range(SIDE):
            feed.append([float(i)] * SIDE, row, row)
        feed.flush()
        assert feed.filled == SIDE * SIDE
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < MEMORY_BOUND


def test_a_grid_that_is_not_declared_may_have_four_million_cells(qapp: Any) -> None:
    feed = MapFeed()
    for i in range(SIDE):
        feed.append([float(i)] * SIDE, [float(j) for j in range(SIDE)], [1.0] * SIDE)
    assert not feed.skipped and feed.filled == MAX_CELLS
    feed.append([float(SIDE)], [0.0], [1.0])  # one column more: over the cap
    assert feed.skipped and feed.filled == 0


def test_the_item_paints_a_big_map_in_slices_the_event_loop_turns_between(
    qapp: Any,
) -> None:
    feed = MapFeed(xs=range(SIDE), ys=range(SIDE))
    item = MapItem()
    item.feed = feed
    for i in range(SIDE):
        feed.append(
            [float(i)] * SIDE, [float(j) for j in range(SIDE)], [float(i)] * SIDE
        )
    turns: list[float] = []
    ticker = QTimer()
    ticker.timeout.connect(lambda: turns.append(time.monotonic()))
    ticker.start(5)
    item.render()
    until(lambda: item.drawn == SIDE * SIDE, what="the whole picture", timeout=60)
    ticker.stop()
    assert (
        item.full_renders >= 1 and len(turns) > 10
    )  # the loop turned while it painted
    assert max(b - a for a, b in zip(turns, turns[1:])) < 0.3
    image = item.image()
    assert image.width() == SIDE and image.height() == SIDE


# --- every curve of a family stays drawn (C16) ---------------------------------------------------------


def test_a_family_of_forty_one_keeps_every_curve(qapp: Any) -> None:
    family = CurvesFeed("vd", ["id"], "vg")
    family.append_rows(family_rows(24))
    family.append_rows(
        [
            {"vd": float(s), "id": 1.0, "vg": float(v)}
            for v in range(24, 41)
            for s in range(3)
        ]
    )
    series = family.series()
    assert [s["value"] for s in series] == [float(v) for v in range(41)]
    assert not any(s["others"] for s in series)
    assert [s["feed"].count for s in series] == [3] * 41
    family.append_rows([{"vd": 9.0, "id": 1.0, "vg": 0.0}])
    assert len(family.series()) == 41 and family.series()[0]["feed"].count == 4


def test_a_run_keeps_every_curve_of_a_family_while_it_goes_and_when_it_ends(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    control = ready(run_set)
    until(
        lambda: (
            not run_set.run.launching("check")
            and not run_set.run._check.check_timer.isActive()
        ),
        what="the checks done",
    )
    run_set.run.use_layout(REF, LAYOUT)
    begin(control, run_set)
    sent = control.kwargs["on_points"]
    sent(
        "r1",
        [{"f": 1.0, "X": 1.0, "Y": 1.0, "gate": float(i // 3)} for i in range(123)],
    )
    until(
        lambda: len(run_set.run.plots[1]["series"]) == 41, what="all forty-one curves"
    )
    control.show(state="done", busy=False, run="r1", started=100.0)
    until(lambda: run_set.run.view["state"] == "done", what="the end")
    series = run_set.run.plots[1]["series"]
    assert [s["value"] for s in series] == [float(v) for v in range(41)]
    assert not any(s["others"] for s in series)


# --- the window stays responsive while a map fills ---------------------------------------------------


def test_the_event_loop_turns_while_a_fast_map_fills_through_the_run_bridge(
    run_set: RunSet,
) -> None:
    grid = [float(i) for i in range(SIDE)]
    layout = {
        "columns": [{"name": n, "unit": "V"} for n in ("gate", "bias", "ids")],
        "plots": [
            {"map": True, "x": "gate", "y": "bias", "z": "ids", "xs": grid, "ys": grid}
        ],
    }
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    control = ready(run_set)
    until(
        lambda: (
            not run_set.run.launching("check")
            and not run_set.run._check.check_timer.isActive()
        ),
        what="the checks done",
    )
    run_set.run.use_layout(REF, layout)
    begin(control, run_set)
    feed = run_set.run.plots[0]["feed"]
    item = MapItem()
    item.feed = feed
    sent = control.kwargs["on_points"]

    pace = threading.Semaphore(
        0
    )  # a million points a second, 500 lines for each second

    def sweep() -> None:  # what a fast instrument does: a line of points at a time
        for i in range(SIDE):
            pace.acquire()
            sent(
                "r1",
                [
                    {"gate": float(i), "bias": grid[j], "ids": grid[j]}
                    for j in range(SIDE)
                ],
            )

    turns: list[float] = []
    ticker = QTimer()
    ticker.timeout.connect(lambda: turns.append(time.monotonic()))
    ticker.timeout.connect(lambda: pace.release(5))
    ticker.start(10)
    worker = threading.Thread(target=sweep)
    worker.start()
    until(lambda: feed.filled == SIDE * SIDE, what="the map filled")
    until(lambda: item.drawn == SIDE * SIDE, what="the whole picture")
    worker.join()
    ticker.stop()
    assert len(turns) > 50
    assert max(b - a for a, b in zip(turns, turns[1:])) < 0.3
