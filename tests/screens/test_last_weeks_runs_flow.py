"""M6.1's acceptance walk, "tidy last week's runs", by keys and mouse in the whole window.

A user with two projects: Graphene (one run made for real on the simulated source meter and
the first-party `plugins/transfer-curve`, three written as the core writes them) and MoS2 (one
written). All projects, filter "0.1", three runs selected by Shift+Down and moved to MoS2,
one renamed through Edit details, found by the finder, then the project renamed to
"MoS₂ pilot" and reopened. Asserts on screen and on disk; waits are on properties. Workers are
real processes: none may be left."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from nanoapp_core import names
from nanoapp_core.datafolder import DataFolder
from tests import runs_support
from tests.bridges_support import gone, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.items import checked, items_named
from tests.runs_support import make_record_run, stamp
from tests.screens.test_bench_screen_flow import SLOW, Start, fresh_context
from tests.screens.test_runs_screen import cell
from tests.screens.test_whole_flow import Whole

pytest_plugins = ("tests.bridges_support",)

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
PERSON = "Anna Rossi"
OTHER_PERSON = "Aldo Bianchi"
GRAPHENE = "Graphene"
MOS2 = "MoS2"
RENAMED = "MoS₂ pilot"
NEW_NAME = "Annealed"
SWEEP = (("vds", 0.1, "V"), ("start", 0.0, "V"), ("stop", 2.0, "V"))
DECOY = (("vds", 0.5, "V"), ("start", 0.0, "V"), ("stop", 2.0, "V"))


def written(
    monkeypatch: pytest.MonkeyPatch, project: str, folder: Path, **fields: Any
) -> None:
    """A run written as the core writes it, its record saying it was measured in `project`."""
    monkeypatch.setattr(runs_support, "PROJECT", project)
    make_record_run(folder, **fields)


def prepare(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two users; Anna has Graphene (three written runs, the fourth is made for real) and
    MoS2 (one run). Written runs: a1 and b1 match 0.1, c1 and the MoS2 run do not."""
    data_folder = DataFolder(data)
    data_folder.create_user(OTHER_PERSON)
    user = data_folder.create_user(PERSON)
    graphene = data_folder.project_folder(user, GRAPHENE)
    mos2 = data_folder.project_folder(user, MOS2)
    runs = (
        (graphene / "a1", GRAPHENE, "Alpha", stamp(10), SWEEP),
        (graphene / "b1", GRAPHENE, "Bravo", stamp(20), SWEEP),
        (graphene / "c1", GRAPHENE, "Charlie", stamp(30), DECOY),
        (mos2 / "m1", MOS2, "Mike", stamp(40), DECOY),
    )
    for folder, project, name, started, parameters in runs:
        written(
            monkeypatch,
            project,
            folder,
            name=name,
            started=started,
            ended=stamp(41, 4),
            parameters=parameters,
        )


