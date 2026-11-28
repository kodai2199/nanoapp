"""The shell bridge: the chosen user and group, the colour scheme and the window size."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_core.workspace import THEMES, ProfileDamaged, User
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AppContext

DEFAULT_SIZE = (960, 640)
MIN_SIZE, MAX_SIZE = 200, 20000


class Shell(Bridge):
    """Who is working and where. The other bridges follow its signals."""

    userChanged = Signal()
    userNameChanged = Signal()
    groupChanged = Signal()
    lastGroupChanged = Signal()
    schemeChanged = Signal()
    windowSizeChanged = Signal()
    dataFolderChanged = Signal()
    userChosen = Signal(str)

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(context, parent)
        self._user: User | None = None
        self._group = ""
        self._scheme = "system"
        # The scheme chosen with no user: it is what shows whenever no user is chosen.
        self._session_scheme = "system"

    # Python side, for the other bridges.

    def current_user(self) -> User | None:
        """The chosen user as last read, or None."""
        return self._user

    def update_profile(self, **changes: object) -> None:
        """Save the chosen user's profile with ``changes``.

        OSError when it cannot be written; ProfileDamaged, with the file untouched, when it
        exists but cannot be read. Does nothing when there is no user.
        """
        if self._user is None:
            return
        profile = replace(self._user.profile, **changes)
        before = self._get_last_group()
        self._user = self._context.workspace.save_profile(self._user, profile)
        if self._get_last_group() != before:
            self.lastGroupChanged.emit()

    def data_folder_changed(self) -> None:
        """The data folder is another one: leave the user and tell the QML."""
        self.leaveUser()
        self.dataFolderChanged.emit()

    # Properties.

    def _get_user(self) -> str:
        return "" if self._user is None else self._user.folder.name

    def _get_user_name(self) -> str:
        return "" if self._user is None else self._user.profile.name

    def _get_last_group(self) -> str:
        return "" if self._user is None else self._user.profile.last_group or ""

    def _get_group(self) -> str:
        return self._group

    def _get_scheme(self) -> str:
        return self._scheme

    def _get_width(self) -> int:
        window = self._context.settings.window
        return (window or DEFAULT_SIZE)[0]

    def _get_height(self) -> int:
        window = self._context.settings.window
        return (window or DEFAULT_SIZE)[1]

    def _get_data_folder(self) -> str:
        return str(self._context.data_folder)

    user = Property(str, _get_user, notify=userChanged)
    userName = Property(str, _get_user_name, notify=userNameChanged)
    group = Property(str, _get_group, notify=groupChanged)
    lastGroup = Property(str, _get_last_group, notify=lastGroupChanged)
    scheme = Property(str, _get_scheme, notify=schemeChanged)
    windowWidth = Property(int, _get_width, notify=windowSizeChanged)
    windowHeight = Property(int, _get_height, notify=windowSizeChanged)
    dataFolder = Property(str, _get_data_folder, notify=dataFolderChanged)
    settingsProblem = Property(
        str, lambda self: self._context.settings_problem, constant=True
    )

    def _set_group(self, group: str) -> None:
        if group != self._group:
            self._group = group
            self.groupChanged.emit()

    def _set_scheme(self, scheme: str) -> None:
        if scheme != self._scheme:
            self._scheme = scheme
            self.schemeChanged.emit()

    # Slots.

    @Slot(str, result=bool)
    @guarded(False)
    def chooseUser(self, folder: str) -> bool:
        """Work as the user in ``folder``: first use writes the profile, the group is cleared."""
        workspace = self._context.workspace
        try:
            user = workspace.use(workspace.user(folder))
        except LookupError:
            self._fail("not-found", folder)
            return False
        except OSError as error:
            self._os_failed(error)
            return False
        self._context.settings.last_user = folder
        self._context.save()
        self._user = user
        self._set_group("")
        self._set_scheme(user.profile.theme)
        self.userChanged.emit()
        self.lastGroupChanged.emit()
        self.userNameChanged.emit()
        self.userChosen.emit(folder)
        return True

    @Slot()
    @guarded()
    def leaveUser(self) -> None:
        """Work as nobody: no user, no group, the scheme chosen for the session."""
        if self._user is not None:
            self._user = None
            self.userChanged.emit()
            self.lastGroupChanged.emit()
            self.userNameChanged.emit()
        self._set_group("")
        self._set_scheme(self._session_scheme)

    @Slot(str, result=bool)
    @guarded(False)
    def chooseGroup(self, path: str) -> bool:
        """Work in ``path``, one of the user's groups; remembered in the profile."""
        user = self._user
        if user is None or path not in self._context.workspace.groups(user):
            self._fail("not-found", path)
            return False
        try:
            self.update_profile(last_group=path)
        except ProfileDamaged as error:  # the group still holds for the session
            self._fail("damaged-profile", str(error.path))
        self._set_group(path)
        return True

    @Slot()
    @guarded()
    def leaveGroup(self) -> None:
        """Work in no group."""
        self._set_group("")

    @Slot(str, result=bool)
    @guarded(False)
    def setScheme(self, value: str) -> bool:
        """Use ``"system"``, ``"light"`` or ``"dark"``; kept in the profile when there is a user."""
        if value not in THEMES:
            self._fail("invalid", value)
            return False
        try:
            self.update_profile(theme=value)
        except ProfileDamaged as error:  # the scheme still holds for the session
            self._fail("damaged-profile", str(error.path))
        if self._user is None:
            self._session_scheme = value
        self._set_scheme(value)
        return True

    @Slot(int, int)
    @guarded()
    def saveWindowSize(self, width: int, height: int) -> None:
        """Remember the window's size; a size outside 200 to 20000 is ignored."""
        if not (MIN_SIZE <= width <= MAX_SIZE and MIN_SIZE <= height <= MAX_SIZE):
            return
        if self._context.settings.window == (width, height):
            return
        self._context.settings.window = (width, height)
        self._context.save()
        self.windowSizeChanged.emit()
