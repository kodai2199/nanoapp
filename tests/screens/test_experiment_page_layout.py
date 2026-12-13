"""The frame of the experiment page (M6 step 9, F3a): the margins of the Bench, no cut button text in
either language at three widths, nothing outside the window or on another part in every state, and the
body's last item reachable above the status line."""

from __future__ import annotations

import re
from itertools import combinations
from typing import Any

import pytest
from PySide6.QtCore import QPointF, QRectF

from tests.harness.page import open_run, PageScreen
from tests.harness.experiments import Make
from tests.harness.items import ancestors, walk
from tests.screens.test_experiment_page import inside_window

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

SIZES = [(960, 640), (1120, 700), (1400, 800)]
LANGUAGES = ["en", "it"]
STATES = ["form", "running", "done", "failed", "notsafe", "queue", "queue-holds"]
# the header's actions and the page's cards: the name a failure shows -> the handle path
ACTIONS = {
    "startButton": "header.startButton",
    "pauseButton": "header.pauseButton",
    "stopButton": "header.stopButton",
    "startLineRow": "header.startLineRow",
    "holdRow": "header.holdRow",
}
CARDS = {
    "runParametersCard": "paramsCard",
    "runDetailsCard": "details",
    "queueActions": "form.queueActions",
    "queueCard": "queueCard",
    "runPlotCard": "plotCard",
    "runInstrumentsCard": "instrumentsCard",
    "runLogCard": "logCard",
}
BUTTON_NAME = re.compile(r"(Button|Action)$")


def draw(page: PageScreen) -> None:
    for _ in range(3):
        page.screen.shown.window.grabWindow()
        page.screen.shown.settle()


def speak(page: PageScreen, language: str) -> None:
    shown = page.screen.shown
    if shown.bridges.language.snapshot["language"] != language:
        page.handle("shell.nav.languageSwitch").activated.emit(language)
        shown.wait_until(
            lambda: shown.bridges.language.snapshot["language"] == language, language
        )
    draw(page)


def scene_rect(item: Any) -> QRectF:
    return QRectF(item.mapRectToScene(QRectF(0, 0, item.width(), item.height())))


def button_names(page: PageScreen) -> list[str]:
    return [
        item.objectName()
        for item in walk(page.body().item(), "the page")
        if item.isVisible() and BUTTON_NAME.search(item.objectName())
    ]


def cut_buttons(page: PageScreen) -> list[Any]:
    """The page's buttons and links that cut their text or are narrower than it."""
    bad: list[Any] = []
    for item in walk(page.body().item(), "the page"):
        if (
            not item.isVisible()
            or item.property("contentWidth") is not None
            and (item.property("contentY") is not None)
        ):
            continue
        name = item.objectName()
        if BUTTON_NAME.search(name):
            wide = item.property("implicitWidth")
            if wide is not None and wide > item.width() + 2:
                bad.append((name, "narrower than its text", wide, item.width()))
        if item.property("truncated") is True:
            owner = next(
                (
                    up.objectName()
                    for up in ancestors(item, "walking up")
                    if BUTTON_NAME.search(up.objectName())
                ),
                None,
            )
            if owner is not None:
                bad.append((owner, "text cut", item.property("text")))
    return bad


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", [(960, 640), (1120, 700), (1400, 800)])
@pytest.mark.parametrize(
    "state", ["form-away", "notsafe", "queue-held-refused", "form-blocked"]
)
def test_no_button_text_is_cut_and_sentences_wrap(
    experiments_screen: Make, state: str, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, state, size=size)
    speak(page, language)
    assert len(button_names(page)) >= 3, button_names(page)
    assert cut_buttons(page) == []
    inside_window(page.screen)


def overlapping(rects: dict[str, QRectF]) -> list[tuple[str, str]]:
    return [
        (a, b)
        for (a, one), (b, two) in combinations(rects.items(), 2)
        if one.adjusted(1, 1, -1, -1).intersects(two)
    ]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("state", STATES)
