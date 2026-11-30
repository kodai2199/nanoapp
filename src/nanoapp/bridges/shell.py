"""The shell bridge: the chosen user and group, the colour scheme and the window size."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from nanoapp_core.settings import FONTS
from nanoapp_core.datafolder import THEMES, SettingsDamaged, User
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp import fonts
from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AppContext

DEFAULT_SIZE = (1120, 720)
MIN_SIZE, MAX_SIZE = 200, 20000
SECTIONS = ("bench", "experiments", "runs")


class Shell(Bridge):
    """Who is working and where. The other bridges follow its signals."""

    userChanged = Signal()
    userNameChanged = Signal()
    groupChanged = Signal()
    sectionChanged = Signal()
    lastGroupChanged = Signal()
    schemeChanged = Signal()
    windowSizeChanged = Signal()
    fontChanged = Signal()
    fontFamilyChanged = Signal()
    dataFolderChanged = Signal()
    userChosen = Signal(str)

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(context, parent)
        self._user: User | None = None
        self._group = ""
        self._section = "bench"
        # The user's last group as it was before the latest `chooseGroup` saved the new one: the
        # bench of a group that is new starts from it.
        self.previous_group = ""
        self._scheme = "system"
        # The scheme chosen with no user: it is what shows whenever no user is chosen.
        self._session_scheme = "system"
        self._font_family = self._family_of(context.settings.font)
        # The gate of the group (the Bench bridge sets it): every way out of an open group asks it.
        self.gate: Callable[[Callable[[], None]], bool] | None = None
        self.fontFamilyChanged.connect(self.apply_font)

    # Python side, for the other bridges.

    def current_user(self) -> User | None:
        """The chosen user as last read, or None."""
        return self._user

    def update_profile(self, **changes: object) -> None:
        """Save the chosen user's profile with ``changes``.

        OSError when it cannot be written; SettingsDamaged, with the file untouched, when it
        exists but cannot be read. Does nothing when there is no user.
        """
        if self._user is None:
            return
        profile = replace(self._user.settings, **changes)
        before = self._get_last_group()
        if "last_project" in changes:
            self.previous_group = before
        self._user = self._context.workspace.save_settings(self._user, profile)
        if self._get_last_group() != before:
            self.lastGroupChanged.emit()

    def gated(self, change: Callable[[], None]) -> bool:
        """Ask the gate to make ``change`` once the open bench has closed safely.

        True: it will be made later (nothing happens now); False: nothing is open, so the caller
        makes the change itself.
        """
        return self.gate is not None and self.gate(change)

    def data_folder_changed(self) -> None:
        """The data folder is another one: leave the user and tell the QML."""
        self.leaveUser()
        self.dataFolderChanged.emit()

    @staticmethod
    def _family_of(font: str) -> str:
        """The family to use for ``font``; the system's when Inter cannot be loaded."""
        system = (
            fonts.system_family()
        )  # first, before any font is set on the application
        return (fonts.load() if font == "inter" else "") or system

    def apply_font(self) -> None:
        from PySide6.QtGui import QGuiApplication

        font = QGuiApplication.font()
        font.setFamily(self._font_family)
        QGuiApplication.setFont(font)

    # Properties.

    def _get_user(self) -> str:
        return "" if self._user is None else self._user.folder.name

    def _get_user_name(self) -> str:
        return "" if self._user is None else self._user.settings.name

    def _get_last_group(self) -> str:
        return "" if self._user is None else self._user.settings.last_project or ""

    def _get_group(self) -> str:
        return self._group

    def _get_section(self) -> str:
        return self._section

    def _get_scheme(self) -> str:
        return self._scheme

    def _get_font(self) -> str:
        return self._context.settings.font

    def _get_font_family(self) -> str:
        return self._font_family

    def _get_width(self) -> int:
        window = self._context.settings.window
        return (window or DEFAULT_SIZE)[0]

    def _get_height(self) -> int:
        window = self._context.settings.window
        return (window or DEFAULT_SIZE)[1]

    def _start(self) -> tuple[str, str]:
        """The user and group to start in (folder, path), each ``""`` when there is none.

        The last user of the settings if still there, else the first user; and that user's last
        group if still there. Nothing is written.
        """
        workspace = self._context.workspace
        try:
            user = None
            last = self._context.settings.last_user
            if last:
                try:
                    user = workspace.user(last)
                except LookupError:
                    pass
            if user is None:
                found = workspace.users()
                user = found[0] if found else None
            if user is None:
                return "", ""
            group = user.settings.last_project or ""
            if group and group not in workspace.projects(user):
                group = ""
            return user.folder.name, group
        except OSError, ValueError:
            return "", ""

    def _get_data_folder(self) -> str:
        return str(self._context.data_folder)

    user = Property(str, _get_user, notify=userChanged)
    userName = Property(str, _get_user_name, notify=userNameChanged)
    group = Property(str, _get_group, notify=groupChanged)
    lastGroup = Property(str, _get_last_group, notify=lastGroupChanged)
    section = Property(str, _get_section, notify=sectionChanged)
    scheme = Property(str, _get_scheme, notify=schemeChanged)
    font = Property(str, _get_font, notify=fontChanged)
    fontFamily = Property(str, _get_font_family, notify=fontFamilyChanged)
    windowWidth = Property(int, _get_width, notify=windowSizeChanged)
    windowHeight = Property(int, _get_height, notify=windowSizeChanged)
    dataFolder = Property(str, _get_data_folder, notify=dataFolderChanged)
    settingsProblem = Property(
        str, lambda self: self._context.settings_problem, constant=True
    )

    def _set_group(self, group: str) -> None:
        if group != self._group:
            self._group = group
            moved = self._section != "bench"
            self._section = (
                "bench"  # a group is opened or left: its first section shows
            )
            self.groupChanged.emit()
            if moved:
                self.sectionChanged.emit()

    def _set_scheme(self, scheme: str) -> None:
        if scheme != self._scheme:
            self._scheme = scheme
            self.schemeChanged.emit()

    # Slots.

    @Slot(result=bool)
    @guarded(False)
    def restore(self) -> bool:
        """Choose the user `_start` names (not its group); whether one was chosen."""
        user, _ = self._start()
        return bool(user) and self._choose(user, remember=False)

    @Slot(str, result=bool)
    @guarded(False)
    def chooseUser(self, folder: str) -> bool:
        """Work as the user in ``folder``: first use writes the profile, the group is cleared.

        With a group open it waits for the bench to close (then ``True``; see `gated`).
        """
        if self._group and self.gated(lambda: self.chooseUser(folder)):
            return True
        return self._choose(folder, remember=True)

    def _choose(self, folder: str, remember: bool) -> bool:
        """`chooseUser`; ``remember`` False (the start) leaves the settings file alone."""
        workspace = self._context.workspace
        try:
            user = workspace.use(workspace.user(folder))
        except LookupError:
            self._fail("not-found", folder)
            return False
        except OSError as error:
            self._os_failed(error)
            return False
        if remember and self._context.settings.last_user != folder:
            self._context.settings.last_user = folder
            self._context.save()
        self._user = user
        self._set_group("")
        self._set_scheme(user.settings.theme)
        self.userChanged.emit()
        self.lastGroupChanged.emit()
        self.userNameChanged.emit()
        self.userChosen.emit(folder)
        return True

    @Slot()
    @guarded()
    def leaveUser(self) -> None:
        """Work as nobody: no user, no group, the scheme chosen for the session."""
        if self._group and self.gated(self.leaveUser):
            return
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
        if user is None or path not in self._context.workspace.projects(user):
            self._fail("not-found", path)
            return False
        if (
            path != self._group
            and self._group
            and self.gated(lambda: self.chooseGroup(path))
        ):
            return True
        try:
            self.update_profile(last_project=path)
        except SettingsDamaged as error:  # the group still holds for the session
            self._fail("damaged-profile", str(error.path))
        self._set_group(path)
        return True

    @Slot(str, result=bool)
    @guarded(False)
    def setSection(self, name: str) -> bool:
        """Show ``"bench"``, ``"experiments"`` or ``"runs"`` of the open group; the live bench is untouched."""
        if name not in SECTIONS:
            self._fail("invalid", name)
            return False
        if name != self._section:
            self._section = name
            self.sectionChanged.emit()
        return True

    @Slot()
    @guarded()
    def leaveGroup(self) -> None:
        """Work in no group (an open bench closes first, see `gated`)."""
        if self._group and self.gated(self.leaveGroup):
            return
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
        except SettingsDamaged as error:  # the scheme still holds for the session
            self._fail("damaged-profile", str(error.path))
        if self._user is None:
            self._session_scheme = value
        self._set_scheme(value)
        return True

    @Slot(str, result=bool)
    @guarded(False)
    def setFont(self, value: str) -> bool:
        """Use ``"inter"`` or ``"system"`` as the typeface; saved in the app settings."""
        if value not in FONTS:
            self._fail("invalid", value)
            return False
        if value != self._context.settings.font:
            self._context.settings.font = value
            self._context.save()
            self.fontChanged.emit()
        family = self._family_of(value)
        if family != self._font_family:
            self._font_family = family
            self.fontFamilyChanged.emit()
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
