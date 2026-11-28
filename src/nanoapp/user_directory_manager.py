import os
import tempfile
import shutil
import threading
from pathlib import Path
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import (
    QObject,
    Slot,
    Signal,
    Property,
    QUrl,
    QLocale
)
from src.nanoapp.settings_store import SettingsStore


def is_writable_dir(target_dir: Path) -> bool:
    """
    Ensures the given Path is a writeable directory.
    """
    if not target_dir.is_dir():
        return False

    try:
        with tempfile.TemporaryFile(dir=target_dir):
            pass
        return True
    except (OSError, PermissionError):
        return False


class UserDirectoryManager(QObject):
    selectedUserChanged = Signal(str)
    usersChanged = Signal()
    userDataSizeReady = Signal(dict)

    def __init__(self, settings: SettingsStore, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._base_dir = Path(self._settings.baseDir)
        self._users = []
        self._selected_user = None
        self._settings.baseDirChanged.connect(self.on_base_dir_updated)
        self.refresh_users()

    def on_base_dir_updated(self):
        self._base_dir = Path(self._settings.baseDir)
        self.refresh_users()

    def refresh_users(self):
        if not self._base_dir.exists():
            self._users = []
            self.usersChanged.emit()
            return

        current_users = []
        for d in self._base_dir.iterdir():
            if is_writable_dir(d):
                current_users.append(d.name)
        current_users.sort()
        if current_users != self._users:
            self._users = current_users
            self.usersChanged.emit()

    @Property(str)
    def currentUser(self):
        return self._selected_user

    @Property(list, notify=usersChanged)
    def users(self):
        return self._users

    @Slot(str)
    def createUser(self, username):
        username = username.strip()
        if not username:
            return

        if username in self._users:
            return

        dir_path = self._base_dir / username
        if not dir_path.exists():
            dir_path.mkdir(parents=True)
            self.refresh_users()

    @Slot(str)
    def selectUser(self, username):
        if self._selected_user == username:
            return
        self._selected_user = username
        self.selectedUserChanged.emit(username)
        print(f"Selected user: {username}")

    @Slot(str)
    def userDataSize(self, username):
        user_path = self._base_dir / username
        if not user_path.exists() or not user_path.is_dir():
            raise FileNotFoundError()
        thread = threading.Thread(
            target=self._compute_user_data_size, args=(username, user_path)
        )
        thread.daemon = True
        thread.start()

    def _compute_user_data_size(self, username, user_path):
        total_count = 0
        total_size = 0
        for root, dirs, files in os.walk(user_path.resolve()):
            total_count += len(dirs) + len(files)

            for f in files:
                file_path = os.path.join(root, f)
                try:
                    if not os.path.islink(file_path):
                        total_size += os.path.getsize(file_path)
                except (OSError, FileNotFoundError):
                    continue

        locale = QLocale()
        total_size = locale.formattedDataSize(total_size)
        self.userDataSizeReady.emit(
            {"username": username, "elements": total_count, "size": total_size}
        )

    @Slot(str)
    def deleteUser(self, username):
        user_path = self._base_dir / username
        if not user_path.exists() or not user_path.is_dir():
            raise FileNotFoundError()
        shutil.rmtree(user_path)
        self.refresh_users()

    @Slot()
    def openBaseDirectory(self):
        base_dir_url = QUrl.fromLocalFile(self._base_dir)
        QDesktopServices.openUrl(base_dir_url)
