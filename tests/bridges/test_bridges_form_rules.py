"""The guards of the form's rule that a fake control can reach: an experiment in no list, a
file read or a next-run copy under an older description, a project change."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from nanoapp_sdk.problem import Problem
from tools.fakes.run import FORM_PARAMETERS, make_offer

from tests.bridges.test_bridges_run_file import TABLE, opened, write
from tests.bridges.test_bridges_run_form_files import landed, slow_reads
from tests.bridges_support import until
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")

BROKEN = Problem("plugin-damaged", {"detail": "x"})
REF = make_offer().ref


def listed(rs: RunSet, control: Any, *offers: Any) -> None:
    """The control offers `offers` from now on, and the bridge has read them."""
    control.offer_list = list(offers)
    rs.experiments.reload()
    until(
        lambda: (
            rs.experiments.offer(REF) == next((o for o in offers if o.ref == REF), None)
        ),
        what="the list read",
    )


def with_n(unit: str) -> Any:
    """The form's offer with its field `n` in `unit`."""
    offer = make_offer()
    return replace(
        offer,
        parameters=tuple(
            replace(s, unit=unit) if s.name == "n" else s for s in offer.parameters
        ),
    )


def test_an_experiment_no_list_confirms_cannot_start(run_set: RunSet) -> None:
    control = opened(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    run_set.controls.setup = lambda new: new.refuse.update(offers=OSError("no"))
    run_set.base.instruments.reload()
    until(lambda: run_set.controls.control is not control, what="a new control")
    until(lambda: run_set.control_calls("offers"), what="the failed read")
    until(lambda: not run_set.experiments.loading, what="the read over")
    until(lambda: not run_set.run.owed() and not run_set.run.launching(), what="quiet")
    assert run_set.run.experiment["ref"] == REF and not run_set.run.canStart


def test_a_plugin_that_cannot_be_read_keeps_the_form(run_set: RunSet) -> None:
    control = opened(run_set)
    run_set.run.setValue("n", "7")
    damaged = replace(make_offer(problem=BROKEN), ref="plug")
    listed(run_set, control, damaged)
    assert run_set.run.values["n"] == "7" and not run_set.run.canStart


@pytest.mark.parametrize("next_run", [False, True])
def test_a_file_read_for_a_field_that_went_is_not_taken_in(
    run_set: RunSet, tmp_path: Path, monkeypatch: Any, next_run: bool
) -> None:
    """A save drops the field, or the next run's copy it was picked in is cancelled."""
    control = opened(run_set)
    gate = slow_reads(monkeypatch)
    if next_run:
        run_set.run.setNext(True)
    run_set.run.chooseFile("table", str(write(tmp_path / "rows.csv", "1\n")))
    if next_run:
        run_set.run.setNext(False)
    else:
        listed(run_set, control, make_offer())
    landed(run_set, gate)
    assert not run_set.run.files and not run_set.run.values.get("table")


def test_the_hint_of_the_going_run_loses_a_value_whose_unit_moved(
    run_set: RunSet,
) -> None:
    control = opened(run_set)
    run_set.run.setNext(True)
    assert "n" in run_set.run.nextWas
    listed(run_set, control, with_n("mA"))
    assert "n" not in run_set.run.nextWas


def test_a_next_run_copy_does_not_outlive_its_project(run_set: RunSet) -> None:
    opened(run_set)
    default = run_set.run.values["n"]
    run_set.run.setValue("n", "7")
    run_set.run.setNext(True)
    run_set.base.shell.leaveProject()
    until(lambda: run_set.base.shell.project == "", what="the project left")
    open_project(run_set)
    run_set.experiments.open(REF)
    run_set.run.setNext(False)
    assert run_set.run.values["n"] == default


def test_a_broken_save_is_named_before_an_invalid_field(run_set: RunSet) -> None:
    newer = Problem("plugin-mistake", {"detail": "x"})
    control = opened(run_set)
    control.problems = {"n": Problem("above-max", {"max": 1, "unit": ""})}
    listed(
        run_set,
        control,
        replace(make_offer(parameters=(*FORM_PARAMETERS, TABLE)), newer=newer),
    )
    until(lambda: "n" in run_set.run.problems, what="the check")
    assert run_set.run.ownBlocker["code"] == "plugin-mistake"


def test_a_form_in_no_list_takes_nothing_into_the_queue(run_set: RunSet) -> None:
    control = opened(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    run_set.run.setNext(True)
    listed(run_set, control, replace(make_offer(problem=BROKEN), ref="plug"))
    run_set.run.setNext(False)
    assert run_set.run.newer is not None and not run_set.run.canStart
