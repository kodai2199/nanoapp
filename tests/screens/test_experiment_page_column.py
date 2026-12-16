"""The experiment page is one centred column, like the instruments: the header and every card share one
x and one width, the one every page's column has (`AppColumn`), whatever the window."""

from __future__ import annotations

import pytest

from tests.harness.experiments import Make
from tests.harness.page import open_run
from tests.screens.test_experiment_page_layout import draw, scene_rect

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

# the header and the cards of the page (not the boxes inside a card, such as "What it will do"); the
# ones that are not shown in a state are left out
PARTS = {
    "header": "header",
    "connections": "form.connections",
    "setup": "form.setup",
    "nextRun": "form.nextRun",
    "live": "side.liveCard",
    "log": "side.logCard",
}


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 800)])
@pytest.mark.parametrize("state", ["form", "running", "done", "queue"])
def test_the_header_and_every_card_share_one_centred_column(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    draw(page)
    area = scene_rect(page.body().item())
    shown = {
        name: scene_rect(page.visible(path).item())
        for name, path in PARTS.items()
        if page.present(path) and page.handle(path).shown()
    }
    assert {"header", "live"} <= set(shown), shown
    header = shown["header"]
    for name, rect in shown.items():
        assert rect.left() == pytest.approx(header.left(), abs=1), (name, rect, header)
        assert rect.width() == pytest.approx(header.width(), abs=1), (
            name,
            rect,
            header,
        )
    # centred in the area, and narrower than it on a wide window
    assert header.center().x() == pytest.approx(area.center().x(), abs=2), (
        header,
        area,
    )
    if size[0] >= 1920:
        assert header.width() < area.width()
