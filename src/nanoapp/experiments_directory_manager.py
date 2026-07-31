import os
import shutil
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QObject, Slot, Signal, Property
from src.nanoapp.settings_store import SettingsStore
from src.nanoapp.user_directory_manager import is_writable_dir


class ExperimentsDirectoryManager(QObject):
    directoriesChanged = Signal()
    foldersChanged = directoriesChanged
    groupsChanged = directoriesChanged
    currentUserChanged = Signal(str)

    def __init__(self, settings: SettingsStore, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._base_dir = Path(self._settings.baseDir)
        self._current_user = ""
        self._current_directory = ""
        self._directories = []

        self._settings.baseDirChanged.connect(self._on_base_dir_changed)

    def _on_base_dir_changed(self):
        self._base_dir = Path(self._settings.baseDir)
        self.refreshDirectories()

    @Property(str, notify=currentUserChanged)
    def currentUser(self):
        return self._current_user

    @Property(str)
    def currentDirectory(self):
        return self._current_directory

    @Property(str)
    def currentFolder(self):
        return self._current_directory

    @Property(str)
    def currentGroup(self):
        return self._current_directory

    @Property(list, notify=directoriesChanged)
    def directories(self):
        return self._directories

    @Property(list, notify=directoriesChanged)
    def folders(self):
        return self._directories

    @Property(list, notify=directoriesChanged)
    def groups(self):
        return self._directories

    @Slot(str)
    def selectUser(self, username: str):
        username = username.strip()
        if self._current_user != username:
            self._current_user = username
            self.currentUserChanged.emit(username)
        self.refreshDirectories()

    @Slot(str)
    def selectDirectory(self, directory_name: str):
        self._current_directory = directory_name.strip()
        print(f"Selected experiments directory: {self._current_directory}")

    @Slot(str)
    def selectFolder(self, folder_name: str):
        self.selectDirectory(folder_name)

    @Slot(str)
    def selectGroup(self, group_name: str):
        self.selectDirectory(group_name)

    @Slot(str)
    def createDirectory(self, directory_name: str):
        directory_name = directory_name.strip()
        if not directory_name or not self._current_user:
            return

        user_dir = self._base_dir / self._current_user
        if not user_dir.exists():
            user_dir.mkdir(parents=True, exist_ok=True)

        target_dir = user_dir / directory_name
        if not target_dir.exists():
            target_dir.mkdir(parents=True, exist_ok=True)
            self.refreshDirectories()

    @Slot(str)
    def createFolder(self, folder_name: str):
        self.createDirectory(folder_name)

    @Slot(str)
    def createGroup(self, group_name: str):
        self.createDirectory(group_name)

    @Slot(str)
    def deleteDirectory(self, directory_name: str):
        directory_name = directory_name.strip()
        if not directory_name or not self._current_user:
            return

        target_dir = self._base_dir / self._current_user / directory_name
        if target_dir.exists() and target_dir.is_dir():
            shutil.rmtree(target_dir)
            self.refreshDirectories()

    @Slot(str)
    def deleteFolder(self, folder_name: str):
        self.deleteDirectory(folder_name)

    @Slot(str)
    def deleteGroup(self, group_name: str):
        self.deleteDirectory(group_name)

    @Slot()
    def refreshDirectories(self):
        if not self._current_user:
            self._directories = []
            self.directoriesChanged.emit()
            return

        user_dir = self._base_dir / self._current_user
        if not user_dir.exists() or not user_dir.is_dir():
            self._directories = []
            self.directoriesChanged.emit()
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
                    "lastEdited": formatted_date
                })

        new_dirs.sort(key=lambda g: g["name"].lower())

        if new_dirs != self._directories:
            self._directories = new_dirs
            self.directoriesChanged.emit()

    @Slot()
    def refreshFolders(self):
        self.refreshDirectories()

    @Slot()
    def refreshGroups(self):
        self.refreshDirectories()


ExperimentsFolderManager = ExperimentsDirectoryManager
ExperimentGroupManager = ExperimentsDirectoryManager
