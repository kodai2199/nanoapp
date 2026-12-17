"""The parameters card draws the form plan (M9.1 J4, spec form_layout.html): no field moves when a
choice changes, a switch and the field it shows share a line, headings pair by the card's width,
lines gap by kinship. And what the new inputs (B1, B2) keep: a choice's buttons stay on one line,
a switch has no empty line above it."""

from __future__ import annotations

from typing import Any

import pytest

from tests.harness.experiments import Make
from tests.harness.items import walk
from tests.screens.test_experiment_page_layout import draw, scene_rect
from tests.screens.test_experiment_page_polish import opened, rect
from tests.screens.test_form_inputs import PARAMS

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZES = [(1920, 1080), (1280, 800), (800, 700)]
SPACE3 = 12  # Theme.space3
CELL = 136  # Theme.cellWidth
SLIDERS = (
    {"name": "a", "label": "Gate from", "type": "float", "unit": "V", "default": 0.0, "min": -10.0, "max": 10.0, "slider": "linear", "heading": "Gate"},
    {"name": "b", "label": "Gate to", "type": "float", "unit": "V", "default": 1.0, "min": -10.0, "max": 10.0, "slider": "linear", "heading": "Gate"},
    {"name": "c", "label": "Gate step", "type": "float", "unit": "V", "default": 0.1, "min": 0.0, "max": 1.0, "slider": "linear", "heading": "Gate"},
    {"name": "order", "label": "Lines", "type": "str", "choices": ["raster", "serpentine"], "default": "raster", "heading": "Gate"},
)  # fmt: skip
ALONE = (
    {"name": "wait", "label": "Wait", "type": "float", "unit": "s", "default": 0.1, "heading": "Timing"},
    {"name": "fast", "label": "Autorange", "type": "bool", "default": True, "heading": "Range"},
    {"name": "again", "label": "Repeat", "type": "bool", "default": False, "heading": "Range"},
)  # fmt: skip


def buttons_on_one_line(choice: Any) -> bool:
    texts = [
        i
        for i in walk(choice.item())
        if i.property("text") in ("a", "b", "raster", "serpentine")
    ]
    return len(texts) == 2 and all(
        t.property("lineCount") == 1 and not t.property("truncated") for t in texts
    )


