"""The form's headings side by side (C17, C18): small headings share a row in two equal
columns with a hairline between, wide ones keep a row of their own, and a choice drawn
as buttons fills its column less a margin."""

from __future__ import annotations

from typing import Any

import pytest

from tests.harness.items import walk
from tests.harness.page import PageScreen, form_offer, open_page
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_layout import draw, scene_rect

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

GAP = 48  # Theme.space7
CELL = 136  # Theme.cellWidth
SPACE3 = 12
CELLS2 = 284  # two cells: 2 * Theme.cellWidth + Theme.space3
SIZES = [(1920, 1080), (1280, 800)]


def number(name: str, label: str, heading: str) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "type": "float",
        "unit": "V",
        "default": 0.0,
        "heading": heading,
    }


def trio(heading: str, long: bool = False) -> tuple[dict[str, Any], ...]:
    tail = " of the whole sweep, volts" if long else ""
    first = {
        **number(f"{heading}0", f"{heading} from{tail}", heading),
        "help": "Where the sweep starts.",
    }
    return (
        first,
        *(
            number(f"{heading}{i}", f"{heading} {word}{tail}", heading)
            for i, word in ((1, "to"), (2, "step"))
        ),
    )


LINES = {
    "name": "order",
    "label": "Lines",
    "type": "str",
    "choices": ["raster", "serpentine"],
    "default": "raster",
    "heading": "Lines",
    "help": "Raster goes the same way every line.",
}
TIMING = (
    {"name": "settle", "label": "Settling time", "type": "float", "unit": "s", "default": 0.02, "heading": "Timing"},
    {"name": "line", "label": "Settling time per line", "type": "float", "unit": "s", "default": 0.5, "heading": "Timing"},
)  # fmt: skip
SMALL = (*trio("Gate"), LINES, *TIMING)


def opened(
    make: Make, parameters: tuple[dict[str, Any], ...], size: tuple[int, int]
) -> PageScreen:
    shown = form_offer("Map", parameters=parameters)
    page = open_page(make((shown,), real_open=True, size=size), shown.ref)
    draw(page)
    return page


def sections(page: PageScreen) -> list[Any]:
    return [scene_rect(g.item()) for g in page.handle("paramsCard.headingViews").all()]


def dividers(page: PageScreen) -> list[Any]:
    root = page.handle("paramsCard").item()
    return [
        scene_rect(i)
        for i in walk(root, "the form")
        if i.objectName() == "headingDivider" and i.isVisible()
    ]


@pytest.mark.parametrize("size", SIZES)
def test_two_small_headings_share_a_row_in_equal_columns(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = opened(
        experiments_screen, (*trio("Gate"), *trio("Drain"), LINES, *TIMING), size
    )
    gate, drain, lines, timing = sections(page)
    card = scene_rect(page.handle("paramsCard").item())
    # three small fields fit in half the row at either size: Gate with Drain, Lines with Timing
    pairs = [(gate, drain), (lines, timing)]
    for left, right in pairs:
        assert left.top() == pytest.approx(right.top(), abs=1)
        assert left.width() == pytest.approx(right.width(), abs=1)
        assert right.left() - left.right() == pytest.approx(GAP, abs=1)
        assert left.left() == pytest.approx(card.left(), abs=1)
        assert right.right() == pytest.approx(card.right(), abs=1)
    rows = dividers(page)
    assert len(rows) == len(pairs)
    for line, (left, right) in zip(rows, pairs, strict=True):
        middle = (left.right() + right.left()) / 2
        assert line.center().x() == pytest.approx(middle, abs=1)
    # the order is kept: each next heading is beside or below the one before
    assert gate.top() <= drain.top() <= lines.top() <= timing.top()


def test_two_wide_headings_keep_a_row_each(experiments_screen: Make) -> None:
    """Four fields held on one line (`Line`) need four cells, more than half the card holds at 1280 px."""
    first = tuple(
        {**f, "line": 1} for f in (*trio("Gate"), number("Gate3", "Gate hold", "Gate"))
    )
    second = tuple(
        {**f, "line": 1}
        for f in (*trio("Drain"), number("Drain3", "Drain hold", "Drain"))
    )
    page = opened(experiments_screen, (*first, *second, LINES, *TIMING), (1280, 800))
    gate, drain, lines, timing = sections(page)
    assert drain.top() >= gate.bottom() - 1
    assert gate.left() == pytest.approx(drain.left(), abs=1)
    assert gate.width() == pytest.approx(drain.width(), abs=1)
    # small ones after still
    assert lines.top() == pytest.approx(timing.top(), abs=1)
    assert len(dividers(page)) == 1


def test_a_help_line_stays_under_its_own_heading(experiments_screen: Make) -> None:
    page = opened(experiments_screen, SMALL, (1920, 1080))
    gate = page.handle("paramsCard.headingViews").at(0)
    column = sections(page)[0]
    help_ = next(
        i for i in walk(gate.item(), "Gate") if i.objectName() == "headingHelp"
    )
    box = scene_rect(help_)
    assert help_.property("text") == "Where the sweep starts."
    assert column.left() - 1 <= box.left() and box.right() <= column.right() + 1
    assert box.top() >= scene_rect(gate.part("heading").item()).bottom()


@pytest.mark.parametrize("size", SIZES)
def test_a_segmented_choice_takes_two_cells_in_its_heading(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = opened(experiments_screen, SMALL, size)
    gate, lines = sections(page)[:2]
    assert gate.width() == pytest.approx(lines.width(), abs=1)
    choice = next(f for f in page.fields() if f.property("param")["name"] == "order")
    box = scene_rect(choice.part("input").item())
    assert box.width() == pytest.approx(CELLS2, abs=1)
    assert box.left() == pytest.approx(lines.left(), abs=1)


def test_a_choice_of_four_long_options_draws_as_buttons_over_three_cells(
    experiments_screen: Make,
) -> None:
    """A choice of up to four options is always buttons; long labels grow it to three cells."""
    wide = {
        **LINES,
        "choices": ["6 dB/oct", "12 dB/oct", "18 dB/oct", "24 dB/oct"],
        "default": "12 dB/oct",
    }
    page = opened(experiments_screen, (*trio("Gate"), wide, *TIMING), (1280, 800))
    choice = next(f for f in page.fields() if f.property("param")["name"] == "order")
    box = choice.part("input").item()
    assert not str(box.metaObject().className()).startswith("ComboBox")
    texts = [i for i in walk(box) if i.property("text") in wide["choices"]]
    assert len(texts) == 4
    assert all(i.property("lineCount") == 1 for i in texts)
    assert scene_rect(box).width() == pytest.approx(3 * CELL + 2 * SPACE3, abs=1)