class Tidy(Whole):
    """The whole flow's driver with the Runs and Projects screens added."""

    @property
    def runs(self) -> Any:
        return self.bridges.runs

    def named_items(self, name: str) -> list[Any]:
        return items_named(self.root(), name, where=lambda i: i.isVisible())

    def rows(self) -> list[dict]:
        return [dict(row) for row in self.runs.rows]

    def settle_list(self) -> None:
        self.wait(lambda: not self.runs.loading, "the list")
        self.shown.settle()

    def selected(self) -> list[str]:
        chosen = list(self.runs.selection)
        return [row["name"] for row in self.rows() if row["folder"] in chosen]

    def subtitle(self) -> str:
        return str(self.prop("runsHeader", "subtitle"))

    def row_item(self, name: str) -> Any:
        """The drawn row of run `name`, once there."""
        found: list[Any] = []

        def there() -> bool:
            found[:] = [
                row
                for row in self.named_items("runRow")
                if row.property("runName") == name
            ]
            return bool(found)

        self.wait(there, f"the row of {name}")
        return found[0]

    def menu_choose(self, entry: str) -> None:
        """The row menu by the Menu key, Down to `entry`, Enter."""
        menu = self.shown.find("runMenu")
        self.wait(lambda: not menu.property("visible"), "the last menu gone")
        self.wait(lambda: self.shown.focus_name() == "runTable", "the focus on list")
        self.key(Qt.Key.Key_Menu)
        self.wait(lambda: menu.property("opened"), "the menu")
        items = menu.property("items").toVariant()
        assert entry in [item.get("id") for item in items]
        for _ in range(len(items) + 1):
            index = menu.property("currentIndex")
            if 0 <= index < len(items) and items[index].get("id") == entry:
                break
            self.key(Qt.Key.Key_Down)
        else:
            raise AssertionError(f"{entry} not reached")
        self.key(Qt.Key.Key_Return)

    def sheet_open(self, name: str) -> Any:
        sheet = self.shown.find(name)
        self.wait(lambda: sheet.property("opened"), f"{name} open")
        return sheet

    def sheet_gone(self, name: str) -> None:
        sheet = self.shown.find(name)
        self.wait(lambda: not sheet.property("visible"), f"{name} gone")

    def notice(self) -> str:
        self.wait(lambda: self.shown.find("statusNotice").isVisible(), "the notice")
        return str(self.shown.find("statusNoticeText").property("text"))

    def type_text(self, text: str) -> None:
        """Type `text`, a character at a time; one the keyboard has no key for goes as text."""
        for char in text:
            if char.isascii():
                QTest.keyClick(self.shown.window, char)
            else:
                QTest.sendKeyEvent(
                    QTest.KeyAction.Click,
                    self.shown.window,
                    Qt.Key.Key_unknown,
                    char,
                    Qt.KeyboardModifier.NoModifier,
                )
            self.shown.settle()

    def retype(self, text: str) -> None:
        self.ctrl(Qt.Key.Key_A)
        self.type_text(text)

    def open_run(self, name: str) -> None:
        """Home, Down to the row of `name`, Enter; waits for its page."""
        names_shown = [row["name"] for row in self.rows()]
        self.key(Qt.Key.Key_Home)
        for _ in range(names_shown.index(name)):
            self.key(Qt.Key.Key_Down)
        self.key(Qt.Key.Key_Return)
        self.wait(lambda: self.runs.opened.get("name") == name, f"{name} opened")
        self.wait(lambda: self.shown.find("runHeader").isVisible(), "its page")

    def card_titles(self) -> list[str]:
        return [str(c.property("title")) for c in self.named_items("projectCard")]

    def card_selected(self) -> str:
        index = self.shown.find("projectGrid").property("currentIndex")
        titles = [
            str(c.property("title"))
            for c in sorted(
                self.named_items("projectCard"),
                key=lambda c: (
                    round(c.mapToScene(QPointF(0, 0)).y()),
                    round(c.mapToScene(QPointF(0, 0)).x()),
                ),
            )
        ]
        return titles[index] if index < len(titles) else "<new>"

    def select_card(self, title: str) -> None:
        self.wait(lambda: self.shown.focus_name() == "projectGrid", "the cards focused")
        for _ in range(8):
            if self.card_selected() == title:
                return
            self.key(Qt.Key.Key_Right)
        raise AssertionError(f"no card {title}; on {self.card_selected()}")


def disk_record(folder: Path) -> dict:
    return json.loads((folder / "run.json").read_text(encoding="utf-8"))


def what_happened(record: dict) -> list[str]:
    return [change["what"] for change in record.get("changes", [])]


def folder_by_name(project: Path, name: str) -> Path:
    found = [
        f.parent
        for f in project.glob("*/run.json")
        if disk_record(f.parent).get("name") == name
    ]
    assert len(found) == 1, (name, found)
    return found[0]