def test_the_frame_keeps_every_part_in_the_window_and_apart(
    experiments_screen: Make, state: str, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, state, size=size)
    speak(page, language)
    screen = page.screen
    inside_window(screen)
    assert cut_buttons(page) == []
    # the header's actions stay in the header, clear of the title row and of each other
    header = scene_rect(page.visible("header").item())
    window = QRectF(0, 0, size[0], size[1])
    assert window.adjusted(-1, -1, 1, 1).contains(header), (header, window)
    actions = {
        name: scene_rect(page.visible(path).item())
        for name, path in ACTIONS.items()
        if page.present(path)
    }
    assert actions
    assert overlapping(actions) == [], actions
    for name, rect in actions.items():
        assert header.adjusted(-1, -1, 1, 1).contains(rect), (name, rect, header)
    # the two columns: the left one's cards and the right one's, none on another
    cards = {
        name: scene_rect(page.visible(path).item())
        for name, path in CARDS.items()
        if page.present(path)
    }
    assert {"runParametersCard", "runDetailsCard", "runPlotCard"} <= cards.keys()
    assert overlapping(cards) == [], cards
    body = scene_rect(page.visible("body").item())
    for name, rect in cards.items():
        assert rect.left() >= body.left() - 1 and rect.right() <= body.right() + 1, (
            name,
            rect,
            body,
        )
    left = {n: r for n, r in cards.items() if n != "runPlotCard"}
    # Name and Sample side by side in the left column (they fit one row)
    name_box = page.visible("details.nameField").item()
    sample_box = page.visible("details.sampleField").item()
    assert scene_rect(name_box).top() == pytest.approx(
        scene_rect(sample_box).top(), abs=1
    )
    assert left


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("state", STATES)
def test_the_margins_are_the_benchs(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    draw(page)
    mine = page.visible("header").item()
    bench = page.handle("shell.bench.header").item()
    mine_page = page.visible("").item()
    bench_screen = page.handle("shell.bench").item()
    here = mine.mapToScene(QPointF(0, 0)) - mine_page.mapToScene(QPointF(0, 0))
    there = bench.mapToScene(QPointF(0, 0)) - bench_screen.mapToScene(QPointF(0, 0))
    assert here.x() == pytest.approx(there.x(), abs=1), (here, there)
    assert here.y() == pytest.approx(there.y(), abs=1), (here, there)
    assert mine.width() == pytest.approx(bench.width(), abs=1)
    # the right edge keeps the same distance from the page's
    assert (mine_page.width() - here.x() - mine.width()) == pytest.approx(
        bench_screen.width() - there.x() - bench.width(), abs=1
    )


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("state", ["form", "queue", "failed"])
def test_the_body_scrolls_to_its_last_item_above_the_status_line(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    draw(page)
    body = page.visible("body").item()
    status = scene_rect(page.handle("shell.statusLine").item())
    assert scene_rect(body).bottom() <= status.top() + 1, (scene_rect(body), status)
    body.setProperty(
        "contentY", max(0.0, body.property("contentHeight") - body.height())
    )
    draw(page)
    shown = [
        CARDS[name]
        for name in ("queueCard", "queueActions", "runInstrumentsCard", "runLogCard")
        if page.present(CARDS[name])
    ]
    lowest = max(scene_rect(page.visible(path).item()).bottom() for path in shown)
    # the last item is in view, with a margin under it before the status line
    assert lowest <= status.top() - 4, (lowest, status.top())
    assert lowest >= scene_rect(body).bottom() - body.height() / 2


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_the_corner_words_of_the_cards_are_not_cut_in_a_run(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "running", size=size)
    speak(page, language)
    draw(page)
    corners = page.present("paramsCard.parametersCorner")
    assert len(corners) == 1
    assert corners[0].property("truncated") is False, corners[0].property("text")


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_the_title_of_the_details_card_is_never_cut_by_its_note(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "running", size=size)
    speak(page, language)
    title = page.visible("details.detailsTitle")
    assert title.property("truncated") is False, title.property("text")
    note = page.visible("details.fieldsCorner")
    assert note.property("truncated") is False, note.property("text")
    card = scene_rect(page.visible("details").item())
    assert card.adjusted(-1, -1, 1, 1).contains(scene_rect(note.item()))


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_the_progress_line_wraps_and_cuts_nothing_above_the_plot(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "running", size=size)
    speak(page, language)
    bar = page.visible("plotCard.runProgress").item()
    area = scene_rect(bar)
    for name in ("leftText", "middleText", "rightText"):
        label = next(i for i in walk(bar, name) if i.objectName() == name)
        assert label.isVisible() and not label.property("truncated"), name
        assert area.adjusted(-1, -1, 1, 1).contains(scene_rect(label)), (name, area)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", SIZES)
def test_a_field_label_of_the_form_is_never_cut_and_takes_two_lines_at_most(
    experiments_screen: Make, size: tuple[int, int], language: str
) -> None:
    page = open_run(experiments_screen, "form", size=size)
    speak(page, language)
    labels = [
        item for item in page.parameter_parts("label") if item.property("text").strip()
    ]
    assert len(labels) >= 5
    for label in labels:
        text = label.property("text")
        assert label.property("truncated") is False, text
        assert label.property("lineCount") <= 2, text
