"""What every bridge shares: the system folders, the settings and the workspace."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from nanoapp_core.names import SystemFolders, system_folders
from nanoapp_core.settings import AppSettings, load_settings, save_settings
from nanoapp_core.workspace import Workspace

log = logging.getLogger("nanoapp.app")


@dataclass
class AppContext:
    """The system folders and the settings read from them; the workspace follows the data folder."""

    folders: SystemFolders
    settings: AppSettings
    _workspace: Workspace | None = field(default=None, init=False, repr=False)

    @classmethod
    def load(cls, folders: SystemFolders | None = None) -> AppContext:
        """Read the settings of ``folders`` (``system_folders()`` by default); nothing is created."""
        folders = folders or system_folders()
        return cls(folders, load_settings(folders.settings))

    @property
    def data_folder(self) -> Path:
        """The chosen data folder, or the default one."""
        return self.settings.data_folder or self.folders.data

    @property
    def workspace(self) -> Workspace:
        """The workspace of the current data folder; a new one after the folder changes."""
        if self._workspace is None or self._workspace.data_folder != self.data_folder:
            self._workspace = Workspace(self.data_folder)
        return self._workspace

    def save(self) -> None:
        """Write the settings; a failure is logged, never raised."""
        try:
            save_settings(self.folders.settings, self.settings)
        except OSError as error:
            log.warning("Settings not saved in %s: %s", self.folders.settings, error)