def test_tidy_last_weeks_runs_by_keys_and_mouse(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = tmp_path / "data"
    prepare(data, monkeypatch)
    anna = data / PERSON
    seen: set[int] = set()
    shown: ShownApp = start_app(context=fresh_context(tmp_path))
    flow = Tidy(shown, seen)
    try:
        # 1. Choose a user: the first one is chosen at the start; click the other row.
        assert shown.bridges.shell.user == OTHER_PERSON
        row = next(
            r for r in flow.named_items("userRow") if r.property("title") == PERSON
        )
        shown.click(row)
        flow.wait(lambda: shown.bridges.shell.user == PERSON, "the user chosen")
        flow.wait(
            lambda: sorted(flow.card_titles()) == [GRAPHENE, MOS2], "the two projects"
        )

        # 2. Open Graphene. One run is made for real on the simulated source meter first.
        flow.select_card(GRAPHENE)
        flow.open_project(keys=True)
        flow.turn_on_simulated(keys=True)
        flow.add_instrument(keys=True)
        flow.bind("gate", keys=True)
        flow.bind("drain", keys=True)
        flow.set_limits("gate", keys=True)
        flow.set_limits("drain", keys=True)
        flow.wait(lambda: flow.bench.ready, "the bench ready", SLOW)
        flow.track()
        flow.open_transfer_curve()
        flow.wait(lambda: flow.text("stateTag") == "Ready to configure", "the form")
        flow.tab_name(
            "parameterInput"
        )  # Vds: the default 0.1 stays, the sweep is short
        for text in ("0.1", "0", "2", "0.5"):
            flow.type_over(text)
            flow.key(Qt.Key.Key_Tab)
        flow.wait(lambda: flow.run.canStart, "the values checked")
        flow.ctrl(Qt.Key.Key_Return)
        flow.wait(
            lambda: (
                flow.run.view["state"] == "done" and flow.text("stateTag") == "Done"
            ),
            "Done",
            SLOW,
        )
        flow.wait(lambda: not flow.run.view["busy"], "the run over")
        real = Path(flow.run.view["folder"])
        assert real.parent == anna / GRAPHENE
        flow.track()
        flow.key(Qt.Key.Key_3)
        flow.wait(lambda: shown.bridges.shell.section == "runs", "the Runs section")
        flow.settle_list()
        flow.wait(lambda: len(flow.rows()) == 4, "the four runs of Graphene")
        assert flow.runs.scope == "project"
        real_name = str(disk_record(real)["name"])

        # 3. All projects with A, then the filter by a parameter value.
        flow.wait(lambda: shown.focus_name() != "", "a focus")
        flow.key(Qt.Key.Key_A)
        flow.wait(lambda: flow.runs.scope == "all", "all projects")
        flow.settle_list()
        flow.wait(lambda: len(flow.rows()) == 5, "every run of the user")
        flow.key(Qt.Key.Key_F3)
        flow.wait(lambda: shown.focus_name() == "findInput", "the filter")
        shown.type("0.1")
        flow.wait(lambda: flow.runs.filter == "0.1", "the filter text")
        flow.wait(lambda: len(flow.rows()) == 3, "the three runs with Vds 0.1")
        assert sorted(r["name"] for r in flow.rows()) == sorted(
            [real_name, "Alpha", "Bravo"]
        )
        flow.key(Qt.Key.Key_Return)  # down to the rows
        flow.wait(lambda: shown.focus_name() == "runTable", "the focus on the list")

        # 4. Select three by Shift+Down, move them by the menu, MoS2 by arrows and Enter.
        flow.key(Qt.Key.Key_Home)
        flow.key(Qt.Key.Key_Down, SHIFT)
        flow.key(Qt.Key.Key_Down, SHIFT)
        assert len(flow.selected()) == 3
        assert flow.subtitle() == "3 selected"
        flow.menu_choose("move")
        sheet = flow.sheet_open("moveRunsSheet")
        choices = [str(i.property("text")) for i in flow.named_items("moveChoiceName")]
        assert choices == [MOS2, "New project…"]  # not Graphene: the runs are there
        flow.wait(lambda: shown.focus_name() == "moveChoices", "the choices")
        while choices[sheet.property("current")] != MOS2:
            flow.key(Qt.Key.Key_Down)
        flow.key(Qt.Key.Key_Return)
        flow.sheet_gone("moveRunsSheet")
        assert flow.notice() == f"Moved 3 runs to {MOS2}"
        flow.settle_list()
        flow.wait(
            lambda: [r["project"] for r in flow.rows()] == [MOS2] * 3,
            "the three runs in MoS2",
        )
        for item in flow.named_items("runRow"):
            assert cell(item, "project").property("text") == MOS2
        moved = sorted(r["folder"] for r in flow.rows())
        assert all(Path(f).parent == anna / MOS2 for f in moved)
        assert [f.name for f in (anna / GRAPHENE).glob("*/run.json")] == ["run.json"]
        assert (anna / GRAPHENE / "c1" / "run.json").is_file()  # c1 stayed
        flow.wait(lambda: shown.focus_name() == "runTable", "the focus is back")

        # 5. Open one moved run (Alpha), Edit details with F2, rename it.
        flow.open_run("Alpha")
        flow.wait(lambda: shown.focus_name() != "", "a focus on the page")
        flow.key(Qt.Key.Key_F2)
        flow.sheet_open("editDetailsSheet")
        assert shown.find("editNameInput").property("text") == "Alpha"
        flow.retype(NEW_NAME)
        flow.key(Qt.Key.Key_Return)
        flow.sheet_gone("editDetailsSheet")
        flow.wait(lambda: flow.runs.opened.get("name") == NEW_NAME, "the page follows")
        folder = folder_by_name(anna / MOS2, NEW_NAME)
        record = disk_record(folder)
        started = datetime.fromisoformat(record["started"]).astimezone()
        expected = names.run_folder_name(
            started.replace(tzinfo=None),
            "Transfer curve",
            NEW_NAME,
            [("vds", 0.1, "V")],
        )
        assert folder.name == expected
        assert not (anna / MOS2 / "a1").exists()
        assert what_happened(record) == ["moved", "details"]
        assert record["project"] == GRAPHENE  # what happened stays
        assert Path(flow.runs.opened["folder"]) == folder

        # 6. Back to the list, the finder finds it by its new name, Enter opens it here.
        flow.key(Qt.Key.Key_Escape)
        flow.wait(lambda: not flow.runs.opened.get("folder"), "back on the list")
        flow.ctrl(Qt.Key.Key_F)
        flow.wait(lambda: shown.find("finder").property("opened"), "the finder")
        shown.type(NEW_NAME.lower())

        def found() -> bool:
            results = shown.find("finder").property("results").toVariant()
            return any(
                r["kind"] == "run" and r["title"].startswith(NEW_NAME) for r in results
            )

        flow.wait(found, "the run in the finder")
        results = shown.find("finder").property("results").toVariant()
        assert [r["kind"] for r in results].count("run") == 1
        flow.key(Qt.Key.Key_Return)
        flow.wait(lambda: not shown.find("finder").property("opened"), "finder closed")
        flow.wait(
            lambda: Path(flow.runs.opened.get("folder", "")) == folder, "opened here"
        )
        assert shown.bridges.shell.project == GRAPHENE
        assert shown.bridges.shell.section == "runs"

        # 7. Leave to the Projects screen, rename MoS2 with F2 on its card.
        for _ in range(8):
            if not shown.bridges.shell.project:
                break
            flow.key(Qt.Key.Key_Escape)
            shown.settle()
        flow.wait(lambda: shown.bridges.shell.project == "", "back at projects", SLOW)
        flow.wait(lambda: flow.closed("zeroingSheet"), "the zeroing sheet gone")
        flow.wait(lambda: len(flow.card_titles()) == 2, "the project cards")
        flow.track()
        flow.select_card(MOS2)
        flow.key(Qt.Key.Key_F2)
        flow.sheet_open("renameProjectDialog")
        assert shown.find("renameProjectNameInput").property("text") == MOS2
        flow.retype(RENAMED)
        flow.key(Qt.Key.Key_Return)
        flow.sheet_gone("renameProjectDialog")
        flow.wait(lambda: RENAMED in flow.card_titles(), "the card renamed")
        assert (anna / RENAMED).is_dir() and not (anna / MOS2).exists()
        assert flow.notice() == f"Renamed {MOS2} to {RENAMED}"
        records = [disk_record(f.parent) for f in (anna / RENAMED).glob("*/run.json")]
        assert len(records) == 4
        by_name = {r["name"]: r for r in records}
        assert set(by_name) == {real_name, NEW_NAME, "Bravo", "Mike"}
        for name, record in by_name.items():
            assert record["project"] == (MOS2 if name == "Mike" else GRAPHENE), name
            assert what_happened(record)[-1] == "project-renamed", name
        assert what_happened(by_name[NEW_NAME]) == [
            "moved",
            "details",
            "project-renamed",
        ]
        assert what_happened(by_name["Bravo"]) == ["moved", "project-renamed"]
        assert what_happened(by_name["Mike"]) == ["project-renamed"]

        # 8. Open the renamed project, Runs: its four runs are listed and each opens.
        flow.select_card(RENAMED)
        flow.key(Qt.Key.Key_Return)
        flow.wait(lambda: shown.bridges.shell.project == RENAMED, "the project", SLOW)
        flow.wait(
            lambda: (
                shown.bridges.shell.section == "overview"
                and flow.visible("overviewScreen")
            ),
            "the overview",
        )
        flow.key(Qt.Key.Key_3)
        flow.wait(lambda: shown.bridges.shell.section == "runs", "the Runs section")
        flow.settle_list()
        assert flow.runs.scope == "all"  # kept while the app runs (F6)
        flow.wait(lambda: len(flow.rows()) == 5, "every run of the user")
        flow.wait(lambda: shown.focus_name() == "runTable", "the focus on the list")
        flow.key(Qt.Key.Key_A)
        flow.wait(lambda: flow.runs.scope == "project", "this project only")
        flow.settle_list()
        flow.wait(lambda: len(flow.rows()) == 4, "the four runs")
        listed = sorted(r["name"] for r in flow.rows())
        assert listed == sorted([real_name, NEW_NAME, "Bravo", "Mike"])
        assert all(r["project"] == RENAMED for r in flow.rows())
        flow.wait(lambda: shown.focus_name() == "runTable", "the focus on the list")
        for name in listed:
            flow.open_run(name)
            assert checked(shown.find("runHeader"), "the page").isVisible()
            flow.key(Qt.Key.Key_Escape)
            flow.wait(lambda: not flow.runs.opened.get("folder"), "back on the list")
        assert flow.rows() and all(Path(r["folder"]).is_dir() for r in flow.rows())
    finally:
        flow.track()
        for _ in range(8):
            if not shown.bridges.shell.project:
                break
            shown.key(Qt.Key.Key_Escape)
        flow.wait(lambda: shown.bridges.shell.project == "", "out of the project", SLOW)
        flow.track()
    assert seen, "the bench reported no worker"
    assert gone(sorted(seen)), f"workers left: {sorted(seen)}"
    assert shown.warnings == []
    shown.running.close()
