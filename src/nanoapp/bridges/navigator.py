"""The navigator bridge: where the window is and what may open or close next.

The window (`Main.qml`, `Shell.qml`, `Overlays.qml`) draws; every decision of where to go lives here:
which screen shows, which sheet or dialog is open (by name), whether one may open, what Esc steps
back to, what going to a run or leaving a project does. A way out of a project or a user still
asks the instruments through the shell's gate (`Shell.gated`), so leaving during a run is decided there.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Signal

from nanoapp.bridges.base import Bridge, action, refuse, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.shell import SECTIONS

# The sheets and dialogs `Overlays.qml` hosts, by the name `open` takes.
SHEETS = (
    "newUser",
    "newProject",
    "renameProject",
    "removeUser",
    "removeProject",
    "settings",
    "help",
    "finder",
    "menu",
    "leaving",
    "queue",
    "nextRun",
)


class Navigator(Bridge):
    """`screen`: select, start, overview, instruments, runs, experiments or experiment (a page open)."""

    opening = Signal(str, "QVariantMap")

    screen = state(str, "start")
    inProject = state(bool, False)
    selecting = state(bool, False)
    # The experiment's page (not its list) shows in the Experiments section.
    showsExperimentPage = state(bool, False)
    # Names of the sheets and dialogs open, in the order they opened.
    sheets = state("QVariantList", [])
    overlayOpen = state(bool, False)
    # "Change user" asked: the users get focus once the project is left.
    toUsers = state(bool, False)
    # What the data folder cannot be used for: nothing can be made in it.
    blocked = state(bool, False)
    # The guide page for the screen in hand (what Help's "Open guide" opens).
    guidePage = state(str, "start")

    def __init__(
        self,
        context: AppContext,
        shell: Any,
        users: Any,
        settings: Any,
        instruments: Any,
        run: Any,
        experiments: Any,
        runs: Any,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._users = users
        self._settings = settings
        self._instruments = instruments
        self._run = run
        self._runs = runs
        self._experiments = experiments
        # The user left the page for the list; opening an experiment or its values brings it back.
        self._page_closed = False
        # Back steps that changed the screen, newest last, for the mouse's forward button:
        # ("page", experiment ref) or ("overview", the section left). Any move that is not
        # a back or a forward step (the place changes by other means) forgets them.
        self._redo: list[tuple[str, str]] = []
        self._moving = False
        self._place: tuple[str, str, str, str] = ("", "", "", "")
        for signal in (
            shell.projectChanged,
            shell.userChanged,
            shell.sectionChanged,
            users.usersChanged,
            run.experimentChanged,
            run.runRefChanged,
            settings.problemChanged,
        ):
            signal.connect(self._refresh)
        experiments.done.connect(self._experiments_done)
        runs.parametersWanted.connect(self._parameters_wanted)
        self._refresh()

    # What follows from the other bridges.

    def _refresh(self) -> None:
        in_project = self._shell.project != ""
        selecting = (
            not in_project and self._shell.user == "" and bool(self._users.users)
        )
        section = self._shell.section
        page = (
            in_project
            and section == "experiments"
            and self._run.experiment.get("ref") is not None
            and not self._page_closed
        )
        if selecting:
            screen = "select"
        elif not in_project:
            screen = "start"
        elif page:
            screen = "experiment"
        else:
            screen = section
        guide = (
            "settings"
            if "settings" in self.sheets
            else "start"
            if not in_project
            else "run"
            if page
            else section
        )
        self.assign(
            screen=screen,
            inProject=in_project,
            selecting=selecting,
            showsExperimentPage=bool(
                self._run.experiment.get("ref") is not None and not self._page_closed
            ),
            blocked=self._settings.problem != "",
            guidePage=guide,
        )
        if in_project and self.toUsers:
            self.toUsers = False
        place = (
            self._shell.project,
            section,
            self._run.experiment.get("ref", "") if page else "",
            self._run.runRef,
        )
        if place != self._place and not self._moving:
            self._redo.clear()
        self._place = place

    def _experiments_done(self, name: str, *_: str) -> None:
        if name == "open":
            self._page_closed = False
            self._refresh()

    def _parameters_wanted(self, *_: Any) -> None:
        self._page_closed = False
        self._refresh()

    # Sheets and dialogs.

    @action("open", str, "QVariantMap", result=bool, nothing=False)
    def open(self, name: str, args: dict | None = None) -> bool:
        """Open the sheet or dialog `name` (with `args` for it) if it may open now; whether it did.
        An unknown name is refused; one that may not (no data folder, a project open) is not."""
        if name not in SHEETS:
            refuse("invalid-value", value=name)
        if name in self.sheets:
            return False
        if not self._may_open(name):
            return False
        self.opening.emit(name, dict(args or {}))
        return True

    def _may_open(self, name: str) -> bool:
        if name == "newUser":
            return not self.blocked
        if name == "newProject":
            return not (self.inProject or self._shell.user == "" or self.blocked)
        if name == "renameProject":
            return not (self.inProject or self.blocked)
        if name in ("queue", "nextRun"):
            return self.inProject
        return True

    @action("shown", str, bool)
    def shown(self, name: str, opened: bool) -> None:
        """`Overlays.qml` says the sheet `name` opened or closed (it may close itself)."""
        if name not in SHEETS:
            refuse("invalid-value", value=name)
        sheets = [one for one in self.sheets if one != name]
        if opened:
            sheets.append(name)
        self.assign(sheets=sheets, overlayOpen=bool(sheets))
        self._refresh()

    # Where to go.

    @action("chooseSection", str, result=bool, nothing=False)
    def chooseSection(self, name: str) -> bool:
        """Show a section of the open project; a name that is none is refused."""
        if name not in SECTIONS:
            refuse("invalid-value", value=name)
        return bool(self._shell.setSection(name))

    @action("showRun")
    def showRun(self) -> None:
        """The run bar's "Show": the page of the run's experiment (opened again when the form
        shows another one); nothing outside a project."""
        if not self.inProject:
            return
        run = self._run
        if run.runRef != "" and not run.runShown:
            self._experiments_open(run.runRef)
        self.showPage()

    @action("showPage")
    def showPage(self) -> None:
        """The Experiments section with the experiment's page, not its list."""
        self._page_closed = False
        self._shell.setSection("experiments")
        self._refresh()

    def _experiments_open(self, ref: str) -> None:
        self._experiments.open(ref)

    @action("backStep", result=str, nothing="")
    def backStep(self) -> str:
        """What Esc or Alt+Left comes to once the screen itself has nothing to step back: the page
        closes to its list ("page"), a section goes back to the overview ("overview"), the overview
        leaves the project ("leave"). Nothing ("") outside a project."""
        if not self.inProject:
            return ""
        if self._shell.section == "experiments" and self.showsExperimentPage:
            return "page"
        if self._shell.section != "overview":
            return "overview"
        return "leave"

    @action("goBack", result=str, nothing="")
    def goBack(self) -> str:
        """Take the `backStep` that changes the screen ("page", "overview") and
        remember it for `forwardStep`; "leave" is for the window (it goes through the
        instruments) and is never remembered. Returns the step ("" outside a project)."""
        step = self.backStep()
        if step == "page":
            self._redo.append(("page", self._run.experiment.get("ref", "")))
            self._move(self.closePage)
        elif step == "overview":
            self._redo.append(("overview", self._shell.section))
            self._move(lambda: self._shell.setSection("overview"))
        return step

    @action("forwardStep", result=str, nothing="")
    def forwardStep(self) -> str:
        """Redo the latest back step: open that experiment's page again, or return to
        that section. Returns what it did ("page", "overview"); nothing to redo, ""."""
        if not self.inProject or not self._redo:
            return ""
        step, where = self._redo.pop()
        if step == "page":
            self._move(lambda: self._experiments_open(where))
        else:
            self._move(lambda: self._shell.setSection(where))
        return step

    def _move(self, go: Any) -> None:
        """Run a back or forward step: it does not forget the steps remembered."""
        self._moving = True
        try:
            go()
            self._refresh()
        finally:
            self._moving = False

    @action("sidebarStep", result=str, nothing="")
    def sidebarStep(self) -> str:
        """What the side bar's last row comes to: "leave" from the overview, else "overview"."""
        if not self.inProject:
            return ""
        return "leave" if self._shell.section == "overview" else "overview"

    @action("closePage")
    def closePage(self) -> None:
        """The experiment's page goes back to the list (the form is kept by the run bridge)."""
        self._page_closed = True
        self._refresh()

    @action("leaveProject", bool)
    def leaveProject(self, toUsers: bool = False) -> None:
        """Leave the project through the instruments (it zeroes outputs first and may ask); `toUsers`
        says the users get focus afterwards."""
        self.toUsers = toUsers
        self._instruments.leave()

    @action("clearToUsers")
    def clearToUsers(self) -> None:
        self.toUsers = False

    @action("switchUser", bool, result=bool, nothing=False)
    def switchUser(self, entering: bool) -> bool:
        """Back to the screen of users; not from a project, with no user chosen, or while the
        projects are still sliding in (`entering`). Whether it went."""
        if self.inProject or self._shell.user == "" or entering:
            return False
        self._shell.leaveUser()
        return True

    @action("chooseUser", str, bool, result=bool, nothing=False)
    def chooseUser(self, folder: str, toProjects: bool) -> bool:
        """A user picked in the side bar: choose it. True when the window must move focus itself
        (the user is the one chosen already and the projects were asked for)."""
        if folder != self._shell.user:
            self._shell.chooseUser(folder)
            return False
        return toProjects

    @action("openRun", str, str)
    def openRun(self, project: str, folder: str) -> None:
        """A run the finder found: in All projects, without leaving the project in hand."""
        if not self.inProject and not self._shell.chooseProject(project):
            return
        self._runs.scope = "all"
        self._shell.setSection("runs")
        self._runs.open(folder)

    @action("showRunsOf", str, result=bool, nothing=False)
    def showRunsOf(self, project: str) -> bool:
        """The notice's "Show": the Runs of `project` (chosen first); whether they show."""
        if project == "":
            return False
        if self._shell.project != project:
            self._shell.chooseProject(project)
        if self._shell.project != project:
            return False
        self._runs.scope = "project"
        self._shell.setSection("runs")
        return True
