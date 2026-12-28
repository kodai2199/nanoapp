"""The Run bridge's layout slots (M9.1, J3): `formLayout` and `picksLayout` give the cards the plan
of bridges/run/layout.py for the open experiment, its hidden fields and its drawn headings. Fake control."""

from __future__ import annotations

from typing import Any

from tests.bridges_support import until
from tests.run_support import RunSet, open_lockin

pytest_plugins = ("tests.bridges_support", "tests.run_support")

WIDTH = 700  # four cells, and two across a half heading


def names(found: dict[str, Any]) -> list[list[str]]:
    return [[h["name"] for h in row] for row in found["rows"]]


def items(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        i["name"]: i
        for row in found["rows"]
        for h in row
        for line in h["lines"]
        for i in line["items"]
    }


def test_form_layout_follows_hidden(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    assert run.formLayout(WIDTH)["cells"] == 4
    assert "amplitude" in items(run.formLayout(WIDTH))
    assert "trigger" not in items(run.formLayout(WIDTH))
    run.setValue("reference", "external")
    until(lambda: "amplitude" in run.hidden, what="the new hidden")
    found = items(run.formLayout(WIDTH))
    assert "trigger" in found and "amplitude" not in found
    run._set(hidden=["frequency", "harmonic", "reference", "amplitude", "trigger"])
    assert "Reference" not in sum(names(run.formLayout(WIDTH)), [])


def test_form_layout_marks_drawn_headings(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    heading = {h["name"]: h for r in run.formLayout(WIDTH)["rows"] for h in r}
    assert heading["Timing"]["drawing"] is None
    run._set(drawings={"Timing": [{"levels": [0.0, 1.0], "dashed": False}]})
    until(lambda: run.drawings, what="the drawings")
    heading = {h["name"]: h for r in run.formLayout(WIDTH)["rows"] for h in r}
    assert heading["Timing"]["drawing"] is not None
    assert heading["Reference"]["drawing"] is None


def test_form_layout_without_an_experiment_is_empty(run_set: RunSet) -> None:
    assert run_set.run.formLayout(WIDTH)["rows"] == []


def test_picks_of_a_list_role_pair(run_set: RunSet) -> None:
    open_lockin(run_set)
    found = run_set.run.picksLayout(
        WIDTH, run_set.run.picks, run_set.run.hidden, run_set.run.experiment["roles"]
    )
    assert names(found) == [["sources[0]", "sources[1]"]]
    assert all(h["half"] for h in found["rows"][0])
    assert "use" in items({"rows": [found["rows"][0][1:]]})


def test_pick_choice_moves_nothing_beside_it(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run

    def places() -> dict[tuple[str, str], tuple[int, int]]:
        return {
            (h["name"], i["name"]): (i["cell"], i["span"])
            for row in run.picksLayout(
                WIDTH, run.picks, run.hidden, run.experiment["roles"]
            )["rows"]
            for h in row
            for line in h["lines"]
            for i in line["items"]
        }

    before = places()
    run.setPickSetting("sources", 0, "use", "inner")
    until(lambda: "sources[0].value" in run.hidden, what="the new hidden")
    after = places()
    assert after[("sources[0]", "use")] == before[("sources[0]", "use")]
    assert {k: v for k, v in after.items() if k[0] == "sources[1]"} == {
        k: v for k, v in before.items() if k[0] == "sources[1]"
    }
