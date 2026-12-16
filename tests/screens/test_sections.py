"""The sections of a project (M6 step 7b): the side bar, keys 1/2/3, the finder, Esc, the banner on every section."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from tools.fakes import instruments as instruments_fake
from tests.harness.instruments import Make as InstrumentsMake
from tests.harness.instruments import ready
from tests.harness.runs import Make, RunsScreen, write_runs

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
)

SCREENS = {
    "instruments": "shell.instruments",
    "experiments": "shell.experiments",
    "runs": "shell.runsScreen",
}
ROWS = {
    "instruments": "shell.nav.instrumentsRow",
    "experiments": "shell.nav.experimentsRow",
    "runs": "shell.nav.runsRow",
}


def shown_screens(screen: RunsScreen) -> list[str]:
    return [
        name
        for name, item in SCREENS.items()
        if screen.handle(item).property("visible")
    ]


def selected_rows(screen: RunsScreen) -> list[str]:
    return [
        name for name, row in ROWS.items() if screen.visible(row).property("selected")
    ]


def test_the_side_bar_of_a_project_lists_the_three_sections(
    runs_screen: Make,
) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="instruments")
    assert [screen.visible(row).property("title") for row in ROWS.values()] == [
        "Instruments",
        "Experiments",
        "Runs",
    ]
    assert [
        list(screen.visible(row).property("keys").toVariant()) for row in ROWS.values()
    ] == [
        ["1"],
        ["2"],
        ["3"],
    ]
    # the frame draws the three entries with their icons (full rows, not small ones), not numbered circles
    assert [screen.visible(row).property("iconName") for row in ROWS.values()] == [
        "cable",
        "flask-conical",
        "list",
    ]
    assert selected_rows(screen) == ["instruments"]
    assert shown_screens(screen) == ["instruments"]
    assert (
        screen.visible("shell.nav.sectionsLabel").property("text") == "In this project"
    )


def test_the_keys_one_two_three_switch_the_section(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="instruments")
    for key, name in (
        (Qt.Key.Key_2, "experiments"),
        (Qt.Key.Key_3, "runs"),
        (Qt.Key.Key_1, "instruments"),
    ):
        screen.key(key)
        screen.wait(lambda: screen.section() == name, f"section {name}")
        screen.wait(lambda: shown_screens(screen) == [name], f"{name} on screen")
        assert selected_rows(screen) == [name]


@pytest.mark.parametrize(
    ("key", "name"), [(Qt.Key.Key_1, "instruments"), (Qt.Key.Key_2, "experiments")]
)
def test_ctrl_and_a_digit_change_the_section_from_a_text_field(
    runs_screen: Make, key: Qt.Key, name: str
) -> None:
    screen = runs_screen(lambda project: write_runs(project, 3))
    screen.key(Qt.Key.Key_F3)
    assert screen.has_focus("shell.runsScreen.findField.field")
    screen.ctrl(key)
    screen.wait(lambda: screen.section() == name, f"section {name}")
    assert screen.runs.filter == ""


def test_the_finder_goes_to_a_section_of_the_project(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="instruments")
    for query, name in (
        ("go to runs", "runs"),
        ("go to experiments", "experiments"),
        ("go to the instruments", "instruments"),
    ):
        screen.ctrl(Qt.Key.Key_F)
        screen.open_at("shell.finder")
        screen.shown.type(query)
        screen.wait(
            lambda: any(
                r["kind"] == "command"
                for r in screen.handle("shell.finder").property("results").toVariant()
            ),
            "the command",
        )
        screen.key(Qt.Key.Key_Return)
        screen.wait(lambda: screen.section() == name, f"went to {name}")
        screen.wait(lambda: shown_screens(screen) == [name], f"{name} on screen")


@pytest.mark.parametrize("section", ["runs", "experiments"])
def test_esc_on_the_first_screen_of_a_section_goes_to_the_overview_and_leaves(
    runs_screen: Make, section: str
) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section=section)
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.section() == "overview", "the overview")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.shown.bridges.shell.project == "", "left the project")


def test_the_not_safe_banner_stays_on_every_section(
    instruments_screen: InstrumentsMake,
) -> None:
    screen = ready(instruments_screen, instruments_fake.not_safe_view())
    assert screen.present("shell.notSafeBanner") == []  # the instruments show its own
    assert screen.present("shell.instruments.banners.notSafeMessage")
    for key, name in ((Qt.Key.Key_3, "runs"), (Qt.Key.Key_2, "experiments")):
        screen.key(key)
        screen.wait(lambda: screen.shown.bridges.shell.section == name, name)
        screen.wait(
            lambda: len(screen.present("shell.notSafeBanner")) == 1, "the banner"
        )
        assert screen.present("shell.instruments.banners.notSafeMessage") == []
        assert "smu1" in screen.visible("shell.notSafeBanner").property("text")
        assert (
            screen.visible("shell.notSafeBanner.actionButton").property("text")
            == "Try again"
        )
    screen.key(Qt.Key.Key_1)
    screen.wait(
        lambda: screen.present("shell.instruments.banners.notSafeMessage"),
        "the instruments banner again",
    )
    assert screen.present("shell.notSafeBanner") == []
