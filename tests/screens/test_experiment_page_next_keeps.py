"""Closing the copy for the next run gives the run's form back whole, never values by name."""

from dataclasses import replace
from pathlib import Path

from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import open_run
from tests.screens.test_experiment_page_next import click, open_copy
from tests.screens.test_next_run_sheet import is_open, open_sheet, sheet

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def test_closing_the_next_run_copy_after_a_unit_change(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue")
    screen = page.screen
    run = screen.shown.bridges.run
    ref = run.experiment["ref"]
    offers = screen.seams.scene.offers
    offer = next(o for o in offers if o.ref == ref)
    spec = next(s for s in offer.parameters if s.unit == "V" and s.type == "float")
    name = spec.name
    before = run.values[name]
    open_copy(page)

    # the author saves: the same field, now in mV, with another default
    changed = replace(
        offer,
        parameters=tuple(
            replace(
                s, unit="mV", default=2.0, min=None, max=None, step=None, slider=None
            )
            if s.name == name
            else s
            for s in offer.parameters
        ),
    )
    screen.offer_now(tuple(changed if o.ref == ref else o for o in offers))
    screen.shown.bridges.experiments.reload()
    until(lambda: run.values[name] == "2", what="the new default")
    screen.shown.settle()

    click(page, "form.nextRun.nextCancelButton")
    until(lambda: not run.nextOpen, what="the copy closed")
    screen.shown.settle()
    assert run.values[name] == "2", (
        f"{name}: typed or run as {before} V, the form now holds {run.values[name]} mV"
    )


def test_sheet_closed_after_choosing_another_experiment(
    experiments_screen: Make,
) -> None:
    """While a run goes: open the sheet, choose another experiment in it, close it."""
    page = open_run(experiments_screen, "queue")
    screen = page.screen
    run = screen.shown.bridges.run
    experiments = screen.shown.bridges.experiments
    first = run.experiment["ref"]
    offers = screen.seams.scene.offers
    offer = next(o for o in offers if o.ref == first)
    spec = next(s for s in offer.parameters if s.unit == "V" and s.type == "float")
    name = spec.name
    # a second experiment with a field of the same name, in another unit
    other = replace(
        offer,
        ref="other:other:other",
        name="Other",
        plugin="other",
        parameters=(
            replace(
                spec, unit="mV", default=2.0, min=None, max=None, step=None, slider=None
            ),
        ),
    )
    screen.offer_now((*offers, other))
    experiments.reload()
    until(lambda: experiments.offer(other.ref) is not None, what="the second offer")
    before = run.values[name]
    open_sheet(page)
    until(lambda: run.nextOpen, what="the running form open")
    sheet(page).part("experimentBox").item().activated.emit(other.ref)
    until(lambda: run.experiment["ref"] == other.ref, what="the other experiment")
    screen.shown.settle()
    assert run.values[name] == "2"
    screen.shown.key(Qt.Key.Key_Escape)
    until(lambda: not is_open(page), what="the sheet closed")
    screen.shown.settle()
    assert run.values[name] == "2", (
        f"{first}'s {name} = {before} V was written into {other.ref}'s {name} (mV): {run.values[name]}"
    )


def test_a_form_on_a_copy_with_a_broken_newer_save_is_drawn(
    experiments_screen: Make,
) -> None:
    """The fakes' other offers are plain plugins: this one has a copy, read for its roles."""
    page = open_run(experiments_screen, "form")
    screen = page.screen
    run = screen.shown.bridges.run
    ref = run.experiment["ref"]
    copy = Path(__file__).parents[2] / "plugins" / "fet-sweeps"
    newer = Problem("plugin-mistake", {"detail": "a line"})
    screen.offer_now(
        tuple(
            replace(o, copy=copy, newer=newer) if o.ref == ref else o
            for o in screen.seams.scene.offers
        )
    )
    screen.shown.bridges.experiments.reload()
    until(lambda: run.ownBlocker.get("code") == "plugin-mistake", what="the reason")
    screen.shown.settle()
    assert [r["name"] for r in run.experiment["roles"]] == ["gate", "drain"]
    assert run.present_request().copy == copy and not run.canStart
