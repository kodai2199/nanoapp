import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The line that says how a run ended: an icon, the verdict (`text`, bold) and what goes with it (`detail`,
// muted), and the actions the caller declares inside (buttons), on the right or, with `actionsBelow`,
// on a row of their own. tone: "done", "stopped", "failed" or "notsafe" (the last two are in danger colours).
GridLayout {
    id: root

    property string tone: "done"
    property string text
    property string detail
    property bool actionsBelow: false
    default property alias actions: slot.data
    readonly property color toneColor: tone === "done" ? Theme.success
        : tone === "stopped" ? Theme.warning : Theme.danger
    readonly property string iconName: tone === "done" ? "check"
        : tone === "stopped" ? "triangle-alert" : "circle-alert"

    columns: 3
    columnSpacing: Theme.space3
    rowSpacing: Theme.space3
    implicitWidth: Theme.cardMinWidth

    Accessible.role: tone === "failed" || tone === "notsafe" ? Accessible.AlertMessage : Accessible.StaticText
    Accessible.name: detail !== "" ? text + ", " + detail : text

    Icon {
        objectName: "icon"
        name: root.iconName
        color: root.toneColor
        Layout.row: 0
        Layout.column: 0
        Layout.alignment: Qt.AlignVCenter
    }
    RowLayout {
        spacing: Theme.space2
        Layout.row: 0
        Layout.column: 1
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.alignment: Qt.AlignVCenter

        AppLabel {
            objectName: "verdict"
            text: root.text
            role: "name"
            Layout.maximumWidth: Math.ceil(implicitWidth)
            Layout.fillWidth: true
        }
        AppLabel {
            objectName: "detail"
            visible: root.detail !== ""
            text: "· " + root.detail
            color: Theme.textSecondary
            Layout.fillWidth: true
        }
        Item {
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
    }
    Flow {
        id: slot

        objectName: "actions"
        visible: visibleChildren.length > 0
        spacing: Theme.space2
        Layout.row: root.actionsBelow ? 1 : 0
        Layout.column: root.actionsBelow ? 1 : 2
        Layout.alignment: root.actionsBelow ? Qt.AlignLeft | Qt.AlignTop : Qt.AlignRight | Qt.AlignVCenter
        Layout.fillWidth: root.actionsBelow
        Layout.columnSpan: root.actionsBelow ? 2 : 1
    }
}
