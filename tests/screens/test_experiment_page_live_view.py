"""The experiment page during and after a run (M8.2, C16): the plot's card aims at a share of the window's
height, a run's start scrolls the page by the least that shows the whole Live card, and nothing else
scrolls it (the person's own scroll stays, and so does the view when the run ends)."""

from __future__ import annotations

from typing import Any

import pytest

from tests.harness.experiments import Make
from tests.harness.page import PageScreen, go, open_run
from tests.screens.test_experiment_page_layout import draw, scene_rect

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

PLOT_SHARE = 0.7  # Theme.plotShare
SPACE3 = 12


def contentY(page: PageScreen) -> float:
    return float(page.visible("body").item().property("contentY"))


def live_card(page: PageScreen) -> Any:
    return scene_rect(page.visible("side.liveCard").item())


def view(page: PageScreen) -> Any:
    return scene_rect(page.visible("body").item())


@pytest.mark.parametrize("state", ["running", "done"])
@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440)])
def test_the_plot_aims_at_its_share_of_the_window_height(
    experiments_screen: Make, size: tuple[int, int], state: str
) -> None:
    page = open_run(experiments_screen, state, instruments="accepted", size=size)
    draw(page)
    height = page.visible("side.plotCard").item().height()
    # a share of the window, less only what the Live card needs to stay in the page's view
    assert height == pytest.approx(PLOT_SHARE * size[1], rel=0.08), (size, height)
    assert height <= PLOT_SHARE * size[1] + 1


def test_a_window_too_short_for_the_share_keeps_the_live_card_in_view(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form", size=(1280, 800))
    go(page, "running")
    draw(page)
    plot = page.visible("side.plotCard").item().height()
    assert plot < PLOT_SHARE * 800
    card, shown = live_card(page), view(page)
    assert card.top() >= shown.top() - 1 and card.bottom() <= shown.bottom() + 1


@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440)])
def test_a_run_that_starts_scrolls_the_least_to_show_the_live_card(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "form", size=size)
    draw(page)  # laid out, as a window a person presses Start in is
    assert contentY(page) == 0
    go(page, "running")
    draw(page)
    card, shown = live_card(page), view(page)
    if contentY(page) > 0:  # scrolled: by no more than the card's bottom needs
        assert card.bottom() + SPACE3 == pytest.approx(
            shown.bottom(), abs=1.5
        )  # the least
    else:  # all of it fits at the top: nothing to scroll
        assert card.bottom() + SPACE3 <= shown.bottom() + 1.5
    assert card.top() >= shown.top() - 1  # all of it


def test_a_person_who_scrolls_up_stays_there_until_the_next_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form")
    go(page, "running")
    draw(page)
    assert contentY(page) > 0
    page.visible("body").item().setProperty("contentY", 0)
    for points in (50, 60, 70):  # more points come
        page.run._set(view={**page.run.view, "points": points, "done": points})
        draw(page)
        assert contentY(page) == 0


def test_a_run_that_ends_leaves_the_view_where_it_is(
    experiments_screen: Make,
) -> None:
    """The cards above unfold as the run ends: what the person looks at stays where it is on the screen."""
    page = open_run(experiments_screen, "form")
    for where in ("start", "top"):
        go(page, "running")
        draw(page)
        body = page.visible("body").item()
        if where == "top":  # the person scrolled up, the card still in view
            body.setProperty("contentY", 0)
            draw(page)
        before = live_card(page).top()
        go(page, "done")
        draw(page)
        assert live_card(page).top() == pytest.approx(before, abs=1), where
