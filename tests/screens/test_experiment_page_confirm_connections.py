"""The experiment page's two cards (M8.2 D2, C5 to C7): Connections ends in Confirm connections and
folds to one row with an Edit button; a change of channel un-confirms it; Start and Add to queue
stay off, with the reason, until it is confirmed; no grey summary while the form is being filled in;
the page opens at its top; during a run the folded rows stay in sight and "Queue another run" sits on
the Set up row; each role line ends with its channel's limits."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from nanoapp_core import wiring
from PySide6.QtCore import QMetaObject, QRectF, Qt

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import FORM, PageScreen, open_page, open_run
from tests.screens.test_experiment_page import LISTED, OTHER
from tests.screens.test_experiment_page_next import open_copy

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

CTRL_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier


def fresh(make: Make) -> PageScreen:
    """The page as it opens: the connections not confirmed yet."""
    return open_page(make(LISTED, real_open=True), FORM.ref, confirm=False)


def enabled(page: PageScreen, path: str) -> bool:
    return bool(page.visible(path).property("enabled"))


def summary(page: PageScreen, section: str) -> str | None:
    line = page.handle(f"form.{section}.summaryLabel")
    return str(line.property("text")) if line.shown() else None


def confirm(page: PageScreen) -> None:
    page.screen.click(page.visible("form.confirmButton"))
    page.screen.settle()


def test_start_and_add_stay_off_until_the_connections_are_confirmed_and_say_why(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    assert not enabled(page, "form.startButton")
    assert not enabled(page, "form.addToQueueButton")
    assert not enabled(page, "form.addSeriesButton")  # it adds to the queue too
    assert page.says("form.confirmReasonLine") == "Confirm the connections first"
    queue = page.screen.seams.queues[-1]
    added = lambda: [c for c in queue.calls if c[0] == "add"]  # noqa: E731
    page.screen.key(Qt.Key.Key_Return, CTRL_SHIFT)  # the key is off like the button
    confirm(page)
    assert page.present("form.confirmReasonLine") == []
    assert enabled(page, "form.startButton")
    assert enabled(page, "form.addToQueueButton")
    assert enabled(page, "form.addSeriesButton")
    page.screen.key(Qt.Key.Key_Return, CTRL_SHIFT)
    until(lambda: added() and not page.screen.shown.bridges.queue.busy, what="the add")
    assert len(added()) == 1


def test_confirm_folds_connections_to_one_row_with_its_summary_and_edit(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    assert page.present("form.confirmButton")
    assert page.present("form.connections.editButton") == []
    confirm(page)
    assert page.present("form.confirmButton") == []
    assert page.says("form.connections.editButton") == "Edit"
    assert page.says("form.connections.summaryLabel") == (
        "gate → smu1 a · drain → smu1 b"
    )


def test_edit_and_a_change_of_channel_un_confirm(experiments_screen: Make) -> None:
    page = fresh(experiments_screen)
    confirm(page)
    page.screen.click(page.visible("form.connections.editButton"))
    page.screen.settle()
    assert page.present("form.confirmButton")
    assert not enabled(page, "form.startButton")
    confirm(page)
    assert enabled(page, "form.startButton")


def test_a_role_that_appears_after_confirming_is_not_confirmed(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The plugin was replaced, with one role more: its channel is only a suggestion."""
    page = fresh(experiments_screen)
    confirm(page)
    assert enabled(page, "form.startButton")
    experiment = page.run.experiment
    more = {**experiment["roles"][0], "name": "probe", "label": "Probe"}
    suggested = {**page.run.picks["gate"][0], "channel": "smu9:a"}
    picks = page.run._edit.picks
    decls = picks.specs()
    monkeypatch.setattr(
        picks, "specs", lambda: (*decls, replace(decls[0], name="probe"))
    )
    page.run._form.picks["probe"] = [
        replace(page.run._form.picks["gate"][0], channel="smu9:a")
    ]
    page.run._set(
        experiment={**experiment, "roles": [*experiment["roles"], more]},
        picks={**page.run.picks, "probe": [suggested]},
    )
    page.screen.settle()
    assert not enabled(page, "form.startButton")
    assert page.present("form.confirmButton")


def take_back(page: PageScreen, **roles: str) -> None:
    """A queued run is taken back into the form: each role in `roles` with the pick the named role
    had (`None`: none)."""
    request = page.run.present_request()
    moved = {name: had and request.roles[had] for name, had in roles.items()}
    asked = replace(request, roles={**request.roles, **moved})
    assert page.run.fill_form(asked) is None
    page.screen.settle()