@pytest.mark.parametrize("size", SIZES)
def test_a_choice_among_the_fields_takes_two_cells_and_never_wraps_its_buttons(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = opened(experiments_screen, PARAMS, size=size)
    mode = next(f for f in page.fields() if f.property("param")["name"] == "mode")
    choice = scene_rect(mode.part("input").item())
    assert choice.width() == pytest.approx(2 * CELL + SPACE3, abs=1)
    card = rect(page, "form.paramsCard")
    assert choice.right() <= card.right()
    # on a cell boundary
    assert (choice.left() - card.left()) % (CELL + SPACE3) == pytest.approx(0, abs=1)
    assert buttons_on_one_line(mode.part("input"))


@pytest.mark.parametrize("size", SIZES)
def test_a_choice_beside_sliders_keeps_the_rule(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    """Sliders take two cells each; the choice still takes two, on its own line of the heading."""
    page = opened(experiments_screen, SLIDERS, size=size)
    lines = next(f for f in page.fields() if f.property("param")["name"] == "order")
    choice = scene_rect(lines.part("input").item())
    assert choice.width() == pytest.approx(2 * CELL + SPACE3, abs=1)
    assert buttons_on_one_line(lines.part("input"))


@pytest.mark.parametrize("size", SIZES)
def test_a_switch_has_no_empty_line_above_it(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = opened(experiments_screen, ALONE, size=size)
    heading = {
        h.property("modelData")["heading"]["name"]: h
        for h in page.handle("form.paramsCard").part("headingViews").all()
    }["Range"]
    switch = page.fields()[1]
    top = scene_rect(heading.part("headingRow").item()).bottom()
    # as close under its heading as a number is under its own (the grid's spacing)
    assert scene_rect(switch.part("input").item()).top() - top <= SPACE3 + 1
    # the second switch of the heading sits one grid spacing under the first, no more
    first, second = (scene_rect(f.part("input").item()) for f in page.fields()[1:3])
    assert second.top() - first.bottom() <= SPACE3 + 1 or second.left() > first.right()


def test_a_switch_beside_number_fields_is_level_with_their_inputs(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen, PARAMS)
    by = {f.property("param")["name"]: f for f in page.fields()}
    number, switch = (scene_rect(by[n].part("input").item()) for n in ("plain", "fast"))
    assert number.top() == pytest.approx(
        scene_rect(by["wait"].part("input").item()).top(), abs=1
    )
    # same row, centred on the number inputs' middle (a switch is a little lower than an input)
    assert switch.center().y() == pytest.approx(number.center().y(), abs=4)


def when(name: str, *values: Any) -> dict[str, Any]:
    return {"name": name, "values": list(values)}


REFERENCE = (
    {"name": "wait", "label": "Wait before readings", "type": "float", "unit": "s", "default": 1.0, "heading": "Sequence"},
    {"name": "tau", "label": "Time constant", "type": "float", "unit": "s", "default": 0.1, "heading": "Detection"},
    {"name": "use", "label": "Frequency", "type": "str", "choices": ["fixed", "inner", "outer"], "default": "fixed", "heading": "Reference"},
    {"name": "value", "label": "Value", "type": "float", "unit": "Hz", "default": 137.0, "heading": "Reference", "when": when("use", "fixed")},
    {"name": "start", "label": "Start", "type": "float", "unit": "Hz", "default": 10.0, "heading": "Reference", "when": when("use", "inner", "outer")},
    {"name": "stop", "label": "Stop", "type": "float", "unit": "Hz", "default": 1000.0, "heading": "Reference", "when": when("use", "inner", "outer")},
    {"name": "points", "label": "Points", "type": "int", "default": 21, "heading": "Reference", "when": when("use", "inner", "outer")},
    {"name": "harmonic", "label": "Harmonic", "type": "int", "default": 1, "heading": "Reference"},
)  # fmt: skip
TRANSFER = (
    {"name": "vds", "label": "Drain voltage Vds", "type": "float", "unit": "V", "default": 0.1, "heading": "Drain"},
    {"name": "settle", "label": "Settling time", "type": "float", "unit": "s", "default": 0.02, "heading": "Timing"},
    {"name": "sweep_back", "label": "Sweep back", "type": "bool", "default": False, "heading": "Direction"},
    {"name": "cycles", "label": "Cycles", "type": "int", "default": 1, "min": 1, "heading": "Direction", "when": when("sweep_back", True)},
    {"name": "vg_start", "label": "Gate from", "type": "float", "unit": "V", "default": -20.0, "heading": "Gate sweep", "line": 1},
    {"name": "vg_stop", "label": "Gate to", "type": "float", "unit": "V", "default": 20.0, "heading": "Gate sweep", "line": 1},
    {"name": "step", "label": "Gate step", "type": "float", "unit": "V", "default": 0.5, "heading": "Gate sweep", "line": 1},
)  # fmt: skip


def inputs_by_name(page: Any) -> dict[str, Any]:
    """The scene rectangle of every shown field's card, by parameter name."""
    return {
        f.property("param")["name"]: scene_rect(f.item())
        for f in page.fields()
        if f.shown()
    }


def heading_tops(page: Any) -> dict[str, tuple[float, float]]:
    """The (left, top) of every shown heading's title, by heading name."""
    found = {}
    for h in page.handle("form.paramsCard").part("headingViews").all():
        if h.shown():
            box = scene_rect(h.part("headingRow").item())
            found[h.property("modelData")["heading"]["name"]] = (box.left(), box.top())
    return found


def card_width(page: Any) -> int:
    return int(page.handle("form.paramsCard").property("width"))


def test_no_field_moves_when_a_choice_changes(experiments_screen: Make) -> None:
    page = opened(experiments_screen, REFERENCE)
    before = inputs_by_name(page)
    assert "value" in before and "start" not in before
    page.run.setValue("use", "inner")
    page.screen.wait(lambda: "start" not in page.run.hidden, "the new hidden")
    draw(page)
    after = inputs_by_name(page)
    assert "start" in after and "value" not in after
    for name in ("wait", "tau", "use"):
        assert after[name] == before[name], name
    # the block grows downwards only: Harmonic stays under it, in its own column
    assert after["harmonic"].left() == before["harmonic"].left()
    assert before["harmonic"].top() >= before["use"].bottom()
    assert after["harmonic"].top() >= after["points"].bottom()


def test_switch_and_its_name_share_a_line(experiments_screen: Make) -> None:
    page = opened(experiments_screen, TRANSFER, size=(1920, 1080))
    off = inputs_by_name(page)
    assert "cycles" not in off  # off: its cell stays empty
    cell = next(
        i
        for r in page.run.formLayout(card_width(page))["rows"]
        for h in r
        for line in h["lines"]
        for i in line["items"]
        if i["name"] == "cycles"
    )
    assert cell["hidden"] and cell["cell"] == 1
    page.run.setValue("sweep_back", True)
    page.screen.wait(lambda: "cycles" not in page.run.hidden, "Cycles shown")
    draw(page)
    on = inputs_by_name(page)
    assert on["sweep_back"] == off["sweep_back"]  # nothing shifts
    assert on["cycles"].bottom() == pytest.approx(on["sweep_back"].bottom(), abs=1)
    assert on["cycles"].left() == pytest.approx(
        on["sweep_back"].left() + 136 + SPACE3, abs=1
    )


def test_halves_pair_at_650(experiments_screen: Make) -> None:
    page = opened(experiments_screen, TRANSFER, size=(766, 800))
    assert card_width(page) == pytest.approx(650, abs=8)
    tops = heading_tops(page)
    assert tops["Drain"][1] == tops["Timing"][1]
    assert tops["Drain"][0] < tops["Timing"][0]
    assert tops["Direction"][1] > tops["Drain"][1]
    assert tops["Gate sweep"][1] > tops["Direction"][1]


def test_every_heading_full_at_570(experiments_screen: Make) -> None:
    page = opened(experiments_screen, TRANSFER, size=(686, 800))
    assert card_width(page) == pytest.approx(570, abs=8)
    found = page.run.formLayout(card_width(page))
    assert [len(r) for r in found["rows"]] == [1, 1, 1, 1]
    assert not any(h["half"] for r in found["rows"] for h in r)
    tops = heading_tops(page)
    assert len({left for left, _ in tops.values()}) == 1
    assert sorted(tops.values(), key=lambda t: t[1]) == list(tops.values())


def test_lines_gap_by_kinship(experiments_screen: Make) -> None:
    page = opened(
        experiments_screen, REFERENCE, size=(766, 800)
    )  # 4 cells: the block goes under Use
    page.run.setValue("use", "inner")
    page.screen.wait(lambda: "start" not in page.run.hidden, "the new hidden")
    draw(page)
    at = inputs_by_name(page)
    assert at["start"].top() - at["use"].bottom() == pytest.approx(8, abs=1)
    assert at["harmonic"].top() - at["points"].bottom() == pytest.approx(20, abs=1)
