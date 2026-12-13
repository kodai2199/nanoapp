"""The Runs screen's tidying (M6.1 step 4): scope switch, Project column, selection by mouse and keys, the
row menu's states, the Edit details sheet and the Move sheet, by real QML windows and QTest events.

The app's Ctrl is the Command key on macOS (K3): the tests send Qt's `ControlModifier`, which QTest maps
the same way, so one test serves both."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QPointF, Qt
from PySide6.QtTest import QTest

from nanoapp.bridges.base import said as bridge_said
from nanoapp_core.problems import Problem
from nanoapp_core.store import read_json
from tests.bridges_support import until
from tests.harness.items import checked
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen import cell, header_words, scene_x

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NOTES = "first line\nsecond line"
# every fact a refusal of the edit or the move can carry
FACTS = {
    "name": "Wafer",
    "path": "/p",
    "reason": "the disk said no",
    "detail": "the disk said no",
    "value": "zz",
    "found": 99,
}


def world(project: Path) -> None:
    """Five runs here (r0 oldest, S1 to S5), one in MoS2 (the newest), and an empty project."""
    for n in range(5):
        quick_run(
            project / f"r{n}",
            started=stamp(n * 5),
            name=f"S{n + 1}",
            sample=f"chip {n + 1}",
            notes=NOTES if n == 3 else "",
        )
    other = project.parent / "MoS2"
    other.mkdir()
    quick_run(other / "m1", started=stamp(40), name="S9", sample="chip 9")
    (project.parent / "Wafer").mkdir()


def with_long_project(project: Path) -> None:
    world(project)
    long = project.parent / "Graphene FETs, the 2026 batch of wafers"
    long.mkdir()
    quick_run(long / "l1", started=stamp(45), name="S10")


def names(screen: RunsScreen) -> list[str]:
    return [row["name"] for row in screen.rows()]


def selected(screen: RunsScreen) -> list[str]:
    """The names of the selected runs, in the order shown."""
    return [
        row["name"]
        for row in screen.rows()
        if row["folder"] in list(screen.runs.selection)
    ]


def drawn_selected(screen: RunsScreen) -> list[str]:
    """The names of the rows drawn as selected."""
    return [
        str(row.property("runName"))
        for row in screen.row_items()
        if row.property("selected")
    ]


def move_choices(screen: RunsScreen) -> list[str]:
    """The names the move sheet lists, as they are drawn."""
    rows = screen.handle("moveSheet.list").all()
    named = [row.part("content.nameLabel") for row in rows]
    return [str(n.property("text")) for n in named if n.shown()]


def go_all(screen: RunsScreen) -> None:
    """The scope switch, by mouse: its right half."""
    screen.shown.click_at(screen.visible("scopeSwitch"), across=0.75)
    screen.wait(lambda: screen.runs.scope == "all", "the scope")
    screen.settle_list()
    screen.wait(lambda: len(screen.runs.rows) == 6, "every run of the user")


def click_row(screen: RunsScreen, index: int, modifiers: Any = None) -> None:
    """A click on the row at `index`, with the keys held, left of the 'more' button."""
    screen.shown.window.grabWindow()
    row = checked(screen.row_items()[index].item(), "a row")
    point = row.mapToScene(QPointF(row.width() * 0.3, row.height() / 2)).toPoint()
    QTest.mouseClick(
        screen.shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier if modifiers is None else modifiers,
        point,
    )
    screen.shown.settle()


def press(
    screen: RunsScreen, key: Qt.Key, modifier: Any = None, times: int = 1
) -> None:
    for _ in range(times):
        screen.key(key, modifier)


def open_menu(screen: RunsScreen) -> None:
    screen.wait(
        lambda: not screen.handle("rowMenu").property("visible"), "the last menu gone"
    )
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_Menu)
    screen.wait(lambda: screen.handle("rowMenu").property("opened"), "the menu")


def menu_entries(screen: RunsScreen) -> dict[str, dict]:
    items = screen.handle("rowMenu").property("items").toVariant()
    return {item["id"]: item for item in items if item.get("id")}


def choose(screen: RunsScreen, item_id: str) -> None:
    """Walk the open menu by Down to `item_id`, then Enter."""
    items = screen.handle("rowMenu").property("items").toVariant()
    for _ in range(len(items) + 1):
        index = screen.handle("rowMenu").property("currentIndex")
        if 0 <= index < len(items) and items[index].get("id") == item_id:
            break
        screen.key(Qt.Key.Key_Down)
    else:
        raise AssertionError(f"{item_id} not reached")
    screen.key(Qt.Key.Key_Return)


def sheet_open(screen: RunsScreen, name: str) -> Any:
    sheet = screen.find(name)
    screen.wait(lambda: sheet.property("opened"), f"{name} open")
    return sheet


def sheet_gone(screen: RunsScreen, name: str) -> None:
    screen.wait(lambda: not screen.find(name).property("visible"), f"{name} gone")


# --- scope -----------------------------------------------------------------------------------


def test_the_scope_switch_and_key_a_change_the_list_and_a_field_keeps_its_letter(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    assert names(screen) == ["S5", "S4", "S3", "S2", "S1"]
    go_all(screen)
    assert names(screen)[0] == "S9"  # newest first, across the projects
    assert screen.handle("scopeSwitch").property("currentValue") == "all"
    # A goes back, with no field focused (the switch holds the focus)
    screen.key(Qt.Key.Key_A)
    screen.wait(lambda: screen.runs.scope == "project", "the scope back")
    screen.settle_list()
    screen.wait(lambda: len(screen.runs.rows) == 5, "this project's runs")
    click_row(screen, 0)  # now the list holds the focus
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_A)
    screen.wait(lambda: screen.runs.scope == "all", "the scope again")
    screen.key(Qt.Key.Key_A)
    screen.wait(lambda: screen.runs.scope == "project", "and back")
    # a filter field takes the letter for itself
    screen.key(Qt.Key.Key_F3)
    screen.wait(lambda: screen.focus_name() == "findInput", "the filter")
    screen.key(Qt.Key.Key_A)
    assert screen.runs.filter == "a"
    assert screen.runs.scope == "project"


def test_the_project_column_names_each_runs_project_only_in_all_projects(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    assert [w.property("text") for w in header_words(screen)].count("Project") == 0
    assert all(not row.property("showProject") for row in screen.row_items())
    go_all(screen)
    heads = [str(w.property("text")) for w in header_words(screen)]
    assert "Project" in heads
    shown = {}
    for row in screen.row_items():
        shown[str(row.property("runName"))] = str(
            cell(row.item(), "project").property("text")
        )
    assert shown == {
        "S9": "MoS2",
        "S5": "g",
        "S4": "g",
        "S3": "g",
        "S2": "g",
        "S1": "g",
    }


@pytest.mark.parametrize("width", [960, 1120, 1400])
def test_the_columns_of_all_projects_fit_at_the_three_widths_in_both_languages(
    runs_screen: Make, width: int
) -> None:
    screen = runs_screen(with_long_project)
    window = screen.shown.window
    window.resize(width, 700)
    screen.wait(lambda: window.width() == width, "the size")
    screen.shown.click_at(screen.visible("scopeSwitch"), across=0.75)
    screen.wait(lambda: screen.runs.scope == "all", "the scope")
    screen.wait(lambda: len(screen.runs.rows) == 7, "every run")
    for code in ("en", "it"):
        screen.handle("shell.nav.languageSwitch").activated.emit(code)
        until(
            lambda: screen.shown.bridges.language.snapshot["language"] == code,
            what=code,
        )
        screen.shown.settle()
        window.grabWindow()
        screen.shown.settle()
        # Parameters, the column that gives way first, then Points, may be left out where the others need the room
        words = [word for word in header_words(screen) if word.isVisible()]
        assert len(words) in (7, 8, 9), (width, code)
        if width > 960:
            assert len(words) == 9, (width, code)
        for word in words:
            assert word.property("truncated") is False, (code, word.property("text"))
        # the switch has the room it needs and meets neither the filter nor the window's edge
        switch = checked(screen.visible("scopeSwitch").item(), "the switch")
        find = checked(screen.visible("findField").item(), "the filter")
        assert scene_x(find) + find.width() <= scene_x(switch) + 1, (width, code)
        assert scene_x(switch) + switch.width() <= width, (width, code)
        assert screen.visible("scopeSwitch").property("currentIndex") == 1
        project_head = words[2]
        assert project_head.property("text") in ("Project", "Progetto"), code
        for row in screen.row_items():
            item = checked(row.item(), "a row")
            assert scene_x(item) + item.width() <= width, (width, code)
            project = cell(item, "project")
            assert abs(scene_x(project) - scene_x(project_head)) <= 1, (width, code)
            name = cell(item, "runName")
            assert abs(scene_x(name) - scene_x(words[3])) <= 1, (width, code)
            assert project.width() <= item.width() / 3, (width, code)
            # the columns after it are where the header says
            outcome = cell(item, "outcome")
            assert (
                scene_x(outcome) + outcome.width() <= scene_x(item) + item.width() + 1
            )


# --- selection -------------------------------------------------------------------------------


def test_clicks_select_one_add_or_take_away_and_extend_and_the_header_counts(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    click_row(screen, 1)
    assert selected(screen) == ["S4"]
    assert drawn_selected(screen) == ["S4"]
    assert "selected" not in screen.visible("header").property("subtitle")
    click_row(screen, 3, CTRL)
    assert selected(screen) == ["S4", "S2"]
    assert drawn_selected(screen) == ["S4", "S2"]
    assert screen.visible("header").property("subtitle") == "2 selected"
    click_row(screen, 3, CTRL)  # a second Ctrl+click takes it out
    assert selected(screen) == ["S4"]
    click_row(screen, 0)
    assert selected(screen) == ["S5"]
    click_row(screen, 3, SHIFT)  # from the last click to this row
    assert selected(screen) == ["S5", "S4", "S3", "S2"]
    assert screen.visible("header").property("subtitle") == "4 selected"
    click_row(screen, 1, SHIFT)  # the anchor stays where the click was
    assert selected(screen) == ["S5", "S4"]
    click_row(screen, 2)
    assert selected(screen) == ["S3"]
    marked = [
        bool(row.property("marked")) for row in screen.row_items()
    ]  # one run selected is not a crowd
    assert not any(marked)


def test_the_keys_extend_select_all_and_esc_clears_before_it_goes_back(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    press(screen, Qt.Key.Key_Down, SHIFT, 2)  # from the first row, with none chosen yet
    assert selected(screen) == ["S5", "S4", "S3"]
    assert screen.visible("header").property("subtitle") == "3 selected"
    assert [bool(r.property("marked")) for r in screen.row_items()][:4] == [
        True,
        True,
        True,
        False,
    ]
    press(screen, Qt.Key.Key_Up, SHIFT)
    assert selected(screen) == ["S5", "S4"]
    press(screen, Qt.Key.Key_Down)  # a plain move takes a selection along
    assert selected(screen) == ["S3"]
    screen.key(Qt.Key.Key_A, CTRL)
    assert selected(screen) == ["S5", "S4", "S3", "S2", "S1"]
    assert screen.visible("header").property("subtitle") == "5 selected"
    screen.key(Qt.Key.Key_Escape)
    assert selected(screen) == []
    assert drawn_selected(screen) == ["S3"]  # the cursor row still shows where it is
    assert screen.shown.bridges.shell.section == "runs"  # the first Esc only cleared
    # a filter goes after the selection
    screen.key(Qt.Key.Key_F3)
    screen.shown.type("S")
    screen.wait(lambda: screen.runs.filter == "S", "the filter")
    screen.key(Qt.Key.Key_Return)  # down to the rows
    screen.key(Qt.Key.Key_A, CTRL)
    assert len(selected(screen)) == 5
    screen.key(Qt.Key.Key_Escape)
    assert selected(screen) == [] and screen.runs.filter == "S"
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.runs.filter == "", "the filter cleared")


def test_a_filter_that_hides_a_selected_run_drops_it_from_the_selection(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.key(Qt.Key.Key_A, CTRL)
    assert len(selected(screen)) == 5
    screen.runs.filter = "S4"
    screen.wait(lambda: len(screen.runs.rows) == 1, "one row")
    assert selected(screen) == ["S4"]
    assert "selected" not in screen.visible("header").property("subtitle")


# --- menu ------------------------------------------------------------------------------------


def test_the_menu_acts_on_the_selection_edit_and_open_are_off_with_several_and_trash_takes_all(
    runs_screen: Make, trashed: list[Path]
) -> None:
    screen = runs_screen(world)
    entries = menu_entries_for_one(screen)
    assert entries["open"].get("off") is False and entries["edit"].get("off") is False
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.handle("rowMenu").property("visible"), "closed")
    press(screen, Qt.Key.Key_Down, SHIFT, 2)  # three runs chosen
    open_menu(screen)
    entries = menu_entries(screen)
    assert entries["open"]["off"] is True and entries["open"]["reason"]
    assert entries["edit"]["off"] is True and entries["edit"]["reason"]
    assert entries["move"]["off"] is False and entries["trash"]["off"] is False
    choose(screen, "trash")
    dialog = sheet_open(screen, "trashRunDialog")
    assert "3" in dialog.property("title") and "S" not in dialog.property("title")
    screen.key(Qt.Key.Key_Tab)  # the focus starts on Cancel
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: len(trashed) == 3, "the three moved")
    assert sorted(path.name.split("-", 1)[-1] for path in trashed) == ["r2", "r3", "r4"]
    screen.wait(lambda: names(screen) == ["S2", "S1"], "the list follows")
    assert selected(screen) == []


def menu_entries_for_one(screen: RunsScreen) -> dict[str, dict]:
    open_menu(screen)
    return {
        key: {"off": bool(item.get("off", False)), **item}
        for key, item in menu_entries(screen).items()
    }


def test_the_menu_entries_that_act_on_one_run_are_all_off_with_several_chosen(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    press(screen, Qt.Key.Key_Down, SHIFT, 1)  # two runs chosen
    open_menu(screen)
    entries = menu_entries(screen)
    for key in ("open", "use", "edit", "csv", "feather", "png", "show"):
        assert entries[key].get("off") is True, key
        assert entries[key]["reason"] == entries["open"]["reason"] != "", key
    assert entries["move"].get("off") is not True
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.handle("rowMenu").property("visible"), "closed")
    screen.key(Qt.Key.Key_Escape)  # one run again
    open_menu(screen)
    entries = menu_entries(screen)
    for key in ("open", "use", "edit", "csv", "feather", "png", "show"):
        assert entries[key].get("off") is not True, key


def test_edit_details_from_the_row_menu_does_not_open_the_run(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    opens: list[str] = []
    screen.runs.openedChanged.connect(lambda: opens.append("opened"))
    press(screen, Qt.Key.Key_Down)  # S4
    open_menu(screen)
    choose(screen, "edit")
    sheet_open(screen, "editDetailsSheet")
    assert screen.handle("editSheet.notesField.field").property("text") == NOTES
    assert not screen.is_opened() and opens == []
    screen.key(Qt.Key.Key_Escape)
    sheet_gone(screen, "editDetailsSheet")
    assert not screen.is_opened() and opens == []


def open_button(screen: RunsScreen) -> Any:
    """The Open button of the list's header (the app has other main buttons)."""
    return next(
        item for item in screen.present("mainButton") if item.property("text") == "Open"
    )


