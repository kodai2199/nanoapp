"""The shell bridge: the chosen user and project, the colour scheme and the window size."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from nanoapp_core.datafolder import LANDINGS, THEMES, SettingsDamaged, User
from nanoapp_core.settings import FONTS
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp import __version__, fonts
from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AppContext

DEFAULT_SIZE = (1120, 720)
MIN_SIZE, MAX_SIZE = 200, 20000
SECTIONS = ("overview", "bench", "experiments", "runs")
# The guide the app ships (plain HTML, opened in the browser); none yet, so Help has no row for it.
GUIDE_FILE = Path(__file__).resolve().parent.parent / "guide" / "index.html"
# The pages of the guide's "use" part that Help opens, by the screen in hand.
GUIDE_PAGES = ("start", "bench", "experiments", "run", "runs", "settings")


class Shell(Bridge):
    """Who is working and where. The other bridges follow its signals."""

    userChanged = Signal()
    userNameChanged = Signal()
    projectChanged = Signal()
    sectionChanged = Signal()
    lastProjectChanged = Signal()
    landingChanged = Signal()
    schemeChanged = Signal()
    windowSizeChanged = Signal()
    fontChanged = Signal()
    fontFamilyChanged = Signal()
    dataFolderChanged = Signal()
    userChosen = Signal(str)

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(context, parent)
        self._user: User | None = None
        self._project = ""
        self._section = "overview"
        # the section each user was last in, by user folder: what "last" opens.
        self._left: dict[str, str] = {}
        # The user's last project as it was before the latest `chooseProject` saved the new one: the
        # bench of a project that is new starts from it.
        self.previous_project = ""
        self._scheme = "system"
        # The scheme chosen with no user: it is what shows whenever no user is chosen.
        self._session_scheme = "system"
        self._font_family = self._family_of(context.settings.font)
        # The gate of the project (the Bench bridge sets it): every way out of an open project asks it.
        self.gate: Callable[[Callable[[], None]], bool] | None = None
        self.fontFamilyChanged.connect(self.apply_font)

    # Python side, for the other bridges.

    def current_user(self) -> User | None:
        """The chosen user as last read, or None."""
        return self._user

    def update_settings(self, **changes: object) -> None:
        """Save the chosen user's settings with ``changes``.

        OSError when it cannot be written; SettingsDamaged, with the file untouched, when it
        exists but cannot be read. Does nothing when there is no user.
        """
        if self._user is None:
            return
        settings = replace(self._user.settings, **changes)
        before = self._get_last_project()
        landing = self._get_landing()
        if "last_project" in changes:
            self.previous_project = before
        self._user = self._context.data_folder.save_settings(self._user, settings)
        if self._get_last_project() != before:
            self.lastProjectChanged.emit()
        if self._get_landing() != landing:
            self.landingChanged.emit()

    def adopt_user(self, user: User, renamed: tuple[str, str] | None = None) -> None:
        """Take ``user`` as the chosen user's settings, saved by another bridge (nothing is written).

        ``renamed`` is ``(old, new)`` when a project was renamed: the previous project follows it.
        """
        before = self._user
        if before is None or before.folder != user.folder:
            return
        self._user = user
        if renamed is not None and self.previous_project == renamed[0]:
            self.previous_project = renamed[1]
        if user.settings.last_project != before.settings.last_project:
            self.lastProjectChanged.emit()
        if user.settings.landing != before.settings.landing:
            self.landingChanged.emit()
        if user.settings.name != before.settings.name:
            self.userNameChanged.emit()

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

    def _get_last_project(self) -> str:
        return "" if self._user is None else self._user.settings.last_project or ""

    def _get_landing(self) -> str:
        return "overview" if self._user is None else self._user.settings.landing

    def _get_project(self) -> str:
        return self._project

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
        """The user and project to start in (folder, path), each ``""`` when there is none.

        The last user of the settings if still there, else the first user; and that user's last
        project if still there. Nothing is written.
        """
        data_folder = self._context.data_folder
        try:
            user = None
            last = self._context.settings.last_user
            if last:
                try:
                    user = data_folder.user(last)
                except LookupError:
                    pass
            if user is None:
                found = data_folder.users()
                user = found[0] if found else None
            if user is None:
                return "", ""
            project = user.settings.last_project or ""
            if project and project not in data_folder.projects(user):
                project = ""
            return user.folder.name, project
        except OSError, ValueError:
            return "", ""

    def _get_guide_file(self) -> str:
        """The guide's file when one ships, else ``""``."""
        return str(GUIDE_FILE) if GUIDE_FILE.is_file() else ""

    def _get_data_folder(self) -> str:
        return str(self._context.data_folder.path)

    user = Property(str, _get_user, notify=userChanged)
    userName = Property(str, _get_user_name, notify=userNameChanged)
    project = Property(str, _get_project, notify=projectChanged)
    lastProject = Property(str, _get_last_project, notify=lastProjectChanged)
    landing = Property(str, _get_landing, notify=landingChanged)
    section = Property(str, _get_section, notify=sectionChanged)
    scheme = Property(str, _get_scheme, notify=schemeChanged)
    font = Property(str, _get_font, notify=fontChanged)
    fontFamily = Property(str, _get_font_family, notify=fontFamilyChanged)
    windowWidth = Property(int, _get_width, notify=windowSizeChanged)
    windowHeight = Property(int, _get_height, notify=windowSizeChanged)
    dataFolder = Property(str, _get_data_folder, notify=dataFolderChanged)
    guideFile = Property(str, lambda self: self._get_guide_file(), constant=True)
    version = Property(str, lambda self: __version__, constant=True)
    settingsProblem = Property(
        str, lambda self: self._context.settings_problem, constant=True
    )

    def _set_project(self, project: str) -> None:
        if project != self._project:
            self._project = project
            section = self._landing_section() if project else "overview"
            moved = self._section != section
            self._section = section  # a project is opened or left
            self.projectChanged.emit()
            if moved:
                self.sectionChanged.emit()

    def _landing_section(self) -> str:
        """The section a project opens on: the user's choice, "last" being the one left."""
        if self._user is None:
            return "overview"
        landing = self._user.settings.landing
        if landing == "last":
            return self._left.get(self._user.folder.name, "overview")
        return landing if landing in SECTIONS else "overview"

    def _set_scheme(self, scheme: str) -> None:
        if scheme != self._scheme:
            self._scheme = scheme
            self.schemeChanged.emit()

    # Slots.

    @Slot(result=bool)
    @guarded(False)
    def restore(self) -> bool:
        """Choose the user `_start` names (not its project); whether one was chosen."""
        user, _ = self._start()
        return bool(user) and self._choose(user, remember=False)

    @Slot(str, result=bool)
    @guarded(False)
    def chooseUser(self, folder: str) -> bool:
        """Work as the user in ``folder``: first use writes the settings, the project is cleared.

        With a project open it waits for the bench to close (then ``True``; see `gated`).
        """
        if self._project and self.gated(lambda: self.chooseUser(folder)):
            return True
        return self._choose(folder, remember=True)

    def _choose(self, folder: str, remember: bool) -> bool:
        """`chooseUser`; ``remember`` False (the start) leaves the settings file alone."""
        data_folder = self._context.data_folder
        try:
            user = data_folder.use(data_folder.user(folder))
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
        self._set_project("")
        self._set_scheme(user.settings.theme)
        self.landingChanged.emit()
        self.userChanged.emit()
        self.lastProjectChanged.emit()
        self.userNameChanged.emit()
        self.userChosen.emit(folder)
        return True

    @Slot()
    @guarded()
    def leaveUser(self) -> None:
        """Work as nobody: no user, no project, the scheme chosen for the session."""
        if self._project and self.gated(self.leaveUser):
            return
        if self._user is not None:
            self._user = None
            self.landingChanged.emit()
            self.userChanged.emit()
            self.lastProjectChanged.emit()
            self.userNameChanged.emit()
        self._set_project("")
        self._set_scheme(self._session_scheme)

    @Slot(str, result=bool)
    @guarded(False)
    def chooseProject(self, path: str) -> bool:
        """Work in ``path``, one of the user's projects; remembered in the settings."""
        user = self._user
        if user is None or path not in self._context.data_folder.projects(user):
            self._fail("not-found", path)
            return False
        if (
            path != self._project
            and self._project
            and self.gated(lambda: self.chooseProject(path))
        ):
            return True
        try:
            self.update_settings(last_project=path)
        except SettingsDamaged as error:  # the project still holds for the session
            self._fail("damaged-user-settings", str(error.path))
        self._set_project(path)
        return True

    @Slot(str, result=bool)
    @guarded(False)
    def setSection(self, name: str) -> bool:
        """Show ``"overview"``, ``"bench"``, ``"experiments"`` or ``"runs"`` of the open project; the live bench is untouched."""
        if name not in SECTIONS:
            self._fail("invalid", name)
            return False
        if self._project and self._user is not None:
            self._left[self._user.folder.name] = name
        if name != self._section:
            self._section = name
            self.sectionChanged.emit()
        return True

    @Slot(str, result=bool)
    @guarded(False)
    def setLanding(self, value: str) -> bool:
        """Open projects on ``value``, one of `LANDINGS`; kept in the user's settings."""
        if value not in LANDINGS:
            self._fail("invalid", value)
            return False
        try:
            self.update_settings(landing=value)
        except SettingsDamaged as error:
            self._fail("damaged-user-settings", str(error.path))
            return False
        return self._user is not None

    @Slot()
    @guarded()
    def leaveProject(self) -> None:
        """Work in no project (an open bench closes first, see `gated`)."""
        if self._project and self.gated(self.leaveProject):
            return
        self._set_project("")

    @Slot(str, result=bool)
    @guarded(False)
    def setScheme(self, value: str) -> bool:
        """Use ``"system"``, ``"light"`` or ``"dark"``; kept in the settings when there is a user."""
        if value not in THEMES:
            self._fail("invalid", value)
            return False
        try:
            self.update_settings(theme=value)
        except SettingsDamaged as error:  # the scheme still holds for the session
            self._fail("damaged-user-settings", str(error.path))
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

    def _guide_page(self, page: str) -> Path:
        """The guide's file for ``page``, in the app's language when that language has it, else English.

        An unknown or empty ``page`` gives the language's index (English's if it has none).
        """
        root = GUIDE_FILE.parent
        language = self._context.language or "en"
        if page in GUIDE_PAGES:
            for code in (language, "en"):
                found = root / code / "use" / f"{page}.html"
                if found.is_file():
                    return found
        for code in (language, "en"):
            found = root / code / "index.html"
            if found.is_file():
                return found
        return GUIDE_FILE

    @Slot(str)
    @guarded()
    def openGuide(self, page: str) -> None:
        """Open the guide page of the screen in hand in the system's browser (through `Settings`'s `open_folder`).

        ``page`` is one of `GUIDE_PAGES`; any other opens the guide's front page.
        """
        from nanoapp.bridges import settings

        if not self._get_guide_file():
            self._fail("not-found", str(GUIDE_FILE))
            return
        target = self._guide_page(page)
        if not settings.open_folder(target):
            self._fail("os-error", str(target))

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
