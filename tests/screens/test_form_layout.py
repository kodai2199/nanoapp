"""Two rules of the experiment page's form that the new inputs (M9.1 B1) broke and B2 restored: a
segmented choice is as wide as the widest row of the other fields (C18) and never wraps its buttons;
an on/off switch has no empty line above it, alone in its row or beside number fields."""

from __future__ import annotations

from typing import Any

import pytest

from tests.harness.experiments import Make
from tests.harness.items import walk
from tests.screens.test_experiment_page_layout import scene_rect
from tests.screens.test_experiment_page_polish import opened, rect
from tests.screens.test_form_inputs import PARAMS

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZES = [(1920, 1080), (1280, 800), (800, 700)]
SPACE3 = 12  # Theme.space3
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


def widest_row(page: Any, names: set[str]) -> float:
    """The width of the widest row the fields `names` make on the page (by their bottoms)."""
    rows: dict[int, list[Any]] = {}
    for f in page.fields():
        if f.property("param")["name"] in names:
            box = scene_rect(f.item())
            rows.setdefault(round(box.bottom()), []).append(box)
    return max(
        max(b.right() for b in r) - min(b.left() for b in r) for r in rows.values()
    )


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
def test_a_choice_among_the_fields_is_as_wide_as_their_widest_row(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = opened(experiments_screen, PARAMS, size=size)
    others = {"amp", "pts", "wait", "plain", "fast"}
    mode = next(f for f in page.fields() if f.property("param")["name"] == "mode")
    choice = scene_rect(mode.part("input").item())
    card = rect(page, "form.paramsCard")
    assert choice.width() == pytest.approx(widest_row(page, others), abs=1)
    assert choice.right() <= card.right()
    assert choice.left() == pytest.approx(
        scene_rect(page.fields()[1].item()).left(), abs=1
    )
    assert buttons_on_one_line(mode.part("input"))


@pytest.mark.parametrize("size", SIZES)
def test_a_choice_beside_sliders_keeps_the_rule(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    """Sliders widen the fields: the choice follows the row they make, never the card."""
    page = opened(experiments_screen, SLIDERS, size=size)
    lines = next(f for f in page.fields() if f.property("param")["name"] == "order")
    choice = scene_rect(lines.part("input").item())
    row = widest_row(page, {"a", "b", "c"})
    assert choice.width() == pytest.approx(row, abs=1)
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
