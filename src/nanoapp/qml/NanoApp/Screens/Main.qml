pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The window: one frame in every state. The side bar on the left, the header, the body and the status line
// on the right; the finder, the menus, the sheet and the dialogs float above it. What is on screen follows
// `Shell`: a project in it means the instruments, none means the start.
ApplicationWindow {
    id: win

    // Set by `app.main` (not by tests and pictures): show the logo over the window.
    property bool splash: false
    // The bridges are registered: until then the window touches none and shows the logo only (`app.main`
    // sets it once they are).
    property bool live: true
    // The screens other than the first are built after the first frame, a turn each (`WindowShell`).
    property bool staged: false
    // The size the window opens at, read before the bridges are there (then `Shell` keeps it).
    property int startWidth: 1280
    property int startHeight: 800
    // The first start ever: the logo plays its whole opening.
    property bool firstStart: false
    // Every screen is built: what a test, `--check` and the staged build's end wait for.
    readonly property bool screensBuilt: win.parts?.built ?? false
    // The window drew its frame: the startup screen may go.
    property bool drawn: false
    readonly property bool inProject: win.live && Navigator.inProject
    // The screen of users: no project, no user chosen, and users to choose from (none: welcome).
    readonly property bool selecting: win.live && Navigator.selecting
    // User last chosen in this session: the screen of users shows it highlighted when it comes back.
    property string previousUser
    // The window draws its own title bar and frame (Windows, Linux). On macOS the system keeps
    // traffic lights, moving and resizing, and our content extends under its bar. One place
    // decides; `Theme` and the title bar controls follow it.
    readonly property bool ownFrame: !(Qt.platform.os === "osx" || Qt.platform.os === "macos")
    // The height of the system's title bar over our content, as Qt reports it (0 off macOS, or when it knows none).
    readonly property int safeTop: SafeArea.margins.top
    readonly property bool overlayOpen: win.live && (Navigator.overlayOpen || (shell.instruments?.overlayOpen ?? false)
        || (shell.runsScreen?.overlayOpen ?? false) || (shell.experimentPage?.overlayOpen ?? false))
    // The data folder cannot be used: nothing can be made in it.
    readonly property bool blocked: win.live && Navigator.blocked
    // A failure outside a dialog, as a sentence.
    property string message
    // What the instruments left unconfirmed or refused while the project stayed: shown in it until read.
    property string instrumentsMessage
    // The window's parts, for the files that make them up.
    readonly property WindowContent parts: content.item as WindowContent
    readonly property var shell: win.parts?.shell ?? null
    readonly property var overlays: win.parts?.overlays ?? null
    readonly property var commands: win.parts?.commands ?? null
    readonly property var actions: win.parts?.actions ?? null

    // The keys the status line shows now: the screen's own in a project, the window's outside one.
    readonly property var hintsNow: win.inProject
        ? (shell.instruments.leaving ? shell.instruments.hints : (win.sectionScreen?.hints ?? [])) // the leave sheet, wherever it began
        : (actions?.hints ?? [])

    // Whether the Experiments section shows the experiment's page instead of its list.
    readonly property bool showsExperimentPage: win.live && Navigator.showsExperimentPage
    // A run goes or the queue is on: the run bar shows then, on every screen but the run's own page.
    readonly property bool runGoing: win.live && (Run.view.busy || Queue.on)
    readonly property bool onRunPage: win.live && win.inProject && Shell.section === "experiments" && win.showsExperimentPage && Run.runShown

    // The screen of the section the project shows.
    readonly property var sectionScreen: !win.live ? null : Shell.section === "overview" ? shell.overview
        : Shell.section === "runs" ? shell.runsScreen
        : Shell.section === "experiments" ? (win.showsExperimentPage ? shell.experimentPage : shell.experiments) : shell.instruments

    // The guide page of the screen in hand (what Help's Open guide opens).
    readonly property string guidePage: win.live ? Navigator.guidePage : ""

    // Where a failure shows: the sheet that asked, else the screen.
    function fail(problem, own) {
        const sentence = Messages.said(problem)
        if (!overlays.showError(own, sentence))
            win.message = sentence
        // What names gone: show the lists now.
        if (problem.code === "not-found")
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
    // the main item of the state now shown: the current card of the projects, the Instruments row inside
    // a project, the main button of the welcome; with a ring when the focus last came by keyboard.
    property bool byKeyboard: true

    function focusMain() {
        // Behind the sheet of a way out under way, or an open menu a late move would find, nothing
        // takes focus (it settles when it closes).
        if (Navigator.sheets.includes("leaving") || Navigator.sheets.includes("menu"))
            return
        const reason = win.byKeyboard ? Qt.TabFocusReason : Qt.MouseFocusReason
        if (win.selecting) {
            shell.select.focusMain(reason)
        } else if (win.inProject && Shell.section === "overview") {
            if (!shell.overview.focusMain(reason))
                shell.nav.focusSection(reason)
        } else if (win.inProject && Shell.section === "runs") {
            if (!shell.runsScreen.focusMain(reason))
                shell.nav.focusSection(reason)
        } else if (win.inProject && Shell.section === "experiments") {
            if (!win.sectionScreen.focusMain(reason))
                shell.nav.focusSection(reason)
        } else if (win.inProject) {
            // Behind the sheet that brings outputs to zero nothing takes the focus.
            if (!shell.instruments.leaving && !shell.instruments.focusMain(reason))
                shell.nav.focusInstruments(reason)
        } else if (Navigator.toUsers) {
            shell.nav.focusChosen(reason)
        } else if (!shell.start.entering)
            shell.start.focusMain(reason)
    }

    function chooseSection(name) {
        Navigator.chooseSection(name)
        win.changed()
    }

    // What has the focus, untyped: the text input of a field has a `commitTyped` of its own.
    readonly property var focused: win.activeFocusItem

    // A way out begins (the window's close, leaving the project or the user): what is typed and not left yet is
    // handed over first, as on leaving its field. False when that was refused: the way out is not taken.
    function commitTyped() {
        shell?.runsScreen?.commitNotes()
        shell?.experimentPage?.details?.commit(false)
        return win.focused?.commitTyped?.() ?? true
    }

    // The run bar's Show: the run's page.
    function showRun() {
        if (!win.inProject)
            return
        Navigator.showRun()
        win.changed()
    }

    // Esc, Alt+Left: one step back; the first screen of a section leaves the project.
    function back() {
        if (Shell.section === "runs" && shell.runsScreen.back())
            return
        if (Shell.section === "experiments" && !win.showsExperimentPage && shell.experiments.back())
            return
        const step = Navigator.backStep()
        if (step === "leave") {
            win.leaveProject()
            return
        }
        if (step === "page")
            shell.experimentPage.details.commit(true)
        Navigator.goBack()
        win.changed()
    }

    // The mouse's forward button: what the last back step undid, again (nothing to redo: nothing).
    function forward() {
        if (Navigator.forwardStep() !== "")
            win.changed()
    }

    // The side bar's last row: the overview from a section, the projects from the overview.
    function backRow() {
        if (Navigator.sidebarStep() === "leave")
            win.leaveProject()
        else
            win.chooseSection("overview") // lint-ok: code, not shown
    }

    // Always through the instruments: it brings the outputs to zero first, and the sheet shows it.
    function leaveProject(toUsers) {
        Navigator.leaveProject(toUsers === true)
    }

    // A user picked in the side bar: choose it, and go on to its projects.
    function chooseUser(folder, toProjects) {
        if (Navigator.chooseUser(folder, toProjects))
            win.changed()
    }

    // Esc, "Switch user": back to the screen of users.
    function switchUser() {
        if (Navigator.switchUser(shell.start.entering))
            win.changed()
    }

    function askNewUser() {
        if (Navigator.open("newUser", {})) // lint-ok: a name or a code, not shown
            win.message = ""
    }

    function askNewProject() {
        if (Navigator.open("newProject", {})) // lint-ok: a name or a code, not shown
            win.message = ""
    }

    function say(text, project) {
        shell.statusLine.say(text, project ?? "")
    }

    function leaf(path) {
        return path.substring(path.lastIndexOf("/") + 1)
    }

    // A run the finder opens, here, in All projects, without leaving the open project (Q4).
    function openRun(entry) {
        Navigator.openRun(entry.project, entry.folder)
    }

    // A letter or digit typed where nothing takes text starts the finder with it.
    function typed(event) {
        const text = event.text
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier) || text.length !== 1)
            return false
        if (text.toLowerCase() === text.toUpperCase() && !(text >= "0" && text <= "9"))
            return false
        return Navigator.open("finder", { query: text }) // lint-ok: a name or a code, not shown
    }

    // Does the focus sit on something that can be used, in the frame?
    function focusUsable() {
        const item = win.activeFocusItem
        if (!item || !item.visible || !item.enabled)
            return false
        for (let parent = item; parent; parent = parent.parent) {
            if (parent === shell.frame)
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
        shell.select.beginLeave()
        if (Shell.chooseUser(folder)) {
            shell.start.enter()
            shell.select.playLeave()
        } else {
            shell.select.cancelLeave()
        }
        win.changed()
    }

    // Notes a write refused after their page was left: told wherever the person is now.
    Connections {
        target: win.live ? Runs : null
        function onRefusedProblem(action, problem) {
            if (problem.code === "notes-held")
                win.say(Messages.saidShort(problem))
        }
    }

    width: win.live ? Shell.windowWidth : win.startWidth
    height: win.live ? Shell.windowHeight : win.startHeight
    minimumWidth: Theme.windowMinWidth
    minimumHeight: Theme.windowMinHeight
    flags: win.ownFrame ? Qt.Window | Qt.FramelessWindowHint
        : Qt.Window | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint
    visible: true
    color: Theme.surfaceCanvas
    title: win.live ? RunWords.titlePrefix(Queue.held, Run.view.state, Run.view.busy, Queue.on, Queue.position, Queue.total)
           + (win.inProject ? qsTr("NanoApp - %1").arg(Shell.project) : qsTr("NanoApp")) : qsTr("NanoApp")


    onActiveChanged: if (active && win.live) win.readAgain()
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
        win.commands?.register()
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

    // The frame, the screens, the sheets and the keys: made once the bridges are registered.
    Loader {
        id: content
        anchors.fill: parent
        active: win.live
        sourceComponent: WindowContent {
            win: win
        }
    }
    // The logo over everything, in the window itself from its first frame: the whole opening on the
    // first start, the settled mark later, and the busy sign beside it while the window is still being made.
    Loader {
        id: splashLoader
        objectName: "splashLoader"
        parent: Overlay.overlay
        anchors.fill: parent
        z: 1000
        active: win.splash
        // An empty loader is not a popup: tests count the visible children of the overlay.
        visible: active
        sourceComponent: Item {
            AppSplash {
                objectName: "splash"
                id: logo
                anchors.fill: parent
                full: LogoSpec.introAlways || win.firstStart
                ready: win.drawn
                onFinished: {
                    if (full && win.live)
                        Settings.set("app", "intro_seen", true) // lint-ok: a setting name, not shown
                    splashLoader.active = false
                }
            }
            AppBusy {
                objectName: "loading"
                anchors.horizontalCenter: parent.horizontalCenter
                y: (parent.height + LogoSpec.splashMark) / 2 + LogoSpec.splashMark / 4
                size: 32 // the smallest size that builds the letter
                color: LogoSpec.dot
                visible: logo.settled && !logo.fading
                running: visible
            }
        }
    }
    // The first frame with the screens in it: the logo may fade.
    Connections {
        target: win
        enabled: win.splash && !win.drawn && win.shell !== null
        function onFrameSwapped() {
            win.drawn = true
        }
    }
}
