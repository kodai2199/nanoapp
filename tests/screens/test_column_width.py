"""The width of every page's column: a share of the space right of the side bar, by the screen's
height until the user drags it, then theirs (C14)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from nanoapp_core.settings import MIN_SHARE
from tests.harness.experiments import Make, ExperimentsScreen
from tests.harness.items import Handle
from tests.harness.page import open_run
from tests.screens.test_experiment_page_layout import draw, scene_rect

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZE = (1920, 1080)
MARGIN = 32  # Theme.space6
MINIMUM = 800  # Theme.columnMinWidth
PAGES = ("instrumentsScreen", "experimentsScreen", "runsScreen", "overviewScreen")


def frame(screen: ExperimentsScreen, page: str) -> Handle:
    """The column's frame (`AppColumn`) of the screen called `page`."""
    return Handle.object(screen.shown.window, page).part("columnFrame")


def width_of(screen: ExperimentsScreen, page: str) -> float:
    return float(frame(screen, page).property("columnWidth"))


def expected(share: float, available: float) -> float:
    return max(min(MINIMUM, available), min(share * available, available - 2 * MARGIN))


def screen_is(screen: ExperimentsScreen, height: int) -> None:
    """Make the pages think the window is on a screen `height` tall."""
    for page in PAGES:
        frame(screen, page).setProperty("screenHeight", height)
    screen.settle()


def edge_point(screen: ExperimentsScreen, side: str) -> QPoint:
    return screen.shown.centre(frame(screen, "experimentsScreen").part(side).item())


