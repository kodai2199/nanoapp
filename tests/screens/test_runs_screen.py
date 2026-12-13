"""The list of runs (M6 step 7b): rows, keys, filter, states, trash, menu, exports."""

from __future__ import annotations

import time
from pathlib import Path

from typing import Any

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtQml import QQmlProperty

from tests.bridges_support import until
from tests.harness.items import checked, walk
from tests.harness.runs import Make, RunsScreen, write_runs
from tests.runs_support import Held, make_record_run, quick_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)


def mixed(project: Path) -> None:
    """Seven runs, the oldest `a-done`, the newest `g-nolimits` (so the list reads g .. a)."""
    quick_run(project / "a-done", started=stamp(0), name="S1")
    quick_run(project / "b-stopped", started=stamp(5), state="stopped", name="S2")
    quick_run(
        project / "c-failed", started=stamp(10), state="failed", error="boom", name="S3"
    )
    quick_run(project / "d-running", started=stamp(15), state="running", ended=None)
    quick_run(
        project / "e-notsafe",
        started=stamp(20),
        safe=False,
        not_safe=("gate",),
        name="S5",
    )
    quick_run(project / "f-sim", started=stamp(25), simulated=True, name="S6")
    quick_run(project / "g-nolimits", started=stamp(30), no_limits=("m",), name="S7")


def row_texts(screen: RunsScreen) -> list[dict]:
    """What each drawn row says: plain data."""
    found = []
    for row in screen.row_items():
        found.append(
            {
                "name": row.property("runName"),
                "outcome": row.property("outcome"),
                "word": row.property("outcomeText"),
                "tags": [t["text"] for t in row.property("tags").toVariant()],
                "selected": row.property("selected"),
            }
        )
    return found


def press(screen: RunsScreen, key: Qt.Key, times: int = 1) -> None:
    for _ in range(times):
        screen.key(key)


# --- the list ----------------------------------------------------------------------------------


def test_the_list_shows_the_runs_newest_first_with_one_word_per_outcome(
    runs_screen: Make,
) -> None:
    screen = runs_screen(mixed)
    assert screen.folder_names() == [
        "g-nolimits",
        "f-sim",
        "e-notsafe",
        "d-running",
        "c-failed",
        "b-stopped",
        "a-done",
    ]
    rows = row_texts(screen)
    assert [r["name"] for r in rows][:3] == ["S7", "S6", "S5"]
    assert [r["word"] for r in rows] == [
        "Done",
        "Done",
        "Done",
        "Interrupted",
        "Failed",
        "Stopped",
        "Done",
    ]
    assert rows[0]["tags"] == ["No limits"]
    assert rows[1]["tags"] == ["Simulated"]
    assert rows[2]["tags"] == ["NOT safe"]
    assert screen.visible("header").property("title") == "Runs"
    assert screen.visible("header").property("subtitle").startswith("7 runs · last ")
    assert [c for c in screen.visible("header").property("crumbs").toVariant()] == [
        "Anna Rossi",
        "Project: g",
    ]


def test_the_keys_move_open_and_come_back_with_the_row_in_place(
    runs_screen: Make,
) -> None:
    screen = runs_screen(mixed)
    assert screen.focus_name() == "runTable"
    assert screen.current() == 0
    press(screen, Qt.Key.Key_Down, 2)
    assert screen.current() == 2
    press(screen, Qt.Key.Key_Up)
    assert screen.current() == 1
    screen.key(Qt.Key.Key_End)
    assert screen.current() == 6
    screen.key(Qt.Key.Key_Home)
    assert screen.current() == 0
    screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Return)
    screen.wait(screen.is_opened, "the run opens")
    assert screen.runs.opened["folderName"] == "e-notsafe"
    assert screen.visible("view").property("visible") is True
    assert screen.present("list") == []
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.is_opened(), "back to the list")
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    assert screen.current() == 2
    assert screen.section() == "runs"


def test_the_main_button_opens_the_current_run(runs_screen: Make) -> None:
    screen = runs_screen(mixed)
    screen.key(Qt.Key.Key_Down)
    screen.shown.click(screen.visible("mainButton"))
    screen.wait(screen.is_opened, "opened")
    assert screen.runs.opened["folderName"] == "f-sim"


