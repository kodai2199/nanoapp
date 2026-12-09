pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The window: one frame in every state. The side bar on the left, the header, the body and the status line
// on the right; the finder, the menus, the sheet and the dialogs float above it. What is on screen follows
// `Shell`: a project in it means the bench, none means the start.
ApplicationWindow {
    id: win

    // Set by `app.main` (not by tests and pictures): show the startup screen over the window.
    property bool splash: false
    // The window drew a frame: the startup screen may go.
    property bool drawn: false
    readonly property bool inProject: Shell.project !== ""
    // The screen of users: no project, no user chosen, and there are users to choose from (none: the welcome).
    readonly property bool selecting: !win.inProject && Shell.user === "" && Users.users.length > 0
    // The user last chosen in this session: the screen of users shows it highlighted when it comes back.
    property string previousUser
    // The window draws its own title bar and frame (Windows, Linux). On macOS the system keeps the
    // traffic lights, moving and resizing, and our content extends under its bar. The one place
    // this is decided; `Theme` and the title bar controls follow it.
    readonly property bool ownFrame: !(Qt.platform.os === "osx" || Qt.platform.os === "macos")
    // The height of the system's title bar over our content, as Qt reports it (0 off macOS, or when it knows none).
    readonly property int safeTop: SafeArea.margins.top
    readonly property bool overlayOpen: newUser.opened || newProject.opened || renameProject.opened || removeUser.opened
        || removeProject.opened || settings.opened || help.opened || finder.opened || menu.opened || bench.overlayOpen
        || runsScreen.overlayOpen || experimentPage.overlayOpen || leavingSheet.opened
    // A failure outside a dialog, as a sentence.
    // The data folder cannot be used: nothing can be made in it.
    readonly property bool blocked: Settings.problem !== ""
    property string message
    property var found: []
    property var menuTarget
    // One line in the status line for a change that was made (it goes after a while), and the
    // project its "Show" opens the Runs of ("" for none).
    property string notice
    property string noticeProject

    function fail(code, detail, own) {
        const sentence = Messages.text(code, detail)
        if (settings.opened)
            settings.message = sentence
        else if (own === "users" && newUser.opened)
            newUser.error = sentence
        else if (own === "projects" && newProject.opened)
            newProject.error = sentence
        else if (own === "projects" && renameProject.opened)
            renameProject.error = sentence
        else
            win.message = sentence
        // What it names is gone: show the lists as they are now.
        if (code === "not-found")
            win.readAgain()
    }

    function readAgain() {
        Settings.refreshProblem()
        Users.refresh()
        Projects.refresh()
        Finder.refresh()
    }

    // The rule of the focus: after every change of state (a user or project chosen or left, an
    // overlay closed, a list changed, the data folder changed, a row or card removed) it goes to
    // the main item of the state now shown: the current card of the projects, the Bench row inside
    // a project, the main button of the welcome; with a ring when the focus last came by keyboard.
    property bool byKeyboard: true

    function focusMain() {
        // Behind the sheet of a way out under way, or an open menu a late move would find, nothing
        // takes focus (it settles when it closes).
        if (leavingSheet.opened || menu.opened)
            return
        const reason = win.byKeyboard ? Qt.TabFocusReason : Qt.MouseFocusReason
        if (win.selecting) {
            select.focusMain(reason)
        } else if (win.inProject && Shell.section === "overview") {
            if (!overview.focusMain(reason))
                nav.focusSection(reason)
        } else if (win.inProject && Shell.section === "runs") {
            if (!runsScreen.focusMain(reason))
                nav.focusSection(reason)
        } else if (win.inProject && Shell.section === "experiments") {
            if (!win.sectionScreen.focusMain(reason))
                nav.focusSection(reason)
        } else if (win.inProject) {
            // Behind the sheet that brings outputs to zero nothing takes the focus.
            if (!bench.leaving && !bench.focusMain(reason))
                nav.focusBench(reason)
        } else if (win.toUsers) {
            nav.focusChosen(reason)
        } else if (!start.entering)
            start.focusMain(reason)
    }

    // Whether the Experiments section shows an experiment's page instead of the list: an experiment is open
    // (`Run.experiment.ref`) and the user did not go back to the list since it was opened. `Run` has no
    // slot that closes the experiment, so Esc sets `pageClosed`; opening one (`Experiments.done("open")`, or
    // `Runs.parametersWanted`: use a past run's parameters) resets it.
    property bool pageClosed: false
    readonly property bool showsExperimentPage: Run.experiment.ref !== undefined && !win.pageClosed

    // A run goes or a queue is on; the run bar shows then, on every screen but the run's own page.
    readonly property bool runGoing: Run.busy || Queue.on
    readonly property bool onRunPage: win.inProject && Shell.section === "experiments" && win.showsExperimentPage

    // Show on the run bar: the run's page.
    function showRun() {
        if (!win.inProject)
            return
        if (Run.runRef !== "" && !Run.runShown)
            Experiments.open(Run.runRef)
        win.pageClosed = false
        win.chooseSection("experiments") // lint-ok: code, not shown
    }

    // The section of the project that is shown: its screen.
    readonly property var sectionScreen: Shell.section === "overview" ? overview
        : Shell.section === "runs" ? runsScreen
        : Shell.section === "experiments" ? (win.showsExperimentPage ? experimentPage : experiments) : bench

    // The guide page of the screen in hand (what Help's Open guide opens).
    readonly property string guidePage: settings.opened ? "settings"  // lint-ok: guide page names, not shown
        : !win.inProject ? "start"  // lint-ok: guide page names, not shown
        : win.onRunPage ? "run"  // lint-ok: guide page names, not shown
        : Shell.section

    // The key of each "Go to ..." command in the finder.
    readonly property var sectionKeys: ({ "section-bench": KeyLabels.ctrl1, "section-experiments": KeyLabels.ctrl2, "section-runs": KeyLabels.ctrl3 })  // lint-ok: command ids, not shown

    function chooseSection(name) {
        Shell.setSection(name)
        win.changed()
    }

    // Esc, Alt+Left: one step back; the first screen of a section leaves the project.
    function back() {
        if (Shell.section === "runs" && runsScreen.back())
            return
        if (Shell.section === "experiments" && !win.showsExperimentPage && experiments.back())
            return
        if (Shell.section === "experiments" && win.showsExperimentPage) {
            experimentPage.details.commit()
            win.pageClosed = true
            win.changed()
            return
        }
        // A section goes back to the overview; the overview leaves the project.
        if (Shell.section !== "overview") {
            win.chooseSection("overview") // lint-ok: a code, not shown
            return
        }
        win.leaveProject()
    }

    // The side bar's last row: the overview from a section, the projects from the overview.
    function backRow() {
        if (Shell.section === "overview")
            win.leaveProject()
        else
            win.chooseSection("overview") // lint-ok: a code, not shown
    }

    // Does the focus sit on something that can be used, in the frame?
    function focusUsable() {
        const item = win.activeFocusItem
        if (!item || !item.visible || !item.enabled)
            return false
        for (let parent = item; parent; parent = parent.parent) {
            if (parent === frame)
                return true
        }
        return false
    }

    // The state changed: the focus goes to its main item, once the bindings have settled.
    function changed() {
        Qt.callLater(win.focusMain)
    }

    // A list or a screen changed and nothing asked for the focus: it moves only when it lost its place.
    function settle() {
        if (!win.overlayOpen && !win.focusUsable())
            win.focusMain()
    }

    // No user is chosen on its own (not at start, not after one was removed or the folder changed): the
    // screen of users shows. The lists are read again and the focus goes to what is shown.
    function ensureUser() {
        Users.refresh()
        win.changed()
    }

    // The card of a user was chosen on the screen of users: choose, then the screen slides out and the
    // Projects slide in.
    function chooseFromSelect(folder) {
        select.beginLeave()
        if (Shell.chooseUser(folder)) {
            start.enter()
            select.playLeave()
        } else {
            select.cancelLeave()
        }
        win.changed()
    }

    // Esc, "Switch user": back to the screen of users.
    function switchUser() {
        if (win.inProject || Shell.user === "" || start.entering)
            return
        Shell.leaveUser()
        win.changed()
    }

    function askNewUser() {
        if (win.blocked)
            return
        win.message = ""
        newUser.open()
    }

    function askNewProject() {
        if (win.inProject || Shell.user === "" || win.blocked)
            return
        win.message = ""
        newProject.open()
    }

    function say(text, project) {
        win.notice = text
        win.noticeProject = project ?? ""
        noticeTimer.restart()
    }

    function leaf(path) {
        return path.substring(path.lastIndexOf("/") + 1)
    }

    // "Show" of the notice: the runs of the project the runs went to.
    function showNotice() {
        const path = win.noticeProject
        win.notice = ""
        win.noticeProject = ""
        if (path === "")
            return
        if (Shell.project !== path)
            Shell.chooseProject(path)
        if (Shell.project === path) {
            Runs.scope = "project" // lint-ok: a scope code, not shown
            Shell.setSection("runs") // lint-ok: a section code, not shown
        }
        win.changed()
    }

    // A run of the finder opens here, in All projects, without leaving the open project (Q4).
    function openRun(entry) {
        if (!win.inProject && !Shell.chooseProject(entry.project))
            return
        Runs.scope = "all" // lint-ok: a scope code, not shown
        Shell.setSection("runs") // lint-ok: a section code, not shown
        Runs.open(entry.folder)
    }

    function askRenameProject(row) {
        if (win.inProject || win.blocked || !row)
            return
        win.message = ""
        renameProject.path = row.path
        renameProject.name = row.name
        renameProject.open()
    }

    function askRemoveUser(row) {
        win.message = ""
        const runs = Users.runCount(row.folder)
        if (win.message !== "")
            return
        removeUser.folder = row.folder
        removeUser.name = row.name
        removeUser.runs = runs
        removeUser.open()
    }

    function askRemoveProject(row) {
        win.message = ""
        const runs = Projects.runCount(row.path)
        if (win.message !== "")
            return
        removeProject.path = row.path
        removeProject.name = row.name
        removeProject.runs = runs
        removeProject.open()
    }

    function openUserMenu(row, anchor, where) {
        win.menuTarget = { kind: "user", row: row }
        menu.items = [
            { id: "show", text: qsTr("Show in the file manager"), iconName: "external-link" },  // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to trash"), keys: [KeyLabels.del], danger: true, iconName: "trash-2" },  // lint-ok: trash are codes or formats, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
        menu.openAt(anchor, where)
    }

    function openProjectMenu(row, anchor, where) {
        win.menuTarget = { kind: "project", row: row }
        menu.items = [
            { id: "open", text: qsTr("Open"), keys: [KeyLabels.enter], iconName: "folder-open" },  // lint-ok: open are codes or formats, not shown
            { id: "rename", text: qsTr("Rename…"), keys: [KeyLabels.f2], iconName: "pencil" }, // lint-ok: the id rename of a menu entry, not shown
            { id: "show", text: qsTr("Show in the file manager"), iconName: "external-link" },  // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to trash"), keys: [KeyLabels.del], danger: true, iconName: "trash-2" },  // lint-ok: trash are codes or formats, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
        menu.openAt(anchor, where)
    }

    // A side bar section row: where a project opens, and a way in.
    function openSectionMenu(name, title, keys, anchor, where) {
        win.menuTarget = { kind: "section", name: name }
        menu.items = [
            { id: "landing", text: qsTr("Open this when a project opens"), checked: Shell.landing === name },  // lint-ok: id landing of menu entry, not shown
            { id: "go", text: qsTr("Go to %1").arg(title), keys: keys, iconName: "chevron-right" }  // lint-ok: id go of menu entry, not shown
        ]
        menu.openAt(anchor, where)
    }

    // The card of the user and the project: the way out of the project, or to the users.
    function openCardMenu(anchor, where) {
        win.menuTarget = { kind: "card" }
        menu.items = [
            { id: "projects", text: qsTr("All projects"), keys: [KeyLabels.esc], iconName: "arrow-left" },  // lint-ok: projects are codes or formats, not shown
            { id: "user", text: qsTr("Change user"), iconName: "users" }  // lint-ok: user are codes or formats, not shown
        ]
        menu.openAt(anchor, where)
    }

    // Set by "Change user": the users get the focus once the project is left.
    property bool toUsers: false
    // What the card's menu chose, done once the menu is closed (it gives the focus back to the card
    // when it closes, and the card is gone by then).
    property string cardChoice

    function afterMenu() {
        const id = win.cardChoice
        win.cardChoice = ""
        if (id === "")
            return
        win.toUsers = id === "user"
        win.leaveProject()
    }

    function runMenu(id) {
        const target = win.menuTarget
        if (!target)
            return
        if (target.kind === "section") {
            if (id === "landing")
                Shell.setLanding(Shell.landing === target.name ? "overview" : target.name)  // lint-ok: codes, not shown
            else if (id === "go")
                win.chooseSection(target.name)
        } else if (target.kind === "card") {
            win.cardChoice = id
            if (!menu.visible)
                win.afterMenu()
        } else if (id === "show")
            target.kind === "user" ? Users.openFolder(target.row.folder) : Projects.openFolder(target.row.path)
        else if (id === "trash")
            target.kind === "user" ? win.askRemoveUser(target.row) : win.askRemoveProject(target.row)
        else if (id === "open")
            Shell.chooseProject(target.row.path)
        else if (id === "rename")
            win.askRenameProject(target.row)
    }

    // The user was picked in the side bar: choose and go on to the projects.
    function chooseUser(folder, toProjects) {
        if (folder !== Shell.user)
            Shell.chooseUser(folder)
        else if (toProjects)
            win.changed()
    }

    // Always through the bench: it brings outputs to zero first, and the sheet shows it.
    function leaveProject() {
        Bench.leave()
    }

    // A run opened in the Runs section, and over: its exports are the ones to offer.
    readonly property bool runsOpened: Shell.section === "runs" && Runs.opened.folder !== undefined && Runs.opened.ending !== "running"

    // Commands of a run and the queue, only while they can act (the finder lists them as they are).
    readonly property var runCommands: {
        if (!win.inProject)
            return []
        const list = []
        const free = !Run.busy && Run.leaving === "" && !Queue.on
        for (const offer of Experiments.offers) {
            if (offer.canStart && free)
                list.push({ id: "experiment-start:" + offer.ref, title: qsTr("Start %1").arg(offer.name) }) // lint-ok: experiment-start: is a command's id, not shown
        }
        for (const offer of Experiments.offers) {
            if (offer.problem === "")
                list.push({ id: "experiment-open:" + offer.ref, title: qsTr("Open %1").arg(offer.name) }) // lint-ok: experiment-open: is a command's id, not shown
        }
        const asking = Run.leaving !== ""
        if (Run.busy && !asking)
            list.push({ id: "run-stop", title: qsTr("Stop the run") }) // lint-ok: run-stop is a command's id, not shown
        if (Run.state === "running" && !asking)
            list.push({ id: "run-pause", title: qsTr("Pause") }) // lint-ok: run-pause is a command's id, not shown
        if (Run.state === "paused" && !asking)
            list.push({ id: "run-resume", title: qsTr("Resume") }) // lint-ok: run-resume is a command's id, not shown
        if (Run.experiment.ref !== undefined && !asking && (Run.canStart || Run.busy || Queue.on))
            list.push({ id: "queue-add", title: qsTr("Add to queue") }) // lint-ok: queue-add is a command's id, not shown
        if (!Queue.on && !Run.busy && !asking && Queue.waiting > 0)
            list.push({ id: "queue-run", title: qsTr("Run the queue") }) // lint-ok: queue-run is a command's id, not shown
        if ((win.runsOpened || (Shell.section !== "runs" && Run.result.state !== undefined)) && !Run.busy && !asking) {
            list.push({ id: "export-csv", title: qsTr("Export as CSV") }, // lint-ok: export-csv is a command's id, not shown
                { id: "export-feather", title: qsTr("Export as Feather") }, // lint-ok: export-feather is a command's id, not shown
                { id: "export-png", title: qsTr("Export as PNG") }) // lint-ok: export-png is a command's id, not shown
        }
        return list
    }

    onRunCommandsChanged: win.registerCommands()

    // A command of a run: true when `id` was one.
    function runRunCommand(id) {
        if (id.startsWith("experiment-start:")) {
            Experiments.open(id.substring(17))
            experimentPage.start()
        } else if (id.startsWith("experiment-open:")) {
            Experiments.open(id.substring(16))
        } else if (id === "run-stop") {
            Run.stop()
        } else if (id === "run-pause") {
            Run.pause()
        } else if (id === "run-resume") {
            Run.resume()
        } else if (id === "queue-add") {
            win.pageClosed = false
            win.chooseSection("experiments") // lint-ok: code, not shown
            experimentPage.addToQueue()
        } else if (id === "queue-run") {
            Queue.run()
        } else if (id.startsWith("export-")) {
            win.runsOpened ? Runs.export(id.substring(7)) : Run.export(id.substring(7))
        } else {
            return false
        }
        return true
    }

    function runCommand(id) {
        if (id.startsWith("section-")) {
            win.chooseSection(id.substring(8))
            return
        }
        if (win.runRunCommand(id))
            return
        if (id === "new-project") {
            win.askNewProject()
        } else if (id === "new-user") {
            win.askNewUser()
        } else if (id === "switch-user") {
            win.switchUser()
        } else if (id === "settings") {
            settings.open()
        } else if (id === "help") {
            win.openHelp()
        } else if (id === "bench-add") {
            bench.openAdd()
        } else if (id === "bench-search") {
            bench.searchInstruments()
        } else if (id === "bench-connect") {
            Bench.connectAll()
        } else if (id === "bench-disconnect") {
            Bench.disconnectAll()
        } else if (id === "bench-zero") {
            Bench.zero()
        } else if (id.startsWith("scheme-")) {
            Shell.setScheme(id.substring(7))
        } else if (id.startsWith("language-")) {
            Language.setLanguage(id.substring(9))
        }
    }

    function registerCommands() {
        const commands = [
            { id: "new-project", title: qsTr("New project") },  // lint-ok: new-project are codes or formats, not shown
            { id: "new-user", title: qsTr("New user") },  // lint-ok: new-user are codes or formats, not shown
            { id: "help", title: qsTr("Help") }, // lint-ok: help is a command id, not shown
        { id: "settings", title: qsTr("Settings") },  // lint-ok: settings are codes or formats, not shown
            { id: "scheme-light", title: qsTr("Appearance: Light") },  // lint-ok: scheme-light are codes or formats, not shown
            { id: "scheme-dark", title: qsTr("Appearance: Dark") },  // lint-ok: scheme-dark are codes or formats, not shown
            { id: "scheme-system", title: qsTr("Appearance: Follow the system") }  // lint-ok: scheme-system are codes or formats, not shown
        ]
        if (Bench.active) {
            commands.push({ id: "bench-add", title: qsTr("Add instrument") },  // lint-ok: bench-add are codes or formats, not shown
                          { id: "bench-search", title: qsTr("Search for instruments") }, // lint-ok: bench-search is a code or format, not shown
                          { id: "bench-connect", title: qsTr("Connect all") },  // lint-ok: bench-connect are codes or formats, not shown
                          { id: "bench-disconnect", title: qsTr("Disconnect all") },  // lint-ok: bench-disconnect are codes or formats, not shown
                          { id: "bench-zero", title: qsTr("All outputs to 0 V") })  // lint-ok: bench-zero are codes or formats, not shown
        }
        for (const entry of Language.languages)
            commands.push({ id: "language-" + entry.code, title: qsTr("Language: %1").arg(entry.name) })  // lint-ok: language- is a code or a format, not shown
        if (!win.inProject && Shell.user !== "")
            commands.push({ id: "switch-user", title: qsTr("Switch user") })  // lint-ok: switch-user is a command id, not shown
        if (win.inProject) {
            commands.push({ id: "section-overview", title: qsTr("Go to the overview") }, // lint-ok: section-overview is a code, not shown
                          { id: "section-bench", title: qsTr("Go to the bench") }, // lint-ok: section-bench are codes or formats, not shown
                          { id: "section-experiments", title: qsTr("Go to experiments") }, // lint-ok: section-experiments are codes or formats, not shown
                          { id: "section-runs", title: qsTr("Go to runs") }) // lint-ok: section-runs are codes or formats, not shown
        }
        commands.push(...win.runCommands)
        Finder.setCommands(commands)
    }

    // The Help sheet, with the keys the status line shows now (taken before the focus moves into it).
    function openHelp() {
        help.hints = statusLine.hints
        help.page = win.guidePage
        help.open()
    }

    function openFinder(query) {
        Finder.refresh()
        win.found = Finder.find(query)
        finder.openWith(query)
    }

    function finderIcon(entry) {
        if (entry.kind === "command" && entry.command.startsWith("export-"))
            return "external-link" // lint-ok: an icon name, not shown
        if (entry.kind === "command" && (entry.command.startsWith("experiment-") || entry.command.startsWith("run-")))
            return "flask-conical" // lint-ok: an icon name, not shown
        if (entry.kind === "command" && entry.command.startsWith("queue-"))
            return "list" // lint-ok: an icon name, not shown
        if (entry.kind === "user")
            return ""
        if (entry.kind === "run")
            return "list" // lint-ok: an icon name, not shown
        if (entry.kind === "project")
            return "folder"  // lint-ok: a code or a format, not shown
        const icons = { "bench-add": "plus", "bench-search": "search", "bench-connect": "circle-check", "bench-disconnect": "x", "bench-zero": "circle-alert", "new-project": "folder-plus", "new-user": "user-plus", "switch-user": "users", "settings": "settings", "help": "circle-question-mark", "section-overview": "folder-open", "section-bench": "cable", "section-experiments": "flask-conical", "section-runs": "list", "scheme-light": "sun", "scheme-dark": "moon", "scheme-system": "monitor" }  // lint-ok: command ids and icon names, not shown
        return icons[entry.command] ?? "languages"  // lint-ok: a code or a format, not shown
    }

    function goTo(entry) {
        if (entry.kind === "command")
            win.runCommand(entry.command)
        else if (entry.kind === "run")
            win.openRun(entry)
        else
            Finder.go(entry)
        win.changed()
    }

    // A letter or digit typed where nothing takes text starts the finder with it.
    function typed(event) {
        const text = event.text
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier) || text.length !== 1)
            return false
        if (text.toLowerCase() === text.toUpperCase() && !(text >= "0" && text <= "9"))
            return false
        win.openFinder(text)
        return true
    }

    width: Shell.windowWidth
    height: Shell.windowHeight
    minimumWidth: Theme.windowMinWidth
    minimumHeight: Theme.windowMinHeight
    flags: win.ownFrame ? Qt.Window | Qt.FramelessWindowHint
        : Qt.Window | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint
    visible: true
    color: Theme.surfaceCanvas
    title: RunWords.titlePrefix(Queue.held, Run.state, Run.busy, Queue.on, Queue.position, Queue.total)
           + (win.inProject ? qsTr("NanoApp - %1").arg(Shell.project) : qsTr("NanoApp"))

    Component.onCompleted: {
        win.registerCommands()
        win.changed()
    }
    onActiveChanged: if (active) win.readAgain()
    onActiveFocusItemChanged: {
        const control = win.activeFocusItem as Control
        if (control)
            win.byKeyboard = control.visualFocus
        // A popup that closed a moment ago gave its focus back late, to an item that is gone (the
        // project was opened or the row removed meanwhile): the focus sits where nothing can be done.
        const item = win.activeFocusItem
        if (item === win.contentItem || (item && (!item.visible || !item.enabled)))
            Qt.callLater(win.settle)
    }
    onOverlayOpenChanged: Qt.callLater(win.settle)
    onInProjectChanged: {
        if (win.inProject)
            win.toUsers = false
        win.registerCommands()
        // Out of the project the focus moves now, not a turn later: it still sits on the screen
        // being left (or on the sheet that closes after it), and a deferred move can come after
        // whatever looks at where the focus is, or after an overlay the next key opens.
        // `settle` is the net for what was not showing yet.
        if (win.inProject) {
            win.changed()
        } else {
            win.focusMain()
            Qt.callLater(win.settle)
        }
    }

    Binding {
        target: Theme
        property: "scheme"
        value: Shell.scheme
    }
    Binding {
        target: Theme
        property: "ownFrame"
        value: win.ownFrame
    }
    Binding {
        target: Theme
        property: "titleInsetRight"
        value: win.ownFrame ? windowButtons.width : 0
    }
    // The traffic lights' room: Qt's safe area tells the bar's height, not their width, so the width is fixed
    // (72) and the height is read.
    Binding {
        target: Theme
        property: "titleInsetLeft"
        value: win.ownFrame ? 0 : Theme.trafficLightsWidth
    }
    // The system title bar's height: Qt's safe area, or the standard bar when it reports none.
    Binding {
        target: Theme
        property: "titleInsetTop"
        value: win.ownFrame ? 0 : win.safeTop > 0 ? win.safeTop : Theme.macTitleBarHeight
    }
    Binding {
        target: Theme
        property: "fontFamily"
        value: Shell.fontFamily
        when: Shell.fontFamily !== ""
    }

    // The size is saved once it settled, not on every pixel of a resize.
    Timer {
        id: sizeTimer
        interval: Theme.durationNormal * 3
        onTriggered: {
            if (win.width !== Shell.windowWidth || win.height !== Shell.windowHeight)
                Shell.saveWindowSize(win.width, win.height)
        }
    }
    onShowsExperimentPageChanged: if (win.inProject && Shell.section === "experiments") win.changed()
    onWidthChanged: sizeTimer.restart()
    onHeightChanged: sizeTimer.restart()

    Connections {
        target: Shell
        function onDataFolderChanged() { Qt.callLater(win.ensureUser) }
        // A section set from the code (a test, a link): the focus follows it, as after a key.
        function onSectionChanged() { if (win.inProject) win.changed() }
        function onUserChanged() {
            win.registerCommands()
            if (Shell.user === "") {
                Qt.callLater(win.ensureUser)
            } else {
                win.previousUser = Shell.user
                win.changed()
            }
        }
        function onRefused(action, code, detail) { win.fail(code, detail, "shell") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Users
        function onUsersChanged() { Qt.callLater(win.settle) }
        function onRefused(action, code, detail) { win.fail(code, detail, "users") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Projects
        function onProjectsChanged() { Qt.callLater(win.settle) }
        function onDone(action, detail) {
            if (action === "rename") {
                const names = detail.split("\t")
                win.say(qsTr("Renamed %1 to %2").arg(win.leaf(names[0])).arg(win.leaf(names[1])))
            }
        }
        function onRefused(action, code, detail) { win.fail(code, detail, "projects") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Experiments
        function onDone(action) {
            if (action === "open")
                win.pageClosed = false
        }
    }
    Connections {
        target: Runs
        function onParametersWanted() { win.pageClosed = false }
        // A refusal of these shows on the Runs screen, where they were asked.
        function onDone(action, detail) {
            if (action === "edit") {
                win.say(qsTr("Details saved"))
            } else if (action === "move") {
                const parts = detail.split("\t")
                win.say(qsTr("Moved %n run(s) to %1", "", parseInt(parts[0])).arg(parts[1]), parts[1])
            } else if (action === "trash") {
                win.say(qsTr("Moved %n run(s) to the trash", "", /^[0-9]+$/.test(detail) ? parseInt(detail) : 1))
            }
        }
    }
    Connections {
        target: Bench
        function onActiveChanged() {
            win.registerCommands()
            // The simulated switch in Settings reopens the bench: the sheet keeps the focus.
            if (!settings.opened)
                win.changed()
        }
        function onInstrumentsChanged() { Qt.callLater(win.settle) }
        function onRolesChanged() { Qt.callLater(win.settle) }
        function onDriversChanged() { Qt.callLater(win.settle) }
        // A refusal of the switch in Settings shows on the sheet; the others on the bench screen.
        function onRefused(action, code, detail) {
            if (action === "setShowSimulated")
                settings.message = Messages.bench(code, detail)
            else if (action === "leave")  // the bench is left already: the message is for the screen that follows
                win.message = Messages.bench(code, detail)
        }
    }
    Connections {
        target: Settings
        function onRefused(action, code, detail) { win.fail(code, detail, "settings") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Finder
        function onRefused(action, code, detail) { win.fail(code, detail, "finder") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Language
        function onRefused(action, code, detail) { win.fail(code, detail, "language") }  // lint-ok: a code or a format, not shown
        function onLanguageChanged() { win.registerCommands() }
        function onLanguagesChanged() { win.registerCommands() }
    }

    // Ctrl+1 .. Ctrl+3 choose the section from anywhere in a project, a text field included (which
    // would type the digit when it is plain). A held key changes it once.
    Instantiator {
        model: ["bench", "experiments", "runs"]  // lint-ok: codes, not shown
        delegate: Shortcut {
            required property int index
            required property string modelData
            sequence: "Ctrl+" + (index + 1)
            autoRepeat: false
            enabled: win.inProject && !win.overlayOpen
            onActivated: win.chooseSection(modelData)
        }
    }

    FocusScope {
        id: frame
        objectName: "frame"
        anchors.fill: parent
        focus: true

        // The mouse's back button arrives here as Esc (the window's filter in nanoapp/app.py).
        // Keys of the whole window; a field, a list or an overlay that takes a key never lets it get here.
        Keys.onPressed: event => {
            if (win.overlayOpen)
                return
            const ctrl = event.modifiers & Qt.ControlModifier
            event.accepted = true
            if (ctrl && event.key === Qt.Key_F)
                win.openFinder("")
            else if (ctrl && event.key === Qt.Key_Comma)
                settings.open()
            else if (event.key === Qt.Key_F1 && !event.isAutoRepeat)
                win.openHelp()
            else if (event.key === Qt.Key_F2 && !win.inProject && start.grid.activeFocus)
                win.askRenameProject(start.current)
            else if (ctrl && event.key === Qt.Key_Period && runBar.visible) {
                if (!event.isAutoRepeat)
                    Run.stop()
            }
            else if (ctrl && event.key === Qt.Key_I && win.inProject)
                bench.openAdd()
            else if (ctrl && event.key === Qt.Key_N && !win.inProject)
                win.askNewProject()
            else if (ctrl && event.key === Qt.Key_U && !win.inProject)
                win.askNewUser()
            else if (event.key === Qt.Key_F3 && !ctrl && !win.inProject && start.findField.visible)
                start.focusFind()
            else if (event.key === Qt.Key_F3 && !ctrl && win.inProject && Shell.section === "runs" && !runsScreen.opened)
                runsScreen.focusFind()
            else if (event.key === Qt.Key_F3 && !ctrl && win.inProject && Shell.section === "experiments" && !win.showsExperimentPage)
                experiments.focusFind()
            else if (event.key === Qt.Key_Escape && !win.inProject && start.query !== "") {
                start.clearFilter()
                start.focusMain()
            } else if (event.key === Qt.Key_Escape && !win.inProject && Shell.user !== "" && start.findField.field.activeFocus) {
                // Out of an empty find field first: back to the cards, as before.
                start.focusMain()
            } else if (event.key === Qt.Key_Escape && !win.inProject && Shell.user !== "")
                win.switchUser()
            else if ((event.key === Qt.Key_Escape
                        || event.key === Qt.Key_Left && (event.modifiers & Qt.AltModifier)) && win.inProject)
                win.back()
            else if (win.inProject && !ctrl && !(event.modifiers & (Qt.AltModifier | Qt.MetaModifier))
                     && event.key >= Qt.Key_1 && event.key <= Qt.Key_3)
                win.chooseSection(["bench", "experiments", "runs"][event.key - Qt.Key_1])  // lint-ok: codes, not shown
            else if (!win.typed(event))
                event.accepted = false
        }

        ColumnLayout {
            spacing: 0
            anchors.fill: parent

            RunBar {
                id: runBar
                visible: win.runGoing && !win.onRunPage
                after: nav.firstStop
                before: nav.lastFoot
                onShowRun: win.showRun()
                onVisibleChanged: if (!visible) Qt.callLater(win.settle)
                Layout.fillWidth: true
            }
            RowLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.fillHeight: true

                Navigation {
                    id: nav
                    runBar: runBar
                    inProject: win.inProject
        blockedReason: win.blocked ? Messages.blocked() : ""
                    Layout.fillHeight: true
                    Layout.preferredWidth: Theme.sidebarWidth
                    onUserOpened: folder => win.chooseUser(folder, true)
                    onUserPicked: folder => win.chooseUser(folder, false)
                    onNewUser: win.askNewUser()
                    onRemoveUser: row => win.askRemoveUser(row)
                    onUserMenu: (row, anchor, where) => win.openUserMenu(row, anchor, where)
        onCardMenu: (anchor, where) => win.openCardMenu(anchor, where)
        onSectionMenu: (name, title, keys, anchor, where) => win.openSectionMenu(name, title, keys, anchor, where)
                    onSettings: settings.open()
                    onHelp: win.openHelp()
                    onBack: win.backRow()
                    onSectionChosen: name => win.chooseSection(name)
                    onEnterContent: win.focusMain()
                    selecting: win.selecting
                    afterTop: win.inProject ? win.sectionScreen.firstItem : win.selecting ? select.firstItem : start.firstItem
                    beforeFoot: win.inProject ? win.sectionScreen.lastItem : win.selecting ? select.lastItem : start.lastItem
                }
                ColumnLayout {
                    spacing: 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // The bench lives on under the other sections: a NOT safe stays on top of each of them.
                    AppBanner {
                        id: notSafeBanner
                    rightInset: runBar.visible ? 0 : Theme.titleInsetRight
                        objectName: "notSafeBanner"
                        visible: win.inProject && Shell.section !== "bench" && bench.notSafe.length > 0
                        text: bench.notSafeBanner.text
                        actionLabel: bench.notSafeBanner.back ? qsTr("All outputs to 0 V") : qsTr("Try again")
                        actionButton.objectName: "notSafeBannerAction"
                        onAction: Bench.zero()
                        Layout.fillWidth: true
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        // The whole head band across the full width (the room above the heads and
                        // the crumb row's height), under the screens: an empty stretch of the title bar.
                        AppDragArea {
                            width: parent.width
                            height: Theme.contentPadding + Theme.avatarSizeSmall + Theme.space2
                        }
                        StartScreen {
                            id: start
                            anchors.fill: parent
                            visible: !win.inProject && !win.selecting
                            message: win.message
                            onMessageClosed: win.message = ""
                            onSwitchUser: win.switchUser()
                            onEntered: win.changed()
                            onOpenSettings: settings.open()
                            onNewUser: win.askNewUser()
                            onNewProject: win.askNewProject()
                onStateChanged: Qt.callLater(win.settle)
                            onRemoveProject: row => win.askRemoveProject(row)
                            onProjectMenu: (row, anchor, where) => win.openProjectMenu(row, anchor, where)
                            onEnterSidebar: nav.focusChosen(Qt.TabFocusReason)
                            prevItem: nav.lastTop
                            nextItem: nav.firstFoot
                        }
                        UserSelectScreen {
                            id: select
                            anchors.fill: parent
                            wanted: win.selecting
                            leftUser: win.previousUser
                            message: win.message
                            onMessageClosed: win.message = ""
                            onChosen: folder => win.chooseFromSelect(folder)
                            onNewUser: win.askNewUser()
                            onOpenSettings: settings.open()
                            onRemoveUser: row => win.askRemoveUser(row)
                            onUserMenu: (row, anchor, where) => win.openUserMenu(row, anchor, where)
                            onEnterSidebar: nav.firstFoot.forceActiveFocus(Qt.TabFocusReason)
                            prevItem: nav.lastFoot
                            nextItem: nav.firstFoot
                        }
                        OverviewScreen {
                            id: overview
                            anchors.fill: parent
                            visible: win.inProject && Shell.section === "overview"
                            prevItem: nav.lastTop
                            nextItem: nav.firstFoot
                            onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                            onGoTo: name => win.chooseSection(name)
                            // The experiment's page, its last parameters in the form, Start in focus.
                            onRunAgainAsked: ref => {
                                experimentPage.startOnOpen(ref)
                                Experiments.open(ref)
                            }
                            onShowRunAsked: win.showRun()
                        }
                        BenchScreen {
                            id: bench
                            anchors.fill: parent
                            visible: win.inProject && Shell.section === "bench"
                            prevItem: nav.lastTop
                            nextItem: nav.firstFoot
                            onEnterSidebar: nav.focusBench(Qt.TabFocusReason)
                            onGoTo: name => win.chooseSection(name)
                            onLeavingChanged: if (!leaving) {
                                win.changed()
                                Qt.callLater(() => win.toUsers = false)
                            }
                        }
                        RunsScreen {
                            id: runsScreen
                            anchors.fill: parent
                            visible: win.inProject && Shell.section === "runs"
                            prevItem: nav.lastTop
                            nextItem: nav.firstFoot
                            onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                            onGoTo: name => win.chooseSection(name)
                            }
                        // The Experiments section: its list, and (step 9 part B) the page of the experiment in
                        // `experimentPageSlot`, shown instead of the list while `showsExperimentPage`.
                        StackLayout {
                            id: experimentsStack
                            objectName: "experimentsStack"
                            anchors.fill: parent
                            visible: win.inProject && Shell.section === "experiments"
                            currentIndex: win.showsExperimentPage ? 1 : 0

                            ExperimentsScreen {
                                id: experiments
                                prevItem: nav.lastTop
                                nextItem: nav.firstFoot
                                onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                                onGoTo: name => win.chooseSection(name)
                            }
                            Item {
                                id: experimentPageSlot
                                objectName: "experimentPageSlot"

                                ExperimentPage {
                                    id: experimentPage
                                    anchors.fill: parent
                                    prevItem: nav.lastTop
                                    nextItem: nav.firstFoot
                                    onBack: win.back()
                                    onGoTo: name => win.chooseSection(name)
                                    onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                                }
                            }
                        }
                }
                }
            }
        AppStatusLine {
            id: statusLine
            objectName: "statusLine"
            readonly property var entries: BenchWords.statusTexts(Bench.statusItems, Bench.roles, Bench.notSafe)
            readonly property bool entriesShown: win.inProject && entries.length > 0
            trailingShown: entriesShown || win.notice !== ""
            stateText: entriesShown || !win.inProject ? "" : qsTr("No instruments in use")
            hints: {
                if (win.inProject)
                    return bench.leaving ? bench.hints : win.sectionScreen.hints  // the leave sheet, wherever it began
                if (win.selecting)
                    return [{ keys: KeyLabels.arrows, label: qsTr("move") },
                            { keys: [KeyLabels.enter], label: qsTr("choose") },
                            { keys: [KeyLabels.ctrlU], label: qsTr("new user") },
                            { keys: [KeyLabels.del], label: qsTr("move to trash") }]
                if (nav.onUser)
                    return [{ keys: KeyLabels.vertical, label: qsTr("move") },
                            { keys: [KeyLabels.enter], label: qsTr("show projects") },
                            { keys: [KeyLabels.ctrlU], label: qsTr("new user") },
                            { keys: [KeyLabels.del], label: qsTr("move to trash") }]
                if (win.blocked)
                    return [{ keys: [KeyLabels.ctrlComma], label: qsTr("settings") },
                            { keys: [KeyLabels.ctrlF], label: qsTr("find") }]
                if (start.welcome)
                    return [{ keys: [KeyLabels.ctrlU], label: qsTr("new user") },
                            { keys: [KeyLabels.ctrlF], label: qsTr("find") }]
                if (start.noProjects)
                    return [{ keys: [KeyLabels.ctrlN], label: qsTr("new project") },
                            { keys: [KeyLabels.ctrlU], label: qsTr("new user") },
                            { keys: [KeyLabels.esc], label: qsTr("switch user") },
                            { keys: [KeyLabels.ctrlF], label: qsTr("find") }]
                if (start.nothingFound)
                    return [{ keys: [KeyLabels.esc], label: qsTr("clear the filter") },
                            { keys: [KeyLabels.ctrlN], label: qsTr("new project") }]
                return [{ keys: KeyLabels.arrows, label: qsTr("move") },
                        { keys: [KeyLabels.enter], label: qsTr("open") },
                        { keys: [KeyLabels.ctrlN], label: qsTr("new project") },
                        { keys: [KeyLabels.f3], label: qsTr("find") },
                        { keys: [KeyLabels.del], label: qsTr("move to trash") },
                        { keys: [KeyLabels.esc], label: qsTr("switch user") }]
            }
            Layout.fillWidth: true

            // One entry per instrument in use, and one for each role that works without limits. When they
            // do not fit, the first one that does not (from the right) is cut from its left, with an
            // ellipsis, and the ones left of it are not shown: no letter is ever cut in half.
            Item {
                id: statusEntries
                objectName: "statusEntries"

                // What each entry wants, as the entries themselves report it.
                property var naturals: []
                readonly property real gap: Theme.space4
                // The least an entry shows when it is cut: its dot and some letters.
                readonly property real shortest: Theme.space7 * 2
                // `x` and `width` of each entry: right to left, each takes what it wants while there is room.
                readonly property var places: {
                    const xs = []
                    const widths = []
                    let right = width
                    for (let i = statusLine.entries.length - 1; i >= 0; i--) {
                        const natural = naturals[i] ?? 0
                        const taken = Math.min(natural, right)
                        if (taken < Math.min(natural, shortest)) {
                            xs[i] = 0
                            widths[i] = 0
                            right = 0
                        } else {
                            xs[i] = right - taken
                            widths[i] = taken
                            right = xs[i] - gap
                        }
                    }
                    return { xs: xs, widths: widths }
                }

                function measured(index, wanted) {
                    if (naturals[index] === wanted)
                        return
                    const found = naturals.slice()
                    found[index] = wanted
                    naturals = found
                }

                visible: statusLine.entriesShown
                implicitWidth: naturals.slice(0, statusLine.entries.length).reduce((sum, one) => sum + one + gap, 0) - gap
                Layout.fillHeight: true
                Layout.maximumWidth: Math.max(0, statusLine.width / 2)
                Layout.preferredWidth: Math.min(implicitWidth, Layout.maximumWidth)

                Repeater {
                    model: statusLine.entries

                    AppStateDot {
                        id: entry
                        objectName: "statusEntry"
                        dangerText: true

                        required property var modelData
                        required property int index

                        quiet: true
                        maxLines: 1
                        elide: Text.ElideLeft
                        status: modelData.status
                        text: modelData.text
                        x: statusEntries.places.xs[index] ?? 0
                        width: statusEntries.places.widths[index] ?? 0
                        visible: width > 0
                        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                        onNaturalWidthChanged: statusEntries.measured(index, naturalWidth)
                        Component.onCompleted: statusEntries.measured(index, naturalWidth)
                    }
                }
            }

            // A change just made, said once, with the way to see where it went.
            RowLayout {
                objectName: "statusNotice"
                visible: win.notice !== ""
                spacing: Theme.space2
                Layout.alignment: Qt.AlignVCenter
                Layout.maximumWidth: statusLine.width * 0.45
                AppLabel {
                    objectName: "statusNoticeText"
                    text: win.notice
                    role: "detail"
                    color: Theme.textSecondary
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                AppButton {
                    objectName: "statusNoticeShow"
                    visible: win.noticeProject !== ""
                    text: qsTr("Show")
                    variant: "quiet"
                    small: true
                    onClicked: win.showNotice()
                }
            }
            // What a run says on every section: its state and, while it goes, how long (it is the Experiments page's too).
            AppLabel {
                objectName: "statusRun"
                visible: win.inProject && text !== ""
                text: {
                    const run = Run.busy ? RunWords.statusText(Run.state, Run.elapsed) : ""
                    return Queue.on && Queue.total > 0 ? ExperimentWords.queueStatus(Queue.position, Queue.total, run) : run
                }
                role: "detail"
                color: Run.state === "running" || Run.state === "starting" ? Theme.textSecondary : Theme.warning
                elide: Text.ElideRight
                Layout.alignment: Qt.AlignVCenter
                Layout.maximumWidth: statusLine.width * 0.3
            }
            // The PC may sleep during the run: said quietly here and on the page.
            AppLabel {
                objectName: "statusAwake"
                visible: win.inProject && Run.awakeProblem !== ""
                text: Run.awakeProblem
                role: "detail"
                color: Theme.warning
                elide: Text.ElideRight
                Layout.alignment: Qt.AlignVCenter
                Layout.maximumWidth: statusLine.width * 0.3
            }
        }
        }
    }

    // The window's own frame: its 1 px border, the title bar's buttons (above the frame, run
    // bar included) and the resize handles (above both). The dialogs and the splash are in the
    // overlay layer, over all of it.
    Rectangle {
        objectName: "windowBorder"
        anchors.fill: parent
        visible: win.ownFrame && win.visibility === Window.Windowed
        color: Theme.clear
        border.color: Theme.dividerStrong
        border.width: Theme.borderWidth
    }
    AppWindowButtons {
        id: windowButtons
        visible: win.ownFrame
        anchors.top: parent.top
        anchors.right: parent.right
    }
    AppResizeFrame {
    }

    NewUserDialog {
        id: newUser
        onSubmitted: {
            const folder = Users.create(newUser.name)
            if (folder === "")
                return
            close()
            Shell.chooseUser(folder)
            win.changed()
        }
    }

    Timer {
        id: noticeTimer
        interval: 10000
        onTriggered: {
            win.notice = ""
            win.noticeProject = ""
        }
    }

    RenameProjectSheet {
        id: renameProject
        onSubmitted: {
            const renamed = Projects.rename(renameProject.path, renameProject.newName)
            if (renamed === "")
                return
            close()
            Qt.callLater(() => {
                start.select(renamed)
                win.focusMain()
            })
        }
    }

    NewProjectDialog {
        id: newProject
        onSubmitted: {
            const path = Projects.create(newProject.name)
            if (path === "")
                return
            close()
            start.clearFilter()
            Qt.callLater(() => {
                start.select(path)
                win.focusMain()
            })
        }
    }

    AppConfirmDialog {
        id: removeUser

        property string folder
        property string name
        property int runs

        objectName: "removeUserDialog"
        title: qsTr("Move %1 to the trash?").arg(name)
        message: qsTr("The folder, with %n run(s), moves to the trash. Nothing is deleted outright.", "", runs)
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: {
            Users.remove(folder, runs)
            Qt.callLater(win.ensureUser)
            win.changed()
        }
    }

    AppConfirmDialog {
        id: removeProject

        property string path
        property string name
        property int runs

        objectName: "removeProjectDialog"
        title: qsTr("Move %1 to the trash?").arg(name)
        message: qsTr("The project and its %n run(s) move to the trash. Nothing is deleted outright.", "", runs)
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: {
            Projects.remove(path, runs)
            win.changed()
        }
    }

    LeavingSheet {
        id: leavingSheet
    }

    QueueTelling {
        window: win
    }

    SettingsSheet {
        id: settings
        onFolderChanged: {
            close()
            Qt.callLater(win.ensureUser)
        }
    }

    HelpSheet {
        id: help
    }
    AppMenu {
        id: menu
        objectName: "menu"
        onTriggered: itemId => win.runMenu(itemId)
        onClosed: win.afterMenu()
    }

    AppFinder {
        id: finder
        objectName: "finder"
        placeholderText: qsTr("Find a user, a project, a run or a command")
        emptyText: qsTr("Nothing found")
        results: win.found.map(entry => ({
            kind: entry.kind,
            title: entry.title,
            subtitle: entry.kind === "user" ? (Users.users.find(user => user.folder === entry.user)
                ? nav.runsText(Users.users.find(user => user.folder === entry.user).runs, "") : "")
                : entry.subtitle,
            trailing: entry.kind === "user" ? qsTr("user") : entry.kind === "project" ? qsTr("project")
                : entry.kind === "run" ? qsTr("run")
                : win.sectionKeys[entry.command] ?? qsTr("command"),
            iconName: win.finderIcon(entry),
            initials: entry.kind === "user" ? (Users.users.find(user => user.folder === entry.user)?.initials ?? "") : ""
        }))
        hints: [
            { keys: KeyLabels.vertical, label: qsTr("choose") },
            { keys: [KeyLabels.enter], label: qsTr("go") },
            { keys: [KeyLabels.esc], label: qsTr("close") }
        ]
        onQueryChanged: text => win.found = Finder.find(text)
        onActivated: index => win.goTo(win.found[index])
    }
    Connections {
        target: win
        enabled: win.splash && !win.drawn

        function onFrameSwapped() {
            win.drawn = true
        }
    }
    // Above everything: the first start plays the whole opening, every later one shows the mark until the
    // window is ready. In the overlay layer, so a dialog the start opens (a first user) stays under it.
    Loader {
        id: splashLoader
        objectName: "splashLoader"

        parent: Overlay.overlay
        anchors.fill: parent
        z: 1000
        active: win.splash
        // An empty loader is not a popup: tests count the visible children of the overlay.
        visible: active
        sourceComponent: AppSplash {
            full: LogoSpec.introAlways || !Settings.introSeen
            ready: win.drawn
            onFinished: {
                if (full)
                    Settings.markIntroSeen()
                splashLoader.active = false
            }
        }
    }
}