def test_f2_enter_and_the_open_button_do_nothing_with_several_chosen(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    opens: list[str] = []
    screen.runs.openedChanged.connect(lambda: opens.append("opened"))
    press(screen, Qt.Key.Key_Down, SHIFT, 1)  # two runs chosen
    assert len(list(screen.runs.selection)) == 2
    assert open_button(screen).property("enabled") is False
    screen.key(Qt.Key.Key_F2)
    screen.key(Qt.Key.Key_Return)
    screen.shown.settle()
    assert not screen.handle("editSheet").property("visible")
    assert not screen.is_opened() and opens == []
    assert len(list(screen.runs.selection)) == 2
    screen.key(Qt.Key.Key_Escape)  # one run again
    assert open_button(screen).property("enabled") is True


def test_del_trashes_exactly_the_selection_and_names_what_goes(
    runs_screen: Make, trashed: list[Path]
) -> None:
    screen = runs_screen(world)
    click_row(screen, 0)
    click_row(screen, 1, CTRL)
    click_row(screen, 2, CTRL)
    click_row(screen, 2, CTRL)  # the cursor row leaves the selection
    assert len(list(screen.runs.selection)) == 2
    rows = screen.rows()
    chosen = {rows[0]["folder"], rows[1]["folder"]}
    assert set(screen.runs.selection) == chosen
    screen.key(Qt.Key.Key_Delete)
    dialog = sheet_open(screen, "trashRunDialog")
    assert set(dialog.property("folders")) == chosen
    assert "2" in dialog.property("title")
    screen.key(Qt.Key.Key_Tab)  # focus starts on Cancel
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: len(trashed) == 2, "the two moved")
    assert sorted(path.name.split("-", 1)[-1] for path in trashed) == ["r3", "r4"]


