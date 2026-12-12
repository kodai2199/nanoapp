pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
// A hold point in the queue: a divider, `Hold here` between two dashed lines in amber, and a button
// that removes it. Focusable like AppQueueRow (same ring, same arrows); while the keyboard is on it, it
// shows its keys line: Alt Up/Down move, Del remove. It only says what was asked (`moveRequested(by)`,
// `removeRequested`); the queue is the caller's.
AppRow {
    id: root
    readonly property alias holdLabel: holdLabel
    readonly property alias removeHoldButton: removeHoldButton
    readonly property alias keysLine: keysLine
    signal moveRequested(int by)
    signal removeRequested

    implicitHeight: body.implicitHeight + Theme.space1 * 2
    leftPadding: Theme.space3
    rightPadding: Theme.space3
    topPadding: Theme.space1
    bottomPadding: Theme.space1
    accessibleTitle: qsTr("Hold here")
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    Keys.onUpPressed: event => {
        event.accepted = (event.modifiers & Qt.AltModifier) !== 0
        if (event.accepted)
            moveRequested(-1)
    }
    Keys.onDownPressed: event => {
        event.accepted = (event.modifiers & Qt.AltModifier) !== 0
        if (event.accepted)
            moveRequested(1)
    }
    // a held Delete would empty the queue entry by entry: only the first press removes
    Keys.onDeletePressed: event => { if (!event.isAutoRepeat) removeRequested() }

    background: Rectangle {
        radius: Theme.radiusMedium
        color: root.down ? Theme.surfacePressed : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear
        border.width: root.focusShown ? Theme.borderWidth : 0
        border.color: Theme.focus
        FocusRing {
            visible: root.focusShown
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }

    contentItem: ColumnLayout {
        id: body
        spacing: Theme.space1
        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Dashes {
                objectName: "holdDashesBefore"
            }
            AppLabel {
                id: holdLabel
                objectName: "holdLabel"
                text: qsTr("Hold here")
                color: Theme.warning
                font.weight: Theme.weightBold
            }
            Dashes {
                objectName: "holdDashesAfter"
            }
            AppIconButton {
                id: removeHoldButton
                objectName: "removeHoldButton"
                label: qsTr("Remove the hold")
                iconName: "x"
                implicitHeight: Theme.controlHeightSmall
                onClicked: root.removeRequested()
            }
        }
        RowLayout {
            id: keysLine
            objectName: "keysLine"
            visible: root.focusShown
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space2
            AppKeys {
                keys: [KeyLabels.alt, "↑", "↓"]
                small: true
            }
            AppLabel {
                text: qsTr("move") + " ·"
                role: "detail"
            }
            AppKeys {
                keys: [KeyLabels.del]
                small: true
            }
            AppLabel {
                text: qsTr("remove")
                role: "detail"
                Layout.fillWidth: true
            }
        }
    }

    // A dashed line in amber: dashes laid end to end, as many as the width holds.
    component Dashes: Item {
        id: dashes
        readonly property int dash: Theme.space2
        readonly property int gap: Theme.space1
        implicitHeight: Theme.borderWidth
        clip: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.alignment: Qt.AlignVCenter
        Repeater {
            model: Math.ceil(dashes.width / (dashes.dash + dashes.gap))
            Rectangle {
                required property int index
                x: index * (dashes.dash + dashes.gap)
                width: dashes.dash
                height: Theme.borderWidth
                color: Theme.warning
            }
        }
    }
}