def test_the_list_follows_a_run_that_is_added_or_trashed(
    runs_screen: Make, trashed: list[Path]
) -> None:
    screen = runs_screen(mixed)
    press(screen, Qt.Key.Key_Down, 2)
    screen.key(Qt.Key.Key_Delete)
    screen.wait(lambda: screen.handle("trashDialog").property("opened"), "the dialog")
    assert "S5" in screen.handle("trashDialog").property("title")
    assert "trash" in screen.handle("trashDialog").property("message")
    screen.key(Qt.Key.Key_Tab)  # the focus starts on Cancel
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: len(trashed) == 1, "moved")
    screen.wait(lambda: "e-notsafe" not in screen.folder_names(), "gone from the list")
    assert trashed[0].name.endswith("e-notsafe")
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus is kept")
    assert screen.current() == 2  # the neighbour takes the place


def test_cancelling_the_trash_dialog_keeps_the_run_and_the_focus(
    runs_screen: Make, trashed: list[Path]
) -> None:
    screen = runs_screen(mixed)
    screen.key(Qt.Key.Key_Delete)
    screen.wait(lambda: screen.handle("trashDialog").property("opened"), "the dialog")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.handle("trashDialog").property("opened"), "closed")
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus is back")
    assert trashed == []
    assert len(screen.rows()) == 7


def test_a_refused_trash_says_what_was_refused_and_the_focus_stays(
    runs_screen: Make, refusing_trash: list[Path]
) -> None:
    screen = runs_screen(mixed)
    screen.key(Qt.Key.Key_Delete)
    screen.wait(lambda: screen.handle("trashDialog").property("opened"), "the dialog")
    screen.key(Qt.Key.Key_Tab)
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.present("messageBox"), "the refusal")
    text = screen.visible("messageBox").property("text")
    assert text.startswith("Could not move the run to the trash")
    assert "no trash here" in text
    assert screen.visible("messageBox").property("tone") == "error"
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus did not move")
    assert len(screen.rows()) == 7
    screen.wait(
        lambda: not screen.handle("trashDialog").property("visible"), "dialog gone"
    )
    screen.shown.click(screen.visible("messageBox.closeButton"))
    screen.wait(lambda: not screen.present("messageBox"), "the message closes")


# --- the filter --------------------------------------------------------------------------------


def test_the_filter_narrows_the_list_and_esc_clears_it(runs_screen: Make) -> None:
    screen = runs_screen(mixed)
    screen.key(Qt.Key.Key_F3)
    assert screen.focus_name() == "findInput"
    screen.shown.type("S6")
    screen.wait(lambda: screen.folder_names() == ["f-sim"], "one run left")
    assert screen.visible("header").property("subtitle") == "1 of 7 runs"
    screen.key(Qt.Key.Key_Down)
    assert screen.focus_name() == "runTable"
    screen.key(Qt.Key.Key_F3)
    screen.key(Qt.Key.Key_Escape)  # Esc clears the filter; the field keeps the focus
    screen.wait(lambda: len(screen.rows()) == 7, "the list is whole again")
    assert screen.runs.filter == ""
    assert screen.section() == "runs"
    assert screen.focus_name() == "findInput"


def test_a_filter_that_matches_nothing_says_so_and_offers_to_clear_it(
    runs_screen: Make,
) -> None:
    screen = runs_screen(mixed)
    screen.key(Qt.Key.Key_F3)
    screen.shown.type("zzzz")
    screen.wait(lambda: screen.present("nothingFoundState"), "the empty state")
    assert screen.visible("nothingFoundState").property("title") == "No run matches"
    assert "zzzz" in screen.visible("nothingFoundState").property("text")
    assert screen.present("tablePage") == []
    screen.shown.click(screen.visible("clearButton"))
    screen.wait(lambda: len(screen.rows()) == 7, "cleared")
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus goes to the list")


def test_enter_in_the_filter_goes_down_to_the_rows(runs_screen: Make) -> None:
    screen = runs_screen(mixed)
    screen.key(Qt.Key.Key_F3)
    screen.shown.type("S")
    screen.key(Qt.Key.Key_Return)
    assert screen.focus_name() == "runTable"


# --- the other states --------------------------------------------------------------------------


def test_no_runs_yet_offers_the_experiments_section(runs_screen: Make) -> None:
    screen = runs_screen()
    assert screen.visible("noRunsState").property("title") == "No runs yet"
    assert screen.present("findField") == []
    assert screen.visible("header").property("subtitle") == "No runs yet"
    assert screen.focus_name() == "experimentsButton"
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.section() == "experiments", "the experiments section")


