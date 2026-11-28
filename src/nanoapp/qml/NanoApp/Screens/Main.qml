pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

ApplicationWindow {
    id: win

    readonly property ScreenPage page: stack.currentItem as ScreenPage
    readonly property bool onSettings: page !== null && page.objectName === "settingsScreen"
    // user › group, from the Shell.
    readonly property var crumbs: Shell.user === "" ? []
        : Shell.group === "" ? [Shell.userName]
        : [Shell.userName, Shell.group.split("/").join(" / ")]

    // Going back leaves the user or the group first. The stack follows the Shell (see `follow`),
    // so when that already took the screen off, there is nothing left to pop.
    function back() {
        if (stack.depth <= 1)
            return
        const depth = stack.depth
        win.page.leaving()
        if (stack.depth === depth)
            stack.pop()
    }

    // The stack never holds a screen the Shell has no answer for: no Groups or Bench without a user,
    // no Bench without a group. A Settings screen on top of them stays.
    function follow() {
        let bad = -1
        for (let i = 1; i < stack.depth; i++) {
            const name = stack.get(i, StackView.DontLoad).objectName
            if ((name === "groupsScreen" && Shell.user === "")
                    || (name === "benchScreen" && (Shell.user === "" || Shell.group === ""))) {
                bad = i
                break
            }
        }
        if (bad < 0)
            return
        const settings = stack.get(stack.depth - 1, StackView.DontLoad).objectName === "settingsScreen"
        stack.pop(stack.get(bad - 1, StackView.DontLoad), StackView.Immediate)
        if (settings)
            stack.push(settingsPage, StackView.Immediate)
    }

    function openSettings() {
        if (!win.onSettings)
            stack.push(settingsPage)
    }

    width: Shell.windowWidth
    height: Shell.windowHeight
    minimumWidth: Theme.space7 * 15
    minimumHeight: Theme.space7 * 10 + Theme.space6 + Theme.space2
    visible: true
    color: Theme.surface
    title: win.page !== null && win.page.title !== ""
        ? qsTr("NanoApp - %1").arg(win.page.title) : qsTr("NanoApp")

    Connections {
        target: Shell
        function onUserChanged() { win.follow() }
        function onGroupChanged() { win.follow() }
    }

    onActiveChanged: if (active && win.page) win.page.refresh()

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

    // The size is saved once it has settled, not on every pixel of a resize.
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

    header: AppPageHeader {
        objectName: "pageHeader"
        title: win.page !== null ? win.page.title : ""
        path: win.crumbs
        backLabel: stack.depth > 1 ? qsTr("Back") : ""
        onBack: win.back()

        AppIconButton {
            objectName: "settingsButton"
            label: qsTr("Settings")
            iconName: "settings"
            enabled: !win.onSettings
            onClicked: win.openSettings()
        }
    }

    // Esc and Alt+Left go back, Ctrl+, opens Settings. A dialog or a field that takes the key
    // first never lets it get here.
    FocusScope {
        anchors.fill: parent
        focus: true

        Keys.onPressed: event => {
            if (event.key === Qt.Key_Escape
                    || (event.key === Qt.Key_Left && (event.modifiers & Qt.AltModifier))) {
                win.back()
                event.accepted = true
            } else if (event.key === Qt.Key_Comma && (event.modifiers & Qt.ControlModifier)) {
                win.openSettings()
                event.accepted = true
            }
        }

        StackView {
            id: stack
            objectName: "stack"
            anchors.fill: parent
            initialItem: usersPage
            onCurrentItemChanged: {
                const page = currentItem as ScreenPage
                if (page) {
                    page.refresh()
                    page.focusMain()
                }
            }

            pushEnter: Transition {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.durationNormal }
            }
            pushExit: Transition {
                NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.durationNormal }
            }
            popEnter: Transition {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.durationNormal }
            }
            popExit: Transition {
                NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.durationNormal }
            }
        }
    }

    Component {
        id: usersPage
        UsersScreen {
            onAdvance: stack.push(groupsPage)
            onOpenSettings: win.openSettings()
        }
    }

    Component {
        id: groupsPage
        GroupsScreen {
            onAdvance: stack.push(benchPage)
        }
    }

    Component {
        id: benchPage
        BenchScreen {}
    }

    Component {
        id: settingsPage
        SettingsScreen {
            onAdvance: stack.pop(null)
        }
    }
}