def test_use_these_values_is_off_for_a_run_of_another_project_not_offered_here(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    go_all(screen)
    click_row(screen, 0)  # the list holds the focus
    here = next(i for i, row in enumerate(screen.rows()) if row["name"] == "S5")
    there = next(i for i, row in enumerate(screen.rows()) if row["name"] == "S9")
    screen.key(Qt.Key.Key_Home)
    press(screen, Qt.Key.Key_Down, None, there)
    open_menu(screen)
    entries = menu_entries(screen)
    assert entries["use"]["off"] is True
    assert entries["use"]["reason"] == "Not in this project"
    assert entries["open"].get("off") is not True
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.handle("rowMenu").property("visible"), "closed")
    screen.key(Qt.Key.Key_Home)
    press(screen, Qt.Key.Key_Down, None, here)
    open_menu(screen)
    assert menu_entries(screen)["use"].get("off") is not True


def test_f2_on_a_run_that_is_going_does_nothing_and_del_and_move_are_refused_first(
    runs_screen: Make,
) -> None:
    def prepare(project: Path) -> None:
        quick_run(
            project / "now", started=stamp(0), state="running", ended=None, name="S0"
        )
        quick_run(project / "old", started=stamp(5), name="S1")

    screen = runs_screen(prepare)
    going = (screen.project / "now").resolve()
    screen.runs._context.active_runs = lambda: {going}
    screen.runs.reload()
    screen.settle_list()
    screen.wait(
        lambda: any(row["outcome"] == "running" for row in screen.rows()), "going"
    )
    index = [row["outcome"] for row in screen.rows()].index("running")
    screen.key(Qt.Key.Key_Home)
    press(screen, Qt.Key.Key_Down, None, index)
    screen.key(Qt.Key.Key_F2)
    screen.shown.settle()
    assert not screen.handle("editSheet").property("visible")
    screen.key(Qt.Key.Key_Delete)
    screen.shown.settle()
    assert not screen.handle("trashDialog").property("visible")
    assert screen.handle("messageBox").property("text") == "A run is going"
    folder = screen.rows()[index]["folder"]
    QMetaObject.invokeMethod(
        screen.handle("").item(),
        "askMove",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", [folder]),
    )
    screen.shown.settle()
    assert not screen.handle("moveSheet").property("visible")


