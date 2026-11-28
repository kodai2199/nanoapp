pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The window: one frame in every state. The side bar on the left, the header, the body and the status line
// on the right; the finder, the menus, the sheet and the dialogs float above it. What is on screen follows
// `Shell`: a group in it means the bench, none means the start.
ApplicationWindow {
    id: win

    readonly property bool inGroup: Shell.group !== ""
    readonly property bool overlayOpen: newUser.opened || newGroup.opened || removeUser.opened
        || removeGroup.opened || settings.opened || finder.opened || menu.opened
    // A failure outside a dialog, as a sentence.
    property string message
    property var found: []
    property var menuTarget
    property int removedAt: -1

    function fail(code, detail, own) {
        const sentence = Messages.text(code, detail)
        if (settings.opened)
            settings.message = sentence
        else if (own === "users" && newUser.opened)
            newUser.error = sentence
        else if (own === "groups" && newGroup.opened)
            newGroup.error = sentence
        else
            win.message = sentence
        // What it names is gone: show the lists as they are now.
        if (code === "not-found")
            win.readAgain()
    }

    function readAgain() {
        Settings.refreshProblem()
        Users.refresh()
        Groups.refresh()
        Finder.refresh()
    }

    function focusStart() {
        if (win.inGroup)
            nav.focusBench()
        else
            start.focusMain()
    }

    // A user is chosen whenever there are users: after one is removed or the data folder changed.
    function ensureUser() {
        Users.refresh()
        if (Shell.user !== "" || Users.users.length === 0)
            return
        if (win.removedAt >= 0)
            Shell.chooseUser(Users.users[Math.min(win.removedAt, Users.users.length - 1)].folder)
        else
            Shell.restore()
        win.removedAt = -1
        Qt.callLater(win.focusStart)
    }

    function askNewUser() {
        win.message = ""
        newUser.open()
    }

    function askNewGroup(inside) {
        if (win.inGroup || Shell.user === "")
            return
        win.message = ""
        newGroup.inside = inside
        newGroup.open()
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

    function askRemoveGroup(row) {
        win.message = ""
        const runs = Groups.runCount(row.path)
        if (win.message !== "")
            return
        removeGroup.path = row.path
        removeGroup.name = row.name
        removeGroup.runs = runs
        removeGroup.open()
    }

    function openUserMenu(row, anchor, where) {
        win.menuTarget = { kind: "user", row: row }
        menu.items = [
            { id: "show", text: qsTr("Show in file manager"), iconName: "external-link" },  // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to trash"), keys: ["Del"], danger: true, iconName: "trash-2" },  // lint-ok: the id of a menu entry, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
        menu.openAt(anchor, where)
    }

    function openGroupMenu(row, anchor, where) {
        win.menuTarget = { kind: "group", row: row }
        menu.items = [
            { id: "open", text: qsTr("Open"), keys: ["↵"], iconName: "folder-open" },  // lint-ok: the id of a menu entry, not shown
            { id: "inside", text: qsTr("New group inside"), iconName: "folder-plus" },  // lint-ok: the id of a menu entry, not shown
            { id: "show", text: qsTr("Show in file manager"), iconName: "external-link" },  // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to trash"), keys: ["Del"], danger: true, iconName: "trash-2" },  // lint-ok: the id of a menu entry, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
        menu.openAt(anchor, where)
    }

    function runMenu(id) {
        const target = win.menuTarget
        if (!target)
            return
        if (id === "show")
            target.kind === "user" ? Users.openFolder(target.row.folder) : Groups.openFolder(target.row.path)
        else if (id === "trash")
            target.kind === "user" ? win.askRemoveUser(target.row) : win.askRemoveGroup(target.row)
        else if (id === "open")
            Shell.chooseGroup(target.row.path)
        else if (id === "inside")
            win.askNewGroup(target.row.path)
    }

    // The user was picked in the side bar: choose and go on to the groups.
    function chooseUser(folder, toGroups) {
        if (folder !== Shell.user)
            Shell.chooseUser(folder)
        if (toGroups)
            Qt.callLater(start.focusMain)
    }

    function leaveGroup() {
        Shell.leaveGroup()
        Qt.callLater(win.focusStart)
    }

    function runCommand(id) {
        if (id === "new-group") {
            win.askNewGroup("")
        } else if (id === "new-user") {
            win.askNewUser()
        } else if (id === "settings") {
            settings.open()
        } else if (id.startsWith("scheme-")) {
            Shell.setScheme(id.substring(7))
        } else if (id.startsWith("language-")) {
            Language.setLanguage(id.substring(9))
        }
    }

    function registerCommands() {
        const commands = [
            { id: "new-group", title: qsTr("New group") },  // lint-ok: the id of a command, not shown
            { id: "new-user", title: qsTr("New user") },  // lint-ok: the id of a command, not shown
            { id: "settings", title: qsTr("Settings") },  // lint-ok: the id of a command, not shown
            { id: "scheme-light", title: qsTr("Light") },  // lint-ok: the id of a command, not shown
            { id: "scheme-dark", title: qsTr("Dark") },  // lint-ok: the id of a command, not shown
            { id: "scheme-system", title: qsTr("Follow the system") }  // lint-ok: the id of a command, not shown
        ]
        for (const entry of Language.languages)
            commands.push({ id: "language-" + entry.code, title: entry.name })  // lint-ok: a code or a format, not shown
        Finder.setCommands(commands)
    }

    function openFinder(query) {
        Finder.refresh()
        win.found = Finder.find(query)
        finder.openWith(query)
    }

    function finderIcon(entry) {
        if (entry.kind === "user")
            return ""
        if (entry.kind === "group")
            return "folder"  // lint-ok: a code or a format, not shown
        const icons = { "new-group": "folder-plus", "new-user": "user-plus", "settings": "settings", "scheme-light": "sun", "scheme-dark": "moon", "scheme-system": "monitor" }  // lint-ok: command ids and icon names, not shown
        return icons[entry.command] ?? "languages"  // lint-ok: a code or a format, not shown
    }

    function goTo(entry) {
        if (entry.kind === "command")
            win.runCommand(entry.command)
        else
            Finder.go(entry)
        Qt.callLater(win.focusStart)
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
    visible: true
    color: Theme.surfaceCanvas
    title: win.inGroup ? qsTr("NanoApp - %1").arg(Shell.group) : qsTr("NanoApp")

    Component.onCompleted: {
        Shell.restore()
        win.registerCommands()
        Qt.callLater(win.focusStart)
    }
    onActiveChanged: if (active) win.readAgain()
    // The focus is never left on nothing, or on something gone.
    function rescue() {
        const item = win.activeFocusItem
        if (win.active && !win.overlayOpen && (!frame.activeFocus || !item || !item.visible))
            win.focusStart()
    }
    onActiveFocusItemChanged: Qt.callLater(win.rescue)
    onOverlayOpenChanged: Qt.callLater(win.rescue)

    Binding {
        target: Theme
        property: "scheme"
        value: Shell.scheme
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
    onWidthChanged: sizeTimer.restart()
    onHeightChanged: sizeTimer.restart()

    Connections {
        target: Shell
        function onDataFolderChanged() { Qt.callLater(win.ensureUser) }
        function onUserChanged() {
            if (Shell.user === "")
                Qt.callLater(win.ensureUser)
        }
        function onFailed(code, detail) { win.fail(code, detail, "shell") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Users
        function onFailed(code, detail) { win.fail(code, detail, "users") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Groups
        function onFailed(code, detail) { win.fail(code, detail, "groups") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Settings
        function onFailed(code, detail) { win.fail(code, detail, "settings") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Finder
        function onFailed(code, detail) { win.fail(code, detail, "finder") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Language
        function onFailed(code, detail) { win.fail(code, detail, "language") }  // lint-ok: a code or a format, not shown
        function onLanguageChanged() { win.registerCommands() }
        function onLanguagesChanged() { win.registerCommands() }
    }

    FocusScope {
        id: frame
        objectName: "frame"
        anchors.fill: parent
        focus: true

        // Keys of the whole window; a field, a list or an overlay that takes a key never lets it get here.
        Keys.onPressed: event => {
            if (win.overlayOpen)
                return
            const ctrl = event.modifiers & Qt.ControlModifier
            event.accepted = true
            if (ctrl && event.key === Qt.Key_K)
                win.openFinder("")
            else if (ctrl && event.key === Qt.Key_Comma)
                settings.open()
            else if (ctrl && event.key === Qt.Key_N && !win.inGroup)
                win.askNewGroup("")
            else if (ctrl && event.key === Qt.Key_U && !win.inGroup)
                win.askNewUser()
            else if (event.key === Qt.Key_Slash && !ctrl && !win.inGroup && start.findField.visible)
                start.focusFind()
            else if (event.key === Qt.Key_Escape && !win.inGroup && start.query !== "") {
                start.clearFilter()
                start.focusMain()
            } else if ((event.key === Qt.Key_Escape
                        || event.key === Qt.Key_Left && (event.modifiers & Qt.AltModifier)) && win.inGroup)
                win.leaveGroup()
            else if (!win.typed(event))
                event.accepted = false
        }

        ColumnLayout {
            spacing: 0
            anchors.fill: parent

            RowLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.fillHeight: true

                Navigation {
                    id: nav
                    inGroup: win.inGroup
                    Layout.fillHeight: true
                    Layout.preferredWidth: Theme.sidebarWidth
                    onUserOpened: folder => win.chooseUser(folder, true)
                    onUserPicked: folder => win.chooseUser(folder, false)
                    onNewUser: win.askNewUser()
                    onRemoveUser: row => win.askRemoveUser(row)
                    onUserMenu: (row, anchor, where) => win.openUserMenu(row, anchor, where)
                    onSettings: settings.open()
                    onBack: win.leaveGroup()
                    onEnterContent: win.focusStart()
                    afterTop: win.inGroup ? null : start.firstItem
                    beforeFoot: win.inGroup ? null : start.lastItem
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    StartScreen {
                        id: start
                        anchors.fill: parent
                        visible: !win.inGroup
                        message: win.message
                        onMessageClosed: win.message = ""
                        onOpenSettings: settings.open()
                        onNewUser: win.askNewUser()
                        onNewGroup: inside => win.askNewGroup(inside)
                        onRemoveGroup: row => win.askRemoveGroup(row)
                        onGroupMenu: (row, anchor, where) => win.openGroupMenu(row, anchor, where)
                        onEnterSidebar: nav.focusChosen()
                        prevItem: nav.lastTop
                        nextItem: nav.firstFoot
                    }
                    BenchScreen {
                        anchors.fill: parent
                        visible: win.inGroup
                    }
                }
            }
        AppStatusLine {
            objectName: "statusLine"
            stateText: qsTr("No instruments in use")
            hints: {
                if (win.inGroup)
                    return [{ keys: [qsTr("Esc")], label: qsTr("groups") },
                            { keys: [qsTr("Ctrl K")], label: qsTr("find") }]
                if (start.welcome)
                    return [{ keys: [qsTr("Ctrl U")], label: qsTr("new user") },
                            { keys: [qsTr("Ctrl K")], label: qsTr("find") }]
                if (start.noGroups)
                    return [{ keys: [qsTr("Ctrl N")], label: qsTr("new group") },
                            { keys: [qsTr("Ctrl U")], label: qsTr("new user") },
                            { keys: [qsTr("Ctrl K")], label: qsTr("find") }]
                if (start.nothingFound)
                    return [{ keys: [qsTr("Esc")], label: qsTr("clear the filter") },
                            { keys: [qsTr("Ctrl N")], label: qsTr("new group") }]
                return [{ keys: ["←", "→", "↑", "↓"], label: qsTr("move") },
                        { keys: ["↵"], label: qsTr("open") },
                        { keys: [qsTr("Ctrl N")], label: qsTr("new group") },
                        { keys: ["/"], label: qsTr("find") },
                        { keys: [qsTr("Del")], label: qsTr("move to trash") }]
            }
            Layout.fillWidth: true
        }
        }
    }

    NewUserDialog {
        id: newUser
        onSubmitted: name => {
            const folder = Users.create(name)
            if (folder === "")
                return
            close()
            Shell.chooseUser(folder)
            Qt.callLater(win.focusStart)
        }
    }

    NewGroupDialog {
        id: newGroup
        onSubmitted: (name, inside) => {
            const path = Groups.createIn(inside, name)
            if (path === "")
                return
            close()
            start.clearFilter()
            Qt.callLater(() => {
                start.select(path)
                win.focusStart()
            })
        }
    }

    AppConfirmDialog {
        id: removeUser

        property string folder
        property string name
        property int runs

        objectName: "removeUserDialog"
        title: qsTr("Remove user")
        message: qsTr("Remove %1? The folder, with %n run(s), moves to the trash. Nothing is deleted outright.", "", runs)
            .arg(name)
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: {
            win.removedAt = Users.users.findIndex(user => user.folder === folder)
            Users.remove(folder, runs)
            Qt.callLater(win.ensureUser)
            Qt.callLater(win.focusStart)
        }
    }

    AppConfirmDialog {
        id: removeGroup

        property string path
        property string name
        property int runs

        objectName: "removeGroupDialog"
        title: qsTr("Remove group")
        message: qsTr("Remove %1? The group, its subgroups and %n run(s) move to the trash. Nothing is deleted outright.", "", runs)
            .arg(name)
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: {
            Groups.remove(path, runs)
            Qt.callLater(win.focusStart)
        }
    }

    SettingsSheet {
        id: settings
        onFolderChanged: {
            close()
            Qt.callLater(win.ensureUser)
        }
    }

    AppMenu {
        id: menu
        objectName: "menu"
        onTriggered: itemId => win.runMenu(itemId)
    }

    AppFinder {
        id: finder
        objectName: "finder"
        placeholderText: qsTr("Find a user, a group or a command")
        emptyText: qsTr("Nothing found")
        results: win.found.map(entry => ({
            kind: entry.kind,
            title: entry.title,
            subtitle: entry.kind === "user" ? (Users.users.find(user => user.folder === entry.user)
                ? nav.runsText(Users.users.find(user => user.folder === entry.user).runs, "") : "")
                : entry.subtitle,
            trailing: entry.kind === "user" ? qsTr("user") : entry.kind === "group" ? qsTr("group") : qsTr("command"),
            iconName: win.finderIcon(entry),
            initials: entry.kind === "user" ? (Users.users.find(user => user.folder === entry.user)?.initials ?? "") : ""
        }))
        hints: [
            { keys: ["↑", "↓"], label: qsTr("choose") },
            { keys: ["↵"], label: qsTr("go") },
            { keys: [qsTr("Esc")], label: qsTr("close") }
        ]
        onQueryChanged: text => win.found = Finder.find(text)
        onActivated: index => win.goTo(win.found[index])
    }
}
