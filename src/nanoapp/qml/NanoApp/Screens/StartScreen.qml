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
    readonly property bool blocked: Settings.problem !== ""
    readonly property bool welcome: Users.users.length === 0 || Shell.user === ""
    readonly property bool noProjects: !root.welcome && Projects.projects.length === 0
    readonly property string query: find.text.trim().toLowerCase()
    readonly property var rows: Projects.projects.filter(
        project => root.query === "" || project.name.toLowerCase().includes(root.query)
                 || project.path.toLowerCase().includes(root.query))
    readonly property bool nothingFound: !root.welcome && !root.noProjects && root.rows.length === 0
    readonly property bool showGrid: !root.welcome && !root.noProjects && root.rows.length > 0
    readonly property alias grid: grid
    readonly property alias findField: find
    readonly property var current: root.rows[grid.currentIndex]
    // The project the selection follows by name, so that a refresh does not move it.
    property string currentPath

    signal openSettings
    signal newUser
    signal newProject(string inside)
    signal removeProject(var row)
    signal projectMenu(var row, Item anchor, point where)
    signal enterSidebar
    signal messageClosed
    // What the screen shows changed (welcome, no projects, nothing found, the grid, the main button).
    signal viewChanged

    function dateOf(text, format) {
        return new Date(text).toLocaleDateString(Qt.locale(Language.language), format)
    }

    function runsText(runs) {
        return runs === 0 ? qsTr("No runs yet") : qsTr("%n run(s)", "", runs)
    }

    function placeText(project) {
        if (project.parent === "")
            return project.children > 0 ? qsTr("Top level · %n project(s) inside", "", project.children)
                                      : qsTr("Top level")
        const parent = project.parent.split("/").join(" / ")
        return project.children > 0 ? qsTr("in %1 · %n project(s) inside", "", project.children).arg(parent)
                                  : qsTr("in %1").arg(parent)
    }

    readonly property string subtitle: {
        if (root.welcome)
            return qsTr("Three steps to your first run.")
        const count = Projects.projects.length
        if (count === 0)
            return qsTr("No projects yet")
        const last = Projects.projects.find(project => project.path === Shell.lastProject)
        if (!last)
            return qsTr("%n project(s)", "", count)
        return last.lastRun !== ""
            ? qsTr("%n project(s) · last opened %1, %2", "", count).arg(last.name).arg(root.dateOf(last.lastRun, "d MMMM yyyy"))  // lint-ok: d MMMM yyyy are codes or formats, not shown
            : qsTr("%n project(s) · last opened %1", "", count).arg(last.name)
    }

    // What the main button of the header does; the live step does the same.
    function mainAction() {
        if (root.blocked)
            root.openSettings()
        else if (root.welcome)
            root.newUser()
        else if (root.noProjects)
            root.newProject("")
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
            Shell.chooseProject(row.path)
    }

    function activate(index) {
        if (index < root.rows.length)
            root.open(index)
        else
            root.newProject("")
    }

    function clearFilter() {
        find.text = ""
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
    readonly property Item lastItem: root.showGrid ? grid : root.nothingFound ? clearButton : (steps.lastItem ?? mainButton)

    onRowsChanged: root.reselect()
    onWelcomeChanged: root.viewChanged()
    onNoProjectsChanged: root.viewChanged()
    onNothingFoundChanged: root.viewChanged()
    onShowGridChanged: root.viewChanged()
    onCurrentChanged: if (current) root.currentPath = current.path

    Connections {
        target: Shell
        function onUserChanged() {
            root.currentPath = Shell.lastProject
            find.text = ""
            root.reselect()
        }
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
            initials: root.welcome ? "" : (Users.users.find(user => user.folder === Shell.user)?.initials ?? "")
            crumbs: root.welcome ? [] : [Shell.userName]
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
                KeyNavigation.tab: find.visible ? null : (steps.firstItem ?? root.nextItem)
                enabled: root.blocked || root.welcome || root.noProjects || root.current !== undefined
                keys: root.blocked ? [KeyLabels.ctrlComma]
                    : root.welcome ? [KeyLabels.ctrlU]
                    : root.noProjects ? [KeyLabels.ctrlN] : [KeyLabels.enter]
                onEnabledChanged: root.viewChanged()
                onClicked: root.mainAction()
            }
        }

        AppMessage {
            objectName: "settingsWarning"
            visible: Shell.settingsProblem !== "" && !root.settingsWarningClosed
            tone: "warning"
            text: Messages.damagedSettings(Shell.settingsProblem)
            closeLabel: qsTr("Close")
            onClosed: root.settingsWarningClosed = true
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppMessage {
            objectName: "folderWarning"
            visible: Settings.problem !== ""
            tone: "warning"
            text: Messages.folderProblem(Settings.problem)
            detail: Settings.problemDetail
            actionLabel: qsTr("Settings")
            actionButton.objectName: "folderWarningAction"
            onAction: root.openSettings()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppMessage {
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
                keys: [KeyLabels.slash]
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
            backtabTarget: mainButton
            // Each step that can be done is a button doing it; "Set up the bench" needs a project.
            onStepActivated: index => {
                if (root.blocked)
                    root.openSettings()
                else if (index === 0)
                    root.newUser()
                else
                    root.newProject("")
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
                subtitle: root.placeText(modelData)
                iconName: "folder"
                tag: modelData.last ? qsTr("Last opened") : ""
                leftText: root.runsText(modelData.runs)
                rightText: modelData.lastRun !== "" ? root.dateOf(modelData.lastRun, "d MMM yyyy") : ""  // lint-ok: a code or a format, not shown
                hasMenu: true
                menuLabel: qsTr("Project menu")
            }
            trailing: AppDashedCard {
                objectName: "newProjectCard"
                text: qsTr("New project")
                keys: [KeyLabels.ctrlN]
                enabled: !root.blocked
                disabledReason: Messages.blocked()
                onClicked: root.newProject("")
            }
        }

        Item {
            visible: root.welcome || root.noProjects
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