def test_loading_says_so_until_the_list_arrives(
    runs_screen: Make, held: object
) -> None:
    gate: Held = held("_read_list")  # type: ignore[operator]
    screen = runs_screen(mixed, wait_rows=False)
    screen.wait(gate.started.is_set, "the read started")
    screen.wait(lambda: screen.present("loadingLine"), "the loading line")
    assert screen.visible("loadingLine").property("text") == "Reading the runs…"
    assert screen.visible("header").property("subtitle") == "Reading the runs…"
    assert screen.present("noRunsState") == []
    gate.let_go()
    screen.wait(lambda: len(screen.rows()) == 7, "the rows")
    assert screen.present("loadingLine") == []
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus")


# --- the menu and the exports ------------------------------------------------------------------


def choose(screen: RunsScreen, menu: str, item_id: str) -> None:
    """Walk the open menu by Down to `item_id`, then Enter."""
    items = screen.handle(menu).property("items").toVariant()
    for _ in range(len(items) + 1):
        index = screen.handle(menu).property("currentIndex")
        if 0 <= index < len(items) and items[index].get("id") == item_id:
            break
        screen.key(Qt.Key.Key_Down)
    else:
        raise AssertionError(f"{item_id} not reached")
    screen.key(Qt.Key.Key_Return)


def open_row_menu(screen: RunsScreen) -> None:
    # A menu that was just closed is still fading out: wait for it before asking for the next.
    screen.wait(
        lambda: not screen.handle("rowMenu").property("visible"), "the last menu gone"
    )
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_Menu)
    screen.wait(lambda: screen.handle("rowMenu").property("opened"), "the menu")


def test_the_menu_of_a_row_reaches_the_bridge(
    runs_screen: Make, shown_folders: list[Path]
) -> None:
    screen = runs_screen(mixed)
    wanted: list[tuple] = []
    screen.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    press(screen, Qt.Key.Key_Down, 3)
    open_row_menu(screen)
    ids = [
        i.get("id")
        for i in screen.handle("rowMenu").property("items").toVariant()
        if i.get("id")
    ]
    assert ids == [
        "open",
        "use",
        "analyse",
        "compare",
        "edit",
        "move",
        "csv",
        "feather",
        "png",
        "show",
        "trash",
    ]
    choose(screen, "rowMenu", "show")
    screen.wait(lambda: shown_folders, "the file manager was asked")
    assert shown_folders[0].name == "d-running"
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus is back")
    open_row_menu(screen)
    choose(screen, "rowMenu", "use")
    screen.wait(lambda: wanted, "the values were asked for")
    open_row_menu(screen)
    choose(screen, "rowMenu", "open")
    screen.wait(screen.is_opened, "opened")
    assert screen.runs.opened["folderName"] == "d-running"


def test_the_menu_can_ask_for_the_trash_dialog(runs_screen: Make) -> None:
    screen = runs_screen(mixed)
    open_row_menu(screen)
    choose(screen, "rowMenu", "trash")
    screen.wait(lambda: screen.handle("trashDialog").property("opened"), "the dialog")
    assert "S7" in screen.handle("trashDialog").property(
        "title"
    ) or "g-nolimits" in screen.handle("trashDialog").property("title")


def test_an_export_from_a_row_says_what_was_written_and_leaves_the_list_as_it_was(
    runs_screen: Make, shown_folders: list[Path]
) -> None:
    def prepare(project: Path) -> None:
        make_record_run(project / "r-real", started=stamp(0), name="S1")

    screen = runs_screen(prepare)
    open_row_menu(screen)
    choose(screen, "rowMenu", "csv")
    screen.wait(lambda: screen.present("messageBox"), "the export done")
    assert screen.visible("messageBox").property("text").startswith("Exported: ")
    assert screen.visible("messageBox").property("tone") == "success"
    assert not screen.is_opened()
    assert (screen.project / "r-real" / "exports").exists() or list(
        screen.project.rglob("*.csv")
    )
    screen.shown.click(screen.visible("messageBox.actionButton"))
    screen.wait(lambda: shown_folders, "Show asked the file manager")
    assert screen.focus_name() in ("runTable", "messageShow")


