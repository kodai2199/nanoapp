"""The project's Overview (M6.5, O2, O3, O4 and O6): its three cards on the fakes, the checklist of a new
project, the header's next step, "Use these parameters" landing on Start, the way NOT safe is answered, the layout by
width and the keys between cards. Off-screen, real window; the control, the queue and the bench are the
fakes of `tests/experiments_screen_support.py`, never a real instrument."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression

from tests.bridges_support import until
from tests.experiments_screen_support import ExperimentsScreen, Make
from tests.experiment_page_support import open_run, page
from tests.runs_support import quick_run

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

TRANSFER = "Transfer curve"
CARDS = ["benchCard", "experimentsCard", "runsCard"]
Overview = Callable[..., ExperimentsScreen]


@pytest.fixture
def overview(experiments_screen: Make) -> Overview:
    """The app in a project, on its Overview: `last` is the experiment of the one run the project holds."""

    def make(last: str = TRANSFER, **more: Any) -> ExperimentsScreen:
        screen = experiments_screen(last=last, section=None, **more)
        shown = screen.shown
        assert shown.bridges.shell.setSection("overview")
        shown.wait_until(
            lambda: bool(screen.find("overviewScreen").property("visible")),
            "the overview",
        )
        shown.wait_until(
            lambda: not shown.bridges.experiments.loading, "the experiments read"
        )
        shown.settle()
        return screen

    return make


def says(screen: ExperimentsScreen, name: str) -> str:
    return str(screen.one(name).property("text"))


def shown_(screen: ExperimentsScreen, name: str) -> bool:
    return bool(screen.find(name).property("visible"))


def main_text(screen: ExperimentsScreen) -> str:
    return says(screen, "overviewMain")


def focus_card(screen: ExperimentsScreen, name: str) -> None:
    screen.find(name).item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    screen.shown.settle()
    assert screen.shown.focus_name() == name


def on_section(screen: ExperimentsScreen, section: str) -> None:
    screen.shown.wait_until(
        lambda: screen.shown.bridges.shell.section == section, f"the {section} section"
    )


def click(screen: ExperimentsScreen, name: str) -> None:
    screen.shown.click(screen.find(name).item())


# What each card says.


def test_the_cards_of_a_project_in_use(overview: Overview) -> None:
    screen = overview()
    assert main_text(screen) == "Open Transfer curve"
    header = screen.find("overviewHeader")
    assert str(header.property("subtitle")).startswith("Project · 1 run · last ")
    bench = says(screen, "benchState")
    assert bench.startswith("Ready")
    assert len(screen.items("benchInstrument")) >= 1
    assert len(screen.items("benchRole")) == 2  # gate and drain
    assert says(screen, "experimentName") == TRANSFER
    assert says(screen, "experimentState") == "Ready"
    chips = [str(h.property("modelData")) for h in screen.items("experimentChip")]
    assert any("sample chip 4" in chip for chip in chips)
    assert any("Drain voltage" in chip for chip in chips)
    assert "experiment" in says(screen, "experimentsCount")
    assert says(screen, "runsState") == "Nothing running · queue empty"
    assert len(screen.items("latestRun")) == 1
    assert shown_(screen, "runAgain") and shown_(screen, "openRuns")
    assert not shown_(screen, "benchStep") and not shown_(screen, "showRun")
    for card in CARDS:  # a card in use has no step number and is not dimmed
        assert screen.find(card).property("number") == 0
        assert screen.find(card).property("opacity") == 1


def test_each_card_has_its_help_sentence_under_it_side_by_side(
    overview: Overview,
) -> None:
    screen = overview()
    assert len(screen.items("overviewHelp")) == 3
    assert not any(h.property("visible") for h in screen.items("cardHelp"))


@pytest.mark.parametrize(
    ("button", "section"),
    [("benchOpen", "bench"), ("chooseExperiment", "experiments"), ("openRuns", "runs")],
)
def test_the_buttons_of_the_cards_open_their_section(
    overview: Overview, button: str, section: str
) -> None:
    screen = overview()
    click(screen, button)
    on_section(screen, section)


@pytest.mark.parametrize(
    ("card", "section"),
    [("benchCard", "bench"), ("runsCard", "runs")],
)
def test_enter_on_a_card_does_its_action(
    overview: Overview, card: str, section: str
) -> None:
    screen = overview()
    focus_card(screen, card)
    screen.key(Qt.Key.Key_Return)
    on_section(screen, section)


def test_enter_on_the_experiments_card_runs_it_again(overview: Overview) -> None:
    screen = overview(real_open=True)
    focus_card(screen, "experimentsCard")
    screen.key(Qt.Key.Key_Return)
    screen.shown.wait_until(
        lambda: screen.shown.bridges.run.experiment.get("ref") == screen.offers[0].ref,
        "the experiment's page",
    )


# The header's next step.


def test_the_header_names_the_next_step(overview: Overview) -> None:
    new = overview(last="", bench="empty")
    assert main_text(new) == "Set up the bench"
    assert new.find("overviewMain").property("variant") == "accent"


def test_a_bench_set_and_no_run_asks_for_an_experiment(overview: Overview) -> None:
    screen = overview(last="")
    assert main_text(screen) == "Choose experiment"
    click(screen, "overviewMain")
    on_section(screen, "experiments")


def test_the_header_s_main_action_sets_up_the_bench(overview: Overview) -> None:
    screen = overview(last="", bench="empty")
    click(screen, "overviewMain")
    on_section(screen, "bench")


def test_the_main_action_follows_a_run_going(experiments_screen: Make) -> None:
    found = open_run(experiments_screen, "running")
    screen = found.screen
    assert screen.shown.bridges.shell.setSection("overview")
    screen.shown.wait_until(lambda: main_text(screen) == "Show the run", "the step")
    assert says(screen, "runsState").startswith("Running")
    assert shown_(screen, "showRun")
    click(screen, "showRun")
    on_section(screen, "experiments")


# The checklist of a new project.


def test_a_new_project_is_a_checklist_with_its_first_step_ringed(
    overview: Overview,
) -> None:
    screen = overview(last="", bench="empty")
    assert [screen.find(card).property("number") for card in CARDS] == [1, 2, 3]
    assert [bool(screen.find(card).property("ringed")) for card in CARDS] == [
        True,
        False,
        False,
    ]
    assert [bool(screen.find(card).property("dimmed")) for card in CARDS] == [
        False,
        True,
        True,
    ]
    assert str(screen.find("overviewHeader").property("subtitle")).startswith(
        "Project · new"
    )
    assert shown_(screen, "benchStep") and shown_(screen, "runsPlaceholder")
    assert not screen.items("latestRun") and not screen.items("benchInstrument")
    assert screen.find("benchCard").property("title") == "Set up the bench"
    # dimmed does not mean off: the other steps still work
    click(screen, "chooseExperiment")
    on_section(screen, "experiments")


def test_a_bench_set_moves_the_ring_to_the_experiment(overview: Overview) -> None:
    screen = overview(last="")
    assert [screen.find(card).property("number") for card in CARDS] == [0, 2, 3]
    assert [bool(screen.find(card).property("ringed")) for card in CARDS] == [
        False,
        True,
        False,
    ]
    assert screen.find("benchCard").property("title") == "Bench"
    assert says(screen, "benchState").startswith("Ready")  # the bench card is live
    assert len(screen.items("benchRole")) == 2
    assert not bool(screen.find("experimentsCard").property("dimmed"))
    assert bool(screen.find("runsCard").property("dimmed"))


def test_the_first_run_ends_the_checklist(overview: Overview) -> None:
    screen = overview()  # one run in the project
    assert [screen.find(card).property("number") for card in CARDS] == [0, 0, 0]
    assert not any(screen.find(card).property("ringed") for card in CARDS[:1])
    assert not shown_(screen, "runsPlaceholder")


def test_a_run_ending_leaves_the_checklist_without_a_reload(
    experiments_screen: Make,
) -> None:
    """The run of the fake ends and writes its folder: Runs counts it, the Overview is no checklist."""
    found = open_run(experiments_screen, "running", last="")
    screen = found.screen
    shown = screen.shown
    assert shown.bridges.shell.setSection("overview")
    shown.wait_until(
        lambda: bool(screen.find("overviewScreen").property("visible")), "the overview"
    )
    assert shown.bridges.runs.runCount == 0
    assert main_text(screen) == "Show the run"
    data_folder = shown.context.data_folder
    user = data_folder.users()[0]
    quick_run(data_folder.project_folder(user, "g") / "run1", experiment=TRANSFER)
    from tests.experiment_page_support import go

    go(found, "done")
    shown.wait_until(lambda: shown.bridges.runs.runCount == 1, "the run counted")
    shown.wait_until(lambda: not shown.bridges.run.busy, "the run over")
    shown.settle()
    assert not shown_(screen, "runsPlaceholder")
    assert not shown_(screen, "benchStep")
    assert screen.find("benchCard").property("number") == 0
    assert len(screen.items("latestRun")) == 1


def test_a_long_run_name_loses_its_middle_not_its_end(overview: Overview) -> None:
    """Runs of one experiment share the start of their names: the end tells them apart."""
    screen = overview()
    shown = screen.shown
    data_folder = shown.context.data_folder
    user = data_folder.users()[0]
    name = "Tensione di soglia, campione chip 4, giornata di misura 12 · ripetizione 3"
    quick_run(
        data_folder.project_folder(user, "g") / "run2", experiment=TRANSFER, name=name
    )
    shown.bridges.runs.reload()
    shown.wait_until(lambda: shown.bridges.runs.runCount == 2, "the run counted")
    shown.wait_until(
        lambda: any(h.property("text") == name for h in screen.items("latestRunName")),
        "the long name listed",
    )
    label = next(h for h in screen.items("latestRunName") if h.property("text") == name)
    item = label.item()
    # The enum itself does not cross to Python: ask QML (Text.ElideMiddle is 2).
    middle = QQmlExpression(QQmlEngine.contextForObject(item), item, "elide === 2")
    assert middle.evaluate()[0] is True
    assert label.property("truncated")


# Use these parameters.


def test_run_again_opens_the_page_with_the_focus_on_start(overview: Overview) -> None:
    screen = overview(real_open=True)
    click(screen, "runAgain")
    shown = screen.shown
    shown.wait_until(lambda: page(screen).shows(), "the experiment's page")
    on_section(screen, "experiments")
    shown.wait_until(lambda: shown.focus_name() == "startButton", "Start in focus")
    assert shown.bridges.run.experiment.get("ref") == screen.offers[0].ref
    # one more Enter would run it: nothing has started
    assert not [c for c in screen.seams.controls[-1].calls if c[0] == "start"]
    assert not shown.bridges.run.busy


def test_the_header_s_main_action_is_run_again(overview: Overview) -> None:
    screen = overview(real_open=True)
    click(screen, "overviewMain")
    screen.shown.wait_until(
        lambda: screen.shown.focus_name() == "startButton", "Start in focus"
    )
    assert not screen.shown.bridges.run.busy


# NOT safe.


def test_not_safe_offers_the_zero_and_zero_is_called(overview: Overview) -> None:
    screen = overview(bench="back")
    assert shown_(screen, "benchZero")
    assert says(screen, "benchZero") == "All outputs to 0 V"
    assert says(screen, "benchState") != "Ready · limits set"
    click(screen, "benchZero")
    until(lambda: ("zero",) in screen.live.calls, what="the zero started")


def test_enter_on_the_bench_card_zeroes_when_not_safe(overview: Overview) -> None:
    screen = overview(bench="back")
    focus_card(screen, "benchCard")
    screen.key(Qt.Key.Key_Return)
    until(lambda: ("zero",) in screen.live.calls, what="the zero started")
    assert screen.shown.bridges.shell.section == "overview"


def test_a_safe_bench_has_no_zero_button(overview: Overview) -> None:
    screen = overview()
    assert not shown_(screen, "benchZero")


# Stacked or side by side.


def test_wide_the_cards_stand_side_by_side(overview: Overview) -> None:
    screen = overview(size=(1120, 720))
    assert not screen.find("overviewScreen").property("stacked")
    assert screen.find("overviewCards").property("columns") == 5
    cards = [screen.find(card).item() for card in CARDS]
    assert len({round(c.y()) for c in cards}) == 1
    assert len({round(c.height()) for c in cards}) == 1  # equal height
    assert cards[0].x() < cards[1].x() < cards[2].x()
    arrows = [h.item() for h in screen.items("overviewArrow")]
    assert len(arrows) == 2
    for arrow, left, right in zip(arrows, cards, cards[1:]):
        gap = (left.x() + left.width(), right.x())
        assert arrow.property("name") == "arrow-right"
        assert gap[0] <= arrow.x() and arrow.x() + arrow.width() <= gap[1]
        assert abs(arrow.y() + arrow.height() / 2 - (left.y() + left.height() / 2)) <= 1
    assert len(screen.items("overviewHelp")) == 3


def test_narrow_the_cards_stack_and_the_page_scrolls(overview: Overview) -> None:
    screen = overview(size=(960, 600))
    assert screen.find("overviewScreen").property("stacked")
    assert screen.find("overviewCards").property("columns") == 1
    cards = [screen.find(card).item() for card in CARDS]
    assert cards[0].y() < cards[1].y() < cards[2].y()
    assert len({round(c.x()) for c in cards}) == 1
    arrows = [h.item() for h in screen.items("overviewArrow")]
    assert [a.property("name") for a in arrows] == ["arrow-down", "arrow-down"]
    # each card carries its help sentence, none stands under it
    assert not screen.items("overviewHelp")
    assert len([h for h in screen.items("cardHelp")]) == 3
    scroller = screen.find("overviewScroller")
    assert scroller.property("contentHeight") > scroller.property("height")


def test_the_stacked_page_follows_the_focus(overview: Overview) -> None:
    screen = overview(size=(960, 600))
    scroller = screen.find("overviewScroller")
    focus_card(screen, "runsCard")
    screen.shown.wait_until(
        lambda: scroller.property("contentY") > 0, "the page scrolled to the card"
    )
    card = screen.find("runsCard").item()
    top = card.mapToItem(scroller.item().property("contentItem"), 0, 0).y()
    assert scroller.property("contentY") <= top  # its top is in view
    assert (
        top + card.height()
        <= scroller.property("contentY") + scroller.property("height") + 1
    )


# Keys between cards.


def test_left_and_right_move_between_the_cards_side_by_side(
    overview: Overview,
) -> None:
    screen = overview(size=(1120, 720))
    focus_card(screen, "benchCard")
    for key, want in [
        (Qt.Key.Key_Right, "experimentsCard"),
        (Qt.Key.Key_Right, "runsCard"),
        (Qt.Key.Key_Right, "runsCard"),  # no card after the last
        (Qt.Key.Key_Left, "experimentsCard"),
        (Qt.Key.Key_Left, "benchCard"),
    ]:
        screen.key(key)
        assert screen.shown.focus_name() == want
    screen.key(Qt.Key.Key_Down)  # up and down mean nothing side by side
    assert screen.shown.focus_name() == "benchCard"


def test_left_of_the_first_card_goes_to_the_side_bar(overview: Overview) -> None:
    screen = overview(size=(1120, 720))
    focus_card(screen, "benchCard")
    screen.key(Qt.Key.Key_Left)
    assert "overviewScreen" not in screen.shown.focus_names()


def test_up_and_down_move_between_the_stacked_cards(overview: Overview) -> None:
    screen = overview(size=(960, 600))
    focus_card(screen, "benchCard")
    for key, want in [
        (Qt.Key.Key_Down, "experimentsCard"),
        (Qt.Key.Key_Down, "runsCard"),
        (Qt.Key.Key_Up, "experimentsCard"),
    ]:
        screen.key(key)
        assert screen.shown.focus_name() == want
    screen.key(Qt.Key.Key_Right)  # left and right mean nothing stacked
    assert screen.shown.focus_name() == "experimentsCard"


def test_the_hints_follow_the_card_in_focus(overview: Overview) -> None:
    screen = overview()
    focus_card(screen, "runsCard")
    labels = [
        str(h["label"])
        for h in screen.find("overviewScreen").property("hints").toVariant()
    ]
    assert labels == ["projects", "Open runs", "sections", "cards"]


def test_the_runs_card_says_paused_while_the_run_is_held(
    experiments_screen: Make,
) -> None:
    found = open_run(experiments_screen, "paused")
    screen = found.screen
    assert screen.shown.bridges.shell.setSection("overview")
    screen.shown.wait_until(
        lambda: says(screen, "runsState").startswith("Paused: "), "paused"
    )
    assert "S12" in says(screen, "runsState")
    screen.shown.bridges.language.setLanguage("it")
    screen.shown.wait_until(
        lambda: says(screen, "runsState").startswith("In pausa: "), "Italian"
    )
