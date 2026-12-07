pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The first screen: who is measuring. The users as cards; the last one used is selected, with the focus, but
// chosen only by Enter, Space or a click. Choosing plays a short transition into the user's Projects (the
// card rings and the others fade, then this screen slides out and the start slides in); Main calls
// `Shell.chooseUser` when `chosen` is sent, and nothing waits on the animation in Python.
FocusScope {
    id: root
    objectName: "userSelect"

    // Set by Main: no user is chosen, there are users and no project is open.
    property bool wanted: false
    // The user just left (a folder), to come back highlighted; empty: the last one used.
    property string leftUser
    // A failure outside a dialog, as a sentence.
    property string message
    // The folder being chosen while the card shows it; the way out plays after it (`leaving`).
    property string choosing
    property bool leaving: false
    readonly property bool busy: root.choosing !== "" || root.leaving
    readonly property real slide: Theme.space5
    readonly property var rows: Users.users
    // The card of the user used last (the settings' one; else the first).
    readonly property int lastIndex: Math.max(0, root.rows.findIndex(row => row.last))
    readonly property alias grid: grid
    readonly property alias firstItem: grid
    readonly property alias lastItem: grid
    property bool ready: false
    property real shift: 0

    // Tab order: the cards; then on to `nextItem`. Shift+Tab goes to `prevItem`.
    property Item prevItem
    property Item nextItem

    signal chosen(string folder)
    signal newUser
    signal openSettings
    signal removeUser(var row)
    signal userMenu(var row, Item anchor, point where)
    signal enterSidebar
    signal messageClosed

    visible: root.wanted || root.leaving
    transform: Translate { x: root.shift }

    function dateOf(text, format) {
        return new Date(text).toLocaleDateString(Qt.locale(Language.language), format)
    }

    function runsText(runs, last) {
        if (runs === 0)
            return qsTr("No runs yet")
        return last !== "" ? qsTr("%n run(s) · %1", "", runs).arg(root.dateOf(last, "d MMM"))  // lint-ok: d MMM are codes or formats, not shown
                           : qsTr("%n run(s)", "", runs)
    }

    function focusMain(reason) {
        if (root.busy)
            return
        grid.forceActiveFocus(reason ?? Qt.TabFocusReason)
    }

    // The card to select when the screen comes up: the user just left, else the last one used.
    function highlight() {
        const at = root.rows.findIndex(row => row.folder === root.leftUser)
        root.leftUser = ""
        grid.currentIndex = at >= 0 ? at : root.lastIndex
    }

    function choose(index) {
        const row = root.rows[index]
        if (!row || root.busy)
            return
        root.choosing = row.folder
        // Nothing moves or opens while the transition plays: the keys go to the shield.
        shield.forceActiveFocus()
        pause.restart()
    }

    function activate(index) {
        if (index < root.rows.length)
            root.choose(index)
        else
            root.newUser()
    }

    // Called by Main before it chooses the user: the screen stays while it slides out.
    function beginLeave() {
        pause.stop()
        root.leaving = true
    }

    function cancelLeave() {
        root.leaving = false
        root.choosing = ""
        root.focusMain()
    }

    function playLeave() {
        enterAnimation.stop()
        leaveAnimation.restart()
    }

    onWantedChanged: {
        if (!root.wanted)
            return
        root.choosing = ""
        root.highlight()
        if (root.ready)
            enterAnimation.restart()
    }
    Component.onCompleted: {
        root.ready = true
        if (root.wanted)
            root.highlight()
    }

    // The card says it was chosen; the rest fade (see the cards), then Main takes over.
    Timer {
        id: pause
        interval: Math.round(Theme.durationFast * 1.2)
        onTriggered: root.chosen(root.choosing)
    }

    ParallelAnimation {
        id: leaveAnimation
        NumberAnimation {
            target: root
            property: "opacity"
            to: 0
            duration: Theme.durationNormal
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: root
            property: "shift"
            to: -root.slide
            duration: Theme.durationNormal
            easing.type: Easing.OutCubic
        }
        onFinished: {
            root.leaving = false
            root.choosing = ""
            root.opacity = 1
            root.shift = 0
        }
    }

    ParallelAnimation {
        id: enterAnimation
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
            from: -root.slide
            to: 0
            duration: Theme.durationNormal
            easing.type: Easing.OutCubic
        }
    }

    // While the transition plays the screen takes every key and click.
    Item {
        id: shield
        objectName: "userSelectShield"
        Keys.onPressed: event => event.accepted = true
    }
    MouseArea {
        anchors.fill: parent
        // shown only while busy: at rest nothing lies over the cards
        visible: root.busy
        enabled: root.busy
        z: 100
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true
    }

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            objectName: "userSelectHeader"
            keepCrumbRow: true
            title: qsTr("Who is measuring?")
            subtitle: qsTr("%n user(s)", "", root.rows.length)
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
        }

        AppMessage {
            objectName: "userFolderWarning"
            visible: Settings.problem !== ""
            tone: "warning"
            text: Messages.folderProblem(Settings.problem)
            detail: Settings.problemDetail
            actionLabel: qsTr("Settings")
            onAction: root.openSettings()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppMessage {
            objectName: "userMessage"
            visible: root.message !== ""
            tone: "error"
            text: root.message
            closeLabel: qsTr("Close")
            onClosed: root.messageClosed()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }

        AppCardGrid {
            id: grid
            objectName: "userGrid"
            clickOpens: true
            KeyNavigation.tab: root.nextItem
            KeyNavigation.backtab: root.prevItem
            label: qsTr("Who is measuring?")
            model: root.rows
            keyRole: "folder"  // lint-ok: the name of a field of the user, not text
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -margin
            Layout.rightMargin: -margin
            onActivated: index => root.activate(index)
            onRemoveRequested: index => root.removeUser(root.rows[index])
            onMenuRequested: (index, where) => {
                // A right click leaves the focus on the card: the grid holds it, on the card asked about.
                grid.currentIndex = index
                grid.forceActiveFocus(Qt.MouseFocusReason)
                root.userMenu(root.rows[index], grid.cardAt(index), where)
            }
            onLeftEdge: root.enterSidebar()
            delegate: AppSelectCard {
                id: card

                required property var modelData
                required property int index

                objectName: "userCard"
                title: modelData.name
                initials: modelData.initials
                tag: index === root.lastIndex ? qsTr("Last used") : ""
                leftText: root.runsText(modelData.runs, modelData.lastRun)
                hasMenu: true
                menuLabel: qsTr("User menu")
                chosen: root.choosing === modelData.folder
                opacity: root.choosing === "" || card.chosen ? 1 : 0.3
                scale: card.chosen ? 1.03 : 1
                z: card.chosen ? 1 : 0

                Behavior on opacity {
                    NumberAnimation {
                        duration: Theme.durationFast
                        easing.type: Easing.OutCubic
                    }
                }
                Behavior on scale {
                    NumberAnimation {
                        duration: Theme.durationFast
                        easing.type: Easing.OutCubic
                    }
                }
            }
            trailing: AppDashedCard {
                objectName: "newUserCard"
                text: qsTr("New user")
                keys: [KeyLabels.ctrlU]
                enabled: Settings.problem === ""
                disabledReason: Messages.blocked()
                onClicked: root.newUser()
            }
        }
    }
}
