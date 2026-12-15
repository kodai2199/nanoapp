pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Every sheet and dialog the window can show, in one host, opened by name: `Navigator.open(name, args)`
// decides whether it may, says `opening`, and each popup reports back (`Navigator.shown`) when it
// opens and closes, so the navigator always knows which are open. The popups float in the overlay
// layer; the splash is the last of them.
Item {
    id: root

    required property var win
    readonly property alias settings: settings
    readonly property alias finder: finder
    // What the finder lists now.
    property var found: []
    property var menuTarget
    // The key a "Go to ..." command shows in the finder: the window's action of the same id
    // (`WindowActions`), the one place the key is declared.
    function sectionKey(command) {
        const action = command.startsWith("section-") ? root.win.actions.find(command) : undefined
        return action ? root.win.actions.caps(action.key) : undefined
    }

    // A failure told in the sheet that asked, when one is open: whether it was.
    function showError(own, sentence) {
        if (settings.opened)
            settings.message = sentence
        else if (own === "users" && newUser.opened)
            newUser.error = sentence
        else if (own === "projects" && newProject.opened)
            newProject.error = sentence
        else if (own === "projects" && renameProject.opened)
            renameProject.error = sentence
        else
            return false
        return true
    }

    Connections {
        target: Navigator
        function onOpening(name, args) {
            if (name === "newUser") {
                newUser.open()
            } else if (name === "newProject") {
                newProject.open()
            } else if (name === "renameProject") {
                renameProject.path = args.path
                renameProject.name = args.name
                renameProject.open()
            } else if (name === "removeUser") {
                removeUser.folder = args.folder
                removeUser.name = args.name
                removeUser.runs = args.runs
                removeUser.open()
            } else if (name === "removeProject") {
                removeProject.path = args.path
                removeProject.name = args.name
                removeProject.runs = args.runs
                removeProject.open()
            } else if (name === "settings") {
                settings.open()
            } else if (name === "help") {
                // The keys the status line shows now (taken before focus moves into the sheet).
                help.hints = root.win.hintsNow
                help.page = Navigator.guidePage
                help.open()
            } else if (name === "queue") {
                queueList.openFor(root.queueChip())
            } else if (name === "nextRun") {
                nextRun.open()
            } else if (name === "finder") {
                Finder.refresh()
                root.found = Finder.find(args.query)
                finder.openWith(args.query)
            }
        }
    }

    // The runs-queue chip of the title line that shows now (the list hangs from it), none when there is not one.
    function queueChip() {
        const stack = [root.win.contentItem]
        while (stack.length > 0) {
            const item = stack.pop()
            if (item.objectName === "queueChip" && item.visible)
                return item
            for (const child of item.children)
                stack.push(child)
        }
        return null
    }

    function askRenameProject(row) {
        if (!row)
            return
        if (Navigator.open("renameProject", { path: row.path, name: row.name })) // lint-ok: a name or a code, not shown
            root.win.message = ""
    }

    function askRemoveUser(row) {
        root.win.message = ""
        const runs = Users.runCount(row.folder)
        if (root.win.message !== "")
            return
        Navigator.open("removeUser", { folder: row.folder, name: row.name, runs: runs }) // lint-ok: a name or a code, not shown
    }

    function askRemoveProject(row) {
        root.win.message = ""
        const runs = Projects.runCount(row.path)
        if (root.win.message !== "")
            return
        Navigator.open("removeProject", { path: row.path, name: row.name, runs: runs }) // lint-ok: a name or a code, not shown
    }

    function openUserMenu(row, anchor, where) {
        root.menuTarget = { kind: "user", row: row }
        menu.items = [
            { id: "show", text: qsTr("Show in the file manager"), iconName: "external-link" },  // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to trash"), keys: [KeyLabels.del], danger: true, iconName: "trash-2" },  // lint-ok: trash are codes or formats, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
        menu.openAt(anchor, where)
    }

    function openProjectMenu(row, anchor, where) {
        root.menuTarget = { kind: "project", row: row }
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
        root.menuTarget = { kind: "section", name: name }
        menu.items = [
            { id: "landing", text: qsTr("Open this when a project opens"), checked: Shell.landing === name },  // lint-ok: id landing of menu entry, not shown
            { id: "go", text: qsTr("Go to %1").arg(title), keys: keys, iconName: "chevron-right" }  // lint-ok: id go of menu entry, not shown
        ]
        menu.openAt(anchor, where)
    }

    // The card of the user and the project: the way out of the project, or to the users.
    function openCardMenu(anchor, where) {
        root.menuTarget = { kind: "card" }
        menu.items = [
            { id: "projects", text: qsTr("All projects"), keys: [KeyLabels.esc], iconName: "arrow-left" },  // lint-ok: projects are codes or formats, not shown
            { id: "user", text: qsTr("Change user"), iconName: "users" }  // lint-ok: user are codes or formats, not shown
        ]
        menu.openAt(anchor, where)
    }

    // What the card's menu chose, done once the menu is closed (it gives the focus back to the card
    // when it closes, and the card is gone by then).
    property string cardChoice

    function afterMenu() {
        const id = root.cardChoice
        root.cardChoice = ""
        if (id === "")
            return
        root.win.leaveProject(id === "user")
    }

    function runMenu(id) {
        const target = root.menuTarget
        if (!target)
            return
        if (target.kind === "section") {
            if (id === "landing")
                Shell.setLanding(Shell.landing === target.name ? "overview" : target.name)  // lint-ok: codes, not shown
            else if (id === "go")
                root.win.chooseSection(target.name)
        } else if (target.kind === "card") {
            root.cardChoice = id
            if (!menu.visible)
                root.afterMenu()
        } else if (id === "show")
            target.kind === "user" ? Users.openFolder(target.row.folder) : Projects.openFolder(target.row.path)
        else if (id === "trash")
            target.kind === "user" ? root.askRemoveUser(target.row) : root.askRemoveProject(target.row)
        else if (id === "open")
            Shell.chooseProject(target.row.path)
        else if (id === "rename")
            root.askRenameProject(target.row)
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

    NewNameDialog {
        id: newUser
        stem: "newUser" // lint-ok: a name part, not shown
        title: qsTr("New user")
        placeholder: qsTr("For example Anna Rossi")
        onOpenedChanged: Navigator.shown("newUser", opened) // lint-ok: a name or a code, not shown
        onSubmitted: {
            const folder = Users.create(newUser.name)
            if (folder === "")
                return
            close()
            Shell.chooseUser(folder)
            root.win.changed()
        }
    }

    RenameProjectSheet {
        id: renameProject
        onOpenedChanged: Navigator.shown("renameProject", opened) // lint-ok: a name or a code, not shown
        onSubmitted: {
            const renamed = Projects.rename(renameProject.path, renameProject.newName)
            if (renamed === "")
                return
            close()
            Qt.callLater(() => {
                root.win.shell.start.select(renamed)
                root.win.focusMain()
            })
        }
    }

    NewNameDialog {
        id: newProject
        stem: "newProject" // lint-ok: a name part, not shown
        title: qsTr("New project")
        placeholder: qsTr("For example Transfer curves")
        onOpenedChanged: Navigator.shown("newProject", opened) // lint-ok: a name or a code, not shown
        onSubmitted: {
            const path = Projects.create(newProject.name)
            if (path === "")
                return
            close()
            root.win.shell.start.clearFilter()
            Qt.callLater(() => {
                root.win.shell.start.select(path)
                root.win.focusMain()
            })
        }
    }

    AppConfirmDialog {
        id: removeUser
        onOpenedChanged: Navigator.shown("removeUser", opened) // lint-ok: a name or a code, not shown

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
            Qt.callLater(root.win.ensureUser)
            root.win.changed()
        }
    }

    AppConfirmDialog {
        id: removeProject
        onOpenedChanged: Navigator.shown("removeProject", opened) // lint-ok: a name or a code, not shown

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
            root.win.changed()
        }
    }

    LeavingSheet {
        id: leavingSheet
        onOpenedChanged: Navigator.shown("leaving", opened) // lint-ok: a name or a code, not shown
    }

    QueueTelling {
        window: root.win
    }

    // The runs queue's list (from the chip and the side bar's line) and, from it, the side sheet of the next run.
    QueueList {
        id: queueList
        onOpenedChanged: Navigator.shown("queue", opened) // lint-ok: a name or a code, not shown
        onAddRequested: {
            queueList.close()
            Navigator.open("nextRun", {}) // lint-ok: a name or a code, not shown
        }
    }
    NextRunSheet {
        id: nextRun
        onOpenedChanged: Navigator.shown("nextRun", opened) // lint-ok: a name or a code, not shown
    }

    SettingsSheet {
        id: settings
        onOpenedChanged: Navigator.shown("settings", opened) // lint-ok: a name or a code, not shown
        onFolderChanged: {
            close()
            Qt.callLater(root.win.ensureUser)
        }
    }

    HelpSheet {
        id: help
        onOpenedChanged: Navigator.shown("help", opened) // lint-ok: a name or a code, not shown
    }
    AppMenu {
        id: menu
        onOpenedChanged: Navigator.shown("menu", opened) // lint-ok: a name or a code, not shown
        objectName: "menu"
        onTriggered: itemId => root.runMenu(itemId)
        onClosed: root.afterMenu()
    }

    AppFinder {
        id: finder
        onOpenedChanged: Navigator.shown("finder", opened) // lint-ok: a name or a code, not shown
        objectName: "finder"
        placeholderText: qsTr("Find a user, a project, a run or a command")
        emptyText: qsTr("Nothing found")
        results: root.found.map(entry => ({
            kind: entry.kind,
            title: entry.title,
            subtitle: entry.kind === "user" ? (Users.users.find(user => user.folder === entry.user)
                ? root.win.shell.nav.runsText(Users.users.find(user => user.folder === entry.user).runs, "") : "")
                : entry.subtitle,
            trailing: entry.kind === "user" ? qsTr("user") : entry.kind === "project" ? qsTr("project")
                : entry.kind === "run" ? qsTr("run")
                : root.sectionKey(entry.command) ?? qsTr("command"),
            iconName: root.finderIcon(entry),
            initials: entry.kind === "user" ? (Users.users.find(user => user.folder === entry.user)?.initials ?? "") : ""
        }))
        hints: [
            { keys: KeyLabels.vertical, label: qsTr("choose"), by: "the finder" }, // lint-ok: the finder are codes and key names, not shown
            { keys: [KeyLabels.enter], label: qsTr("go"), by: "the finder" }, // lint-ok: the finder are codes and key names, not shown
            { keys: [KeyLabels.esc], label: qsTr("close"), by: "the finder" } // lint-ok: the finder are codes and key names, not shown
        ]
        onQueryChanged: text => root.found = Finder.find(text)
        onActivated: index => root.win.commands.goTo(root.found[index])
    }

    Connections {
        target: root.win
        enabled: root.win.splash && !root.win.drawn

        function onFrameSwapped() {
            root.win.drawn = true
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
        active: root.win.splash
        // An empty loader is not a popup: tests count the visible children of the overlay.
        visible: active
        sourceComponent: AppSplash {
            full: LogoSpec.introAlways || !Settings.introSeen
            ready: root.win.drawn
            onFinished: {
                if (full)
                    Settings.set("app", "intro_seen", true) // lint-ok: a setting name, not shown
                splashLoader.active = false
            }
        }
    }
}
