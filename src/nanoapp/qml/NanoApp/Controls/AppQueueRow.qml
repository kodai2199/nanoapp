import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One entry of the run queue: its place, the experiment, the parameters that differ (tabular digits) and a tag
// (`tagText`, "next" for the first). While it has the keyboard it shows its keys line: Alt Up/Down move, Del
// remove, Edit. The row only says what was asked (`moveRequested(by)`, `removeRequested`, `editRequested`);
// the queue is the caller's.
RowControl {
    id: root

    property int position: 1
    property string experiment
    property string parameters
    property string tagText

    signal moveRequested(int by)
    signal removeRequested
    signal editRequested

    implicitHeight: body.implicitHeight + Theme.space2 * 2
    leftPadding: Theme.space3
    rightPadding: Theme.space3
    topPadding: Theme.space2
    bottomPadding: Theme.space2
    accessibleTitle: position + ". " + experiment + " " + parameters
    Accessible.description: tagText
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    onActivated: editRequested()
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
    // a held Delete would empty the queue entry by entry: only its first press removes
    Keys.onDeletePressed: event => { if (!event.isAutoRepeat) removeRequested() }

    background: Rectangle {
        radius: Theme.radiusMedium
        color: root.down ? Theme.surfacePressed : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear
        border.width: Theme.borderWidth
        border.color: root.focusShown ? Theme.focus : Theme.divider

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

            Text {
                objectName: "position"
                text: root.position
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textDetail
                font.features: Theme.tabularDigits
                Layout.preferredWidth: Math.max(Theme.space3, implicitWidth)
            }
            AppLabel {
                objectName: "experiment"
                text: root.experiment
                role: "strong"
                Layout.maximumWidth: Math.ceil(implicitWidth)
                Layout.fillWidth: true
            }
            Text {
                objectName: "parameters"
                text: root.parameters
                elide: Text.ElideRight
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textDetail
                font.features: Theme.tabularDigits
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppTag {
                objectName: "tag"
                visible: root.tagText !== ""
                text: root.tagText
                tone: "success"
            }
        }
        RowLayout {
            objectName: "keysLine"
            visible: root.focusShown
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space3 + Theme.space2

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
                text: qsTr("remove") + " ·"
                role: "detail"
            }
            AppLabel {
                objectName: "editLink"
                text: qsTr("Edit")
                role: "detail"
                color: Theme.accentText
                font.weight: Theme.weightBold
                Layout.fillWidth: true

                TapHandler {
                    onTapped: root.editRequested()
                }
            }
        }
    }
}