def drag(screen: ExperimentsScreen, side: str, by: int) -> None:
    window = screen.shown.window
    start = edge_point(screen, side)
    QTest.mousePress(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
    )
    QTest.mouseMove(window, start + QPoint(by // 2, 0))
    QTest.mouseMove(window, start + QPoint(by, 0))
    screen.settle()


def drop(screen: ExperimentsScreen, side: str, by: int) -> None:
    QTest.mouseRelease(
        screen.shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        edge_point(screen, side),
    )
    screen.settle()


def go(screen: ExperimentsScreen, section: str) -> None:
    assert screen.shown.bridges.shell.setSection(section)
    screen.settle()
    draw_window(screen)


def draw_window(screen: ExperimentsScreen) -> None:
    for _ in range(3):
        screen.shown.window.grabWindow()
        screen.settle()


@pytest.mark.parametrize(("height", "share"), [(1440, 0.5), (1080, 0.66), (768, 1.0)])
def test_the_default_width_follows_the_height_of_the_screen(
    experiments_screen: Make, height: int, share: float
) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen_is(screen, height)
    area = frame(screen, "experimentsScreen")
    available = float(area.property("available"))
    assert available == pytest.approx(SIZE[0] - 232, abs=2)
    assert area.property("columnWidth") == pytest.approx(
        expected(share, available), abs=1
    )
    # the column itself is as wide, and centred
    header = scene_rect(screen.visible("header").item())
    assert header.width() == pytest.approx(expected(share, available), abs=1)
    assert header.center().x() == pytest.approx(
        scene_rect(area.item()).center().x(),
        abs=2,
    )


def test_a_narrow_window_never_makes_the_column_narrower_than_the_minimum(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(size=(1100, 800))
    draw_window(screen)
    screen_is(screen, 1440)  # half of 868 would be 434
    area = frame(screen, "experimentsScreen")
    assert float(area.property("available")) > MINIMUM
    assert area.property("columnWidth") == MINIMUM
    # dragging narrower stops there too
    drag(screen, "rightEdge", -300)
    assert area.property("columnWidth") == MINIMUM
    drop(screen, "rightEdge", -300)
    assert screen.shown.bridges.settings.columnShare >= MIN_SHARE


def test_dragging_an_edge_resizes_both_sides_and_every_page_follows(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen_is(screen, 1440)
    area = frame(screen, "experimentsScreen")
    before = float(area.property("columnWidth"))
    centre = float(area.property("columnX")) + before / 2
    settings = screen.shown.bridges.settings
    assert settings.columnShare == 0

    drag(screen, "rightEdge", 100)
    assert area.property("columnWidth") == pytest.approx(before + 200, abs=2)
    assert area.property("columnX") + area.property("columnWidth") / 2 == (
        pytest.approx(centre, abs=1)
    )
    assert settings.columnShare == 0  # kept on release, not before
    drop(screen, "rightEdge", 100)
    available = float(area.property("available"))
    assert settings.columnShare == pytest.approx((before + 200) / available, abs=0.005)

    for page, section in (
        ("experimentsScreen", "experiments"),
        ("instrumentsScreen", "instruments"),
        ("runsScreen", "runs"),
    ):
        go(screen, section)
        screen_is(screen, 1440)
        assert width_of(screen, page) == pytest.approx(before + 200, abs=2), page


def test_the_left_edge_resizes_the_same_way(experiments_screen: Make) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen_is(screen, 1440)
    area = frame(screen, "experimentsScreen")
    before = float(area.property("columnWidth"))
    drag(screen, "leftEdge", -60)
    assert area.property("columnWidth") == pytest.approx(before + 120, abs=2)
    drop(screen, "leftEdge", -60)
    drag(screen, "leftEdge", 50)
    assert area.property("columnWidth") == pytest.approx(before + 20, abs=2)
    drop(screen, "leftEdge", 50)


def test_a_double_click_on_an_edge_goes_back_to_the_default(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen_is(screen, 1440)
    area = frame(screen, "experimentsScreen")
    default = float(area.property("columnWidth"))
    settings = screen.shown.bridges.settings
    settings.setColumnShare(0.8)
    screen.settle()
    assert area.property("columnWidth") > default + 100
    screen.shown.click_at(
        frame(screen, "experimentsScreen").part("leftEdge").item(), double=True
    )
    assert settings.columnShare == 0
    assert area.property("columnWidth") == pytest.approx(default, abs=1)


def test_a_click_beside_the_column_edge_is_not_a_drag_and_keeps_the_width(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen_is(screen, 1440)
    screen.shown.click_at(frame(screen, "experimentsScreen").part("rightEdge").item())
    assert screen.shown.bridges.settings.columnShare == 0


def test_the_edges_stand_outside_the_column_and_out_of_the_tab_order(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    area = frame(screen, "experimentsScreen")
    column = float(area.property("columnX")), float(area.property("columnWidth"))
    left = scene_rect(area.part("leftEdge").item())
    right = scene_rect(area.part("rightEdge").item())
    # the area's own origin is the page's: the strips touch the column, never overlap it
    origin = scene_rect(area.item()).left()
    assert left.right() == pytest.approx(origin + column[0], abs=1)
    assert right.left() == pytest.approx(origin + column[0] + column[1], abs=1)
    for side in ("leftEdge", "rightEdge"):
        assert not area.part(side).property("activeFocusOnTab")
    for _ in range(40):
        screen.shown.tab()
        assert not screen.shown.focus_name().startswith("columnEdge")


def test_a_second_user_has_their_own_width(experiments_screen: Make) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen_is(screen, 1440)
    bridges = screen.shown.bridges
    bridges.settings.setColumnShare(0.8)
    screen.settle()
    folder = bridges.users.create("Bea Verdi")
    assert bridges.shell.chooseUser(folder)
    # With a project open the change waits for its instruments to close: wait for the user, not for a turn.
    screen.shown.wait_until(
        lambda: (
            getattr(bridges.shell.current_user(), "folder", None) is not None
            and bridges.shell.current_user().folder.name == folder
        ),
        "Bea as the user",
    )
    screen.settle()
    assert bridges.settings.columnShare == 0
    bridges.shell.chooseUser(
        next(
            u.folder.name
            for u in screen.shown.context.data_folder.users()
            if u.folder.name != folder
        )
    )
    screen.shown.wait_until(
        lambda: bridges.settings.columnShare == 0.8, "the first user's width back"
    )


def test_start_and_user_select_use_the_default_width(experiments_screen: Make) -> None:
    screen = experiments_screen(size=SIZE)
    draw_window(screen)
    screen.shown.bridges.settings.setColumnShare(0.9)
    for page in ("startScreen", "userSelect"):
        area = frame(screen, page)
        assert area.property("resizable") is False
        assert area.property("columnWidth") == pytest.approx(
            expected(
                float(area.property("defaultShare")),
                float(area.property("available")),
            ),
            abs=1,
        )


def test_the_experiment_page_cards_are_as_wide_as_the_other_pages(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form", size=SIZE)
    draw(page)
    shown = page.screen
    screen_is(shown, 1440)
    page.handle("columnFrame").setProperty("screenHeight", 1440)
    draw(page)
    width = float(page.handle("columnFrame").property("columnWidth"))
    for part in ("header", "form.connections", "form.setup", "side.liveCard"):
        assert scene_rect(page.visible(part).item()).width() == pytest.approx(
            width, abs=1
        ), part
    assert width == pytest.approx(width_of(shown, "experimentsScreen"), abs=1)
