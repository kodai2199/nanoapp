import os
import shutil
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QObject, Slot, Signal, Property
from src.nanoapp.settings_store import SettingsStore
from src.nanoapp.user_directory_manager import is_writable_dir, UserDirectoryManager


class ExperimentsDirectoryManager(QObject):
    directoryChanged = Signal()

    def __init__(self, settings: SettingsStore, user_directory_manager: UserDirectoryManager, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._base_dir = Path(self._settings.baseDir)
        self._user_directory_manager = user_directory_manager
        self._current_directory = ""
        self._directories = []
        self._settings.baseDirChanged.connect(self._on_base_changed)
        self._user_directory_manager.selectedUserChanged.connect(self._on_base_changed)
        self.refreshDirectories()

    def _on_base_changed(self):
        self._base_dir = Path(self._settings.baseDir)
        self.refreshDirectories()

    @Property(str)
    def currentDirectory(self):
        return self._current_directory

    @Property(list, notify=directoryChanged)
    def directories(self):
        return self._directories


    @Slot(str)
    def selectDirectory(self, directory_name: str):
        self._current_directory = directory_name.strip()
        print(f"Selected experiments directory: {self._current_directory}")

    @Slot(str)
    def createDirectory(self, directory_name: str):
        current_user = self._user_directory_manager.currentUser

        directory_name = directory_name.strip()
        if not directory_name or not current_user:
            return

        user_dir = self._base_dir / current_user
        if not user_dir.exists():
            user_dir.mkdir(parents=True, exist_ok=True)

        target_dir = user_dir / directory_name
        if not target_dir.exists():
            target_dir.mkdir(parents=True, exist_ok=True)
            self.refreshDirectories()

    @Slot(str)
    def deleteDirectory(self, directory_name: str):
        current_user = self._user_directory_manager.currentUser

        directory_name = directory_name.strip()
        if not directory_name or not current_user:
            return

        target_dir = self._base_dir / current_user / directory_name
        if target_dir.exists() and target_dir.is_dir():
            shutil.rmtree(target_dir)
            self.refreshDirectories()

    @Slot()
    def refreshDirectories(self):
        current_user = self._user_directory_manager.currentUser

        if not current_user:
            self._directories = []
            self.directoryChanged.emit()
            return

        user_dir = self._base_dir / current_user
        if not user_dir.exists() or not user_dir.is_dir():
            self._directories = []
            self.directoryChanged.emit()
            return

        new_dirs = []
        for d in user_dir.iterdir():
            if is_writable_dir(d):
                # Count experiments (files & directories inside directory)
                exp_count = sum(1 for _ in d.iterdir())
                # Modified date
                mtime = d.stat().st_mtime
                formatted_date = datetime.fromtimestamp(mtime).strftime("%b %d, %Y %H:%M")

                new_dirs.append({
                    "name": d.name,
                    "experimentCount": exp_count,
                    "lastEdited": formatted_date,
                    "mtime": mtime
                })

        new_dirs.sort(key=lambda g: (-g["mtime"], g["name"].lower()))

        if new_dirs != self._directories:
            self._directories = new_dirs
            self.directoryChanged.emit()