"""The author's small drawings on the experiment page (M9.1 B2, A13): one beside the fields of a
heading that has an entry in `Run.drawings`, one beside the fields with no heading under the name "",
none beside a field only because of its name. Drawn at 1920x1080 with the fake control."""

from __future__ import annotations

from typing import Any

import pytest

from tests.harness.experiments import Make
from tests.harness.page import PageScreen
from tests.screens.test_experiment_page_layout import draw, scene_rect
from tests.screens.test_experiment_page_polish import opened
from tests.screens.test_experiment_page_roles import lockin

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

FORM = (
    {"name": "tag", "label": "Tag", "type": "str", "default": ""},
    {"name": "top", "label": "Top", "type": "float", "unit": "V", "default": 1.0, "heading": "Sweep"},
    {"name": "sweep_back", "label": "Sweep back", "type": "bool", "default": False, "heading": "Direction"},
    {"name": "cycles", "label": "Cycles", "type": "int", "default": 1, "min": 1, "heading": "Direction"},
)  # fmt: skip
UP = {"levels": [0.0, 1.0, 2.0], "dashed": False}
BACK = {"levels": [2.0, 1.0, 0.0], "dashed": True}


def draws(page: PageScreen, **drawings: Any) -> None:
    """The page's drawings as the bridge would publish them (`""` is written `loose`)."""
    page.run._set(
        drawings={("" if k == "loose" else k): v for k, v in drawings.items()}
    )
    draw(page)


def sections(page: PageScreen) -> dict[str, Any]:
    return {
        str(h.property("modelData")["heading"]["name"]): h
        for h in page.handle("form.paramsCard").part("headingViews").all()
    }


def test_drawing_beside_its_heading(experiments_screen: Make) -> None:
    page = opened(experiments_screen, FORM)
    assert not any(s.part("drawing").shown() for s in sections(page).values())
    draws(page, Direction=[UP, BACK])
    found = sections(page)
    assert not found["Sweep"].part("drawing").shown()  # no entry, no drawing
    drawing = found["Direction"].part("drawing")
    assert drawing.shown()
    assert [
        (p["levels"], p["dashed"]) for p in drawing.item().property("paths").toVariant()
    ] == [
        (UP["levels"], False),
        (BACK["levels"], True),
    ]
    fields = [scene_rect(f.item()) for f in found["Direction"].part("fields").all()]
    mine = scene_rect(drawing.item())
    assert mine.left() >= max(f.right() for f in fields)  # beside the fields...
    assert mine.bottom() == pytest.approx(max(f.bottom() for f in fields), abs=1)
    draws(page)  # ... and gone with the entry
    assert not sections(page)["Direction"].part("drawing").shown()


def test_drawing_without_heading(experiments_screen: Make) -> None:
    page = opened(experiments_screen, FORM)
    card = page.handle("form.paramsCard")
    assert not card.part("looseDrawing").shown()
    draws(page, loose=[UP])
    drawing = card.part("looseDrawing")
    assert drawing.shown() and len(drawing.item().property("paths").toVariant()) == 1
    tag = scene_rect(page.fields()[0].item())
    assert scene_rect(drawing.item()).left() >= tag.right()
    assert not any(s.part("drawing").shown() for s in sections(page).values())


def test_sweep_back_name_draws_nothing(experiments_screen: Make) -> None:
    """A plan and a switch called sweep_back made a drawing once; now only a declaration does."""
    page = opened(experiments_screen, FORM)
    page.run._set(
        plan={"levels": {"gate": [0.0, 1.0, 0.0]}, "points": 3, "seconds": 1.0}
    )
    draw(page)
    assert not any(s.part("drawing").shown() for s in sections(page).values())
    assert not page.handle("form.paramsCard").part("looseDrawing").shown()
    assert not [i for i in page.items("sweepDrawing") if i.isVisible()]


def test_the_plan_lines_name_each_pick_and_parameter(experiments_screen: Make) -> None:
    """The plan is keyed by pick ("sources[1]") and by parameter ("frequency"): the lines say them."""
    screen, page = lockin(experiments_screen)
    page.run._set(
        plan={
            "levels": {"sources[1]": [0.0, 1.0], "frequency": [10.0, 20.0]},
            "counts": {},
            "points": 2,
            "seconds": 1.0,
        }
    )
    draw(page)
    first, second = page.texts("previewLine")  # a map's keys come sorted
    assert first == "Frequency 10 → 20 Hz"
    assert second.startswith("Sources 2 0 → 1")


def test_a_long_file_is_thinned_in_the_small_drawing_not_a_band(
    experiments_screen: Make,
) -> None:
    """40 alternating levels in a 136 px cell used to draw an empty dashed band."""
    page = opened(experiments_screen, FORM)
    levels = [float(5 * (i % 2)) for i in range(40)]
    draws(page, Direction=[{"levels": levels, "dashed": False}])
    drawing = sections(page)["Direction"].part("drawing").item()
    shapes = [s for s in drawing.childItems() if s.property("band") is not None]
    assert [s.property("band") for s in shapes] == [False]
    kept = shapes[0].property("levels").toVariant()
    assert 3 <= len(kept) < len(levels)  # turns that fit, not the whole file
    assert (len(kept) - 2) * drawing.property("bandBelow") <= drawing.property("width")
    assert drawing.property("width") >= 100
