"""One real queue flow, by keys, on an experiment's page (M6 step 9, part D): a series of three
values from "Add a series…", run one after another from the queue on the simulated source
meter and the core's test plugin `scenarios`, off-screen, a real worker process each. The
project is opened and the instruments made ready through the bridges; the rest is keys. Waits are on
properties, never fixed sleeps."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from tests.harness.page import queue_popup
from tests.harness.screen import Screen

from tests.bridges_support import gone, until, worker_token  # noqa: F401
from tests.bridges.test_bridges_run_real import REF
from tests.screens.test_experiment_page_real import (
    Keys,
    focus_card,
    Start,
    make_context,
    ready_instruments,
)

pytest_plugins = ("tests.bridges_support",)

# Three values of `stop`: two, three and four points at the default step of 0.5 V.
VALUES = "0.5, 1.0, 1.5"
POINTS = (2, 3, 4)


class Page(Screen):
    """The app on an experiment's page."""

    root_name = "experimentPage"

    def says(self, path: str) -> str:
        """What the item at `path` says; it must be shown."""
        return str(self.visible(path).property("text"))


class Experiments(Screen):
    """The app on the Experiments section."""

    root_name = "experimentsScreen"


def page_of(keys: Keys) -> Page:
    return Page(keys.shown)


def tab_to(keys: Keys, path: str) -> None:
    """Tab until the focus is on the item at `path` of the page (or inside it)."""
    page = page_of(keys)
    trail = []
    for _ in range(60):
        if page.has_focus(path):
            return
        keys.key(Qt.Key.Key_Tab)
        trail.append(keys.shown.focus_name())
    raise AssertionError(f"Tab never reached {path}; focus {trail}")


def list_part(keys: Keys, part: str) -> Any:
    """A part of the runs queue's card in the drop-down list."""
    return queue_popup(Page(keys.shown)).part(f"card.{part}")


def open_list(keys: Keys) -> None:
    """Shift+Tab back to the title line's chip, Enter: the list opens on its first run."""
    trail = []
    for _ in range(60):
        if keys.shown.focus_name() == "queueChip":
            break
        keys.key(Qt.Key.Key_Backtab)
        trail.append(keys.shown.focus_name())
    else:
        raise AssertionError(f"Shift+Tab never reached the chip; focus {trail}")
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: bool(queue_popup(Page(keys.shown)).property("opened")),
        "the list opened",
    )
    # opened is not yet focused: Tab before the list has the focus runs round the page behind it
    keys.wait(
        lambda: page_of(keys).has_focus(queue_popup(page_of(keys)).part("card")),
        "the focus in the list",
    )


def hold_points(keys: Keys) -> int:
    """The hold points the list shows."""
    view = list_part(keys, "rows")
    return sum(
        1
        for i in range(view.count())
        if view.at(i).property("hold") and view.at(i).part("row").shown()
    )


def tab_in_list(keys: Keys, part: str) -> None:
    """Tab until the focus is on `part` of the queue's card (the list keeps it inside)."""
    trail = []
    for _ in range(60):
        if page_of(keys).has_focus(list_part(keys, part)):
            return
        keys.key(Qt.Key.Key_Tab)
        trail.append(keys.shown.focus_name())
    raise AssertionError(f"Tab never reached {part}; focus {trail}")


def open_page(keys: Keys) -> None:
    """The Experiments section, the experiment's card, Enter: its page."""
    run = keys.run
    keys.key(Qt.Key.Key_2)
    keys.wait(
        lambda: keys.shown.bridges.shell.section == "experiments",
        "the Experiments section",
    )
    keys.wait(
        lambda: Experiments(keys.shown).has_focus("grid"), "the focus on the list"
    )
    focus_card(keys, "Tagged")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: bool(page_of(keys).handle("").property("visible")), "the page")
    keys.wait(lambda: run.canStart, "the form checked")


def dialog_prop(keys: Keys, name: str, prop: str) -> Any:
    """A property of an object in the dialog's popup layer (not under the window's content)."""
    return page_of(keys).handle(name).property(prop)


