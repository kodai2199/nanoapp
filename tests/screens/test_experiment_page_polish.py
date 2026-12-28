"""The experiment page after the M8.2 review (C15): "What it will do" always the full-width box under
the parameters, compact fields as wide as their label needs, the live readings right under the plot and
the leg line naming the swept role."""

from __future__ import annotations

import re
from typing import Any

import pytest
from PySide6.QtCore import QRectF

from tests.harness.experiments import Make
from tests.harness.items import walk
from tests.harness.page import PageScreen, form_offer, open_page, open_run
from tests.harness.screen import accessible
from tests.screens.test_experiment_page_layout import draw, scene_rect

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

CELL = 136  # Theme.cellWidth
SPACE3 = 12
SIZES = [(2560, 1440), (1920, 1080), (1280, 800)]

TIMING = (
    {"name": "settle", "label": "Settling time", "type": "float", "unit": "s", "default": 0.02, "min": 0.0, "heading": "Timing"},
    {"name": "line", "label": "Settling time per line", "type": "float", "unit": "s", "default": 0.5, "min": 0.0, "heading": "Timing"},
)  # fmt: skip
LONG = "Settling time per line, before the first point of each leg of the sweep"
ITALIAN = (
    {"name": "a", "label": "Tempo di assestamento per linea", "type": "float", "unit": "s", "default": 0.5},
    {"name": "b", "label": "Tempo di assestamento", "type": "float", "unit": "s", "default": 0.02},
    {"name": "c", "label": "Tensione di drain tra le linee", "type": "float", "unit": "V", "default": 0.1},
    {"name": "d", "label": "Passo di tensione del gate", "type": "float", "unit": "V", "default": 0.5},
)  # fmt: skip


def rect(page: PageScreen, path: str) -> QRectF:
    return scene_rect(page.visible(path).item())


@pytest.mark.parametrize("size", SIZES)
def test_what_it_will_do_is_the_full_width_box_under_the_parameters(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "queue-idle", size=size)
    page.run._set(
        plan={"levels": {"gate": [-1.0, 0.0, 1.0]}, "points": 3, "seconds": 6.0}
    )
    draw(page)
    params, preview = rect(page, "form.paramsCard"), rect(page, "form.previewBox")
    details = rect(page, "form.detailsCard")
    assert params.bottom() <= preview.top() + 1, (params, preview)
    assert preview.bottom() <= details.top() + 1, (preview, details)
    assert preview.left() == pytest.approx(params.left(), abs=1)
    assert preview.width() == pytest.approx(params.width(), abs=1)
    assert preview.width() == pytest.approx(details.width(), abs=1)


def opened(
    make: Make,
    parameters: tuple[dict[str, Any], ...],
    size: tuple[int, int] = (1920, 1080),
) -> PageScreen:
    shown = form_offer("Map", parameters=parameters)
    page = open_page(make((shown,), real_open=True, size=size), shown.ref)
    draw(page)
    return page


def field(page: PageScreen, label: str) -> Any:
    return next(
        f for f in page.fields() if str(f.part("label").property("text")) == label
    )


def test_fields_beside_each_other_line_up_whatever_their_label(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen, TIMING)
    short, long = field(page, "Settling time"), field(page, "Settling time per line")
    assert long.part("label").property("truncated") is False
    first, second = (
        scene_rect(short.part("input").item()),
        scene_rect(long.part("input").item()),
    )
    assert first.top() == pytest.approx(second.top(), abs=1)
    # one line, a cell each whatever the label
    assert first.right() <= second.left()
    assert first.width() == pytest.approx(CELL, abs=1)
    assert second.width() == pytest.approx(CELL, abs=1)


def test_a_label_past_its_cell_wraps_and_keeps_its_name(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen, (TIMING[0], {**TIMING[1], "label": LONG}))
    long = field(page, LONG)
    label = long.part("label")
    assert scene_rect(long.item()).width() == pytest.approx(CELL, abs=1)
    assert label.property("lineCount") > 1
    assert label.property("truncated") is False
    assert accessible(long.part("input"), "Name") == LONG


@pytest.mark.parametrize("language", ["en", "it"])
def test_a_row_of_long_labels_never_leaves_the_card_at_the_narrowest_column(
    experiments_screen: Make, language: str
) -> None:
    page = opened(experiments_screen, ITALIAN, size=(1280, 800))
    if language == "it":
        page.handle("shell.nav.languageSwitch").activated.emit("it")
        draw(page)
    card = rect(page, "form.paramsCard")
    for item in page.fields():
        box = scene_rect(item.item())
        assert box.right() <= card.right() + 1, (item.property("param"), box, card)
        assert box.left() >= card.left() - 1


@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440)])
def test_the_readings_sit_right_under_the_plot(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "running", instruments="accepted", size=size)
    draw(page)
    plot, readings = rect(page, "side.plotCard"), rect(page, "side.readingsLine")
    assert 0 <= readings.top() - plot.bottom() <= SPACE3, (size, plot, readings)


