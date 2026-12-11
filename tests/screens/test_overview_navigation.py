"""The way into and out of the project overview (M6.5, O1 and O5): a project opens on it, Esc and the
side bar's last row go back to it from each section, a second Esc leaves the project, the crumb of the
project links to it, 1/2/3 leave it, the finder names it and its Tab loop closes. Off-screen, real window."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tests.conftest import ShownApp
from tests.screens.test_moving_around import HEADERS, alice
from tests.screens.test_screens import cards, ctrl, keys, open_state, wait_project

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]
SECTIONS = ["bench", "experiments", "runs"]
SCREENS = {
    "overview": "overviewScreen",
    "bench": "benchScreen",
    "experiments": "experimentsScreen",
    "runs": "runsScreen",
}
ROWS = ["benchRow", "experimentsRow", "runsRow"]
CARDS = ["benchCard", "experimentsCard", "runsCard"]


def opened(start_app: Start, tmp_path: Path) -> ShownApp:
    """Alice, inside her first project, on its overview."""
    app = alice(start_app, tmp_path)
    app.click(cards(app)[0])
    wait_project(app, "Curves")
    wait_on(app, "overview")
    app.wait_until(
        lambda: "2 runs" in app.find("overviewHeader").property("subtitle"),
        "the runs counted",
    )
    return app


def visible(app: ShownApp, name: str) -> bool:
    return bool(app.find(SCREENS[name]).property("visible"))


def wait_on(app: ShownApp, section: str) -> None:
    app.wait_until(lambda: app.bridges.shell.section == section, f"section {section}")
    app.wait_until(lambda: visible(app, section), f"the {section} screen")


def go_to(app: ShownApp, section: str) -> None:
    Key = keys()[0]
    app.key({"bench": Key.Key_1, "experiments": Key.Key_2, "runs": Key.Key_3}[section])
    wait_on(app, section)


def selected_rows(app: ShownApp) -> list[str]:
    return [row for row in ROWS if app.find(row).property("selected")]


def leave(app: ShownApp) -> None:
    app.wait_until(lambda: app.bridges.shell.project == "", "out of the project")


def test_a_project_opens_on_its_overview(start_app: Start, tmp_path: Path) -> None:
    app = opened(start_app, tmp_path)
    assert [name for name in SCREENS if visible(app, name)] == ["overview"]
    header = app.find("overviewHeader")
    assert header.property("crumbs").toVariant() == ["Alice"]
    assert header.property("title") == app.bridges.shell.project == "Curves"
    assert header.property("subtitle").startswith("Project · 2 runs · last ")
    assert app.find("overviewCards") is not None
    assert selected_rows(app) == []
    assert app.find("backRow").property("title") == "All projects"


@pytest.mark.parametrize("section", SECTIONS)
def test_esc_goes_back_to_the_overview_and_again_to_the_projects(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = opened(start_app, tmp_path)
    go_to(app, section)
    app.key(keys()[0].Key_Escape)
    wait_on(app, "overview")
    assert app.bridges.shell.project == "Curves"
    app.key(keys()[0].Key_Escape)  # leaves through the bench's own way out
    leave(app)


@pytest.mark.parametrize("section", SECTIONS)
def test_alt_left_goes_back_to_the_overview(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = opened(start_app, tmp_path)
    go_to(app, section)
    Key, Modifier = keys()
    app.key(Key.Key_Left, Modifier.AltModifier)
    wait_on(app, "overview")


@pytest.mark.parametrize("section", SECTIONS)
def test_the_last_row_of_the_side_bar_reads_overview_in_a_section(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = opened(start_app, tmp_path)
    go_to(app, section)
    row = app.find("backRow")
    assert row.property("title") == "Overview"
    assert list(row.property("keys").toVariant()) == ["Esc"]
    app.click(row)
    wait_on(app, "overview")
    assert app.bridges.shell.project == "Curves"
    assert selected_rows(app) == []
    row = app.find("backRow")
    assert row.property("title") == "All projects"
    app.click(row)
    leave(app)


@pytest.mark.parametrize("section", SECTIONS)
def test_the_crumb_of_the_project_links_to_the_overview(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = opened(start_app, tmp_path)
    go_to(app, section)
    crumb = app.find(f"{HEADERS[section]}Crumb1")
    assert crumb.property("activeFocusOnTab") is True
    app.click(crumb)
    wait_on(app, "overview")


def test_the_user_crumb_of_the_overview_leaves_the_project(
    start_app: Start, tmp_path: Path
) -> None:
    app = opened(start_app, tmp_path)
    link = app.find("overviewHeaderCrumb0")
    assert link.property("activeFocusOnTab") is True
    app.click(link)
    leave(app)
    assert app.bridges.shell.user == "Alice"


def test_the_keys_one_two_three_leave_the_overview(
    start_app: Start, tmp_path: Path
) -> None:
    app = opened(start_app, tmp_path)
    for section in ("experiments", "bench", "runs"):
        go_to(app, section)
        assert selected_rows(app) == [f"{section}Row"]
        app.key(keys()[0].Key_Escape)
        wait_on(app, "overview")


def test_the_overview_hints_name_esc_and_the_sections(
    start_app: Start, tmp_path: Path
) -> None:
    app = opened(start_app, tmp_path)
    hints = app.find("statusLine").property("hints").toVariant()
    # the focus is on the card of the next step: the cards' keys come with it
    assert {tuple(h["keys"]): h["label"] for h in hints} == {
        ("Esc",): "projects",
        ("←", "→"): "cards",
        ("↵",): "Open bench",
        ("1", "2", "3"): "sections",
    }
    go_to(app, "bench")
    hints = app.find("statusLine").property("hints").toVariant()
    assert {h["label"] for h in hints if h["keys"] == ["Esc"]} == {"overview"}


def test_the_finder_goes_to_the_overview(start_app: Start, tmp_path: Path) -> None:
    app = opened(start_app, tmp_path)
    go_to(app, "runs")
    ctrl(app, keys()[0].Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    app.type("overview")
    results = lambda: app.find("finder").property("results").toVariant()  # noqa: E731
    app.wait_until(
        lambda: [r["title"] for r in results()] == ["Go to the overview"],
        "the command",
    )
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: not open_state(app, "finder"), "the finder closes")
    wait_on(app, "overview")


def test_the_tab_loop_of_the_overview_closes(start_app: Start, tmp_path: Path) -> None:
    app = opened(start_app, tmp_path)
    app.wait_until(lambda: app.focus_item() is not None, "a focus")
    app.wait_until(lambda: app.focus_names()[0] in CARDS, "the focus on a card")
    app.settle()
    first: tuple[Any, ...] = tuple(app.focus_names())
    seen = [first]
    for _ in range(40):
        app.tab()
        assert app.focus_item() is not None, f"no focus after {len(seen)} Tabs"
        names = tuple(app.focus_names())
        if names == first:
            break
        seen.append(names)
    else:
        pytest.fail(f"the Tab loop did not close: {seen}")
    flat = [names[0] for names in seen]
    assert flat == [
        "benchCard",
        "benchOpen",
        "experimentsCard",
        "chooseExperiment",
        "runsCard",
        "openRuns",
        "settingsRow",
        "helpRow",
        "languageSwitch",
        "schemeSwitch",
        "userProjectCard",
        "backRow",
        "benchRow",
        "experimentsRow",
        "runsRow",
        "overviewHeaderCrumb0",
        "overviewMain",
    ]


@pytest.mark.parametrize("section", SECTIONS)
def test_tab_goes_from_the_user_crumb_to_the_project_crumb_and_back(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = opened(start_app, tmp_path)
    go_to(app, section)
    first, second = f"{HEADERS[section]}Crumb0", f"{HEADERS[section]}Crumb1"
    app.find(first).forceActiveFocus(Qt.FocusReason.TabFocusReason)
    app.wait_until(lambda: app.focus_name() == first, "the user crumb")
    app.tab()
    assert app.focus_name() == second
    app.key(Qt.Key.Key_Backtab)
    assert app.focus_name() == first
