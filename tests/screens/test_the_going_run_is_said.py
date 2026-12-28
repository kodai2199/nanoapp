"""What the page says of a run that goes comes from the run, not the form (lead's fourth ruling,
point 13): its card, the readings under the plot, the paused line and the set-up, whatever the form
holds for the next run. Real core and worker, the simulated source meter."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QMetaObject

from tests.bridges_support import gone, until, worker_token  # noqa: F401
from tests.screens.test_connections_saved_at_confirm import opened
from tests.screens.test_experiment_page_real import (
    LIMITS,
    make_context,
    ready_instruments,
)

pytest_plugins = ("tests.bridges_support",)

AS_CONFIRMED = {"gate": "smu1:a", "drain": "smu1:b"}
SWAPPED = {"gate": "smu1:b", "drain": "smu1:a"}
RUN_CARD = "gate → smu1 b (drain) · drain → smu1 a (gate)"
FORM_CARD = "gate → smu1 a (gate) · drain → smu1 b (drain)"


def app(start_app, tmp_path: Path) -> SimpleNamespace:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    instruments = ready_instruments(shown, ctx)
    page = opened(shown)
    return SimpleNamespace(
        shown=shown, run=page.run, page=page.screen, instruments=instruments
    )


def confirm(a: SimpleNamespace, channels: dict[str, str]) -> None:
    a.run.editConnections()
    for role, channel in channels.items():
        a.run.setPickChannel(role, 0, channel)
    a.run.confirmConnections()
    assert a.run.confirmed


def long_sweep(a: SimpleNamespace, stop: str = "9") -> None:
    for name, value in {"start": "0.5", "stop": stop, "step": "0.001"}.items():
        a.run.setValue(name, value)
    until(lambda: a.run.canStart, what="Start allowed", timeout=60)


def paused_readings(a: SimpleNamespace) -> tuple[list[str], str]:
    """The lines under the plot and the paused line of the page, once the run holds."""
    until(lambda: a.run.view["points"] > 3, what="points", timeout=60)
    a.run.pause()
    until(lambda: a.run.view["state"] == "paused", what="paused", timeout=60)

    def read() -> bool:  # both channels have told what they read
        found = [str(i.property("text")) for i in a.page.items("liveReading")]
        return (
            len(found) == 2
            and all("–</b> V" not in line for line in found)
            and any("<b>0.100</b> V" in line for line in found)
        )

    until(read, what="the readings", timeout=60)
    a.shown.settle()
    lines = [str(i.property("text")) for i in a.page.items("liveReading")]
    return lines, a.page.visible("header.pausedLine").property("text")


def says_the_swapped_run(a: SimpleNamespace) -> None:
    """The card and the readings name the run's channels: gate on b, the drain's 0.1 V on a."""
    card = a.page.handle("form.connections")
    assert a.page.visible("form.connections.summaryLabel").property("text") == RUN_CARD
    assert card.property("held") == ""  # nothing of it asks for a confirmation
    lines, paused = paused_readings(a)
    by_role = {line.split()[0]: line for line in lines}
    assert "<b>0.100</b> V" in by_role["drain"]
    assert "<b>0.100</b> V" not in by_role["gate"]
    assert "drain at 0.100 V" in paused and "gate at 0.100 V" not in paused


def stop(a: SimpleNamespace) -> None:
    a.run.stop()
    until(lambda: not a.run.view["busy"], what="the end", timeout=120)
    a.shown.settle()


def leave(a: SimpleNamespace) -> None:
    a.shown.bridges.shell.leaveProject()
    until(lambda: not a.instruments.active, what="left")


@pytest.mark.parametrize("copy", ["none", "sheet", "confirmed_over_the_page_copy"])
def test_a_queued_run_on_other_channels_than_the_form_says_its_own(
    start_app,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
    copy: str,
) -> None:
    a = app(start_app, tmp_path)
    queue = a.shown.bridges.queue
    confirm(a, SWAPPED)
    long_sweep(a)
    queue.add()
    until(lambda: queue.waiting == 1 and not queue.busy, what="queued", timeout=60)
    confirm(a, AS_CONFIRMED)
    a.run.setValue("stop", "3")  # the form goes on to the next run
    queue.run()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    a.shown.settle()
    if copy == "sheet":
        a.run.setSheet(True)
        for role, channel in AS_CONFIRMED.items():
            a.run.setPickChannel(role, 0, channel)
    if copy == "confirmed_over_the_page_copy":
        a.run.setNext(True)
        a.run.setSheet(True)
        confirm(a, AS_CONFIRMED)
        a.run.setSheet(False)
    says_the_swapped_run(a)
    setup = a.page.visible("form.setup.summaryLabel").property("text")
    assert "9 V" in setup and "3 V" not in setup
    stop(a)
    assert a.page.visible("form.connections.summaryLabel").property("text") == FORM_CARD
    assert a.page.handle("form.connections").property("ready")
    leave(a)


def test_a_started_run_says_its_own_channels_under_the_sheets_other_picks(
    start_app,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    a = app(start_app, tmp_path)
    confirm(a, SWAPPED)
    long_sweep(a)
    a.run.start()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    sheet = a.page.find("nextRunSheet")
    QMetaObject.invokeMethod(sheet.item(), "open")
    until(lambda: sheet.property("opened"), what="the sheet")
    for role, channel in AS_CONFIRMED.items():
        a.run.setPickChannel(role, 0, channel)
    a.shown.settle()
    says_the_swapped_run(a)
    stop(a)
    leave(a)


def test_a_channel_only_the_run_has_is_read_and_shown_in_the_opened_card(
    start_app,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    a = app(start_app, tmp_path)
    for limit, text in LIMITS.items():
        a.instruments.setChannelLimit("smu1", "c", limit, text)
    confirm(a, {"gate": "smu1:c", "drain": "smu1:b"})
    long_sweep(a)
    queue = a.shown.bridges.queue
    queue.add()
    until(lambda: queue.waiting == 1 and not queue.busy, what="queued", timeout=60)
    confirm(a, AS_CONFIRMED)  # the form lets go of the run's channel
    queue.run()
    until(lambda: a.run.view["busy"], what="going", timeout=60)
    lines, paused = paused_readings(a)
    assert [line.split()[0] for line in lines] == ["gate", "drain"]
    assert "gate at" in paused
    QMetaObject.invokeMethod(
        a.page.visible("form.connections.toggle").item(), "clicked"
    )
    a.shown.settle()
    boxes = [str(i.property("displayText")) for i in a.page.items("pickChannel")]
    assert "smu1 · c" in boxes, boxes
    assert not a.page.present("form.confirmButton")
    stop(a)
    leave(a)