def test_the_list_is_exported_from_its_button(runs_screen: Make) -> None:
    screen = runs_screen(mixed)
    screen.shown.click(screen.visible("exportListButton"))
    screen.wait(lambda: screen.handle("listExportMenu").property("opened"), "the menu")
    choose(screen, "listExportMenu", "csv")
    screen.wait(lambda: screen.present("messageBox"), "the export done")
    assert screen.visible("messageBox").property("text") == "Exported: runs.csv"
    assert (screen.project / "runs.csv").exists()


# --- a thousand rows ---------------------------------------------------------------------------


def test_a_thousand_rows_stay_smooth(runs_screen: Make) -> None:
    screen = runs_screen(lambda project: write_runs(project, 1000))
    assert len(screen.rows()) == 1000
    assert len(screen.row_items()) < 60  # virtualised: only what is on screen
    # CPU time (process_time), not wall time: these bounds say how much work a key costs, and a
    # busy machine that deschedules the process must not count as the app being slow.
    typing = []
    for _ in range(3):  # best of three: a slow runner stalls one try, not all
        if screen.focus_name() != "findInput":  # Esc keeps the focus in the field
            screen.key(Qt.Key.Key_F3)
        begun = time.process_time()
        screen.shown.type("S99")
        typing.append(time.process_time() - begun)
        assert len(screen.rows()) == 11  # S99, S990 .. S999
        screen.key(Qt.Key.Key_Escape)
        screen.wait(lambda: len(screen.rows()) == 1000, "the list whole again")
    assert min(typing) < 1.0, typing  # three keystrokes
    screen.key(Qt.Key.Key_Down)  # from the field to the rows
    ending = []
    for _ in range(3):
        screen.key(Qt.Key.Key_Home)
        begun = time.process_time()
        screen.key(Qt.Key.Key_End)
        ending.append(time.process_time() - begun)
        assert screen.current() == 999
    assert min(ending) < 0.3, ending


def header_words(screen: RunsScreen) -> list[Any]:
    """The column names of the list, left to right, as items."""
    (columns,) = screen.present("columns")
    words = [
        item
        for item in walk(checked(columns.item(), "the header"))
        if isinstance(item.property("text"), str) and item.property("text") != ""
    ]
    return sorted(words, key=lambda item: item.mapToScene(QPointF(0, 0)).x())


def test_no_header_word_of_the_list_is_elided_at_the_minimum_width_in_both_languages(
    runs_screen: Make,
) -> None:
    screen = runs_screen(mixed)
    screen.shown.window.resize(960, 600)
    screen.wait(lambda: screen.shown.window.width() == 960, "the size")
    for code in ("en", "it"):
        screen.handle("shell.nav.languageSwitch").activated.emit(code)
        until(
            lambda: screen.shown.bridges.language.snapshot["language"] == code,
            what=code,
        )
        screen.shown.settle()
        screen.shown.window.grabWindow()  # layouts are polished by the next frame
        screen.shown.settle()
        words = header_words(screen)
        assert len(words) == 8, code
        for word in words:
            assert word.property("truncated") is False, (code, word.property("text"))
            assert word.property("contentWidth") <= word.width() + 1, (
                code,
                word.property("text"),
            )
        # a row's columns stay under their names
        row = screen.row_items()[0].item()
        for name, word in (
            ("runName", 2),
            ("sample", 3),
            ("points", 5),
            ("duration", 6),
        ):
            assert (
                abs(
                    part(row, CELLS[name]).mapToScene(QPointF(0, 0)).x()
                    - words[word].mapToScene(QPointF(0, 0)).x()
                )
                <= 1
            ), (code, name)


def tagged(project: Path) -> None:
    """The widest outcome there is (done, simulated, no limits), a long experiment name beside it."""
    quick_run(
        project / "a",
        started=stamp(0),
        simulated=True,
        no_limits=("m",),
        parameters=(("vds", 0.1, "V"), ("start", 0.0, "V"), ("stop", 2.0, "V")),
    )
    quick_run(project / "b", started=stamp(5), state="failed", error="boom", name="S2")
    quick_run(
        project / "c",
        started=stamp(10),
        experiment="A transfer curve measured with a very long name " * 2,
    )


def scene_x(item: Any) -> float:
    return item.mapToScene(QPointF(0, 0)).x()


CELLS = {
    "runName": "nameCell",
    "sample": "sampleCell",
    "parameters": "parametersCell",
    "points": "pointsCell",
    "duration": "durationCell",
}


