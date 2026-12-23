"""Helpers for the Runs screen tests (M6 step 7b): the app on a real data folder with runs written to disk.

`runs_screen(prepare)` makes a user and the project `g`, lets `prepare(project_folder)` write runs (with
`quick_run` for the list, `make_record_run` for a run with points and a log), starts the app, opens the
project and shows the Runs section. The trash and the file manager are always replaced (`trashed`,
`shown_folders`); nothing outside `tmp_path` is read or written. Items are found by `Screen` (see
`tests/harness/screen.py`): handles, never a held wrapper.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.store import read_json

from tests.harness.items import Handle
from tests.harness.screen import Screen
from tests.conftest import ShownApp
from tests.runs_support import quick_run, shown_folders, stamp

pytest_plugins = ("tests.bridges_support",)

__all__ = ["RunsScreen", "runs_screen", "shown_folders", "stamp", "write_runs"]

PROJECT = "g"
PERSON = "Anna Rossi"


def write_runs(project: Path, count: int, **fields: Any) -> list[Path]:
    """`count` runs, run000 the oldest; names `S<n>`; a list's worth of `run.json` only."""
    return [
        quick_run(
            project / f"run{n:03d}",
            started=f"2026-05-{1 + n // 1440:02d}T{n % 1440 // 60:02d}:{n % 60:02d}:00.000+00:00",
            ended=f"2026-05-{1 + n // 1440:02d}T{n % 1440 // 60:02d}:{n % 60:02d}:30.000+00:00",
            name=f"S{n}",
            **fields,
        )
        for n in range(count)
    ]


class RunsScreen(Screen):
    """The app in a project, on its Runs section."""

    root_name = "runsScreen"

    def __init__(self, shown: ShownApp, project: Path) -> None:
        super().__init__(shown)
        self.project = project

    @property
    def runs(self) -> Any:
        return self.shown.bridges.runs

    def rows(self) -> list[dict]:
        return [dict(row) for row in self.runs.rows]

    def row_items(self) -> list[Handle]:
        """The run rows drawn now (the list is virtualised), top to bottom."""
        rows = self.handle("list")
        return [row for row in rows.all() if row.shown()]

    def folder_names(self) -> list[str]:
        return [Path(row["folder"]).name for row in self.rows()]

    def current(self) -> int:
        return int(self.one("runList").property("currentIndex"))

    def settle_list(self) -> None:
        self.wait(lambda: not self.runs.loading, "the list", timeout=30_000)
        self.settle()

    def open_run(self, folder: str) -> None:
        """Open the run in `folder` (a name inside the project) by the keyboard path: select and Enter."""
        from PySide6.QtCore import Qt

        index = self.folder_names().index(folder)
        self.press(Qt.Key.Key_Home, *[Qt.Key.Key_Down] * index, Qt.Key.Key_Return)
        self.wait(lambda: self.is_opened(), f"{folder} opened")

    def is_opened(self) -> bool:
        return self.runs.opened.get("folder") is not None


Make = Callable[..., RunsScreen]


def record_of(folder: Path) -> dict[str, Any]:
    """A run's record, for a wait's predicate; {} while the app replaces the file (Windows
    refuses the open then): not yet."""
    try:
        return read_json(folder / "run.json")
    except PermissionError:
        return {}


def warm_up_parquet(scratch: Path) -> None:
    """Read one small file here, outside any wait. The first read in a process imports pyarrow's
    parts lazily, and in the bridge's worker thread, against the event loop the test spins, that took
    up to 5 s: the first `open_run` of a process timed out (not a race in the app)."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    path = scratch / "warm-up.parquet"
    pq.write_table(pa.table({"x": [1.0]}), path)
    pq.read_table(
        path
    )  # left in the scratch folder: Windows keeps it open while the table lives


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
        warm_up_parquet(tmp_path)
        data = tmp_path / "data"
        data_folder = DataFolder(data)
        user = data_folder.create_user(PERSON)
        project = data_folder.project_folder(user, PROJECT)
        if prepare is not None:
            prepare(project)
        shown = start_app(data=data)
        bridges = shown.bridges
        assert bridges.shell.chooseUser(user.folder.name)
        bridges.projects.refresh()
        assert bridges.shell.chooseProject(PROJECT)
        assert bridges.shell.setSection(
            "instruments"
        )  # a project opens on its overview
        screen = RunsScreen(shown, project)
        screen.wait_shown("instrumentsScreen", "the instruments screen")
        if section is not None:
            screen.open_section(section)
            if section == "runs" and wait_rows:
                screen.settle_list()
        screen.settle()
        return screen

    return make
