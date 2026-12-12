"""What every bridge shares: the system folders, the settings and the `DataFolder` of the data folder."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import DataFolder
from nanoapp_core.names import SystemFolders, system_folders
from nanoapp_core.store import Store
from nanoapp_core.settings import (
    SETTINGS_FILE,
    AppSettings,
    is_damaged,
    load_settings,
    save_settings,
)

log = logging.getLogger("nanoapp.app")


def checkout_root() -> Path | None:
    """The folder that holds `plugins/` beside `src/` when the app runs from a checkout."""
    root = Path(__file__).resolve().parents[3]
    if (root / "plugins").is_dir() and (root / "src" / "nanoapp").is_dir():
        return root
    return None


class AnyFolder:
    """What `active_runs()` answers while a run goes whose folder is not known yet: every
    folder is the run's (nothing may complete, seal or rewrite one). Truthy, holds all."""

    def __contains__(self, item: object) -> bool:
        return True

    def __iter__(self) -> Iterator[Path]:
        return iter(())

    def __len__(self) -> int:
        return 1


def _no_runs() -> Collection[Path]:
    """The default `AppContext.active_runs`: no run goes."""
    return ()


@dataclass
class AppContext:
    """The system folders and the settings read from them; its `DataFolder` follows the data folder."""

    folders: SystemFolders
    settings: AppSettings
    # Where the damaged settings file is kept, or "" when the settings loaded without trouble.
    settings_problem: str = ""
    # The folder whose `plugins/` the bench looks in (none: only the settings folder's).
    app_root: Path | None = field(default_factory=checkout_root)
    # Builds the live bench of a project; None is the core's `LiveBench`. Tests replace it.
    live_factory: Callable[..., Any] | None = None
    # Epoch seconds, for what the bench dates (when an instrument's state began). Tests replace it.
    clock: Callable[[], float] = time.time
    # Builds the run control of a project's live bench (`RunControl`'s keyword arguments); None: the
    # core's `RunControl`. Tests replace it.
    control_factory: Callable[..., Any] | None = None
    # Builds the run queue on a project's control (`RunQueue`'s arguments); None: core's `RunQueue`.
    queue_factory: Callable[..., Any] | None = None
    # The folders of the runs going now (the Bench bridge puts the run hub's here unless a test did);
    # a run that is going is not trashed and keeps its notes in its writer.
    active_runs: Callable[[], Collection[Path]] = _no_runs
    # The language the app shows (the Language bridge keeps it); author texts are given in it.
    language: str = field(default="en", init=False)
    _data_folder: DataFolder | None = field(default=None, init=False, repr=False)

    @classmethod
    def load(cls, folders: SystemFolders | None = None) -> AppContext:
        """Read the settings of ``folders`` (``system_folders()`` by default); nothing is created."""
        folders = folders or system_folders()
        settings = load_settings(folders.settings)
        problem = ""
        if is_damaged(
            folders.settings
        ):  # the one case where loading moves a file: keep what was there
            try:
                kept = Store(folders.settings / SETTINGS_FILE, None).set_aside()
            except OSError as error:
                log.warning(
                    "Damaged settings not set aside in %s: %s", folders.settings, error
                )
                kept = None
            problem = str(kept) if kept is not None else ""
        return cls(folders, settings, problem)

    @property
    def data_folder(self) -> DataFolder:
        """The `DataFolder` of the chosen data folder (or the default one); new after it changes."""
        chosen = self.settings.data_folder or self.folders.data
        if self._data_folder is None or self._data_folder.path != chosen:
            self._data_folder = DataFolder(chosen)
        return self._data_folder

    def save(self) -> None:
        """Write the settings; a failure is logged, never raised."""
        try:
            save_settings(self.folders.settings, self.settings)
        except OSError as error:
            log.warning("Settings not saved in %s: %s", self.folders.settings, error)
