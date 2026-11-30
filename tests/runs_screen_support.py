"""Helpers for the Runs screen tests (M6 step 7b): the app on a real workspace with runs written to disk.

`runs_screen(prepare)` makes a user and the group `g`, lets `prepare(group_folder)` write runs (with
`quick_run` for the list, `make_record_run` for a run with points and a log), starts the app, opens the
group and shows the Runs section. The trash and the file manager are always replaced (`trashed`,
`shown_folders`); nothing outside `tmp_path` is read or written. Items are found by `Screen` (see
`tests/bench_screen_support.py`): handles, never a held wrapper.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.datafolder import DataFolder

from tests.bench_screen_support import Screen
from tests.bridges_support import until
from tests.conftest import ShownApp
from tests.runs_support import quick_run, shown_folders, stamp

pytest_plugins = ("tests.bridges_support",)

__all__ = ["RunsScreen", "runs_screen", "shown_folders", "stamp", "write_runs"]

GROUP = "g"
PERSON = "Anna Rossi"


def write_runs(group: Path, count: int, **fields: Any) -> list[Path]:
    """`count` runs, run000 the oldest; names `S<n>`; a list's worth of `run.json` only."""
    return [
        quick_run(
            group / f"run{n:03d}",
            started=f"2026-05-{1 + n // 1440:02d}T{n % 1440 // 60:02d}:{n % 60:02d}:00.000+00:00",
            ended=f"2026-05-{1 + n // 1440:02d}T{n % 1440 // 60:02d}:{n % 60:02d}:30.000+00:00",
            name=f"S{n}",
            **fields,
        )
        for n in range(count)
    ]


class RunsScreen(Screen):
    """The app in a group, on its Runs section."""

    def __init__(self, shown: ShownApp, group: Path) -> None:
        super().__init__(shown, None)  # type: ignore[arg-type]
        self.group = group

    @property
    def runs(self) -> Any:
        return self.shown.bridges.runs

    def rows(self) -> list[dict]:
        return [dict(row) for row in self.runs.rows]

    def folder_names(self) -> list[str]:
        return [Path(row["folder"]).name for row in self.rows()]

    def current(self) -> int:
        return int(self.one("runList").property("currentIndex"))

    def settle_list(self) -> None:
        until(lambda: not self.runs.loading, what="the list")
        self.shown.settle()

    def open_run(self, folder: str) -> None:
        """Open the run in `folder` (a name inside the group) by the keyboard path: select and Enter."""
        from PySide6.QtCore import Qt

        names = self.folder_names()
        index = names.index(folder)
        self.key(Qt.Key.Key_Home)
        for _ in range(index):
            self.key(Qt.Key.Key_Down)
        self.key(Qt.Key.Key_Return)
        self.wait(lambda: self.is_opened(), f"{folder} opened")

    def is_opened(self) -> bool:
        return self.runs.opened.get("folder") is not None

    def section(self) -> str:
        return self.shown.bridges.shell.section


Make = Callable[..., RunsScreen]


@pytest.fixture
def runs_screen(
    start_app: Callable[..., ShownApp],
    tmp_path: Path,
    trashed: list[Path],
    shown_folders: list[Path],
) -> Make:
    def make(
        prepare: Callable[[Path], Any] | None = None,
        section: str | None = "runs",
        wait_rows: bool = True,
    ) -> RunsScreen:
        data = tmp_path / "data"
        workspace = DataFolder(data)
        user = workspace.create_user(PERSON)
        group = workspace.project_folder(user, GROUP)
        if prepare is not None:
            prepare(group)
        shown = start_app(data=data)
        bridges = shown.bridges
        assert bridges.shell.chooseUser(user.folder.name)
        bridges.groups.refresh()
        assert bridges.shell.chooseGroup(GROUP)
        screen = RunsScreen(shown, group)
        shown.wait_until(
            lambda: shown.find("benchScreen").property("visible"), "the bench screen"
        )
        if section is not None:
            from PySide6.QtCore import Qt

            key = {
                "bench": Qt.Key.Key_1,
                "experiments": Qt.Key.Key_2,
                "runs": Qt.Key.Key_3,
            }[section]
            shown.key(key)
            shown.wait_until(lambda: bridges.shell.section == section, "the section")
        if section == "runs" and wait_rows:
            screen.settle_list()
        shown.settle()
        return screen

    return make