def test_the_leg_line_names_the_swept_role(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running", instruments="accepted")
    page.run._set(
        runPlan={
            "levels": {"gate": [-1.0, 0.0, 1.0, 0.0, -1.0]},
            "points": 5,
            "seconds": 10.0,
        }
    )
    draw(page)
    leg = " ".join(page.texts("liveLeg"))
    assert re.fullmatch(r"gate going (up|down) · leg \d of 2", leg), leg


def map_plan(lines: int = 4, per: int = 5) -> dict[str, Any]:
    """A serpentine map: `lines` gate levels, each held for a drain sweep that turns round at each end."""
    drain = [0.1 * i for i in range(per)]
    return {
        "levels": {
            "gate": [-1.0 + 0.5 * n for n in range(lines) for _ in range(per)],
            "drain": [
                v for n in range(lines) for v in (drain if n % 2 == 0 else drain[::-1])
            ],
        },
        "points": lines * per,
        "seconds": 40.0,
    }


def test_a_map_says_the_line_and_the_inner_roles_way(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", instruments="accepted")
    legs = []
    for points in (
        2,
        7,
        12,
        18,
    ):  # the plan with each, as the form's own answer may come between
        page.run._set(runPlan=map_plan(), view={**page.run.view, "points": points})
        legs.append(" ".join(page.texts("liveLeg")))
    assert legs == [
        "line 1 of 4 · drain going up",
        "line 2 of 4 · drain going down",
        "line 3 of 4 · drain going up",
        "line 4 of 4 · drain going down",
    ]


@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("en", "repeat 2 of 3 · row 41 of 200"),
        ("it", "ripetizione 2 di 3 · riga 41 di 200"),
    ],
)
def test_a_plan_with_rows_says_the_repeat_and_the_row(
    experiments_screen: Make, language: str, words: str
) -> None:
    page = open_run(experiments_screen, "running", instruments="accepted")
    if language == "it":
        page.handle("shell.nav.languageSwitch").activated.emit("it")
    plan = {"levels": {"gate": [0.0, 1.0] * 300}, "points": 600, "rows": 200}
    page.run._set(runPlan=plan, view={**page.run.view, "points": 240})
    assert " ".join(page.texts("liveLeg")) == words


@pytest.mark.parametrize(
    ("language", "words"), [("en", "row 41 of 200"), ("it", "riga 41 di 200")]
)
def test_a_plan_with_one_repeat_says_only_the_row(
    experiments_screen: Make, language: str, words: str
) -> None:
    page = open_run(experiments_screen, "running", instruments="accepted")
    if language == "it":
        page.handle("shell.nav.languageSwitch").activated.emit("it")
    plan = {"levels": {"gate": [0.0, 1.0] * 100}, "points": 200, "rows": 200}
    page.run._set(runPlan=plan, view={**page.run.view, "points": 40})
    assert " ".join(page.texts("liveLeg")) == words


LINES = (
    {"name": "order", "label": "Lines", "type": "str", "choices": ["raster", "serpentine"], "default": "raster", "heading": "Lines"},
    {"name": "mode", "label": "Mode", "type": "str", "choices": ["a", "b"], "default": "a"},
)  # fmt: skip


MAP = (
    {"name": "x0", "label": "Gate from", "type": "float", "unit": "V", "default": -1.0, "heading": "Gate"},
    {"name": "x1", "label": "Gate to", "type": "float", "unit": "V", "default": 1.0, "heading": "Gate"},
    {"name": "dx", "label": "Gate step", "type": "float", "unit": "V", "default": 0.5, "heading": "Gate"},
{"name": "hold", "label": "Gate hold", "type": "float", "unit": "s", "default": 0.0, "heading": "Gate"},
{"name": "rest", "label": "Gate rest", "type": "float", "unit": "s", "default": 0.0, "heading": "Gate"},
    {"name": "order", "label": "Lines", "help": "Raster goes the same way every line, serpentine turns round at each end.", "type": "str", "choices": ["raster", "serpentine"], "default": "raster", "heading": "Lines"},
)  # fmt: skip


def test_a_segmented_choice_takes_two_cells(experiments_screen: Make) -> None:
    page = opened(experiments_screen, MAP, size=(1280, 800))
    lines = next(f for f in page.fields() if f.property("param")["name"] == "order")
    choice = scene_rect(lines.part("input").item())
    heading = next(
        h
        for h in page.handle("form.paramsCard").part("headingViews").all()
        if h.property("modelData")["heading"]["name"] == "Lines"
    )
    assert choice.width() == pytest.approx(2 * CELL + SPACE3, abs=1)
    assert choice.left() == pytest.approx(scene_rect(heading.item()).left(), abs=1)
    # the buttons keep their text on one line
    texts = [
        i
        for i in walk(lines.part("input").item())
        if i.property("text") in ("raster", "serpentine")
    ]
    assert len(texts) == 2
    assert all(
        i.property("lineCount") == 1 and not i.property("truncated") for i in texts
    )
    # the help under it takes the choice's width
    help_ = scene_rect(lines.part("help").item())
    assert help_.width() == pytest.approx(choice.width(), abs=1)
    assert help_.top() >= choice.bottom() - 1


def test_a_field_named_like_its_heading_draws_no_label_of_its_own(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen, LINES)
    lines = next(f for f in page.fields() if f.property("param")["name"] == "order")
    assert not lines.part("label").shown()
    assert accessible(lines.part("input"), "Name") == "Lines"
    mode = field(page, "Mode")
    assert mode.part("label").shown()