def part(row: Any, name: str) -> Any:
    """The part `name` the row declares (a `readonly property alias` of `AppRunRow`)."""
    return QQmlProperty(checked(row, "a row"), name).read()


def cell(row: Any, name: str) -> Any:
    if name in CELLS:
        return part(row, CELLS[name])
    return next(i for i in walk(checked(row, "a row")) if i.objectName() == name)


def swept(project: Path) -> None:
    """One run with a sweep (from, to, step) among its values."""
    quick_run(
        project / "a",
        started=stamp(0),
        parameters=(
            ("vds", 0.1, "V"),
            ("vg_start", -20.0, "V"),
            ("vg_stop", 20.0, "V"),
            ("step", 0.5, "V"),
            ("settle", 0.02, "s"),
        ),
        in_name=("vds",),
    )


def test_the_parameters_column_summarises_every_value_with_the_sweep_in_one_piece(
    runs_screen: Make,
) -> None:
    screen = runs_screen(swept)
    shown = screen.shown
    experiments = shown.bridges.experiments
    experiments.offers = []
    experiments.offersChanged.emit()
    shown.settle()
    text = cell(screen.row_items()[0].item(), "parameters").property("text")
    # no declared labels known yet: the names; the sweep reads from, to and step as one value
    assert (
        text == "vds 0.1 V \u00b7 Vg \u221220\u202620 V, step 0.5 \u00b7 settle 20 ms"
    )
    # the experiment's declared labels, in the app's language
    experiments.offers = [
        {
            "name": "Transfer curve",
            "parameters": [
                {"name": "vds", "label": "Drain voltage Vds"},
                {"name": "settle", "label": "Settling time"},
            ],
        }
    ]
    experiments.offersChanged.emit()
    shown.settle()
    text = cell(screen.row_items()[0].item(), "parameters").property("text")
    assert text == (
        "Drain voltage Vds 0.1 V \u00b7 Vg \u221220\u202620 V, step 0.5"
        " \u00b7 Settling time 20 ms"
    )
    # the whole of it is in the tooltip, shown when the column cannot hold it

    def tip_property(name: str) -> Any:
        # found afresh: a wrapper held over the event loop may be dead
        row = screen.row_items()[0].item()
        return part(row, "parametersTip").property(name)

    assert tip_property("text") == text
    shown.window.resize(960, 700)
    last: list[tuple[int, int, int]] = []

    def cut_and_laid_out() -> bool:
        # the tip shows only for a cut summary: hover once the row has the new width,
        # the cell is cut at it and has stopped moving (a slow runner lays out late)
        shown.settle()
        shown.window.grabWindow()  # layouts are polished by the next frame
        found = cell(screen.row_items()[0].item(), "parameters")
        where = (shown.window.width(), round(scene_x(found)), round(found.width()))
        again = bool(last) and last[-1] == where
        last.append(where)
        return again and where[0] == 960 and bool(found.property("truncated"))

    until(cut_and_laid_out, what="the summary cut at the new width")

    def shown_on_hover() -> bool:
        # A row made again under a still pointer is not hovered until the pointer moves, so
        # move it again then, as a person would; while hovered, wait out the tip's delay.
        found = cell(screen.row_items()[0].item(), "parameters")
        if not part(screen.row_items()[0].item(), "parametersHover").property(
            "hovered"
        ):
            shown.hover(found)
        return bool(tip_property("visible"))

    try:
        until(shown_on_hover, what="the whole summary on hover")
    except AssertionError:
        found = cell(screen.row_items()[0].item(), "parameters")
        hover = part(screen.row_items()[0].item(), "parametersHover")
        raise AssertionError(
            f"no tip: truncated={found.property('truncated')}, "
            f"hovered={hover.property('hovered') if hover else 'no handler'}, "
            f"centre={shown.centre(found)}, window={shown.window.size()}"
        ) from None