def test_a_run_taken_back_with_other_channels_asks_again(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    confirm(page)
    take_back(page, gate="drain", drain="gate")
    assert not enabled(page, "form.startButton")
    assert page.present("form.confirmButton")
    confirm(page)
    assert enabled(page, "form.startButton")


def test_a_run_taken_back_without_a_saved_optional_channel_asks_again(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="lockin-form", real_open=True, saved_lists=True)
    page = open_page(screen, screen.seams.scene.opened)
    assert page.run.picks["meter"] and enabled(page, "form.startButton")
    take_back(page, meter=None)
    assert not page.run.picks["meter"]
    assert page.present("form.confirmButton")


def test_the_copy_for_the_next_run_waits_for_the_connections(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    open_copy(page)
    assert enabled(page, "form.nextRun.addButton")
    page.run.editConnections()
    page.screen.settle()
    assert not enabled(page, "form.nextRun.addButton")
    assert page.says("form.nextRun.heldLine") == "Confirm the connections first"


def test_a_refused_save_is_said_stays_unconfirmed_and_can_be_tried_again(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = fresh(experiments_screen)
    real = wiring.choose

    def read_only(path: Path, experiment: str, role: str, channel: str) -> None:
        if role == "drain":  # the first role saves, the second is refused
            raise PermissionError(13, "Permission denied", str(path))
        real(path, experiment, role, channel)

    monkeypatch.setattr(wiring, "choose", read_only)
    confirm(page)
    assert "Permission denied" in page.screen.shown.window.property("message")
    # the instruments are read again: what was not saved does not read as saved
    page.screen.shown.bridges.instruments.instrumentsChanged.emit()
    page.screen.settle()
    assert page.present("form.confirmButton")
    assert not enabled(page, "form.startButton")
    monkeypatch.setattr(wiring, "choose", real)
    confirm(page)
    assert enabled(page, "form.startButton")


def test_edit_on_another_experiment_does_not_end_an_edit_left_open(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    for offer in (FORM, OTHER):
        page = open_page(screen, offer.ref)
        screen.shown.click(page.visible("form.connections.editButton"))
        screen.shown.settle()
    page = open_page(screen, FORM.ref, confirm=False)
    assert page.present("form.confirmButton")
    assert not enabled(page, "form.startButton")


def test_a_change_of_channel_un_confirms(experiments_screen: Make) -> None:
    """Every channel edit of the Connections card (choose, add, remove, move) calls `unconfirm()`
    first; the card is folded while confirmed, so the call is made here directly."""
    page = fresh(experiments_screen)
    confirm(page)
    assert enabled(page, "form.startButton")
    QMetaObject.invokeMethod(page.handle("form").item(), "unconfirm")
    page.screen.settle()
    assert page.present("form.confirmButton")
    assert not enabled(page, "form.startButton")
    assert page.says("form.confirmReasonLine") == "Confirm the connections first"


def test_no_summary_on_either_card_while_the_form_is_being_filled_in(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    assert summary(page, "connections") is None
    assert summary(page, "setup") is None
    confirm(page)
    assert summary(page, "connections") is not None  # folded: its row says it
    assert summary(page, "setup") is None  # still being filled in


def test_the_page_opens_at_its_top(experiments_screen: Make) -> None:
    page = fresh(experiments_screen)
    page.screen.settle()
    assert page.handle("body").property("contentY") == 0
    confirm(page)
    assert page.handle("body").property("contentY") == 0


def test_each_role_line_ends_with_its_channels_limits(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    lines = [
        str(row.part("limitsLine").property("text"))
        for block in page.handle("wiresCard.blocks").all()
        for row in block.part("pickRows").all()
        if row.part("limitsLine").shown()
    ]
    assert lines == [
        "25 V · 1 µA · steps of 1 V every 0.3 s",
        "1 V · 100 µA · steps of 0.1 V every 0.3 s",
    ]


def scene_box(page: PageScreen, path: str) -> QRectF:
    item = page.visible(path).item()
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))


def test_during_a_run_both_rows_stay_folded_and_queue_another_sits_on_set_up(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    page.screen.settle()
    assert summary(page, "connections") and summary(page, "setup")
    head = scene_box(page, "form.setup.head")
    button = scene_box(page, "form.queueAnotherButton")
    assert head.top() <= button.top() and button.bottom() <= head.bottom()
    assert page.says("form.queueAnotherButton").endswith("Queue another run")


def test_the_tags_are_yellow_until_the_connections_are_confirmed_then_green(
    experiments_screen: Make,
) -> None:
    page = fresh(experiments_screen)
    connections, setup = (
        page.visible("form.connections.readyTag"),
        page.visible("form.setup.readyTag"),
    )
    assert connections.property("text") == "Not confirmed"
    assert connections.property("tone") == "warning"
    assert setup.property("text") == "Confirm the connections first"
    assert setup.property("tone") == "warning"
    confirm(page)
    setup = page.visible("form.setup.readyTag")
    assert setup.property("text") == "✓ Ready"
    assert setup.property("tone") == "success"
    assert page.handle("form.connections").property("ready") is True
    assert not page.handle(
        "form.connections.readyTag"
    ).shown()  # folded: its row has no tag


@pytest.mark.parametrize(
    ("asked", "sentence"),
    [
        ("Ctrl+Return", "Could not start: Confirm the connections first"),
        (
            "Ctrl+Shift+Return",
            "Could not add to the queue: Confirm the connections first",
        ),
        ("series", "Could not add to the queue: Confirm the connections first"),
    ],
)
def test_a_way_past_the_greyed_button_says_why_it_did_nothing(
    experiments_screen: Make, asked: str, sentence: str
) -> None:
    page = fresh(experiments_screen)
    if asked == "series":
        page.screen.shown.bridges.queue.addSeries("points", "1, 2", False, None)
    else:
        page.screen.key(
            Qt.Key.Key_Return,
            CTRL_SHIFT if "Shift" in asked else Qt.KeyboardModifier.ControlModifier,
        )
    page.screen.settle()
    assert str(page.handle("messageLine").property("text")) == sentence
    control = page.screen.seams.controls[-1]
    assert control.called("start") == []