def test_shift_a_does_not_switch_the_scope_only_a_does(runs_screen: Make) -> None:
    screen = runs_screen(world)
    assert screen.runs.scope == "project"
    click_row(screen, 0)  # the list holds the focus
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_A, SHIFT)
    screen.shown.settle()
    assert screen.runs.scope == "project"
    screen.key(Qt.Key.Key_Escape)  # a capital letter is the finder's, not the scope's
    click_row(screen, 0)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_A)
    screen.wait(lambda: screen.runs.scope == "all", "the scope")


def test_a_run_that_is_going_has_edit_move_and_trash_off_with_the_reason(
    runs_screen: Make,
) -> None:
    def prepare(project: Path) -> None:
        quick_run(
            project / "now", started=stamp(0), state="running", ended=None, name="S0"
        )
        quick_run(project / "old", started=stamp(5), name="S1")

    screen = runs_screen(prepare)
    going = (screen.project / "now").resolve()
    screen.runs._context.active_runs = lambda: {going}
    screen.runs.reload()
    screen.settle_list()
    screen.wait(
        lambda: any(row["outcome"] == "running" for row in screen.rows()), "going"
    )
    index = [row["outcome"] for row in screen.rows()].index("running")
    screen.key(Qt.Key.Key_Home)
    press(screen, Qt.Key.Key_Down, None, index)
    open_menu(screen)
    entries = menu_entries(screen)
    for key in ("edit", "move", "trash"):
        assert entries[key]["off"] is True, key
        assert entries[key]["reason"] == "A run is going", key
    assert entries["open"].get("off") is not True
    # an off entry does nothing: Enter on it is never reached by the keys
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.handle("rowMenu").property("visible"), "closed")