def test_the_ending_takes_what_its_tags_need_and_no_tag_is_ever_cut(
    runs_screen: Make,
) -> None:
    screen = runs_screen(tagged)
    for width in (960, 1120, 1400):
        screen.shown.window.resize(width, 700)
        screen.wait(lambda w=width: screen.shown.window.width() == w, "the size")
        for code in ("en", "it"):
            screen.handle("shell.nav.languageSwitch").activated.emit(code)
            until(
                lambda c=code: screen.shown.bridges.language.snapshot["language"] == c,
                what=code,
            )
            screen.shown.settle()
            screen.shown.window.grabWindow()  # layouts are polished by the next frame
            screen.shown.settle()
            where = (width, code)
            rows = [r.item() for r in screen.row_items()]
            assert len(rows) == 3, where
            # every row has its columns where the others have them
            for name in (
                "experiment",
                "runName",
                "sample",
                "parameters",
                "points",
                "outcome",
            ):
                xs = {round(scene_x(cell(row, name))) for row in rows}
                assert len(xs) == 1, (where, name, xs)
            for row in rows:
                outcome = cell(row, "outcome")
                # no tag is wider than its cell nor outside it: the ones that do not fit wrap under
                for tag in walk(checked(outcome, "the outcome")):
                    if tag.objectName() == "" and isinstance(tag.property("tone"), str):
                        assert scene_x(tag) >= scene_x(outcome) - 1, where
                        assert (
                            scene_x(tag) + tag.width()
                            <= scene_x(outcome) + outcome.width() + 1
                        ), (where, tag.property("text"))
                        assert tag.property("text") != ""
                # the cell and the row grow with the tags
                assert outcome.height() + 2 <= row.height() + 1, where
                assert (
                    scene_x(outcome) + outcome.width() <= scene_x(row) + row.width()
                ), where
                assert scene_x(row) + row.width() <= width, (
                    where
                )  # nothing runs out of the window
            # the widest row: outcome and both tags are drawn, the outcome column is not wider than a share
            widest = rows[-1] if rows[-1].property("tags").toVariant() else rows[0]
            outcome = cell(widest, "outcome")
            assert outcome.width() <= widest.width() * 0.4 + 1, where
            # the experiment is the last to elide: the parameters are at their least first, and from 1120
            # a name of ordinary length is shown in full (only the long one is cut, at its share)
            for row in rows:
                label = cell(row, "experiment")
                long = len(label.property("text")) > 40
                if label.property("truncated"):
                    parameters = cell(row, "parameters")
                    assert long or width == 960, (where, label.property("text"))
                    assert parameters.width() <= header_words(screen)[4].width() + 1, (
                        where
                    )
                if width >= 1120:
                    assert label.property("truncated") is long, (
                        where,
                        label.property("text"),
                    )


@pytest.mark.parametrize(
    ("code", "going", "paused"),
    [("en", "Running", "Paused"), ("it", "In corso", "In pausa")],
)
def test_the_running_runs_chip_says_paused_while_the_run_is_paused(
    runs_screen: Make, code: str, going: str, paused: str
) -> None:
    screen = runs_screen(mixed)
    bridges = screen.shown.bridges
    folder = next(f for f in screen.rows() if f["folder"].endswith("d-running"))[
        "folder"
    ]
    bridges.runs._context.active_runs = lambda: {Path(folder)}
    screen.handle("shell.nav.languageSwitch").activated.emit(code)
    until(lambda: bridges.language.snapshot["language"] == code, what=code)
    bridges.runs.reload()
    screen.settle_list()

    def chip() -> list[str]:
        row = next(r for r in row_texts(screen) if r["outcome"] == "")
        return row["tags"]

    screen.wait(lambda: chip() == [going], f"the {going!r} chip")
    bridges.run.state = "paused"
    screen.wait(lambda: chip() == [paused], f"the {paused!r} chip")
    bridges.run.state = "running"
    screen.wait(lambda: chip() == [going], f"the {going!r} chip again")


def test_the_status_line_hint_for_trash_is_the_name_of_the_action(
    runs_screen: Make,
) -> None:
    screen = runs_screen(mixed)
    hints = screen.visible("shell.statusLine").property("hints").toVariant()
    assert [h["label"] for h in hints if h["keys"] == ["Del"]] == ["move to trash"]


def test_f3_goes_to_the_filter_and_the_slash_and_ctrl_k_do_nothing(
    runs_screen: Make,
) -> None:
    screen = runs_screen(mixed)
    before = screen.focus_name()
    screen.key(Qt.Key.Key_Slash)
    screen.key(Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    assert screen.focus_name() == before != "findInput"
    assert not screen.handle("shell.finder").property("opened")
    screen.key(Qt.Key.Key_F3)
    assert screen.focus_name() == "findInput"
    screen.key(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    screen.wait(lambda: screen.handle("shell.finder").property("opened"), "the finder")
