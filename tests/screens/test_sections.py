"""The sections of a project (M6 step 7b): the side bar, keys 1/2/3, the finder, Esc, the banner on every section."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tests.harness.bench import Make as BenchMake
from tests.harness.screen import accessible
from tests.harness.bench import ready
from tests.harness.screen import ctrl_cap
from tests.harness.runs import Make, RunsScreen, write_runs

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
)

SCREENS = {
    "bench": "shell.bench",
    "experiments": "shell.experiments",
    "runs": "shell.runsScreen",
}
ROWS = {
    "bench": "shell.nav.benchRow",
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
    screen = runs_screen(lambda project: write_runs(project, 2), section="bench")
    assert [screen.visible(row).property("title") for row in ROWS.values()] == [
        "Bench",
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
    # the frame draws the three entries as small rows
    assert [screen.visible(row).property("small") for row in ROWS.values()] == [
        True
    ] * 3
    assert selected_rows(screen) == ["bench"]
    assert shown_screens(screen) == ["bench"]
    assert (
        screen.visible("shell.nav.sectionsLabel").property("text") == "In this project"
    )


def test_the_keys_one_two_three_switch_the_section(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="bench")
    for key, name in (
        (Qt.Key.Key_2, "experiments"),
        (Qt.Key.Key_3, "runs"),
        (Qt.Key.Key_1, "bench"),
    ):
        screen.key(key)
        screen.wait(lambda: screen.section() == name, f"section {name}")
        screen.wait(lambda: shown_screens(screen) == [name], f"{name} on screen")
        assert selected_rows(screen) == [name]


def test_a_section_key_typed_into_a_field_is_text(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 3))
    screen.key(Qt.Key.Key_F3)
    assert screen.has_focus("shell.runsScreen.findField.field")
    screen.shown.type("2")
    assert screen.section() == "runs"
    assert screen.runs.filter == "2"


@pytest.mark.parametrize(
    ("key", "name"), [(Qt.Key.Key_1, "bench"), (Qt.Key.Key_2, "experiments")]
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


def test_the_finder_shows_the_ctrl_form_as_the_key_of_a_go_to_command(
    runs_screen: Make,
) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="bench")
    screen.ctrl(Qt.Key.Key_F)
    screen.open_at("shell.finder")
    screen.shown.type("go to")
    screen.wait(
        lambda: len(screen.handle("shell.finder").property("results").toVariant()) >= 3,
        "the three commands",
    )
    shown = {
        r["title"]: r["trailing"]
        for r in screen.handle("shell.finder").property("results").toVariant()
    }
    assert shown["Go to the bench"] == ctrl_cap("1")
    assert shown["Go to experiments"] == ctrl_cap("2")
    assert shown["Go to runs"] == ctrl_cap("3")


def test_the_finder_goes_to_a_section_of_the_project(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="bench")
    for query, name in (
        ("go to runs", "runs"),
        ("go to experiments", "experiments"),
        ("go to the bench", "bench"),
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


def test_the_experiments_section_shows_the_list_of_experiments(
    runs_screen: Make,
) -> None:
    # (the app's own plugins folder is read here: what is in it is not this test's business)
    screen = runs_screen(section="experiments")
    screen.wait(
        lambda: (
            any(
                card.exists() and card.shown()
                for card in screen.handle("shell.experiments.grid.cards").all()
            )
            or screen.present("shell.experiments.emptyState")
        ),
        "the list or its empty state",
    )
    assert screen.visible("shell.experiments.header").property("title") == "Experiments"
    assert accessible(screen.visible("shell.experiments.header"), "Name") != ""


@pytest.mark.parametrize("section", ["runs", "experiments"])
def test_esc_on_the_first_screen_of_a_section_goes_to_the_overview_and_leaves(
    runs_screen: Make, section: str
) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section=section)
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.section() == "overview", "the overview")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.shown.bridges.shell.project == "", "left the project")


def test_the_status_line_hints_follow_the_section(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 2), section="bench")
    bench = [
        h["label"]
        for h in screen.handle("shell.statusLine").property("hints").toVariant()
    ]
    screen.key(Qt.Key.Key_3)
    screen.wait(lambda: screen.section() == "runs", "runs")

    def hints() -> list[str]:
        return [
            h["label"]
            for h in screen.handle("shell.statusLine").property("hints").toVariant()
        ]

    # the list's hints come once the runs are read (they are filter and sections before)
    screen.wait(lambda: "open" in hints(), "the list's hints")
    runs = hints()
    assert bench != runs
    assert "open" in runs and "filter" in runs


def test_the_not_safe_banner_stays_on_every_section(bench_screen: BenchMake) -> None:
    screen = ready(bench_screen, bench_fake.not_safe_view())
    assert screen.present("shell.notSafeBanner") == []  # the bench shows its own
    assert screen.present("shell.bench.banners.notSafeMessage")
    for key, name in ((Qt.Key.Key_3, "runs"), (Qt.Key.Key_2, "experiments")):
        screen.key(key)
        screen.wait(lambda: screen.shown.bridges.shell.section == name, name)
        screen.wait(
            lambda: len(screen.present("shell.notSafeBanner")) == 1, "the banner"
        )
        assert screen.present("shell.bench.banners.notSafeMessage") == []
        assert "smu1" in screen.visible("shell.notSafeBanner").property("text")
        assert (
            screen.visible("shell.notSafeBanner.actionButton").property("text")
            == "Try again"
        )
    screen.key(Qt.Key.Key_1)
    screen.wait(
        lambda: screen.present("shell.bench.banners.notSafeMessage"),
        "the bench banner again",
    )
    assert screen.present("shell.notSafeBanner") == []