# --- edit details ----------------------------------------------------------------------------


def test_f2_opens_the_sheet_with_every_field_and_enter_saves_and_renames_the_folder(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    opens: list[str] = []
    screen.runs.openedChanged.connect(lambda: opens.append("opened"))
    press(screen, Qt.Key.Key_Down)  # S4, the one with two lines of notes
    screen.key(Qt.Key.Key_F2)
    sheet_open(screen, "editDetailsSheet")
    assert not screen.is_opened() and opens == []  # from a row: the run is not opened
    assert screen.handle("editSheet.nameField.field").property("text") == "S4"
    assert screen.handle("editSheet.sampleField.field").property("text") == "chip 4"
    assert (
        screen.handle("editSheet.notesField.field").property("text") == NOTES
    )  # the whole of them
    assert screen.focus_name() == "editNameInput"
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("Annealed")
    screen.key(Qt.Key.Key_Return)
    sheet_gone(screen, "editDetailsSheet")
    screen.wait(lambda: "Annealed" in names(screen), "the new name in the list")
    screen.wait(lambda: not screen.is_opened(), "back on the list")
    row = next(row for row in screen.rows() if row["name"] == "Annealed")
    folder = Path(row["folder"])
    assert folder.is_dir() and not (screen.project / "r3").exists()
    record = read_json(folder / "run.json")
    assert (record["name"], record["sample"], record["notes"]) == (
        "Annealed",
        "chip 4",
        NOTES,
    )
    assert screen.focus_name() == "runTable"


def test_esc_cancels_the_sheet_and_nothing_changes_and_an_unchanged_save_just_closes(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.key(Qt.Key.Key_F2)
    sheet_open(screen, "editDetailsSheet")
    screen.shown.type("zz")
    screen.key(Qt.Key.Key_Escape)
    sheet_gone(screen, "editDetailsSheet")
    screen.wait(lambda: not screen.is_opened(), "back on the list")
    assert names(screen) == ["S5", "S4", "S3", "S2", "S1"]
    assert (screen.project / "r4").is_dir()
    screen.key(Qt.Key.Key_F2)
    sheet_open(screen, "editDetailsSheet")
    screen.key(Qt.Key.Key_Return)  # nothing was changed: nothing to write
    sheet_gone(screen, "editDetailsSheet")
    assert names(screen) == ["S5", "S4", "S3", "S2", "S1"]
    assert screen.runs.opened == {} or not screen.is_opened()


def test_ctrl_enter_in_notes_saves_and_enter_there_is_a_new_line(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.key(Qt.Key.Key_F2)
    sheet_open(screen, "editDetailsSheet")
    screen.key(Qt.Key.Key_Tab, None)
    screen.key(Qt.Key.Key_Tab, None)
    assert screen.focus_name() == "editNotesInput"
    screen.key(Qt.Key.Key_Return)
    screen.shown.type("x")
    assert screen.handle("editSheet.notesField.field").property("text") == "\nx"
    assert screen.handle("editSheet").property("opened")
    screen.key(Qt.Key.Key_Return, CTRL)
    sheet_gone(screen, "editDetailsSheet")
    screen.wait(
        lambda: read_json(screen.project / "r4" / "run.json")["notes"] == "\nx",
        "the notes on disk",
    )
    assert (screen.project / "r4").is_dir()  # notes alone never rename the folder


def test_every_refusal_of_a_change_is_said_under_the_fields_in_words(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.key(Qt.Key.Key_F2)
    sheet_open(screen, "editDetailsSheet")
    said = set()
    for code in (
        "not-found",
        "in-run",
        "unreadable",
        "record-format",
        "not-writable",
        "os-error",
        "invalid",
        "internal",
    ):
        screen.runs.refusedProblem.emit("edit", bridge_said(Problem(code, FACTS)))
        screen.shown.settle()
        error = screen.handle("editSheet.errorLabel")
        assert error.property("visible"), code
        text = str(error.property("text"))
        assert text and text != code and " " in text, code
        said.add(text)
    assert len(said) == 8  # each code has its own sentence
    assert screen.handle("editSheet").property("opened")
    assert screen.visible("editSheet.errorLabel").property("text") != ""
    screen.runs.refusedProblem.emit("edit", bridge_said(Problem("os-error", FACTS)))
    screen.shown.settle()
    assert "the disk said no" in str(
        screen.handle("editSheet.errorLabel").property("text")
    )
    screen.shown.type("q")  # typing again clears the old sentence
    assert not screen.handle("editSheet.errorLabel").property("visible")
    # the screen's own line said nothing: the sheet did
    assert screen.present("messageBox") == []


def test_the_opened_runs_page_has_the_edit_button_and_f2(runs_screen: Make) -> None:
    screen = runs_screen(world)
    screen.open_run("r3")
    screen.shown.click(screen.visible("view.editButton"))
    sheet_open(screen, "editDetailsSheet")
    assert screen.handle("editSheet.notesField.field").property("text") == NOTES
    screen.key(Qt.Key.Key_Escape)
    sheet_gone(screen, "editDetailsSheet")
    assert screen.is_opened()  # opened here, stays here
    screen.wait(lambda: screen.focus_name() != "", "a focus")
    screen.key(Qt.Key.Key_F2)
    sheet_open(screen, "editDetailsSheet")
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("Renamed")
    screen.key(Qt.Key.Key_Return)
    sheet_gone(screen, "editDetailsSheet")
    screen.wait(lambda: screen.runs.opened.get("name") == "Renamed", "the page follows")
    assert screen.is_opened()


# --- move ------------------------------------------------------------------------------------


def test_the_move_sheet_offers_the_other_projects_and_the_keys_choose_and_move(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    press(screen, Qt.Key.Key_Down, SHIFT, 1)  # S5 and S4
    open_menu(screen)
    choose(screen, "move")
    sheet_open(screen, "moveRunsSheet")
    shown = move_choices(screen)
    assert shown == ["MoS2", "Wafer", "New project…"]  # not g: the runs are there
    assert screen.focus_name() == "moveChoices"
    press(screen, Qt.Key.Key_Down)
    assert screen.handle("moveSheet").property("current") == 1
    press(screen, Qt.Key.Key_Up, None, 3)  # stops at the first
    assert screen.handle("moveSheet").property("current") == 0
    press(screen, Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Return)
    sheet_gone(screen, "moveRunsSheet")
    screen.wait(lambda: names(screen) == ["S3", "S2", "S1"], "the runs left the list")
    moved = screen.project.parent / "Wafer"
    assert sorted(path.name for path in moved.iterdir() if path.is_dir()) == [
        "r3",
        "r4",
    ]
    assert selected(screen) == []
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus is back")


def test_the_move_sheet_makes_a_new_project_and_says_what_is_refused(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.key(Qt.Key.Key_F2)  # opens a page, closes it again: the list is as it was
    sheet_open(screen, "editDetailsSheet")
    screen.key(Qt.Key.Key_Escape)
    sheet_gone(screen, "editDetailsSheet")
    screen.wait(lambda: not screen.is_opened(), "back on the list")
    open_menu(screen)
    choose(screen, "move")
    sheet_open(screen, "moveRunsSheet")
    screen.key(Qt.Key.Key_End)
    assert screen.handle("moveSheet").property("newChosen")
    assert not screen.handle("moveSheet.submitButton").property(
        "enabled"
    )  # no name yet
    screen.key(Qt.Key.Key_Return)  # asks for the name: the focus goes to the field
    screen.wait(lambda: screen.focus_name() == "moveNewNameInput", "the name field")
    screen.shown.type("mos2")  # a name in use, whatever its case
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.present("moveSheet.errorLabel"), "the refusal")
    assert "mos2" in screen.visible("moveSheet.errorLabel").property("text")
    assert screen.handle("moveSheet").property("opened")
    # by the names listed: on a file system that ignores case "mos2" opens "MoS2"
    assert "mos2" not in [entry.name for entry in screen.project.parent.iterdir()]
    screen.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("Fresh")
    screen.key(Qt.Key.Key_Return)
    sheet_gone(screen, "moveRunsSheet")
    screen.wait(lambda: "S5" not in names(screen), "the run left")
    assert (screen.project.parent / "Fresh" / "r4").is_dir()
    assert screen.present("messageBox") == []


def test_every_refusal_of_a_move_is_said_in_words(runs_screen: Make) -> None:
    screen = runs_screen(world)
    open_menu(screen)
    choose(screen, "move")
    sheet_open(screen, "moveRunsSheet")
    said = set()
    for code in (
        "not-found",
        "in-run",
        "unreadable",
        "not-writable",
        "os-error",
        "invalid",
        "same-project",
        "not-a-project",
        "exists",
        "empty-name",
        "separator",
        "internal",
    ):
        screen.runs.refusedProblem.emit("move", bridge_said(Problem(code, FACTS)))
        screen.shown.settle()
        text = str(screen.handle("moveSheet.errorLabel").property("text"))
        assert screen.handle("moveSheet.errorLabel").property("visible"), code
        assert text and text != code and " " in text, code
        said.add(text)
    assert len(said) == 12
    assert screen.present("messageBox") == []


def test_with_no_other_project_the_sheet_goes_straight_to_the_new_name(
    runs_screen: Make,
) -> None:
    screen = runs_screen(lambda project: quick_run(project / "a", started=stamp(0)))
    open_menu(screen)
    choose(screen, "move")
    sheet_open(screen, "moveRunsSheet")
    assert (
        screen.present("moveSheet.list") == []
    )  # nothing to choose from: only the name
    assert screen.handle("moveSheet").property("newChosen")
    screen.wait(lambda: screen.focus_name() == "moveNewNameInput", "the name field")
    screen.key(Qt.Key.Key_Escape)
    sheet_gone(screen, "moveRunsSheet")


def test_runs_of_other_projects_in_all_projects_are_offered_every_other_project(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    go_all(screen)
    click_row(screen, 0)
    screen.key(Qt.Key.Key_A, CTRL)  # all six: in two projects, so none is left out
    open_menu(screen)
    choose(screen, "move")
    sheet_open(screen, "moveRunsSheet")
    shown = move_choices(screen)
    assert sorted(shown[:-1]) == ["MoS2", "Wafer", "g"] and shown[-1] == "New project…"


# --- the opened run's page -------------------------------------------------------------------


def test_a_run_of_another_project_names_its_project_and_waits_for_its_experiment(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    go_all(screen)
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Return)  # the newest: S9, in MoS2
    screen.wait(screen.is_opened, "opened")
    assert screen.runs.opened["project"] == "MoS2"
    assert screen.runs.opened["here"] is False
    crumbs = screen.handle("view.header").property("crumbs").toVariant()
    assert crumbs == ["Runs", "MoS2", "S9"]
    assert not screen.handle("view.useButton").property(
        "enabled"
    )  # this bench has no such experiment
    assert screen.visible("view.useReason").property("visible")
    assert screen.visible("view.useReason").property("text") == "Not in this project"
    assert screen.focus_name() != ""
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.is_opened(), "back")
    # a run of this project: no project in the crumbs, the button is on
    screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Return)
    screen.wait(screen.is_opened, "opened")
    assert screen.runs.opened["here"] is True
    assert screen.handle("view.header").property("crumbs").toVariant() == ["Runs", "S5"]
    assert screen.handle("view.useButton").property("enabled")
    assert not screen.present("view.useReason")


def test_the_move_button_of_the_page_moves_the_opened_run_and_the_page_stays_on_it(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.open_run("r2")
    screen.shown.click(screen.visible("view.moveButton"))
    sheet_open(screen, "moveRunsSheet")
    assert move_choices(screen)[:2] == [
        "MoS2",
        "Wafer",
    ]
    screen.key(Qt.Key.Key_Return)
    sheet_gone(screen, "moveRunsSheet")
    screen.wait(lambda: screen.runs.opened.get("project") == "MoS2", "the page follows")
    assert screen.is_opened()
    assert (screen.project.parent / "MoS2" / "r2").is_dir()


def test_the_trash_button_of_the_page_asks_first(
    runs_screen: Make, trashed: list[Path]
) -> None:
    screen = runs_screen(world)
    screen.open_run("r1")
    screen.shown.click(screen.visible("view.trashButton"))
    sheet_open(screen, "trashRunDialog")
    screen.key(Qt.Key.Key_Escape)
    sheet_gone(screen, "trashRunDialog")
    assert trashed == [] and screen.is_opened()


def test_the_row_of_the_run_that_is_going_counts_its_points_live(
    runs_screen: Make,
) -> None:
    """The file has no points until the run ends: the row says what the run bar says."""

    def prepare(project: Path) -> None:
        quick_run(
            project / "now", started=stamp(0), state="running", ended=None, name="S0"
        )
        quick_run(project / "old", started=stamp(5), name="S1")

    screen = runs_screen(prepare)
    going = (screen.project / "now").resolve()
    screen.runs._context.active_runs = lambda: {going}
    screen.runs.reload()
    screen.settle_list()
    screen.wait(
        lambda: any(row["outcome"] == "running" for row in screen.rows()), "going"
    )
    index = [row["outcome"] for row in screen.rows()].index("running")

    def points() -> str:
        row = screen.row_items()[index].item()
        return str(cell(row, "points").property("text"))

    assert points() == "0", "nothing counted yet"
    run = screen.shown.bridges.run
    run._set(busy=True, state="running", points=2700, doneCount=2700, total=20001)
    run._set(progress=2700 / 20001)
    screen.wait(lambda: points() == "2700", "the live count")
    run._set(doneCount=2800, points=2800)
    screen.wait(lambda: points() == "2800", "the count follows")
    other = [i for i, one in enumerate(screen.rows()) if one["outcome"] != "running"][0]
    old = screen.row_items()[other].item()
    assert cell(old, "points").property("text") == str(screen.rows()[other]["points"])


def test_the_menu_button_of_a_filtered_row_never_covers_its_ending(
    runs_screen: Make,
) -> None:
    screen = runs_screen(world)
    screen.runs.filter = "S2"
    screen.wait(lambda: names(screen) == ["S2"], "the one run")
    screen.shown.settle()
    (only,) = screen.row_items()  # the one row, as `one` demanded
    row = checked(only.item(), "the row")
    more = checked(cell(row, "moreButton"), "the menu button")
    outcome = checked(cell(row, "outcome"), "the outcome")
    assert scene_x(outcome) + outcome.width() <= scene_x(more)
    header = checked(screen.visible("columns").item(), "the header")
    assert scene_x(header) + header.width() <= scene_x(more)


def drawn_right_edges(row: Any) -> list[float]:
    """Right edge of every visible tag or outcome word in the row's outcome cell, in scene x."""
    outcome = checked(cell(row, "outcome"), "the outcome")
    flow = next(i for i in outcome.childItems() if i.property("need") is not None)
    return [
        scene_x(checked(tag, "a tag")) + tag.width()
        for tag in flow.childItems()
        if tag.isVisible() and tag.width() > 0
    ]


@pytest.mark.parametrize("scope", ["project", "all"])
@pytest.mark.parametrize("language", ["en", "it"])
def test_no_ending_word_or_tag_runs_under_the_menu_button_or_past_the_table(
    runs_screen: Make, language: str, scope: str
) -> None:
    from tools.fakes import runs as runs_fake

    screen = runs_screen(lambda project: runs_fake.write(project, "list"))
    window = screen.shown.window
    window.resize(960, 600)
    screen.wait(lambda: window.width() == 960, "the size")
    if scope == "all":
        screen.shown.click_at(screen.visible("scopeSwitch"), across=0.75)
        screen.wait(lambda: screen.runs.scope == "all", "the scope")
    screen.handle("shell.nav.languageSwitch").activated.emit(language)
    until(
        lambda: screen.shown.bridges.language.snapshot["language"] == language,
        what=language,
    )
    screen.wait(lambda: len(screen.runs.rows) >= 3, "the runs")
    screen.shown.settle()
    window.grabWindow()
    screen.shown.settle()
    rows = screen.row_items()
    assert len(rows) >= 3
    outcomes = set()
    for one in rows:
        row = checked(one.item(), "a row")
        more = checked(cell(row, "moreButton"), "the menu button")
        edges = drawn_right_edges(row)
        assert edges, "an outcome"
        outcomes.add(str(row.property("outcome")))
        for edge in edges:
            assert edge <= scene_x(more), (language, scope, row.property("outcomeText"))
            assert edge <= scene_x(row) + row.width(), (language, scope)
    assert {"done", "failed", "stopped"} <= outcomes, outcomes