def add_the_series(keys: Keys, values: str = VALUES, wait: bool = False) -> None:
    """Add a series…, the parameter `stop`, the values, "Wait for me between runs" if `wait`, Add."""
    keys.confirm_connections()  # a series waits for it, as Add to runs queue does
    tab_to(keys, "form.addSeriesButton")
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: bool(dialog_prop(keys, "dialogs.seriesDialog", "opened")),
        "the series dialog",
    )
    keys.wait(
        lambda: page_of(keys).has_focus("dialogs.seriesDialog.valuesField.field"),
        "the focus in the values",
    )
    keys.shown.settle()  # the dialog's own focus is given when it is open
    # the parameter: back to the box, Enter opens its list, Down, Enter picks
    keys.key(Qt.Key.Key_Backtab)
    keys.wait(
        lambda: page_of(keys).has_focus("dialogs.seriesDialog.parameterBox.field"),
        "the focus on the parameter",
    )
    keys.key(Qt.Key.Key_Return)
    keys.key(Qt.Key.Key_Down)
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: (
            dialog_prop(keys, "dialogs.seriesDialog.parameterBox", "currentValue")
            == "stop"
        ),
        "stop chosen",
    )
    keys.key(Qt.Key.Key_Tab)
    keys.wait(
        lambda: page_of(keys).has_focus("dialogs.seriesDialog.valuesField.field"),
        "the focus back in the values",
    )
    keys.type_over(values)
    keys.wait(
        lambda: str(
            dialog_prop(keys, "dialogs.seriesDialog.previewLine", "text")
        ).startswith(f"That makes {len(values.split(','))} runs"),
        "the preview",
    )
    assert dialog_prop(keys, "dialogs.seriesDialog.submitButton", "enabled")
    if wait:  # Tab to the switch, Space, and back to the values for Enter
        keys.key(Qt.Key.Key_Tab)
        keys.wait(
            lambda: page_of(keys).has_focus("dialogs.seriesDialog.waitSwitch"),
            "the focus on the switch",
        )
        keys.key(Qt.Key.Key_Space)
        keys.wait(
            lambda: (
                dialog_prop(keys, "dialogs.seriesDialog.waitSwitch", "checked") is True
            ),
            "waiting on",
        )
        keys.key(Qt.Key.Key_Backtab)
        keys.wait(
            lambda: page_of(keys).has_focus("dialogs.seriesDialog.valuesField.field"),
            "the focus back in values",
        )
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        # gone, not only closing: its focus comes back to the page when the fade ends
        lambda: not dialog_prop(keys, "dialogs.seriesDialog", "visible"),
        "the dialog closed",
    )


def test_a_series_that_waits_for_me_holds_between_its_runs_and_goes_on_by_keys(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    keys = Keys(shown)
    instruments = ready_instruments(shown, ctx)
    pids = set(instruments._life.live.pids())
    try:
        run = keys.run
        queue = shown.bridges.queue
        open_page(keys)
        add_the_series(keys, "0.5, 1.0", wait=True)
        # run, hold, run: two runs wait, one hold sits between them
        keys.wait(lambda: queue.waiting == 2, "two runs in the queue")
        assert [e["kind"] for e in queue.entries] == ["run", "hold", "run"]
        open_list(keys)
        keys.wait(lambda: hold_points(keys) == 1, "a hold in the list")
        tab_in_list(keys, "runQueueButton")
        keys.key(Qt.Key.Key_Return)
        # run 1 goes, then the queue holds at the point
        keys.wait(lambda: queue.held.get("code") == "held-point", "the queue holds")
        keys.wait(lambda: not run.view["busy"], "run 1 over")
        assert run.view["state"] == "done" and run.view["points"] == POINTS[0]
        assert str(list_part(keys, "heldText").property("text")) == (
            "Held here, as you asked"
        )
        assert queue.waiting == 1
        # Continue by key starts run 2, which is the last
        tab_in_list(keys, "continueButton")
        keys.key(Qt.Key.Key_Return)
        # (run 2 lasts about a second: a slow machine may look only when it is over,
        # so its being taken from the queue is what is waited for, not its running)
        keys.wait(lambda: not queue.held and queue.waiting == 0, "run 2 goes")
        keys.wait(lambda: not queue.on and not run.view["busy"], "the queue ends")
        assert run.view["state"] == "done" and run.view["points"] == POINTS[1]
        assert queue.waiting == 0 and not queue.held
        assert queue.entries == []
    finally:
        pids |= set(instruments._life.live.pids())
        # runs still waiting (a failure above) would make leaving ask, and nothing answers
        shown.bridges.queue.clear()
        shown.bridges.shell.leaveProject()
        until(lambda: not instruments.active, what="left")
        assert gone(sorted(pids)), f"workers left: {sorted(pids)}"
    assert shown.warnings == []
