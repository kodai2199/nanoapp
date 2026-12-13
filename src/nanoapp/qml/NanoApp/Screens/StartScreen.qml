pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The content of the start: the chosen user's projects as cards, or the welcome and the first steps.
FocusScope {
    id: root
    objectName: "startScreen"

    // A failure outside a dialog, as a sentence, and whether the damaged-settings warning was closed.
    property string message
    property bool settingsWarningClosed: false
    readonly property bool blocked: Settings.snapshot.problem !== ""
    readonly property bool welcome: Users.snapshot.users.length === 0 || Shell.snapshot.user === ""
    readonly property bool noProjects: !root.welcome && Projects.snapshot.projects.length === 0
    readonly property string query: find.text.trim().toLowerCase()
    readonly property var rows: Projects.snapshot.projects.filter(
        project => root.query === "" || project.name.toLowerCase().includes(root.query)
                 || project.path.toLowerCase().includes(root.query))
    readonly property bool nothingFound: !root.welcome && !root.noProjects && root.rows.length === 0
    readonly property bool showGrid: !root.welcome && !root.noProjects && root.rows.length > 0
    readonly property alias grid: grid
    readonly property alias startMessage: startMessage
    readonly property alias findField: find
    readonly property var current: root.rows[grid.currentIndex]
    // The project the selection follows by name, so that a refresh does not move it.
    property string currentPath
    // The slide of the entrance (see `enter`).
    property real shift: 0
    readonly property bool entering: enterAnimation.running

    signal openSettings
    signal newUser
    signal newProject()
    signal removeProject(var row)
    signal projectMenu(var row, Item anchor, point where)
    signal enterSidebar
    // "Switch user" (Esc): back to the screen where a user is chosen.
    signal switchUser
    // The entrance played to the end: the focus may go to the cards.
    signal entered
    signal messageClosed
    // What the screen shows changed (welcome, no projects, nothing found, the grid, the main button).
    signal viewChanged

    function runsText(runs) {
        return runs === 0 ? qsTr("No runs yet") : qsTr("%n run(s)", "", runs)
    }

    readonly property string subtitle: {
        if (root.welcome)
            return qsTr("Three steps to your first run.")
        const count = Projects.snapshot.projects.length
        if (count === 0)
            return qsTr("No projects yet")
        const last = Projects.snapshot.projects.find(project => project.path === Shell.snapshot.lastProject)
        if (!last)
            return qsTr("%n project(s)", "", count)
        return last.lastRun !== ""
            ? qsTr("%n project(s) · last opened %1, %2", "", count).arg(last.name).arg(Format.longDay(last.lastRun, Language.snapshot.language))
            : qsTr("%n project(s) · last opened %1", "", count).arg(last.name)
    }

    // What the main button of the header does; the live step does the same.
    function mainAction() {
        if (root.blocked)
            root.openSettings()
        else if (root.welcome)
            root.newUser()
        else if (root.noProjects)
            root.newProject()
        else
            root.open(grid.currentIndex)
    }

    function select(path) {
        const index = root.rows.findIndex(row => row.path === path)
        if (index >= 0) {
            root.currentPath = path
            grid.currentIndex = index
        }
    }

    // Keep the selection on its project when the list changes; else on the neighbour, never past the end.
    function reselect() {
        const index = root.rows.findIndex(row => row.path === root.currentPath)
        if (index >= 0)
            grid.currentIndex = index
        else
            grid.currentIndex = Math.max(0, Math.min(grid.currentIndex, root.rows.length - 1))
    }

    function open(index) {
        const row = root.rows[index]
        if (row)
            Shell.act("chooseProject", {path: row.path})
    }

    function activate(index) {
        if (index < root.rows.length)
            root.open(index)
        else
            root.newProject()
    }

    function clearFilter() {
        find.text = ""
    }

    // Fades in sliding from the right: a user was just chosen on the screen of users.
    function enter() {
        enterAnimation.restart()
    }

    function focusFind() {
        if (find.visible)
            find.field.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    function focusMain(reason) {
        const how = reason ?? Qt.TabFocusReason
        if (root.showGrid)
            grid.forceActiveFocus(how)
        else if (root.nothingFound)
            find.field.forceActiveFocus(how)
        else if (mainButton.enabled)
            mainButton.forceActiveFocus(how)
    }

    // Tab order: the button of the header, the find field, the cards; then on to `nextItem`. Shift+Tab from the
    // first goes to `prevItem`.
    property Item prevItem
    property Item nextItem
    readonly property alias firstItem: mainButton
    // The last control of the header: after the main button, the one that switches user.
    readonly property Item headerLast: switchButton.visible ? switchButton : mainButton
    readonly property Item lastItem: root.showGrid ? grid : root.nothingFound ? clearButton : (steps.lastItem ?? mainButton)

    transform: Translate { x: root.shift }

    ParallelAnimation {
        id: enterAnimation
        alwaysRunToEnd: true
        onFinished: root.entered()
        NumberAnimation {
            target: root
            property: "opacity"
            from: 0
            to: 1
            duration: Theme.durationNormal
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: root
            property: "shift"
            from: Theme.space5
            to: 0
            duration: Theme.durationNormal
            easing.type: Easing.OutCubic
        }
    }

    onRowsChanged: root.reselect()
    onWelcomeChanged: root.viewChanged()
    onNoProjectsChanged: root.viewChanged()
    onNothingFoundChanged: root.viewChanged()
    onShowGridChanged: root.viewChanged()
    onCurrentChanged: if (current) root.currentPath = current.path

    readonly property string user: Shell.snapshot.user
    onUserChanged: {
        root.currentPath = Shell.snapshot.lastProject
        find.text = ""
        root.reselect()
    }

    // While the entrance plays, input is ignored.
    MouseArea {
        anchors.fill: parent
        // shown only while entering: at rest nothing lies over the screen
        visible: root.entering
        enabled: root.entering
        z: 100
        acceptedButtons: Qt.AllButtons
    }

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            objectName: "startHeader"
            initials: root.welcome ? "" : (Users.snapshot.users.find(user => user.folder === Shell.snapshot.user)?.initials ?? "")
            crumbs: root.welcome ? [] : [Shell.snapshot.userName]
            keepCrumbRow: true
            title: root.welcome ? qsTr("Welcome to NanoApp") : qsTr("Projects")
            subtitle: root.subtitle
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            AppButton {
                id: mainButton
                objectName: "mainButton"
                text: root.blocked ? qsTr("Settings")
                    : root.welcome ? qsTr("New user")
                    : root.noProjects ? qsTr("New project")
                    : qsTr("Open %1").arg(root.current?.name ?? "")
                variant: "accent"
                large: true
                KeyNavigation.backtab: root.prevItem
                KeyNavigation.tab: switchButton.visible ? switchButton
                    : updateLine.firstItem ?? (find.visible ? null : (steps.firstItem ?? root.nextItem))
                enabled: root.blocked || root.welcome || root.noProjects || root.current !== undefined
                keys: root.blocked ? [KeyLabels.ctrlComma]
                    : root.welcome ? [KeyLabels.ctrlU]
                    : root.noProjects ? [KeyLabels.ctrlN] : [KeyLabels.enter]
                onEnabledChanged: root.viewChanged()
                onClicked: root.mainAction()
            }
            AppButton {
                id: switchButton
                objectName: "switchUserButton"
                text: qsTr("Switch user")
                variant: "quiet"
                large: true
                visible: !root.welcome
                keys: [KeyLabels.esc]
                KeyNavigation.backtab: mainButton
                KeyNavigation.tab: updateLine.firstItem ?? (find.visible ? null : (steps.firstItem ?? root.nextItem))
                onClicked: root.switchUser()
            }
        }

        UpdateLine {
            id: updateLine
            before: root.headerLast
            after: find.visible ? null : (steps.firstItem ?? root.nextItem)
            Layout.fillWidth: true
            Layout.bottomMargin: visible ? Theme.space3 : 0
        }
        AppMessage {
            visible: Shell.snapshot.settingsProblem !== "" && !root.settingsWarningClosed
            tone: "warning"
            text: Messages.damagedSettings(Shell.snapshot.settingsProblem)
            closeLabel: qsTr("Close")
            onClosed: root.settingsWarningClosed = true
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppMessage {
            objectName: "folderWarning"
            visible: Settings.snapshot.problem !== ""
            tone: "warning"
            text: Messages.folderProblem(Settings.snapshot.problem)
            detail: Settings.snapshot.problemDetail
            actionLabel: qsTr("Settings")
            actionButton.objectName: "folderWarningAction"
            onAction: root.openSettings()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppMessage {
            id: startMessage
            objectName: "startMessage"
            visible: root.message !== ""
            tone: "error"
            text: root.message
            closeLabel: qsTr("Close")
            onClosed: root.messageClosed()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }

        RowLayout {
            visible: !root.welcome && !root.noProjects
            spacing: Theme.space4
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space4

            AppSearchField {
                id: find
                objectName: "findField"
                field.objectName: "findInput"
                field.maximumLength: 80
                placeholderText: qsTr("Find a project")
                clearLabel: qsTr("Clear the filter")
                keys: [KeyLabels.f3]
                Layout.fillWidth: false
                Layout.preferredWidth: Theme.findFieldWidth
                onAccepted: root.focusMain()
                Keys.onDownPressed: if (root.showGrid) grid.forceActiveFocus(Qt.TabFocusReason)
            }
            Item {
                Layout.fillWidth: true
            }
            AppLabel {
                text: qsTr("Sorted by last opened")
                color: Theme.textMuted
            }
        }

        AppSteps {
            id: steps
            objectName: "startSteps"
            live: true
            keys: [KeyLabels.enter]
            tabTarget: root.nextItem
            backtabTarget: root.headerLast
            // Each step that can be done is a button doing it; "Set up the bench" needs a project.
            onStepActivated: index => {
                if (root.blocked)
                    root.openSettings()
                else if (index === 0)
                    root.newUser()
                else
                    root.newProject()
            }
            visible: root.welcome || root.noProjects
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.finderWidth
            steps: [
                { title: qsTr("Add yourself"), text: qsTr("Your runs are kept in a folder of your own."),
                  state: root.welcome ? "current" : "done", enabled: true },
                { title: qsTr("Make a project"), text: qsTr("One for each line of work."),
                  state: root.welcome ? "todo" : "current", enabled: !root.welcome },
                { title: qsTr("Set up the bench"), text: qsTr("Instruments, channels and safety limits."), state: "todo", enabled: false }
            ]
        }

        AppEmptyState {
            objectName: "nothingFound"
            visible: root.nothingFound
            iconName: "search"
            title: qsTr("Nothing found")
            text: qsTr("No project matches “%1”.").arg(find.text.trim())
            Layout.fillWidth: true
            Layout.fillHeight: true

            AppButton {
                id: clearButton
                objectName: "clearFilter"
                KeyNavigation.tab: root.nextItem
                text: qsTr("Clear the filter")
                onClicked: {
                    root.clearFilter()
                    root.focusMain()
                }
            }
        }

        AppCardGrid {
            id: grid
            objectName: "projectGrid"
            clickOpens: true
            visible: root.showGrid
            KeyNavigation.tab: root.nextItem
            label: qsTr("Projects")
            model: root.rows
            keyRole: "path"  // lint-ok: the name of a field of the project, not text
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -margin
            Layout.rightMargin: -margin
            onActivated: index => root.activate(index)
            onRemoveRequested: index => root.removeProject(root.rows[index])
            onMenuRequested: (index, where) => {
                // A right click leaves the focus on the card: the grid holds it, on the card asked about.
                grid.currentIndex = index
                grid.forceActiveFocus(Qt.MouseFocusReason)
                root.projectMenu(root.rows[index], grid.cardAt(index), where)
            }
            onLeftEdge: root.enterSidebar()
            delegate: AppSelectCard {
                id: card

                required property var modelData

                objectName: "projectCard"
                title: modelData.name
                tag: modelData.path === Shell.snapshot.lastProject ? qsTr("Last opened") : ""
                leftText: root.runsText(modelData.runs)
                rightText: modelData.lastRun !== "" ? Format.day(modelData.lastRun, true, Language.snapshot.language) : ""
                hasMenu: true
                menuLabel: qsTr("Project menu")
            }
            trailing: AppDashedCard {
                objectName: "newProjectCard"
                text: qsTr("New project")
                keys: [KeyLabels.ctrlN]
                enabled: !root.blocked
                disabledReason: Messages.blocked()
                onClicked: root.newProject()
            }
        }

        Item {
            visible: root.welcome || root.noProjects
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
